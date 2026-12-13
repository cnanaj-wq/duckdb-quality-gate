-- Gold: publish the day to PostgreSQL in one transaction (all or nothing).
-- Runs only after a GO decision; otherwise the last validated version stays in place.
BEGIN TRANSACTION;

DELETE FROM pg.gold.daily_store_sales WHERE business_date = $business_date;

INSERT INTO pg.gold.daily_store_sales
    (business_date, store_id, currency, tickets, lines, revenue, run_id, published_at)
-- One row per store that closed its day, from its closing report: a store with zero sales
-- is published with 0 (shown on the dashboard), not left out.
SELECT c.business_date, c.store_id, c.currency,
       count(DISTINCT l.transaction_id), count(l.transaction_id), coalesce(sum(l.line_amount), 0),
       $run_id, current_timestamp
FROM silver.store_controls AS c
LEFT JOIN silver.sales_lines AS l
       ON l.business_date = c.business_date AND l.store_id = c.store_id AND l.currency = c.currency
WHERE c.business_date = $business_date
GROUP BY c.business_date, c.store_id, c.currency;

DELETE FROM pg.ops.publication_status WHERE business_date = $business_date;
INSERT INTO pg.ops.publication_status VALUES ($business_date, $run_id, $decision, current_timestamp);

COMMIT;
