# DuckDB Quality Gate

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

**Stop wrong KPIs before they reach Qlik Sense and Power BI.** A DuckDB quality gate checks the daily files of 450 stores (CSV + Parquet) and decides Go / No Go before anything is published to PostgreSQL.

Companion code of the article *DuckDB Beyond Performance: Building a Data Quality Gate* ([English](article/article_en.md) · [Français](article/article_fr.md)).

![Target architecture](docs/images/02_target_architecture.png)

## What it shows

| Scenario | Without gate | With gate |
|---|---|---|
| Clean day, one store open with zero sales | published | **GO** (the store is published at 0) |
| A store's files are missing | published, France revenue −3.2 % | **NO GO**, last certified version kept |
| A file is sent twice | published, US revenue +3.7 % | **NO GO** (888 duplicate lines) |
| Real sales drop (France −30 %) | published, no alert | **GO + business alert** |
| Replay after correction, twice | — | **GO**, gold identical after the second replay |

Cost of the gate: 0.29 s for 381,791 lines, 3.3 s for 9.6 million lines, 7–11 % of the run (median of 3 runs, laptop). Dashboards read `gold.v_data_freshness` to show the last certified day. Raw results: [results/](results/), chart data: [results/charts/](results/charts/).

## Pipeline

```text
450 store files ──► bronze ──► silver ──► 4 checks ──► GO ──► gold (PostgreSQL) ──► Qlik Sense / Power BI
 (CSV + Parquet)    DuckDB     DuckDB     DuckDB    └─ NO GO ─► blocked, journal, replay after fix
```

| Check | Blocking | SQL |
|---|---|---|
| Files received: sales file **and** closing report for every active store (a store with zero sales passes) | yes | [sql/gate/01_missing_files.sql](sql/gate/01_missing_files.sql) |
| Duplicates on (store, ticket, line) | yes | [sql/gate/02_duplicates.sql](sql/gate/02_duplicates.sql) |
| Revenue reconciliation, both ways, in each store's currency | yes | [sql/gate/03_revenue_reconciliation.sql](sql/gate/03_revenue_reconciliation.sql) |
| Sales trend vs last 4 weeks | no (alert) | [sql/gate/04_sales_trend.sql](sql/gate/04_sales_trend.sql) |

## Reproduce

Requirements: Python 3.11+, Docker Desktop. About 1 GB of disk for the generated files (3 GB more for the benchmark).

```powershell
python -m pip install -r requirements.txt
python scripts/make_env.py                      # .env with a random local password
docker compose up -d postgres

# 1. Generate 28 days of store files, then run the experiment (two pipelines, 4 scenarios, replay)
python scripts/generate_store_files.py --start 2026-11-02 --days 28
python scripts/run_experiment.py                # -> results/experiment.json

# 2. Volume benchmark and DuckDB vs PostgreSQL comparison
python scripts/run_benchmark.py                 # -> results/benchmark.json
python scripts/compare_postgres.py              # -> results/compare_postgres.json
python scripts/make_charts.py                   # -> docs/images/*.png + results/charts/*.csv
```

Tests of the blocking checks (no PostgreSQL needed):

```powershell
python -m pytest -q tests
```

Run one day by hand:

```powershell
python scripts/run_pipeline.py --init
python scripts/run_pipeline.py --date 2026-11-30            # with the gate
python scripts/run_pipeline.py --date 2026-11-30 --no-gate  # without
```

### With Airflow

```powershell
docker compose up -d airflow                    # UI on http://127.0.0.1:8095
docker compose exec airflow airflow dags unpause store_sales_quality_gate
docker compose exec airflow airflow dags trigger store_sales_quality_gate --logical-date 2026-12-04T00:00:00+00:00
# after the source is fixed: replay the day
docker compose exec airflow airflow tasks clear store_sales_quality_gate -s 2026-12-04 -e 2026-12-04 -y
```

The `airflow standalone` command prints the admin password in the container logs (`docker compose logs airflow`).

## Repository map

```text
architecture/         4 draw.io sources (.drawio) + build and export scripts + logos
docs/images/          exported diagrams (PNG 2x, SVG) and charts used by the article
dags/                 Airflow DAG: bronze → silver → gate → branch GO / NO GO → journal
pipeline/             quality_gate.py: the layers, the checks, the decision, the journal
sql/                  bronze, silver, gate (4 checks), gold, PostgreSQL schema and freshness views
scripts/              data generator, pipeline CLI, experiment, benchmark, comparison, charts
tests/                pytest suite of the blocking checks and of replay idempotence
data/reference/       450 stores and 10 products (from the lab-sales-analysis project)
results/              raw measured results (JSON), chart data (CSV) and logs
article/              the article, English and French (drafts)
```

## Diagrams

Editable in [app.diagrams.net](https://app.diagrams.net): open any `architecture/*.drawio`. They are generated by `architecture/build_diagrams.py` and exported to `docs/images/` by `architecture/export_diagrams.py` (draw.io Desktop). Logos: [Simple Icons](https://simpleicons.org) (CC0) for DuckDB, PostgreSQL, Apache Airflow, Apache Parquet and Qlik; the Power BI icon ships with draw.io. Trademarks belong to their owners.

## Limits

- One DuckDB writer at a time: the DAG runs with `max_active_runs=1`.
- Stores, sales and incidents are fictional (deterministic generator); measurements are real and depend on the machine.
- Qlik Sense and Power BI read the `gold` schema; their connection was not part of the measurements.
- Lab settings only: passwords in a local `.env`, ports bound to `127.0.0.1`.

## Licence

To be chosen before publication.
