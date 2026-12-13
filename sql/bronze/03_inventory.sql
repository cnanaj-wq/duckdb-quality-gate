-- Bronze: inventory of the files received today, read from the landing folder itself.
-- Completeness is checked on files, not on rows: a store that sold nothing still sends
-- an empty sales file and a closing report with 0 lines.
DELETE FROM bronze.landed_files WHERE business_date = $business_date;

INSERT INTO bronze.landed_files
SELECT $business_date, kind, file, regexp_extract(file, '(S[0-9]+)[^/\\]*$', 1), current_timestamp
FROM (
    SELECT 'sales' AS kind, file FROM glob('{sales_dir}/*')
    UNION ALL
    SELECT 'closing_report' AS kind, file FROM glob('{controls_dir}/*')
);
