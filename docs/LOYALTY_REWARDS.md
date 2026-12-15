# Loyalty and the one unified rewards engine

**Status:** implemented and tested (`backend/app/growth/loyalty.py`, engine `pulse.rewards.1.0.0`). Campaign
offers, loyalty points, referral credits and partner offers all use this one engine. There is no second rewards
system. The m'loyal and Paytm loyalty APIs are **not connected**.

## Programme (merchant-editable, Settings → Loyalty)

| Setting | Default |
|---|---|
| Earn rate | 1 point per ₹100 paid |
| Point value | 100 points = ₹10 |
| Minimum redemption | 100 points |
| Expiry | 180 days, first in, first out |
| Repeat bonus | +20 points on every 5th purchase |
| Spend milestones | +100 points at ₹5,000 and +250 points at ₹10,000 |
| Tiers (by 90-day spend) | Silver ×1.0 · Gold ≥ ₹2,000 ×1.25 · Platinum ≥ ₹5,000 ×1.5 |

## Integrity rules

- **Earning.** Points are earned only from **server-verified, successful payments linked to a known customer**.
  Pending, failed and unlinked payments earn nothing.
- **Append-only ledger.** Ledger entries are EARN, BONUS, REDEEM, EXPIRE and REVERSE. Each one has a unique
  `(merchant_id, entry_type, source_ref)`, so a purchase can never be rewarded twice, a refund never reversed
  twice, points never expired twice and a redemption never processed twice. A concurrent `sync` rolls back and
  retries.
- **Refunds and reversals.** These take back points in proportion to the refunded share. Only the difference is
  posted.
- **Redemption.** Redemption is decided in code. The checks are:
  - the programme is on
  - the customer is known
  - the offer is active and within its per-customer limit
  - the minimum is met
  - the balance is sufficient
  - there is an **idempotency key**: the same key with the same request returns the first result, and the same key
    with a different request returns 409
- **Refund-abuse review.** If more than half of a customer's recent payments were refunded, redemption returns
  `REVIEW_REQUIRED`.
- **The assistant only drafts.** The assistant and Smart Loyalty suggestions can only create a **DRAFT** offer. The
  owner activates it, and activation is audited.

## Offers

- **Audiences:** NEW, REGULAR, INACTIVE (no visit for 45+ days), HIGH_VALUE (top tier), ALL.
- **Reward types:** bonus points (1–5,000), percent off (1–50 %), flat off, free item.
- **Lifecycle:** DRAFT → ACTIVE → PAUSED / ENDED.

## Analytics (Customers page + Settings → Loyalty)

- points issued, redeemed, expired and reversed
- outstanding liability in ₹
- redemption rate, redeemers, tier mix and per-offer usage
- "Smart reward ideas" (behaviour-based drafts, for example "points for customers who haven't come back in 45 days")
- each customer's balance, tier, history and redeemable offers on the customer page

## API

- `GET /api/v1/loyalty` · `PUT /api/v1/loyalty/program`
- `POST /api/v1/loyalty/offers` · `POST /api/v1/loyalty/offers/{id}/status`
- `GET /api/v1/loyalty/customers/{key}` · `POST /api/v1/loyalty/redeem` · `GET /api/v1/loyalty/ledger`
- `POST /api/v1/copilot/reward-drafts`

## Tests (`tests/test_rewards_referrals_network.py`)

- `test_points_only_from_verified_purchases_and_sync_is_idempotent`
- `test_redemption_is_idempotent_and_checks_balance` (conflict, insufficient points, below minimum)
- `test_refund_reverses_points_once`
- `test_points_expire_once_fifo`
- `test_reward_offers_start_as_drafts_and_need_owner_activation` (including assistant drafts)
- `test_loyalty_customer_profile_is_tenant_scoped`
- `test_redemption_needs_review_when_most_recent_payments_were_refunded`
- `test_offer_redemption_respects_per_customer_limit`
