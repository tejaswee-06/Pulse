# PULSE P1 — Data-Quality Rules

Rule version `p1.rules.1.0.0`. Source of truth: `src/pulse_p1/validation/validation_rules.py` (this table is generated from it).

## Severity model

| Severity | Meaning | What happens to the record |
|---|---|---|
| **ERROR** | The record cannot be trusted for analytics. | Quarantined to `processed/quarantine_*.csv` with `exclusion_reason`; excluded from every metric. Never silently deleted. |
| **WARNING** | Usable after a documented normalisation. | Kept (`dq_status = VALID_WITH_WARNING`); rule ids listed in `dq_warning_rules`. |
| **INFO** | Expected behaviour worth counting. | Kept; listed in `dq_info_rules` (e.g. failed payments, late arrivals). |

Every issue is logged row-by-row in `reports/dq_issues.csv` with: issue_id, rule_id, severity, entity, record_id, raw_row_number, merchant_id, description, action, analytics_affected. Summaries by rule, merchant and entity are in `reports/data_quality_report.json`.

Merchant DQ status: **PASS** if ≤ 0.5% of the merchant's transaction rows carry an ERROR, **PASS_WITH_WARNINGS** if ≤ 2%, else **FAIL** (thresholds in `config/analytics_config.yaml → data_quality_status`).

## Rules

| Rule | Entity | Category | Severity | Check | Action | Analytics affected |
|---|---|---|---|---|---|---|
| `MER-001` | merchant | schema | ERROR | Merchant has unsupported currency or invalid timezone. | Merchant flagged; its records still processed with default tz Asia/Kolkata. | yes |
| `CUS-ID-001` | customer | identity | WARNING | Exact duplicate customer record. | Duplicate copy dropped; first copy kept. | no |
| `CUS-ID-002` | customer | identity | ERROR | Same customer_id appears with conflicting content. | First copy kept for referential integrity; customer marked DQ ERROR and made campaign-ineligible. | yes |
| `CUS-REF-001` | customer | relationship | ERROR | Customer references a missing/unknown merchant. | Customer quarantined; its transactions fail TXN-REF-003. | yes |
| `CUS-CON-001` | customer | consent | WARNING | Consent status missing (NULL). | Normalised to UNKNOWN; customer NOT campaign-eligible (EXCL_CONSENT_UNKNOWN). | yes |
| `CUS-CON-002` | customer | consent | ERROR | Consent status has an invalid value. | Treated as UNKNOWN; customer NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD). | yes |
| `CUS-CON-003` | customer | consent | ERROR | Opt-out status has an invalid value. | Opt-out set INVALID; customer NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD). | yes |
| `CUS-CON-004` | customer | consent | WARNING | Customer master consent/opt-out disagrees with the latest consent event. | Most restrictive state applied (opt-out / denial wins). | yes |
| `CUS-ST-001` | customer | schema | ERROR | customer_status has an invalid value. | Customer marked DQ ERROR; NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD). | yes |
| `CUS-TS-001` | customer | time | WARNING | customer_created_at missing or invalid. | account_age_days set null. | no |
| `EVT-REF-001` | consent_event | relationship | ERROR | Consent event references unknown customer or merchant mismatch. | Event quarantined; not applied. | no |
| `EVT-TS-001` | consent_event | time | ERROR | Consent event timestamp missing or invalid. | Event quarantined; not applied. | no |
| `TXN-ID-001` | transaction | identity | WARNING | Exact duplicate transaction record (replayed delivery). | Duplicate copy excluded; first copy kept. | no |
| `TXN-ID-002` | transaction | identity | ERROR | Same transaction_id with conflicting content. | All copies quarantined (cannot tell which is correct). | yes |
| `TXN-REF-001` | transaction | relationship | ERROR | merchant_id missing. | Record quarantined. | yes |
| `TXN-REF-002` | transaction | relationship | ERROR | merchant_id not in merchant master. | Record quarantined. | yes |
| `TXN-REF-003` | transaction | relationship | ERROR | customer_id not in customer master. | Record quarantined. | yes |
| `TXN-REF-004` | transaction | relationship | ERROR | Cross-merchant leakage: customer belongs to a different merchant than the transaction. | Record quarantined (tenant isolation). | yes |
| `TXN-TS-001` | transaction | time | ERROR | transaction_timestamp missing. | Record quarantined. | yes |
| `TXN-TS-002` | transaction | time | ERROR | transaction_timestamp not a valid ISO-8601 timestamp. | Record quarantined. | yes |
| `TXN-TS-003` | transaction | time | ERROR | transaction_timestamp is after the dataset as-of time (future). | Record quarantined. | yes |
| `TXN-TS-004` | transaction | time | WARNING | Timestamp offset differs from merchant timezone (e.g. UTC 'Z'). | Same instant converted to merchant-local time; record kept. | no |
| `TXN-TS-005` | transaction | time | WARNING | Timestamp has no timezone offset (naive). | Interpreted as merchant-local time; record kept. | no |
| `TXN-TS-006` | transaction | time | WARNING | ingestion_timestamp missing or invalid. | Record kept; lateness unknown; excluded from freshness calculation. | no |
| `TXN-TS-007` | transaction | time | WARNING | ingestion_timestamp earlier than transaction_timestamp. | Record kept; ingestion timestamp treated as unreliable. | no |
| `TXN-TS-008` | transaction | time | INFO | Late-arriving record (ingested > late_arrival_hours after the event). | Record kept and counted in its event-time window. | no |
| `TXN-AMT-001` | transaction | amount | ERROR | amount_paise missing or not an integer. | Record quarantined. | yes |
| `TXN-AMT-002` | transaction | amount | ERROR | amount_paise negative. | Record quarantined. | yes |
| `TXN-AMT-003` | transaction | amount | ERROR | amount_paise zero. | Record quarantined. | yes |
| `TXN-CUR-001` | transaction | currency | ERROR | Unsupported currency. | Record quarantined. | yes |
| `TXN-ST-001` | transaction | status | ERROR | transaction_status / payment_status not a recognised value. | Record quarantined. | yes |
| `TXN-ST-002` | transaction | status | INFO | Non-canonical status spelling normalised (e.g. 'success'). | Normalised to canonical value; record kept. | no |
| `TXN-ST-003` | transaction | status | ERROR | Inconsistent (transaction_type, transaction_status, payment_status) combination. | Record quarantined. | yes |
| `TXN-ST-004` | transaction | status | ERROR | transaction_type not recognised. | Record quarantined. | yes |
| `TXN-PAY-001` | transaction | status | INFO | Failed payment attempt. | Kept as a FAILED attempt; never counted as a purchase. | no |
| `TXN-RF-001` | transaction | refund | ERROR | Refund reference missing or points to a non-existent transaction. | Refund quarantined; not applied to any purchase. | yes |
| `TXN-RF-002` | transaction | refund | ERROR | Refund references a non-qualifying original (failed/excluded/not a purchase) or a different merchant/customer. | Refund quarantined; not applied. | yes |
| `TXN-RF-003` | transaction | refund | ERROR | Refund timestamp earlier than the original purchase. | Refund quarantined; not applied. | yes |
| `TXN-RF-004` | transaction | refund | ERROR | Cumulative refunds would exceed the original purchase amount. | The refund that breaches the limit is quarantined; earlier refunds stay applied. | yes |
| `TXN-RV-001` | transaction | reversal | ERROR | Reversal reference missing, non-existent, non-qualifying or cross-merchant/customer. | Reversal quarantined; not applied. | yes |
| `TXN-RV-002` | transaction | reversal | ERROR | Reversal timestamp earlier than the original purchase. | Reversal quarantined; not applied. | yes |
| `TXN-RV-003` | transaction | reversal | ERROR | Reversal amount differs from the original amount, or purchase already reversed/refunded. | Reversal quarantined; not applied. | yes |

## Processing order

1. Merchants (`MER-*`) → timezone map.
2. Customers: exact duplicates, conflicting duplicates, merchant reference, consent/opt-out/status values, then consent-event consistency (most restrictive state wins).
3. Transactions: identity → relationships (incl. cross-merchant leakage) → time → amount/currency → status.
4. Refunds and reversals are linked **only** for records that passed every row-level ERROR rule; the original must be a valid successful purchase of the same merchant and customer.

## Cleaning rules

The cleaning stage (`src/pulse_p1/preprocessing/cleaning.py`) applies:

- C1  Raw files are never modified; processed tables are new files.
- C2  Every processed row keeps ``raw_row_number`` + ``source_file``.
- C3  Exact duplicate copies are excluded (first copy kept); conflicting duplicates are all quarantined.
- C4  Records with any ERROR rule are quarantined with ``exclusion_reason`` (never silently dropped).
- C5  Timestamps are converted to merchant-local tz-aware values; naive values are read as merchant-local.
- C6  Status spellings are normalised to canonical values.
- C7  Amounts are integer paise; currency upper-cased.
- C8  Failed payments stay as FAILED attempts and are never purchases.
- C9  Valid refunds/reversals are attributed to their original purchase (purchase-date basis).
- C10 Late-arriving records are kept and counted in their event-time window.

## Fault fixtures (for testing)

The generator injects a configured number of each fault per merchant (`config/generator_config.yaml → faults`) and logs each one in `data/metadata/scenario_truth/injected_faults.csv`. `tests/test_validation.py::test_every_injected_fault_detected` proves every injected fault is caught by its expected rule.
