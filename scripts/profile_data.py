#!/usr/bin/env python
"""Build a source dictionary and source-to-database map from the supplied CSV files."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import pandas as pd


FILES = {
    "orders.csv": ("Order event fact table", "raw.orders"),
    "customers.csv": ("Customer dimension", "analytics.dim_customers"),
    "stores.csv": ("Store dimension", "analytics.dim_stores"),
    "riders.csv": ("Rider dimension", "analytics.dim_riders"),
    "experiment_assignment.csv": (
        "Customer-level randomized assignment",
        "analytics.dim_experiment_assignment",
    ),
    "cost_rider_by_hour.csv": ("Hourly rider operating cost", "analytics.dim_rider_cost_by_hour"),
}
DESCRIPTIONS = {
    "order_id": "Order event identifier; refund events use a -R suffix.",
    "customer_id": "Customer who placed the order or owns the refund.",
    "store_id": "Store fulfilling the order.",
    "rider_id": "Rider assigned to the order.",
    "city": "City as provided by source; normalize documented aliases for analytics.",
    "created_at": "Source timestamp; Z-suffixed values are UTC and naive app values are IST.",
    "source_system": "Origin system; observed legacy_pos timestamps use UTC.",
    "status": "Order event status: DELIVERED, REFUNDED, or CANCELLED.",
    "gmv": "Gross merchandise value; negative on REFUNDED event rows.",
    "discount": "Order discount amount.",
    "delivery_fee": "Delivery fee collected.",
    "promo_code": "Promotion code, if present.",
    "promised_minutes": "Promised delivery time in minutes.",
    "delivered_minutes": "Actual delivery duration in minutes; null when not delivered.",
    "is_test": "Source-provided test-order flag.",
    "signup_date": "Customer signup date.",
    "night_enabled": "Whether the store participates in night service.",
    "experiment_group": "Randomly assigned group: free_delivery or control.",
    "assigned_at": "Date of experiment assignment.",
    "hour": "Local order hour, 0 through 23.",
    "rider_cost_per_order": "Rider cost assigned to orders in the given hour.",
}
PRIMARY_KEYS = {
    "orders.csv": "No single source event PK; proposed dedup key is (order_id, status).",
    "customers.csv": "customer_id",
    "stores.csv": "store_id",
    "riders.csv": "rider_id",
    "experiment_assignment.csv": "customer_id (one assignment per randomized customer)",
    "cost_rider_by_hour.csv": "hour",
}
FOREIGN_KEYS = {
    ("orders.csv", "customer_id"): "customers.csv.customer_id",
    ("orders.csv", "store_id"): "stores.csv.store_id",
    ("orders.csv", "rider_id"): "riders.csv.rider_id",
    ("experiment_assignment.csv", "customer_id"): "customers.csv.customer_id",
}


def build(data_dir: Path, output_dir: Path) -> None:
    data_dictionary: list[dict[str, object]] = []
    mapping: list[dict[str, str]] = []
    for filename, (purpose, target_table) in FILES.items():
        frame = pd.read_csv(data_dir / filename, encoding="utf-8-sig")
        primary_key = PRIMARY_KEYS[filename]
        for column in frame.columns:
            foreign_key = FOREIGN_KEYS.get((filename, column), "")
            data_dictionary.append(
                {
                    "source_file": filename,
                    "sheet_or_table_purpose": purpose,
                    "column_name": column,
                    "inferred_type": str(frame[column].dtype),
                    "description": DESCRIPTIONS.get(column, "Description requires source-owner confirmation."),
                    "primary_key": primary_key if primary_key == column else "",
                    "foreign_key": foreign_key,
                    "missing_values": int(frame[column].isna().sum()),
                    "duplicate_column_values": int(frame[column].duplicated().sum()),
                    "quality_observation": (
                        "Nulls present" if frame[column].isna().any()
                        else "Check source-specific formatting and business constraints."
                    ),
                }
            )
            mapping.append(
                {
                    "source_file": filename,
                    "source_column": column,
                    "raw_database_table": "raw." + filename.removesuffix(".csv").replace("-", "_"),
                    "analytics_database_table": target_table,
                    "analytics_column": (
                        "city_raw" if filename == "orders.csv" and column == "city"
                        else "created_at_raw" if filename == "orders.csv" and column == "created_at"
                        else column
                    ),
                    "transformation": (
                        "Preserve raw value; normalize to canonical city in cleaned analytics."
                        if column == "city"
                        else "Preserve original; convert UTC to IST in cleaned analytics."
                        if column == "created_at"
                        else "Source-preserved unless a documented cleaning rule applies."
                    ),
                }
            )

    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(data_dictionary).to_csv(output_dir / "data_dictionary.csv", index=False)
    pd.DataFrame(mapping).to_csv(output_dir / "source_to_database_mapping.csv", index=False)
    web_reports = Path(__file__).resolve().parents[1] / "frontend" / "public" / "reports" / "generated"
    if web_reports.parent.is_dir():
        web_reports.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(output_dir / "data_dictionary.csv", web_reports / "data_dictionary.csv")
        shutil.copyfile(
            output_dir / "source_to_database_mapping.csv",
            web_reports / "source_to_database_mapping.csv",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/generated"))
    args = parser.parse_args()
    build(args.data_dir, args.output_dir)
    print(f"Dictionary and mapping written to {args.output_dir.resolve()}")


if __name__ == "__main__":
    main()
