CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS raw.orders (
    raw_row_id BIGINT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    rider_id TEXT NOT NULL,
    city_raw TEXT NOT NULL,
    created_at_raw TEXT NOT NULL,
    source_system TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DELIVERED', 'REFUNDED', 'CANCELLED')),
    gmv NUMERIC(14, 2) NOT NULL,
    discount NUMERIC(14, 2) NOT NULL,
    delivery_fee NUMERIC(14, 2) NOT NULL,
    promo_code TEXT,
    promised_minutes INTEGER NOT NULL,
    delivered_minutes NUMERIC(8, 2),
    is_test BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.customers (
    customer_id TEXT PRIMARY KEY,
    city_raw TEXT NOT NULL,
    signup_date DATE
);

CREATE TABLE IF NOT EXISTS raw.stores (
    store_id TEXT PRIMARY KEY,
    city_raw TEXT NOT NULL,
    night_enabled BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.riders (
    rider_id TEXT PRIMARY KEY,
    city_raw TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.experiment_assignment (
    customer_id TEXT PRIMARY KEY,
    experiment_group TEXT NOT NULL,
    assigned_at DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.cost_rider_by_hour (
    hour SMALLINT PRIMARY KEY,
    rider_cost_per_order NUMERIC(10, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_customers (
    customer_id TEXT PRIMARY KEY,
    city TEXT NOT NULL,
    signup_date DATE
);

CREATE TABLE IF NOT EXISTS analytics.dim_stores (
    store_id TEXT PRIMARY KEY,
    city TEXT NOT NULL,
    night_enabled BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_riders (
    rider_id TEXT PRIMARY KEY,
    city TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_experiment_assignment (
    customer_id TEXT PRIMARY KEY REFERENCES analytics.dim_customers(customer_id),
    experiment_group TEXT NOT NULL CHECK (
        experiment_group IN ('free_delivery', 'control')
    ),
    assigned_at DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.dim_rider_cost_by_hour (
    hour SMALLINT PRIMARY KEY CHECK (hour BETWEEN 0 AND 23),
    rider_cost_per_order NUMERIC(10, 2) NOT NULL CHECK (rider_cost_per_order >= 0)
);

CREATE TABLE IF NOT EXISTS analytics.clean_orders_delivered (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES analytics.dim_customers(customer_id),
    store_id TEXT NOT NULL REFERENCES analytics.dim_stores(store_id),
    rider_id TEXT NOT NULL REFERENCES analytics.dim_riders(rider_id),
    city TEXT NOT NULL,
    created_at_ist TIMESTAMP NOT NULL,
    order_date DATE NOT NULL,
    order_hour SMALLINT NOT NULL CHECK (order_hour BETWEEN 0 AND 23),
    is_night BOOLEAN NOT NULL,
    gmv NUMERIC(14, 2) NOT NULL,
    discount NUMERIC(14, 2) NOT NULL,
    delivery_fee NUMERIC(14, 2) NOT NULL,
    promised_minutes INTEGER NOT NULL,
    delivered_minutes NUMERIC(8, 2) NOT NULL,
    refund_gmv NUMERIC(14, 2) NOT NULL DEFAULT 0,
    rider_cost NUMERIC(10, 2) NOT NULL,
    packaging_cost NUMERIC(10, 2) NOT NULL,
    net_revenue NUMERIC(16, 4) NOT NULL,
    variable_contribution NUMERIC(16, 4) NOT NULL,
    source_system TEXT NOT NULL,
    CHECK (is_night = (order_hour BETWEEN 0 AND 3))
);

CREATE TABLE IF NOT EXISTS analytics.clean_orders_refunds (
    refund_order_id TEXT PRIMARY KEY,
    parent_order_id TEXT NOT NULL REFERENCES analytics.clean_orders_delivered(order_id),
    customer_id TEXT NOT NULL REFERENCES analytics.dim_customers(customer_id),
    store_id TEXT NOT NULL REFERENCES analytics.dim_stores(store_id),
    city TEXT NOT NULL,
    refund_created_at_ist TIMESTAMP NOT NULL,
    refund_gmv NUMERIC(14, 2) NOT NULL CHECK (refund_gmv <= 0),
    source_system TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.clean_orders_cancelled (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES analytics.dim_customers(customer_id),
    store_id TEXT NOT NULL REFERENCES analytics.dim_stores(store_id),
    rider_id TEXT NOT NULL REFERENCES analytics.dim_riders(rider_id),
    city TEXT NOT NULL,
    created_at_ist TIMESTAMP NOT NULL,
    gmv NUMERIC(14, 2) NOT NULL,
    source_system TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analytics.clean_store_nights (
    store_id TEXT NOT NULL REFERENCES analytics.dim_stores(store_id),
    city TEXT NOT NULL,
    night_date DATE NOT NULL,
    delivered_night_orders INTEGER NOT NULL CHECK (delivered_night_orders >= 0),
    fixed_store_cost NUMERIC(14, 2) NOT NULL CHECK (fixed_store_cost >= 0),
    PRIMARY KEY (store_id, night_date)
);

CREATE TABLE IF NOT EXISTS analytics.dataset_runs (
    dataset_fingerprint TEXT PRIMARY KEY,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    raw_order_rows BIGINT NOT NULL,
    delivered_rows BIGINT NOT NULL,
    refund_rows BIGINT NOT NULL,
    cancelled_rows BIGINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_raw_orders_order_status
    ON raw.orders (order_id, status);
CREATE INDEX IF NOT EXISTS idx_clean_delivered_date_city
    ON analytics.clean_orders_delivered (order_date, city);
CREATE INDEX IF NOT EXISTS idx_clean_delivered_night_hour
    ON analytics.clean_orders_delivered (is_night, order_hour);
CREATE INDEX IF NOT EXISTS idx_clean_delivered_customer_date
    ON analytics.clean_orders_delivered (customer_id, order_date);
CREATE INDEX IF NOT EXISTS idx_clean_refunds_parent
    ON analytics.clean_orders_refunds (parent_order_id);
CREATE INDEX IF NOT EXISTS idx_clean_store_nights_date_city
    ON analytics.clean_store_nights (night_date, city);

CREATE OR REPLACE VIEW analytics.v_orders_with_experiment AS
SELECT
    o.*,
    a.experiment_group
FROM analytics.clean_orders_delivered o
LEFT JOIN analytics.dim_experiment_assignment a
    ON a.customer_id = o.customer_id;
