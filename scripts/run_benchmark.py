"""Volume benchmark: same business day, 450 stores, growing volume per store.

For each scale (x1, x5, x10, x25 lines per store) the day is generated in its own
landing folder, then the pipeline runs with and without the quality gate, alternately,
three times each. The median of each measure is kept.

Results: results/benchmark.json
Usage:   python scripts/run_benchmark.py
"""

import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

import duckdb
import psutil

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
DAY = "2026-11-30"
SCALES = [1, 5, 10, 25]
REPEAT = 3
BENCH = ROOT / "data" / "bench"


def sh(args, env):
    out = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    if out.returncode:
        print(out.stdout, out.stderr)
        raise SystemExit(out.returncode)
    return out.stdout


def folder_size_mb(path):
    return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1024 / 1024, 1)


def main():
    results = {
        "machine": {
            "cpu": platform.processor(),
            "logical_cores": psutil.cpu_count(),
            "ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
            "os": platform.platform(),
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
            "postgresql": sh(
                ["docker", "compose", "exec", "-T", "postgres", "postgres", "--version"], dict(os.environ)
            ).strip(),
            "docker": sh(["docker", "version", "--format", "{{.Server.Version}}"], dict(os.environ)).strip(),
        },
        "conditions": {
            "repetitions": REPEAT,
            "statistic": "median",
            "order": "without gate and with gate alternate inside each repetition",
            "process": "each run is a new Python process (cold DuckDB, warm OS file cache)",
            "duckdb_settings": "defaults (threads = logical cores, memory_limit = 80 % of RAM)",
            "postgresql_settings": "postgres:17 image defaults, Docker Desktop (WSL 2), port bound to 127.0.0.1",
            "gate_scope": "4 checks: 3 blocking on DuckDB tables + sales trend reading gold history "
            "from PostgreSQL through the postgres extension",
        },
        "day": DAY,
        "scales": [],
    }
    base_env = dict(os.environ, POSTGRES_DB="sales_bench")

    # Fresh PostgreSQL database for the benchmark
    for stmt in ("DROP DATABASE IF EXISTS sales_bench WITH (FORCE)", "CREATE DATABASE sales_bench"):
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
            ],
            base_env,
        )

    for scale in SCALES:
        landing = BENCH / f"scale_{scale}" / "landing"
        if landing.exists():
            shutil.rmtree(landing)
        # Same day as the experiment's clean day (store S121 open with zero sales), at a growing scale
        sh(
            [
                PY,
                "scripts/generate_store_files.py",
                "--start",
                DAY,
                "--days",
                "1",
                "--scale",
                str(scale),
                "--zero-sales-store",
                "S121",
                "--landing",
                str(landing),
                "--truth",
                str(BENCH / f"scale_{scale}" / "truth"),
            ],
            base_env,
        )
        warehouse = BENCH / f"scale_{scale}" / "bench.duckdb"
        warehouse.unlink(missing_ok=True)
        env = dict(base_env, DQ_LANDING=str(landing), DQ_WAREHOUSE=str(warehouse))
        sh([PY, "scripts/run_pipeline.py", "--init"], env)

        runs = {"with_gate": [], "without_gate": []}
        for _ in range(REPEAT):
            for mode, flag in (("without_gate", ["--no-gate"]), ("with_gate", [])):
                out = BENCH / f"scale_{scale}" / f"{mode}.json"
                sh([PY, "scripts/run_pipeline.py", "--date", DAY, *flag, "--json", str(out)], env)
                runs[mode].append(json.loads(out.read_text(encoding="utf-8"))[0])

        entry = {"scale": scale, "files_mb": folder_size_mb(landing), "rows": runs["with_gate"][0]["silver_rows"]}
        for mode, reps in runs.items():

            def med(key, reps=reps):
                return round(statistics.median(r["timings_s"].get(key, 0) for r in reps), 3)

            entry[mode] = {
                "decision": reps[0]["decision"],
                "bronze_s": med("bronze"),
                "silver_s": med("silver"),
                "gate_s": med("gate"),
                "gold_s": med("gold"),
                "total_s": med("total"),
                "peak_memory_mb": statistics.median(r["peak_memory_mb"] for r in reps),
            }
            if mode == "with_gate":
                names = [c["name"] for c in reps[0]["checks"]]
                entry[mode]["checks_s"] = {
                    n: round(
                        statistics.median(next(c["seconds"] for c in r["checks"] if c["name"] == n) for r in reps), 3
                    )
                    for n in names
                }
        results["scales"].append(entry)
        print(json.dumps(entry))

    (ROOT / "results" / "benchmark.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("Saved results/benchmark.json")


if __name__ == "__main__":
    main()
