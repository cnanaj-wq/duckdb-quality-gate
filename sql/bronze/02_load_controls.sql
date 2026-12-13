-- Bronze: closing reports (one per store and day: number of lines and total amount)
DELETE FROM bronze.store_controls WHERE business_date = $business_date;

INSERT INTO bronze.store_controls
SELECT $business_date, store_id, row_count, total_amount, currency, filename, current_timestamp
FROM read_csv('{controls_dir}/*.csv', all_varchar = true, filename = true);
