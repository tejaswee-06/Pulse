"""Growth layer: health score, leaks, warnings, what-if, budget, cannibalisation, operations, CLV, analytics,
subscriptions & entitlements, internal-access separation and tenant isolation (demo scenario shops)."""
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.database import session_scope, utcnow
from app.demo import scenarios as sc
from app.growth import planning
from app.growth.data import GrowthData
from app.main import create_app
from app.models import Merchant
from app.services import auth as auth_svc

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
        for k in ("S1", "S2", "S3", "S7"):
            sc.build(db, app.state.ctx.settings, sc.SPEC_BY_KEY[k], run_to_completion=True)
    c = TestClient(app)
    tok = {k: {"Authorization": "Bearer " + c.post("/api/v1/demo/session", json={"scenario": k}).json()["session_token"]}
           for k in ("S1", "S2", "S3", "S7")}
    return app, c, tok


def _real_shop(c, email):
    r = c.post("/api/v1/auth/register", json={"business_name": "Real Shop", "email": email, "password": "long password 1"})
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["session_token"]}, r.json()["merchant_id"]


def test_growth_score_is_explained_weighted_and_renormalised(demo):
    _, c, h = demo
    s = c.get("/api/v1/growth/score", headers=h["S1"]).json()
    assert 0 <= s["score"] <= 100 and s["version"].startswith("pulse.growth_score")
    avail = [p for p in s["parts"] if p["available"]]
    assert avail and all(p["detail"] and p["detail_hi"] for p in s["parts"])
    assert abs(sum(p["points"] for p in avail) - s["score"]) <= 1          # score = sum of shown points
    assert abs(s["coverage"] - sum(p["weight"] for p in avail)) < 0.011
    assert all(p["score"] is None and p["points"] is None for p in s["parts"] if not p["available"])
    assert s["reliability"]["level"] in ("LOW", "MEDIUM", "HIGH")


def test_new_shop_gets_no_invented_score(demo):
    _, c, _ = demo
    h, _ = _real_shop(c, "fresh@shop.in")
    s = c.get("/api/v1/growth/score", headers=h).json()
    assert s["score"] is None and s["band"] == "UNKNOWN"
    assert all(not p["available"] for p in s["parts"])


def test_profit_leaks_find_measured_campaign_loss_and_explain_revenue_vs_profit(demo):
    _, c, h = demo
    out = c.get("/api/v1/growth/leaks", headers=h["S2"]).json()
    loss = [x for x in out["items"] if x["id"].startswith("campaign_loss:")]
    assert loss and loss[0]["amount_paise"] > 0 and loss[0]["evidence"]["net_contribution_paise"] < 0
    assert "profit" in out["revenue_vs_profit"]["en"].lower() and out["revenue_vs_profit"]["hi"]
    clean = c.get("/api/v1/growth/leaks", headers=h["S1"]).json()
    assert not [x for x in clean["items"] if x["id"].startswith("campaign_loss:")]   # S1 campaign paid off


def test_early_warnings_flag_the_failed_campaign_and_link_an_action(demo):
    _, c, h = demo
    w = c.get("/api/v1/growth/warnings", headers=h["S3"]).json()
    codes = {i["code"] for i in w["items"]}
    assert "CAMPAIGN_EFFECTIVENESS" in codes and w["status"] in ("WATCH", "ALERT")
    assert all(i["action_to"].startswith("/app") for i in w["items"])


def test_whatif_math_is_consistent_and_labelled_as_estimate(demo):
    app, c, h = demo
    r = c.get("/api/v1/growth/simulate", params={"strategy": "WIN_BACK", "discount_percent": 10}, headers=h["S1"]).json()
    assert r["disclaimer"].startswith("Estimates") and r["assumptions"]
    sc_ = {s["case"]: s for s in r["scenarios"]}
    assert sc_["low"]["net_after_costs_paise"] <= sc_["likely"]["net_after_costs_paise"] <= sc_["high"]["net_after_costs_paise"]
    be = r["break_even"]
    if be and be["possible"]:
        # At the break-even extra conversion the net is ~0 (same formula).
        n_t, p0, aov, m = r["audience"]["treatment"], r["baseline"]["usual_conversion"], r["baseline"]["average_bill_paise"], r["baseline"]["margin_rate"]
        d = 0.10
        net = n_t * be["extra_conversion_pp"] / 100 * aov * (m - d) - n_t * p0 * aov * d - n_t * planning.DEFAULT_MSG - planning.DEFAULT_FIXED
        assert abs(net) < 200
    # S1 has a measured grade-A win-back, so the likely case uses it.
    assert r["lift_source"] == "MEASURED_PAST_CAMPAIGN" and r["measured_reference"]["grade"] in ("A", "B")


def test_simulator_refuses_to_estimate_without_data(demo):
    _, c, _ = demo
    h, _ = _real_shop(c, "empty-sim@shop.in")
    c.post("/api/v1/subscription/change", json={"plan": "GROWTH"}, headers=h)
    r = c.get("/api/v1/growth/simulate", params={"strategy": "WIN_BACK"}, headers=h).json()
    assert r["blocked"] and r["scenarios"] == []


def test_budget_never_exceeds_budget_and_skips_measured_failures(demo):
    _, c, h = demo
    for k in ("S1", "S3"):
        b = c.get("/api/v1/growth/budget", params={"budget_paise": 1_500_000}, headers=h[k]).json()
        assert sum(a["amount_paise"] for a in b["allocations"]) + b["keep_in_reserve_paise"] == 1_500_000
        assert b["sponsored"]["available"] is False
    s3 = c.get("/api/v1/growth/budget", headers=h["S3"]).json()
    loyalty = next(o for o in s3["options"] if o["strategy"] == "LOYALTY")
    assert not loyalty["eligible"]                      # the measured STOP for regulars is not funded


def test_cannibalisation_keeps_measured_evidence_apart_from_propensity(demo):
    _, c, h = demo
    out = c.get("/api/v1/growth/cannibalisation", headers=h["S3"]).json()
    m = out["measured"][0]
    assert m["no_offer_conversion"] >= 0.9 and m["share_of_buyers_who_would_buy_anyway"] > 0.9
    assert m["discount_on_would_buy_anyway_paise"] > 0
    assert "NOT" in out["how_to_read"]["likely"] and "comparison group" in out["how_to_read"]["measured"]


def test_demand_reorder_and_peak_hours(demo):
    _, c, h = demo
    d = c.get("/api/v1/growth/demand", headers=h["S1"]).json()
    assert d["inventory_known"] and all(i["reorder"] is not None for i in d["items"] if i["stock_units"] is not None)
    assert all(i["reorder"]["quantity"] >= 0 for i in d["items"] if i["reorder"])
    ph = c.get("/api/v1/growth/peak-hours", headers=h["S1"]).json()
    assert ph["status"] == "OK" and len(ph["grid_avg_per_week"]) == 7 and len(ph["grid_avg_per_week"][0]) == 24
    assert ph["busy"] and ph["recommendations"]


def test_margin_needs_expenses_and_keeps_collections_revenue_profit_apart(demo):
    _, c, h = demo
    m = c.get("/api/v1/growth/margin", headers=h["S1"]).json()
    keys = {l["key"]: l for l in m["lines"]}
    assert {"collections", "revenue", "gross_margin"} <= set(keys)
    assert keys["collections"]["paise"] != keys["revenue"]["paise"]
    assert m["operating_profit_paise"] is None and "OPERATING_EXPENSES" in m["missing"]
    r = c.put("/api/v1/growth/expenses", headers=h["S1"], json={"month": m["month"], "items": [
        {"category": "RENT", "amount_paise": 2_000_000}, {"category": "STAFF", "amount_paise": 1_500_000}]})
    assert r.status_code == 200, r.text
    after = r.json()
    gm = next(l for l in after["lines"] if l["key"] == "gross_margin")["paise"]
    camp = -next(l for l in after["lines"] if l["key"] == "campaign_costs")["paise"]
    assert after["operating_profit_paise"] == gm - camp - 3_500_000
    assert c.get("/api/v1/growth/margin", params={"month": "2026-13"}, headers=h["S1"]).status_code == 422


def test_clv_groups_and_limitations(demo):
    _, c, h = demo
    v = c.get("/api/v1/growth/clv", headers=h["S1"]).json()
    assert v["status"] == "OK" and {g["key"] for g in v["groups"]} == {"HIGH_VALUE", "POTENTIAL_LOYAL", "AT_RISK", "POTENTIAL_REPEAT"}
    assert any("R²" in x for x in v["limitations"]) and "not profit" in v["method"].lower()
    ex = v["groups"][0]["examples"]
    assert ex and set(ex[0]) >= {"customer_key", "expected_value_paise", "chance_still_active"}
    assert v["likely_to_respond"]["available"] is True          # S1 has a measured KEEP


def test_payment_analytics_counts_failed_and_pending_correctly(demo):
    _, c, h = demo
    a = c.get("/api/v1/growth/payments/analytics", headers=h["S7"]).json()
    s = a["summary"]
    assert s["failed"] >= 1 and s["pending"] >= 1
    assert s["success_rate"] == round(s["successful"] / (s["successful"] + s["failed"]), 4)
    assert a["by_channel"] and a["customers"]["definitions"]
    ca = c.get("/api/v1/growth/customers/analytics", headers=h["S1"]).json()
    assert ca["clusters"]["items"] and ca["flow"]["current"]["buyers"] > 0
    assert ca["cohorts"]["cohorts"]                             # Pro trial includes cohorts


def test_agent_briefs_have_bilingual_facts(demo):
    _, c, h = demo
    for agent in ("cfo", "cmo", "ops"):
        b = c.get(f"/api/v1/growth/briefs/{agent}", headers=h["S2"]).json()
        assert b["facts"] and all(f["en"] and f["hi"] for f in b["facts"])
    assert c.get("/api/v1/growth/briefs/xyz", headers=h["S2"]).status_code == 422


def test_plans_are_enforced_on_the_server(demo):
    _, c, _ = demo
    h, _ = _real_shop(c, "starter@shop.in")
    sub = c.get("/api/v1/subscription", headers=h).json()
    assert sub["plan"] == "STARTER" and sub["billing_mode"] == "DEMO"
    r = c.get("/api/v1/growth/simulate", params={"strategy": "WIN_BACK"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "PLAN_UPGRADE_REQUIRED"
    assert r.json()["detail"]["required_plan"] == "GROWTH"
    assert c.get("/api/v1/growth/score", headers=h).status_code == 200            # Starter feature
    up = c.post("/api/v1/subscription/change", json={"plan": "GROWTH"}, headers=h).json()
    assert up["plan"] == "GROWTH" and any(e["type"] == "UPGRADED" for e in up["history"])
    assert c.get("/api/v1/growth/simulate", params={"strategy": "WIN_BACK"}, headers=h).status_code == 200
    assert c.get("/api/v1/growth/demand", headers=h).status_code == 403               # Pro only
    down = c.post("/api/v1/subscription/change", json={"plan": "STARTER"}, headers=h).json()
    assert down["plan"] == "GROWTH" and down["pending_plan"] == "STARTER"            # at period end, not mid-period
    cancel = c.post("/api/v1/subscription/cancel", json={}, headers=h).json()
    assert cancel["cancel_at_period_end"] is True


def test_usage_limits_return_429_with_plain_message(demo):
    app, c, _ = demo
    h, mid = _real_shop(c, "limits@shop.in")
    c.post("/api/v1/subscription/change", json={"plan": "GROWTH"}, headers=h)
    from app.growth import accounts
    from app.models import UsageCounter
    with session_scope(app.state.ctx.session_factory) as db:
        db.merge(UsageCounter(merchant_id=mid, period=accounts.period_key(), feature="simulations",
                              count=accounts.PLANS["GROWTH"]["limits"]["simulations"]))
    r = c.get("/api/v1/growth/simulate", params={"strategy": "WIN_BACK"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "PLAN_LIMIT_REACHED"


def test_viewer_role_cannot_change_plan_or_expenses(demo):
    app, c, _ = demo
    h, mid = _real_shop(c, "owner2@shop.in")
    with session_scope(app.state.ctx.session_factory) as db:
        from app.models import MerchantUser
        u = MerchantUser(merchant_id=mid, email="viewer@shop.in", role="VIEWER", password_hash=auth_svc.hash_password("viewer password 1"))
        db.add(u)
    tok = c.post("/api/v1/auth/login", json={"email": "viewer@shop.in", "password": "viewer password 1"}).json()["session_token"]
    hv = {"Authorization": "Bearer " + tok}
    assert c.post("/api/v1/subscription/change", json={"plan": "PRO"}, headers=hv).status_code == 403
    assert c.put("/api/v1/growth/expenses", json={"month": "2026-11", "items": []}, headers=hv).status_code == 403


def test_internal_views_are_separate_from_merchant_sessions(demo):
    _, c, h = demo
    assert c.get("/api/v1/internal/geo", headers=h["S1"]).status_code == 403
    assert c.get("/api/v1/internal/geo").status_code == 403
    assert c.get("/api/v1/internal/geo", headers={"X-Pulse-Internal-Token": "pid_forged.deadbeef"}).status_code == 403
    tok = c.post("/api/v1/demo/internal-session").json()["internal_token"]
    g = c.get("/api/v1/internal/geo", params={"city": "Mumbai", "category": "GROCERY_KIRANA"},
              headers={"X-Pulse-Internal-Token": tok}).json()
    assert "SYNTHETIC" in g["data_label"] and g["areas"] and all(a["city"] == "Mumbai" for a in g["areas"])
    assert all(a["evidence"]["formula"] for a in g["areas"])
    fs = c.get("/api/v1/internal/field-sales", headers={"X-Pulse-Internal-Token": tok}).json()
    assert fs["prospects"] and all(p["is_synthetic"] for p in fs["prospects"])
    assert len(fs["visit_order"]) == len(fs["prospects"])
    assert any(r["merchant_id"] == "DEMO_S1" for r in fs["retention_signals"])
    again = c.get("/api/v1/internal/geo", headers={"X-Pulse-Internal-Token": tok}).json()
    assert again["areas"][0]["opportunity_score"] == c.get("/api/v1/internal/geo", headers={"X-Pulse-Internal-Token": tok}).json()["areas"][0]["opportunity_score"]


def test_internal_demo_session_is_off_without_demo_mode():
    app = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, demo_enabled=False), create_tables=True)
    c = TestClient(app)
    assert c.post("/api/v1/demo/internal-session").status_code == 404
    app2 = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, internal_token="it-secret-123456"), create_tables=True)
    c2 = TestClient(app2)
    assert c2.get("/api/v1/internal/capabilities", headers={"X-Pulse-Internal-Token": "it-secret-123456"}).status_code == 200


def test_capability_map_claims_no_live_paytm_integration(demo):
    _, c, h = demo
    cap = c.get("/api/v1/integrations/paytm-capabilities", headers=h["S1"]).json()
    groups = {x["group"] for x in cap["items"]}
    assert {"A", "B", "C"} <= groups
    assert all(x["connector"] != "LIVE" for x in cap["items"])
    assert "No live Paytm integration" in cap["statement"]


def test_growth_data_is_tenant_scoped(demo):
    app, _, _ = demo
    with session_scope(app.state.ctx.session_factory) as db:
        a = GrowthData(db, app.state.ctx.settings, db.get(Merchant, "DEMO_S1"))
        b = GrowthData(db, app.state.ctx.settings, db.get(Merchant, "DEMO_S2"))
        ka = {x.customer_key for x in a.rows if x.customer_key}
        kb = {x.customer_key for x in b.rows if x.customer_key}
        assert ka and kb and all(t.merchant_id == "DEMO_S1" for t in a.txns)
        assert a.period(0).end == a.ref and a.period(1).end == a.ref - timedelta(days=a.window_days)


def test_scheduled_downgrade_and_cancellation_apply_at_period_end(demo):
    app, c, _ = demo
    h, mid = _real_shop(c, "period@shop.in")
    c.post("/api/v1/subscription/change", json={"plan": "PRO"}, headers=h)
    assert c.post("/api/v1/subscription/change", json={"plan": "GROWTH"}, headers=h).json()["plan"] == "PRO"
    from app.growth import accounts
    from app.models import MerchantSubscription, SubscriptionEvent
    with session_scope(app.state.ctx.session_factory) as db:
        s = db.get(MerchantSubscription, mid)
        s.current_period_end = utcnow() - timedelta(minutes=1)          # the period has ended
    sub = c.get("/api/v1/subscription", headers=h).json()
    assert sub["plan"] == "GROWTH" and not sub.get("pending_plan")
    with session_scope(app.state.ctx.session_factory) as db:
        types = [e for e, in db.execute(select(SubscriptionEvent.event_type).where(SubscriptionEvent.merchant_id == mid))]
        assert "DOWNGRADED" in types and "INVOICE" in types               # demo invoice event, no money collected
    c.post("/api/v1/subscription/cancel", json={}, headers=h)
    with session_scope(app.state.ctx.session_factory) as db:
        db.get(MerchantSubscription, mid).current_period_end = utcnow() - timedelta(minutes=1)
    assert c.get("/api/v1/subscription", headers=h).json()["plan"] == "STARTER"
    assert accounts.PLANS["STARTER"]["price_paise"] == 0
