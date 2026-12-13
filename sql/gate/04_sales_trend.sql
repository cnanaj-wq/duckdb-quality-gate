-- Check 4 - Business trend (non-blocking): compare each country with the average
-- of the same weekday over the last four published weeks.
WITH today AS (
    SELECT s.country, l.currency, sum(l.line_amount) AS revenue
    FROM silver.sales_lines AS l
    JOIN ref.stores AS s USING (store_id)
    WHERE l.business_date = $business_date
    GROUP BY ALL
),
baseline AS (
    SELECT country, currency, avg(revenue) AS revenue, count(*) AS weeks
    FROM pg.gold.v_daily_country_sales
    WHERE business_date IN ($business_date - 7, $business_date - 14,
                            $business_date - 21, $business_date - 28)
    GROUP BY ALL
)
SELECT t.country, t.currency,
       round(t.revenue, 2)                        AS revenue_today,
       round(b.revenue, 2)                        AS revenue_baseline,
       round(100 * (t.revenue / b.revenue - 1), 1) AS change_pct
FROM today AS t
JOIN baseline AS b USING (country, currency)
WHERE t.revenue < (1 - $alert_threshold) * b.revenue
ORDER BY change_pct;
