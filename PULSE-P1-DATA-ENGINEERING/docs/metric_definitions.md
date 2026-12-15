# PULSE P1 — Metric Definitions

Metric version `p1.metrics.1.0.0` · feature version `p1.features.1.0.0` · rule version `p1.rules.1.0.0`.
All money is **integer paise** (₹1 = 100 paise). All dates are merchant-local (Asia/Kolkata) calendar dates.
Windows are inclusive on both ends. The default analysis date is the last history day (2026-11-27).

## 1. Building blocks

| Term | Definition |
|---|---|
| Valid record | A transaction row with no ERROR rule (`dq_status` VALID or VALID_WITH_WARNING). |
| Payment attempt | Valid `PURCHASE` row, status SUCCESS or FAILED. |
| Successful purchase | Valid `PURCHASE` with `transaction_status = SUCCESS` (and `payment_status = SUCCESS`). |
| Failed payment | Valid `PURCHASE` with status FAILED. Counted as an attempt, **never** as a purchase. |
| Refund | Valid `REFUND` row linked to a valid successful purchase of the same merchant and customer. Never a purchase. |
| Reversal | Valid `REVERSAL` row that cancels the full amount of a linked successful purchase. |
| **Qualifying purchase** | Successful purchase that is **not reversed** and has **net value > 0** after refunds. A partial refund keeps it qualifying; a full refund does not. |

## 2. Financial treatment

| Value | Formula |
|---|---|
| Gross purchase value | Σ amount of successful purchases (including ones later refunded/reversed — the money was captured). |
| Refund value | Σ valid refund amounts, attributed to the **original purchase date**. |
| Reversal value | Σ valid reversal amounts, attributed to the original purchase date. |
| Net purchase value | Gross − refunds − reversals. |
| Average transaction value (ATV) | round_half_up(gross / successful purchases). |
| Net value per qualifying purchase | round_half_up(net / qualifying purchases). |

Attribution to the purchase date keeps daily/weekly/monthly totals consistent with headline totals
(tested: Σ daily gross = Σ monthly gross = merchant gross). Consequence: a late refund restates the period of the original purchase.

## 3. RFM (customer level, as of analysis date)

| Component | Definition | Window | Null handling |
|---|---|---|---|
| Recency | analysis_date − date of last qualifying purchase (days) | full history | null if no qualifying purchase |
| Frequency | count of qualifying purchases in (analysis_date − 90, analysis_date] | 90 days | 0 |
| Monetary (gross / net) | Σ gross / Σ net of successful purchases in the same 90 days | 90 days | 0 |
| R/F/M scores | within-merchant quintiles 1..5 over customers with ≥1 qualifying purchase (rank, ties averaged). R: more recent = higher. | — | null for customers without purchases (not 1) |
| rfm_code | e.g. `545` | — | null |

Merchant-level RFM (`data/features/rfm_summary.json`): customers scored, median recency, mean frequency, mean net monetary, score distributions.
Customer-level and transaction-level metrics are never mixed: customer counts are distinct customers; transaction counts are rows.

## 4. Repeat-purchase rate (primary signal metric)

For a window **W** of L days and its **base window B** = the L days immediately before W:

| Item | Definition |
|---|---|
| Denominator | distinct customers with ≥1 qualifying purchase in B (the base cohort) |
| Numerator (repeat customers) | base-cohort customers with ≥1 qualifying purchase in W |
| Rate | numerator / denominator (4 d.p.) |
| Non-repeat count | denominator − numerator |
| Current-period rate | W = last L days ending on the analysis date, B = the L days before that |
| Previous-period rate | same calculation shifted back one window (W−1 with base W−2) |
| Absolute change | (current − previous) × 100, in percentage points |
| Relative change | (current − previous) / previous × 100 |
| Campaign-eligible in denominator | base-cohort customers who are ELIGIBLE (consent, no opt-out, active, DQ ok) |

Window lengths: 28 days (primary — masterplan "prior comparable four-week period"), 30, 60, 90 days, and six consecutive
30-day periods for the historical trend.

**Why this definition.** It answers "of the customers who bought recently, how many came back?" A lapse lowers it directly.
The alternative "share of active customers with ≥2 purchases in W" is reported too (`within_window_repeat_rate`) but it is a
weak lapse signal: customers who stop buying simply leave its denominator.

**Insufficient data.** Rates are `null` (never 0) when:
- `INCOMPLETE_WINDOW`: B starts before the first history day (e.g. the previous 90-day window, and trend period P01);
- `INSUFFICIENT_DATA`: denominator < 30 (`repeat_purchase.min_denominator_for_rate`).
A change is reported only when both windows are `OK` (`comparison_status = COMPARABLE`).

**Refunds and reversals.** A reversed or fully-refunded purchase is not qualifying, so it neither puts a customer into the
base cohort nor counts as their return.

**New customers (measurable).** Customers registered on/after the history start whose first qualifying purchase falls in W.

**Secondary fields per window.** `active_customers_in_window`, `one_time_customers_in_window` (exactly 1 qualifying purchase in W),
`multi_purchase_customers_in_window`, `within_window_repeat_rate`.

## 5. Signal evidence (masterplan prototype criteria)

From masterplan v6 §5: decline of ≥ 5 pp vs the prior comparable four-week period, ≥ 500 customers in the window, fresh data.
P1 reports `meets_decline_threshold`, `meets_min_sample` (current denominator ≥ 500), `data_fresh` (latest ingestion ≤ 48 h before as-of)
and `all_criteria_met`. These are evidence fields — P1 does not raise alerts.

## 6. Segments (rule version `p1.segments.1.0.0`)

Evaluated in order, first match wins; thresholds in `config/analytics_config.yaml → segments`.

| Order | Segment | Rule | Reasoning |
|---|---|---|---|
| 1 | NO_PURCHASE_HISTORY | no qualifying purchase in the history | cannot be scored on behaviour |
| 2 | LAPSED | recency ≥ 45 days | ~1.5 months without a purchase is long relative to these merchants' cadence (median recency ≈ 28–34 days) |
| 3 | REGULAR | recency ≤ 30 days **and** ≥ 4 qualifying purchases in 90 days | roughly one purchase every three weeks or more often |
| 4 | OCCASIONAL | everything else with a purchase in the last 44 days | bought recently but not at a regular cadence |

These thresholds are P1 assumptions inferred from the synthetic purchase cadence, not masterplan requirements, and need team approval.
Per-merchant overrides are supported (`per_merchant_overrides`).

## 7. Other customer features

See `docs/data_dictionary.md` (Customer features) for every feature's formula, window, units, null handling and source.
Activity trend compares qualifying purchases in the current vs previous 28 days: `INACTIVE` (0 and 0), `INSUFFICIENT_DATA`
(fewer than 2 combined), `NEW_ACTIVITY` (0 → >0), `DECLINING` / `INCREASING` (relative change ≤ −34% / ≥ +34%), else `STABLE`.

## 8. Merchant metrics

`data/features/merchant_metrics.json` and each MerchantEvidencePack:

| Metric | Definition |
|---|---|
| total_registered_customers | customers in the cleaned customer master |
| customers_with_successful_purchase / qualifying_purchase | distinct customers with ≥1 such purchase (history) |
| active_customers_last_30d | distinct customers with a qualifying purchase in the last 30 days |
| repeat / one-time customers (history) | ≥2 / exactly 1 qualifying purchase in the history |
| total_transaction_records | all valid rows (attempts + refunds + reversals) |
| average_purchases_per_customer | qualifying purchases / customers with a qualifying purchase |
| payment_failure_rate | failed payments / payment attempts |
| lifetime_repeat_customer_share | repeat customers / customers with a qualifying purchase (history) |
| retention indicators | segment mix, lapsed share, activity-trend mix, 30-day repeat-rate trend |

Period summaries (`data/features/merchant_{daily,weekly,monthly,rolling_30d}_summary`): successful/qualifying purchases,
failed payments, gross/refund/reversal/net, ATV, active customers, new customers, `is_complete`
(weeks and calendar months that are cut by the history edges are flagged incomplete; November 2026 has 27 of 30 days).
