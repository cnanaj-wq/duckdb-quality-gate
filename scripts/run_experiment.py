"""Run the article's experiment end to end: the same files go through two pipelines.

  A. with the DuckDB quality gate     -> PostgreSQL database "sales"
  B. without any gate                  -> PostgreSQL database "sales_nogate"

Timeline (business dates):
  2026-11-02 .. 2026-11-29  history (28 days), clean
  2026-11-30  scenario 1  clean day (store S121 is open but sells nothing: must still pass)
  2026-12-01  scenario 2  store S053 (Lyon) sends nothing
  2026-12-02  scenario 3  store S414 (Los Angeles) sends its Parquet file twice
  2026-12-03  scenario 4  real sales drop: every store in France sells 30 % less
  then        replay      S053 and S414 send corrected files, pipeline A is run again
  then        idempotence 2026-12-02 is replayed a second time: gold must not change

Results: results/experiment.json and results/experiment_summary.md
Usage:   python scripts/run_experiment.py   (history files must already exist)
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import quality_gate as qg

PY = sys.executable
RESULTS = ROOT / "results"
HISTORY = ("2026-11-02", 28)
SCENARIOS = [
    ("2026-11-30", "Clean day (S121 open, zero sales)", ["--zero-sales-store", "S121"]),
    ("2026-12-01", "Missing file (S053, Lyon)", ["--missing-store", "S053"]),
    ("2026-12-02", "Duplicate file (S414, Los Angeles)", ["--duplicate-store", "S414"]),
    ("2026-12-03", "Real sales drop (France -30 %)", ["--sales-drop", "France:0.30"]),
]
TARGETS = {
    "with_gate": {"db": "sales", "warehouse": ROOT / "warehouse" / "lakehouse.duckdb", "flag": []},
    "without_gate": {
        "db": "sales_nogate",
        "warehouse": ROOT / "warehouse" / "lakehouse_nogate.duckdb",
        "flag": ["--no-gate"],
    },
}


def sh(args, env=None):
    print("  $", " ".join(str(a) for a in args[1:]))
    out = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    if out.returncode:
        print(out.stdout, out.stderr)
        raise SystemExit(out.returncode)
    return out.stdout


def target_env(name):
    env = dict(os.environ, POSTGRES_DB=TARGETS[name]["db"], DQ_WAREHOUSE=str(TARGETS[name]["warehouse"]))
    return env


def reset():
    """Recreate both PostgreSQL databases and both DuckDB files."""
    # DROP/CREATE DATABASE cannot run in a transaction: use psql inside the container.
    for t in TARGETS.values():
        for stmt in (f"DROP DATABASE IF EXISTS {t['db']} WITH (FORCE)", f"CREATE DATABASE {t['db']}"):
            sh(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    "postgres",
                    "sh",
                    "-c",
                    f'psql -U "$POSTGRES_USER" -d postgres -c "{stmt}"',
                ]
            )
        Path(t["warehouse"]).unlink(missing_ok=True)


def run_pipeline(name, extra, json_name):
    out = RESULTS / "runs" / f"{name}_{json_name}.json"
    sh([PY, "scripts/run_pipeline.py", *extra, *TARGETS[name]["flag"], "--json", out], target_env(name))
    return json.loads(out.read_text(encoding="utf-8"))


def gold_snapshot(name, dates):
    """What a dashboard would show for each date, per currency, in a target database."""
    qg.load_env()
    conninfo = qg.pg_conninfo().replace(f"dbname={os.environ['POSTGRES_DB']}", f"dbname={TARGETS[name]['db']}")
    con = duckdb.connect()
    con.execute("LOAD postgres;")
    con.execute(f"ATTACH '{conninfo}' AS pg (TYPE postgres, READ_ONLY)")
    rows = con.execute(
        """
        SELECT CAST(business_date AS VARCHAR), currency, sum(revenue)::DOUBLE, count(*)
        FROM pg.gold.daily_store_sales
        WHERE CAST(business_date AS VARCHAR) IN (SELECT unnest(?))
        GROUP BY ALL""",
        [dates],
    ).fetchall()
    con.close()
    return {(d, c): (rev, n) for d, c, rev, n in rows}


def pg_query(name, sql):
    """Run a read-only query on a target PostgreSQL database (psycopg, plain PostgreSQL SQL)."""
    qg.load_env()
    conninfo = qg.pg_conninfo().replace(f"dbname={os.environ['POSTGRES_DB']}", f"dbname={TARGETS[name]['db']}")
    with psycopg.connect(conninfo) as con:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, map(str, r))) for r in cur.fetchall()]


FRESHNESS = "SELECT * FROM gold.v_data_freshness"
GOLD_DAY = (
    "SELECT count(*) AS stores, sum(lines) AS lines, sum(revenue) AS revenue, "
    "min(run_id) AS run_id FROM gold.daily_store_sales WHERE business_date = '2026-12-02'"
)


def truth(dates):
    con = duckdb.connect()
    files = [str(ROOT / "data" / "truth" / f"{d}.csv") for d in dates]
    rows = con.execute(
        """
        SELECT CAST(business_date AS VARCHAR), currency, sum(total_amount)::DOUBLE, count(*)
        FROM read_csv(?, header = true) GROUP BY ALL""",
        [files],
    ).fetchall()
    return {(d, c): (rev, n) for d, c, rev, n in rows}


def compare(dates, label):
    """Compare what each pipeline published with what the stores really sold."""
    real = truth(dates)
    snaps = {name: gold_snapshot(name, dates) for name in TARGETS}
    table = []
    for d in dates:
        for name, snap in snaps.items():
            published = {c: v for (dd, c), v in snap.items() if dd == d}
            expected = {c: v for (dd, c), v in real.items() if dd == d}
            if not published:
                table.append(
                    {
                        "date": d,
                        "pipeline": name,
                        "status": "not published",
                        "stores": 0,
                        "wrong_currencies": None,
                        "max_error_pct": None,
                    }
                )
                continue
            errors = {c: round(100 * (published.get(c, (0, 0))[0] / v[0] - 1), 2) for c, v in expected.items()}
            wrong = {c: e for c, e in errors.items() if abs(e) >= 0.01}
            table.append(
                {
                    "date": d,
                    "pipeline": name,
                    "status": "published",
                    "stores": sum(n for _, n in published.values()),
                    "wrong_currencies": wrong,
                    "max_error_pct": max(errors.values(), key=abs),
                }
            )
    print(f"\n== Dashboard vs reality ({label})")
    for row in table:
        print("  ", row)
    return table


def main():
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "runs").mkdir(exist_ok=True)
    report = {"scenarios": [], "replay": []}

    print("1. Reset the two targets")
    reset()

    print("2. Publish the 28-day history in both pipelines")
    for name in TARGETS:
        run_pipeline(name, ["--init"], "init")
        report[f"history_{name}"] = run_pipeline(name, ["--start", HISTORY[0], "--days", str(HISTORY[1])], "history")

    print("3. Scenarios: same files, two pipelines")
    for day, label, incident in SCENARIOS:
        sh([PY, "scripts/generate_store_files.py", "--start", day, "--days", "1", *incident])
        runs = {name: run_pipeline(name, ["--date", day], day)[0] for name in TARGETS}
        report["scenarios"].append({"date": day, "label": label, "runs": runs})

    dates = [s[0] for s in SCENARIOS]
    report["comparison_before_replay"] = compare(dates, "before replay")
    report["freshness_before_replay"] = pg_query("with_gate", FRESHNESS)
    print("  freshness:", report["freshness_before_replay"])

    print("4. Replay after correction (pipeline A only)")
    for day in ("2026-12-01", "2026-12-02"):
        sh([PY, "scripts/generate_store_files.py", "--start", day, "--days", "1"])
        report["replay"].append(run_pipeline("with_gate", ["--date", day], f"{day}_replay")[0])
    report["comparison_after_replay"] = compare(dates, "after replay")
    report["freshness_after_replay"] = pg_query("with_gate", FRESHNESS)
    print("  freshness:", report["freshness_after_replay"])

    print("5. Idempotence: replay 2026-12-02 a second time, gold must be identical")
    first = pg_query("with_gate", GOLD_DAY)[0]
    second_run = run_pipeline("with_gate", ["--date", "2026-12-02"], "2026-12-02_replay2")[0]
    second = pg_query("with_gate", GOLD_DAY)[0]
    same = {k: first[k] == second[k] for k in ("stores", "lines", "revenue")}
    report["idempotence"] = {
        "first": first,
        "second": second,
        "second_run": second_run,
        "identical": all(same.values()),
    }
    print("  ", report["idempotence"]["identical"], first, second)
    report["day_status"] = pg_query(
        "with_gate", "SELECT * FROM ops.v_day_status WHERE business_date >= '2026-11-30' ORDER BY 1"
    )

    (RESULTS / "experiment.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nSaved results/experiment.json")


if __name__ == "__main__":
    main()
