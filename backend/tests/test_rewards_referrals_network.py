"""Unified rewards engine, merchant referrals and the partner network: idempotency, fraud rules, consent, isolation."""
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.database import session_scope, utcnow
from app.demo import scenarios as sc
from app.growth import accounts, loyalty
from app.main import create_app
from app.models import LoyaltyLedger, MerchantReferral, PaymentTransaction

P1 = Path(__file__).resolve().parents[2] / "PULSE-P1-DATA-ENGINEERING"


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Registration/login and assistant limiters are process-wide; reset them so test order never matters."""
    from app.services import auth as _auth
    for lim in (_auth.login_limiter, _auth.copilot_limiter, _auth.voice_limiter):
        lim.hits.clear()
    yield


@pytest.fixture(scope="module")
def demo():
    app = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, demo_enabled=True), create_tables=True)
    with session_scope(app.state.ctx.session_factory) as db:
        for k in ("S1", "S7"):
            sc.build(db, app.state.ctx.settings, sc.SPEC_BY_KEY[k], run_to_completion=True)
    c = TestClient(app)
    tok = {k: {"Authorization": "Bearer " + c.post("/api/v1/demo/session", json={"scenario": k}).json()["session_token"]}
           for k in ("S1", "S7")}
    return app, c, tok


def _ledger_count(app, mid):
    with session_scope(app.state.ctx.session_factory) as db:
        return db.scalar(select(func.count()).select_from(LoyaltyLedger).where(LoyaltyLedger.merchant_id == mid))


def test_points_only_from_verified_purchases_and_sync_is_idempotent(demo):
    app, c, h = demo
    first = c.get("/api/v1/loyalty", headers=h["S7"]).json()
    n = _ledger_count(app, "DEMO_S7")
    assert first["points_issued"] > 0 and n > 0
    second = c.get("/api/v1/loyalty", headers=h["S7"]).json()
    assert _ledger_count(app, "DEMO_S7") == n and second["sync"]["added"] == 0
    with session_scope(app.state.ctx.session_factory) as db:
        earned_tx = set(db.scalars(select(LoyaltyLedger.payment_transaction_id).where(
            LoyaltyLedger.merchant_id == "DEMO_S7", LoyaltyLedger.entry_type == "EARN")))
        statuses = set(db.scalars(select(PaymentTransaction.verified_status).where(PaymentTransaction.id.in_(earned_tx))))
        assert statuses == {"SUCCESS"}                        # failed / pending payments never earn points
    assert first["liability_paise"] == first["points_outstanding"] * first["program"]["point_value_paise"]


def test_redemption_is_idempotent_and_checks_balance(demo):
    app, c, h = demo
    top = c.get("/api/v1/loyalty", headers=h["S1"]).json()["top_members"][0]
    key = top["customer_key"]
    body = {"customer_key": key, "points": 100, "idempotency_key": "redeem-test-0001"}
    a = c.post("/api/v1/loyalty/redeem", json=body, headers=h["S1"])
    assert a.status_code == 200, a.text and a.json()["status"] == "REDEEMED"
    b = c.post("/api/v1/loyalty/redeem", json=body, headers=h["S1"]).json()
    assert b["status"] == "ALREADY_PROCESSED"                 # repeated redemption is processed once
    conflict = c.post("/api/v1/loyalty/redeem", json={**body, "points": 150}, headers=h["S1"])
    assert conflict.status_code == 409
    too_much = c.post("/api/v1/loyalty/redeem", json={"customer_key": key, "points": 10_000_000 // 10,
                                                      "idempotency_key": "redeem-test-0002"}, headers=h["S1"])
    assert too_much.status_code == 422 and too_much.json()["detail"]["code"] == "INSUFFICIENT_POINTS"
    small = c.post("/api/v1/loyalty/redeem", json={"customer_key": key, "points": 5, "idempotency_key": "redeem-test-0003"},
                   headers=h["S1"])
    assert small.json()["detail"]["code"] == "BELOW_MINIMUM"
    prof = c.get(f"/api/v1/loyalty/customers/{key}", headers=h["S1"]).json()
    assert prof["redeemed"] >= 100 and prof["balance"] == top["balance"] - 100


def test_refund_reverses_points_once(demo):
    app, c, h = demo
    with session_scope(app.state.ctx.session_factory) as db:
        tx = db.scalar(select(PaymentTransaction).join(LoyaltyLedger, LoyaltyLedger.payment_transaction_id == PaymentTransaction.id)
                       .where(PaymentTransaction.merchant_id == "DEMO_S7", LoyaltyLedger.entry_type == "EARN").limit(1))
        earned = db.scalar(select(LoyaltyLedger.points).where(LoyaltyLedger.payment_transaction_id == tx.id,
                                                             LoyaltyLedger.entry_type == "EARN"))
        tx.refunded_paise = tx.amount_paise                 # full refund
        tid = tx.id
    for _ in range(2):
        with session_scope(app.state.ctx.session_factory) as db:
            loyalty.sync(db, "DEMO_S7", utcnow())
    with session_scope(app.state.ctx.session_factory) as db:
        rev = list(db.scalars(select(LoyaltyLedger.points).where(LoyaltyLedger.payment_transaction_id == tid,
                                                                LoyaltyLedger.entry_type == "REVERSE")))
        assert sum(rev) == -earned and len(rev) == 1


def test_points_expire_once_fifo(demo):
    app, _, _ = demo
    future = utcnow() + timedelta(days=400)
    with session_scope(app.state.ctx.session_factory) as db:
        loyalty.sync(db, "DEMO_S7", future)
        loyalty.sync(db, "DEMO_S7", future)
        b = loyalty.balances(db, "DEMO_S7")
        assert all(v["balance"] >= 0 for v in b.values())
        assert sum(v["expired"] for v in b.values()) > 0
        assert sum(max(0, v["balance"]) for v in b.values()) == 0     # everything older than the expiry is gone


def test_reward_offers_start_as_drafts_and_need_owner_activation(demo):
    app, c, h = demo
    o = c.post("/api/v1/loyalty/offers", headers=h["S1"], json={"name": "Come back bonus", "audience": "INACTIVE",
               "reward_type": "BONUS_POINTS", "value": 100}).json()
    assert o["status"] == "DRAFT"
    bad = c.post("/api/v1/loyalty/offers", headers=h["S1"], json={"name": "Too much", "audience": "ALL",
                 "reward_type": "PERCENT_OFF", "value": 90})
    assert bad.status_code == 422
    act = c.post(f"/api/v1/loyalty/offers/{o['id']}/status", json={"status": "ACTIVE"}, headers=h["S1"]).json()
    assert act["status"] == "ACTIVE"
    # Another merchant cannot touch it.
    assert c.post(f"/api/v1/loyalty/offers/{o['id']}/status", json={"status": "PAUSED"}, headers=h["S7"]).status_code == 404
    # Copilot drafts are drafts too.
    d = c.post("/api/v1/copilot/reward-drafts", headers=h["S1"], json={"audience": "NEW", "value": 50, "name": "Welcome"}).json()
    assert d["status"] == "DRAFT" and d["source"] == "COPILOT_DRAFT"


def test_loyalty_customer_profile_is_tenant_scoped(demo):
    _, c, h = demo
    key = c.get("/api/v1/loyalty", headers=h["S1"]).json()["top_members"][0]["customer_key"]
    assert c.get(f"/api/v1/loyalty/customers/{key}", headers=h["S1"]).status_code == 200
    other = c.get(f"/api/v1/loyalty/customers/{key}", headers=h["S7"])
    assert other.status_code == 404 or other.json().get("earned", 0) == 0


def _register(c, email, code=None, name="Shop"):
    body = {"business_name": name, "email": email, "password": "long password 1"}
    if code:
        body["referral_code"] = code
    r = c.post("/api/v1/auth/register", json=body)
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["session_token"]}, r.json()["merchant_id"]


def test_referral_rewards_only_after_verified_qualifying_onboarding(demo):
    app, c, _ = demo
    ha, mid_a = _register(c, "referrer@alpha.in", name="Alpha")
    code = c.get("/api/v1/referrals", headers=ha).json()["code"]
    assert code.startswith("PL") and "ref=" + code in c.get("/api/v1/referrals", headers=ha).json()["link"]
    _, mid_b = _register(c, "new@beta.in", code=code, name="Beta")
    out = c.get("/api/v1/referrals", headers=ha).json()
    assert out["items"][0]["status"] == "SIGNED_UP" and out["analytics"]["invited"] == 1
    rid = out["items"][0]["id"]
    assert c.post(f"/api/v1/referrals/{rid}/approve", headers=ha).status_code == 409   # not qualified yet
    # Synthetic / test payments never qualify a referral.
    with session_scope(app.state.ctx.session_factory) as db:
        for i in range(12):
            db.add(PaymentTransaction(merchant_id=mid_b, provider="TEST", provider_txn_id=f"T{i}", amount_paise=10000,
                                      verified_status="SUCCESS", txn_at=utcnow(), is_synthetic=True, is_qualifying=True))
    assert c.get("/api/v1/referrals", headers=ha).json()["items"][0]["status"] == "SIGNED_UP"
    with session_scope(app.state.ctx.session_factory) as db:
        for i in range(12):
            db.add(PaymentTransaction(merchant_id=mid_b, provider="PAYTM", provider_txn_id=f"R{i}", amount_paise=10000,
                                      verified_status="SUCCESS", txn_at=utcnow(), is_qualifying=True))
    q = c.get("/api/v1/referrals", headers=ha).json()
    assert q["items"][0]["status"] == "QUALIFIED" and q["analytics"]["rewards_pending_paise"] == accounts.REFERRAL_REWARD_PAISE
    ok = c.post(f"/api/v1/referrals/{rid}/approve", headers=ha).json()
    assert ok["items"][0]["status"] == "REWARD_APPROVED" and ok["analytics"]["rewards_earned_paise"] == accounts.REFERRAL_REWARD_PAISE


def test_self_referral_and_duplicate_referred_are_blocked(demo):
    app, c, _ = demo
    ha, mid_a = _register(c, "solo@gamma.in", name="Gamma")
    code = c.get("/api/v1/referrals", headers=ha).json()["code"]
    with session_scope(app.state.ctx.session_factory) as db:
        from app.models import Merchant
        ref = accounts.record_signup(db, code, db.get(Merchant, mid_a), "solo@gamma.in", "1.2.3.4")
        assert ref.status == "REJECTED" and ref.reject_reason == "SELF_REFERRAL"
    with session_scope(app.state.ctx.session_factory) as db:
        n = db.scalar(select(func.count()).select_from(MerchantReferral).where(MerchantReferral.referred_merchant_id == mid_a))
        assert n == 1                                   # the referred merchant can be recorded at most once
    # Unknown codes are ignored rather than failing sign-up.
    _register(c, "x@delta.in", code="ZZZZZZZZ")


def test_partner_network_requires_opt_in_and_hides_demo_partners_from_real_shops(demo):
    _, c, h = demo
    n = c.get("/api/v1/network", headers=h["S1"]).json()
    assert n["partners"] and all(p["is_synthetic"] for p in n["partners"])
    pid = n["partners"][0]["id"]
    blocked = c.post("/api/v1/network/partnerships", headers=h["S1"], json={"partner_profile_id": pid, "offer_text": "10% off for each other's customers"})
    assert blocked.status_code == 409                    # must opt in first
    c.put("/api/v1/network/profile", headers=h["S1"], json={"opted_in": True, "city": "Mumbai", "area": "Andheri West"})
    x = c.post("/api/v1/network/partnerships", headers=h["S1"], json={"partner_profile_id": pid, "offer_text": "Show this code for a free chai"}).json()
    assert x["status"] == "ACCEPTED" and x["is_simulated"] is True and x["code"].startswith("PX")
    assert "customers" in c.get("/api/v1/network", headers=h["S1"]).json()["privacy"]
    hr, _ = _register(c, "real@network.in", name="Real Net Shop")
    c.post("/api/v1/subscription/change", json={"plan": "GROWTH"}, headers=hr)
    assert c.get("/api/v1/network", headers=hr).json()["partners"] == []


def test_repeat_signups_from_one_source_are_rejected(demo):
    app, c, _ = demo
    ha, mid_a = _register(c, "hub@eta.in", name="Eta")
    code = c.get("/api/v1/referrals", headers=ha).json()["code"]
    from app.models import Merchant
    results = []
    with session_scope(app.state.ctx.session_factory) as db:
        for i in range(4):
            m = Merchant(merchant_id=f"FP_TEST_{i}", name=f"Fp {i}")
            db.add(m)
            db.flush()
            results.append(accounts.record_signup(db, code, m, f"owner{i}@samedomain.in", "10.0.0.9"))
    assert [r.status for r in results[:3]] == ["SIGNED_UP"] * 3
    assert results[3].status == "REJECTED" and results[3].reject_reason == "TOO_MANY_SIGNUPS_FROM_SAME_SOURCE"


def test_redemption_needs_review_when_most_recent_payments_were_refunded(demo):
    app, c, h = demo
    top = c.get("/api/v1/loyalty", headers=h["S1"]).json()["top_members"][1]
    key = top["customer_key"]
    with session_scope(app.state.ctx.session_factory) as db:
        txs = list(db.scalars(select(PaymentTransaction).where(
            PaymentTransaction.merchant_id == "DEMO_S1", PaymentTransaction.customer_key == key,
            PaymentTransaction.verified_status == "SUCCESS")))
        # Refund ~60% of recent spend *after* points were earned (points are reversed, then review triggers).
        for t in txs:
            if t.txn_at >= utcnow() - timedelta(days=90):
                t.refunded_paise = int(t.amount_paise * 0.6)
    r = c.post("/api/v1/loyalty/redeem", json={"customer_key": key, "points": 100, "idempotency_key": "review-0001"},
               headers=h["S1"])
    assert top["balance"] >= 250                       # ≥100 points remain after the 60% proportional reversal
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REVIEW_REQUIRED"


def test_offer_redemption_respects_per_customer_limit(demo):
    app, c, h = demo
    top = c.get("/api/v1/loyalty", headers=h["S1"]).json()["top_members"][0]
    o = c.post("/api/v1/loyalty/offers", headers=h["S1"], json={"name": "One-time treat", "audience": "ALL",
               "reward_type": "FREE_ITEM", "value": 1, "points_cost": 100, "max_per_customer": 1}).json()
    c.post(f"/api/v1/loyalty/offers/{o['id']}/status", json={"status": "ACTIVE"}, headers=h["S1"])
    first = c.post("/api/v1/loyalty/redeem", headers=h["S1"], json={"customer_key": top["customer_key"], "points": 100,
                   "offer_id": o["id"], "idempotency_key": "limit-0001"})
    assert first.status_code == 200, first.text
    second = c.post("/api/v1/loyalty/redeem", headers=h["S1"], json={"customer_key": top["customer_key"], "points": 100,
                    "offer_id": o["id"], "idempotency_key": "limit-0002"})
    assert second.status_code == 422 and second.json()["detail"]["code"] == "OFFER_LIMIT"
