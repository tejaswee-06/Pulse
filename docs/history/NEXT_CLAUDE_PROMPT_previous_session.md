# NEXT CLAUDE PROMPT — continue the PULSE × Paytm Payment Gateway integration

You are a senior full-stack / payment-integration engineer picking up an in-progress build of
**PULSE — Campaign Assurance for Merchant Growth** (Team TwoPointers, Paytm Build for India AI Hackathon).
A previous Claude session stopped mid-implementation. Inspect first, then continue. Do not restart.

## 0. Ground rules
- Extend; never delete/rewrite working P1 code (`PULSE-P1-DATA-ENGINEERING/`). Keep its 84 tests green.
- ONE connected system: payments update the same customers/ledger concepts P1 uses (CUSTOMER_######, TXN_########, paise).
- Never put real secrets in code/Git/browser. Merchant Key lives only in env (`PAYTM_MERCHANT_KEY`); the DB stores a reference (`env:NAME`).
- Original task prompt: `docs/reference/ORIGINAL_TASK_PROMPT_truncated.txt` — it is CUT OFF mid section 4B ("Identify the customer"). Follow `docs/reference/paytm_guide_extracted.txt` (+ PDF) for everything after.
- Design reference: `docs/reference/DESIGN WEBPAGE BLUEPRINT.pdf` — image-based; text extraction gave nothing. Rasterise pages (`pdftoppm -png`) and look at them.
- Verify Paytm API details against current official docs (paytmpayments.com/docs) via WebSearch before changing contracts.
  Already cross-checked (search results): hosts `securestage.paytmpayments.com` / `secure.paytmpayments.com`;
  `POST /theia/api/v1/initiateTransaction?mid=&orderId=`; `POST /v3/order/status`; refund `POST /v2/refund/status`;
  payment-status webhook = form key/values incl. CHECKSUMHASH; txnToken valid 15 min; status request head carries only `signature`.

## 1. Layout
```
PULSE/
  PULSE-P1-DATA-ENGINEERING/   existing P1 (untouched). Needs: pip install pyarrow PyYAML pandas pydantic pytest ; run `PYTHONPATH=src pytest -q` (84 pass)
  backend/                     NEW FastAPI backend (this session)
    app/config.py context.py database.py models.py schemas.py p1_bridge.py main.py cli.py
    app/integrations/paytm/{checksum,client}.py
    app/services/{payments,webhooks,reconcile,customers,campaigns,seed,events}.py
    app/api/{deps,payments,customers,admin}.py     app/webhooks/paytm.py
    tests/{conftest.py,test_checksum_and_client.py}   pytest.ini  requirements.txt  .env.example
  docs/reference/              original inputs
  STATUS.md  NEXT_CLAUDE_PROMPT.md
```
Run tests: `cd backend && pip install -r requirements.txt && python -m pytest -q`.

## 2. What exists (read the code before trusting this summary)
- Own Paytm checksum (AES-CBC, cryptography) — verified interoperable with Paytm's reference algorithm both directions; pinned vectors in tests.
- PaytmClient: initiate, status v3, refund status; request signed over exact compact JSON that is sent; response signature checked (raw body, compact, default-spaced). Injectable transport.
- Models: merchant, api key (hash only), customer, merchant_paytm_connection, payment_order, payment_transaction, payment_event (dedupe by payload hash), refund_event, status_check_attempt, customer_payment_summary, campaign_assignment.
- create-order (order saved BEFORE Paytm call; amount/items validation; customer must belong to merchant; guest checkout supported), webhook/refund/callback ingestion (verify → persist once → ack → background verify via status API), apply_status_result (MID/ORDERID/amount/currency checks, SUCCESS never downgraded, exactly-once via recompute), refund application, reconcile with Paytm delayed-status schedule (15m…72h), customer summary + P1 segment rules reused via `p1_bridge`, REACTIVATED/NEW labels, SSE broker, campaign customer-impact (observed vs holdout-adjusted, min 30/arm from P1 config), P1 seed loader, CLI (init-db, seed, create-api-key, reconcile, refresh-summaries).
- Payments are `PENDING` placeholders (`provider_txn_id = PENDING:<order_id>`) until Paytm TXNID is known.

## 3. Status
COMPLETED (written): everything in §2 above.
VERIFIED BY EXECUTION: P1 suite (84 pass); backend `tests/test_checksum_and_client.py` (10 pass).
WRITTEN BUT NEVER RUN: `tests/conftest.py` (fake Paytm server + small seeded DB fixture), all routes, services, CLI, `seed_from_p1`. Expect bugs — run, fix, don't assume.
INCOMPLETE (do next, in order):
 1. Run the app: `python -c "import app.main"`, fix import/runtime errors (note `app/main.py` creates a default `app` at import — consider making it lazy).
 2. Write behaviour tests using `env` fixture (helpers `env.create_order/webhook/payments/customer`): success (count +1 exactly once, segment/label update, SSE publish, shows in GET /payments); replay (duplicate, no double count); invalid/missing checksum (401/400, no mutation); unknown MID (404); unknown order (quarantine); amount mismatch (webhook and status API); failed; pending → reconcile later (`reconcile_unresolved(ctx, now=future)`); status API down then reconcile; callback "success" with status PENDING not paid; webhook says success but status API says failure; full/partial/duplicate/excess refund; guest = UNMATCHED; tenant isolation (orders, list, customer, assignments, SSE); payload minimisation (email/mobile not stored); no secret in responses/logs; SSE generator via fake Request; campaign impact with ≥30/arm.
 3. Full P1 seed parity test: `seed_from_p1` then compare `customer_segments.csv` (segment_key per customer) to DB summaries; counts equal ledger rows; P1 files byte-unchanged. Check seed speed (per-customer P1 rule call is slow for ~4,200 customers; vectorise via `pulse_p1.segmentation.assign_segments` if needed).
 4. Alembic: `backend/migrations/` is EMPTY (no alembic.ini/env.py). Create config + initial migration from `app.models`, test `alembic upgrade head` on SQLite and PostgreSQL; add docker-compose (or documented local Postgres) for dev.
 5. Frontend: NONE exists in this workspace (no site was supplied; only the design PDF). Build/hook a Next.js/TS (or existing site) Payments page: create-order → Paytm JS Checkout (`{host}/merchantpgpui/checkoutjs/merchants/{MID}.js`, never mark paid in browser handler; poll `GET /payments/orders/{id}` or `POST …/verify`), live feed via SSE `/api/v1/payments/stream` (+ polling fallback), TEST/LIVE/SYNTHETIC badge, Pending/Success/Failed/Refunded/Unknown + "Unmatched payment" states, customer page, campaign impact. Follow the design PDF.
 6. Docs: backend README (setup, env, ngrok/HTTPS-443 webhook setup in Paytm dashboard, runbook), data contract note for P1/P2/P3, update P1 docs minimally. Update top-level README.
 7. Hardening review: refund-webhook field names (REFUNDID/REFID/REFUNDAMOUNT…) are TOLERANT GUESSES — confirm against Paytm's refund notification sample; initiate-response signature is verified only when present; `?api_key=` on SSE; rate limiting; multi-worker SSE (needs Redis/LISTEN-NOTIFY); logging redaction test; retention note. No Idempotency-Key on create-order yet.
BLOCKED (needs the user / outside world):
 - Paytm staging MID, Merchant Key, WEBSTAGING confirmation, and that the account has UPI enabled + Payment Status webhook configured.
 - A public HTTPS:443 URL for webhooks/callback (sandbox cannot receive them; sandbox network allowlist also blocks paytmpayments.com — all Paytm calls so far are against the fake server, NOT real staging).
 - Paytm confirmation of the platform/sub-merchant model before multi-merchant rollout.
 - The truncated rest of the original prompt (sections after 4B) — ask the user to re-send if something seems missing.

## 4. Product limits to preserve (do not over-claim)
Only payments through the Pulse-linked Paytm PG checkout are captured. A static counter QR/UPI ID is NOT a feed. Webhook payload has no customer identity — the order→customer map is saved before payment. Only server-verified SUCCESS updates counts. Observed ≠ caused; only holdout-adjusted lift is incremental. Prototype ≠ BFSI-compliant.

## 5. First 5 actions
1. Read STATUS.md, `backend/app/services/{payments,webhooks}.py`, `backend/tests/conftest.py`.
2. `cd PULSE-P1-DATA-ENGINEERING && pip install -r requirements.txt && PYTHONPATH=src python -m pytest -q`.
3. `cd backend && pip install -r requirements.txt && python -m pytest -q`.
4. Write TaskCreate list from §3 INCOMPLETE; start with item 1–2 and report failures honestly.
5. Report to the user: what runs, what you changed, what still needs credentials/URLs.
