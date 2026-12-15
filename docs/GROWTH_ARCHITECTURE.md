# PULSE growth layer — architecture (Checkpoint 05)

PULSE = **campaign assurance (V6, unchanged)** + a **growth layer** that adds merchant intelligence, planning,
operations, loyalty, subscriptions, referrals, a partner network, an internal Paytm view and one AI assistant with
voice. Principle: *more capability behind the scenes, less complexity for the merchant* — every new capability
lives inside an existing page; the bottom dock still has the same 8 destinations.

## 1. Data flow

```
verified payments ─┐                      ┌─ growth/health.py      A1 score · A2 leaks · A3 warnings
PAID invoices/SKUs ┼─► assurance/data.py ─┼─ growth/planning.py    B4 what-if · B5 budget · B6 would-buy-anyway
P1 features/RFM ───┤   (purchases(),      ├─ growth/operations.py  C7 demand/stock · C8 busy hours · C9 margin
stored evaluations ┘    p1_features())    ├─ growth/customers.py   payment analytics · RFM groups · cohorts · D10 CLV
                       growth/data.py     ├─ growth/loyalty.py     ONE rewards engine (points ledger) · D12
                       (GrowthData: one   ├─ growth/accounts.py    Starter/Growth/Pro · usage · referrals
                        cached, tenant-   ├─ growth/network.py     D11 partner network
                        scoped view per   ├─ growth/agents.py      E13 CFO · E14 CMO · E15 Ops briefs (bilingual facts)
                        request)          └─ growth/paytm.py       capability map · geo (synthetic) · E16 field sales
                                                   │
          api/growth.py · api/voice.py · api/internal.py · api/copilot.py (assistant)
                                                   │
      existing pages: Home · Customers · Payments · Campaigns · Insights(+Products) · Settings · + floating assistant
```

`GrowthData` (backend/app/growth/data.py) is built once per request from the **authenticated** merchant. It holds the
reference time (demo shops use the end of their synthetic data, labelled), the P1 primary signal window (28 days),
the P1 minimum denominator, purchases for the last 182 days, P1 features, payment rows, campaigns and stored
evaluations. All modules read through it, so every card uses the same windows and definitions.

## 2. Non-negotiable rules (carried from V6)

| Rule | Where it is enforced |
|---|---|
| Numbers come only from verified records | `purchases()` counts server-verified SUCCESS payments and PAID invoices only |
| Revenue ≠ profit; profit only with costs | `period_stats` (COGS completeness), `operations.margin` (expenses required) |
| Propensity ≠ uplift | `planning.cannibalisation` keeps "likely to buy anyway" (ranking) apart from measured holdout results |
| Estimates are labelled | simulator `disclaimer`, `assumptions`, `lift_source`; CLV `limitations`; forecasts' `forecast_reliability` |
| Not enough data → say so | score parts drop out and weights re-normalise; simulator returns `blocked`; peak hours `INSUFFICIENT_DATA` |
| LLM cannot decide or approve | assistant actions are an allow-list of *draft/open* actions; drafts go through preflight + owner approval |
| Tenant isolation | every function takes the principal's merchant; tests cover cross-tenant reads/writes |
| Internal ≠ merchant | `/api/v1/internal/*` accepts only the internal token (or the demo-only signed token), never a merchant session |

## 3. Where each capability appears (no new dock items)

| Existing page | Added inside it |
|---|---|
| Home `/app` | Business health score (A1) with "View details", Today at your shop (Operations advisor, E15), Early warnings (A3), Ideas for your area (geo, merchant-safe) |
| Customers `/app/customers` | Your most valuable customers (RFM groups / m'loyal clustering), New–returning–lost, month-by-month cohorts (Pro), Customer value (D10), Loyalty & rewards summary |
| Customer `/app/customers/:id` | Loyalty points, tier, history, redeem at the counter |
| Payments `/app/payments` | Payment insights: success/failure, sources, methods, failure reasons, refunds, daily trend, advice (Payment Analytics) |
| Campaigns `/app/campaigns` | "Plan before you spend": Marketing advisor (E14, Pi-style targeting + channels), What if…? (B4), Budget (B5), Would buy anyway (B6), Message writer (AI ad copy) |
| Insights `/app/insights` | Your money, explained (E13 CFO), Where profit may be leaking (A2), Early warnings |
| Products `/app/insights/products` | Demand & stock for 7 days with reorder advice (C7), Busy and quiet hours (C8) |
| Settings `/app/settings/*` | Your plan · Loyalty & rewards · Refer a merchant · Partner shops (D11) · Expenses & profit (C9) · Payments & integrations (capability map) |
| Every page | **Ask PULSE** — one assistant, text + voice, English/Hindi/Hinglish, page-aware, CFO/CMO/Ops roles |

Only one new route exists for a functional reason: `/app/paytm` — the **internal** Paytm team view (geography, field
sales, retention signals, revenue levers). It is not in the dock and needs internal access. `/app/copilot` (from
Checkpoint 04) now shows the *same* assistant full-screen.

## 4. API (new operations; all under `/api/v1`, JSON, merchant from the session or API key)

| Method & path | Plan feature | Purpose |
|---|---|---|
| GET `/growth/overview` | growth_score | Home: score + daily summary + top warnings + local ideas |
| GET `/growth/score`, `/growth/warnings`, `/growth/daily-summary` | Starter | A1 / A3 / E15 |
| GET `/growth/leaks` | Growth | A2 profit leaks |
| GET `/growth/simulate?strategy=…`, `/growth/simulate/compare` | Growth (counts usage) | B4 |
| GET `/growth/budget` | Growth | B5 |
| GET `/growth/cannibalisation` | Growth | B6 |
| GET `/growth/demand`, `/growth/peak-hours`, `/growth/margin`; PUT `/growth/expenses` (owner) | Pro | C7 / C8 / C9 |
| GET `/growth/clv` | Growth | D10 |
| GET `/growth/customers/analytics`, `/growth/payments/analytics` | Starter (cohorts: Pro) | Payment Analytics capability |
| GET `/growth/briefs/{cfo,cmo,ops}` | Pro / Growth / Starter | E13–E15 briefs |
| POST `/growth/ad-copy` | Growth | AI ad copy (Gemini if configured, templates otherwise) |
| GET `/growth/channels`, `/growth/local`, `/integrations/paytm-capabilities` | any | channel states, local ideas, capability map |
| GET `/loyalty`; PUT `/loyalty/program` (owner); POST `/loyalty/offers` (owner/staff); POST `/loyalty/offers/{id}/status` (owner); GET `/loyalty/customers/{key}`; POST `/loyalty/redeem` (owner/staff, idempotent); GET `/loyalty/ledger` | Starter | unified rewards |
| GET `/subscription`; POST `/subscription/change`, `/subscription/cancel` (owner) | any | plans |
| GET `/referrals`; POST `/referrals/{id}/approve` (owner); `referral_code` on `/auth/register` | any | referrals |
| GET `/network`; PUT `/network/profile`; POST `/network/partnerships`, `/network/partnerships/{id}/status` (owner) | Growth | D11 |
| POST `/copilot/chat` (page, agent, language, channel); POST `/copilot/drafts`; POST `/copilot/reward-drafts` | assistant (counts usage) | the one assistant |
| GET `/voice/config`; POST `/voice/tts`; POST `/voice/stt` | voice (Growth) | ElevenLabs proxy |
| GET `/internal/geo`, `/internal/field-sales`, `/internal/capabilities`, `/internal/monetisation` | internal token | Paytm internal |
| POST `/demo/internal-session` | demo mode only | 2-hour signed internal demo token |

Full schema: `docs/openapi.json` (117 operations). Plan-gated calls return `403 {"code":"PLAN_UPGRADE_REQUIRED", "required_plan", "message"}`;
usage limits return `429 {"code":"PLAN_LIMIT_REACHED", …}`. The UI shows these as a friendly "part of the Growth plan" card.

## 5. Data model (migration `0004_growth`, additive only)

`merchant_subscription`, `subscription_event`, `usage_counter`, `referral_code`, `merchant_referral`,
`loyalty_program`, `reward_offer`, `loyalty_ledger` (unique `(merchant, entry_type, source_ref)`), `merchant_expense`
(unique per month/category), `network_profile`, `partnership`. Verified on SQLite and PostgreSQL 16 (0 schema
differences vs models). Demo reset deletes these rows for demo shops in FK-safe order.

## 6. The end-to-end story the features form

Merchant acquisition (referral / field sales) → onboarding → business health (A1) → diagnosis (A2, A3, insights) →
prediction (CLV, demand) → planning (what-if, budget, would-buy-anyway) → targeting (groups, advisor) → **campaign
readiness check → owner approval → simulated execution → integrity monitor → holdout comparison → contribution after
costs → KEEP / CHANGE / STOP / INCONCLUSIVE** (V6, unchanged) → verified outcome feeds the next recommendation and the
simulator's "likely" case (only grade A/B results). The merchant can drive any step by tapping or by asking PULSE in
Hindi or English.
