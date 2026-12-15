# Merchant referral programme

**Status:** implemented and tested. The reward is a **demo account credit (₹500)**, not cash. No payout system is
connected.

## Flow

1. Each shop gets a unique referral code and a link (`/onboarding?ref=CODE`). The sign-up form pre-fills the code.
2. **SIGNED_UP.** At registration `record_signup()` links the new shop to the referrer. Unknown codes are ignored.
3. **VERIFIED.** The referred shop has an active provider or Paytm connection, or at least one verified payment.
4. **QUALIFIED.** The referred shop has **≥ 10 verified, successful, non-synthetic, non-test payments within 30
   days** of signing up.
5. **REWARD_APPROVED.** The referrer approves the reward explicitly. This is an owner action and is audited. Only a
   QUALIFIED referral can be approved; anything else returns 409.

The status is re-checked from the database every time. Nothing moves forward on a client claim.

## Fraud prevention

| Abuse | Control |
|---|---|
| Self-referral (own code) | rejected (`SELF_REFERRAL`) |
| Self-referral with a referrer's own user email | rejected (`SELF_REFERRAL`) |
| Many sign-ups from one source | a fingerprint is built from the SHA-256 of the email domain plus the client address. A fourth sign-up from the same fingerprint within 24 h is rejected (`TOO_MANY_SIGNUPS_FROM_SAME_SOURCE`) |
| Referring the same shop twice | unique `referred_merchant_id` |
| Fake activity | only verified SUCCESS payments count. Synthetic and test payments are excluded |
| Unearned rewards | no automatic payout. The owner must approve, and the approval is logged |

## API and UI

- API: `GET /api/v1/referrals` (code, link, progress list, counts, rewards earned and pending, conversion rate) ·
  `POST /api/v1/referrals/{id}/approve`
- UI: Settings → **Refer a merchant** (copy the link, see each referral's progress in plain words, approve rewards)

## Tests

- `test_referral_rewards_only_after_verified_qualifying_onboarding` (also proves synthetic payments never qualify,
  and that approval before qualifying returns 409)
- `test_self_referral_and_duplicate_referred_are_blocked`
- `test_repeat_signups_from_one_source_are_rejected`
- the onboarding `?ref=` prefill (e2e)
