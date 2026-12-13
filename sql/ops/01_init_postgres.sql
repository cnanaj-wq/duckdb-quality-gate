-- PostgreSQL: gold layer read by the decision layer (target BI tool: Power BI), plus the run journal
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS gold.daily_store_sales (
    business_date DATE NOT NULL,
    store_id      VARCHAR(10) NOT NULL,
    currency      CHAR(3) NOT NULL,
    tickets       INTEGER NOT NULL,
    lines         INTEGER NOT NULL,
    revenue       NUMERIC(18,2) NOT NULL,
    run_id        VARCHAR(40) NOT NULL,
    published_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (business_date, store_id));

CREATE TABLE IF NOT EXISTS ops.quality_runs (
    run_id        VARCHAR(40) PRIMARY KEY,
    business_date DATE NOT NULL,
    mode          VARCHAR(10) NOT NULL,      -- gate / no_gate
    decision      VARCHAR(20) NOT NULL,      -- GO / GO_WITH_ALERT / NO_GO / PUBLISHED_UNCHECKED
    started_at    TIMESTAMPTZ NOT NULL,
    ended_at      TIMESTAMPTZ NOT NULL,
    bronze_rows   BIGINT, silver_rows BIGINT, rejected_rows BIGINT, gold_rows BIGINT,
    duration_s    NUMERIC(10,3),
    gate_s        NUMERIC(10,3),
    peak_memory_mb NUMERIC(10,1));

CREATE TABLE IF NOT EXISTS ops.quality_checks (
    run_id     VARCHAR(40) NOT NULL REFERENCES ops.quality_runs(run_id),
    check_name VARCHAR(40) NOT NULL,
    status     VARCHAR(10) NOT NULL,          -- PASS / WARN / FAIL
    blocking   BOOLEAN NOT NULL,
    issues     INTEGER NOT NULL,
    details    TEXT,
    PRIMARY KEY (run_id, check_name));

-- One row per published day: the last validated version stays in gold until a new GO
CREATE TABLE IF NOT EXISTS ops.publication_status (
    business_date DATE PRIMARY KEY,
    run_id        VARCHAR(40) NOT NULL,
    decision      VARCHAR(20) NOT NULL,
    published_at  TIMESTAMPTZ NOT NULL);

CREATE TABLE IF NOT EXISTS gold.dim_store (
    store_id VARCHAR(10) PRIMARY KEY, store_name VARCHAR(60), city VARCHAR(60),
    country VARCHAR(60), currency CHAR(3), is_active BOOLEAN);

-- What the dashboards read: revenue per day, country and currency
CREATE OR REPLACE VIEW gold.v_daily_country_sales AS
SELECT g.business_date, s.country, g.currency, sum(g.revenue) AS revenue,
       sum(g.tickets) AS tickets, count(*) AS stores_reporting
FROM gold.daily_store_sales g
JOIN gold.dim_store s USING (store_id)
GROUP BY g.business_date, s.country, g.currency;

-- Status of each business day for the dashboards: latest gate decision and what gold holds
CREATE OR REPLACE VIEW ops.v_day_status AS
WITH latest AS (
    SELECT DISTINCT ON (business_date) business_date, run_id, decision, ended_at
    FROM ops.quality_runs
    ORDER BY business_date, ended_at DESC)
SELECT l.business_date, l.decision AS latest_decision, l.ended_at AS latest_run_at,
       p.run_id AS published_run_id, p.published_at,
       (p.business_date IS NOT NULL) AS published
FROM latest l
LEFT JOIN ops.publication_status p USING (business_date);

-- Freshness banner: data is certified up to the day before the first blocked day
CREATE OR REPLACE VIEW gold.v_data_freshness AS
SELECT coalesce(min(business_date) FILTER (WHERE NOT published) - 1,
                max(business_date) FILTER (WHERE published))       AS certified_through,
       max(published_at)                                           AS last_published_at,
       string_agg(business_date::text, ', ' ORDER BY business_date)
           FILTER (WHERE NOT published)                            AS days_waiting
FROM ops.v_day_status;
