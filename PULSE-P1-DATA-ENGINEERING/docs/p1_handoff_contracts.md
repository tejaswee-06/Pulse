# PULSE P1 — Handoff Contracts (proposed, for P2 / P3 review)

These are **proposed** data contracts. They follow the packet definitions in masterplan v6 §22.5–22.6
(CustomerFeaturePack P1→P2, MerchantEvidencePack P1→P3). No existing P2/P3 API is assumed; P2 and P3
should review field names and semantics before integrating. All payloads are synthetic
(`is_synthetic: true`).

| Pack | Consumer | Location | Format | Schema |
|---|---|---|---|---|
| CustomerFeaturePack | P2 | `data/exports/customer_feature_pack/` | Parquet + CSV rows, JSON manifest/summaries | `CustomerFeatureRecord`, `CustomerFeaturePackManifest` in `src/pulse_p1/schemas/` |
| MerchantEvidencePack | P3 | `data/exports/merchant_evidence_pack/` | One JSON per merchant + `index.json` | `MerchantEvidencePack` |
| DataQualityReport | P2 + P3 | `data/exports/data_quality_report/` (copy of `data/reports/`) | JSON (+ CSV views in `data/reports/`) | `DataQualityReport` |

## Versions

| Version key | Value | Changes when |
|---|---|---|
| `schema_version` | `p1.schema.1.0.0` | any field is added/renamed/removed |
| `feature_version` | `p1.features.1.0.0` | any feature formula changes |
| `metric_version` | `p1.metrics.1.0.0` | any merchant metric definition changes |
| `rule_version` | `p1.rules.1.0.0` | validation or repeat-rate rules change |
| `segment_rule_version` | `p1.segments.1.0.0` | segment thresholds/order change |
| `eligibility_rule_version` | `p1.eligibility.1.0.0` | eligibility checks change |
| `export_version` | `p1.exports.1.0.0` | pack layout changes |
| `dataset_id` | `PULSE-P1-<seed>-<config hash>` | seed or generator config changes |

All versions live in `config/analytics_config.yaml → versions`. Every pack carries the same `dataset_id`.

## 1. What P2 receives — CustomerFeaturePack

Files:
- `customer_features.parquet` / `.csv` — one row per customer (4,200 rows by default), validated against `CustomerFeatureRecord`.
- `segment_summaries.json` — per merchant × segment: `segment_id, merchant_id, segment_name, definition, segmentation_rules, customer_count, eligible_count, excluded_count, exclusion_breakdown, analysis_date, rule_version`.
- `manifest.json` — versions, analysis windows, record counts, the full field list with formulas (`fields`), eligibility semantics and dataset-level DQ totals.
- `sample_records.json` — 3 rows per merchant for review.

P2 can score and rank opportunities from this pack alone; it does not need the raw transactions.
Field definitions: `docs/data_dictionary.md` (section "Customer features") and `manifest.json → fields`.

Example manifest (trimmed):

```json
{
  "pack_type": "CustomerFeaturePack",
  "schema_version": "p1.schema.1.0.0",
  "export_version": "p1.exports.1.0.0",
  "feature_version": "p1.features.1.0.0",
  "segment_rule_version": "p1.segments.1.0.0",
  "eligibility_rule_version": "p1.eligibility.1.0.0",
  "dataset_id": "PULSE-P1-20261128-a2de11bc9d2c",
  "analysis_date": "2026-11-27",
  "analysis_windows": {
    "history": "history_start..analysis_date",
    "rfm_lookback_days": 90,
    "activity_trend_window_days": 28,
    "segment_lookback_days": 90
  },
  "record_count": 4200,
  "files": {
    "customer_features": "customer_features.parquet (also .csv)",
    "segment_summaries": "segment_summaries.json",
    "sample_records": "sample_records.json"
  },
  "merchants": [
    {
      "merchant_id": "MERCHANT_001",
      "customer_rows": 1400,
      "eligible": 1131,
      "dq_status": "PASS_WITH_WARNINGS"
    },
    {
      "merchant_id": "MERCHANT_002",
      "customer_rows": 1400,
      "eligible": 1175,
      "dq_status": "PASS_WITH_WARNINGS"
    },
    {
      "merchant_id": "MERCHANT_003",
      "customer_rows": 1400,
      "eligible": 1181,
      "dq_status": "PASS_WITH_WARNINGS"
    }
  ]
}
```

Example record:

```json
{
  "merchant_id": "MERCHANT_001",
  "customer_id": "CUSTOMER_100002",
  "analysis_date": "2026-11-27",
  "consent_status": "GRANTED",
  "opt_out_status": "NOT_OPTED_OUT",
  "customer_status": "ACTIVE",
  "first_purchase_date": "2026-07-09",
  "last_purchase_date": "2026-11-11",
  "recency_days": 16,
  "tenure_days": 141,
  "account_age_days": 684,
  "total_successful_txn_count": 5,
  "qualifying_purchase_count": 5,
  "repeat_purchase_count": 4,
  "repeat_status": "REPEAT",
  "failed_payment_count": 0,
  "total_gross_paise": 119700,
  "refund_paise": 0,
  "reversal_paise": 0,
  "net_purchase_paise": 119700,
  "avg_transaction_value_paise": 23940,
  "frequency_90d": 3,
  "monetary_gross_90d_paise": 79000,
  "monetary_net_90d_paise": 79000,
  "purchases_last_30d": 1,
  "purchases_last_60d": 1,
  "purchases_current_28d": 1,
  "purchases_previous_28d": 0,
  "purchase_frequency_per_30d": 1.0,
  "activity_trend": "INSUFFICIENT_DATA",
  "r_score": 4,
  "f_score": 4,
  "m_score": 4,
  "rfm_code": "444",
  "segment_id": "SEG_MERCHANT_001_OCCASIONAL",
  "segment_name": "Occasional customers",
  "eligibility_status": "ELIGIBLE",
  "eligibility_reason_codes": "ELIG_OK",
  "dq_warning_txn_count": 0,
  "dq_excluded_txn_count": 0,
  "customer_dq_flag": "OK",
  "feature_version": "p1.features.1.0.0",
  "calculation_timestamp": "2026-11-28T01:31:23+05:30"
}
```

### Eligibility semantics (P2 must respect)

- `eligibility_status = ELIGIBLE` only when **no** `EXCL_*` code applies. Otherwise `INELIGIBLE` with all applicable codes `;`-joined.
- Codes: `EXCL_DQ_CUSTOMER_RECORD`, `EXCL_OPTED_OUT`, `EXCL_CONSENT_DENIED`, `EXCL_CONSENT_UNKNOWN`, `EXCL_CUSTOMER_DEACTIVATED`; eligible rows carry `ELIG_OK`.
- Unknown/missing consent is **never** treated as consent. Opt-out always wins over consent.
- Eligibility is contact permission supplied by P1. It is **not** campaign approval and does not consider segment relevance.

### Segment semantics

Rules are evaluated in order, first match wins: `NO_PURCHASE_HISTORY → LAPSED → REGULAR → OCCASIONAL`.
`segment_id` = `SEG_<merchant_id>_<KEY>`, e.g. `SEG_MERCHANT_001_LAPSED`. Thresholds: `docs/metric_definitions.md §6`.

## 2. What P3 receives — MerchantEvidencePack

One file per merchant: `merchant_evidence_pack_<merchant_id>.json`, plus `index.json` (headline rate, change,
`signal_all_criteria_met` and DQ status per merchant). Designed for Merchant Home, Signal Detail and initial preflight.

| Block | Contents |
|---|---|
| `headline` | previous/current repeat-purchase rate, numerators, denominators, absolute pp and relative % change, comparison status, eligible count (total and within the current denominator), total customers, the two evidence ids |
| `analysis_period` | history range, primary window length, exact current/previous window and base-window dates |
| `data_freshness` | as-of, latest transaction and ingestion time, staleness hours, `is_fresh` |
| `customer_counts` | registered, with purchases, active (30d), repeat, one-time, no history, eligible, ineligible |
| `transaction_metrics` | records, attempts, successful/qualifying purchases, failed payments, refund/reversal records, gross/refund/reversal/net value (paise), ATV, averages, failure and refund rates |
| `repeat_purchase` | 28/30/60/90-day comparisons (each with full window objects), six 30-day trend periods, retention indicators, eligibility exclusions |
| `signal_evidence` | masterplan prototype criteria (−5 pp, ≥500 customers, freshness) and whether each is met — evidence only |
| `segment_summaries` | the merchant's segment summaries |
| `data_quality` | merchant DQ status, error share, issue counts, triggered rule flags |
| `evidence_refs` | evidence id → source file, row filter, snapshot hash, window, numerator/denominator |
| `metric_definitions`, `limitations` | plain-language definitions and caveats for display |

Example (trimmed — real values from the default seed):

```json
{
  "pack_type": "MerchantEvidencePack",
  "schema_version": "p1.schema.1.0.0",
  "merchant_id": "MERCHANT_001",
  "analysis_date": "2026-11-27",
  "analysis_period": {
    "history_start": "2026-06-01",
    "history_end": "2026-11-27",
    "primary_window_days": 28,
    "current_window": {
      "start": "2026-10-31",
      "end": "2026-11-27",
      "base_start": "2026-10-03",
      "base_end": "2026-10-30"
    },
    "previous_window": {
      "start": "2026-10-03",
      "end": "2026-10-30",
      "base_start": "2026-09-05",
      "base_end": "2026-10-02"
    }
  },
  "headline": {
    "metric": "repeat_purchase_rate",
    "previous_repeat_purchase_rate": 0.5487,
    "current_repeat_purchase_rate": 0.4624,
    "previous_numerator": 293,
    "previous_denominator": 534,
    "current_numerator": 252,
    "current_denominator": 545,
    "absolute_change_pp": -8.63,
    "relative_change_pct": -15.73,
    "comparison_status": "COMPARABLE",
    "eligible_customer_count": 1131,
    "eligible_in_current_denominator": 438,
    "total_customer_count": 1400,
    "evidence_ids": [
      "EVD_C7C1AFE6AEC8",
      "EVD_7CE49715FCDD"
    ]
  },
  "data_freshness": {
    "as_of_timestamp": "2026-11-28T02:00:00+05:30",
    "latest_transaction_timestamp": "2026-11-27T21:45:02+05:30",
    "latest_ingestion_timestamp": "2026-11-28T02:00:00+05:30",
    "staleness_hours": 0.0,
    "max_staleness_hours": 48.0,
    "is_fresh": true
  },
  "customer_counts": {
    "total_registered_customers": 1400,
    "customers_with_successful_purchase": 1198,
    "customers_with_qualifying_purchase": 1194,
    "active_customers_last_30d": 542,
    "repeat_customers_history": 918,
    "one_time_customers_history": 276,
    "customers_without_purchase_history": 206,
    "eligible_customers": 1131,
    "ineligible_customers": 269
  },
  "transaction_metrics": {
    "total_transaction_records": 5543,
    "successful_purchases": 5234,
    "failed_payments": 186,
    "gross_transaction_value_paise": 179670600,
    "refund_value_paise": 2560350,
    "reversal_value_paise": 549300,
    "net_transaction_value_paise": 176560950,
    "average_transaction_value_paise": 34328
  },
  "repeat_purchase": {
    "comparisons": [
      {
        "window_days": 28,
        "current": {
          "window_label": "current_28d",
          "days": 28,
          "base_start_date": "2026-10-03",
          "base_end_date": "2026-10-30",
          "start_date": "2026-10-31",
          "end_date": "2026-11-27",
          "is_complete": true,
          "numerator": 252,
          "denominator": 545,
          "rate": 0.4624,
          "status": "OK",
          "non_repeat_count": 293,
          "active_customers_in_window": 500,
          "one_time_customers_in_window": 326,
          "multi_purchase_customers_in_window": 174,
          "within_window_repeat_rate": 0.348,
          "within_window_status": "OK",
          "new_customer_count": 78,
          "new_customer_measurable": true,
          "campaign_eligible_in_denominator": 438,
          "evidence_id": "EVD_7CE49715FCDD"
        },
        "...": "previous window, absolute/relative change"
      }
    ],
    "monthly_trend": "[6 x 30-day periods]"
  },
  "signal_evidence": {
    "signal_type": "REPEAT_RATE_DECLINE",
    "window_days": 28,
    "change_pp": -8.63,
    "decline_threshold_pp": -5.0,
    "min_customers_in_window": 500,
    "current_denominator": 545,
    "meets_decline_threshold": true,
    "meets_min_sample": true,
    "data_fresh": true,
    "all_criteria_met": true,
    "criteria_source": "Masterplan v6 \u00a75 'First MVP signal' prototype defaults: decline >= 5 pp vs prior comparable four-week period, >= 500 customers, fresh data. Configurable in config/analytics_config.yaml (signal_evidence).",
    "note": "Evidence only. P1 does not raise the alert, choose a campaign or run preflight; P3 decides how to present this and P3 preflight decides readiness."
  },
  "segment_summaries": [
    {
      "segment_id": "SEG_MERCHANT_001_REGULAR",
      "merchant_id": "MERCHANT_001",
      "segment_name": "Regular customers",
      "definition": "Last purchase within 30 days AND >= 4 qualifying purchases in the last 90 days.",
      "segmentation_rules": {
        "key": "REGULAR",
        "max_recency_days": 30,
        "min_frequency": 4,
        "lookback_days": 90,
        "evaluation_order": [
          "NO_PURCHASE_HISTORY",
          "LAPSED",
          "REGULAR",
          "OCCASIONAL"
        ]
      },
      "customer_count": 213,
      "eligible_count": 177,
      "excluded_count": 36,
      "exclusion_breakdown": {
        "EXCL_CONSENT_DENIED": 9,
        "EXCL_CONSENT_UNKNOWN": 16,
        "EXCL_CUSTOMER_DEACTIVATED": 4,
        "EXCL_DQ_CUSTOMER_RECORD": 1,
        "EXCL_OPTED_OUT": 8
      },
      "analysis_date": "2026-11-27",
      "rule_version": "p1.segments.1.0.0"
    }
  ],
  "data_quality": {
    "status": "PASS_WITH_WARNINGS",
    "error_record_share": 0.00963,
    "issue_counts": {
      "ERROR": 61,
      "WARNING": 154,
      "INFO": 394
    }
  },
  "evidence_refs": [
    {
      "evidence_id": "EVD_7CE49715FCDD",
      "merchant_id": "MERCHANT_001",
      "metric": "repeat_purchase_rate",
      "window_start": "2026-10-31",
      "window_end": "2026-11-27",
      "rule_version": "p1.rules.1.0.0",
      "metric_version": "p1.metrics.1.0.0",
      "numerator": 252,
      "denominator": 545,
      "value": 0.4624,
      "source_file": "evidence/repeat_purchase_evidence.csv",
      "source_filter": "evidence_id == 'EVD_7CE49715FCDD' (denominator: in_denominator == True; numerator: in_numerator == True)",
      "source_snapshot_sha256": "fe960a80dc340f2c21ac19ff2214212e9ec2aaab0e34f1ed1bc7d9196bb70f8b",
      "description": "current_28d: base 2026-10-03..2026-10-30 -> window 2026-10-31..2026-11-27 (status OK). Purchase ids per customer are listed in base_purchase_ids / window_purchase_ids."
    }
  ],
  "metric_definitions": "{...}",
  "limitations": "[...]"
}
```

### Rate semantics P3 must respect

- `rate` is `null` unless `status == "OK"`. `INSUFFICIENT_DATA` = denominator below 30; `INCOMPLETE_WINDOW` = base window starts before the history. A null rate is never a zero.
- `absolute_change_pp` is `null` unless `comparison_status == "COMPARABLE"`.
- With 180 days of history the 90-day *previous* window is always `INCOMPLETE_WINDOW` (it would need 270 days). This is expected and flagged.
- `signal_evidence.all_criteria_met` reports the data only. P3 decides whether to show an alert; P3 preflight decides readiness.

### Tracing a number

1. Take `headline.evidence_ids[1]` (current window).
2. Open `data/evidence/repeat_purchase_evidence.csv` and filter `evidence_id == <id>`.
3. `in_denominator == True` rows = the denominator; `in_numerator == True` rows = the numerator.
4. `base_purchase_ids` / `window_purchase_ids` list the purchase `transaction_id`s → `data/processed/purchase_ledger.csv` → `raw_row_number` → `data/raw/transactions.csv`.
5. `source_snapshot_sha256` identifies the exact ledger content used.

## 3. DataQualityReport

`totals` (records processed / valid / invalid / excluded, issue counts by severity, failed validations),
`by_entity`, `by_merchant` (status, error share, issue counts, rules triggered, excluded purchase value, late records),
`by_rule` (every rule with count and per-merchant counts), `analytics_impact`, `generated_at`, `as_of_timestamp`.
Row-level issues: `data/reports/dq_issues.csv`. Rules: `docs/data_quality_rules.md`.

## What is deliberately NOT in any pack

- Scenario truth (archetypes, lapse-shock flags, injected faults, offer effects). It lives only in `data/metadata/scenario_truth/`.
- Scores, campaign candidates, recommendations, approvals or KEEP / CHANGE / STOP / INCONCLUSIVE verdicts (P2 / P3 own these).
- Campaign assignment or exposure data (P3).

## Regenerating

```bash
pulse-p1 all                       # or: python scripts/run_all.py
pulse-p1 export                    # rebuild packs from existing processed data
pulse-p1 all --seed 7 --start-date 2026-03-01 --data-dir ./data_alt
```

## Known limitations

See `docs/limitations.md`. Items needing team approval are listed in `docs/p1_implementation_report.md §17`.
