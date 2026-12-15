# PULSE P1 — Data Dictionary

Schema version `p1.schema.1.0.0` · feature version `p1.features.1.0.0`.

Generated from `src/pulse_p1/schemas/` (single source of truth). Machine-readable copy: `docs/data_dictionary.json`.

All records are synthetic (`is_synthetic = true`). Customer keys are pseudonymous; no names, phone numbers, emails or other direct identifiers exist anywhere in the dataset.

## Entity: `merchant`

One synthetic merchant tenant. Every other record is scoped by merchant_id.

Storage: `data/raw/merchants.csv`

| Field | Type | Required | Nullable | Allowed values | Units | Constraints | Key | Privacy | Description |
|---|---|---|---|---|---|---|---|---|---|
| `merchant_id` | string | yes | no | — | — | ^MERCHANT_\d{3}$ | PK | INTERNAL | Synthetic merchant tenant key. |
| `merchant_name_or_alias` | string | yes | no | — | — | — | — | INTERNAL | Synthetic display alias. Never a real business name. |
| `merchant_category` | string | yes | no | SWEETS_AND_SNACKS, BAKERY_AND_CAFE, GROCERY_KIRANA | — | — | — | INTERNAL | Synthetic business category. |
| `currency` | string | yes | no | INR | — | — | — | INTERNAL | Settlement currency. |
| `timezone` | string | yes | no | — | — | valid IANA tz, e.g. Asia/Kolkata | — | INTERNAL | IANA timezone for merchant-local dates. |
| `scenario_id` | string | yes | no | A, B, C | — | — | — | SYSTEM_METADATA | Masterplan scenario label (A/B/C). Identifies the fixture, not its expected outcome. |
| `created_at` | timestamp_tz | yes | no | — | — | ISO-8601 with offset | — | INTERNAL | Merchant onboarding timestamp. |
| `is_synthetic` | boolean | yes | no | true | — | — | — | SYSTEM_METADATA | Always true (masterplan provenance rule). |

## Entity: `customer`

Pseudonymous customer key registered with exactly one merchant. No names, phones or emails.

Storage: `data/raw/customers.csv`

| Field | Type | Required | Nullable | Allowed values | Units | Constraints | Key | Privacy | Description |
|---|---|---|---|---|---|---|---|---|---|
| `customer_id` | string | yes | no | — | — | ^CUSTOMER_\d{6}$ | PK | PSEUDONYMOUS_ID | Pseudonymous synthetic customer key. |
| `merchant_id` | string | yes | no | — | — | — | FK -> merchant.merchant_id | INTERNAL | Owning merchant tenant. |
| `customer_created_at` | timestamp_tz | yes | no | — | — | — | — | INTERNAL | When the key was first registered with the merchant (may predate history). |
| `first_purchase_at` | timestamp_tz | no | yes | — | — | — | — | SYSTEM_METADATA | Source-reported first purchase time. May predate the history window. Analytics use transaction-derived dates, not this field. |
| `consent_status` | string | yes | yes | GRANTED, DENIED, UNKNOWN | — | — | — | CONSENT | Marketing-contact consent as of snapshot. Raw NULL => UNKNOWN (not eligible). |
| `opt_out_status` | string | yes | no | NOT_OPTED_OUT, OPTED_OUT | — | — | — | CONSENT | Whether the customer has opted out. |
| `customer_status` | string | yes | no | ACTIVE, DEACTIVATED | — | — | — | INTERNAL | Account state with the merchant. |
| `acquisition_channel` | string | yes | no | QR_PAYMENT, QR_OPT_IN, IMPORTED_HISTORY | — | — | — | INTERNAL | Synthetic metadata: how the key was registered. |
| `is_synthetic` | boolean | yes | no | true | — | — | — | SYSTEM_METADATA | Always true. |

## Entity: `transaction`

One raw money-movement record: purchase attempt, refund or reversal.

Storage: `data/raw/transactions.csv`

| Field | Type | Required | Nullable | Allowed values | Units | Constraints | Key | Privacy | Description |
|---|---|---|---|---|---|---|---|---|---|
| `transaction_id` | string | yes | no | — | — | ^TXN_\d{8}$ | PK (after de-duplication) | INTERNAL | Unique idempotent transaction reference. Duplicates are de-duplicated or quarantined. |
| `merchant_id` | string | yes | yes | — | — | — | FK -> merchant.merchant_id | INTERNAL | Merchant tenant. |
| `customer_id` | string | yes | no | — | — | — | FK -> customer.customer_id (same merchant) | PSEUDONYMOUS_ID | Pseudonymous customer key. |
| `transaction_timestamp` | timestamp_tz | yes | yes | — | — | ISO-8601; must not be after dataset as-of time | — | INTERNAL | When the money movement happened. Normalised to merchant-local timezone. |
| `ingestion_timestamp` | timestamp_tz | yes | no | — | — | ISO-8601; expected >= transaction_timestamp | — | SYSTEM_METADATA | When PULSE received the record. Used for late-arrival and freshness checks. |
| `amount_paise` | integer | yes | no | — | paise (1 INR = 100 paise) | integer > 0 | — | BEHAVIOURAL | Absolute amount of this record in paise. Refund/reversal rows carry a positive amount; direction comes from transaction_type. |
| `currency` | string | yes | no | INR | — | — | — | INTERNAL | ISO currency code. |
| `transaction_status` | string | yes | no | SUCCESS, FAILED, REFUNDED, REVERSED | — | — | — | INTERNAL | Masterplan status field. |
| `payment_status` | string | yes | no | SUCCESS, FAILED | — | — | — | INTERNAL | Payment-rail outcome. |
| `transaction_type` | string | yes | no | PURCHASE, REFUND, REVERSAL | — | — | — | INTERNAL | Kind of money movement. |
| `payment_method` | string | yes | no | UPI, CARD, WALLET | — | — | — | INTERNAL | Payment instrument family (masterplan §17). |
| `refund_reference` | string | no | yes | — | — | — | FK -> transaction.transaction_id | INTERNAL | For REFUND rows: transaction_id of the original PURCHASE. |
| `reversal_reference` | string | no | yes | — | — | — | FK -> transaction.transaction_id | INTERNAL | For REVERSAL rows: transaction_id of the original PURCHASE. |
| `source_event_id` | string | yes | no | — | — | — | UNIQUE | SYSTEM_METADATA | Upstream source event identifier for traceability/idempotency. |
| `is_synthetic` | boolean | yes | no | true | — | — | — | SYSTEM_METADATA | Always true. |

## Entity: `consent_event`

Append-only history of consent capture and opt-out changes for a customer key.

Storage: `data/raw/consent_events.csv`

| Field | Type | Required | Nullable | Allowed values | Units | Constraints | Key | Privacy | Description |
|---|---|---|---|---|---|---|---|---|---|
| `event_id` | string | yes | no | — | — | ^EVT_\d{8}$ | PK | SYSTEM_METADATA | Unique event id. |
| `merchant_id` | string | yes | no | — | — | — | FK -> merchant.merchant_id | INTERNAL | Merchant tenant. |
| `customer_id` | string | yes | no | — | — | — | FK -> customer.customer_id | PSEUDONYMOUS_ID | Customer key. |
| `event_type` | string | yes | no | CONSENT_GRANTED, CONSENT_DENIED, OPT_OUT | — | — | — | CONSENT | Consent change type. |
| `event_timestamp` | timestamp_tz | yes | no | — | — | — | — | INTERNAL | When the change took effect. |
| `ingestion_timestamp` | timestamp_tz | yes | no | — | — | — | — | SYSTEM_METADATA | When PULSE received it. |
| `source` | string | yes | no | QR_FLOW, MERCHANT_APP, IMPORT | — | — | — | SYSTEM_METADATA | Synthetic capture surface. |
| `is_synthetic` | boolean | yes | no | true | — | — | — | SYSTEM_METADATA | Always true. |

## Event families

| Family | Representation |
|---|---|
| PURCHASE | transaction row: transaction_type=PURCHASE, status SUCCESS |
| PAYMENT_FAILURE | transaction row: transaction_type=PURCHASE, status FAILED |
| REFUND | transaction row: transaction_type=REFUND |
| REVERSAL | transaction row: transaction_type=REVERSAL |
| CONSENT_CHANGE | consent_events row (this entity) |
| CAMPAIGN_EXPOSURE | NOT in P1 contract — owned by P3 (assignment/exposure ledger) |

## Customer features (CustomerFeaturePack)

Every feature is computed from validated transaction records only — never from scenario truth.

| Feature | Type | Formula | Window | Units | Null handling | Source fields | Version |
|---|---|---|---|---|---|---|---|
| `first_purchase_date` | date | min(date of qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) | full history (history_start .. analysis_date) | merchant-local date | null if no qualifying purchase | purchase_ledger.purchase_date | p1.features.1.0.0 |
| `last_purchase_date` | date | max(date of qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) | full history (history_start .. analysis_date) | merchant-local date | null if no qualifying purchase | purchase_ledger.purchase_date | p1.features.1.0.0 |
| `recency_days` | integer | analysis_date - last_purchase_date | full history (history_start .. analysis_date) | days | null if no qualifying purchase (never 0 or a sentinel) | last_purchase_date, analysis_date | p1.features.1.0.0 |
| `tenure_days` | integer | analysis_date - first_purchase_date | full history (history_start .. analysis_date) | days | null if no qualifying purchase | first_purchase_date | p1.features.1.0.0 |
| `account_age_days` | integer | analysis_date - date(customer_created_at) | as of analysis_date | days | null if customer_created_at invalid | customers.customer_created_at | p1.features.1.0.0 |
| `total_successful_txn_count` | integer | count(valid PURCHASE rows with status SUCCESS), including ones later refunded/reversed | full history (history_start .. analysis_date) | count | 0 if none | transactions_clean | p1.features.1.0.0 |
| `qualifying_purchase_count` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) | full history (history_start .. analysis_date) | count | 0 if none | purchase_ledger.is_qualifying | p1.features.1.0.0 |
| `repeat_purchase_count` | integer | max(qualifying_purchase_count - 1, 0) | full history (history_start .. analysis_date) | count | 0 if none | qualifying_purchase_count | p1.features.1.0.0 |
| `repeat_status` | string | REPEAT if qualifying_purchase_count>=2; ONE_TIME if ==1; else NO_PURCHASE | full history (history_start .. analysis_date) | category | never null | qualifying_purchase_count | p1.features.1.0.0 |
| `failed_payment_count` | integer | count(valid PURCHASE rows with status FAILED) | full history (history_start .. analysis_date) | count | 0 if none | transactions_clean | p1.features.1.0.0 |
| `total_gross_paise` | integer | sum(amount_paise of successful PURCHASE rows) | full history (history_start .. analysis_date) | paise | 0 if none | purchase_ledger.gross_paise | p1.features.1.0.0 |
| `refund_paise` | integer | sum(valid REFUND amounts attributed to the customer's purchases) | full history (history_start .. analysis_date) | paise | 0 if none | purchase_ledger.refunded_paise | p1.features.1.0.0 |
| `reversal_paise` | integer | sum(valid REVERSAL amounts attributed to the customer's purchases) | full history (history_start .. analysis_date) | paise | 0 if none | purchase_ledger.reversed_paise | p1.features.1.0.0 |
| `net_purchase_paise` | integer | total_gross_paise - refund_paise - reversal_paise | full history (history_start .. analysis_date) | paise | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `avg_transaction_value_paise` | integer | round_half_up(total_gross_paise / total_successful_txn_count) | full history (history_start .. analysis_date) | paise | null if total_successful_txn_count = 0 | purchase_ledger | p1.features.1.0.0 |
| `frequency_90d` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) with purchase_date in (analysis_date-90, analysis_date] | rolling 90 days | count | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `monetary_gross_90d_paise` | integer | sum(gross_paise) of successful purchases in the 90-day window | rolling 90 days | paise | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `monetary_net_90d_paise` | integer | sum(net_paise) of purchases in the 90-day window | rolling 90 days | paise | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `purchases_last_30d` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) in (analysis_date-30, analysis_date] | rolling 30 days | count | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `purchases_last_60d` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) in (analysis_date-60, analysis_date] | rolling 60 days | count | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `purchases_current_28d` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) in (analysis_date-28, analysis_date] | current four-week window | count | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `purchases_previous_28d` | integer | count(qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)) in (analysis_date-56, analysis_date-28] | previous four-week window | count | 0 if none | purchase_ledger | p1.features.1.0.0 |
| `purchase_frequency_per_30d` | float | frequency_90d / 3 | rolling 90 days | purchases per 30 days | 0.0 if none | frequency_90d | p1.features.1.0.0 |
| `activity_trend` | string | Compare purchases_current_28d (c) vs purchases_previous_28d (p): INACTIVE if c=p=0; INSUFFICIENT_DATA if c+p < min_purchases_for_trend; NEW_ACTIVITY if p=0<c; DECLINING / INCREASING if (c-p)/p beyond +-threshold; else STABLE | two adjacent 28-day windows | category | never null | purchases_current_28d, purchases_previous_28d | p1.features.1.0.0 |
| `r_score` | integer | quintile (1..5) of -recency_days among customers with >=1 qualifying purchase; 5 = most recent | within merchant, as of analysis_date | score | null if no qualifying purchase | recency_days | p1.features.1.0.0 |
| `f_score` | integer | quintile (1..5) of frequency_90d among the same customers; 5 = most frequent | within merchant, 90 days | score | null if no qualifying purchase | frequency_90d | p1.features.1.0.0 |
| `m_score` | integer | quintile (1..5) of monetary_net_90d_paise among the same customers | within merchant, 90 days | score | null if no qualifying purchase | monetary_net_90d_paise | p1.features.1.0.0 |
| `rfm_code` | string | concat(r_score, f_score, m_score), e.g. '545' | as above | code | null if no qualifying purchase | r_score, f_score, m_score | p1.features.1.0.0 |
| `segment_id` | string | see segment rules (docs/metric_definitions.md) | segment lookback | category | never null | recency_days, frequency_90d | p1.features.1.0.0 |
| `eligibility_status` | string | ELIGIBLE only if every eligibility rule passes | as of analysis_date | category | never null | customers, validation | p1.features.1.0.0 |
| `eligibility_reason_codes` | string | ';'-joined reason codes (ELIG_OK or EXCL_*) | as of analysis_date | codes | never empty | eligibility module | p1.features.1.0.0 |
| `dq_warning_txn_count` | integer | count(customer's valid transactions carrying >=1 WARNING) | full history (history_start .. analysis_date) | count | 0 if none | dq_issues | p1.features.1.0.0 |
| `dq_excluded_txn_count` | integer | count(customer's transactions excluded by ERROR rules) | full history (history_start .. analysis_date) | count | 0 if none | dq_issues | p1.features.1.0.0 |

Identity / context columns also present in each feature row: `merchant_id`, `customer_id`, `analysis_date`, `consent_status`, `opt_out_status`, `customer_status`, `segment_name`, `customer_dq_flag`, `feature_version`, `calculation_timestamp`.
