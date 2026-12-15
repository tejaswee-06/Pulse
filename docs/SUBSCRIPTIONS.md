# Smart Merchant Subscription — Starter / Growth / Pro

**Status:** implemented and tested. Entitlements are enforced on the backend. **Billing is a demo flow**: no card, UPI
mandate or money is collected. A real billing provider (for example Paytm Subscriptions / UPI AutoPay) needs an
authorised integration and is not connected.

## Plans (`backend/app/growth/accounts.py::PLANS`)

| | Starter | Growth | Pro |
|---|---|---|---|
| Demo price / month | ₹0 | ₹499 | ₹1,499 |
| Ask PULSE messages / month | 60 | 600 | 3,000 |
| What-if runs / month | 10 | 200 | 2,000 |
| Voice characters / month | 20,000 | 250,000 | 1,500,000 |
| Campaign readiness check, approval, results (V6 core) | ✓ (never paywalled) | ✓ | ✓ |
| Business health score, daily summary, early warnings, payment insights, customer groups, points loyalty, assistant, referrals | ✓ | ✓ | ✓ |
| Profit leak finder, what-if, budget planner, "would buy anyway", customer value, marketing advisor, message writer, smart rewards, voice, partner shops | — | ✓ | ✓ |
| Demand & stock forecast, busy-hour planner, expenses & profit, money advisor, operations alerts, cohorts | — | — | ✓ |

The prices are placeholders for the demo, not a commercial proposal.

## Rules

- **Server enforcement.** `require_feature(feature)` is a FastAPI dependency on each gated endpoint. A shop without
  the feature gets **403** `{"code":"PLAN_UPGRADE_REQUIRED","feature","required_plan","message"}`. The frontend only
  shows a friendly "Available on Growth" card.
- **Usage limits.** `consume()` increments a monthly `usage_counter` row atomically and retries after a concurrent
  insert. Going over the limit returns **429** `PLAN_LIMIT_REACHED` with the limit and the amount used.
- **Assistant gating.** Its tools are filtered by plan, so a Starter shop's assistant never reads Pro-only data.
- **Starting plan.** New real shops start on Starter. Demo shops (`is_synthetic`) start on a labelled **Pro trial**
  so judges can see every capability.
- **Upgrades** apply immediately. **Downgrades and cancellations** are scheduled for the end of the period. Resume
  undoes a scheduled cancellation.
- **Events and audit.** Every change writes a `subscription_event` row (STARTED, UPGRADED, DOWNGRADE_SCHEDULED,
  DOWNGRADED, CANCEL_SCHEDULED, CANCELLED, RESUMED, INVOICE) and an `audit_log` row.
- **Plan changes are owner actions.** The owner session is required, not an API key.

## API

`GET /api/v1/subscription` (plan, status, usage, the features available, all plans) · `POST /api/v1/subscription/change {plan}` ·
`POST /api/v1/subscription/cancel {resume?}`

## UI

Settings → **Your plan**: the current plan and a demo label, usage bars, a three-plan comparison, and upgrade,
downgrade and cancel buttons.

## Tests

- `test_plans_are_enforced_on_the_server` (403 with the required plan, upgrade unlocks, downgrade is scheduled)
- `test_usage_limits_return_429_with_plain_message`
- `test_scheduled_downgrade_and_cancellation_apply_at_period_end` (DOWNGRADED and demo INVOICE events)
- `test_viewer_role_cannot_change_plan_or_expenses`
- concurrency: the parallel `consume` 500 seen in browser testing was fixed (atomic update plus retry); there is no
  dedicated threaded unit test
- e2e (`frontend/e2e/growth.py`): the Settings plan section
