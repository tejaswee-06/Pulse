"""Smart Merchant Subscription (Starter / Growth / Pro) and the Merchant Referral Programme.

Entitlements are enforced on the server (``require_feature``); the frontend only reflects them. Billing is a
clearly labelled DEMO flow: no card, UPI mandate or payment is collected until a real billing provider is
connected. Referral rewards are paid only for verified, qualifying onboarding and need an explicit approval.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import (AuditLog, Merchant, MerchantReferral, MerchantSubscription, MerchantUser, PaymentTransaction,
                      ReferralCode, SubscriptionEvent, UsageCounter)

PLAN_ORDER = ["STARTER", "GROWTH", "PRO"]
PLANS = {
    "STARTER": {"name": "Starter", "name_hi": "स्टार्टर", "price_paise": 0, "period": "month",
                "tagline": "Understand your shop", "tagline_hi": "अपनी दुकान को समझें",
                "limits": {"assistant_messages": 60, "simulations": 10, "voice_characters": 20_000},
                "features": ["growth_score", "daily_summary", "early_warning", "payment_analytics", "customer_groups",
                             "assistant", "loyalty_basic", "campaign_assurance", "referrals"]},
    "GROWTH": {"name": "Growth", "name_hi": "ग्रोथ", "price_paise": 49_900, "period": "month",
               "tagline": "Grow with smarter campaigns", "tagline_hi": "समझदार कैंपेन से बढ़ें",
               "limits": {"assistant_messages": 600, "simulations": 200, "voice_characters": 250_000},
               "features": ["growth_score", "daily_summary", "early_warning", "payment_analytics", "customer_groups",
                            "assistant", "loyalty_basic", "campaign_assurance", "referrals",
                            "profit_leaks", "what_if", "budget_allocator", "cannibalisation", "lifetime_value",
                            "ai_cmo", "ad_copy", "loyalty_advanced", "voice", "partner_network"]},
    "PRO": {"name": "Pro", "name_hi": "प्रो", "price_paise": 149_900, "period": "month",
            "tagline": "Plan, forecast and run like a pro", "tagline_hi": "योजना, पूर्वानुमान और पेशेवर संचालन",
            "limits": {"assistant_messages": 3000, "simulations": 2000, "voice_characters": 1_500_000},
            "features": ["growth_score", "daily_summary", "early_warning", "payment_analytics", "customer_groups",
                         "assistant", "loyalty_basic", "campaign_assurance", "referrals",
                         "profit_leaks", "what_if", "budget_allocator", "cannibalisation", "lifetime_value",
                         "ai_cmo", "ad_copy", "loyalty_advanced", "voice", "partner_network",
                         "demand_forecast", "staffing", "margin", "ai_cfo", "ops_agent_plus", "cohorts"]},
}
FEATURE_LABELS = {
    "growth_score": "Business health score", "daily_summary": "Daily summary", "early_warning": "Early warnings",
    "payment_analytics": "Payment insights", "customer_groups": "Customer groups", "assistant": "Ask PULSE assistant",
    "loyalty_basic": "Points loyalty", "campaign_assurance": "Campaign readiness check & results",
    "referrals": "Refer a merchant", "profit_leaks": "Profit leak finder", "what_if": "What-if planner",
    "budget_allocator": "Budget planner", "cannibalisation": "“Would buy anyway” check",
    "lifetime_value": "Customer value", "ai_cmo": "Marketing advisor", "ad_copy": "Message & ad writer",
    "loyalty_advanced": "Smart rewards", "voice": "Voice in Hindi & English", "partner_network": "Partner shops",
    "demand_forecast": "Demand & stock forecast", "staffing": "Busy-hour planner", "margin": "Expenses & profit",
    "ai_cfo": "Money advisor", "ops_agent_plus": "Operations alerts", "cohorts": "Customer cohorts",
}
CORE_FEATURES = {"campaign_assurance"}          # V6 core is never paywalled
REFERRAL_REWARD_PAISE = 50_000                  # Rs 500 account credit (demo credit, not cash)
QUALIFY_MIN_PAYMENTS = 10
QUALIFY_DAYS = 30


def period_key(now: datetime | None = None) -> str:
    n = now or utcnow()
    return f"{n.year:04d}-{n.month:02d}"


def subscription(db: Session, merchant: Merchant) -> MerchantSubscription:
    mid = merchant.merchant_id
    s = db.get(MerchantSubscription, mid)
    if s is None:
        now = utcnow()
        # Demo shops start on a labelled Pro trial so every capability can be shown; real shops start on Starter.
        plan, status = ("PRO", "TRIAL") if merchant.is_synthetic else ("STARTER", "ACTIVE")
        try:
            s = MerchantSubscription(merchant_id=mid, plan=plan, status=status, billing_mode="DEMO",
                                     started_at=now, current_period_end=now + timedelta(days=30))
            db.add(s)
            db.add(SubscriptionEvent(merchant_id=mid, event_type="STARTED", to_plan=plan, actor="system"))
            db.flush()
        except IntegrityError:
            # A parallel request created it first; use that row.
            db.rollback()
            s = db.get(MerchantSubscription, mid)
    _roll(db, s)
    return s


def _roll(db: Session, s: MerchantSubscription) -> None:
    """Apply period-end changes (scheduled downgrade / cancellation) and renew in the demo billing flow."""
    now = utcnow()
    while s.current_period_end <= now:
        if s.cancel_at_period_end:
            db.add(SubscriptionEvent(merchant_id=s.merchant_id, event_type="CANCELLED", from_plan=s.plan,
                                     to_plan="STARTER", actor="system"))
            s.plan, s.status, s.cancel_at_period_end, s.pending_plan = "STARTER", "ACTIVE", False, None
        elif s.pending_plan:
            db.add(SubscriptionEvent(merchant_id=s.merchant_id, event_type="DOWNGRADED", from_plan=s.plan,
                                     to_plan=s.pending_plan, actor="system"))
            s.plan, s.pending_plan = s.pending_plan, None
        price = PLANS[s.plan]["price_paise"]
        if price:
            db.add(SubscriptionEvent(merchant_id=s.merchant_id, event_type="INVOICE", to_plan=s.plan,
                                     amount_paise=price, billing_mode=s.billing_mode, actor="system"))
        s.current_period_end = s.current_period_end + timedelta(days=30)


def usage(db: Session, merchant_id: str, feature: str, now: datetime | None = None) -> int:
    row = db.get(UsageCounter, (merchant_id, period_key(now), feature))
    return row.count if row else 0


def consume(db: Session, merchant: Merchant, feature: str, amount: int = 1) -> dict:
    """Count usage against the plan limit; raise 429 with a plain message when the limit is reached."""
    for _ in range(3):
        s = subscription(db, merchant)
        limit = PLANS[s.plan]["limits"].get(feature)
        key = (merchant.merchant_id, period_key(), feature)
        row = db.get(UsageCounter, key)
        used = row.count if row else 0
        if limit is not None and used + amount > limit:
            raise HTTPException(429, {"code": "PLAN_LIMIT_REACHED", "feature": feature, "limit": limit, "used": used,
                                      "plan": s.plan, "message": f"You have used this month's {FEATURE_LABELS.get(feature, feature)} limit on {PLANS[s.plan]['name']}."})
        try:
            if row is None:
                db.add(UsageCounter(merchant_id=key[0], period=key[1], feature=feature, count=amount))
            else:
                # Atomic increment: concurrent requests never lose a count.
                db.execute(update(UsageCounter).where(UsageCounter.merchant_id == key[0], UsageCounter.period == key[1],
                                                      UsageCounter.feature == feature).values(count=UsageCounter.count + amount))
            db.flush()
            return {"used": used + amount, "limit": limit}
        except IntegrityError:
            db.rollback()                     # a parallel request inserted the counter first: retry as an update
    raise HTTPException(503, "Usage could not be recorded; please retry.")


def has_feature(db: Session, merchant: Merchant, feature: str) -> bool:
    if feature in CORE_FEATURES:
        return True
    return feature in PLANS[subscription(db, merchant).plan]["features"]


def min_plan_for(feature: str) -> str:
    return next((p for p in PLAN_ORDER if feature in PLANS[p]["features"]), "PRO")


def require_feature(feature: str):
    """FastAPI dependency: 403 PLAN_UPGRADE_REQUIRED unless the merchant's plan includes ``feature``."""
    from ..api.deps import Principal, current_principal, get_db

    def dep(p: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Principal:
        if not has_feature(db, p.merchant, feature):
            need = min_plan_for(feature)
            raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": feature, "required_plan": need,
                                      "message": f"{FEATURE_LABELS.get(feature, feature)} is part of the {PLANS[need]['name']} plan."})
        db.commit()
        return p
    return dep


def subscription_out(db: Session, merchant: Merchant) -> dict:
    s = subscription(db, merchant)
    plan = PLANS[s.plan]
    used = {f: usage(db, merchant.merchant_id, f) for f in plan["limits"]}
    history = [{"type": e.event_type, "from": e.from_plan, "to": e.to_plan, "amount_paise": e.amount_paise,
                "billing_mode": e.billing_mode, "at": e.at.isoformat()}
               for e in db.scalars(select(SubscriptionEvent).where(SubscriptionEvent.merchant_id == merchant.merchant_id)
                                   .order_by(SubscriptionEvent.at.desc(), SubscriptionEvent.id.desc()).limit(24))]
    return {"plan": s.plan, "plan_name": plan["name"], "status": s.status, "billing_mode": s.billing_mode,
            "billing_note": "Demo billing: no money is collected. A real billing provider must be connected before charging.",
            "current_period_end": s.current_period_end.isoformat(), "cancel_at_period_end": s.cancel_at_period_end,
            "pending_plan": s.pending_plan, "limits": plan["limits"], "usage": used,
            "features": plan["features"], "plans": plans_out(), "history": history,
            "feature_labels": FEATURE_LABELS}


def plans_out() -> list[dict]:
    return [{"id": k, **{x: v for x, v in PLANS[k].items()},
             "feature_names": [FEATURE_LABELS[f] for f in PLANS[k]["features"]]} for k in PLAN_ORDER]


def change_plan(db: Session, merchant: Merchant, plan: str, actor: str) -> dict:
    if plan not in PLANS:
        raise HTTPException(422, "Unknown plan")
    s = subscription(db, merchant)
    if plan == s.plan and not s.pending_plan and not s.cancel_at_period_end:
        return subscription_out(db, merchant)
    up = PLAN_ORDER.index(plan) > PLAN_ORDER.index(s.plan)
    if up or plan == s.plan:
        db.add(SubscriptionEvent(merchant_id=merchant.merchant_id, event_type="UPGRADED" if up else "RESUMED",
                                 from_plan=s.plan, to_plan=plan, actor=actor, billing_mode=s.billing_mode,
                                 amount_paise=PLANS[plan]["price_paise"] if up else 0))
        s.plan, s.pending_plan, s.cancel_at_period_end = plan, None, False
        if s.status == "TRIAL" and up:
            s.status = "ACTIVE"
    else:
        s.pending_plan = plan                      # downgrade at the end of the paid period, never mid-period
        db.add(SubscriptionEvent(merchant_id=merchant.merchant_id, event_type="DOWNGRADE_SCHEDULED",
                                 from_plan=s.plan, to_plan=plan, actor=actor))
    db.add(AuditLog(merchant_id=merchant.merchant_id, actor=actor, action="SUBSCRIPTION_CHANGED",
                    entity_type="merchant_subscription", entity_id=merchant.merchant_id, detail={"to": plan}))
    db.flush()
    return subscription_out(db, merchant)


def cancel(db: Session, merchant: Merchant, actor: str, resume: bool = False) -> dict:
    s = subscription(db, merchant)
    s.cancel_at_period_end = not resume
    db.add(SubscriptionEvent(merchant_id=merchant.merchant_id, event_type="RESUMED" if resume else "CANCEL_SCHEDULED",
                             from_plan=s.plan, actor=actor))
    db.add(AuditLog(merchant_id=merchant.merchant_id, actor=actor,
                    action="SUBSCRIPTION_RESUMED" if resume else "SUBSCRIPTION_CANCEL_SCHEDULED",
                    entity_type="merchant_subscription", entity_id=merchant.merchant_id))
    db.flush()
    return subscription_out(db, merchant)


# ------------------------------------------------------------------------------------------------ referrals
def _code() -> str:
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"         # no 0/O/1/I confusion
    return "PL" + "".join(secrets.choice(alphabet) for _ in range(6))


def referral_code(db: Session, merchant_id: str) -> ReferralCode:
    r = db.get(ReferralCode, merchant_id)
    if r is None:
        for _ in range(5):
            c = _code()
            if db.scalar(select(ReferralCode).where(ReferralCode.code == c)) is None:
                try:
                    r = ReferralCode(merchant_id=merchant_id, code=c)
                    db.add(r)
                    db.flush()
                except IntegrityError:
                    db.rollback()
                    r = db.get(ReferralCode, merchant_id)
                    if r is None:
                        continue
                break
    return r


def fingerprint(email: str, client: str | None) -> str:
    domain = email.split("@")[-1].lower().strip()
    return hashlib.sha256(f"{domain}|{client or ''}".encode()).hexdigest()


def record_signup(db: Session, code: str, referred: Merchant, email: str, client: str | None) -> MerchantReferral | None:
    """Called at registration. Unknown codes are ignored; self-referral and repeat signups are rejected."""
    rc = db.scalar(select(ReferralCode).where(ReferralCode.code == code.strip().upper()))
    if rc is None:
        return None
    fp = fingerprint(email, client)
    reason = None
    if rc.merchant_id == referred.merchant_id:
        reason = "SELF_REFERRAL"
    else:
        referrer_emails = list(db.scalars(select(MerchantUser.email).where(MerchantUser.merchant_id == rc.merchant_id)))
        if any(e.lower() == email.lower() for e in referrer_emails):
            reason = "SELF_REFERRAL"
        elif db.scalar(select(func.count()).select_from(MerchantReferral).where(
                MerchantReferral.referrer_merchant_id == rc.merchant_id, MerchantReferral.signup_fingerprint == fp,
                MerchantReferral.created_at >= utcnow() - timedelta(days=1))) >= 3:
            reason = "TOO_MANY_SIGNUPS_FROM_SAME_SOURCE"
    ref = MerchantReferral(referrer_merchant_id=rc.merchant_id, referred_merchant_id=referred.merchant_id, code=rc.code,
                           signup_fingerprint=fp, status="REJECTED" if reason else "SIGNED_UP", reject_reason=reason)
    db.add(ref)
    db.flush()
    return ref


def evaluate_referral(db: Session, ref: MerchantReferral) -> MerchantReferral:
    """Move a referral forward only on verified facts: onboarding verified (provider connection or verified
    payments) and qualifying activity (≥10 verified payments within 30 days of signup)."""
    if ref.status in ("REJECTED", "REWARD_APPROVED"):
        return ref
    from ..models import MerchantPaytmConnection, ProviderConnection
    mid = ref.referred_merchant_id
    connected = db.scalar(select(func.count()).select_from(ProviderConnection).where(
        ProviderConnection.merchant_id == mid, ProviderConnection.status == "ACTIVE")) or 0
    connected += db.scalar(select(func.count()).select_from(MerchantPaytmConnection).where(
        MerchantPaytmConnection.merchant_id == mid, MerchantPaytmConnection.status == "ACTIVE")) or 0
    verified = db.scalar(select(func.count()).select_from(PaymentTransaction).where(
        PaymentTransaction.merchant_id == mid, PaymentTransaction.verified_status == "SUCCESS",
        PaymentTransaction.is_synthetic.is_(False), PaymentTransaction.is_test.is_(False),
        PaymentTransaction.txn_at <= ref.created_at + timedelta(days=QUALIFY_DAYS))) or 0
    now = utcnow()
    if ref.status == "SIGNED_UP" and (connected or verified):
        ref.status, ref.verified_at = "VERIFIED", now
    if ref.status == "VERIFIED" and verified >= QUALIFY_MIN_PAYMENTS:
        ref.status, ref.qualified_at, ref.reward_paise = "QUALIFIED", now, REFERRAL_REWARD_PAISE
    return ref


def approve_referral(db: Session, merchant_id: str, referral_id: int, actor: str) -> MerchantReferral:
    ref = db.get(MerchantReferral, referral_id)
    if ref is None or ref.referrer_merchant_id != merchant_id:
        raise HTTPException(404, "Referral not found")
    evaluate_referral(db, ref)
    if ref.status != "QUALIFIED":
        raise HTTPException(409, "Only a qualified referral can be approved for a reward")
    ref.status, ref.approved_at, ref.approved_by = "REWARD_APPROVED", utcnow(), actor
    db.add(AuditLog(merchant_id=merchant_id, actor=actor, action="REFERRAL_REWARD_APPROVED", entity_type="merchant_referral",
                    entity_id=str(ref.id), detail={"reward_paise": ref.reward_paise}))
    return ref


STATUS_TEXT = {"SIGNED_UP": "Signed up — waiting for verification", "VERIFIED": "Verified — waiting for first sales",
               "QUALIFIED": "Qualified — reward ready to approve", "REWARD_APPROVED": "Reward approved",
               "REJECTED": "Not eligible"}


def referrals_out(db: Session, merchant: Merchant, frontend_url: str) -> dict:
    rc = referral_code(db, merchant.merchant_id)
    rows = list(db.scalars(select(MerchantReferral).where(MerchantReferral.referrer_merchant_id == merchant.merchant_id)
                           .order_by(MerchantReferral.created_at.desc())))
    for r in rows:
        evaluate_referral(db, r)
    names = {m.merchant_id: m.name for m in db.scalars(select(Merchant).where(
        Merchant.merchant_id.in_([r.referred_merchant_id for r in rows] or ["-"])))}
    items = [{"id": r.id, "shop": (names.get(r.referred_merchant_id) or "A merchant")[:3] + "•••",
              "status": r.status, "status_text": STATUS_TEXT[r.status], "reject_reason": r.reject_reason,
              "reward_paise": r.reward_paise, "created_at": r.created_at.isoformat()} for r in rows]
    counts = {s: sum(1 for r in rows if r.status == s) for s in STATUS_TEXT}
    return {"code": rc.code, "link": f"{frontend_url.rstrip('/')}/app?ref={rc.code}", "items": items,
            "analytics": {"invited": len(rows), **counts,
                          "rewards_earned_paise": sum(r.reward_paise for r in rows if r.status == "REWARD_APPROVED"),
                          "rewards_pending_paise": sum(r.reward_paise for r in rows if r.status == "QUALIFIED"),
                          "conversion_rate": round((counts["QUALIFIED"] + counts["REWARD_APPROVED"]) / len(rows), 4) if rows else None},
            "rules": [f"You earn ₹{REFERRAL_REWARD_PAISE // 100} account credit when a shop you invite completes verified onboarding "
                      f"and receives {QUALIFY_MIN_PAYMENTS} verified payments within {QUALIFY_DAYS} days.",
                      "Self-referrals, duplicate sign-ups and test or demo payments never qualify.",
                      "Each reward is approved by you before it is credited. Demo credit only: no cash is paid in this build."],
            "rules_hi": [f"जिस दुकान को आप बुलाते हैं वह सत्यापित ऑनबोर्डिंग पूरी करे और {QUALIFY_DAYS} दिनों में {QUALIFY_MIN_PAYMENTS} सत्यापित भुगतान पाए, तो आपको ₹{REFERRAL_REWARD_PAISE // 100} क्रेडिट मिलेगा।",
                         "ख़ुद को रेफ़र करना, दोहरा साइन-अप और टेस्ट/डेमो भुगतान कभी योग्य नहीं होते।",
                         "हर रिवॉर्ड आपकी मंज़ूरी के बाद ही जुड़ता है। इस बिल्ड में सिर्फ़ डेमो क्रेडिट।"]}
