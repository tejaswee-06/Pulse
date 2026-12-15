# Paytm capability report

**No live Paytm integration is claimed.** This build has no authorised Paytm Payment Analytics, Pi, m'loyal, ads,
fraud or lending API. Each capability is in one of four states:

- **NATIVE** — PULSE does it itself
- **SIMULATED** — a labelled simulator
- **CODE_READY_NEEDS_CREDENTIALS** — implemented and tested against mocks; needs a MID, key and entitlements
- **NOT_CONNECTED**

The registry is `backend/app/growth/paytm.py::CAPABILITIES`, which is served at `GET /api/v1/integrations/paytm-capabilities`
and shown in Settings → Payments & integrations.

| Group | Capability | What PULSE does | Where | Connector |
|---|---|---|---|---|
| A | Paytm Payment Analytics | new, repeat and lost customers; RFM groups; cohorts; retention; payment source and success or failure; trends and recommendations, computed from verified payments | Payments, Customers | NOT_CONNECTED — PULSE complements it rather than replacing it |
| B | Pi Sales & Marketing Agent | the **existing** V6 campaign engine (recommendation → readiness check → owner approval → holdout-measured results) plus the marketing advisor, message and ad writer, channel advice, budget and duration | Campaigns | SIMULATED dispatch. Facebook/Instagram and WhatsApp lead generation are not connected |
| C | m'loyal loyalty intelligence | unified rewards engine, tiers, liability, reward effectiveness, RFM clusters, smart reward drafts | Customers, Settings → Loyalty | NOT_CONNECTED |
| other | AI Soundbox, Dynamic QR, POS/ECR | DQR and ECR code paths with server-side status verification | Payments | CODE_READY_NEEDS_CREDENTIALS |
| other | Payment Gateway | create-order, JS checkout, callback and webhooks with checksum verification | Payments | CODE_READY_NEEDS_CREDENTIALS |
| other | Failure analytics / AI Router | failure rate and reasons by channel and mode. Routing stays on Paytm's side | Payments | NOT_CONNECTED |
| other | Transaction monitoring, Pi fraud, promotion protection | idempotent payment and reward ledgers, refund-linked point reversal, referral abuse checks, campaign integrity monitor | Monitor, Loyalty | NOT_CONNECTED (deterministic PULSE rules only) |
| other | Refund and settlement information | refund webhooks and imports reduce sales and reverse points. PULSE never holds or settles funds | Payments | CODE_READY_NEEDS_CREDENTIALS |
| other | Merchant advertising | the budget planner shows sponsored campaigns as an unavailable option | Campaigns | NOT_CONNECTED |
| other | Financial-service discovery | an internal "eligibility conversation" flag only. No credit assessment or offers | `/app/paytm` | NOT_CONNECTED |
| other | Acquisition, onboarding, lifecycle | synthetic prospect map, field-sales route, real retention signals | `/app/paytm` | NOT_CONNECTED |

## Monetisation levers (prompt §16, internal endpoint `/internal/monetisation`)

| Lever | Status in this build |
|---|---|
| Premium AI subscriptions | implemented (demo billing), see `SUBSCRIPTIONS.md` |
| Marketing services and sponsored campaigns | channel adapters simulated; needs an authorised ads integration |
| Voucher and promotional partnerships | partner network implemented; vouchers not connected |
| Payment activity and merchant retention | retention signals from verified payments |
| Soundbox / POS adoption | device suggestions in field sales (synthetic prospects) |
| Financial-services distribution via authorised partners | not connected; conversation flag only |
| Enterprise AI services | not implemented |
| Cross-merchant sponsored discovery | partner network implemented; sponsorship not connected |

The endpoint returns only counts from this PULSE database (plans, demo monthly subscription value, referral
statuses). It makes no projections. Not every UPI QR payment earns a fee. Better merchant performance supports
retention and engagement, but it is not booked revenue.

## Cross-merchant network (capability 11)

- Shops opt in with a profile (category, area, what they offer).
- Discovery shows complementary categories in the same area (for example bakery ↔ café ↔ florist).
- A joint offer is proposed and then accepted or declined. In the demo, the partner's acceptance is simulated and
  labelled.
- No customer data is ever shared between shops. Only aggregate, opted-in profile data is visible.

Settings → Partner shops · `GET /network`, `PUT /network/profile`, `POST /network/partnerships`, `.../status` ·
tests in `test_rewards_referrals_network.py`.
