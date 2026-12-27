# AI use and verification record

## AI assistance

AI was used to help structure the reproducible analysis, propose candidate cleaning rules, generate analysis/reporting code, draft SQL, and turn validated metrics into a concise business narrative.

## Validation performed

- Inspected actual source columns and representative records before selecting join keys and transformation rules.
- Executed the cleaning pipeline against the supplied 340,249-row order file.
- Checked timestamp/source consistency, duplicate conflicts after IST/city normalization, refund parent linkage, status/test counts, city/store agreement, and database foreign-key candidates.
- Recomputed key counts and financial totals from the generated clean outputs and checked the experiment confidence intervals.
- SQL, schema, Python code, and report values are subject to automated assertions and database reconciliation before being treated as verified.

## Specific incorrect or misleading suggestion caught

An initial SQL draft joined raw refund-event rows directly to delivered parent orders and summed parent GMV in the same aggregation. When a parent has multiple refund events, that join duplicates its GMV and inflates the denominator. The query was corrected to aggregate refund events by parent order first, then join the single refund total to each parent. This issue was identified by reviewing join cardinality against the observed refund identifiers and by comparing the query shape with the independently calculated Pandas output.

## Human review still required

The analyst must confirm whether net revenue should be represented using the supplied 22% gross margin on discounted goods plus delivery fee (used here), and whether fixed store costs should be assigned to the city-night portfolio as implemented. AI-generated code and prose are not a substitute for accounting-owner confirmation or review of the experimental design.
