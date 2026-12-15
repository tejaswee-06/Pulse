# PULSE all-channel payment backend — delivery status

Snapshot: 29 November 2026. Scope: backend and data integration only. No frontend or trained ML model has been built.

## Executed in this environment

| Check | Result |
|---|---|
| `python -m compileall -q app` | Passed |
| Full backend suite: `cd backend && pytest -q` | **73 passed** |
| Alembic upgrade / downgrade / upgrade on SQLite; migrated schema compared against SQLAlchemy models | Passed as part of backend tests |
| Paytm checksum, status verification, replay handling, refund and reconciliation paths using local test doubles | Passed in backend tests |
| Paytm Dynamic QR route / Paytm POS ECR route using mocked provider clients | Passed in backend tests; no real provider calls |
| Generic authorised-provider webhook, statement import, tenant isolation, product/order ingestion and cohort reporting | Passed in backend tests |
| Payment-only customer cohort test where no sales invoice feed is present | Passed; P1 customer history still classifies the customer cohort |

The test suite uses a local SQLite database and fake Paytm/provider responses. Passing tests show code behaviour against those test doubles; they do **not** prove a real Paytm, bank, UPI acquirer or POS connection is active.

## P1 suite status

I attempted the P1 pytest suite in this environment. It could not complete because neither `pyarrow` nor `fastparquet` is installed; the P1 pipeline writes Parquet files during its test fixture setup. The dependency is listed in both project requirement files, but this environment has no package-network access to install it. Do not treat the P1 suite as verified in this run.

The previous handoff reported P1 segment parity for 4,200 customers with zero mismatches in 2.6 seconds. That result is inherited from the earlier handoff report, not re-executed as part of the 73-test run above.

## Implemented in this package

- Preserved P1's source data and existing analytics/segmentation rules; P1 history is seeded into the unified ledger as synthetic historical records and remains distinct from live provider activity.
- Paytm PG checkout, signed callback/webhooks, server-side transaction status verification, refund event path, deduplication and reconciliation.
- Paytm Dynamic QR create/verify route for a merchant-authorised DQR connection.
- Paytm POS/ECR sale request and status-enquiry route. An ECR `ACCEPTED` response is not treated as a successful payment; status verification is required.
- Provider-connection registry, source/channel metadata, canonical event bridge for authorised middleware and secure CSV statement imports.
- Unified provider transaction ledger and reconciliation issue records; provider transaction identity is unique per merchant/provider.
- Sales invoices, product catalogue, item-level SKU/quantity/discount/tax/optional COGS, inventory snapshots and multiple tender allocations per invoice.
- Customer cohort report for `NEW_TO_OBSERVED_HISTORY`, `REGULAR_CUSTOMER`, `OCCASIONAL_CUSTOMER`, `REACTIVATED` and unmatched guests, split by treatment/holdout where assignment exists.
- Product baseline versus campaign sales, descriptive lift, holdout-adjusted product unit lift when the sample threshold is met, margin where COGS exists, and a clearly-labelled deterministic run-rate / stock-cover signal.
- SQLite-tested Alembic migrations, Docker Compose for PostgreSQL, setup guide, environment template and test runner.

## Not live / requires merchant and provider activation

1. **Paytm PG:** staging/production MID and Merchant Key, WEBSTAGING/production account activation, enabled payment modes, public HTTPS callback/webhook URLs registered in the Paytm dashboard, and a real end-to-end staging transaction.
2. **Paytm Dynamic QR:** separate DQR entitlement/approval, MID/TID or required terminal identifiers, client ID and merchant key, plus provider-confirmed production endpoint. The DQR integration does not subscribe to existing static QR history.
3. **Paytm POS/ECR:** separate ECR entitlement, supported terminal, TID, channel ID and provider-confirmed host/credentials. The current ECR route initiates payment from PULSE; payments already completed outside that flow need the existing POS/acquirer feed or report.
4. **Existing static QR and third-party UPI payments:** a merchant-authorised transaction feed, API, webhook or statement from the merchant's acquiring bank/PSP is required. PULSE cannot read PhonePe/GPay/BHIM payer apps, connect directly to the UPI network, or infer transactions from a QR image. If a provider only offers downloadable reports, they are imported as `BATCH`, not presented as live.
5. **Other POS/card providers:** each provider requires its own approved connector and field/signature mapping. The generic HMAC endpoint is a PULSE canonical bridge contract for authorised middleware, not a native universal bank webhook.
6. **Product intelligence:** the merchant's POS/billing system must send invoice line items and SKUs. Payment amount alone never reveals products sold. COGS and stock levels must be supplied to calculate contribution and stock cover reliably.
7. **Customer linking:** provider invoice/order references or an authorised merchant CRM key are needed. Unmatched payments remain guest/unmatched; payer VPA, mobile or name is not scraped or used to invent identity.
8. **PostgreSQL:** PostgreSQL driver/instance validation was not run here. Migration and full backend tests were executed on SQLite only.
9. **Production hardening still required:** rate limiting, create-order idempotency keys, central secret manager/KMS, operational monitoring/SIEM, retention/deletion workflows, security review/pentest, backup/restore, and Redis or PostgreSQL-backed SSE for multi-worker deployments. Current SSE broker is process-local.
10. **Paytm platform/submerchant approval:** required before claiming a multi-merchant Paytm platform model; the code's original staging PG setup is a controlled merchant integration, not proof of marketplace/submerchant approval.

## What is intentionally not included

- No frontend/dashboard.
- No trained ML model.
- No collection of UPI PINs, OTPs, banking passwords, full card PAN or CVV.
- No scraping of merchant apps, consumer UPI apps, SMS or bank portals.
- No money custody, aggregation or merchant settlement by PULSE.

## Run checks on a machine with package access

From `backend/`:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```

For the P1 suite, install dependencies from the root `PULSE-P1-DATA-ENGINEERING/requirements.txt`, including `pyarrow`, then run:

```bash
cd ../PULSE-P1-DATA-ENGINEERING
PYTHONPATH=src python -m pytest -q
```

For PostgreSQL validation, start Docker Compose from `backend/`, set `DATABASE_URL`, and run `WITH_POSTGRES=1 ./scripts/run_all_checks.sh` from a Bash shell. See `backend/README.md` for setup and routes.
