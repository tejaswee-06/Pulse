# PULSE — architecture

One product, three contributions, one merchant-scoped database.

```
                 ┌──────────────────────────── frontend/ (P3) ────────────────────────────┐
                 │  Animated story scenes 01–08  →  #app  Merchant app (same page)         │
                 │  Your business · Customers · Products · Ideas · Create & check ·        │
                 │  Payments (SSE + polling) · How is it doing? · Did it work? · History   │
                 └───────────────────────────────▲────────────────────────────────────────┘
                                                 │ /api/v1 (same origin via nginx / Vite proxy)
┌────────────────────────────────────────────────┴───────────────────────────────────────────┐
│ backend/ (FastAPI)                                                                          │
│  api/assurance.py  auth · settings · dashboard · customers · products · recommendations ·   │
│                    campaigns lifecycle · explain · audit                                    │
│  api/payments.py   Paytm PG / DQR / ECR, payments ledger, SSE        api/demo.py (gated)    │
│  webhooks/         Paytm checksum-verified webhooks, signed provider bridge                 │
│                                                                                              │
│  assurance/  data.py (invoice-level purchases, split tenders, refunds)                       │
│              engine.py (preflight · assignment · integrity · evaluate · decide)              │
│              lifecycle.py (DRAFT→APPROVED→RUNNING→COMPLETED, audit, feedback)                │
│              stats.py (Wilson, Newcombe, Welch, power, SRM)   explain.py                     │
│  intelligence/ scoring.py · recommend.py · forecast.py · evaluate.py                         │
│  p1_bridge.py ──────────► PULSE-P1-DATA-ENGINEERING (P1 code, imported, never copied)        │
└────────────────────────────────────────────────┬───────────────────────────────────────────┘
                                                 │ SQLAlchemy + Alembic
                                     PostgreSQL 16 (prod) / SQLite (tests)
```

## Data flow

```
P1 history (synthetic, source=P1_HISTORY)  ┐
Paytm PG / DQR / ECR (verified)            ├─► payment_transaction (unique per merchant+provider+txn)
Authorised feeds / statement imports       ┘            │  is_qualifying only after server-side SUCCESS
Merchant POS invoices ──► sales_order + sales_order_item ┤  order_payment_allocation (split tender)
                                                          ▼
              assurance/data.purchases(): one purchase per invoice, verified payments without invoices
              as revenue-only, refunds vs returns reconciled (the larger, never both)
                                                          ▼
     P1 features / segments / eligibility as of any date (p1_feature_pack)  ─► intelligence (scores,
     recommendations, forecasts)  ─► campaign (proposal → preflight → owner approval → frozen assignment
     → exposure) ─► integrity monitor ─► evaluate (treatment vs holdout) ─► deterministic verdict
     ─► explanation ─► campaign_outcome_feedback (training-eligible only if REAL, grade A/B, intact)
```

## Key rules and where they are enforced

| Rule | Enforcement |
|---|---|
| Only server-verified payments count | `PaymentTransaction.is_qualifying` set by status-API verification; browser callbacks only trigger a check (`webhooks.py`, existing tests) |
| No double counting | DB unique constraints; `purchases()` collapses split tenders to one invoice |
| Products come from invoices | `purchases()` builds units/COGS only from `sales_order_item`; payment-only purchases have no units |
| No invented identity | customer only via invoice/order reference or CRM key; unmatched stays `customer_key = NULL` |
| Regulars are not credited | verdict uses treatment − holdout only; cohort table shows holdout conversion per P1 segment |
| Holdout sales count | holdout invoices carry no campaign tag; evaluation joins on assignment, not on tags |
| No profit without COGS | contribution / net / ROI are `null` unless every counted line has COGS → verdict INCONCLUSIVE |
| Approval cannot be bypassed | `lifecycle.approve` requires OWNER, `confirm=true`, preflight READY for the *current* config hash |
| Assignments immutable | assigned once at approval; DB unique constraint; legacy assignment endpoint returns 409 for managed campaigns |
| AI cannot decide | verdict = `engine.decide` (rules); `explain.guarded_rewrite` rejects text with new numbers |
| Demo never looks real | demo merchants `is_synthetic`, `DEMO_*` ids, `SYNTHETIC` label, `SIMULATED_PROVIDER` verification, endpoints disabled unless `PULSE_DEMO_MODE=1` and refused for non-demo tenants |
| Tenant isolation | merchant resolved from credential only; every query filters by `merchant_id`; cross-tenant ids return 404 |

## Money definitions

- Net revenue = gross sales (ex-tax) − discounts − max(line returns, refunds).
- Contribution = net revenue − COGS (requires COGS on every counted line).
- Incremental X = (mean X per treatment customer − mean X per holdout customer) × treatment customers, with 95 % CI.
- Campaign cost = non-discount costs (messages + fixed); discounts are already inside net revenue.
- Net campaign contribution = incremental contribution − campaign cost. ROI = net / cost when cost > 0.
- All money is integer paise; only rates are floats.

## Decision rules (rule_version `pulse.assurance.decision.1.0.0`)

1. Integrity BROKEN → **INCONCLUSIVE** (grade F).
2. Either arm below P1's `min_denominator_for_rate` (30) → **INCONCLUSIVE**.
3. COGS incomplete → **INCONCLUSIVE** ("Contribution unavailable — cost data missing").
4. Net contribution 95 % lower bound > 0 → **KEEP**.
5. Significant conversion or unit lift but net estimate ≤ 0 → **CHANGE**.
6. Significant lift, net uncertain → **INCONCLUSIVE**.
7. No significant lift and net estimate < 0 → **STOP**; otherwise **INCONCLUSIVE**.

Validity grade: F broken; C small sample / no COGS / achieved MDE > 2× target; B integrity warnings or MDE > target; A otherwise.
