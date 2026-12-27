#!/usr/bin/env python
"""Idempotently load preserved source rows and cleaned analytics into PostgreSQL."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2

from scripts.analyze_zippto import _city_name, load_and_clean


ROOT = Path(__file__).resolve().parents[1]


def _fingerprint(data_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(data_dir.glob("*")):
        if path.is_file() and path.suffix.lower() in {".csv", ".json"}:
            digest.update(path.name.encode("utf-8"))
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
    return digest.hexdigest()


def _raw_orders_frame(raw_source: pd.DataFrame) -> pd.DataFrame:
    return raw_source.rename(
        columns={"created_at": "created_at_raw", "_raw_row": "raw_row_id"}
    )[
        [
            "raw_row_id", "order_id", "customer_id", "store_id", "rider_id",
            "city_raw", "created_at_raw", "source_system", "status", "gmv",
            "discount", "delivery_fee", "promo_code", "promised_minutes",
            "delivered_minutes", "is_test",
        ]
    ].copy()


def _refunds_frame(refund_source: pd.DataFrame) -> pd.DataFrame:
    refunds = refund_source.copy()
    refunds["city"] = refunds["parent_city"]
    return refunds.rename(columns={"order_id": "refund_order_id"})[
        [
            "refund_order_id", "parent_order_id", "customer_id", "store_id",
            "city", "created_at_ist", "refund_gmv", "source_system",
        ]
    ].rename(columns={"created_at_ist": "refund_created_at_ist"})


def _dataframes(data_dir: Path) -> dict[str, pd.DataFrame]:
    frames, _ = load_and_clean(data_dir)
    raw_orders = _raw_orders_frame(frames["raw"])

    customer_source = pd.read_csv(data_dir / "customers.csv", encoding="utf-8-sig")
    store_source = pd.read_csv(data_dir / "stores.csv", encoding="utf-8-sig")
    rider_source = pd.read_csv(data_dir / "riders.csv", encoding="utf-8-sig")
    assignment_source = pd.read_csv(
        data_dir / "experiment_assignment.csv", encoding="utf-8-sig"
    )
    rider_cost_source = pd.read_csv(
        data_dir / "cost_rider_by_hour.csv", encoding="utf-8-sig"
    )

    raw_customers = customer_source.rename(columns={"city": "city_raw"})
    raw_stores = store_source.rename(columns={"city": "city_raw"})
    raw_riders = rider_source.rename(columns={"city": "city_raw"})
    raw_assignments = assignment_source
    raw_costs = rider_cost_source

    analytics_customers = customer_source.copy()
    analytics_customers["city"] = _city_name(analytics_customers["city"])
    analytics_stores = store_source.copy()
    analytics_stores["city"] = _city_name(analytics_stores["city"])
    analytics_riders = rider_source.copy()
    analytics_riders["city"] = _city_name(analytics_riders["city"])
    for filename, dimension in (
        ("customers.csv", analytics_customers),
        ("stores.csv", analytics_stores),
        ("riders.csv", analytics_riders),
    ):
        if dimension["city"].isna().any():
            raise ValueError(f"{filename} contains city values that cannot be normalized.")

    delivered = frames["delivered"]
    delivered_rows = delivered[
        [
            "order_id", "customer_id", "store_id", "rider_id", "city",
            "created_at_ist", "order_date", "order_hour", "is_night", "gmv",
            "discount", "delivery_fee", "promised_minutes", "delivered_minutes",
            "refund_gmv", "rider_cost", "packaging_cost", "net_revenue",
            "variable_contribution", "source_system",
        ]
    ].copy()
    delivered_rows["order_date"] = delivered_rows["order_date"].dt.date

    refunds = _refunds_frame(frames["refunds"])

    cancelled = frames["cancelled"][
        [
            "order_id", "customer_id", "store_id", "rider_id", "city",
            "created_at_ist", "gmv", "source_system",
        ]
    ].copy()

    store_nights = frames["store_nights"].copy()
    store_nights["night_date"] = store_nights["night_date"].dt.date

    return {
        "raw.orders": raw_orders,
        "raw.customers": raw_customers,
        "raw.stores": raw_stores,
        "raw.riders": raw_riders,
        "raw.experiment_assignment": raw_assignments,
        "raw.cost_rider_by_hour": raw_costs,
        "analytics.dim_customers": analytics_customers,
        "analytics.dim_stores": analytics_stores,
        "analytics.dim_riders": analytics_riders,
        "analytics.dim_experiment_assignment": assignment_source,
        "analytics.dim_rider_cost_by_hour": rider_cost_source,
        "analytics.clean_orders_delivered": delivered_rows,
        "analytics.clean_orders_refunds": refunds,
        "analytics.clean_orders_cancelled": cancelled,
        "analytics.clean_store_nights": store_nights[
            ["store_id", "city", "night_date", "delivered_night_orders", "fixed_store_cost"]
        ],
    }


TABLE_KEYS = {
    "raw.orders": ["raw_row_id"],
    "raw.customers": ["customer_id"],
    "raw.stores": ["store_id"],
    "raw.riders": ["rider_id"],
    "raw.experiment_assignment": ["customer_id"],
    "raw.cost_rider_by_hour": ["hour"],
    "analytics.dim_customers": ["customer_id"],
    "analytics.dim_stores": ["store_id"],
    "analytics.dim_riders": ["rider_id"],
    "analytics.dim_experiment_assignment": ["customer_id"],
    "analytics.dim_rider_cost_by_hour": ["hour"],
    "analytics.clean_orders_delivered": ["order_id"],
    "analytics.clean_orders_refunds": ["refund_order_id"],
    "analytics.clean_orders_cancelled": ["order_id"],
    "analytics.clean_store_nights": ["store_id", "night_date"],
}


def _create_schema(connection) -> None:
    schema_file = (ROOT / "sql" / "schema.sql").read_text(encoding="utf-8")
    with connection.cursor() as cursor:
        cursor.execute(schema_file)


def _load_frame(connection, table: str, frame: pd.DataFrame) -> None:
    columns = list(frame.columns)
    staging_table = "stage_" + table.replace(".", "_")
    quoted_columns = ", ".join(f'"{column}"' for column in columns)
    key_columns = TABLE_KEYS[table]
    quoted_keys = ", ".join(f'"{key}"' for key in key_columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"CREATE TEMP TABLE {staging_table} "
            f"(LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP"
        )
        buffer = io.StringIO()
        frame.to_csv(
            buffer,
            index=False,
            header=False,
            na_rep=r"\N",
            date_format="%Y-%m-%d %H:%M:%S",
            lineterminator="\n",
        )
        buffer.seek(0)
        cursor.copy_expert(
            f"COPY {staging_table} ({quoted_columns}) FROM STDIN "
            "WITH (FORMAT CSV, NULL '\\N')",
            buffer,
        )
        cursor.execute(
            f"INSERT INTO {table} ({quoted_columns}) "
            f"SELECT {quoted_columns} FROM {staging_table} "
            f"ON CONFLICT ({quoted_keys}) DO NOTHING"
        )
        if cursor.rowcount != len(frame):
            raise RuntimeError(
                f"{table}: expected {len(frame)} inserts, observed {cursor.rowcount}; "
                "refusing a partial or mixed dataset load."
            )


def ingest(data_dir: Path) -> None:
    url = os.environ.get("ZIPPTO_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "Set ZIPPTO_DATABASE_URL (or DATABASE_URL) to the PostgreSQL connection URL."
        )
    fingerprint = _fingerprint(data_dir)
    frames = _dataframes(data_dir)
    expected = {table: len(frame) for table, frame in frames.items()}
    with psycopg2.connect(url) as connection:
        connection.autocommit = False
        _create_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT dataset_fingerprint FROM analytics.dataset_runs LIMIT 1"
            )
            previous = cursor.fetchone()
            if previous:
                if previous[0] == fingerprint:
                    print("This exact dataset fingerprint has already been ingested; no-op.")
                    return
                raise RuntimeError(
                    "A different dataset is already present. The loader will not overwrite "
                    "or mix data; use an explicit reviewed database migration for replacement."
                )

        for table, frame in frames.items():
            _load_frame(connection, table, frame)

        with connection.cursor() as cursor:
            for table, expected_count in expected.items():
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                actual_count = cursor.fetchone()[0]
                if actual_count != expected_count:
                    raise RuntimeError(
                        f"{table} row-count mismatch: expected {expected_count}, got {actual_count}"
                    )
            cursor.execute(
                """
                INSERT INTO analytics.dataset_runs
                    (dataset_fingerprint, raw_order_rows, delivered_rows, refund_rows, cancelled_rows)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    fingerprint,
                    expected["raw.orders"],
                    expected["analytics.clean_orders_delivered"],
                    expected["analytics.clean_orders_refunds"],
                    expected["analytics.clean_orders_cancelled"],
                ),
            )
        connection.commit()
    print("PostgreSQL ingestion committed and all target row counts reconciled.")
    for table, count in expected.items():
        print(f"{table}: {count:,}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.data_dir.is_dir():
        raise FileNotFoundError(f"Dataset directory does not exist: {args.data_dir}")
    ingest(args.data_dir)


if __name__ == "__main__":
    main()
