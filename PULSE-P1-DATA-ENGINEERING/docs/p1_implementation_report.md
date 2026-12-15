# PULSE P1 — Implementation Report

Dataset `PULSE-P1-20261128-a2de11bc9d2c` · seed `20261128` (label `PULSE_V6_DEMO_20261128`) · generator `1.0.0` · analysis date 2026-11-27. All figures below were produced by `pulse-p1 all` on this seed and are synthetic.

## 0. Phase 0 — masterplan requirements checklist

- P1 owns synthetic data, ingestion, cleaning, customer features, RFM, repeat-purchase metrics, cohorts/segments (v6 §22.1–22.2) — **done**
- Three fixed-seed merchant scenarios A/B/C with the §14 definitions — **done** (A/B lapse signal, C stable)
- ≈1,400 customers per merchant — **done** (1,400 each after de-duplication)
- History: masterplan 90 days → extended to **180 days** per assignment — **done**
- Generator seed/version/scenario metadata; injected truth stored separately — **done**
- Defect fixtures: failed payments, refunds, reversals, duplicates, missing timestamps, low-volume, late data — **done**
- Every row marked synthetic; pseudonymous keys, no names/phones — **done**
- Validate duplicates, timestamps, timezone, amount/currency, failed/refund/reversal, late events, merchant separation (§22.2, §15 step 7) — **done** (42 rules)
- Eligible-customer count; never silently include opted-out customers — **done**
- Repeat-activity baseline traceable to period, denominator and source records — **done**
- To P2: customer features, segment ids/rules/counts, eligibility/consent flags (§22.6 CustomerFeaturePack) — **done**
- To P3: current/baseline repeat rate, window, denominator, eligible count, freshness, DQ flags, evidence refs (§22.6 MerchantEvidencePack) — **done**
- Signal defaults: −5 pp vs prior four weeks, ≥500 customers, fresh data (§5) — reported as evidence fields
- Same seed recreates same records; counts match manual checks (§24 acceptance) — **tested**
- Appendix G case D (control contamination) — **not P1** (needs P3 assignment/exposure data); noted

## 1. What was built

A complete, tested Python package (`pulse_p1`) and CLI (`pulse-p1`) that generates the three masterplan merchant scenarios over 180 days, ingests them without modification, applies 42 documented data-quality rules with row-level issue logging and quarantine, builds a refund/reversal-aware purchase ledger, computes RFM and 32 documented customer features, merchant metrics with daily/weekly/monthly/30-day summaries, an explainable repeat-purchase engine with customer-level evidence, segments and reason-coded eligibility, and exports versioned, schema-validated CustomerFeaturePack (P2), MerchantEvidencePack (P3) and DataQualityReport. ~5,000 lines of Python including tests.

## 2. Project folder structure

```
PULSE-P1-DATA-ENGINEERING/
  README.md  pyproject.toml  requirements.txt  .gitignore  .env.example
  config/      generator_config.yaml  scenario_config.yaml  analytics_config.yaml  settings.py
  src/pulse_p1/
    settings.py  utils.py  __init__.py  __main__.py
    schemas/        base customer event evidence feature merchant transaction
    generator/      merchant_scenarios customer_generator transaction_generator faults synthetic_generator
    ingestion/      loader normalizer
    validation/     validation_rules data_quality quality_report
    preprocessing/  timestamp_normalization refunds reversals cleaning
    analytics/      time_windows rfm customer_features merchant_metrics repeat_purchase
    segmentation/   segment_rules segment_customers eligibility
    evidence/       evidence_references evidence_builder
    exports/        customer_feature_pack merchant_evidence_pack data_quality_pack
    pipeline/       run_pipeline
  scripts/     generate_data validate_data run_analytics export_handoffs run_all
  tests/       conftest analytics_fixtures + 12 test modules
  docs/        8 documents + data_dictionary.json
  data/        raw processed features segments evidence metadata(+scenario_truth) reports exports
```

## 3. Every created file

Source, config, tests and docs (generated data files are listed in README → Output locations):

- `.env.example`
- `.gitignore`
- `README.md`
- `config/analytics_config.yaml`
- `config/generator_config.yaml`
- `config/scenario_config.yaml`
- `config/settings.py`
- `docs/architecture.md`
- `docs/data_dictionary.json`
- `docs/data_dictionary.md`
- `docs/data_quality_rules.md`
- `docs/limitations.md`
- `docs/metric_definitions.md`
- `docs/p1_handoff_contracts.md`
- `docs/p1_implementation_report.md`
- `docs/scenario_design.md`
- `pyproject.toml`
- `requirements.txt`
- `scripts/export_handoffs.py`
- `scripts/generate_data.py`
- `scripts/run_all.py`
- `scripts/run_analytics.py`
- `scripts/validate_data.py`
- `src/pulse_p1/__init__.py`
- `src/pulse_p1/__main__.py`
- `src/pulse_p1/analytics/__init__.py`
- `src/pulse_p1/analytics/customer_features.py`
- `src/pulse_p1/analytics/merchant_metrics.py`
- `src/pulse_p1/analytics/repeat_purchase.py`
- `src/pulse_p1/analytics/rfm.py`
- `src/pulse_p1/analytics/time_windows.py`
- `src/pulse_p1/evidence/__init__.py`
- `src/pulse_p1/evidence/evidence_builder.py`
- `src/pulse_p1/evidence/evidence_references.py`
- `src/pulse_p1/exports/__init__.py`
- `src/pulse_p1/exports/customer_feature_pack.py`
- `src/pulse_p1/exports/data_quality_pack.py`
- `src/pulse_p1/exports/merchant_evidence_pack.py`
- `src/pulse_p1/generator/__init__.py`
- `src/pulse_p1/generator/customer_generator.py`
- `src/pulse_p1/generator/faults.py`
- `src/pulse_p1/generator/merchant_scenarios.py`
- `src/pulse_p1/generator/synthetic_generator.py`
- `src/pulse_p1/generator/transaction_generator.py`
- `src/pulse_p1/ingestion/__init__.py`
- `src/pulse_p1/ingestion/loader.py`
- `src/pulse_p1/ingestion/normalizer.py`
- `src/pulse_p1/pipeline/__init__.py`
- `src/pulse_p1/pipeline/run_pipeline.py`
- `src/pulse_p1/preprocessing/__init__.py`
- `src/pulse_p1/preprocessing/cleaning.py`
- `src/pulse_p1/preprocessing/refunds.py`
- `src/pulse_p1/preprocessing/reversals.py`
- `src/pulse_p1/preprocessing/timestamp_normalization.py`
- `src/pulse_p1/schemas/__init__.py`
- `src/pulse_p1/schemas/base.py`
- `src/pulse_p1/schemas/customer.py`
- `src/pulse_p1/schemas/event.py`
- `src/pulse_p1/schemas/evidence.py`
- `src/pulse_p1/schemas/feature.py`
- `src/pulse_p1/schemas/merchant.py`
- `src/pulse_p1/schemas/transaction.py`
- `src/pulse_p1/segmentation/__init__.py`
- `src/pulse_p1/segmentation/eligibility.py`
- `src/pulse_p1/segmentation/segment_customers.py`
- `src/pulse_p1/segmentation/segment_rules.py`
- `src/pulse_p1/settings.py`
- `src/pulse_p1/utils.py`
- `src/pulse_p1/validation/__init__.py`
- `src/pulse_p1/validation/data_quality.py`
- `src/pulse_p1/validation/quality_report.py`
- `src/pulse_p1/validation/validation_rules.py`
- `tests/analytics_fixtures.py`
- `tests/conftest.py`
- `tests/test_cleaning.py`
- `tests/test_eligibility.py`
- `tests/test_evidence.py`
- `tests/test_exports.py`
- `tests/test_generator.py`
- `tests/test_ingestion.py`
- `tests/test_pipeline.py`
- `tests/test_repeat_purchase.py`
- `tests/test_rfm.py`
- `tests/test_schemas.py`
- `tests/test_segmentation.py`
- `tests/test_validation.py`

## 4. Every modified file

None — the folder was empty at the start (only the masterplan was supplied). No existing code, schema or contract was modified.

## 5–8. Volumes, coverage and merchant-wise counts

- **Total customers generated:** 4,206 raw customer rows → **4,200** unique customers (6 injected conflicting duplicate rows).
- **Total transactions generated:** **17,106** raw rows (273 injected transaction faults, 66 of which are extra rows: replayed/conflicting duplicates and bad refunds); 16,899 valid rows used in analytics.
- **Date coverage:** 2026-06-01 → 2026-11-27 (180 days, Asia/Kolkata); as-of 2026-11-28T02:00:00+05:30. Every merchant has valid activity on the first and last day.

| Merchant | Scenario | Raw customers | Customers | Raw txn rows | Valid rows | Successful purchases | Failed | Refunds | Reversals | Gross | Net | ATV |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| MERCHANT_001 | A | 1,402 | 1,400 | 5,609 | 5,543 | 5,234 | 186 | 102 | 21 | ₹1,796,706.00 | ₹1,765,609.50 | ₹343.28 |
| MERCHANT_002 | B | 1,402 | 1,400 | 5,873 | 5,808 | 5,463 | 207 | 108 | 30 | ₹1,169,160.50 | ₹1,146,732.00 | ₹214.01 |
| MERCHANT_003 | C | 1,402 | 1,400 | 5,612 | 5,548 | 5,213 | 205 | 100 | 30 | ₹3,322,584.00 | ₹3,248,333.50 | ₹637.37 |

Raw rows with missing merchant_id: 6; with unknown merchant MERCHANT_999: 6 (both quarantined).

## 9. Data-quality statistics

- Records processed (all entities): 25,398; valid: 25,170; with ERROR: 192; excluded (incl. duplicate copies): 228.
- Issues: 1,932 total = 192 ERROR, 427 WARNING, 1,313 INFO; 28 of 42 rules triggered.
- Transactions: 17,106 processed, 207 quarantined (1.21%). All 288 injected faults were detected by their expected rule (tested).

| Merchant | DQ status | Error-row share | ERROR | WARNING | INFO | Late records |
|---|---|---|---|---|---|---|
| MERCHANT_001 | PASS_WITH_WARNINGS | 0.96% | 61 | 154 | 394 | 55 |
| MERCHANT_002 | PASS_WITH_WARNINGS | 0.90% | 60 | 126 | 467 | 86 |
| MERCHANT_003 | PASS_WITH_WARNINGS | 0.93% | 59 | 147 | 450 | 73 |

Rule-level counts (triggered rules):

| Rule | Severity | Count |
|---|---|---|
| CUS-ID-002 | ERROR | 12 |
| CUS-CON-001 | WARNING | 313 |
| CUS-CON-002 | ERROR | 6 |
| CUS-CON-003 | ERROR | 3 |
| TXN-ID-001 | WARNING | 36 |
| TXN-ID-002 | ERROR | 24 |
| TXN-REF-001 | ERROR | 6 |
| TXN-REF-002 | ERROR | 6 |
| TXN-REF-003 | ERROR | 9 |
| TXN-REF-004 | ERROR | 9 |
| TXN-TS-001 | ERROR | 18 |
| TXN-TS-002 | ERROR | 12 |
| TXN-TS-003 | ERROR | 9 |
| TXN-TS-004 | WARNING | 45 |
| TXN-TS-005 | WARNING | 24 |
| TXN-TS-007 | WARNING | 9 |
| TXN-TS-008 | INFO | 214 |
| TXN-AMT-001 | ERROR | 9 |
| TXN-AMT-002 | ERROR | 12 |
| TXN-AMT-003 | ERROR | 9 |
| TXN-CUR-001 | ERROR | 9 |
| TXN-ST-001 | ERROR | 12 |
| TXN-ST-002 | INFO | 501 |
| TXN-ST-003 | ERROR | 9 |
| TXN-PAY-001 | INFO | 598 |
| TXN-RF-001 | ERROR | 6 |
| TXN-RF-003 | ERROR | 6 |
| TXN-RF-004 | ERROR | 6 |

## 10. RFM and repeat-purchase examples

RFM summary (90-day lookback):

| Merchant | Scored | Median recency (d) | Mean frequency 90d | Mean net monetary 90d |
|---|---|---|---|---|
| MERCHANT_001 | 1194 | 34 | 2.223 | ₹775.52 |
| MERCHANT_002 | 1185 | 34 | 2.377 | ₹510.81 |
| MERCHANT_003 | 1192 | 28 | 2.301 | ₹1,450.39 |

Customer example `CUSTOMER_100002` (A): recency 16 d, frequency_90d 3, net 90d ₹790.00, RFM `444`, 5 qualifying purchases, segment `SEG_MERCHANT_001_OCCASIONAL`, ELIGIBLE.

Repeat-purchase rate (numerator / denominator):

| Merchant | Window | Previous | Current | Change (pp) | Relative | Status |
|---|---|---|---|---|---|---|
| MERCHANT_001 | 28d | 54.87% (293/534) | 46.24% (252/545) | -8.63 | -15.73% | COMPARABLE |
| MERCHANT_001 | 30d | 56.17% (314/559) | 51.16% (287/561) | -5.01 | -8.92% | COMPARABLE |
| MERCHANT_001 | 60d | 72.41% (517/714) | 67.82% (550/811) | -4.59 | -6.34% | COMPARABLE |
| MERCHANT_001 | 90d | null | 75.08% (669/891) | n/a | n/a | NOT_COMPARABLE (INCOMPLETE_WINDOW) |
| MERCHANT_002 | 28d | 60.46% (341/564) | 50.87% (294/578) | -9.59 | -15.86% | COMPARABLE |
| MERCHANT_002 | 30d | 59.80% (351/587) | 52.71% (311/590) | -7.09 | -11.86% | COMPARABLE |
| MERCHANT_002 | 60d | 71.91% (535/744) | 71.89% (578/804) | -0.02 | -0.03% | COMPARABLE |
| MERCHANT_002 | 90d | null | 74.55% (668/896) | n/a | n/a | NOT_COMPARABLE (INCOMPLETE_WINDOW) |
| MERCHANT_003 | 28d | 57.49% (307/534) | 56.25% (324/576) | -1.24 | -2.16% | COMPARABLE |
| MERCHANT_003 | 30d | 60.22% (333/553) | 58.49% (348/595) | -1.73 | -2.87% | COMPARABLE |
| MERCHANT_003 | 60d | 70.18% (513/731) | 73.68% (557/756) | 3.5 | 4.99% | COMPARABLE |
| MERCHANT_003 | 90d | null | 75.46% (661/876) | n/a | n/a | NOT_COMPARABLE (INCOMPLETE_WINDOW) |

Six-month trend (30-day periods, rate with denominator):

| Merchant | P01 | P02 | P03 | P04 | P05 | P06 |
|---|---|---|---|---|---|---|
| MERCHANT_001 | INCOMPLETE | 60.9% (n=481) | 58.6% (n=526) | 55.8% (n=570) | 56.2% (n=559) | 51.2% (n=561) |
| MERCHANT_002 | INCOMPLETE | 58.1% (n=503) | 58.2% (n=533) | 60.8% (n=554) | 59.8% (n=587) | 52.7% (n=590) |
| MERCHANT_003 | INCOMPLETE | 56.0% (n=477) | 52.6% (n=521) | 60.3% (n=511) | 60.2% (n=553) | 58.5% (n=595) |

## 11. Customer segment counts

| Merchant | Segment | Customers | Eligible | Excluded |
|---|---|---|---|---|
| MERCHANT_001 | No purchase history | 206 | 164 | 42 |
| MERCHANT_001 | Lapsed customers | 509 | 426 | 83 |
| MERCHANT_001 | Regular customers | 213 | 177 | 36 |
| MERCHANT_001 | Occasional customers | 472 | 364 | 108 |
| MERCHANT_002 | No purchase history | 215 | 182 | 33 |
| MERCHANT_002 | Lapsed customers | 484 | 401 | 83 |
| MERCHANT_002 | Regular customers | 241 | 196 | 45 |
| MERCHANT_002 | Occasional customers | 460 | 396 | 64 |
| MERCHANT_003 | No purchase history | 208 | 181 | 27 |
| MERCHANT_003 | Lapsed customers | 443 | 374 | 69 |
| MERCHANT_003 | Regular customers | 249 | 203 | 46 |
| MERCHANT_003 | Occasional customers | 500 | 423 | 77 |

Eligibility: MERCHANT_001: 1131 eligible / 269 ineligible; MERCHANT_002: 1175 eligible / 225 ineligible; MERCHANT_003: 1181 eligible / 219 ineligible. Exclusion reasons overall: EXCL_CONSENT_UNKNOWN 319, EXCL_OPTED_OUT 195, EXCL_CONSENT_DENIED 159, EXCL_CUSTOMER_DEACTIVATED 41, EXCL_DQ_CUSTOMER_RECORD 15.

## 12–13. Sample packs

Full examples with real values: `docs/p1_handoff_contracts.md` (CustomerFeaturePack record + manifest, trimmed MerchantEvidencePack). Files: `data/exports/customer_feature_pack/sample_records.json`, `data/exports/merchant_evidence_pack/merchant_evidence_pack_MERCHANT_00{1,2,3}.json`.

MerchantEvidencePack index:

```json
[
  {
    "merchant_id": "MERCHANT_001",
    "file": "merchant_evidence_pack_MERCHANT_001.json",
    "current_repeat_purchase_rate": 0.4624,
    "previous_repeat_purchase_rate": 0.5487,
    "absolute_change_pp": -8.63,
    "signal_all_criteria_met": true,
    "dq_status": "PASS_WITH_WARNINGS"
  },
  {
    "merchant_id": "MERCHANT_002",
    "file": "merchant_evidence_pack_MERCHANT_002.json",
    "current_repeat_purchase_rate": 0.5087,
    "previous_repeat_purchase_rate": 0.6046,
    "absolute_change_pp": -9.59,
    "signal_all_criteria_met": true,
    "dq_status": "PASS_WITH_WARNINGS"
  },
  {
    "merchant_id": "MERCHANT_003",
    "file": "merchant_evidence_pack_MERCHANT_003.json",
    "current_repeat_purchase_rate": 0.5625,
    "previous_repeat_purchase_rate": 0.5749,
    "absolute_change_pp": -1.24,
    "signal_all_criteria_met": false,
    "dq_status": "PASS_WITH_WARNINGS"
  }
]
```

## 14. Test execution results

`pytest` (pytest 9.1.1, Python 3.13): **84 passed, 0 failed** in ~45 s.

| Module | Tests | Covers |
|---|---|---|
| test_generator | 12 | seed reproducibility, different seed, single-scenario stream, start date, 3 merchants, 1,400 customers, 180-day coverage, event types, scenario differentiation, truth agreement, truth isolation, no PII |
| test_schemas | 12 | pydantic accept/reject, dictionary completeness, raw headers = specs, clean rows pass schema |
| test_ingestion | 4 | CSV/JSON/JSONL/Parquet parity, raw strings preserved, raw unmodified, raw→processed traceability |
| test_validation | 20 | duplicates, timestamps, tz normalisation, late/chronology, amounts, missing fields/refs, merchant separation, failed payments, refunds, reversals, consent, every injected fault detected, report structure |
| test_cleaning | 4 | gross/refund/reversal/net, quarantine preservation, tz-aware timestamps, ledger consistency |
| test_rfm | 4 | recency, frequency, monetary, refund treatment, empty history, customer features |
| test_repeat_purchase | 7 | numerator, denominator, rate, partial/full refunds, insufficient sample, incomplete window, comparisons |
| test_segmentation | 5 | assignment, boundaries, reproducibility/overrides, counts, opt-out/unknown exclusion |
| test_eligibility | 2 | every reason code, no opted-out/unknown/DQ-error customer eligible |
| test_evidence | 4 | evidence rows reproduce numerator/denominator, purchase ids in window, refs resolve, signal expectation |
| test_exports | 5 | pack schemas, version consistency, DQ report, no downstream verdicts |
| test_pipeline | 5 | end-to-end outputs, metric totals, full rerun reproducibility, each CLI stage, low-volume → null rates |

## 15. Exact commands to rerun everything

```bash
cd PULSE-P1-DATA-ENGINEERING
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
pulse-p1 all            # generate + full pipeline + data dictionary (~12 s)
pytest                  # 84 tests (~45 s)
# individual stages
pulse-p1 generate && pulse-p1 preprocess && pulse-p1 features && pulse-p1 segment \
  && pulse-p1 merchant-metrics && pulse-p1 evidence && pulse-p1 export
```

## 16. Remaining limitations

See `docs/limitations.md` (20 items). Most important: synthetic behaviour parameters are assumptions; repeat-rate levels (~55–60%) differ from Appendix G's illustrative 34%/33%; ~±6 pp sampling noise on window differences (B misses −5 pp on 1 of 6 alternative seeds); no seasonality by default even though Diwali falls in the current window; Appendix G case D is not generated by P1.

## 17. Assumptions that need team approval

1. **Repeat-purchase rate definition** (base-cohort return rate as the primary signal metric; within-window ≥2 purchases as secondary). P3's signal and Appendix G proof cards depend on this.
2. **180-day history** instead of the masterplan's 90 days (masterplan §14 / §22.2 still say 90).
3. **Merchant categories/aliases** (Sweet Shop A, Bakery B, Kirana Store C) and all behaviour parameters in `scenario_config.yaml`.
4. **Accepting rate levels** that differ from Appendix G's 34%/33% example, given the masterplan's instruction to use actual run output.
5. **Segment thresholds**: REGULAR = recency ≤ 30 d and ≥ 4 purchases in 90 d; LAPSED = recency ≥ 45 d.
6. **Eligibility rules**: UNKNOWN consent and DEACTIVATED status are exclusions; opt-out overrides consent; DQ-error customers are excluded.
7. **Financial attribution**: refunds/reversals attributed to the original purchase date; reversed purchases stay in gross.
8. **Minimum denominator 30** for any reported rate; **merchant DQ thresholds** 0.5% / 2% error rows.
9. **Field names in the packs** (proposed contracts — P2/P3 to confirm before integration).
10. **Appendix G case D** to be produced by P3's integrity fixtures rather than P1's generator.

## 18. Scope confirmation

No P2- or P3-owned functionality was implemented: no scoring or ranking, no campaign candidates or reason codes for campaigns, no explanations/LLM, no preflight, approval, simulated execution, experiment assignment, integrity monitoring, outcome measurement or KEEP / CHANGE / STOP / INCONCLUSIVE logic, no API and no frontend. A test asserts that no export contains verdict or campaign-candidate fields. Downstream offer effects from the masterplan are stored only as scenario truth for P3.
