# CFO decision memo: Zippto Night Owl

**Decision: Modify and tightly target the midnight-to-4 AM service; do not expand free delivery city-wide.**

## Evidence

1. **Night orders are loss-making after fixed operating costs.** Across 29,343 cleaned delivered night orders from 28 September through 22 November 2026, contribution was **−INR 714,893**, or **−INR 24.36 per order**. The same calculation gives **+INR 94.88 per day order**.
2. **Fixed store costs are material, but variable contribution is positive.** Night orders produced INR 1.346M variable contribution before INR 2.061M of night store costs. The fixed-cost allocation includes 896 night-enabled store-nights. This suggests testing consolidated locations / operating hours before treating night demand as inherently unprofitable.
3. **Free delivery buys frequency but worsens contribution.** Treatment generated 0.7467 night orders per assigned user versus 0.6501 in control, a 14.85% lift (95% CI for the absolute difference: 0.0670–0.1262 orders/user). However, night variable contribution was INR 25.71 vs INR 38.44 per assigned user, a treatment-control difference of **−INR 12.73** (95% CI −INR 14.35 to −INR 11.12). More orders alone do not justify the subsidy.

## Action

- Keep night service only in locations and store-hours that meet a contribution hurdle after fully allocated fixed costs; prioritize a controlled city/store-night test.
- End blanket free delivery. If retained, cap it to a randomized, time-limited test with pre-registered contribution per assigned user as the primary outcome.
- Track capacity, customer service, delivery reliability, refunds, and store-night utilization alongside order lift.

## Risks and limitations

The supplied observation window is eight weeks after launch, not a long-term habit study. The experiment’s order-frequency result is statistically clear, but the variable-margin outcome is negative and fixed costs are shared operating costs. The AOV comparison is conditional on post-treatment ordering. Weekly comparisons are exploratory. Confirm the accounting treatment for refund-linked revenue and store-cost allocation before making a permanent rollout decision.

*Source: reproducible analysis in `scripts/analyze_zippto.py`; figures are from the supplied CSV dataset, with cleaned records and assumptions described in `reports/generated/analysis_report.md`.*
