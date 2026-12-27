#!/usr/bin/env python
"""Reconcile generated deliverables and critical business arithmetic."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


def validate(output_dir: Path) -> None:
    audit = json.loads((output_dir / "data_quality_audit.json").read_text(encoding="utf-8"))
    experiment = json.loads((output_dir / "experiment_readout.json").read_text(encoding="utf-8"))
    answers = pd.read_csv(output_dir / "answers.csv")
    segments = pd.read_csv(output_dir / "unit_economics_night_day.csv")
    city = pd.read_csv(output_dir / "unit_economics_by_city.csv")
    store_nights = pd.read_csv(output_dir / "store_nights.csv")
    weekly = pd.read_csv(output_dir / "experiment_weekly.csv")
    forecast = pd.read_csv(output_dir / "night_demand_forecast.csv")
    bundle = json.loads((output_dir / "dashboard_data.json").read_text(encoding="utf-8"))

    assert answers["question"].tolist() == list(range(1, 13))
    assert len(answers["query_or_calculation"].dropna()) == 12
    assert audit["raw_rows"] == 340_249
    assert audit["duplicate_rows_removed_by_order_id_and_status"] == 3_702
    assert audit["raw_utc_timestamp_rows"] == 102_224
    assert audit["cleaned_non_test_delivered_all_weeks"] == 316_981
    assert audit["refund_parent_orders_not_found"] == 0
    assert len(store_nights) == audit["night_store_nights_in_scope"]
    assert abs(
        store_nights["fixed_store_cost"].sum()
        - audit["night_store_fixed_cost_total_inr"]
    ) < 0.01

    segment_totals = segments.set_index("segment")
    assert int(segments["delivered_orders"].sum()) == 173_726
    for segment in ["Night", "Day"]:
        row = segment_totals.loc[segment]
        calculated = (
            row["net_revenue_inr"]
            - row["rider_cost_inr"]
            - row["packaging_cost_inr"]
            - row["night_store_cost_inr"]
        )
        assert abs(calculated - row["contribution_margin_inr"]) < 0.01
        assert abs(
            row["contribution_margin_inr"] / row["delivered_orders"]
            - row["contribution_margin_per_order_inr"]
        ) < 0.01

    city_night_costs = city.loc[city["segment"].eq("Night"), "night_store_cost_inr"].sum()
    assert abs(city_night_costs - audit["night_store_fixed_cost_total_inr"]) < 0.01
    assert len(weekly) == 8
    assert len(forecast) == 4
    order_metric = experiment["outcomes_per_assigned_user"]["night_orders"]
    margin_metric = experiment["outcomes_per_assigned_user"]["night_variable_contribution"]
    assert order_metric["ci95_lower"] <= order_metric["difference"] <= order_metric["ci95_upper"]
    assert margin_metric["ci95_lower"] <= margin_metric["difference"] <= margin_metric["ci95_upper"]
    assert sum(
        row["delivered_orders"] for row in bundle["daily_breakdown"]
    ) == 173_726
    assert len(bundle["business_questions"]) == 12
    print("Validated: cleaning counts, 12 SQL answers, margin arithmetic, fixed-cost allocation, API bundle, and experiment intervals.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/generated"))
    args = parser.parse_args()
    validate(args.output_dir)


if __name__ == "__main__":
    main()
