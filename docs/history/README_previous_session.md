# PULSE — all-channel payments, P1 customer intelligence and product campaign assurance

This package contains the **backend/data implementation** for PULSE. It combines the original P1 Data Engineering project with a FastAPI payment and merchant-sales backend. It deliberately contains **no frontend and no trained ML model**.

## Start here

1. Read [`STATUS.md`](STATUS.md) for what was implemented, what tests actually passed, and what still needs provider credentials or authorisation.
2. Read [`backend/README.md`](backend/README.md) for installation, configuration, database migration, seeding, API endpoints and operation.
3. Read [`docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md`](docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md) for the channel matrix, unified ledger, CSV template, product analytics and production activation plan.

## Folders

- `backend/` — FastAPI application, Paytm PG / Dynamic QR / POS-ECR integrations, provider adapter bridge, statement importer, unified transaction ledger, invoice/product/inventory APIs, campaign analytics, Alembic migrations and tests.
- `PULSE-P1-DATA-ENGINEERING/` — original P1 source package and its data/analytics foundation, preserved in the handoff.
- `docs/` — all-channel architecture and original reference guide.

## Important real-world boundary

Code can ingest each payment channel only after its provider/acquiring bank authorises the merchant data connection. Paytm PG does not automatically capture the merchant's unrelated static QR, bank UPI, or already-completed POS transactions. Those need the merchant's authorised bank/PSP/POS feed or transaction report. Product-level reporting additionally needs itemised invoices from the POS/billing system. PULSE does not scrape payer apps or infer invoice contents from payment amounts.

## Quick test

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

The delivered backend test suite currently reports **73 passed** in the authoring environment. This uses SQLite and mocked provider transports. It is not a live Paytm/bank/POS certification. See `STATUS.md` for the complete verification boundary.
