-- Illustrative PostgreSQL mart query; adapt table/column names to the deployed schema.
WITH product_sales AS (
  SELECT product_id,
         SUM(quantity) AS net_quantity,
         SUM(revenue) AS net_revenue,
         SUM(cost) AS net_cogs,
         SUM(revenue - cost) AS gross_profit
  FROM fact_sales
  WHERE sale_date >= CURRENT_DATE - INTERVAL '12 months'
  GROUP BY product_id
)
SELECT p.product_id, p.product_name, p.category,
       s.net_quantity, s.net_revenue, s.net_cogs, s.gross_profit,
       ROUND(100.0 * s.gross_profit / NULLIF(s.net_revenue, 0), 2) AS gross_margin_pct,
       DENSE_RANK() OVER (ORDER BY s.net_revenue DESC) AS revenue_rank
FROM product_sales s
JOIN dim_product p USING (product_id)
ORDER BY s.net_revenue DESC;
