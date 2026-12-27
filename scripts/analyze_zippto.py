#!/usr/bin/env python
"""Reproducible cleaning and analysis for the Zippto Night Owl dataset."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats


LAUNCH_DATE = pd.Timestamp("2026-09-28")
GROSS_MARGIN = 0.22
PACKAGING_COST = 7.0
NIGHT_STORE_COST = 2300.0
CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

QUESTION_QUERIES = {
    1: "COUNT(cleaned, non-test rows WHERE status = 'DELIVERED')",
    2: "GROUP BY normalized city: SUM(delivered GMV) + SUM(linked negative refund GMV), order date >= launch",
    3: "COUNT(delivered launch orders with IST hour 00-03) / COUNT(all delivered launch orders)",
    4: "AVG(delivered GMV) GROUP BY night flag, delivered launch orders",
    5: "100 * AVG(delivered_minutes <= promised_minutes) GROUP BY night flag, delivered launch orders",
    6: "For each segment: (SUM(net revenue - rider cost - packaging) - night store costs) / delivered orders; refunds reduce net revenue; day store cost = 0",
    7: "GROUP BY city: (SUM(night variable contribution) - all city night-store costs) / night delivered orders",
    8: "100 * customers with >=2 delivered night orders / customers with >=1 delivered night order",
    9: "100 * ABS(SUM(linked refund GMV)) / SUM(delivered GMV), GROUP BY parent order night/day segment",
    10: "COUNT(raw rows) - COUNT(DISTINCT (order_id, status)); duplicate source rows are collapsed before test filtering",
    11: "COUNT(raw rows WHERE created_at ends with 'Z')",
    12: "Mean night delivered orders per assigned customer by experiment group; lift = (free_delivery mean / control mean - 1) * 100",
}


def _read_csv(path: Path, **kwargs: object) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig", **kwargs)


def _city_name(values: pd.Series) -> pd.Series:
    normalized = values.astype("string").str.strip().str.lower()
    return normalized.map(CITY_ALIASES)


def load_and_clean(data_dir: Path) -> tuple[dict[str, pd.DataFrame], dict[str, object]]:
    raw = _read_csv(
        data_dir / "orders.csv",
        dtype={
            "order_id": "string",
            "customer_id": "string",
            "store_id": "string",
            "rider_id": "string",
            "city": "string",
            "source_system": "string",
            "status": "string",
            "is_test": "string",
        },
    )
    exact_duplicate_rows = int(raw.duplicated().sum())
    required_order_columns = {
        "order_id", "customer_id", "store_id", "rider_id", "city", "created_at",
        "source_system", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test",
    }
    missing_columns = required_order_columns.difference(raw.columns)
    if missing_columns:
        raise ValueError(f"orders.csv is missing columns: {sorted(missing_columns)}")

    raw["_raw_row"] = np.arange(len(raw))
    utc_mask = raw["created_at"].astype("string").str.endswith("Z", na=False)
    source_is_legacy = raw["source_system"].eq("legacy_pos")
    if not utc_mask.equals(source_is_legacy):
        raise ValueError("Timestamp suffixes do not match the observed source-system convention.")

    created_ist = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    created_ist.loc[utc_mask] = (
        pd.to_datetime(raw.loc[utc_mask, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
        .to_numpy()
    )
    created_ist.loc[~utc_mask] = pd.to_datetime(
        raw.loc[~utc_mask, "created_at"], errors="coerce"
    )
    raw["created_at_ist"] = created_ist
    invalid_timestamps = int(raw["created_at_ist"].isna().sum())
    if invalid_timestamps:
        raise ValueError(f"Found {invalid_timestamps} invalid order timestamps.")

    raw["city_raw"] = raw["city"]
    raw["city"] = _city_name(raw["city"])
    if raw["city"].isna().any():
        bad = sorted(raw.loc[raw["city"].isna(), "city_raw"].dropna().unique().tolist())
        raise ValueError(f"Unmapped city values: {bad}")

    test_values = raw["is_test"].astype("string").str.strip().str.lower()
    if not test_values.isin(["true", "false"]).all():
        raise ValueError("is_test contains values other than true/false.")
    raw["is_test"] = test_values.eq("true")
    numeric_columns = [
        "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"
    ]
    for column in numeric_columns:
        raw[column] = pd.to_numeric(raw[column], errors="coerce")

    raw["order_hour"] = raw["created_at_ist"].dt.hour
    raw["order_date"] = raw["created_at_ist"].dt.normalize()
    raw["is_night"] = raw["order_hour"].between(0, 3)

    duplicate_key = ["order_id", "status"]
    duplicate_rows = raw.loc[raw.duplicated(duplicate_key, keep=False)]
    compare_columns = [
        "customer_id", "store_id", "rider_id", "city", "created_at_ist",
        "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
        "delivered_minutes", "is_test",
    ]
    if not duplicate_rows.empty:
        conflicts = (
            duplicate_rows.groupby(duplicate_key, dropna=False)[compare_columns]
            .nunique(dropna=False)
            .gt(1)
        )
        if conflicts.any().any():
            conflict_columns = conflicts.columns[conflicts.any()].tolist()
            raise ValueError(
                "Repeated order_id/status rows disagree after timestamp/city normalization "
                f"in: {conflict_columns}"
            )

    duplicate_rows_removed = int(raw.duplicated(duplicate_key).sum())
    duplicate_counts_by_status = (
        raw.loc[raw.duplicated(duplicate_key, keep="first"), "status"]
        .value_counts()
        .sort_index()
        .astype(int)
        .to_dict()
    )
    source_rank = raw["source_system"].map({"app": 0, "legacy_pos": 1})
    if source_rank.isna().any():
        raise ValueError("Unexpected source_system value found.")
    cleaned = (
        raw.assign(_source_rank=source_rank)
        .sort_values(["_source_rank", "_raw_row"])
        .drop_duplicates(duplicate_key, keep="first")
        .sort_values("_raw_row")
        .drop(columns=["_source_rank"])
        .copy()
    )
    test_rows_raw = raw.loc[raw["is_test"]]
    unique_test_rows = cleaned.loc[cleaned["is_test"]]
    non_test = cleaned.loc[~cleaned["is_test"]].copy()

    delivered = non_test.loc[non_test["status"].eq("DELIVERED")].copy()
    refunds = non_test.loc[non_test["status"].eq("REFUNDED")].copy()
    cancelled = non_test.loc[non_test["status"].eq("CANCELLED")].copy()
    if len(delivered) + len(refunds) + len(cancelled) != len(non_test):
        raise ValueError("Unexpected order status found; update the cleaning rules explicitly.")

    if not refunds["order_id"].str.endswith("-R", na=False).all():
        raise ValueError("Refund order IDs do not all use the observed '-R' suffix.")
    refunds["parent_order_id"] = refunds["order_id"].str[:-2]
    refunds = refunds.rename(columns={"gmv": "refund_gmv"})
    if not refunds["refund_gmv"].lt(0).all():
        raise ValueError("Refund rows must carry negative GMV.")
    parent_columns = [
        "order_id", "customer_id", "store_id", "city", "created_at_ist",
        "order_date", "order_hour", "is_night",
    ]
    parent_orders = delivered[parent_columns].rename(
        columns={
            "order_id": "parent_order_id",
            "customer_id": "parent_customer_id",
            "store_id": "parent_store_id",
            "city": "parent_city",
            "created_at_ist": "parent_created_at_ist",
            "order_date": "parent_order_date",
            "order_hour": "parent_order_hour",
            "is_night": "parent_is_night",
        }
    )
    refunds = refunds.merge(
        parent_orders, on="parent_order_id", how="left", validate="many_to_one"
    )
    if refunds["parent_created_at_ist"].isna().any():
        orphan_ids = refunds.loc[
            refunds["parent_created_at_ist"].isna(), "parent_order_id"
        ].head(10).tolist()
        raise ValueError(f"Refund rows without a cleaned delivered parent: {orphan_ids}")
    if not refunds["parent_city"].eq(refunds["city"]).all():
        raise ValueError("Refund city differs from its linked delivered order.")

    stores = _read_csv(data_dir / "stores.csv", dtype={"store_id": "string", "city": "string"})
    stores["city"] = _city_name(stores["city"])
    night_enabled = stores["night_enabled"].astype("string").str.strip().str.lower()
    if not night_enabled.isin(["true", "false"]).all():
        raise ValueError("stores.csv night_enabled contains values other than true/false.")
    stores["night_enabled"] = night_enabled.eq("true")
    if stores["store_id"].duplicated().any() or stores["city"].isna().any():
        raise ValueError("Store dimension has duplicate IDs or unmapped cities.")

    delivered = delivered.merge(
        stores[["store_id", "city", "night_enabled"]].rename(
            columns={"city": "store_city"}
        ),
        on="store_id",
        how="left",
        validate="many_to_one",
    )
    if delivered["night_enabled"].isna().any():
        raise ValueError("A delivered order references an unknown store.")
    if not delivered["city"].eq(delivered["store_city"]).all():
        raise ValueError("A delivered order city does not match its store dimension.")

    rider_costs = _read_csv(data_dir / "cost_rider_by_hour.csv")
    rider_costs["hour"] = pd.to_numeric(rider_costs["hour"], errors="raise").astype(int)
    if set(rider_costs["hour"]) != set(range(24)) or rider_costs["hour"].duplicated().any():
        raise ValueError("Rider cost table must contain exactly one row for each hour 0-23.")
    rider_cost_map = rider_costs.set_index("hour")["rider_cost_per_order"]
    delivered["rider_cost"] = delivered["order_hour"].map(rider_cost_map)
    if delivered["rider_cost"].isna().any():
        raise ValueError("A delivered order has no hourly rider cost.")

    delivered["refund_gmv"] = delivered["order_id"].map(
        refunds.groupby("parent_order_id")["refund_gmv"].sum()
    ).fillna(0.0)
    delivered["net_revenue"] = GROSS_MARGIN * (
        delivered["gmv"] - delivered["discount"] + delivered["refund_gmv"]
    ) + delivered["delivery_fee"]
    delivered["packaging_cost"] = PACKAGING_COST
    delivered["variable_contribution"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )

    launch_delivered = delivered.loc[
        delivered["created_at_ist"].ge(LAUNCH_DATE)
    ].copy()
    launch_refunds = refunds.loc[refunds["parent_created_at_ist"].ge(LAUNCH_DATE)].copy()

    valid_order_dates = non_test.loc[
        non_test["status"].isin(["DELIVERED", "CANCELLED"]), "order_date"
    ]
    last_order_date = valid_order_dates.max().normalize()
    if pd.isna(last_order_date) or last_order_date < LAUNCH_DATE:
        raise ValueError("No valid order dates found on or after launch.")
    night_dates = pd.date_range(LAUNCH_DATE, last_order_date, freq="D")
    night_stores = stores.loc[stores["night_enabled"]].copy()
    store_nights = (
        night_stores[["store_id", "city"]]
        .assign(_key=1)
        .merge(pd.DataFrame({"night_date": night_dates, "_key": 1}), on="_key")
        .drop(columns="_key")
        .rename(columns={"city": "city"})
    )
    night_order_counts = (
        launch_delivered.loc[launch_delivered["is_night"]]
        .groupby(["store_id", "order_date"])
        .size()
        .rename("delivered_night_orders")
        .reset_index()
        .rename(columns={"order_date": "night_date"})
    )
    store_nights = store_nights.merge(
        night_order_counts,
        on=["store_id", "night_date"],
        how="left",
        validate="one_to_one",
    )
    store_nights["delivered_night_orders"] = (
        store_nights["delivered_night_orders"].fillna(0).astype(int)
    )
    store_nights["fixed_store_cost"] = NIGHT_STORE_COST

    normalized_alias_rows = int(
        raw["city_raw"].astype("string").ne(raw["city"])
        .sum()
    )
    raw_missing_identifiers = {
        column: int(raw[column].isna().sum())
        for column in ["order_id", "customer_id", "store_id", "rider_id", "city"]
    }
    audit = {
        "raw_rows": int(len(raw)),
        "raw_status_counts": (
            raw["status"].value_counts().sort_index().astype(int).to_dict()
        ),
        "raw_utc_timestamp_rows": int(utc_mask.sum()),
        "invalid_timestamp_rows": invalid_timestamps,
        "source_timestamp_convention_mismatches": 0,
        "raw_exact_duplicate_rows": exact_duplicate_rows,
        "duplicate_rows_removed_by_order_id_and_status": duplicate_rows_removed,
        "duplicate_rows_removed_by_status": duplicate_counts_by_status,
        "raw_test_rows": int(len(test_rows_raw)),
        "unique_test_rows_excluded_after_dedup": int(len(unique_test_rows)),
        "test_rows_excluded_by_status": (
            unique_test_rows["status"].value_counts().sort_index().astype(int).to_dict()
        ),
        "status_counts_after_dedup": (
            cleaned["status"].value_counts().sort_index().astype(int).to_dict()
        ),
        "status_counts_after_test_exclusion": (
            non_test["status"].value_counts().sort_index().astype(int).to_dict()
        ),
        "canonical_utc_rows_after_dedup": int(
            cleaned["source_system"].eq("legacy_pos").sum()
        ),
        "canonical_utc_rows_after_test_exclusion": int(
            non_test["source_system"].eq("legacy_pos").sum()
        ),
        "missing_identifiers_in_raw": raw_missing_identifiers,
        "city_alias_rows_normalized": normalized_alias_rows,
        "raw_city_spelling_counts": (
            raw["city_raw"].value_counts().sort_index().astype(int).to_dict()
        ),
        "normalized_city_counts_after_standardization": (
            raw["city"].value_counts().sort_index().astype(int).to_dict()
        ),
        "cleaned_unique_rows_including_tests": int(len(cleaned)),
        "cleaned_non_test_delivered_all_weeks": int(len(delivered)),
        "cleaned_non_test_refund_rows_all_weeks": int(len(refunds)),
        "cleaned_non_test_cancelled_all_weeks": int(len(cancelled)),
        "refund_parent_orders_not_found": 0,
        "launch_date_ist": LAUNCH_DATE.date().isoformat(),
        "last_valid_order_date_ist": last_order_date.date().isoformat(),
        "night_store_nights_in_scope": int(len(store_nights)),
        "night_store_nights_with_zero_delivered_orders": int(
            store_nights["delivered_night_orders"].eq(0).sum()
        ),
        "night_store_fixed_cost_total_inr": float(store_nights["fixed_store_cost"].sum()),
    }
    frames = {
        "raw": raw,
        "cleaned": cleaned,
        "delivered": delivered,
        "refunds": refunds,
        "cancelled": cancelled,
        "launch_delivered": launch_delivered,
        "launch_refunds": launch_refunds,
        "stores": stores,
        "rider_costs": rider_costs,
        "store_nights": store_nights,
    }
    return frames, audit


def _welch_difference(
    treatment: pd.Series, control: pd.Series
) -> dict[str, float | int]:
    treatment = treatment.astype(float)
    control = control.astype(float)
    n_t, n_c = len(treatment), len(control)
    mean_t, mean_c = float(treatment.mean()), float(control.mean())
    var_t, var_c = float(treatment.var(ddof=1)), float(control.var(ddof=1))
    se2_t, se2_c = var_t / n_t, var_c / n_c
    standard_error = float(np.sqrt(se2_t + se2_c))
    if standard_error == 0:
        lower = upper = mean_t - mean_c
        p_value = 1.0 if mean_t == mean_c else 0.0
        degrees_freedom = float(n_t + n_c - 2)
    else:
        degrees_freedom = float(
            (se2_t + se2_c) ** 2
            / (se2_t**2 / (n_t - 1) + se2_c**2 / (n_c - 1))
        )
        critical = float(stats.t.ppf(0.975, degrees_freedom))
        difference = mean_t - mean_c
        lower = difference - critical * standard_error
        upper = difference + critical * standard_error
        p_value = float(stats.ttest_ind(treatment, control, equal_var=False).pvalue)
    return {
        "treatment_n": n_t,
        "control_n": n_c,
        "treatment_mean": mean_t,
        "control_mean": mean_c,
        "difference": mean_t - mean_c,
        "ci95_lower": float(lower),
        "ci95_upper": float(upper),
        "p_value": p_value,
        "degrees_freedom": degrees_freedom,
    }


def analyze(
    frames: dict[str, pd.DataFrame], audit: dict[str, object], data_dir: Path
) -> dict[str, object]:
    delivered = frames["delivered"]
    launch_delivered = frames["launch_delivered"].copy()
    launch_refunds = frames["launch_refunds"]
    store_nights = frames["store_nights"]

    night_fixed_total = float(store_nights["fixed_store_cost"].sum())
    fixed_by_city = store_nights.groupby("city")["fixed_store_cost"].sum()

    segment_rows: list[dict[str, object]] = []
    for is_night, label in [(True, "Night"), (False, "Day")]:
        orders = launch_delivered.loc[launch_delivered["is_night"].eq(is_night)]
        fixed_cost = night_fixed_total if is_night else 0.0
        variable_contribution = float(orders["variable_contribution"].sum())
        total_contribution = variable_contribution - fixed_cost
        segment_rows.append(
            {
                "segment": label,
                "delivered_orders": int(len(orders)),
                "gmv_inr": float(orders["gmv"].sum()),
                "discount_inr": float(orders["discount"].sum()),
                "refund_gmv_inr": float(orders["refund_gmv"].sum()),
                "net_revenue_inr": float(orders["net_revenue"].sum()),
                "rider_cost_inr": float(orders["rider_cost"].sum()),
                "packaging_cost_inr": float(orders["packaging_cost"].sum()),
                "night_store_cost_inr": fixed_cost,
                "variable_contribution_inr": variable_contribution,
                "contribution_margin_inr": total_contribution,
                "contribution_margin_per_order_inr": (
                    total_contribution / len(orders) if len(orders) else np.nan
                ),
                "aov_gmv_inr": float(orders["gmv"].mean()) if len(orders) else np.nan,
                "on_time_pct": (
                    float(
                        orders["delivered_minutes"]
                        .le(orders["promised_minutes"])
                        .mean()
                        * 100
                    )
                    if len(orders)
                    else np.nan
                ),
            }
        )
    segment_summary = pd.DataFrame(segment_rows)

    city_rows: list[dict[str, object]] = []
    for city, city_orders in launch_delivered.groupby("city", sort=True):
        for is_night, label in [(True, "Night"), (False, "Day")]:
            orders = city_orders.loc[city_orders["is_night"].eq(is_night)]
            fixed_cost = float(fixed_by_city.get(city, 0.0)) if is_night else 0.0
            variable_contribution = float(orders["variable_contribution"].sum())
            total_contribution = variable_contribution - fixed_cost
            city_rows.append(
                {
                    "city": city,
                    "segment": label,
                    "delivered_orders": int(len(orders)),
                    "gmv_inr": float(orders["gmv"].sum()),
                    "refund_gmv_inr": float(orders["refund_gmv"].sum()),
                    "net_revenue_inr": float(orders["net_revenue"].sum()),
                    "rider_cost_inr": float(orders["rider_cost"].sum()),
                    "packaging_cost_inr": float(orders["packaging_cost"].sum()),
                    "night_store_cost_inr": fixed_cost,
                    "contribution_margin_inr": total_contribution,
                    "contribution_margin_per_order_inr": (
                        total_contribution / len(orders) if len(orders) else np.nan
                    ),
                }
            )
    city_segment = pd.DataFrame(city_rows)

    hour_band = pd.cut(
        launch_delivered["order_hour"],
        bins=[-1, 3, 5, 21, 23],
        labels=["00-03 night", "04-05 early", "06-21 day", "22-23 late"],
    )
    launch_delivered["hour_band"] = hour_band.astype("string")
    city_hour = (
        launch_delivered.groupby(["city", "hour_band"], observed=True)
        .agg(
            delivered_orders=("order_id", "size"),
            gmv_inr=("gmv", "sum"),
            refund_gmv_inr=("refund_gmv", "sum"),
            net_revenue_inr=("net_revenue", "sum"),
            rider_cost_inr=("rider_cost", "sum"),
            packaging_cost_inr=("packaging_cost", "sum"),
            variable_contribution_inr=("variable_contribution", "sum"),
        )
        .reset_index()
    )
    city_hour["variable_contribution_per_order_inr"] = (
        city_hour["variable_contribution_inr"] / city_hour["delivered_orders"]
    )
    city_hour["night_store_cost_inr"] = 0.0
    city_hour.loc[city_hour["hour_band"].eq("00-03 night"), "night_store_cost_inr"] = (
        city_hour.loc[city_hour["hour_band"].eq("00-03 night"), "city"]
        .map(fixed_by_city)
        .fillna(0.0)
    )
    city_hour["note"] = "Store costs shown at city-night level; variable margin excludes fixed store cost."

    night_orders = launch_delivered.loc[launch_delivered["is_night"]]
    net_gmv_by_city = (
        launch_delivered.groupby("city")["gmv"].sum()
        .add(launch_refunds.groupby("parent_city")["refund_gmv"].sum(), fill_value=0.0)
        .sort_values(ascending=False)
    )

    orders_by_customer = night_orders.groupby("customer_id").size()
    night_repeat_rate = (
        float(orders_by_customer.ge(2).sum() / orders_by_customer.ge(1).sum() * 100)
        if len(orders_by_customer)
        else 0.0
    )
    refund_rates: dict[str, float] = {}
    for is_night, label in [(True, "Night"), (False, "Day")]:
        order_gmv = float(
            launch_delivered.loc[launch_delivered["is_night"].eq(is_night), "gmv"].sum()
        )
        refunded_gmv = float(
            -launch_refunds.loc[
                launch_refunds["parent_is_night"].eq(is_night), "refund_gmv"
            ].sum()
        )
        refund_rates[label] = refunded_gmv / order_gmv * 100 if order_gmv else 0.0

    assignments = _read_csv(
        data_dir / "experiment_assignment.csv",
        dtype={"customer_id": "string", "experiment_group": "string"},
    )
    customers = _read_csv(
        data_dir / "customers.csv",
        dtype={"customer_id": "string", "city": "string"},
    )
    if customers["customer_id"].duplicated().any():
        raise ValueError("Customer dimension contains duplicate customer IDs.")
    if not assignments["customer_id"].isin(customers["customer_id"]).all():
        raise ValueError("Experiment assignment references an unknown customer.")
    if assignments["customer_id"].duplicated().any():
        raise ValueError("Experiment assignment must contain exactly one row per customer.")
    if not assignments["experiment_group"].isin(["free_delivery", "control"]).all():
        raise ValueError("Unexpected experiment group.")
    eligible_customers = set(delivered["customer_id"].dropna())
    unknown_assignment_customers = int(
        (~assignments["customer_id"].isin(eligible_customers)).sum()
    )
    launch_customer_outcomes = (
        launch_delivered.assign(
            night_order=lambda d: d["is_night"].astype(int),
            night_gmv=lambda d: d["gmv"].where(d["is_night"], 0.0),
            night_variable_contribution=lambda d: d["variable_contribution"].where(
                d["is_night"], 0.0
            ),
        )
        .groupby("customer_id")
        .agg(
            night_orders=("night_order", "sum"),
            night_gmv=("night_gmv", "sum"),
            night_variable_contribution=("night_variable_contribution", "sum"),
        )
    )
    user_outcomes = assignments.merge(
        launch_customer_outcomes,
        left_on="customer_id",
        right_index=True,
        how="left",
        validate="one_to_one",
    )
    for outcome in ["night_orders", "night_gmv", "night_variable_contribution"]:
        user_outcomes[outcome] = user_outcomes[outcome].fillna(0.0)
    user_outcomes["night_converter"] = user_outcomes["night_orders"].gt(0).astype(int)
    user_outcomes["night_aov"] = (
        user_outcomes["night_gmv"]
        .div(user_outcomes["night_orders"].where(user_outcomes["night_orders"].gt(0)))
    )

    groups = {
        group: user_outcomes.loc[user_outcomes["experiment_group"].eq(group)]
        for group in ["free_delivery", "control"]
    }
    experiment_metrics: dict[str, dict[str, float | int]] = {}
    for outcome in [
        "night_orders", "night_converter", "night_gmv", "night_variable_contribution"
    ]:
        experiment_metrics[outcome] = _welch_difference(
            groups["free_delivery"][outcome], groups["control"][outcome]
        )
    for metric in experiment_metrics.values():
        control_mean = float(metric["control_mean"])
        metric["relative_lift_pct"] = (
            (float(metric["treatment_mean"]) / control_mean - 1) * 100
            if control_mean != 0
            else float("nan")
        )
    experiment_metrics["night_aov_among_converters"] = _welch_difference(
        groups["free_delivery"].loc[
            groups["free_delivery"]["night_orders"].gt(0), "night_aov"
        ],
        groups["control"].loc[
            groups["control"]["night_orders"].gt(0), "night_aov"
        ],
    )
    control_aov = float(experiment_metrics["night_aov_among_converters"]["control_mean"])
    experiment_metrics["night_aov_among_converters"]["relative_lift_pct"] = (
        (float(experiment_metrics["night_aov_among_converters"]["treatment_mean"])
         / control_aov - 1) * 100
        if control_aov
        else float("nan")
    )

    overall_customer_outcomes = (
        launch_delivered.groupby("customer_id")
        .agg(
            delivered_orders=("order_id", "size"),
            daytime_orders=("is_night", lambda values: int((~values).sum())),
            gross_gmv=("gmv", "sum"),
            contribution_before_fixed=("variable_contribution", "sum"),
        )
    )
    assigned_outcomes = assignments.merge(
        overall_customer_outcomes,
        left_on="customer_id",
        right_index=True,
        how="left",
        validate="one_to_one",
    )
    for column in [
        "delivered_orders", "daytime_orders", "gross_gmv", "contribution_before_fixed"
    ]:
        assigned_outcomes[column] = assigned_outcomes[column].fillna(0.0)
    assigned_outcomes["converter"] = assigned_outcomes["delivered_orders"].gt(0).astype(int)
    assigned_outcomes["average_order_value"] = (
        assigned_outcomes["gross_gmv"]
        .div(assigned_outcomes["delivered_orders"].where(
            assigned_outcomes["delivered_orders"].gt(0)
        ))
    )
    experiment_general_metrics: dict[str, dict[str, float | int]] = {}
    for outcome in [
        "converter", "delivered_orders", "daytime_orders",
        "average_order_value", "contribution_before_fixed",
    ]:
        treatment_values = assigned_outcomes.loc[
            assigned_outcomes["experiment_group"].eq("free_delivery"), outcome
        ]
        control_values = assigned_outcomes.loc[
            assigned_outcomes["experiment_group"].eq("control"), outcome
        ]
        if outcome == "average_order_value":
            treatment_values = treatment_values.dropna()
            control_values = control_values.dropna()
        experiment_general_metrics[outcome] = _welch_difference(
            treatment_values, control_values
        )
        metric = experiment_general_metrics[outcome]
        control_mean = float(metric["control_mean"])
        metric["relative_lift_pct"] = (
            (float(metric["treatment_mean"]) / control_mean - 1) * 100
            if control_mean != 0
            else float("nan")
        )

    baseline_orders = delivered.loc[
        delivered["created_at_ist"].lt(LAUNCH_DATE)
    ].groupby("customer_id").size().rename("prelaunch_delivered_orders")
    baseline_users = assignments.merge(
        baseline_orders, left_on="customer_id", right_index=True, how="left"
    )
    baseline_users["prelaunch_delivered_orders"] = (
        baseline_users["prelaunch_delivered_orders"].fillna(0)
    )
    baseline_group_means = baseline_users.groupby("experiment_group")[
        "prelaunch_delivered_orders"
    ].mean().to_dict()
    baseline_difference = _welch_difference(
        baseline_users.loc[
            baseline_users["experiment_group"].eq("free_delivery"),
            "prelaunch_delivered_orders",
        ],
        baseline_users.loc[
            baseline_users["experiment_group"].eq("control"),
            "prelaunch_delivered_orders",
        ],
    )

    weekly_orders = night_orders.copy()
    weekly_orders["week_since_launch"] = (
        (weekly_orders["order_date"] - LAUNCH_DATE).dt.days // 7 + 1
    ).astype(int)
    weekly_user_counts = (
        weekly_orders.groupby(["customer_id", "week_since_launch"])
        .size()
        .rename("night_orders")
        .reset_index()
    )
    weeks = sorted(weekly_orders["week_since_launch"].unique().tolist())
    weekly_rows: list[dict[str, object]] = []
    assigned_groups = assignments[["customer_id", "experiment_group"]]
    for week in weeks:
        week_users = assigned_groups.merge(
            weekly_user_counts.loc[
                weekly_user_counts["week_since_launch"].eq(week),
                ["customer_id", "night_orders"],
            ],
            on="customer_id",
            how="left",
            validate="one_to_one",
        )
        week_users["night_orders"] = week_users["night_orders"].fillna(0)
        weekly_treatment = week_users.loc[
            week_users["experiment_group"].eq("free_delivery"), "night_orders"
        ]
        weekly_control = week_users.loc[
            week_users["experiment_group"].eq("control"), "night_orders"
        ]
        result = _welch_difference(weekly_treatment, weekly_control)
        control_mean = float(result["control_mean"])
        weekly_rows.append(
            {
                "week_since_launch": week,
                "free_delivery_users": int(len(weekly_treatment)),
                "control_users": int(len(weekly_control)),
                "free_delivery_night_orders_per_user": result["treatment_mean"],
                "control_night_orders_per_user": result["control_mean"],
                "difference_orders_per_user": result["difference"],
                "relative_lift_pct": (
                    (float(result["treatment_mean"]) / control_mean - 1) * 100
                    if control_mean
                    else np.nan
                ),
                "ci95_lower_orders_per_user": result["ci95_lower"],
                "ci95_upper_orders_per_user": result["ci95_upper"],
                "p_value": result["p_value"],
            }
        )
    experiment_weekly = pd.DataFrame(weekly_rows)

    launch_with_assignment = launch_delivered.merge(
        assignments[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    if launch_with_assignment["experiment_group"].isna().any():
        raise ValueError("A launch delivered order has no experiment assignment.")
    launch_with_assignment["week_since_launch"] = (
        (launch_with_assignment["order_date"] - LAUNCH_DATE).dt.days // 7 + 1
    ).astype(int)
    dashboard_detail = (
        launch_with_assignment.groupby(
            ["order_date", "city", "hour_band", "experiment_group"],
            observed=True,
        )
        .agg(
            delivered_orders=("order_id", "size"),
            night_orders=("is_night", "sum"),
            gmv_inr=("gmv", "sum"),
            discounts_inr=("discount", "sum"),
            refund_gmv_inr=("refund_gmv", "sum"),
            net_revenue_inr=("net_revenue", "sum"),
            rider_cost_inr=("rider_cost", "sum"),
            packaging_cost_inr=("packaging_cost", "sum"),
            variable_contribution_inr=("variable_contribution", "sum"),
            on_time_orders=(
                "delivered_minutes",
                lambda values: int(
                    values.le(
                        launch_with_assignment.loc[values.index, "promised_minutes"]
                    ).sum()
                ),
            ),
        )
        .reset_index()
    )
    dashboard_detail["order_date"] = dashboard_detail["order_date"].dt.strftime("%Y-%m-%d")
    dashboard_detail["week_since_launch"] = (
        (
            pd.to_datetime(dashboard_detail["order_date"]) - LAUNCH_DATE
        ).dt.days // 7 + 1
    ).astype(int)
    dashboard_detail["hour_band"] = dashboard_detail["hour_band"].astype("string")
    hourly_breakdown = (
        launch_with_assignment.groupby(
            ["order_hour", "city", "week_since_launch", "experiment_group"],
            observed=True,
        )
        .agg(
            delivered_orders=("order_id", "size"),
            gmv_inr=("gmv", "sum"),
            variable_contribution_inr=("variable_contribution", "sum"),
            rider_cost_inr=("rider_cost", "sum"),
            packaging_cost_inr=("packaging_cost", "sum"),
        )
        .reset_index()
    )

    # A weekly linear trend is an intentionally simple benchmark forecast. Its
    # prediction intervals include residual uncertainty and are not guarantees.
    full_weeks = list(range(1, max(weeks) + 1))
    observed_weekly = (
        weekly_orders.groupby("week_since_launch").size()
        .reindex(full_weeks, fill_value=0)
        .astype(float)
    )
    x_observed = np.asarray(full_weeks, dtype=float)
    y_observed = observed_weekly.to_numpy(dtype=float)
    trend = stats.linregress(x_observed, y_observed)
    fitted_observed = trend.intercept + trend.slope * x_observed
    residuals = y_observed - fitted_observed
    residual_df = max(len(y_observed) - 2, 1)
    residual_sd = float(np.sqrt(np.sum(residuals**2) / residual_df))
    forecast_rows: list[dict[str, object]] = []
    for week in range(max(full_weeks) + 1, max(full_weeks) + 5):
        prediction = max(0.0, float(trend.intercept + trend.slope * week))
        leverage = float(
            1 + 1 / len(x_observed)
            + (week - x_observed.mean()) ** 2
            / np.sum((x_observed - x_observed.mean()) ** 2)
        )
        half_width = float(
            stats.t.ppf(0.975, residual_df) * residual_sd * np.sqrt(leverage)
        )
        forecast_rows.append(
            {
                "week_since_launch": week,
                "forecast_night_orders": prediction,
                "prediction_interval_95_lower": max(0.0, prediction - half_width),
                "prediction_interval_95_upper": max(0.0, prediction + half_width),
                "model": "OLS linear trend on weekly delivered night-order counts",
            }
        )
    night_forecast = pd.DataFrame(forecast_rows)

    customer_dimension = _read_csv(
        data_dir / "customers.csv",
        dtype={"customer_id": "string", "city": "string"},
    )
    if customer_dimension["customer_id"].duplicated().any():
        raise ValueError("Customer dimension contains duplicate customer IDs.")
    customer_dimension["city"] = _city_name(customer_dimension["city"])
    randomized_population = assignments.merge(
        customer_dimension[["customer_id", "city", "signup_date"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    if randomized_population["city"].isna().any():
        raise ValueError("An assigned customer is missing from the customer dimension.")
    city_balance = pd.crosstab(
        randomized_population["city"], randomized_population["experiment_group"]
    ).reindex(columns=["free_delivery", "control"], fill_value=0)
    city_balance_test = stats.chi2_contingency(city_balance.to_numpy(), correction=False)
    randomized_population["signup_date"] = pd.to_datetime(
        randomized_population["signup_date"], errors="coerce"
    )
    randomized_population["assigned_at"] = pd.to_datetime(
        randomized_population["assigned_at"], errors="coerce"
    )
    randomized_population["signup_age_days_at_assignment"] = (
        randomized_population["assigned_at"] - randomized_population["signup_date"]
    ).dt.days
    if randomized_population["signup_age_days_at_assignment"].isna().any():
        raise ValueError("Customer signup-date or assignment-date values are invalid.")
    signup_age_balance = _welch_difference(
        randomized_population.loc[
            randomized_population["experiment_group"].eq("free_delivery"),
            "signup_age_days_at_assignment",
        ],
        randomized_population.loc[
            randomized_population["experiment_group"].eq("control"),
            "signup_age_days_at_assignment",
        ],
    )
    launch_customer_days = launch_delivered.assign(
        day_order=lambda frame: (~frame["is_night"]).astype(int)
    ).groupby("customer_id").agg(
        all_orders=("order_id", "size"),
        day_orders=("day_order", "sum"),
        night_orders=("is_night", "sum"),
    )
    launch_cohorts = customer_dimension[["customer_id", "city"]].merge(
        launch_customer_days,
        left_on="customer_id",
        right_index=True,
        how="left",
        validate="one_to_one",
    )
    launch_cohorts[["all_orders", "day_orders", "night_orders"]] = (
        launch_cohorts[["all_orders", "day_orders", "night_orders"]].fillna(0)
    )
    launch_cohorts["night_customer"] = launch_cohorts["night_orders"].gt(0)
    night_customer_day_orders = launch_cohorts.loc[
        launch_cohorts["night_customer"], "day_orders"
    ]
    other_customer_day_orders = launch_cohorts.loc[
        ~launch_cohorts["night_customer"], "day_orders"
    ]
    daytime_cohort_test = _welch_difference(
        night_customer_day_orders, other_customer_day_orders
    )
    daytime_behavior = {
        "cohort_definition": (
            "Customers with at least one delivered night order since launch versus "
            "customers with no delivered night order since launch, among all customers "
            "in customers.csv."
        ),
        "night_customer_count": int(launch_cohorts["night_customer"].sum()),
        "other_customer_count": int((~launch_cohorts["night_customer"]).sum()),
        "day_orders_per_customer": daytime_cohort_test,
        "interpretation_note": (
            "This is a descriptive cohort comparison; the night-order cohort is selected "
            "using post-launch behavior and is not a causal effect of night ordering."
        ),
    }
    daytime_by_city = (
        launch_cohorts.groupby(["city", "night_customer"], observed=True)
        .agg(
            customers=("customer_id", "nunique"),
            daytime_orders=("day_orders", "sum"),
            daytime_orders_per_customer=("day_orders", "mean"),
        )
        .reset_index()
        .rename(columns={"night_customer": "placed_night_order"})
    )
    launch_cohorts = launch_cohorts.merge(
        assignments[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    repeat_by_city_group = (
        launch_cohorts.loc[launch_cohorts["night_customer"]]
        .groupby(["city", "experiment_group"], observed=True)
        .agg(
            night_customers=("customer_id", "nunique"),
            repeat_customers=("night_orders", lambda values: int(values.ge(2).sum())),
            night_orders=("night_orders", "sum"),
        )
        .reset_index()
    )
    weekly_customer_nights = (
        weekly_orders.merge(
            launch_cohorts[["customer_id", "experiment_group"]],
            on="customer_id",
            how="left",
            validate="many_to_one",
        )
        .groupby(
            ["city", "experiment_group", "week_since_launch", "customer_id"],
            observed=True,
        )
        .size()
        .rename("night_orders")
        .reset_index()
    )
    repeat_by_city_group_week = (
        weekly_customer_nights.groupby(
            ["city", "experiment_group", "week_since_launch"], observed=True
        )
        .agg(
            night_customers=("customer_id", "nunique"),
            repeat_customers=("night_orders", lambda values: int(values.ge(2).sum())),
            night_orders=("night_orders", "sum"),
        )
        .reset_index()
    )

    # One row per assigned customer (including zero-order customers) is the
    # randomization unit and denominator for the experiment readout.
    experiment_summary = {
        "assigned_users": int(len(assignments)),
        "group_sizes": {
            str(group): int(count)
            for group, count in assignments["experiment_group"].value_counts().items()
        },
        "randomization_unit": "customer_id (one assignment row per customer)",
        "baseline_balance": {
            "city_by_group_counts": {
                city: {group: int(value) for group, value in counts.items()}
                for city, counts in city_balance.to_dict(orient="index").items()
            },
            "city_chi_square": {
                "statistic": float(city_balance_test.statistic),
                "degrees_freedom": int(city_balance_test.dof),
                "p_value": float(city_balance_test.pvalue),
            },
            "customer_signup_age_days_at_assignment": signup_age_balance,
        },
        "unknown_assigned_customers_without_any_clean_delivered_order": unknown_assignment_customers,
        "prelaunch_delivered_orders_per_user": {
            "free_delivery": float(baseline_group_means.get("free_delivery", 0.0)),
            "control": float(baseline_group_means.get("control", 0.0)),
            "difference_and_welch_test": baseline_difference,
        },
        "outcomes_per_assigned_user": experiment_metrics,
        "overall_business_outcomes_per_assigned_user": experiment_general_metrics,
        "weekly_night_orders_per_assigned_user": experiment_weekly.to_dict(orient="records"),
        "interpretation_note": (
            "Welch tests and intervals use assigned customers as independent units. "
            "Contribution is variable contribution before fixed store-night costs, which "
            "are common operating costs rather than customer-level treatment costs."
        ),
    }

    answer_rows = [
        {
            "question": 1,
            "metric": "Delivered orders after cleaning (all 16 weeks)",
            "answer": int(len(delivered)),
            "unit": "orders",
            "query_or_calculation": QUESTION_QUERIES[1],
        },
        {
            "question": 2,
            "metric": "Net GMV by city since launch, ranked",
            "answer": "; ".join(
                f"{city}: INR {value:,.2f}" for city, value in net_gmv_by_city.items()
            ),
            "unit": "INR",
            "query_or_calculation": QUESTION_QUERIES[2],
        },
        {
            "question": 3,
            "metric": "Night share of delivered orders since launch",
            "answer": (
                float(len(night_orders) / len(launch_delivered) * 100)
                if len(launch_delivered)
                else 0.0
            ),
            "unit": "%",
            "query_or_calculation": QUESTION_QUERIES[3],
        },
        {
            "question": 4,
            "metric": "Average GMV / AOV by night and day since launch",
            "answer": "; ".join(
                f"{row.segment}: INR {row.aov_gmv_inr:,.2f}"
                for row in segment_summary.itertuples()
            ),
            "unit": "INR",
            "query_or_calculation": QUESTION_QUERIES[4],
        },
        {
            "question": 5,
            "metric": "On-time rate by night and day since launch",
            "answer": "; ".join(
                f"{row.segment}: {row.on_time_pct:.2f}%"
                for row in segment_summary.itertuples()
            ),
            "unit": "%",
            "query_or_calculation": QUESTION_QUERIES[5],
        },
        {
            "question": 6,
            "metric": "Contribution margin per delivered order by night and day",
            "answer": "; ".join(
                f"{row.segment}: INR {row.contribution_margin_per_order_inr:,.2f}"
                for row in segment_summary.itertuples()
            ),
            "unit": "INR/order",
            "query_or_calculation": QUESTION_QUERIES[6],
        },
        {
            "question": 7,
            "metric": "City with the most negative contribution margin per night order",
            "answer": city_segment.loc[
                city_segment["segment"].eq("Night")
            ].sort_values("contribution_margin_per_order_inr").iloc[0]["city"],
            "unit": "city",
            "query_or_calculation": QUESTION_QUERIES[7],
        },
        {
            "question": 8,
            "metric": "Night repeat rate among night customers since launch",
            "answer": night_repeat_rate,
            "unit": "%",
            "query_or_calculation": QUESTION_QUERIES[8],
        },
        {
            "question": 9,
            "metric": "Refunded GMV as a share of delivered GMV by night and day",
            "answer": "; ".join(
                f"{name}: {value:.2f}%" for name, value in refund_rates.items()
            ),
            "unit": "%",
            "query_or_calculation": QUESTION_QUERIES[9],
        },
        {
            "question": 10,
            "metric": "Duplicate order rows removed",
            "answer": audit["duplicate_rows_removed_by_order_id_and_status"],
            "unit": "rows",
            "query_or_calculation": QUESTION_QUERIES[10],
        },
        {
            "question": 11,
            "metric": "Raw rows with UTC-stamped timestamps",
            "answer": audit["raw_utc_timestamp_rows"],
            "unit": "rows",
            "query_or_calculation": QUESTION_QUERIES[11],
        },
        {
            "question": 12,
            "metric": "Night orders per assigned user and free-delivery lift",
            "answer": (
                f"Free delivery: "
                f"{experiment_metrics['night_orders']['treatment_mean']:.4f}; "
                f"control: {experiment_metrics['night_orders']['control_mean']:.4f}; "
                f"lift: {experiment_metrics['night_orders']['relative_lift_pct']:.2f}%"
            ),
            "unit": "orders/user; %",
            "query_or_calculation": QUESTION_QUERIES[12],
        },
    ]
    answers = pd.DataFrame(answer_rows)

    return {
        "audit": audit,
        "answers": answers,
        "segment_summary": segment_summary,
        "city_segment": city_segment,
        "city_hour": city_hour,
        "store_nights": store_nights,
        "rider_costs": frames["rider_costs"],
        "launch_delivered": launch_delivered,
        "launch_refunds": launch_refunds,
        "experiment_summary": experiment_summary,
        "experiment_weekly": experiment_weekly,
        "night_forecast": night_forecast,
        "daytime_behavior": daytime_behavior,
        "daytime_by_city": daytime_by_city,
        "launch_cohorts": launch_cohorts,
        "repeat_by_city_group": repeat_by_city_group,
        "repeat_by_city_group_week": repeat_by_city_group_week,
        "dashboard_detail": dashboard_detail,
        "hourly_breakdown": hourly_breakdown,
        "net_gmv_by_city": net_gmv_by_city,
        "refund_rates": refund_rates,
    }


def _markdown_table(frame: pd.DataFrame, columns: list[str] | None = None) -> str:
    view = frame[columns] if columns else frame
    headers = [str(column) for column in view.columns]

    def format_cell(column: str, value: object) -> str:
        if pd.isna(value):
            return ""
        if isinstance(value, (float, np.floating)):
            if column == "p_value":
                return f"{value:.4g}"
            return f"{value:.2f}"
        return str(value).replace("|", "\\|").replace("\n", " ")

    rows = [
        [format_cell(column, value) for column, value in zip(headers, row)]
        for row in view.itertuples(index=False, name=None)
    ]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _json_records(frame: pd.DataFrame) -> list[dict[str, object]]:
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def _read_sql_answers() -> dict[int, str]:
    sql_path = Path(__file__).resolve().parents[1] / "sql" / "12_questions.sql"
    content = sql_path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^-- Q(\d+)\.", content)
    queries: dict[int, str] = {}
    for index in range(1, len(sections), 2):
        question_number = int(sections[index])
        section = sections[index + 1]
        statement = re.search(r"(?is)(SELECT|WITH)\b.*?;", section)
        if statement is None:
            raise ValueError(f"No SQL statement found for question {question_number}.")
        queries[question_number] = statement.group(0).strip()
    if set(queries) != set(range(1, 13)):
        raise ValueError("sql/12_questions.sql must contain exactly queries Q1 through Q12.")
    return queries


def write_outputs(results: dict[str, object], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    results["answers"].to_csv(output_dir / "answers.csv", index=False)
    results["segment_summary"].to_csv(output_dir / "unit_economics_night_day.csv", index=False)
    results["city_segment"].to_csv(output_dir / "unit_economics_by_city.csv", index=False)
    results["city_hour"].to_csv(
        output_dir / "unit_economics_by_city_hour_band.csv", index=False
    )
    results["store_nights"].to_csv(output_dir / "store_nights.csv", index=False)
    results["experiment_weekly"].to_csv(output_dir / "experiment_weekly.csv", index=False)
    results["night_forecast"].to_csv(output_dir / "night_demand_forecast.csv", index=False)
    results["daytime_by_city"].to_csv(
        output_dir / "daytime_behaviour_by_city.csv", index=False
    )
    with (output_dir / "daytime_behaviour.json").open("w", encoding="utf-8") as file:
        json.dump(results["daytime_behavior"], file, indent=2, ensure_ascii=False, allow_nan=False)
    with (output_dir / "data_quality_audit.json").open("w", encoding="utf-8") as file:
        json.dump(results["audit"], file, indent=2, ensure_ascii=False)
    with (output_dir / "experiment_readout.json").open("w", encoding="utf-8") as file:
        json.dump(results["experiment_summary"], file, indent=2, ensure_ascii=False, allow_nan=False)

    segment_summary = results["segment_summary"]
    audit = results["audit"]
    experiment = results["experiment_summary"]
    daytime = results["daytime_behavior"]
    forecast = results["night_forecast"]
    refund_rates = results["refund_rates"]
    answers = results["answers"].copy()
    sql_answers = _read_sql_answers()
    answers["query_or_calculation"] = answers["question"].map(
        lambda question: sql_answers[int(question)]
    )
    answers.to_csv(output_dir / "answers.csv", index=False)
    night_margin_row = segment_summary.loc[segment_summary["segment"].eq("Night")].iloc[0]
    day_margin_row = segment_summary.loc[segment_summary["segment"].eq("Day")].iloc[0]
    night_orders_metrics = experiment["outcomes_per_assigned_user"]["night_orders"]
    conversion_metrics = experiment["outcomes_per_assigned_user"]["night_converter"]
    cm_metrics = experiment["outcomes_per_assigned_user"]["night_variable_contribution"]
    aov_metrics = experiment["outcomes_per_assigned_user"]["night_aov_among_converters"]
    general_metrics = experiment["overall_business_outcomes_per_assigned_user"]
    signup_balance = experiment["baseline_balance"]["customer_signup_age_days_at_assignment"]
    weekly_preview = results["experiment_weekly"].copy()

    dashboard_detail = results["dashboard_detail"]
    api_bundle = {
        "metadata": {
            "reporting_start": audit["launch_date_ist"],
            "reporting_end": audit["last_valid_order_date_ist"],
            "currency": "INR",
            "timezone": "Asia/Kolkata",
            "night_definition": "00:00 inclusive to 04:00 exclusive IST",
            "generated_from": "authorized supplied CSV dataset",
            "limitations": [
                "Observed data ends 2026-11-22 IST.",
                "Metrics are descriptive of the supplied dataset.",
                "Night fixed store costs include zero-order store-nights.",
            ],
        },
        "overview": {
            "cleaned_delivered_orders_all_weeks": audit["cleaned_non_test_delivered_all_weeks"],
            "launch_delivered_orders": int(len(results["launch_delivered"])),
            "launch_gmv_inr": float(results["launch_delivered"]["gmv"].sum()),
            "launch_net_gmv_inr": float(
                results["launch_delivered"]["gmv"].sum()
                + results["launch_refunds"]["refund_gmv"].sum()
            ),
            "night_order_share_pct": float(
                len(results["launch_delivered"].loc[
                    results["launch_delivered"]["is_night"]
                ]) / max(len(results["launch_delivered"]), 1) * 100
            ),
            "night_repeat_rate_pct": float(
                results["answers"].loc[
                    results["answers"]["question"].eq(8), "answer"
                ].iloc[0]
            ),
            "night_refund_rate_pct": refund_rates["Night"],
            "day_refund_rate_pct": refund_rates["Day"],
            "night_fixed_store_cost_inr": audit["night_store_fixed_cost_total_inr"],
            "night_store_nights": audit["night_store_nights_in_scope"],
            "night_store_nights_zero_orders": audit[
                "night_store_nights_with_zero_delivered_orders"
            ],
        },
        "business_questions": _json_records(answers),
        "unit_economics": _json_records(segment_summary),
        "city_performance": _json_records(results["city_segment"]),
        "hourly_performance": _json_records(results["city_hour"]),
        "store_nights": _json_records(results["store_nights"]),
        "rider_cost_by_hour": _json_records(results["rider_costs"]),
        "daily_breakdown": _json_records(dashboard_detail),
        "hourly_breakdown": _json_records(results["hourly_breakdown"]),
        "experiment": experiment,
        "experiment_weekly": _json_records(weekly_preview),
        "forecast": _json_records(forecast),
        "daytime_behavior": daytime,
        "daytime_by_city": _json_records(results["daytime_by_city"]),
        "data_quality": audit,
        "night_repeat_by_city_group": _json_records(results["repeat_by_city_group"]),
        "night_repeat_by_city_group_week": _json_records(
            results["repeat_by_city_group_week"]
        ),
    }
    with (output_dir / "dashboard_data.json").open("w", encoding="utf-8") as file:
        json.dump(api_bundle, file, indent=2, ensure_ascii=False, allow_nan=False)
    backend_bundle = (
        Path(__file__).resolve().parents[1]
        / "backend"
        / "src"
        / "main"
        / "resources"
        / "analytics"
        / "dashboard_data.json"
    )
    if backend_bundle.parent.is_dir():
        shutil.copyfile(output_dir / "dashboard_data.json", backend_bundle)

    lines = [
        "# Zippto Night Owl — Data Analysis",
        "",
        f"**Analysis window:** {audit['launch_date_ist']} through "
        f"{audit['last_valid_order_date_ist']} (IST).",
        "",
        "This report was generated by `scripts/analyze_zippto.py` from the supplied CSV/JSON "
        "files. It excludes test rows and cancelled orders from delivered-order metrics, "
        "deduplicates repeated `(order_id, status)` records, converts UTC timestamps to IST, "
        "and links negative refund rows to the delivered parent order by removing the `-R` "
        "refund suffix. Night means local order time from 00:00 inclusive to 04:00 exclusive.",
        "",
        "## 12 business questions",
        "",
        "The query/calculation column states the exact aggregation logic used. Currency is INR.",
        "",
        _markdown_table(answers),
        "",
        "## Data quality and cleaning audit",
        "",
        f"- Raw rows: **{audit['raw_rows']:,}**; raw UTC-stamped rows: "
        f"**{audit['raw_utc_timestamp_rows']:,}**. UTC timestamps were shifted by +05:30; "
        "naive app timestamps were interpreted as IST.",
        f"- Duplicate rows removed: **{audit['duplicate_rows_removed_by_order_id_and_status']:,}** "
        f"by `(order_id, status)`; exact raw-row duplicates were "
        f"**{audit['raw_exact_duplicate_rows']:,}**. Per-status duplicate removals: "
        f"`{audit['duplicate_rows_removed_by_status']}`.",
        f"- Raw test-flagged rows: **{audit['raw_test_rows']:,}**; unique test records "
        f"excluded after deduplication: **{audit['unique_test_rows_excluded_after_dedup']:,}**.",
        "- Status counts (raw -> deduplicated -> after test exclusion): "
        + "; ".join(
            f"{status}: {audit['raw_status_counts'].get(status, 0):,} -> "
            f"{audit['status_counts_after_dedup'].get(status, 0):,} -> "
            f"{audit['status_counts_after_test_exclusion'].get(status, 0):,}"
            for status in ["DELIVERED", "REFUNDED", "CANCELLED"]
        )
        + ".",
        f"- Clean non-test rows: **{audit['cleaned_non_test_delivered_all_weeks']:,} delivered**, "
        f"**{audit['cleaned_non_test_refund_rows_all_weeks']:,} refunds**, and "
        f"**{audit['cleaned_non_test_cancelled_all_weeks']:,} cancelled**.",
        f"- City aliases normalized: **{audit['city_alias_rows_normalized']:,} rows**. "
        f"Raw spellings: `{audit['raw_city_spelling_counts']}`; normalized counts: "
        f"`{audit['normalized_city_counts_after_standardization']}`. "
        f"Unmapped cities, invalid timestamps, missing IDs, and orphan refunds are treated as "
        "errors rather than silently defaulted.",
        f"- UTC timestamp rows: **{audit['raw_utc_timestamp_rows']:,} raw -> "
        f"{audit['canonical_utc_rows_after_dedup']:,} after deduplication -> "
        f"{audit['canonical_utc_rows_after_test_exclusion']:,} after test exclusion**. "
        "Those values were converted to IST before date/hour bucketing.",
        f"- Refund rows: **{audit['raw_status_counts'].get('REFUNDED', 0):,} raw -> "
        f"{audit['cleaned_non_test_refund_rows_all_weeks']:,} cleaned**. They remain "
        "negative GMV refund records linked to their delivered parent, not order-volume rows.",
        f"- Store fixed costs include **{audit['night_store_nights_in_scope']:,}** "
        f"night-enabled store-nights, including **"
        f"{audit['night_store_nights_with_zero_delivered_orders']:,}** with zero delivered "
        f"night orders; total fixed cost is **INR "
        f"{audit['night_store_fixed_cost_total_inr']:,.2f}**.",
        "",
        "### Before/after cleaning register",
        "",
        "| Data issue | Rows affected | Cleaning action | Before | After |",
        "| --- | ---: | --- | ---: | ---: |",
        f"| Duplicate `(order_id, status)` rows | {audit['duplicate_rows_removed_by_order_id_and_status']:,} | Keep one canonical row per event; prefer app when normalized values agree | {audit['raw_rows']:,} | {audit['cleaned_unique_rows_including_tests']:,} |",
        f"| City aliases/case/whitespace variants | {audit['city_alias_rows_normalized']:,} | Map known aliases to four canonical cities; retain original spelling in raw layer | {audit['raw_rows']:,} | {audit['raw_rows']:,} |",
        f"| UTC timestamp rows | {audit['raw_utc_timestamp_rows']:,} | Convert Z-suffixed timestamps to Asia/Kolkata; keep source timestamp in raw layer | {audit['raw_utc_timestamp_rows']:,} UTC-stamped | 0 unconverted in cleaned rows |",
        f"| Test-flagged rows | {audit['raw_test_rows']:,} raw / {audit['unique_test_rows_excluded_after_dedup']:,} unique | Exclude source-marked tests only after duplicate resolution | {audit['cleaned_unique_rows_including_tests']:,} unique | {audit['cleaned_unique_rows_including_tests'] - audit['unique_test_rows_excluded_after_dedup']:,} non-test |",
        f"| Refund events | {audit['raw_status_counts'].get('REFUNDED', 0):,} raw / {audit['cleaned_non_test_refund_rows_all_weeks']:,} clean | Retain negative refund events and link them to delivered parent orders; do not treat as delivered orders | {audit['raw_status_counts'].get('REFUNDED', 0):,} | {audit['cleaned_non_test_refund_rows_all_weeks']:,} linked non-test refunds |",
        f"| Cancelled events | {audit['raw_status_counts'].get('CANCELLED', 0):,} raw | Deduplicate and retain separately; exclude from delivered-order metrics | {audit['raw_status_counts'].get('CANCELLED', 0):,} | {audit['cleaned_non_test_cancelled_all_weeks']:,} clean cancelled |",
        f"| Invalid timestamps / missing identifiers | {audit['invalid_timestamp_rows']:,} invalid timestamps; {sum(audit['missing_identifiers_in_raw'].values()):,} missing identifiers | Fail fast if present; none required imputation | 0 valid-quality violations found | 0 |",
        "",
        "### Decisions and definitions",
        "",
        "- Duplicate handling: one record per `(order_id, status)`, preferring the app row "
        "when the same transaction is present in both systems. Before removal, the duplicate "
        "rows are checked for agreement on normalized timestamp, city, customer, store, "
        "amounts, and status.",
        "- Refund handling: each negative refund is linked to its delivered parent; refund "
        "GMV is counted against the parent order's city, date, and night/day classification. "
        "Refund rates use the absolute refunded GMV divided by delivered GMV.",
        "- AOV is delivered GMV (not net GMV) per delivered order. On-time means "
        "`delivered_minutes <= promised_minutes`.",
        "- Net revenue per order is `22% * (GMV - discount + linked refund GMV) + delivery "
        "fee`. Variable contribution subtracts hourly rider cost and INR 7 packaging.",
        "- Night contribution subtracts INR 2,300 for every night-enabled store on every "
        "calendar night from launch through the last valid order date, including zero-order "
        "store-nights. The city-level fixed cost is assigned to that city's night orders only "
        "for per-order reporting; the underlying store-night ledger remains available.",
        "- Day contribution carries no night-store fixed cost. Hour-band tables show variable "
        "contribution and list fixed store cost separately at city-night level rather than "
        "arbitrarily assigning it to one hour.",
        "",
        "## Unit economics",
        "",
        _markdown_table(
            segment_summary,
            [
                "segment", "delivered_orders", "gmv_inr", "discount_inr",
                "refund_gmv_inr", "net_revenue_inr", "rider_cost_inr",
                "packaging_cost_inr", "night_store_cost_inr",
                "contribution_margin_inr", "contribution_margin_per_order_inr",
            ],
        ),
        "",
        f"Night contribution is **{'positive' if night_margin_row['contribution_margin_per_order_inr'] > 0 else 'negative'}** "
        f"at INR {night_margin_row['contribution_margin_per_order_inr']:,.2f} per delivered "
        f"night order after fixed store costs; day contribution is "
        f"INR {day_margin_row['contribution_margin_per_order_inr']:,.2f} per delivered order.",
        "",
        "City-level fixed-cost-adjusted results are in `unit_economics_by_city.csv`; the "
        "city/hour-band breakdown and full store-night ledger are also provided as CSVs.",
        "",
        "### City-level night/day contribution",
        "",
        _markdown_table(
            results["city_segment"],
            [
                "city", "segment", "delivered_orders", "contribution_margin_inr",
                "contribution_margin_per_order_inr", "night_store_cost_inr",
            ],
        ),
        "",
        "### City and hour-band contribution",
        "",
        _markdown_table(
            results["city_hour"],
            [
                "city", "hour_band", "delivered_orders", "variable_contribution_inr",
                "variable_contribution_per_order_inr", "night_store_cost_inr",
            ],
        ),
        "",
        "The hour-band table reports variable contribution by order hour. The displayed "
        "night-store fixed cost is a city-level nightly total, not a second per-hour charge.",
        "",
        "## Customer daytime behaviour",
        "",
        f"Customers with at least one night order averaged "
        f"{daytime['day_orders_per_customer']['treatment_mean']:.2f} day orders per customer; "
        f"customers without night orders averaged "
        f"{daytime['day_orders_per_customer']['control_mean']:.2f}. The descriptive difference "
        f"is {daytime['day_orders_per_customer']['difference']:.2f} day orders per customer "
        f"(95% CI {daytime['day_orders_per_customer']['ci95_lower']:.2f} to "
        f"{daytime['day_orders_per_customer']['ci95_upper']:.2f}; Welch p="
        f"{daytime['day_orders_per_customer']['p_value']:.4g}). This cohort comparison is "
        "not causal; cohort membership is determined using post-launch behavior.",
        "",
        "## Four-week night-demand forecast",
        "",
        "Model: ordinary least-squares linear trend on observed weekly delivered night-order "
        "counts, with 95% prediction intervals using the residual variance and Student-t "
        "critical values. This small-sample trend forecast is a directional baseline, not a "
        "guarantee; it does not model seasonality, holidays, weather, capacity, or promotions.",
        "",
        _markdown_table(forecast),
        "",
        "## Experiment readout",
        "",
        "Randomization unit and denominator: one assigned customer, including assigned users "
        "with zero night orders. Outcomes are post-launch cleaned delivered night orders.",
        "",
        f"- Assigned users: **{experiment['assigned_users']:,}** "
        f"({experiment['group_sizes']}).",
        f"- Randomization is at the **customer ID** level. Assignment counts by city have "
        f"chi-square p={experiment['baseline_balance']['city_chi_square']['p_value']:.4g}; "
        f"signup-age difference (free delivery - control) is "
        f"{signup_balance['difference']:.2f} days "
        f"(95% CI {signup_balance['ci95_lower']:.2f} to "
        f"{signup_balance['ci95_upper']:.2f}; p={signup_balance['p_value']:.4g}).",
        f"- **{experiment['unknown_assigned_customers_without_any_clean_delivered_order']:,}** "
        "assigned users had no cleaned delivered order anywhere in the data; they remain in "
        "the intent-to-treat denominator with zero outcomes.",
        f"- Pre-launch delivered orders per assigned user: free-delivery "
        f"{experiment['prelaunch_delivered_orders_per_user']['free_delivery']:.4f}; control "
        f"{experiment['prelaunch_delivered_orders_per_user']['control']:.4f}. "
        "The corresponding Welch test and 95% interval are recorded in "
        "`experiment_readout.json`.",
        f"- Night conversion: free-delivery "
        f"{conversion_metrics['treatment_mean'] * 100:.2f}%; control "
        f"{conversion_metrics['control_mean'] * 100:.2f}%; difference "
        f"{conversion_metrics['difference'] * 100:.2f} percentage points "
        f"(95% CI {conversion_metrics['ci95_lower'] * 100:.2f} to "
        f"{conversion_metrics['ci95_upper'] * 100:.2f}; Welch p="
        f"{conversion_metrics['p_value']:.4g}).",
        f"- Night orders per assigned user: free-delivery "
        f"{night_orders_metrics['treatment_mean']:.4f}; control "
        f"{night_orders_metrics['control_mean']:.4f}; lift "
        f"{night_orders_metrics['relative_lift_pct']:.2f}% "
        f"(difference 95% CI "
        f"{night_orders_metrics['ci95_lower']:.4f} to "
        f"{night_orders_metrics['ci95_upper']:.4f}; Welch p="
        f"{night_orders_metrics['p_value']:.4g}).",
        f"- Night variable contribution per assigned user: free-delivery "
        f"INR {cm_metrics['treatment_mean']:.2f}; control "
        f"INR {cm_metrics['control_mean']:.2f}; difference "
        f"INR {cm_metrics['difference']:.2f} "
        f"(95% CI INR {cm_metrics['ci95_lower']:.2f} to "
        f"{cm_metrics['ci95_upper']:.2f}; Welch p={cm_metrics['p_value']:.4g}). "
        "This excludes common fixed store-night costs.",
        f"- Night AOV among customers with at least one night order: free-delivery "
        f"INR {aov_metrics['treatment_mean']:.2f}; control "
        f"INR {aov_metrics['control_mean']:.2f}; difference "
        f"INR {aov_metrics['difference']:.2f} "
        f"(95% CI INR {aov_metrics['ci95_lower']:.2f} to "
        f"{aov_metrics['ci95_upper']:.2f}; Welch p={aov_metrics['p_value']:.4g}). "
        "This is conditional on post-treatment conversion and is descriptive, not an "
        "unbiased treatment effect on AOV.",
        f"- All-delivery outcomes per assigned user: conversion free-delivery "
        f"{general_metrics['converter']['treatment_mean'] * 100:.2f}% vs control "
        f"{general_metrics['converter']['control_mean'] * 100:.2f}% "
        f"(p={general_metrics['converter']['p_value']:.4g}); delivered order frequency "
        f"{general_metrics['delivered_orders']['treatment_mean']:.4f} vs "
        f"{general_metrics['delivered_orders']['control_mean']:.4f}; AOV among customers "
        f"with delivered orders INR {general_metrics['average_order_value']['treatment_mean']:.2f} "
        f"vs INR {general_metrics['average_order_value']['control_mean']:.2f}; daytime orders "
        f"{general_metrics['daytime_orders']['treatment_mean']:.4f} vs "
        f"{general_metrics['daytime_orders']['control_mean']:.4f}. Full 95% intervals and "
        "p-values are in `experiment_readout.json`.",
        "",
        "**Decision signal:** free delivery increased night orders per assigned user, but "
        "reduced variable contribution per assigned user; that does not establish positive "
        "incremental economics. Total night operations are also loss-making after fixed "
        "store costs in this observed window.",
        "",
        "Weekly orders per assigned customer are shown below and exported to "
        "`experiment_weekly.csv`; week 1 begins on launch day. Weekly movements are "
        "descriptive and should not be read as proof of a novelty effect by themselves.",
        "",
        _markdown_table(
            weekly_preview,
            [
                "week_since_launch", "free_delivery_users", "control_users",
                "free_delivery_night_orders_per_user", "control_night_orders_per_user",
                "relative_lift_pct", "ci95_lower_orders_per_user",
                "ci95_upper_orders_per_user", "p_value",
            ],
        ),
        "",
        "## Limitations",
        "",
        "- Experiment estimates use customer-level Welch comparisons and 95% confidence "
        "intervals on randomized assignment. Conditional AOV is subject to post-treatment "
        "selection; weekly comparisons are exploratory and not adjusted for multiple testing.",
        "- Fixed store costs are charged through the last valid delivered/cancelled order date "
        "in the provided data. If the intended accounting close date is different, update the "
        "date window in the script and rerun.",
        "",
        "## Reproduce",
        "",
        "```powershell",
        'python scripts\\analyze_zippto.py --data-dir "C:\\path\\to\\zippto_night_owl_v1.1" --output-dir reports\\generated',
        "```",
        "",
        "Install dependencies with `python -m pip install -r requirements.txt`; the script "
        "uses pandas, NumPy, and SciPy.",
        "",
    ]
    report_path = output_dir / "analysis_report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    quality_lines = [
        "# Zippto data quality audit",
        "",
        "| Issue | Rows affected | Cleaning action | Before | After |",
        "| --- | ---: | --- | ---: | ---: |",
        f"| Duplicate `(order_id, status)` rows | {audit['duplicate_rows_removed_by_order_id_and_status']:,} | Keep one canonical event after conflict checks | {audit['raw_rows']:,} raw rows | {audit['cleaned_unique_rows_including_tests']:,} unique rows |",
        f"| City aliases/case/whitespace | {audit['city_alias_rows_normalized']:,} | Normalize known aliases; preserve source value | {audit['raw_rows']:,} | {audit['raw_rows']:,} |",
        f"| UTC timestamps | {audit['raw_utc_timestamp_rows']:,} | Convert Z-suffixed timestamps to Asia/Kolkata; retain source timestamp | {audit['raw_utc_timestamp_rows']:,} UTC | 0 unconverted |",
        f"| Test orders | {audit['raw_test_rows']:,} raw / {audit['unique_test_rows_excluded_after_dedup']:,} unique | Exclude source-marked tests after dedup | {audit['cleaned_unique_rows_including_tests']:,} unique | {audit['cleaned_unique_rows_including_tests'] - audit['unique_test_rows_excluded_after_dedup']:,} non-test |",
        f"| Refund events | {audit['raw_status_counts'].get('REFUNDED', 0):,} raw / {audit['cleaned_non_test_refund_rows_all_weeks']:,} clean | Retain negative refund rows and link to delivered parents | {audit['raw_status_counts'].get('REFUNDED', 0):,} | {audit['cleaned_non_test_refund_rows_all_weeks']:,} |",
        f"| Cancelled events | {audit['raw_status_counts'].get('CANCELLED', 0):,} raw | Deduplicate; retain in cancelled fact, exclude from delivered metrics | {audit['raw_status_counts'].get('CANCELLED', 0):,} | {audit['cleaned_non_test_cancelled_all_weeks']:,} |",
        f"| Invalid timestamps / missing IDs | {audit['invalid_timestamp_rows']:,} invalid; {sum(audit['missing_identifiers_in_raw'].values()):,} missing identifiers | Fail fast; no imputation required | 0 valid-quality violations | 0 |",
        "",
        "Refund rows are transactions, not duplicate delivered orders. Data-quality violations "
        "that could make a financial result ambiguous (unknown city, conflicting duplicate, "
        "orphan refund, missing required timestamp) stop the pipeline instead of being silently dropped.",
        "",
        f"Full audit JSON: `data_quality_audit.json`. Source dictionary: `data_dictionary.csv`. "
        f"Source mapping: `source_to_database_mapping.csv`.",
    ]
    quality_report = output_dir / "data_quality_report.md"
    quality_report.write_text("\n".join(quality_lines), encoding="utf-8")
    web_reports = Path(__file__).resolve().parents[1] / "frontend" / "public" / "reports"
    if web_reports.is_dir():
        (web_reports / "generated").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(report_path, web_reports / "generated" / "analysis_report.md")
        shutil.copyfile(quality_report, web_reports / "generated" / "data_quality_report.md")
        memo_path = Path(__file__).resolve().parents[1] / "reports" / "CFO_MEMO.md"
        shutil.copyfile(memo_path, web_reports / "CFO_MEMO.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory containing the supplied dataset files.")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/generated"))
    args = parser.parse_args()
    frames, audit = load_and_clean(args.data_dir)
    results = analyze(frames, audit, args.data_dir)
    write_outputs(results, args.output_dir)
    print(f"Analysis complete. Outputs written to {args.output_dir.resolve()}")
    print(results["answers"][["question", "metric", "answer", "unit"]].to_string(index=False))


if __name__ == "__main__":
    main()
