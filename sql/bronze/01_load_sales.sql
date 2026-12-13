-- Bronze: files are loaded as they are (text columns), with the name of the source file.
-- CSV and Parquet files of the same day are read in one query.
DELETE FROM bronze.sales_lines WHERE business_date = $business_date;

INSERT INTO bronze.sales_lines
SELECT $business_date, transaction_id, line_no, store_id, sold_at, product_id, quantity,
       unit_price, line_amount, currency, payment_method, filename, current_timestamp
FROM (
    SELECT * FROM read_csv('{sales_dir}/*.csv', all_varchar = true, filename = true)
    UNION ALL BY NAME
    SELECT * REPLACE (CAST(line_no AS VARCHAR) AS line_no, CAST(sold_at AS VARCHAR) AS sold_at,
                      CAST(quantity AS VARCHAR) AS quantity, CAST(unit_price AS VARCHAR) AS unit_price,
                      CAST(line_amount AS VARCHAR) AS line_amount)
    FROM read_parquet('{sales_dir}/*.parquet', filename = true)
);
