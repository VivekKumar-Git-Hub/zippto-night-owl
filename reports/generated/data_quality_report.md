# Zippto data quality audit

| Issue | Rows affected | Cleaning action | Before | After |
| --- | ---: | --- | ---: | ---: |
| Duplicate `(order_id, status)` rows | 3,702 | Keep one canonical event after conflict checks | 340,249 raw rows | 336,547 unique rows |
| City aliases/case/whitespace | 102,359 | Normalize known aliases; preserve source value | 340,249 | 340,249 |
| UTC timestamps | 102,224 | Convert Z-suffixed timestamps to Asia/Kolkata; retain source timestamp | 102,224 UTC | 0 unconverted |
| Test orders | 917 raw / 900 unique | Exclude source-marked tests after dedup | 336,547 unique | 335,647 non-test |
| Refund events | 10,128 raw / 10,005 clean | Retain negative refund rows and link to delivered parents | 10,128 | 10,005 |
| Cancelled events | 8,793 raw | Deduplicate; retain in cancelled fact, exclude from delivered metrics | 8,793 | 8,661 |
| Invalid timestamps / missing IDs | 0 invalid; 0 missing identifiers | Fail fast; no imputation required | 0 valid-quality violations | 0 |

Refund rows are transactions, not duplicate delivered orders. Data-quality violations that could make a financial result ambiguous (unknown city, conflicting duplicate, orphan refund, missing required timestamp) stop the pipeline instead of being silently dropped.

Full audit JSON: `data_quality_audit.json`. Source dictionary: `data_dictionary.csv`. Source mapping: `source_to_database_mapping.csv`.