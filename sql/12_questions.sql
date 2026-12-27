-- Parameter conventions: :launch_date is DATE '2026-09-28'.
-- Delivered orders exclude test and duplicate rows by construction in analytics.clean_orders_delivered.

-- Q1. Clean delivered orders over all 16 weeks.
SELECT COUNT(*) AS delivered_orders
FROM analytics.clean_orders_delivered;

-- Q2. Net GMV by city since launch; refund rows are negative and linked to parent orders.
WITH refund_by_parent AS (
    SELECT parent_order_id, SUM(refund_gmv) AS refund_gmv
    FROM analytics.clean_orders_refunds
    GROUP BY parent_order_id
)
SELECT o.city, SUM(o.gmv) + COALESCE(SUM(r.refund_gmv), 0) AS net_gmv
FROM analytics.clean_orders_delivered o
LEFT JOIN refund_by_parent r
    ON r.parent_order_id = o.order_id
WHERE o.order_date >= :launch_date
GROUP BY o.city
ORDER BY net_gmv DESC;

-- Q3. Night share among cleaned delivered orders since launch.
SELECT
    100.0 * COUNT(*) FILTER (WHERE is_night) / NULLIF(COUNT(*), 0) AS night_order_share_pct
FROM analytics.clean_orders_delivered
WHERE order_date >= :launch_date;

-- Q4. GMV AOV for night/day delivered orders since launch.
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
       AVG(gmv) AS average_order_value
FROM analytics.clean_orders_delivered
WHERE order_date >= :launch_date
GROUP BY is_night
ORDER BY is_night DESC;

-- Q5. On-time rate for night/day delivered orders since launch.
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS segment,
       100.0 * AVG((delivered_minutes <= promised_minutes)::INT) AS on_time_pct
FROM analytics.clean_orders_delivered
WHERE order_date >= :launch_date
GROUP BY is_night
ORDER BY is_night DESC;

-- Q6. Contribution per order. Net revenue uses the cost sheet definition:
-- 22% of (GMV - discount + refund GMV) plus delivery fee.
-- Fixed costs include every night-enabled store-night, including zero-order nights.
WITH night_fixed AS (
    SELECT COALESCE(SUM(fixed_store_cost), 0) AS fixed_cost
    FROM analytics.clean_store_nights
    WHERE night_date >= :launch_date
),
order_contribution AS (
    SELECT
        CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS segment,
        o.order_id,
        o.gmv,
        o.discount,
        o.delivery_fee,
        o.rider_cost,
        o.packaging_cost,
        COALESCE(SUM(r.refund_gmv), 0) AS refund_gmv,
        o.is_night
    FROM analytics.clean_orders_delivered o
    LEFT JOIN analytics.clean_orders_refunds r
        ON r.parent_order_id = o.order_id
    WHERE o.order_date >= :launch_date
    GROUP BY o.order_id
)
SELECT
    segment,
    COUNT(*) AS delivered_orders,
    (
        SUM(0.22 * (gmv - discount + refund_gmv) + delivery_fee
            - rider_cost - packaging_cost)
        - CASE WHEN segment = 'Night' THEN (SELECT fixed_cost FROM night_fixed) ELSE 0 END
    ) / NULLIF(COUNT(*), 0) AS contribution_margin_per_order
FROM order_contribution
GROUP BY segment
ORDER BY segment;

-- Q7. City with the lowest fixed-cost-adjusted contribution per night order.
WITH night_city AS (
    SELECT city, COUNT(*) AS order_count,
           SUM(variable_contribution) AS variable_contribution
    FROM analytics.clean_orders_delivered
    WHERE order_date >= :launch_date AND is_night
    GROUP BY city
),
fixed_city AS (
    SELECT city, SUM(fixed_store_cost) AS fixed_store_cost
    FROM analytics.clean_store_nights
    WHERE night_date >= :launch_date
    GROUP BY city
)
SELECT n.city,
       (n.variable_contribution - COALESCE(f.fixed_store_cost, 0))
           / NULLIF(n.order_count, 0) AS contribution_per_night_order
FROM night_city n
LEFT JOIN fixed_city f ON f.city = n.city
ORDER BY contribution_per_night_order
LIMIT 1;

-- Q8. Night repeat rate among customers with at least one night order.
WITH per_customer AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM analytics.clean_orders_delivered
    WHERE order_date >= :launch_date AND is_night
    GROUP BY customer_id
)
SELECT 100.0 * COUNT(*) FILTER (WHERE night_orders >= 2)
       / NULLIF(COUNT(*), 0) AS night_repeat_rate_pct
FROM per_customer;

-- Q9. Refunded GMV / GMV by parent order segment.
WITH refund_by_parent AS (
    SELECT parent_order_id, SUM(refund_gmv) AS refund_gmv
    FROM analytics.clean_orders_refunds
    GROUP BY parent_order_id
)
SELECT CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS segment,
       100.0 * ABS(COALESCE(SUM(r.refund_gmv), 0))
       / NULLIF(SUM(o.gmv), 0) AS refund_rate_pct
FROM analytics.clean_orders_delivered o
LEFT JOIN refund_by_parent r
    ON r.parent_order_id = o.order_id
WHERE o.order_date >= :launch_date
GROUP BY o.is_night
ORDER BY o.is_night DESC;

-- Q10. Raw duplicate order/status rows (includes rows later excluded as tests).
SELECT COUNT(*) - COUNT(DISTINCT (order_id, status)) AS duplicate_rows_removed
FROM raw.orders;

-- Q11. Raw timestamps explicitly suffixed with Z (UTC).
SELECT COUNT(*) AS utc_timestamp_rows
FROM raw.orders
WHERE RIGHT(created_at_raw, 1) = 'Z';

-- Q12. Night orders per assigned user and relative treatment lift; zero-order assigned users remain.
WITH user_orders AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM analytics.clean_orders_delivered
    WHERE order_date >= :launch_date AND is_night
    GROUP BY customer_id
),
group_means AS (
    SELECT a.experiment_group,
           AVG(COALESCE(o.night_orders, 0)) AS night_orders_per_assigned_user,
           COUNT(*) AS assigned_users
    FROM analytics.dim_experiment_assignment a
    LEFT JOIN user_orders o ON o.customer_id = a.customer_id
    GROUP BY a.experiment_group
)
SELECT
    MAX(night_orders_per_assigned_user)
        FILTER (WHERE experiment_group = 'free_delivery') AS free_delivery_orders_per_user,
    MAX(night_orders_per_assigned_user)
        FILTER (WHERE experiment_group = 'control') AS control_orders_per_user,
    100.0 * (
        MAX(night_orders_per_assigned_user)
            FILTER (WHERE experiment_group = 'free_delivery')
        / NULLIF(MAX(night_orders_per_assigned_user)
            FILTER (WHERE experiment_group = 'control'), 0) - 1
    ) AS relative_lift_pct
FROM group_means;
