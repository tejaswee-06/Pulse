# PULSE — API contracts

Generated from the running application's OpenAPI schema (`docs/openapi.json`, 117 operations). Regenerate after route changes. Interactive docs: `GET /docs` on the backend.

## Conventions

- **Auth (merchant routes):** `Authorization: Bearer <session_token>` (from `/auth/login`, `/auth/register` or `/demo/session`) **or** `X-Pulse-Api-Key: <key>` for server-to-server integrations. The tenant is always derived from the credential, never from the URL or body.
- **Roles:** OWNER (approve, launch, settings), STAFF (create, edit, preflight), VIEWER (read). API keys act as OWNER.
- **Money:** integer paise in every request and response (`*_paise`). Rates are 0–1 floats; lifts are percentage points (`*_pp`).
- **Time:** ISO-8601 with timezone; naive datetimes are rejected (422).
- **Errors:** `{"detail": ...}` with 401 (credential), 403 (role / demo-only), 404 (not found *or another tenant's record*), 409 (lifecycle conflict), 422 (validation), 429 (rate limited).
- **Data mode:** merchant-app responses carry `data_mode: DEMO | REAL`; payments carry `environment_label: SYNTHETIC | TEST | LIVE` and `verification_level`.

## admin — auth: X-Admin-Token

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/admin/provider-connections` | Admin Provider Connections |
| POST | `/api/v1/admin/provider-connections` | Create Provider Connection |
| POST | `/api/v1/admin/reconcile` | Run Reconcile |
| POST | `/api/v1/admin/refresh-summaries` | Refresh Summaries |

## connectors — auth: see route

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/connectors` | List Connections |
| POST | `/api/v1/connectors/paytm-csv` | Upload Paytm Csv |
| POST | `/api/v1/connectors/{connection_id}/statements` | Upload Statement |

## customers — auth: see route

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/campaigns/{campaign_id}/assignments` | Upsert Assignments |
| GET | `/api/v1/campaigns/{campaign_id}/customer-impact` | Campaign Customer Impact |
| GET | `/api/v1/customers/{customer_key}/payments` | Customer Payments |
| GET | `/api/v1/segments/summary` | Segment Summary |

## demo — auth: demo (PULSE_DEMO_MODE=1)

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/demo/campaigns/{campaign_id}/advance` | Advance |
| POST | `/api/v1/demo/internal-session` | Internal Session |
| POST | `/api/v1/demo/payments/simulate` | Simulate Payment |
| POST | `/api/v1/demo/payments/{tx_id}/verify` | Verify Simulated |
| POST | `/api/v1/demo/reset` | Reset |
| GET | `/api/v1/demo/scenarios` | Scenarios |
| POST | `/api/v1/demo/session` | Demo Session |

## growth — auth: merchant (per-feature gate)

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/growth/ad-copy` | Ad Copy |
| GET | `/api/v1/growth/briefs/{agent}` | Brief |
| GET | `/api/v1/growth/budget` | Budget |
| GET | `/api/v1/growth/cannibalisation` | Cannibalisation |
| GET | `/api/v1/growth/channels` | Channels |
| GET | `/api/v1/growth/clv` | Clv |
| GET | `/api/v1/growth/customers/analytics` | Customer Analytics |
| GET | `/api/v1/growth/daily-summary` | Daily |
| GET | `/api/v1/growth/demand` | Demand |
| PUT | `/api/v1/growth/expenses` | Put Expenses |
| GET | `/api/v1/growth/leaks` | Leaks |
| GET | `/api/v1/growth/local` | Local |
| GET | `/api/v1/growth/margin` | Margin |
| GET | `/api/v1/growth/overview` | Overview |
| GET | `/api/v1/growth/payments/analytics` | Payment Analytics |
| GET | `/api/v1/growth/peak-hours` | Peak Hours |
| GET | `/api/v1/growth/score` | Score |
| GET | `/api/v1/growth/simulate` | Simulate |
| GET | `/api/v1/growth/simulate/compare` | Simulate Compare |
| GET | `/api/v1/growth/warnings` | Warnings |
| GET | `/api/v1/integrations/paytm-capabilities` | Capabilities |
| GET | `/api/v1/loyalty` | Loyalty Home |
| GET | `/api/v1/loyalty/customers/{customer_key}` | Loyalty Customer |
| GET | `/api/v1/loyalty/ledger` | Ledger |
| POST | `/api/v1/loyalty/offers` | Create Offer |
| POST | `/api/v1/loyalty/offers/{offer_id}/status` | Offer Status |
| PUT | `/api/v1/loyalty/program` | Loyalty Program |
| POST | `/api/v1/loyalty/redeem` | Redeem |
| GET | `/api/v1/network` | Get Network |
| POST | `/api/v1/network/partnerships` | Propose |
| POST | `/api/v1/network/partnerships/{partnership_id}/status` | Partnership Status |
| PUT | `/api/v1/network/profile` | Put Network Profile |
| GET | `/api/v1/referrals` | Referrals |
| POST | `/api/v1/referrals/{referral_id}/approve` | Approve Referral |
| GET | `/api/v1/subscription` | Get Subscription |
| POST | `/api/v1/subscription/cancel` | Cancel Plan |
| POST | `/api/v1/subscription/change` | Change Plan |

## internal-paytm — auth: X-Pulse-Internal-Token

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/internal/capabilities` | Capabilities |
| GET | `/api/v1/internal/field-sales` | Field Sales |
| GET | `/api/v1/internal/geo` | Geo |
| GET | `/api/v1/internal/monetisation` | Monetisation |

## merchant-app — auth: merchant

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/audit` | Audit Log |
| POST | `/api/v1/auth/login` | Login |
| POST | `/api/v1/auth/logout` | Logout |
| GET | `/api/v1/auth/me` | Me |
| POST | `/api/v1/auth/register` | Register |
| GET | `/api/v1/campaigns` | List Campaigns |
| POST | `/api/v1/campaigns` | Create Campaign |
| GET | `/api/v1/campaigns/{campaign_id}` | Get Campaign |
| PATCH | `/api/v1/campaigns/{campaign_id}` | Patch Campaign |
| POST | `/api/v1/campaigns/{campaign_id}/approve` | Campaign Approve |
| POST | `/api/v1/campaigns/{campaign_id}/complete` | Campaign Complete |
| GET | `/api/v1/campaigns/{campaign_id}/explain` | Campaign Explain |
| POST | `/api/v1/campaigns/{campaign_id}/launch` | Campaign Launch |
| GET | `/api/v1/campaigns/{campaign_id}/monitor` | Campaign Monitor |
| POST | `/api/v1/campaigns/{campaign_id}/preflight` | Campaign Preflight |
| GET | `/api/v1/campaigns/{campaign_id}/results` | Campaign Results |
| GET | `/api/v1/customers` | Customers |
| GET | `/api/v1/customers/campaign-impact` | Campaign Impact |
| GET | `/api/v1/customers/movement` | Movement |
| GET | `/api/v1/customers/{customer_key}/profile` | Customer Profile |
| GET | `/api/v1/dashboard` | Dashboard |
| GET | `/api/v1/insights` | Insights |
| GET | `/api/v1/insights/{insight_id}` | Insight |
| GET | `/api/v1/payments/overview` | Payments Overview |
| GET | `/api/v1/products/insights` | Products Insights |
| GET | `/api/v1/recommendations` | Recommendations |
| GET | `/api/v1/settings` | Get Settings |
| PUT | `/api/v1/settings` | Put Settings |

## merchant-copilot — auth: merchant (OWNER/STAFF for drafts)

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/copilot/chat` | Chat |
| POST | `/api/v1/copilot/drafts` | Create Campaign Draft |
| POST | `/api/v1/copilot/reward-drafts` | Create Reward Draft |

## payments — auth: merchant

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/payments` | List Payments |
| POST | `/api/v1/payments/create-order` | Create Order Route |
| POST | `/api/v1/payments/dynamic-qr` | Create Dynamic Qr |
| POST | `/api/v1/payments/dynamic-qr/{order_id}/verify` | Verify Dynamic Qr |
| GET | `/api/v1/payments/orders/{order_id}` | Get Order Payment |
| POST | `/api/v1/payments/orders/{order_id}/verify` | Verify Order |
| POST | `/api/v1/payments/paytm-pos/initiate` | Initiate Paytm Pos Payment |
| POST | `/api/v1/payments/paytm-pos/{order_id}/verify` | Verify Paytm Pos Payment |
| GET | `/api/v1/payments/stream` | Stream Payments |
| POST | `/api/v1/payments/stream-token` | Create Stream Token |

## paytm-webhooks — auth: see route

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/payments/paytm/callback` | Paytm Callback |
| POST | `/api/v1/webhooks/paytm/payment-status` | Endpoint |
| POST | `/api/v1/webhooks/paytm/refund-status` | Endpoint |

## provider-webhooks — auth: see route

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/webhooks/connections/{connection_id}` | Ingest Partner Event |

## sales — auth: see route

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/campaigns/{campaign_id}/customer-cohorts` | Customer Cohorts |
| GET | `/api/v1/campaigns/{campaign_id}/product-impact` | Product Impact |
| POST | `/api/v1/inventory/snapshots` | Ingest Inventory |
| GET | `/api/v1/products` | List Products |
| GET | `/api/v1/products/demand-outlook` | Products Demand Outlook |
| GET | `/api/v1/sales/orders` | List Sales Orders |
| POST | `/api/v1/sales/orders` | Ingest Sales Order |
| GET | `/api/v1/sales/orders/{sales_order_id}` | Get Sales Order |

## untagged — auth: public

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/config/public` | Public Config |
| GET | `/health` | Health |

## voice — auth: merchant (session token or API key)

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/voice/config` | Voice Config |
| POST | `/api/v1/voice/stt` | Stt |
| POST | `/api/v1/voice/tts` | Tts |

## Blueprint page APIs (added with the separate-page app)

| Method | Path | Used by |
|---|---|---|
| GET | `/api/v1/insights` | Insights page — observations with `headline`, `previous`/`current`/`change`, `how_calculated`, `data` (windows + denominators), `why_it_matters`, `next_steps[]`, `status` attention/watch/good/info/insufficient |
| GET | `/api/v1/insights/{id}` | "Why are we seeing this?" page |
| GET | `/api/v1/customers/movement` | Customers page — records, came-back rate, segments now vs before, new / reactivated / retained / at-risk with definitions |
| GET | `/api/v1/customers/campaign-impact?campaign_id=` | Customers page — read from the stored campaign evaluation |
| GET | `/api/v1/customers/{key}/profile` | Individual customer page |
| GET | `/api/v1/payments/overview?days=` | Payments page — totals, daily series, Paytm connection state (`SIMULATED`, `NOT_CONNECTED`, `CONNECTED_TEST`, `CONNECTED_LIVE`), webhook status |
| GET | `/api/v1/payments?q=` | Search by transaction / order / invoice id or customer key (new optional parameter) |
| GET | `/api/v1/customers?status=` | Filter by status label (Regular, At risk, Returning, New, Not seen lately, Not bought yet); items now include `status` and `payments` |

## Key response shapes

**Preflight** (`POST /api/v1/campaigns/{id}/preflight`): `status` READY | NOT_READY | NEEDS_MORE_DATA, `blocking_reasons[]`, `warnings[]`, `checks[]` of `{code, status: PASS|WARN|FAIL|NEEDS_DATA, detail, values}` for AUDIENCE_AVAILABLE, CONSENT_ELIGIBILITY, SAMPLE_SIZE, STATISTICAL_POWER, RANDOMISATION_DESIGN, BUDGET, PRODUCT_MARGIN, INVENTORY, MEASUREMENT_WINDOW, DATA_FRESHNESS, PAYMENT_SOURCE_COVERAGE (+ START_IN_FUTURE in REAL mode), `config_hash`, `decided_by: DETERMINISTIC_RULES`.

**Results** (`GET /api/v1/campaigns/{id}/results`): `arms.{TREATMENT,HOLDOUT}` (assigned, converted, conversion_rate + Wilson CI, gross, discounts, returns_and_refunds, net_revenue, cogs|null, contribution|null, units), `incremental.{conversion_pp, revenue_paise, units, contribution_paise|null}` each `{estimate, ci95_low, ci95_high, method}`, `campaign_cost_paise` (non-discount), `net_campaign_contribution_paise|null`, `roi|null`, `contribution_available`, `cohorts.{REGULAR_CUSTOMER,OCCASIONAL_CUSTOMER,REACTIVATED,NEW_TO_OBSERVED_HISTORY}`, `unmatched`, `products[]` (recommendation KEEP_PROMOTING | TEST_DIFFERENT_OFFER | STOP_CAMPAIGN | NO_CAMPAIGN_NEEDED | INSUFFICIENT_DATA, flags incl. RESTOCK), `integrity`, `decision.{verdict: KEEP|CHANGE|STOP|INCONCLUSIVE, reason_codes[], validity_grade A|B|C|F, next_action, decided_by, rule_version}`, `formulas`.

**Recommendation** (`GET /api/v1/recommendations` → `recommendations[]`): `campaign_objective, target_segment_id, target_cohort, recommended_product_ids[], recommended_offer{offer_type, discount_percent, description}, recommended_channel, recommended_duration_days, recommended_holdout_percent, budget_suggestion{}, audience{}, opportunity_score (0–100 ranking, not a probability), reason_codes[], evidence_refs[], assumptions[], model_version, status: PROPOSAL_REQUIRES_MERCHANT_APPROVAL`.

**Payment** (`GET /api/v1/payments` → `items[]`): `display_status` PENDING | SUCCESS | FAILED | UNKNOWN | REFUNDED | PARTIALLY_REFUNDED | REVERSED, `verified_status`, `environment_label`, `verification_level`, `data_freshness`, `source`, `provider`, `source_channel`, `amount_paise`, `refunded_paise`, `net_paise`, `external_order_ref`, `customer_key|null`, `link_state` LINKED | UNMATCHED, `anomaly`.

**Live updates:** `POST /api/v1/payments/stream-token` → `{stream_token}` (120 s); `GET /api/v1/payments/stream?stream_token=` emits `ready` then `payment.updated` events. Clients also poll as a fallback.
