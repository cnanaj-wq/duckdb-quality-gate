"""Same three blocking checks, same silver data: DuckDB (in-process) vs PostgreSQL 17 (Docker).

For each benchmark scale the silver lines are exported once to CSV, copied into the
PostgreSQL container and loaded with COPY. Then the three blocking checks run three
times on each engine; the median wall-clock time is kept.

PostgreSQL is measured twice: out of the box (default postgres:17 settings, no index),
then with the two indexes a DBA would add for these checks (index build time reported).

Prerequisite: scripts/run_benchmark.py (it builds data/bench/scale_*/bench.duckdb)
Results:      results/compare_postgres.json
"""

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import duckdb
import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import quality_gate as qg

DAY = "2026-11-30"
SCALES = [1, 10, 25]
REPEAT = 3

PG_DDL = """
DROP SCHEMA IF EXISTS cmp CASCADE;
CREATE SCHEMA cmp;
CREATE TABLE cmp.stores (store_id varchar(10), store_name text, city text, country text,
                         currency char(3), is_active boolean);
CREATE TABLE cmp.sales_lines (business_date date, transaction_id varchar(30), line_no int,
    store_id varchar(10), sold_at timestamp, product_id varchar(10), quantity int,
    unit_price numeric(18,2), line_amount numeric(18,2), currency char(3),
    payment_method text, source_file text);
CREATE TABLE cmp.store_controls (business_date date, store_id varchar(10), row_count int,
    total_amount numeric(18,2), currency char(3));
CREATE TABLE cmp.landed_files (business_date date, kind text, file text, store_id varchar(10),
    listed_at timestamp);
"""

# The DuckDB checks of sql/gate, written for PostgreSQL (string_agg instead of list).
PG_CHECKS = {
    "missing_files": """
        WITH received AS (SELECT store_id, bool_or(kind = 'sales') AS has_sales,
                                 bool_or(kind = 'closing_report') AS has_report
                          FROM cmp.landed_files WHERE business_date = %(d)s GROUP BY store_id)
        SELECT s.store_id FROM cmp.stores s LEFT JOIN received r USING (store_id)
        WHERE s.is_active AND NOT (coalesce(r.has_sales, false) AND coalesce(r.has_report, false))""",
    "duplicates": """
        WITH copies AS (SELECT store_id, transaction_id, line_no, count(*) AS copies FROM cmp.sales_lines
                        WHERE business_date = %(d)s GROUP BY store_id, transaction_id, line_no
                        HAVING count(*) > 1)
        SELECT c.store_id, c.transaction_id, c.line_no, c.copies, string_agg(DISTINCT l.source_file, ',')
        FROM copies c JOIN cmp.sales_lines l USING (store_id, transaction_id, line_no)
        WHERE l.business_date = %(d)s GROUP BY c.store_id, c.transaction_id, c.line_no, c.copies""",
    "revenue_reconciliation": """
        WITH loaded AS (SELECT store_id, currency, count(*) AS row_count, sum(line_amount) AS revenue
                        FROM cmp.sales_lines WHERE business_date = %(d)s GROUP BY store_id, currency),
             declared AS (SELECT store_id, currency, row_count, total_amount
                          FROM cmp.store_controls WHERE business_date = %(d)s)
        SELECT coalesce(d.store_id, l.store_id) FROM declared d
        FULL OUTER JOIN loaded l ON l.store_id = d.store_id AND l.currency = d.currency
        WHERE d.store_id IS NULL OR abs(d.total_amount - coalesce(l.revenue, 0)) > 0.01
           OR d.row_count <> coalesce(l.row_count, 0)""",
}
DUCK_CHECKS = {name: file for name, file, blocking in qg.CHECKS if blocking}


def timed(fn):
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


def main():
    qg.load_env()
    conninfo = (
        f"host={os.environ['PG_HOST']} port={os.environ['PG_PORT']} dbname=sales_bench "
        f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}"
    )
    results = []
    for scale in SCALES:
        folder = ROOT / "data" / "bench" / f"scale_{scale}"
        duck = duckdb.connect(str(folder / "bench.duckdb"), read_only=True)

        # 1. Export silver once (same data for both engines)
        lines_csv, controls_csv = folder / "silver_lines.csv", folder / "silver_controls.csv"
        files_csv = folder / "landed_files.csv"
        duck.execute(
            f"COPY (SELECT * FROM silver.sales_lines WHERE business_date = '{DAY}') "
            f"TO '{lines_csv.as_posix()}' (HEADER)"
        )
        duck.execute(
            f"COPY (SELECT * FROM silver.store_controls WHERE business_date = '{DAY}') "
            f"TO '{controls_csv.as_posix()}' (HEADER)"
        )
        duck.execute(
            f"COPY (SELECT * FROM bronze.landed_files WHERE business_date = '{DAY}') "
            f"TO '{files_csv.as_posix()}' (HEADER)"
        )
        rows = duck.execute(f"SELECT count(*) FROM silver.sales_lines WHERE business_date = '{DAY}'").fetchone()[0]
        for f in (lines_csv, controls_csv, files_csv):
            subprocess.run(
                ["docker", "compose", "cp", str(f), f"postgres:/tmp/{f.name}"],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )

        # 2. Load PostgreSQL (COPY) and refresh statistics
        with psycopg.connect(conninfo, autocommit=True) as pg:
            pg.execute(PG_DDL)
            with (
                open(ROOT / "data" / "reference" / "stores.csv", encoding="utf-8") as f,
                pg.cursor().copy("COPY cmp.stores FROM STDIN CSV HEADER") as cp,
            ):
                cp.write(f.read())
            load_s = timed(lambda: pg.execute("COPY cmp.sales_lines FROM '/tmp/silver_lines.csv' CSV HEADER"))
            pg.execute("COPY cmp.store_controls FROM '/tmp/silver_controls.csv' CSV HEADER")
            pg.execute("COPY cmp.landed_files FROM '/tmp/landed_files.csv' CSV HEADER")
            analyze_s = timed(lambda: pg.execute("ANALYZE cmp.sales_lines"))

            entry = {
                "scale": scale,
                "rows": rows,
                "postgres_load_s": round(load_s, 3),
                "postgres_analyze_s": round(analyze_s, 3),
                "checks": {},
            }

            # 3. Checks, alternating engines, median of REPEAT runs
            def run_checks(label, entry=entry, duck=duck):
                for name, sql in PG_CHECKS.items():
                    (duck_sql,) = qg.statements(qg.SQL / "gate" / DUCK_CHECKS[name])
                    pg_times, duck_times = [], []
                    for _ in range(REPEAT):
                        pg_times.append(timed(lambda sql=sql: pg.execute(sql, {"d": DAY}).fetchall()))
                        duck_times.append(timed(lambda q=duck_sql: duck.execute(q, {"business_date": DAY}).fetchall()))
                    c = entry["checks"].setdefault(name, {})
                    c["duckdb_s"] = round(statistics.median(duck_times), 3)
                    c[label] = round(statistics.median(pg_times), 3)

            run_checks("postgres_default_s")
            entry["postgres_index_build_s"] = round(
                timed(
                    lambda: (
                        pg.execute("CREATE INDEX ON cmp.sales_lines (business_date, store_id)"),
                        pg.execute(
                            "CREATE INDEX ON cmp.sales_lines (business_date, store_id, transaction_id, line_no)"
                        ),
                        pg.execute("ANALYZE cmp.sales_lines"),
                    )
                ),
                3,
            )
            run_checks("postgres_indexed_s")
            for key in ("duckdb_s", "postgres_default_s", "postgres_indexed_s"):
                entry[f"total_{key}"] = round(sum(c[key] for c in entry["checks"].values()), 3)
            pg.execute("DROP SCHEMA cmp CASCADE")
        duck.close()
        for f in (lines_csv, controls_csv, files_csv):
            f.unlink()
        results.append(entry)
        print(json.dumps(entry))

    (ROOT / "results" / "compare_postgres.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("Saved results/compare_postgres.json")


if __name__ == "__main__":
    main()
