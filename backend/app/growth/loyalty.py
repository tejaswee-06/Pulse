"""Smart loyalty programme and the ONE unified rewards engine (sections 10 and D12).

Points are earned only from server-verified, qualifying payments that are linked to a customer. The ledger is
append-only and every entry has a unique (merchant, type, source_ref), so re-running ``sync`` can never award a
purchase twice, reverse a refund twice, expire the same points twice or process a redemption twice.
Eligibility, balances and redemptions are decided here in code; the assistant can only draft an offer.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import (AuditLog, Customer, LoyaltyLedger, LoyaltyProgram, PaymentTransaction, RewardOffer)

ENGINE_VERSION = "pulse.rewards.1.0.0"
DEFAULT_TIERS = [{"name": "Silver", "name_hi": "सिल्वर", "min_spend_90d_paise": 0, "multiplier": 1.0},
                 {"name": "Gold", "name_hi": "गोल्ड", "min_spend_90d_paise": 200_000, "multiplier": 1.25},
                 {"name": "Platinum", "name_hi": "प्लैटिनम", "min_spend_90d_paise": 500_000, "multiplier": 1.5}]
DEFAULT_MILESTONES = [{"spend_paise": 500_000, "bonus_points": 100}, {"spend_paise": 1_000_000, "bonus_points": 250}]
AUDIENCES = ("NEW", "REGULAR", "INACTIVE", "HIGH_VALUE", "ALL")
REWARD_TYPES = ("BONUS_POINTS", "PERCENT_OFF", "FLAT_OFF", "FREE_ITEM")
INACTIVE_GAP_DAYS = 45


class RewardError(ValueError):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.status = code, status


def program(db: Session, merchant_id: str) -> LoyaltyProgram:
    p = db.get(LoyaltyProgram, merchant_id)
    if p is None:
        try:
            p = LoyaltyProgram(merchant_id=merchant_id, enabled=True, tiers=DEFAULT_TIERS, milestones=DEFAULT_MILESTONES)
            db.add(p)
            db.flush()
        except IntegrityError:
            db.rollback()
            p = db.get(LoyaltyProgram, merchant_id)
    return p


def program_out(p: LoyaltyProgram) -> dict:
    return {"enabled": p.enabled, "points_per_100_rupees": p.points_per_100_rupees,
            "point_value_paise": p.point_value_paise, "min_redeem_points": p.min_redeem_points,
            "expiry_days": p.expiry_days, "repeat_every_n": p.repeat_every_n, "repeat_bonus_points": p.repeat_bonus_points,
            "milestones": p.milestones or [], "tiers": p.tiers or [],
            "plain": f"{p.points_per_100_rupees} point for every ₹100 spent; {100} points = ₹{p.point_value_paise * 100 / 100:.0f}. "
                     f"Points expire after {p.expiry_days} days.",
            "plain_hi": f"हर ₹100 पर {p.points_per_100_rupees} पॉइंट; 100 पॉइंट = ₹{p.point_value_paise * 100 / 100:.0f}। "
                        f"पॉइंट {p.expiry_days} दिन बाद ख़त्म हो जाते हैं।"}


def _tier(tiers: list[dict], spend_90d: int) -> dict:
    best = tiers[0] if tiers else {"name": "Member", "name_hi": "सदस्य", "multiplier": 1.0, "min_spend_90d_paise": 0}
    for t in sorted(tiers, key=lambda t: t["min_spend_90d_paise"]):
        if spend_90d >= t["min_spend_90d_paise"]:
            best = t
    return best


def _add(db: Session, rows: list[dict]) -> int:
    """Insert ledger rows, skipping any whose (merchant, type, source_ref) already exists."""
    if not rows:
        return 0
    mid = rows[0]["merchant_id"]
    types = {r["entry_type"] for r in rows}
    existing = set(db.execute(select(LoyaltyLedger.entry_type, LoyaltyLedger.source_ref).where(
        LoyaltyLedger.merchant_id == mid, LoyaltyLedger.entry_type.in_(types))).all())
    new = [r for r in rows if (r["entry_type"], r["source_ref"]) not in existing]
    dedup = {}
    for r in new:
        dedup.setdefault((r["entry_type"], r["source_ref"]), r)
    for i in range(0, len(dedup), 2000):
        db.bulk_insert_mappings(LoyaltyLedger, list(dedup.values())[i:i + 2000])
    db.flush()
    return len(dedup)


def sync(db: Session, merchant_id: str, now: datetime | None = None) -> dict:
    """Bring the ledger up to date with verified payments: earn, bonuses, refund reversals and expiry.

    Safe under concurrency: if a parallel request wrote the same entries first, the unique constraint rejects the
    duplicates, this pass is rolled back and the ledger written by the other request stands."""
    try:
        return _sync(db, merchant_id, now)
    except IntegrityError:
        db.rollback()
        return {"enabled": True, "added": 0, "note": "A parallel update already brought points up to date."}


def _sync(db: Session, merchant_id: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    p = program(db, merchant_id)
    if not p.enabled:
        return {"enabled": False, "added": 0}
    tiers = p.tiers or DEFAULT_TIERS
    offers = list(db.scalars(select(RewardOffer).where(RewardOffer.merchant_id == merchant_id,
                                                        RewardOffer.status == "ACTIVE",
                                                        RewardOffer.reward_type == "BONUS_POINTS",
                                                        RewardOffer.points_cost == 0)))
    txs = list(db.scalars(select(PaymentTransaction).where(
        PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.verified_status == "SUCCESS",
        PaymentTransaction.is_qualifying.is_(True), PaymentTransaction.customer_key.is_not(None),
        PaymentTransaction.txn_at.is_not(None), PaymentTransaction.txn_at <= now)
        .order_by(PaymentTransaction.customer_key, PaymentTransaction.txn_at, PaymentTransaction.id)))
    earned_by_tx = {tid: pts for tid, pts in db.execute(select(LoyaltyLedger.payment_transaction_id, LoyaltyLedger.points)
                    .where(LoyaltyLedger.merchant_id == merchant_id, LoyaltyLedger.entry_type == "EARN"))}
    rows: list[dict] = []
    expiry = timedelta(days=p.expiry_days)
    by_cust: dict[str, list[PaymentTransaction]] = defaultdict(list)
    for t in txs:
        by_cust[t.customer_key].append(t)
    for cust, items in by_cust.items():
        window: deque = deque()
        spend_90 = 0
        cumulative = 0
        last_at = None
        for n, t in enumerate(items, start=1):
            while window and window[0][0] < t.txn_at - timedelta(days=90):
                spend_90 -= window.popleft()[1]
            tier = _tier(tiers, spend_90)
            net = max(0, t.amount_paise)                 # earn on the paid amount; refunds are reversed separately
            base = (net // 10_000) * p.points_per_100_rupees
            pts = int(round(base * float(tier.get("multiplier", 1.0))))
            if t.id not in earned_by_tx and pts > 0:
                rows.append(dict(merchant_id=merchant_id, customer_key=cust, entry_type="EARN", points=pts,
                                 source_ref=f"TXN:{t.id}", payment_transaction_id=t.id,
                                 reason=f"Purchase ({tier['name']} ×{tier.get('multiplier', 1.0)})",
                                 earned_at=t.txn_at, expires_at=t.txn_at + expiry))
                earned_by_tx[t.id] = pts
            if p.repeat_every_n and n % p.repeat_every_n == 0 and p.repeat_bonus_points:
                rows.append(dict(merchant_id=merchant_id, customer_key=cust, entry_type="BONUS",
                                 points=p.repeat_bonus_points, source_ref=f"REPEAT:{cust}:{n}", payment_transaction_id=t.id,
                                 reason=f"Repeat purchase bonus (purchase #{n})", earned_at=t.txn_at, expires_at=t.txn_at + expiry))
            before = cumulative
            cumulative += net
            for ms in (p.milestones or []):
                if before < ms["spend_paise"] <= cumulative:
                    rows.append(dict(merchant_id=merchant_id, customer_key=cust, entry_type="BONUS",
                                     points=int(ms["bonus_points"]), source_ref=f"MILESTONE:{cust}:{ms['spend_paise']}",
                                     payment_transaction_id=t.id, reason=f"Spending milestone ₹{ms['spend_paise'] // 100:,}",
                                     earned_at=t.txn_at, expires_at=t.txn_at + expiry))
            for o in offers:
                hit = ((o.audience == "NEW" and n == 1)
                       or (o.audience == "INACTIVE" and last_at is not None and (t.txn_at - last_at).days >= INACTIVE_GAP_DAYS)
                       or (o.audience == "REGULAR" and len(window) >= 3)
                       or (o.audience == "HIGH_VALUE" and tier is tiers[-1] and len(tiers) > 1)
                       or o.audience == "ALL")
                if hit and o.activated_at is not None and o.activated_at <= t.txn_at:
                    k = sum(1 for r in rows if r["source_ref"].startswith(f"OFFER:{o.id}:{cust}:"))
                    if k < o.max_per_customer:
                        rows.append(dict(merchant_id=merchant_id, customer_key=cust, entry_type="BONUS", points=int(o.value),
                                         source_ref=f"OFFER:{o.id}:{cust}:{k + 1}", payment_transaction_id=t.id,
                                         offer_id=o.id, reason=f"Offer: {o.name}", earned_at=t.txn_at,
                                         expires_at=t.txn_at + expiry))
            window.append((t.txn_at, net))
            spend_90 += net
            last_at = t.txn_at
    added = _add(db, rows)

    # Refund / reversal: take back points in proportion to the refunded share (delta only, idempotent).
    rev_rows = []
    reversed_by_tx = defaultdict(int)
    for tid, pts in db.execute(select(LoyaltyLedger.payment_transaction_id, LoyaltyLedger.points).where(
            LoyaltyLedger.merchant_id == merchant_id, LoyaltyLedger.entry_type == "REVERSE")):
        reversed_by_tx[tid] += -pts
    for t in txs:
        refunded = t.refunded_paise + t.reversed_paise
        if refunded <= 0 or t.id not in earned_by_tx:
            continue
        target = round(earned_by_tx[t.id] * min(1.0, refunded / t.amount_paise)) if t.amount_paise else 0
        delta = target - reversed_by_tx.get(t.id, 0)
        if delta > 0:
            rev_rows.append(dict(merchant_id=merchant_id, customer_key=t.customer_key, entry_type="REVERSE",
                                 points=-delta, source_ref=f"REFUND:{t.id}:{refunded}", payment_transaction_id=t.id,
                                 reason="Refund or reversal of a rewarded purchase", earned_at=now, expires_at=None))
    reversed_n = _add(db, rev_rows)

    # Expiry (first-in, first-out): points earned before the cut-off that were not used are expired once.
    cutoff = now - expiry
    exp_rows = []
    agg = defaultdict(lambda: {"old": 0, "used": 0, "expired": 0})
    for cust, et, pts, at in db.execute(select(LoyaltyLedger.customer_key, LoyaltyLedger.entry_type, LoyaltyLedger.points,
                                               LoyaltyLedger.earned_at).where(LoyaltyLedger.merchant_id == merchant_id)):
        a = agg[cust]
        if et in ("EARN", "BONUS") and at < cutoff:
            a["old"] += pts
        elif et in ("REDEEM", "REVERSE"):
            a["used"] += -pts
        elif et == "EXPIRE":
            a["expired"] += -pts
    for cust, a in agg.items():
        due = a["old"] - a["used"] - a["expired"]
        if due > 0:
            exp_rows.append(dict(merchant_id=merchant_id, customer_key=cust, entry_type="EXPIRE", points=-due,
                                 source_ref=f"EXPIRE:{cust}:{cutoff.date().isoformat()}", payment_transaction_id=None,
                                 reason=f"Points older than {p.expiry_days} days", earned_at=now, expires_at=None))
    expired_n = _add(db, exp_rows)
    return {"enabled": True, "added": added, "reversals": reversed_n, "expiries": expired_n, "engine": ENGINE_VERSION}


def balances(db: Session, merchant_id: str) -> dict[str, dict]:
    out: dict[str, dict] = defaultdict(lambda: {"balance": 0, "earned": 0, "redeemed": 0, "expired": 0, "reversed": 0})
    for cust, et, pts in db.execute(select(LoyaltyLedger.customer_key, LoyaltyLedger.entry_type, func.sum(LoyaltyLedger.points))
                                    .where(LoyaltyLedger.merchant_id == merchant_id)
                                    .group_by(LoyaltyLedger.customer_key, LoyaltyLedger.entry_type)):
        b = out[cust]
        b["balance"] += pts
        key = {"EARN": "earned", "BONUS": "earned", "REDEEM": "redeemed", "EXPIRE": "expired", "REVERSE": "reversed"}[et]
        b[key] += abs(pts)
    return out


def _spend_90(db: Session, merchant_id: str, customer_key: str, now: datetime) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(PaymentTransaction.amount_paise), 0)).where(
        PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.customer_key == customer_key,
        PaymentTransaction.verified_status == "SUCCESS", PaymentTransaction.is_qualifying.is_(True),
        PaymentTransaction.txn_at >= now - timedelta(days=90), PaymentTransaction.txn_at <= now)) or 0)


def customer_profile(db: Session, merchant_id: str, customer_key: str, now: datetime) -> dict:
    if db.get(Customer, (merchant_id, customer_key)) is None:
        raise RewardError("UNKNOWN_CUSTOMER", "Customer not found", 404)
    p = program(db, merchant_id)
    b = balances(db, merchant_id).get(customer_key, {"balance": 0, "earned": 0, "redeemed": 0, "expired": 0, "reversed": 0})
    tier = _tier(p.tiers or DEFAULT_TIERS, _spend_90(db, merchant_id, customer_key, now))
    hist = [{"type": r.entry_type, "points": r.points, "reason": r.reason, "at": r.earned_at.isoformat()}
            for r in db.scalars(select(LoyaltyLedger).where(LoyaltyLedger.merchant_id == merchant_id,
                                                            LoyaltyLedger.customer_key == customer_key)
                                .order_by(LoyaltyLedger.earned_at.desc(), LoyaltyLedger.id.desc()).limit(20))]
    offers = [offer_out(o) for o in db.scalars(select(RewardOffer).where(RewardOffer.merchant_id == merchant_id,
              RewardOffer.status == "ACTIVE", RewardOffer.points_cost > 0, RewardOffer.points_cost <= b["balance"]))]
    return {"customer_key": customer_key, **b, "tier": tier, "value_paise": b["balance"] * p.point_value_paise,
            "history": hist, "can_redeem": offers, "min_redeem_points": p.min_redeem_points}


def offer_out(o: RewardOffer) -> dict:
    return {"id": o.id, "name": o.name, "audience": o.audience, "reward_type": o.reward_type, "value": o.value,
            "points_cost": o.points_cost, "max_per_customer": o.max_per_customer, "status": o.status,
            "source": o.source, "created_at": o.created_at.isoformat()}


def create_offer(db: Session, merchant_id: str, data: dict, actor: str, source: str = "MERCHANT") -> RewardOffer:
    if data.get("audience") not in AUDIENCES or data.get("reward_type") not in REWARD_TYPES:
        raise RewardError("INVALID_OFFER", "Unknown audience or reward type")
    value = int(data.get("value") or 0)
    if data["reward_type"] == "PERCENT_OFF" and not 0 < value <= 50:
        raise RewardError("INVALID_OFFER", "Percent off must be between 1 and 50")
    if data["reward_type"] == "BONUS_POINTS" and not 0 < value <= 5000:
        raise RewardError("INVALID_OFFER", "Bonus points must be between 1 and 5,000")
    o = RewardOffer(merchant_id=merchant_id, name=str(data.get("name") or "Reward")[:120], audience=data["audience"],
                    reward_type=data["reward_type"], value=value, points_cost=max(0, int(data.get("points_cost") or 0)),
                    max_per_customer=max(1, min(10, int(data.get("max_per_customer") or 1))), status="DRAFT",
                    source=source, created_by=actor)
    db.add(o)
    db.flush()
    db.add(AuditLog(merchant_id=merchant_id, actor=actor, action="REWARD_OFFER_DRAFTED", entity_type="reward_offer",
                    entity_id=str(o.id), detail={"source": source, "audience": o.audience, "type": o.reward_type}))
    return o


def set_offer_status(db: Session, merchant_id: str, offer_id: int, status: str, actor: str) -> RewardOffer:
    o = db.get(RewardOffer, offer_id)
    if o is None or o.merchant_id != merchant_id:
        raise RewardError("NOT_FOUND", "Offer not found", 404)
    allowed = {"DRAFT": {"ACTIVE", "ENDED"}, "ACTIVE": {"PAUSED", "ENDED"}, "PAUSED": {"ACTIVE", "ENDED"}, "ENDED": set()}
    if status not in allowed[o.status]:
        raise RewardError("INVALID_TRANSITION", f"Cannot change an offer from {o.status} to {status}", 409)
    o.status = status
    if status == "ACTIVE":
        o.approved_by = actor
        o.activated_at = o.activated_at or utcnow()
    db.add(AuditLog(merchant_id=merchant_id, actor=actor, action=f"REWARD_OFFER_{status}", entity_type="reward_offer",
                    entity_id=str(o.id)))
    return o


def redeem(db: Session, merchant_id: str, customer_key: str, points: int, idempotency_key: str, actor: str,
           offer_id: int | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    p = program(db, merchant_id)
    if not p.enabled:
        raise RewardError("PROGRAM_OFF", "Loyalty programme is turned off")
    if db.get(Customer, (merchant_id, customer_key)) is None:
        raise RewardError("UNKNOWN_CUSTOMER", "Customer not found", 404)
    ref = f"REDEEM:{idempotency_key}"
    prior = db.scalar(select(LoyaltyLedger).where(LoyaltyLedger.merchant_id == merchant_id,
                                                  LoyaltyLedger.entry_type == "REDEEM", LoyaltyLedger.source_ref == ref))
    if prior is not None:
        if prior.customer_key != customer_key or -prior.points != points:
            raise RewardError("IDEMPOTENCY_CONFLICT", "This request id was already used for a different redemption", 409)
        return {"status": "ALREADY_PROCESSED", "ledger_id": prior.id, "points": -prior.points}
    offer = None
    if offer_id is not None:
        offer = db.get(RewardOffer, offer_id)
        if offer is None or offer.merchant_id != merchant_id or offer.status != "ACTIVE":
            raise RewardError("OFFER_NOT_ACTIVE", "That reward is not active")
        points = offer.points_cost
        used = db.scalar(select(func.count()).select_from(LoyaltyLedger).where(
            LoyaltyLedger.merchant_id == merchant_id, LoyaltyLedger.customer_key == customer_key,
            LoyaltyLedger.offer_id == offer.id, LoyaltyLedger.entry_type == "REDEEM")) or 0
        if used >= offer.max_per_customer:
            raise RewardError("OFFER_LIMIT", "This customer has already used this reward the maximum number of times")
    if points < p.min_redeem_points:
        raise RewardError("BELOW_MINIMUM", f"Minimum redemption is {p.min_redeem_points} points")
    sync(db, merchant_id, now)
    bal = balances(db, merchant_id).get(customer_key, {"balance": 0})["balance"]
    if points > bal:
        raise RewardError("INSUFFICIENT_POINTS", f"Customer has {bal} points")
    paid = db.scalar(select(func.coalesce(func.sum(PaymentTransaction.amount_paise), 0)).where(
        PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.customer_key == customer_key,
        PaymentTransaction.verified_status == "SUCCESS", PaymentTransaction.txn_at >= now - timedelta(days=90))) or 0
    refunded = db.scalar(select(func.coalesce(func.sum(PaymentTransaction.refunded_paise + PaymentTransaction.reversed_paise), 0)).where(
        PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.customer_key == customer_key,
        PaymentTransaction.verified_status == "SUCCESS", PaymentTransaction.txn_at >= now - timedelta(days=90))) or 0
    if paid and refunded / paid > 0.5:
        raise RewardError("REVIEW_REQUIRED", "More than half of this customer's recent payments were refunded; review before redeeming", 409)
    row = LoyaltyLedger(merchant_id=merchant_id, customer_key=customer_key, entry_type="REDEEM", points=-points,
                        source_ref=ref, offer_id=offer.id if offer else None,
                        reason=f"Redeemed: {offer.name}" if offer else "Points redeemed", earned_at=now)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise RewardError("IDEMPOTENCY_CONFLICT", "Duplicate redemption request", 409) from None
    db.add(AuditLog(merchant_id=merchant_id, actor=actor, action="POINTS_REDEEMED", entity_type="loyalty_ledger",
                    entity_id=str(row.id), detail={"customer_key": customer_key, "points": points,
                                                   "offer_id": offer.id if offer else None}))
    return {"status": "REDEEMED", "ledger_id": row.id, "points": points, "balance_after": bal - points,
            "value_paise": points * p.point_value_paise}


def analytics(db: Session, merchant_id: str, now: datetime) -> dict:
    p = program(db, merchant_id)
    b = balances(db, merchant_id)
    issued = sum(v["earned"] for v in b.values())
    redeemed = sum(v["redeemed"] for v in b.values())
    expired = sum(v["expired"] for v in b.values())
    reversed_ = sum(v["reversed"] for v in b.values())
    outstanding = sum(max(0, v["balance"]) for v in b.values())
    active = db.scalar(select(func.count(func.distinct(LoyaltyLedger.customer_key))).where(
        LoyaltyLedger.merchant_id == merchant_id, LoyaltyLedger.entry_type.in_(("EARN", "BONUS")),
        LoyaltyLedger.earned_at >= now - timedelta(days=90))) or 0
    redeemers = {c for c, v in b.items() if v["redeemed"] > 0}
    tiers = defaultdict(int)
    spend = defaultdict(int)
    for cust, amt in db.execute(select(PaymentTransaction.customer_key, func.sum(PaymentTransaction.amount_paise)).where(
            PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.verified_status == "SUCCESS",
            PaymentTransaction.is_qualifying.is_(True), PaymentTransaction.customer_key.is_not(None),
            PaymentTransaction.txn_at >= now - timedelta(days=90), PaymentTransaction.txn_at <= now)
            .group_by(PaymentTransaction.customer_key)):
        spend[cust] = int(amt)
    for cust in b:
        tiers[_tier(p.tiers or DEFAULT_TIERS, spend.get(cust, 0))["name"]] += 1
    by_offer = []
    for o in db.scalars(select(RewardOffer).where(RewardOffer.merchant_id == merchant_id)):
        n, custs = db.execute(select(func.count(), func.count(func.distinct(LoyaltyLedger.customer_key))).where(
            LoyaltyLedger.merchant_id == merchant_id, LoyaltyLedger.offer_id == o.id)).one()
        by_offer.append({**offer_out(o), "times_used": int(n), "customers": int(custs)})
    return {"engine": ENGINE_VERSION, "program": program_out(p), "members": len(b), "active_members_90d": int(active),
            "points_issued": issued, "points_redeemed": redeemed, "points_expired": expired, "points_reversed": reversed_,
            "points_outstanding": outstanding, "liability_paise": outstanding * p.point_value_paise,
            "redemption_rate": round(redeemed / issued, 4) if issued else None,
            "redeemers": len(redeemers), "tiers": dict(tiers), "offers": by_offer,
            "effectiveness_note": "Redemption counts show use, not extra sales. Whether rewards CAUSE more visits needs a "
                                  "measured test with a comparison group (Campaigns → campaign readiness check).",
            "liability_note": "Reward liability = unused, unexpired points × point value. It is money you may owe as discounts."}


def suggestions(clv_groups: list[dict], segment_counts: dict) -> list[dict]:
    """Behaviour-based incentive drafts (Smart Merchant Loyalty Engine). Merchant reviews before anything goes live."""
    out = [
        {"audience": "NEW", "reward_type": "BONUS_POINTS", "value": 50, "points_cost": 0,
         "name": "Welcome bonus: 50 points on the first purchase", "name_hi": "स्वागत बोनस: पहली ख़रीद पर 50 पॉइंट",
         "why": "Turns a first visit into a reason to come back.", "customers": segment_counts.get("NO_PURCHASE_HISTORY", {}).get("eligible", 0)},
        {"audience": "REGULAR", "reward_type": "BONUS_POINTS", "value": 20, "points_cost": 0,
         "name": "Thank-you points for regulars (no discount)", "name_hi": "नियमित ग्राहकों के लिए धन्यवाद पॉइंट (बिना छूट)",
         "why": "Regulars already buy; reward loyalty without cutting your price.", "customers": segment_counts.get("REGULAR", {}).get("eligible", 0)},
        {"audience": "INACTIVE", "reward_type": "BONUS_POINTS", "value": 100, "points_cost": 0,
         "name": "Come-back bonus: 100 points on return", "name_hi": "वापसी बोनस: लौटने पर 100 पॉइंट",
         "why": "A smaller cost than a discount for customers who stopped visiting.", "customers": segment_counts.get("LAPSED", {}).get("eligible", 0)},
    ]
    hv = next((g for g in clv_groups if g["key"] == "HIGH_VALUE"), None)
    out.append({"audience": "HIGH_VALUE", "reward_type": "FREE_ITEM", "value": 1, "points_cost": 300,
                "name": "Premium reward: free item for 300 points", "name_hi": "प्रीमियम रिवॉर्ड: 300 पॉइंट पर मुफ़्त आइटम",
                "why": "Recognise your most valuable customers.", "customers": hv["customers"] if hv else 0})
    return out
