"""Bronze -> silver -> quality gate -> gold pipeline for the daily store files.

The same functions are called by the command line (scripts/run_pipeline.py)
and by the Airflow DAG (dags/store_sales_quality_gate.py).
"""

import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import psutil

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"
# Overridable for the volume benchmark
LANDING = Path(os.environ.get("DQ_LANDING", ROOT / "data" / "landing"))
WAREHOUSE = Path(os.environ.get("DQ_WAREHOUSE", ROOT / "warehouse" / "lakehouse.duckdb"))
ALERT_THRESHOLD = 0.15  # business alert when a country sells 15 % less than usual

# name, SQL file, blocking?
CHECKS = [
    ("missing_files", "01_missing_files.sql", True),
    ("duplicates", "02_duplicates.sql", True),
    ("revenue_reconciliation", "03_revenue_reconciliation.sql", True),
    ("sales_trend", "04_sales_trend.sql", False),
]


@dataclass
class CheckResult:
    name: str
    blocking: bool
    issues: int
    status: str
    sample: list = field(default_factory=list)
    seconds: float = 0.0


@dataclass
class RunReport:
    run_id: str
    business_date: str
    mode: str
    decision: str = ""
    bronze_rows: int = 0
    silver_rows: int = 0
    rejected_rows: int = 0
    gold_rows: int = 0
    timings_s: dict = field(default_factory=dict)
    peak_memory_mb: float = 0.0
    checks: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


# --------------------------------------------------------------------------- helpers


def load_env():
    """Read .env when running outside Docker (Docker passes the variables itself)."""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def pg_conninfo():
    load_env()
    return (
        f"host={os.environ['PG_HOST']} port={os.environ['PG_PORT']} "
        f"dbname={os.environ['POSTGRES_DB']} user={os.environ['POSTGRES_USER']} "
        f"password={os.environ['POSTGRES_PASSWORD']}"
    )


def statements(path, **paths):
    """Split a SQL file into statements, after filling in the file paths."""
    text = path.read_text(encoding="utf-8").format(**paths)
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def run_sql(con, path, params=None, **paths):
    for stmt in statements(path, **paths):
        used = {k: v for k, v in (params or {}).items() if f"${k}" in stmt}
        con.execute(stmt, used)


def connect(attach_postgres=True):
    WAREHOUSE.parent.mkdir(exist_ok=True)
    con = duckdb.connect(str(WAREHOUSE))
    run_sql(con, SQL / "ref" / "01_init_duckdb.sql", reference=(ROOT / "data" / "reference").as_posix())
    if attach_postgres:
        con.execute("INSTALL postgres; LOAD postgres;")
        con.execute(f"ATTACH '{pg_conninfo()}' AS pg (TYPE postgres)")
    return con


def init_postgres(con):
    """Create gold and ops schemas in PostgreSQL and publish the store reference."""
    for stmt in statements(SQL / "ops" / "01_init_postgres.sql"):
        escaped = stmt.replace("'", "''")
        con.execute(f"CALL postgres_execute('pg', '{escaped}')")
    con.execute("DELETE FROM pg.gold.dim_store")
    con.execute(
        "INSERT INTO pg.gold.dim_store SELECT store_id, store_name, city, country, currency, is_active FROM ref.stores"
    )


class PeakMemory:
    """Peak memory of the current process (Windows: exact peak working set)."""

    def __init__(self):
        self.proc = psutil.Process()
        self.peak = 0
        self._stop = threading.Event()

    def __enter__(self):
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def _sample(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(0.02)

    def __exit__(self, *exc):
        self._stop.set()
        self.thread.join()
        info = self.proc.memory_info()
        self.peak = max(self.peak, getattr(info, "peak_wset", 0), info.rss)

    @property
    def mb(self):
        return round(self.peak / 1024 / 1024, 1)


# --------------------------------------------------------------------------- layers


def load_bronze(con, business_date):
    day_dir = LANDING / f"business_date={business_date}"
    sales_dir = day_dir / "sales"
    if not sales_dir.exists():
        raise FileNotFoundError(f"No landing folder for {business_date}")
    params = {"business_date": business_date}
    run_sql(con, SQL / "bronze" / "01_load_sales.sql", params, sales_dir=sales_dir.as_posix())
    run_sql(con, SQL / "bronze" / "02_load_controls.sql", params, controls_dir=(day_dir / "controls").as_posix())
    run_sql(
        con,
        SQL / "bronze" / "03_inventory.sql",
        params,
        sales_dir=sales_dir.as_posix(),
        controls_dir=(day_dir / "controls").as_posix(),
    )
    return con.execute("SELECT count(*) FROM bronze.sales_lines WHERE business_date = ?", [business_date]).fetchone()[0]


def build_silver(con, business_date):
    params = {"business_date": business_date}
    run_sql(con, SQL / "silver" / "01_build_sales.sql", params)
    run_sql(con, SQL / "silver" / "02_build_controls.sql", params)
    kept = con.execute("SELECT count(*) FROM silver.sales_lines WHERE business_date = ?", [business_date]).fetchone()[0]
    rejected = con.execute(
        "SELECT count(*) FROM silver.rejected_lines WHERE business_date = ?", [business_date]
    ).fetchone()[0]
    return kept, rejected


def run_checks(con, business_date, checks=None):
    params = {"business_date": business_date, "alert_threshold": ALERT_THRESHOLD}
    results = []
    for name, file, blocking in checks or CHECKS:
        (stmt,) = statements(SQL / "gate" / file)
        used = {k: v for k, v in params.items() if f"${k}" in stmt}
        start = time.perf_counter()
        cur = con.execute(stmt, used)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        elapsed = round(time.perf_counter() - start, 3)
        status = "PASS" if not rows else ("FAIL" if blocking else "WARN")
        sample = [dict(zip(cols, map(str, r))) for r in rows[:5]]
        results.append(CheckResult(name, blocking, len(rows), status, sample, elapsed))
    return results


def decide(results):
    if any(r.status == "FAIL" for r in results):
        return "NO_GO"
    if any(r.status == "WARN" for r in results):
        return "GO_WITH_ALERT"
    return "GO"


def publish_gold(con, business_date, run_id, decision):
    params = {"business_date": business_date, "run_id": run_id, "decision": decision}
    run_sql(con, SQL / "gold" / "01_publish.sql", params)
    return con.execute(
        "SELECT count(*) FROM pg.gold.daily_store_sales WHERE business_date = ?", [business_date]
    ).fetchone()[0]


def write_journal(con, report, started_at):
    t = report.timings_s
    con.execute(
        "INSERT INTO pg.ops.quality_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            report.run_id,
            report.business_date,
            report.mode,
            report.decision,
            started_at,
            datetime.now(UTC),
            report.bronze_rows,
            report.silver_rows,
            report.rejected_rows,
            report.gold_rows,
            t.get("total"),
            t.get("gate"),
            report.peak_memory_mb,
        ],
    )
    for c in report.checks:
        con.execute(
            "INSERT INTO pg.ops.quality_checks VALUES (?, ?, ?, ?, ?, ?)",
            [report.run_id, c["name"], c["status"], c["blocking"], c["issues"], str(c["sample"])[:2000]],
        )


# --------------------------------------------------------------------------- run


def run(business_date, with_gate=True):
    """Run the whole pipeline for one business date and return a RunReport."""
    business_date = date.fromisoformat(str(business_date))
    run_id = f"{business_date:%Y%m%d}-{uuid.uuid4().hex[:8]}"
    report = RunReport(run_id, business_date.isoformat(), "gate" if with_gate else "no_gate")
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()

    with PeakMemory() as mem:
        con = connect()
        step = time.perf_counter()
        report.bronze_rows = load_bronze(con, business_date)
        report.timings_s["bronze"] = round(time.perf_counter() - step, 3)

        step = time.perf_counter()
        report.silver_rows, report.rejected_rows = build_silver(con, business_date)
        report.timings_s["silver"] = round(time.perf_counter() - step, 3)

        if with_gate:
            step = time.perf_counter()
            results = run_checks(con, business_date)
            report.timings_s["gate"] = round(time.perf_counter() - step, 3)
            report.checks = [asdict(r) for r in results]
            report.decision = decide(results)
        else:
            report.decision = "PUBLISHED_UNCHECKED"

        if report.decision != "NO_GO":
            step = time.perf_counter()
            report.gold_rows = publish_gold(con, business_date, run_id, report.decision)
            report.timings_s["gold"] = round(time.perf_counter() - step, 3)

        report.timings_s["total"] = round(time.perf_counter() - t0, 3)
    report.peak_memory_mb = mem.mb
    write_journal(con, report, started_at)
    con.close()
    return report
