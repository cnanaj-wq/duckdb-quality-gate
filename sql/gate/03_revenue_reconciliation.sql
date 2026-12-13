-- Check 3 - Revenue reconciliation, in both directions and in each store's own currency:
--   * a closing report whose lines or amount differ from what was loaded;
--   * loaded sales with no closing report to match them.
-- No currency conversion here: amounts are compared in the currency the store declared.
WITH loaded AS (
    SELECT store_id, currency, count(*) AS row_count, sum(line_amount) AS revenue
    FROM silver.sales_lines
    WHERE business_date = $business_date
    GROUP BY store_id, currency
),
declared AS (
    SELECT store_id, currency, row_count, total_amount
    FROM silver.store_controls
    WHERE business_date = $business_date
)
SELECT coalesce(d.store_id, l.store_id) AS store_id,
       coalesce(d.currency, l.currency) AS currency,
       d.total_amount                   AS declared_revenue,
       coalesce(l.revenue, 0)           AS loaded_revenue,
       d.row_count                      AS declared_rows,
       coalesce(l.row_count, 0)         AS loaded_rows,
       CASE WHEN d.store_id IS NULL THEN 'sales without closing report'
            ELSE 'loaded data differs from closing report' END AS issue
FROM declared AS d
FULL OUTER JOIN loaded AS l ON l.store_id = d.store_id AND l.currency = d.currency
WHERE d.store_id IS NULL
   OR abs(d.total_amount - coalesce(l.revenue, 0)) > 0.01
   OR d.row_count <> coalesce(l.row_count, 0)
ORDER BY store_id;
