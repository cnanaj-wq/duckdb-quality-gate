<p align="right"><a href="README.fr.md">FR</a> | <b>EN</b></p>

<img src="docs/images/category.svg" alt="DATA QUALITY &amp; GOVERNANCE" height="20" />

# DuckDB Quality Gate

### Ensuring Financial Data Reliability from Source to Dashboard.

A pipeline's technical success does not guarantee reliable business KPIs.

DuckDB Quality Gate automates the checks on the financial data of 450 stores and makes their publication to the decision layer conditional on the results of the quality checks.

<table>
  <tr>
    <td width="25%"><h3>450</h3>simulated stores</td>
    <td width="25%"><h3>18 · 14</h3>countries · currencies</td>
    <td width="25%"><h3>9.6 M</h3>lines tested</td>
    <td width="25%"><h3>+2.8 s</h3>of extra run time</td>
  </tr>
</table>

<p>
  <a href="https://github.com/cnanaj-wq/duckdb-quality-gate/actions/workflows/controle.yml"><img src="https://github.com/cnanaj-wq/duckdb-quality-gate/actions/workflows/controle.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1f6feb" alt="MIT licence" /></a>
  <img src="https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0.1" />
  <img src="https://img.shields.io/badge/data-synthetic-1f6feb" alt="Synthetic data" />
</p>

<p>
  <a href="article/article_en.md"><b>Article (EN)</b></a>
  &nbsp;·&nbsp; <a href="article/article_fr.md"><b>Article (FR)</b></a>
  &nbsp;·&nbsp; <a href="#key-figures-and-results">Results</a>
  &nbsp;·&nbsp; <a href="#functional-and-technical-architecture">Architecture</a>
  &nbsp;·&nbsp; <a href="#quick-start">Quick start</a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md">Changelog</a>
</p>

<p>
  <img src="docs/images/02_target_architecture.png" alt="Target architecture: store files checked by a DuckDB quality gate before PostgreSQL and the decision layer" width="100%" />
</p>


## Business context: why this project

A fictional network of **450 stores**, spread across **18 countries** and using **14 currencies**, sends its sales files and closing reports every day. Head office consolidates them into the financial reporting used by management.

Several incidents can distort that reporting:

- a missing sales file;
- the same file delivered twice;
- a gap between the detailed sales and the store's closing report;
- incomplete or incorrect financial KPIs;
- a real drop in business mistaken for a technical anomaly, or the other way round.

**A pipeline that is entirely green can still produce wrong KPIs.** In this experiment, one store's missing file moved France's revenue by −3.2 %, a file sent twice moved the US by +3.7 %, and no job failed.

> Personal lab and reproducible case study, on synthetic data. This project is not a solution deployed in production at a client.

## Proposed solution

DuckDB Quality Gate is an automated data validation step **before publication**. Every day, after the files are loaded, four SQL checks run in DuckDB:

| Check | What is verified | Blocking | SQL |
|---|---|---|---|
| Completeness | Sales file **and** closing report received for every active store (a store with zero sales passes) | yes | [01_missing_files.sql](sql/gate/01_missing_files.sql) |
| Uniqueness | No duplicates on (store, ticket, line) | yes | [02_duplicates.sql](sql/gate/02_duplicates.sql) |
| Multi-currency financial reconciliation | Revenue reconciled both ways, in each store's currency | yes | [03_revenue_reconciliation.sql](sql/gate/03_revenue_reconciliation.sql) |
| Sales trend | Deviation from the last 4 weeks | no (alert) | [04_sales_trend.sql](sql/gate/04_sales_trend.sql) |

Three decisions are possible:

| Decision | Effect |
|---|---|
| **GO** | The validated data is published to PostgreSQL (`gold`). |
| **NO GO** | Publication is blocked; the decision layer keeps the last validated data. |
| **GO WITH ALERT** | The data is published with a business alert (for example a real sales drop). |

The quality engine is **independent of the BI tool**: it decides before the decision layer, whatever Data Visualization tool reads it. Power BI is the target tool; its integration has not been tested yet.

Every run is **logged** (decision, duration of each check, sample of the anomalies). The `gold.v_data_freshness` view shows how **fresh** the published data is. Once the source is fixed, the day is **replayed** without creating duplicates.

## Key figures and results

<table>
  <tr>
    <td align="center" width="25%"><h3>450</h3>stores</td>
    <td align="center" width="25%"><h3>18</h3>countries</td>
    <td align="center" width="25%"><h3>14</h3>currencies</td>
    <td align="center" width="25%"><h3>9.6 million</h3>lines tested</td>
  </tr>
  <tr>
    <td align="center"><h3>4</h3>automated quality checks</td>
    <td align="center"><h3>7</h3>automated tests</td>
    <td align="center"><h3>+2.8 s</h3>of run time</td>
    <td align="center"><h3>+10.2 %</h3>on the largest volume tested</td>
  </tr>
</table>

**About three extra seconds to stop the tested blocking anomalies from being published.**

On the largest volume tested (9,560,242 lines), the full pipeline goes from 27.6 s without checks to 30.4 s with checks (median of 3 runs, laptop). The checks alone take 3.3 s; the net gap of 2.8 s reflects the variation of the other steps from one run to the next.

<p align="center">
  <img src="docs/images/01_volume.png" alt="Pipeline duration with and without the quality gate, by number of lines" width="85%" />
</p>

| Lines per day | Without checks | With checks | Checks alone |
|---|---|---|---|
| 381,791 | 2.8 s | 3.1 s | 0.29 s (9 %) |
| 1,911,293 | 6.1 s | 8.0 s | 0.58 s (7 %) |
| 3,821,891 | 11.5 s | 12.7 s | 1.37 s (11 %) |
| 9,560,242 | 27.6 s | 30.4 s | 3.28 s (11 %) |

Raw results: [results/benchmark.json](results/benchmark.json) · chart data: [results/charts/](results/charts/).

## Business and IT value

| Business value | IT value |
|---|---|
| Reliable financial KPIs | Automated SQL checks |
| Lower decision risk | Medallion architecture Bronze / Silver / Gold |
| Reporting continuity: the last validated data stays online | Apache Airflow orchestration |
| Visibility on data freshness | Logging and observability |
| Anomalies identified before publication | Incident recovery and idempotent replay |
| | Automated tests and reproducibility |

## Functional and technical architecture

**Existing architecture**: store files are loaded and published without any check. A green orchestrator says nothing about whether the numbers are right.

<p align="center">
  <img src="docs/images/01_existing_architecture.png" alt="Existing architecture: files loaded and published without checks" width="100%" />
</p>

**Target architecture** (diagram below the banner): CSV / Parquet → DuckDB Bronze / Silver → Quality Gate → PostgreSQL Gold → decision layer (Power BI, target tool), all orchestrated by Apache Airflow.

```mermaid
flowchart LR
  F["450 store files<br/>CSV + Parquet<br/>+ closing reports"] --> B["Bronze<br/>DuckDB"]
  B --> S["Silver<br/>DuckDB"]
  S --> G{"Quality gate<br/>4 checks"}
  G -- GO --> P["Gold<br/>PostgreSQL"]
  G -- NO GO --> J["Blocked<br/>journal, replay after fix"]
  P --> D["Decision layer<br/>Power BI (target tool)"]
```

Airflow decides when; DuckDB decides whether the data is right; PostgreSQL, the BI serving layer, holds what BI tools may read (`gold`), the run journal and the freshness view `gold.v_data_freshness`.

**GO / NO GO workflow**:

<p align="center">
  <img src="docs/images/03_quality_gate_workflow.png" alt="Quality gate workflow: 4 checks, then a GO, NO GO or GO with alert decision" width="100%" />
</p>

All four diagrams are editable draw.io files: see [draw.io diagrams](#drawio-diagrams).

## Incident scenarios and decision mechanisms

Four days were run with and without the quality gate, plus a replay after correction:

| Scenario | Without checks | With checks |
|---|---|---|
| Clean day, one store open with zero sales | published | **GO** (the store is published at 0) |
| A store's files are missing | published, France −3.2 % | **NO GO**, last validated data kept |
| A file is sent twice | published, US +3.7 % | **NO GO** (888 duplicate lines) |
| Real sales drop (France −30 %) | published, no alert | **GO WITH ALERT** (business alert) |
| Replay after correction, twice | — | **GO**, `gold` data identical after the second replay |

Raw results: [results/experiment.json](results/experiment.json).

**Incident handling and recovery**: a NO GO leaves the last validated data online; once the source is fixed, the day is replayed and published again without duplicates.

<p align="center">
  <img src="docs/images/04_incident_recovery.png" alt="Incident handling: block, fix the source, replay and publish" width="100%" />
</p>

**Real Airflow DAG screenshot**: a NO GO on 4 December (store S053 missing), then the GO replay after the files were resent.

<p align="center">
  <img src="docs/images/05_airflow_dag_runs.png" alt="Airflow UI screenshot: runs of the store_sales_quality_gate DAG" width="100%" />
</p>

## Technology stack

| Component | Version tested | Role |
|---|---|---|
| DuckDB | 2.0.1 | Bronze and silver layers, quality gate |
| Python | 3.12.10 (3.11 or later) | Pipeline, data generator, measurements |
| SQL | — | Checks, transformations, freshness views |
| Apache Airflow | 3.4.0 (Docker) | Orchestration, GO / NO GO branch, replay |
| PostgreSQL | 17.11 (Docker) | Gold layer, run journal, BI serving layer |
| Apache Parquet / CSV | — | Files sent by the stores |
| Docker Desktop | — | Local PostgreSQL and Airflow |
| pytest, ruff, GitHub Actions | — | Tests and automated checks on every push |
| draw.io | — | Editable architecture diagrams |

## Quick start

Requirements: Python 3.11+. No database needed for this first step.

```powershell
git clone https://github.com/cnanaj-wq/duckdb-quality-gate.git
cd duckdb-quality-gate
python -m pip install -r requirements.txt
python -m pytest -q
```

Expected result: `7 passed`. The tests generate a small day of store files, then check that a clean day passes, that a store with zero sales passes, and that a missing store, a missing closing report and a duplicated file are blocked.

## Reproducing the experiments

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

### DuckDB vs PostgreSQL, under these conditions

The three blocking checks were run on both engines, on the same silver data loaded into PostgreSQL 17 with `COPY`. PostgreSQL kept its default settings, untuned: the result holds for these checks, this data and this machine, not as a general ranking.

<p align="center">
  <img src="docs/images/02_duckdb_vs_pg.png" alt="Duration of the 3 blocking checks: DuckDB, default PostgreSQL and indexed PostgreSQL" width="85%" />
</p>

Raw results: [results/compare_postgres.json](results/compare_postgres.json).

### Measurement conditions

| Figure | What is timed | Runs |
|---|---|---|
| Cost of the gate | The full pipeline in a new Python process: bronze, silver, 4 checks (the trend check reads history from PostgreSQL), gold | Median of 3; with and without the gate alternating |
| DuckDB vs PostgreSQL | The 3 blocking checks alone, on data already loaded, in an open connection | Median of 3 per engine |
| Scenarios, journal, Airflow | One run per day, to test the decisions, not the speed | 1 |

Machine: Intel Core i7-13700H (20 logical cores), 64 GB RAM, Windows 11. DuckDB and PostgreSQL with their default settings; PostgreSQL and Airflow in Docker (WSL 2).

## Repository map and documentation

### Choose your next step

| You want to… | Go here |
|---|---|
| Understand the case and the results | [The article](article/article_en.md) ([French](article/article_fr.md)) |
| Reproduce the full experiment | [Reproducing the experiments](#reproducing-the-experiments) |
| Read the checks | [sql/gate/](sql/gate/) |
| Run it under Airflow | [With Airflow](#with-airflow) |
| Edit the diagrams | [architecture/](architecture/) |
| Check a figure | [results/](results/) |

### Repository map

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

| Item | Count | Where |
|---|---|---|
| Quality checks (3 blocking, 1 alert) | 4 | [sql/gate/](sql/gate/) |
| SQL files (bronze, silver, gate, gold, schemas) | 12 | [sql/](sql/) |
| Fictional stores, in 18 countries and 14 currencies | 450 | [data/reference/stores.csv](data/reference/stores.csv) |
| Incident scenarios tested | 4 | [scripts/run_experiment.py](scripts/run_experiment.py) |
| Automated tests | 7 | [tests/](tests/) |
| draw.io diagrams (source, PNG, SVG) | 4 | [architecture/](architecture/), [docs/images/](docs/images/) |
| Airflow DAG | 1 | [dags/](dags/) |

### draw.io diagrams

Editable in [app.diagrams.net](https://app.diagrams.net): open any `architecture/*.drawio` file.

| Diagram | Editable source | Export |
|---|---|---|
| Existing architecture | [01_existing_architecture.drawio](architecture/01_existing_architecture.drawio) | [PNG](docs/images/01_existing_architecture.png) · [SVG](docs/images/01_existing_architecture.svg) |
| Target architecture | [02_target_architecture.drawio](architecture/02_target_architecture.drawio) | [PNG](docs/images/02_target_architecture.png) · [SVG](docs/images/02_target_architecture.svg) |
| GO / NO GO workflow | [03_quality_gate_workflow.drawio](architecture/03_quality_gate_workflow.drawio) | [PNG](docs/images/03_quality_gate_workflow.png) · [SVG](docs/images/03_quality_gate_workflow.svg) |
| Incident and recovery | [04_incident_recovery.drawio](architecture/04_incident_recovery.drawio) | [PNG](docs/images/04_incident_recovery.png) · [SVG](docs/images/04_incident_recovery.svg) |

They are generated by `architecture/build_diagrams.py` and exported to `docs/images/` by `architecture/export_diagrams.py` (draw.io Desktop). Logos: [Simple Icons](https://simpleicons.org) (CC0) for DuckDB, PostgreSQL, Apache Airflow, and Apache Parquet; the Power BI icon ships with draw.io. Trademarks belong to their owners.

## Limitations of the experiment

- Personal lab: stores, sales and incidents are fictional (deterministic generator); measurements are real and depend on the machine.
- Power BI is the target BI tool: its connection to the `gold` schema has not been tested and is not part of the measurements.
- One DuckDB writer at a time: the DAG runs with `max_active_runs=1`.
- Snowflake was not benchmarked; PostgreSQL was compared with default settings, not tuned.
- The anomalies blocked are those of the tested scenarios; other anomalies would need other checks.
- Lab settings only: passwords in a local `.env`, ports bound to `127.0.0.1`.

## Changelog, security and licence

- **2026-12-13 · v1.0.0**: first version — pipeline, 4 checks, Airflow DAG, tests, diagrams, measured results, article EN + FR.

Full history: [CHANGELOG.md](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md) · Code under the [MIT](LICENSE) licence.

## Author

**Cédric NANA**<br/>
Senior BI & Data Consultant | Applied AI Engineering<br/>
Data & AI Solutions Engineering<br/>
*From business need to technical solution.*

[GitHub](https://github.com/cnanaj-wq) · [Data Notes](https://cnanaj-wq.github.io/data-notes/)
