<p align="center">
  <img src="docs/images/02_target_architecture.png" alt="Target architecture: store files checked by a DuckDB quality gate before PostgreSQL, Qlik Sense and Power BI" width="100%" />
</p>

<h1 align="center">DuckDB Quality Gate</h1>

<p align="center">
  <b>Stop wrong KPIs before they reach Qlik Sense and Power BI.</b><br/>
  A DuckDB quality gate checks the daily files of 450 stores and decides Go / No Go before anything is published to PostgreSQL, for about 10 % of the run time.
</p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-selected-1f6feb?style=for-the-badge" alt="English (selected)" /></a>
  &nbsp;
  <a href="README.fr.md"><img src="https://img.shields.io/badge/Fran%C3%A7ais-lire_en_fran%C3%A7ais-555555?style=for-the-badge" alt="Lire en français" /></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1f6feb" alt="MIT licence" /></a>
  <img src="https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0.1" />
  <img src="https://img.shields.io/badge/data-synthetic-1f6feb" alt="Synthetic data" />
</p>

<p align="center">
  <a href="article/article_en.md"><b>Read the article</b></a>
  &nbsp;·&nbsp; <a href="#quick-start">Quick start</a>
  &nbsp;·&nbsp; <a href="#architecture">Architecture</a>
  &nbsp;·&nbsp; <a href="results/">Raw results</a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md">Changelog</a>
</p>

## Quick start

Requirements: Python 3.11+. No database needed for this first step.

```powershell
git clone https://github.com/cnanaj-wq/duckdb-quality-gate.git
cd duckdb-quality-gate
python -m pip install -r requirements.txt
python -m pytest -q
```

Expected result: `7 passed`. The tests generate a small day of store files, then check that a clean day passes, that a store with zero sales passes, and that a missing store, a missing closing report and a duplicated file are blocked.

## Choose your next step

| You want to… | Go here |
|---|---|
| Understand the case and the results | [The article](article/article_en.md) ([French](article/article_fr.md)) |
| Reproduce the full experiment | [Reproduce everything](#reproduce-everything) |
| Read the checks | [sql/gate/](sql/gate/) |
| Run it under Airflow | [With Airflow](#with-airflow) |
| Edit the diagrams | [architecture/](architecture/) |
| Check a figure | [results/](results/) |

## Why this project

An orchestrator can be all green while a dashboard shows wrong numbers: one store's file missing moved France's revenue by −3.2 %, a file sent twice moved the US by +3.7 %, and nothing crashed. This project puts a quality gate between the files and the dashboards, and measures what it costs.

## What's inside

| Item | Count | Where |
|---|---|---|
| Quality checks (3 blocking, 1 alert) | 4 | [sql/gate/](sql/gate/) |
| SQL files (bronze, silver, gate, gold, schemas) | 12 | [sql/](sql/) |
| Fictional stores, in 18 countries and 14 currencies | 450 | [data/reference/stores.csv](data/reference/stores.csv) |
| Incident scenarios tested | 4 | [scripts/run_experiment.py](scripts/run_experiment.py) |
| Automated tests | 7 | [tests/](tests/) |
| draw.io diagrams (source, PNG, SVG) | 4 | [architecture/](architecture/), [docs/images/](docs/images/) |
| Airflow DAG | 1 | [dags/](dags/) |

## Architecture

```mermaid
flowchart LR
  F["450 store files<br/>CSV + Parquet<br/>+ closing reports"] --> B["Bronze<br/>DuckDB"]
  B --> S["Silver<br/>DuckDB"]
  S --> G{"Quality gate<br/>4 checks"}
  G -- GO --> P["Gold<br/>PostgreSQL"]
  G -- NO GO --> J["Blocked<br/>journal, replay after fix"]
  P --> D["Qlik Sense<br/>Power BI"]
```

| Check | Blocking | SQL |
|---|---|---|
| Files received: sales file **and** closing report for every active store (a store with zero sales passes) | yes | [01_missing_files.sql](sql/gate/01_missing_files.sql) |
| Duplicates on (store, ticket, line) | yes | [02_duplicates.sql](sql/gate/02_duplicates.sql) |
| Revenue reconciliation, both ways, in each store's currency | yes | [03_revenue_reconciliation.sql](sql/gate/03_revenue_reconciliation.sql) |
| Sales trend vs the last 4 weeks | no (alert) | [04_sales_trend.sql](sql/gate/04_sales_trend.sql) |

Airflow decides when; DuckDB decides whether the data is right; PostgreSQL holds what dashboards may read (`gold`), the run journal and the freshness view `gold.v_data_freshness`.

## Results

| Scenario | Without gate | With gate |
|---|---|---|
| Clean day, one store open with zero sales | published | **GO** (the store is published at 0) |
| A store's files are missing | published, France revenue −3.2 % | **NO GO**, last certified version kept |
| A file is sent twice | published, US revenue +3.7 % | **NO GO** (888 duplicate lines) |
| Real sales drop (France −30 %) | published, no alert | **GO + business alert** |
| Replay after correction, twice | — | **GO**, gold identical after the second replay |

Cost of the gate: 0.29 s for 381,791 lines, 3.3 s for 9.6 million lines, 7–11 % of the run (median of 3 runs, laptop). Raw results: [results/](results/), chart data: [results/charts/](results/charts/). To rebuild them, see below.

## Reproduce everything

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

`airflow standalone` prints the admin password in the container logs (`docker compose logs airflow`).

## Repository map

```text
architecture/         4 draw.io sources (.drawio) + build and export scripts + logos
docs/images/          exported diagrams (PNG 2x, SVG), charts, Airflow screenshot, tables for Medium
dags/                 Airflow DAG: bronze → silver → gate → branch GO / NO GO → journal
pipeline/             quality_gate.py: the layers, the checks, the decision, the journal
sql/                  bronze, silver, gate (4 checks), gold, PostgreSQL schema and freshness views
scripts/              data generator, pipeline CLI, experiment, benchmark, comparison, charts
tests/                pytest suite of the blocking checks and of replay idempotence
data/reference/       450 stores and 10 products (from the lab-sales-analysis project)
results/              raw measured results (JSON), chart data (CSV) and logs
article/              the article, English and French
```

## Diagrams

Editable in [app.diagrams.net](https://app.diagrams.net): open any `architecture/*.drawio`. They are generated by `architecture/build_diagrams.py` and exported to `docs/images/` by `architecture/export_diagrams.py` (draw.io Desktop). Logos: [Simple Icons](https://simpleicons.org) (CC0) for DuckDB, PostgreSQL, Apache Airflow, Apache Parquet and Qlik; the Power BI icon ships with draw.io. Trademarks belong to their owners.

## Limitations

- One DuckDB writer at a time: the DAG runs with `max_active_runs=1`.
- Stores, sales and incidents are fictional (deterministic generator); measurements are real and depend on the machine.
- Qlik Sense and Power BI read the `gold` schema; their connection was not part of the measurements.
- Snowflake was not benchmarked; PostgreSQL was compared with default settings, not tuned.
- Lab settings only: passwords in a local `.env`, ports bound to `127.0.0.1`.

## What's new

- **2026-12-13 · v1.0.0**: first version — pipeline, 4 checks, Airflow DAG, tests, diagrams, measured results, article EN + FR.

Full history: [CHANGELOG.md](CHANGELOG.md).

## Contributing, security, licence

[Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md) · Code under the [MIT](LICENSE) licence.

## Author

**Cédric NANA** · Senior BI & Data Consultant | Applied AI Engineering · [GitHub](https://github.com/cnanaj-wq)

Personal lab, synthetic data, measurements taken on a laptop.
