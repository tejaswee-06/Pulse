# PULSE P1 — Architecture

P1 is a deterministic, file-based batch pipeline. Each stage reads files written by the previous stage and writes new
files, so any stage can be re-run alone and every output can be traced back to raw rows. No ML model is used: every
number comes from transparent pandas code.

```
config/*.yaml ──► generator ──► data/raw/*.csv ─────────────► ingestion.loader (strings + raw_row_number)
                      │                                              │
                      └─► data/metadata/ (+ scenario_truth/)         ▼
                              (tests only)                 validation.data_quality  ──► reports/dq_issues.csv
                                                                     │                   reports/data_quality_report.json
                                                                     ▼
                                                           preprocessing.cleaning ──► processed/ (clean, quarantine,
                                                                     │                 purchase_ledger, customers)
                          ┌──────────────────────────────────────────┼───────────────────────────┐
                          ▼                                          ▼                           ▼
               analytics.customer_features + rfm         segmentation (eligibility,     analytics.merchant_metrics
                    features/customer_features_base        segments, summaries)            features/merchant_*
                          │                                          │                           │
                          └──────────────► analytics.repeat_purchase + evidence ◄───────────────┘
                                                    evidence/repeat_purchase_*
                                                                     │
                                                                     ▼
                                       exports/ CustomerFeaturePack (P2) · MerchantEvidencePack (P3) · DataQualityReport
```

## Modules (`src/pulse_p1/`)

| Package | Responsibility |
|---|---|
| `settings.py` | Load YAML config; apply env and CLI overrides (seed, start date, customers, scenarios, data dir, analysis date). |
| `schemas/` | Field registry (`FieldSpec`) + pydantic models for raw entities, feature rows and handoff packs; builds the data dictionary. |
| `generator/` | `merchant_scenarios` (A/B/C parameters), `customer_generator` (archetypes, lifecycle, consent), `transaction_generator` (purchases, failures, refunds, reversals, ingestion lag), `faults` (controlled DQ faults), `synthetic_generator` (orchestration, metadata, truth). |
| `ingestion/` | `loader` reads CSV/JSON/JSONL/Parquet as strings without modifying them; `normalizer` adds typed columns next to raw ones. |
| `validation/` | `validation_rules` (42-rule registry), `data_quality` (rule engine, issue log, annotations), `quality_report`. |
| `preprocessing/` | `timestamp_normalization`, `refunds`, `reversals`, `cleaning` (clean tables, quarantine, purchase ledger). |
| `analytics/` | `time_windows`, `rfm`, `customer_features`, `merchant_metrics`, `repeat_purchase`. |
| `segmentation/` | `segment_rules`, `segment_customers`, `eligibility`. |
| `evidence/` | `evidence_references` (file + filter + snapshot hash), `evidence_builder` (freshness, signal evidence, refs). |
| `exports/` | `customer_feature_pack`, `merchant_evidence_pack`, `data_quality_pack`. |
| `pipeline/run_pipeline.py` | Stages and the `pulse-p1` CLI. |

## Design decisions

- **pandas** is the single tabular engine; Parquet keeps types between stages, CSV mirrors are written for inspection.
- **Raw is immutable.** Raw files are hashed at generation; a test re-hashes them after the pipeline runs.
- **Nothing is silently dropped.** Every raw transaction row ends in either `transactions_clean` or `quarantine_transactions` (tested).
- **Typed columns sit next to raw ones** during validation, so the offending raw value is always available for audit.
- **Truth isolation.** Analytics never import or read `scenario_truth/`; exports reject truth column names.
- **Determinism.** Seeded per-scenario RNG streams, stable sorts, content-derived evidence ids and dataset id.
- **Integer money.** Amounts are int64 paise; averages use integer round-half-up.
- **Timezone-aware.** All timestamps become `Asia/Kolkata`-aware; dates are merchant-local.

## Boundaries

P1 does not implement scoring, campaign recommendation, preflight, approval, execution, experiment assignment, integrity
monitoring, outcome measurement, verdicts, APIs or UI. These belong to P2 and P3 (masterplan §22).
