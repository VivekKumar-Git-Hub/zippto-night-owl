import unittest

import pandas as pd

from scripts.analyze_zippto import (
    _city_name,
    _read_sql_answers,
    _welch_difference,
)
from scripts.ingest_postgres import (
    _city_name as ingestion_city_name,
    _raw_orders_frame,
    _refunds_frame,
)


class AnalysisHelpersTest(unittest.TestCase):
    def test_city_aliases_normalize_and_unknown_city_stays_missing(self):
        actual = _city_name(
            pd.Series([" BOMBAY ", "Bangalore", "Gurgaon", "Hyd", "Pune"])
        )
        self.assertEqual(
            actual.iloc[:4].tolist(),
            ["Mumbai", "Bengaluru", "Gurugram", "Hyderabad"],
        )
        self.assertTrue(pd.isna(actual.iloc[4]))

    def test_welch_interval_contains_independent_difference(self):
        result = _welch_difference(
            pd.Series([1, 2, 3, 4], dtype=float),
            pd.Series([0, 1, 1, 2], dtype=float),
        )
        self.assertAlmostEqual(result["difference"], 1.5)
        self.assertLessEqual(result["ci95_lower"], result["difference"])
        self.assertGreaterEqual(result["ci95_upper"], result["difference"])
        self.assertGreaterEqual(result["p_value"], 0)
        self.assertLessEqual(result["p_value"], 1)

    def test_business_question_sql_contains_all_12_statements(self):
        queries = _read_sql_answers()
        self.assertEqual(set(queries), set(range(1, 13)))
        self.assertTrue(all(query.endswith(";") for query in queries.values()))

    def test_postgres_loader_imports_the_shared_city_normalizer(self):
        actual = ingestion_city_name(pd.Series(["BOMBAY", "Bangalore"]))
        self.assertEqual(actual.tolist(), ["Mumbai", "Bengaluru"])

    def test_postgres_staging_frames_have_unique_columns_and_parent_refund_city(self):
        raw = pd.DataFrame([{
            "_raw_row": 1,
            "order_id": "O1",
            "customer_id": "C1",
            "store_id": "S1",
            "rider_id": "R1",
            "city": "Mumbai",
            "city_raw": "BOMBAY",
            "created_at": "2026-09-28 01:00:00",
            "source_system": "app",
            "status": "DELIVERED",
            "gmv": 100.0,
            "discount": 0.0,
            "delivery_fee": 15.0,
            "promo_code": None,
            "promised_minutes": 10,
            "delivered_minutes": 8.0,
            "is_test": False,
        }])
        refund = pd.DataFrame([{
            "order_id": "O1-R",
            "parent_order_id": "O1",
            "customer_id": "C1",
            "store_id": "S1",
            "city": "Mumbai",
            "parent_city": "Mumbai",
            "created_at_ist": pd.Timestamp("2026-09-28 03:00:00"),
            "refund_gmv": -25.0,
            "source_system": "app",
        }])

        raw_frame = _raw_orders_frame(raw)
        refund_frame = _refunds_frame(refund)

        self.assertTrue(raw_frame.columns.is_unique)
        self.assertEqual(raw_frame.loc[0, "city_raw"], "BOMBAY")
        self.assertTrue(refund_frame.columns.is_unique)
        self.assertEqual(refund_frame.loc[0, "city"], "Mumbai")


if __name__ == "__main__":
    unittest.main()
