-- Silver: typed and validated lines. Invalid lines go to silver.rejected_lines.
DELETE FROM silver.sales_lines WHERE business_date = $business_date;
DELETE FROM silver.rejected_lines WHERE business_date = $business_date;

CREATE OR REPLACE TEMP TABLE typed AS
SELECT b.business_date, b.transaction_id, TRY_CAST(b.line_no AS INTEGER) AS line_no, b.store_id,
       TRY_CAST(b.sold_at AS TIMESTAMP) AS sold_at, b.product_id,
       TRY_CAST(b.quantity AS INTEGER) AS quantity,
       TRY_CAST(b.unit_price AS DECIMAL(18,2)) AS unit_price,
       TRY_CAST(b.line_amount AS DECIMAL(18,2)) AS line_amount,
       b.currency, b.payment_method, b.source_file,
       CASE
           WHEN s.store_id IS NULL THEN 'unknown store'
           WHEN b.currency <> s.currency THEN 'currency differs from store currency'
           WHEN TRY_CAST(b.line_amount AS DECIMAL(18,2)) IS NULL
             OR TRY_CAST(b.quantity AS INTEGER) IS NULL
             OR TRY_CAST(b.sold_at AS TIMESTAMP) IS NULL THEN 'invalid value'
           WHEN TRY_CAST(b.sold_at AS TIMESTAMP)::DATE <> b.business_date THEN 'sale outside business date'
       END AS reject_reason
FROM bronze.sales_lines b
LEFT JOIN ref.stores s ON s.store_id = b.store_id
WHERE b.business_date = $business_date;

INSERT INTO silver.sales_lines
SELECT * EXCLUDE (reject_reason) FROM typed WHERE reject_reason IS NULL;

INSERT INTO silver.rejected_lines
SELECT business_date, transaction_id, CAST(line_no AS VARCHAR), store_id, reject_reason, source_file
FROM typed WHERE reject_reason IS NOT NULL;
