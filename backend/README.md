# PULSE backend — all-channel payments + P1 + product intelligence

This is the backend/data phase only. There is **no frontend and no trained ML model** in this delivery.

The backend unifies PULSE Paytm PG checkout, Paytm Dynamic QR, Paytm POS/ECR requests, merchant-authorised provider webhooks, CSV transaction-report imports, merchant invoice/product records, customer segmentation and campaign measurement. It reuses P1's segment/eligibility logic instead of copying those rules.

Read these before running:
- `../STATUS.md` — actual checks run and external blockers.
- `../docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md` — full data model, channel matrix, setup and API reference.

## 1. Setup

Requirements: Python 3.11+ (3.13 tested in this environment), pip, and optionally Docker for PostgreSQL 16.

```bash
cd PULSE
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

python -m pip install -r backend/requirements.txt
python -m pip install -r PULSE-P1-DATA-ENGINEERING/requirements.txt
```

For local tests:

```bash
cd backend
python -m pytest -q
```

For the complete project check on a machine with internet/package access and optional Docker:

```bash
cd backend
./scripts/run_all_checks.sh
# include PostgreSQL container checks, if Docker is installed:
WITH_POSTGRES=1 ./scripts/run_all_checks.sh
```

On Windows without Bash, run the P1 suite from `PULSE-P1-DATA-ENGINEERING` with `python -m pytest -q`, then run `python -m pytest -q` from `backend`, then run `alembic upgrade head` and `alembic downgrade base` from `backend` against a disposable SQLite or PostgreSQL database.

## 2. Configuration

Copy `backend/.env.example` to `backend/.env`. Never commit `.env` or paste merchant secrets into chat/browser code. The backend stores only secret references such as `env:PAYTM_MERCHANT_KEY`; actual values are read server-side from environment variables.

Main settings:

| Variable | Purpose |
|---|---|
| `PAYTM_ENV` | PG environment: `staging` or `production`. |
| `PAYTM_MID`, `PAYTM_MERCHANT_KEY`, `PAYTM_WEBSITE_NAME` | Paytm PG checkout credentials (`WEBSTAGING` for staging). |
| `PAYTM_CLIENT_ID` | Paytm-issued client ID for Dynamic QR where required. |
| `PAYTM_DQR_BASE_URL` | Optional DQR host; stage defaults to `https://securestage.paytmpayments.com`; production host must be the endpoint Paytm approves for this merchant. |
| `PAYTM_POS_BASE_URL` | Optional POS/ECR host; stage defaults to `https://securestage.paytmpayments.com`; production host must be supplied by Paytm. |
| `PAYTM_CALLBACK_URL`, `PAYTM_PAYMENT_WEBHOOK_URL`, `PAYTM_REFUND_WEBHOOK_URL` | Public HTTPS callbacks configured in Paytm dashboard. |
| `PAYTM_PULSE_MERCHANT_ID` | P1 merchant which owns the PG MID used by the original one-merchant staging connection. |
| `DATABASE_URL` | SQLite for local dev or `postgresql+psycopg://...` for deployment. |
| `PULSE_ADMIN_TOKEN` | Required by `/api/v1/admin/*`; leave empty to disable admin operations. |
| `PULSE_P1_DIR` | Optional path to `PULSE-P1-DATA-ENGINEERING`; defaults to sibling folder. |

For every non-PG provider connection, register a connection via the admin endpoint with the actual provider's authorisation reference and a secret reference, for example `env:BANK_FEED_WEBHOOK_SECRET`. Never store key values in the database or source code.

## 3. Database and P1 seed

```bash
cd backend
docker compose up -d db
# point DATABASE_URL to the local PostgreSQL database from backend/.env
alembic upgrade head
python -m app.cli seed
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`alembic upgrade head` creates the schema. The seed loads P1 merchant/customer/history data into the payment ledger and prints API keys once; protect those keys. Seed is repeatable and does not rewrite P1 files. `python -m app.cli reconcile` runs unresolved Paytm checks; schedule it (e.g. every 5–15 minutes). `python -m app.cli refresh-summaries` refreshes recency-based P1 segments daily.

The migrations include the original Paytm schema and the all-channel extension. SQLite migration upgrade/downgrade is covered by tests. PostgreSQL must still be exercised in the target deployment environment before production.

## 4. Channel setup and endpoints

All merchant routes require `X-Pulse-Api-Key`. Provider setup and admin operations require `X-Admin-Token`.

### Paytm PG checkout

- `POST /api/v1/payments/create-order`
- `GET /api/v1/payments`
- `GET /api/v1/payments/orders/{order_id}`
- `POST /api/v1/payments/orders/{order_id}/verify`
- `POST /api/v1/webhooks/paytm/payment-status`
- `POST /api/v1/webhooks/paytm/refund-status`
- `POST /api/v1/payments/paytm/callback`

PG records only a successful server-side Transaction Status response matching stored MID, order ID, amount and currency. Browser callbacks are not proof of payment.

### Paytm Dynamic QR

- `POST /api/v1/payments/dynamic-qr`
- `POST /api/v1/payments/dynamic-qr/{order_id}/verify`

Requires an active Paytm `DYNAMIC_QR` API connection, merchant approval, MID, terminal/POS ID, secret reference, Paytm client ID and DQR entitlement. Use `provider_connection_id` when multiple terminals are configured. QR creation does not activate a subscription to the merchant's existing static QR account.

### Paytm POS / ECR

- `POST /api/v1/payments/paytm-pos/initiate`
- `POST /api/v1/payments/paytm-pos/{order_id}/verify`

Requires an active Paytm `POS_CARD` API connection with MID, TID, merchant key reference and Paytm-issued ECR channel ID. The sale API response `A` is only terminal acceptance. The verify route asks the Status Enquiry API and records success only after result `S` and matching MID/TID/merchant transaction ID/amount. Use `provider_connection_id` when multiple terminals are configured.

This ECR flow starts payment requests from PULSE. Transactions already completed on the merchant's terminal outside this ECR flow must arrive through the POS provider's authorised feed or an exported report.

### Other UPI / QR / POS/card providers

Create an active `ProviderConnection` with a merchant-authorised provider-specific webhook/API/report arrangement. The generic bridge endpoint is:

- `POST /api/v1/webhooks/connections/{connection_id}`

It expects an HMAC-SHA256 signature in `X-Pulse-Signature` over the exact raw JSON body. This is a PULSE reference contract for authorised middleware; do not assume banks/UPI apps/Paytm natively sign this way. A provider-specific adapter/middleware must verify its actual source signature and map its verified event to the canonical body. The bridge allowlists fields and does not persist payer VPA/mobile/name.

### Static QR / historic payments / provider statements

- `GET /api/v1/connectors`
- `POST /api/v1/connectors/{connection_id}/statements`

The CSV importer accepts canonical fields documented in `../docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md`, is hash-idempotent, marks records `data_freshness=BATCH`, and quarantines bad rows without discarding good rows. It is not a live feed. If a merchant's Paytm, bank or POS export uses different headers, map it to the canonical CSV format first; add a provider-specific mapping only after obtaining a real authorised sample.

## 5. Invoices, product history and inventory

- `POST /api/v1/sales/orders` — ingest invoice with real line items.
- `GET /api/v1/sales/orders`, `GET /api/v1/sales/orders/{sales_order_id}`.
- `GET /api/v1/products`.
- `POST /api/v1/inventory/snapshots`.

Each sales invoice carries SKU, product name, quantity, unit price, discount, tax, and optional unit COGS. Payment transaction amounts are never used to guess invoice contents. Split tenders are supported: more than one provider payment may be allocated to the same sales order.

For returns, send provider/POS refund information through the relevant payment refund/reversal path; line-level returned quantity should also be reflected in the merchant POS sales feed before relying on product unit/margin analytics. The current API stores returned quantities and analytics consume them, but a standalone return/credit-note management workflow is not part of this delivery.

## 6. Customer and product campaign intelligence

- `POST /api/v1/campaigns/{campaign_id}/assignments` — one-time TREATMENT/HOLDOUT assignments.
- `GET /api/v1/campaigns/{campaign_id}/customer-impact` — observed and holdout-adjusted customer conversion.
- `GET /api/v1/campaigns/{campaign_id}/customer-cohorts?start=...&end=...` — TREATMENT/HOLDOUT cohorts split into first-time-to-observed-history, P1 regular, occasional, and reactivated customers.
- `GET /api/v1/campaigns/{campaign_id}/product-impact?start=...&end=...` — normal baseline, campaign-period product sales, contribution where COGS exists, and holdout-adjusted unit lift where sample is adequate.
- `GET /api/v1/products/demand-outlook?start=...&end=...` — normal-day vs campaign product velocity, stock cover and a clearly-labelled deterministic run-rate estimate (not ML and not a guaranteed forecast).

Customer cohorts use P1's actual pre-campaign segment rules. New means no earlier qualifying purchase in PULSE's available history, not necessarily never-ever bought from the merchant. Treatment purchases by regular customers do not automatically prove campaign lift. Use valid randomised holdout data.

## 7. Live updates

`POST /api/v1/payments/stream-token` returns a 120-second token; clients then open `GET /api/v1/payments/stream?stream_token=...`. Permanent merchant API keys must never be put in URLs. SSE is process-local at present; multi-worker production should replace the broker with Redis pub/sub or PostgreSQL LISTEN/NOTIFY.

## 8. Security and production boundary

PULSE does not collect UPI PINs, OTPs, bank passwords, full card PAN or CVV. It should not scrape consumer apps, merchant mobile apps, SMS or bank portals. It must not receive or settle funds; the acquirer/PSP/POS provider remains responsible for payment processing and settlement.

All-channel capture is only operational after merchant authorisation and provider activation. There is no generic public API for PULSE to discover every payment to every static QR/VPA. UPI acceptance is arranged through the merchant's acquiring bank/provider; the acquirer must supply a permitted API/webhook/report. A provider-specific adapter must be implemented for each real field/signature contract.

Before production, complete staging/live provider tests, Postgres testing, rate limiting, create-order idempotency, secrets manager/KMS, data retention/deletion, SIEM/alerts, pentest, BCP/DR and multi-worker SSE. This package is not a regulatory certification.
