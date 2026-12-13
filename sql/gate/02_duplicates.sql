-- Check 2 - Duplicates: a ticket line must appear only once.
-- Ticket numbers are only guaranteed unique within a store, so the key is
-- (store_id, transaction_id, line_no).
-- Count first (cheap), then list the source files only for the duplicated lines.
WITH copies AS (
    SELECT store_id, transaction_id, line_no, count(*) AS copies
    FROM silver.sales_lines
    WHERE business_date = $business_date
    GROUP BY store_id, transaction_id, line_no
    HAVING count(*) > 1
)
SELECT c.store_id, c.transaction_id, c.line_no, c.copies,
       list(DISTINCT l.source_file) AS files
FROM copies AS c
JOIN silver.sales_lines AS l USING (store_id, transaction_id, line_no)
WHERE l.business_date = $business_date
GROUP BY c.store_id, c.transaction_id, c.line_no, c.copies;
