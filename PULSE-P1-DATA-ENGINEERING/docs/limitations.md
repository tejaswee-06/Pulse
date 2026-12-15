# PULSE P1 — Limitations and Assumptions

## Data
1. **Everything is synthetic.** No figure is a real merchant result, a Paytm data point or an observed uplift.
2. Behaviour parameters (archetypes, rates, baskets, churn, lapse shock, consent shares, failure/refund/reversal rates,
   fault counts) are P1 assumptions — the masterplan does not specify them. See `docs/scenario_design.md §1`.
3. Repeat-rate *levels* (~55–60%) differ from Appendix G's illustrative 34%/33%. The required behaviour (A and B decline ≥ 5 pp,
   C does not) holds on the default seed; levels were not forced.
4. Sampling noise: with ~550 customers per denominator the difference between two windows has a ~±6 pp 95% band. On seeds 1–6, Merchant B's
   decline missed −5 pp once (seed 4: −4.74 pp). The default seed is the agreed fixture.
5. No festival/seasonal effects by default (Diwali 2026 falls inside the current window); `seasonal_events` can add them.
6. One timezone (Asia/Kolkata) and one currency (INR). Multi-timezone merchants are not exercised.
7. Payment records carry no product, SKU, margin or verified identity; no basket-level analytics are possible.
8. Appendix G case D (control contamination) is not generated — it needs P3's assignment/exposure data.

## Method
9. Refunds and reversals are attributed to the original purchase date. A late refund restates an earlier period.
10. The repeat-purchase rate is descriptive. It says *that* fewer customers returned, not *why*.
11. With 180 days of history, the previous 90-day window is always `INCOMPLETE_WINDOW`, and trend period P01 has no base.
12. Segment thresholds (regular ≥ 4 purchases in 90 days and recency ≤ 30; lapsed ≥ 45 days) are inferred from synthetic cadence.
13. RFM quintiles are within-merchant ranks; they are not comparable across merchants.
14. Conflicting duplicate customer records keep the first copy (so transactions still resolve) but the customer is ineligible.
15. Customer master and consent events disagreeing is resolved with the most restrictive state (opt-out / denial wins).
16. Late-arriving data is clamped to the as-of time; records that "have not arrived yet" are not modelled.
17. The merchant DQ status thresholds (0.5% / 2% error rows) are P1 proposals. All three merchants are `PASS_WITH_WARNINGS`
    because ~1% of rows carry injected faults by design.

## Engineering
18. File-based outputs only (no database, no API). P3 owns persistence and APIs.
19. Full-dataset processing in memory (~17k transactions run in ~12 s). Fine for the fixture, not tuned for millions of rows.
20. Parquet files are not byte-identical across library versions; reproducibility is checked on content hashes.
