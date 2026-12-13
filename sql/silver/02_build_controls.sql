DELETE FROM silver.store_controls WHERE business_date = $business_date;

INSERT INTO silver.store_controls
SELECT business_date, store_id, CAST(row_count AS INTEGER),
       CAST(total_amount AS DECIMAL(18,2)), currency
FROM bronze.store_controls
WHERE business_date = $business_date;
