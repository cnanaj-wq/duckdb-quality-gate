-- Check 1 - Completeness: every active store sends two files a day, its sales file and
-- its closing report. Checked on the files received, so a store with zero sales passes.
WITH received AS (
    SELECT store_id,
           bool_or(kind = 'sales')          AS has_sales_file,
           bool_or(kind = 'closing_report') AS has_closing_report
    FROM bronze.landed_files
    WHERE business_date = $business_date
    GROUP BY store_id
)
SELECT s.store_id, s.store_name, s.city, s.country,
       NOT coalesce(r.has_sales_file, false)     AS sales_file_missing,
       NOT coalesce(r.has_closing_report, false) AS closing_report_missing
FROM ref.stores AS s
LEFT JOIN received AS r USING (store_id)
WHERE s.is_active
  AND NOT (coalesce(r.has_sales_file, false) AND coalesce(r.has_closing_report, false))
ORDER BY s.store_id;
