<!-- DRAFT — not published. To validate before Medium.
Images: ../docs/images/*.png (upload the PNG files into Medium; draw.io sources in ../architecture/).
Medium tags: DuckDB, Data Engineering, Data Quality, Apache Airflow, Business Intelligence -->

APPLIED DATA ENGINEERING — CASE STUDY #01

# DuckDB Beyond Performance: Building a Data Quality Gate

### An end-to-end retail data engineering case study with DuckDB, Airflow and PostgreSQL.

**Cédric NANA** · Senior BI & Data Consultant | Applied AI Engineering · 8–10 min read

*How to prevent incorrect business KPIs from reaching your dashboards.*

---

## 1. Green pipeline, wrong numbers

Monday, 8 a.m. Every task in the orchestrator is green. The dashboard is refreshed. The executive committee reads the weekend revenue.

But one store in Lyon never sent its file.

Nothing crashed. The revenue on screen is simply too low, and nobody knows it. **A pipeline can succeed technically and still publish wrong figures.**

My answer is a **quality gate**: a step that checks the data before publication and can say "No Go". I built one with DuckDB, tested it on a realistic case and measured everything.

---

## 2. The business case: 450 stores, two files each per day

I reused the store list and product catalogue of my project `lab-sales-analysis`: a fictional network of **450 sports stores in 18 countries, selling in 14 currencies**.

Every day, each **active** store, that is each store listed as active in the store reference, sends two files:

- a **sales file**, one row per ticket line: 300 stores send CSV, 150 newer ones send Parquet;
- a **closing report**: its number of lines and its total amount, in its own currency.

A store that sold nothing, or stayed closed that day, still sends both: an empty sales file and a report at zero. Only a store that leaves the network is marked inactive and no longer expected. A normal day holds 380,000 to 610,000 lines.

The business needs four answers: is the revenue **reliable**, the day **complete**, anything **counted twice**, a drop **real or technical**?

---

## 3. Why DuckDB? My architecture choice

- **It runs inside the process**: no server, a Python package running in the Airflow worker ([Why DuckDB](https://duckdb.org/why_duckdb)).
- **It reads files where they are**: one query reads the CSV and Parquet files together and keeps each row's source file ([multiple files](https://duckdb.org/docs/2.0/data/multiple_files/overview.html), [Parquet](https://duckdb.org/docs/2.0/data/parquet/overview.html)).
- **Plain SQL, driven by Python**, versioned with the code and covered by tests.
- **It talks to PostgreSQL**: reads the history, publishes in one transaction ([postgres extension](https://duckdb.org/docs/2.0/core_extensions/postgres/overview.html)).

### Where should the checks run?

PostgreSQL and Snowflake are excellent tools. The question is not which one is better, but where the checks belong.

| | DuckDB (the gate) | PostgreSQL | Snowflake |
|---|---|---|---|
| Check runs | In the worker, on the files | In the database, after loading | In a warehouse, after staging |
| Reads Parquet | Directly | No (`COPY` reads text, CSV, binary) | From a stage |
| Extra infrastructure | None | Already there for BI | A running warehouse |
| Cost model | Open source (MIT), local CPU | Server already paid for | Credits per second, 60 s minimum per resume |

Sources: [PostgreSQL COPY](https://www.postgresql.org/docs/17/sql-copy.html), [Snowflake compute cost](https://docs.snowflake.com/en/user-guide/cost-understanding-compute), [Snowflake loading](https://docs.snowflake.com/en/user-guide/data-load-overview), [DuckDB FAQ](https://duckdb.org/faq).

**PostgreSQL is the BI serving layer in this architecture**: the decision layer reads it (Power BI is the target tool; that connection was not part of the tests); I just don't ask it to scan millions of unvalidated lines. **Snowflake** fits when the data already lives there; I did not benchmark it, so I show no figures for it.

**The limits I accept.** A DuckDB file accepts one writing process at a time. Several processes can read it together only if they all open it read-only, and a process that holds the file for writing blocks the others from opening it; inside that one process, several threads may write ([concurrency](https://duckdb.org/docs/2.0/connect/concurrency.html)). So my DAG processes one business day at a time (`max_active_runs=1`). DuckDB is not used as the dashboard serving layer in this architecture, and its memory is the worker's memory.

---

## 4. Architecture, end to end

**Before**: files go straight to the dashboards. Airflow is green, the KPIs can be wrong.

![Existing architecture](../docs/images/01_existing_architecture.png)

**After**: DuckDB sits between the files and PostgreSQL. Nothing reaches gold without a decision.

![Target architecture](../docs/images/02_target_architecture.png)

- **Airflow** decides *when* and *in which order*.
- **DuckDB** decides *whether the data is right*: bronze (raw lines, plus the list of files received), silver (typed, validated), then the checks.
- **PostgreSQL** holds *what the decision layer may read* (gold), the run journal and the freshness of the data.
- **The decision layer** reads gold only. Power BI is the target Data Visualization tool; the quality gate does not depend on it and would sit in the same place in front of any BI tool.

---

## 5. Implementation: three blocking checks

Each check returns **the problems**. No row means PASS.

**1. Files received.** Every active store must send its sales file *and* its closing report, whether it was open or not that day. I check the files, not the sales lines: a store with zero sales is not a missing store.

```sql
WITH received AS (
  SELECT store_id,
         bool_or(kind = 'sales')          AS has_sales_file,
         bool_or(kind = 'closing_report') AS has_closing_report
  FROM bronze.landed_files            -- listed with glob() on the landing folder
  WHERE business_date = $business_date
  GROUP BY store_id)
SELECT s.store_id, s.city, r.has_sales_file, r.has_closing_report
FROM ref.stores s LEFT JOIN received r USING (store_id)
WHERE s.is_active
  AND NOT (coalesce(r.has_sales_file, false)
           AND coalesce(r.has_closing_report, false));
```

On December 1 it returned one row: store S053, Lyon, both files missing. On November 30, store S121 sold nothing and passed.

**2. Duplicates.** A ticket number is only guaranteed unique *within* a store, so the key is store + ticket + line.

```sql
SELECT store_id, transaction_id, line_no, count(*) AS copies
FROM silver.sales_lines
WHERE business_date = $business_date
GROUP BY store_id, transaction_id, line_no
HAVING count(*) > 1;
```

On December 2 it found 888 lines present in both `S414.parquet` and `S414_resend.parquet`.

**3. Reconciliation, both ways.** What we loaded must match what each store declared, and every loaded store must have a report.

```sql
WITH loaded AS (
  SELECT store_id, currency, count(*) AS n, sum(line_amount) AS revenue
  FROM silver.sales_lines WHERE business_date = $business_date
  GROUP BY ALL),
declared AS (
  SELECT * FROM silver.store_controls WHERE business_date = $business_date)
SELECT coalesce(d.store_id, l.store_id) AS store_id,
       d.total_amount AS declared, l.revenue AS loaded
FROM declared d
FULL OUTER JOIN loaded l ON l.store_id = d.store_id AND l.currency = d.currency
WHERE d.store_id IS NULL                                   -- sales, no report
   OR abs(d.total_amount - coalesce(l.revenue, 0)) > 0.01  -- amounts differ
   OR d.row_count <> coalesce(l.n, 0);                     -- lines differ
```

On December 2, store S414 had declared 211,759.00 USD; we had loaded 423,518.00 USD.

**14 currencies, no conversion in the gate.** Every comparison happens in the currency the store declared: converting first would let exchange rates hide or create gaps. Silver rejects any line whose currency differs from its store's. Gold stays in local currency; a group total in one reporting currency belongs to the BI layer, with a dated exchange-rate table (outside this experiment).

A fourth query compares each country with the same weekday over the last four weeks. It **never blocks**: it raises a business alert.

### Results, layer by layer (November 30, a clean day)

| Layer | Rows | Duration | Result |
|---|---|---|---|
| Bronze: 450 sales files + 450 reports | 381,791 | 1.83 s | raw lines + list of files |
| Silver: typed, validated | 381,791 | 0.42 s | 0 rejected |
| Quality gate: 4 checks | — | 0.29 s | 4 × PASS → **GO** |
| Gold: PostgreSQL | 450 | 0.24 s | one row per store, S121 at zero |

Total 3.07 s, peak memory 273 MB. Medians of three runs; conditions in section 7.

---

## 6. Handling anomalies: Go / No Go

![Quality gate workflow](../docs/images/03_quality_gate_workflow.png)

Three outcomes, all tested:

- **Clean data → GO.** The day is published.
- **Missing or duplicated file → NO GO.** Nothing is published for that day; gold keeps its last certified version.
- **Real sales drop → GO with alert.** On December 3, every French store sold 30 % less. Files complete, totals matched. The day was published with an alert: *France −30.9 % vs the last four Thursdays*.

This is the point. The missing Lyon store moved France's revenue by only −3.2 %: a trend check alone would miss it. **Only completeness separates "the store sold less" from "the store's file is missing".**

**Freshness, shown to the reader.** Keeping the last certified version is not enough: the dashboard must say how old it is. A PostgreSQL view gives the decision layer that date, whatever the BI tool; after the two blocked days it read:

```text
 certified_through | days_waiting
 2026-11-30        | 2026-12-01, 2026-12-02
```

**Observability.** Every decision, every check, its issue count, a sample and its own duration land in a PostgreSQL journal that any BI tool or Grafana can read:

```text
 business_date | decision      | silver_rows | gold_rows
 2026-11-30    | GO            |     381,791 |       450
 2026-12-01    | NO_GO         |     404,136 |         0
 2026-12-02    | NO_GO         |     428,139 |         0
 2026-12-03    | GO_WITH_ALERT |     441,708 |       450
 2026-12-01    | GO            |     404,886 |       450  ← replay
 2026-12-02    | GO            |     427,251 |       450  ← replay
```

**Replay, and replay again.** The store resends its files, the run of that date is cleared, the gate runs again. Publication deletes and rewrites the day in one transaction, so replaying December 2 a second time left gold identical: 450 stores, 427,251 lines, the same revenue to the cent.

![Incident and recovery](../docs/images/04_incident_recovery.png)

**Under Airflow.** The four scenarios above ran from the command line. I then ran the next business day, **December 4**, through the Airflow DAG with the same incident, Lyon missing. The first run ended **failed**, on purpose: publication skipped, visible in red. After the files were resent and the run cleared, it ended in **success**, with 896 more lines: exactly Lyon's.

![Airflow runs](../docs/images/05_airflow_dag_runs.png)

---

## 7. Results

### Without vs with the gate

The same files went through two pipelines.

| Day | Incident | Without gate | With gate |
|---|---|---|---|
| Nov 30 | none (S121 sold nothing) | correct | GO, correct |
| Dec 1 | Lyon files missing | published, **France −3.2 %** | **NO GO**: S053 missing |
| Dec 2 | Los Angeles file sent twice | published, **United States +3.7 %** | **NO GO**: 888 duplicates |
| Dec 3 | real drop in France | published, no alert | GO + **business alert** |

After replay, the gated pipeline published both days with zero error. The other one still shows the wrong figures. Errors of 3 % don't jump out of a chart: that is why they reach the committee.

### What the gate costs

This is the result I find most useful. Same day, 450 stores, growing volume per store:

![What the quality gate costs](../docs/images/01_volume.png)

| Lines per day | Input size | Without gate | With gate | Checks alone | Peak memory |
|---|---|---|---|---|---|
| 381,791 | 23 MB | 2.8 s | 3.1 s | 0.29 s (9 %) | 273 MB |
| 1,911,293 | 112 MB | 6.1 s | 8.0 s | 0.58 s (7 %) | 984 MB |
| 3,821,891 | 224 MB | 11.5 s | 12.7 s | 1.37 s (11 %) | 1.7 GB |
| 9,560,242 | 560 MB | 27.6 s | 30.4 s | 3.28 s (11 %) | 3.2 GB |

At 9.6 million lines, the run grows from 27.6 s to 30.4 s: **about 3 seconds, or 10 %, to stop wrong KPIs from being published.** (The checks alone take 3.3 s; other steps vary slightly between runs.)

The journal's per-check durations also caught my own mistake: a first duplicates check that took 18.8 s and 7.2 GB at 9.6 million lines, fixed by counting first.

### DuckDB vs PostgreSQL, same checks, same data

Silver lines loaded into PostgreSQL 17 with `COPY`. The three blocking checks run on both engines.

![Same checks, two engines](../docs/images/02_duckdb_vs_pg.png)

| Lines | DuckDB | PostgreSQL default | PostgreSQL + 2 indexes | Load (COPY) | Index build |
|---|---|---|---|---|---|
| 381,791 | 0.06 s | 0.72 s | 0.25 s | 1.9 s | 1.5 s |
| 3,821,891 | 0.49 s | 6.96 s | 2.34 s | 13.8 s | 12.2 s |
| 9,560,242 | 1.57 s | 17.1 s | 6.5 s | 28.3 s | 23.3 s |

On these checks, this data and this machine, DuckDB was about **4× faster than an indexed PostgreSQL** and 11× faster without extra indexes; the duplicates check makes almost all the difference. This is not a general ranking: PostgreSQL was not tuned. DuckDB wins by checking the files as they are, with no index to design.

### Measurement conditions

| Figure | What is timed | Runs |
|---|---|---|
| Layer table, cost table and chart | The full pipeline in a new Python process: bronze, silver, 4 checks (the trend check reads history from PostgreSQL), gold | Median of 3; with and without gate alternate |
| DuckDB vs PostgreSQL | The 3 blocking checks only, on data already loaded, in an open connection | Median of 3 per engine |
| Scenarios, journal, Airflow | One run per day, to test decisions, not speed | 1 |

Hence 0.29 s for the gate in the cost table (4 checks, one PostgreSQL read) and 0.06 s in the comparison (3 checks, warm connection).

Machine: Intel Core i7-13700H (20 logical cores), 64 GB RAM, Windows 11. Python 3.12.10, DuckDB 2.0.1 and PostgreSQL 17.11 (Docker, WSL 2), both with default settings. Airflow 3.4.0 in Docker: a full DAG run took 26–30 s, slower than natively because the container reads a mounted Windows folder.

---

## 8. Conclusion: when DuckDB is the right gate

DuckDB fits a quality gate when data arrives as **files** and must be checked **before** loading, at the scale of a **business day** (millions of lines, not billions), with checks in **plain SQL** and **no extra server**.

I would choose differently when many processes must write at once, when data already lives in a cloud warehouse, or when checks need the full history of a very large platform.

What I keep from this experiment is not a speed record but a habit: **never publish a KPI that hasn't been checked against what the source declared, and always show how fresh it is.** DuckDB makes that habit cheap.

Code, data generator, tests, Airflow DAG, draw.io sources and the raw results behind every chart: **[github.com/cnanaj-wq/duckdb-quality-gate](https://github.com/cnanaj-wq/duckdb-quality-gate)**

---

*Stores, sales and incidents are fictional and reproducible. Measurements are real, taken on the machine described above; yours will vary.*

**Tags:** DuckDB · Data Engineering · Data Quality · Apache Airflow · Business Intelligence
