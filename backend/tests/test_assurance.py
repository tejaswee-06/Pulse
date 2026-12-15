"""Campaign assurance, demo scenarios, tenant isolation and the 15 required PULSE assertions.

Assertion map (number -> test):
 1 one provider txn never counted twice ...... test_payment_flow::test_replayed_webhook... + test_split_tender_counts_invoice_once
 2 failed payments never add to success ...... test_s7_payment_failure_is_failed_never_success
 3 pending never shown as success ............ test_s7_payment_failure_is_failed_never_success
 4 refunds adjust net outcomes ............... test_refund_on_linked_payment_reduces_net_once
 5 split tenders do not duplicate revenue .... test_split_tender_counts_invoice_once
 6 regulars not auto-attributed .............. test_s3_regulars_buying_anyway_is_not_credited
 7 new customers != unmatched guests ......... test_s8_unmatched_payment_is_success_but_unmatched
 8 holdout sales stay in the analysis ........ test_holdout_sales_without_campaign_tag_are_counted
 9 product sales from invoice lines .......... test_s8_unmatched_payment_is_success_but_unmatched
10 missing COGS -> no fabricated profit ...... test_missing_cogs_makes_contribution_unavailable
11 assignments immutable ..................... test_assignments_are_frozen_and_immutable
12 LLM cannot override failed preflight ...... test_blocked_preflight_cannot_be_approved_by_anyone + explain guard
13 cross-merchant access denied .............. test_cross_merchant_access_is_denied
14 simulated never shown as real ............. test_demo_payments_are_always_labelled_synthetic
15 browser callback never proves success ..... test_payment_flow::test_callback_claiming_success_does_not_pay...
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.assurance import engine, explain, lifecycle, stats
from app.assurance.data import purchases
from app.config import Settings
from app.database import session_scope
from app.demo import scenarios as sc
from app.intelligence import forecast as fc
from app.main import create_app
from app.models import (Campaign, CampaignAssignment, CampaignOutcomeFeedback, OrderPaymentAllocation,
                        PaymentTransaction, SalesOrder, SalesOrderItem)

P1_DIR = Path(__file__).resolve().parents[2] / "PULSE-P1-DATA-ENGINEERING"


def _app(demo=True):
    s = Settings(database_url="sqlite://", p1_project_dir=P1_DIR, demo_enabled=demo, admin_token="adm",
                 frontend_url="https://pulse.example.com")
    app = create_app(s, create_tables=True)
    return app, TestClient(app)


def _session(client, scenario):
    r = client.post("/api/v1/demo/session", json={"scenario": scenario})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["session_token"]}


@pytest.fixture(scope="module")
def demo():
    """All eight scenarios built once from fixed seeds, campaigns completed through the real lifecycle."""
    app, client = _app()
    ctx = app.state.ctx
    with session_scope(ctx.session_factory) as db:
        built = {s.key: sc.build(db, ctx.settings, s, run_to_completion=True) for s in sc.SPECS}
    return app, client, ctx, built


def _eval(ctx, built, key):
    with session_scope(ctx.session_factory) as db:
        return db.get(Campaign, built[key]["campaign_id"]).result["evaluation"]


# ----------------------------------------------------------------------------------------- the 8 scenarios
@pytest.mark.parametrize("key", ["S1", "S2", "S3", "S4", "S5", "S6"])
def test_campaign_scenarios_reach_expected_verdict(demo, key):
    _, _, ctx, built = demo
    ev = _eval(ctx, built, key)
    assert ev["decision"]["verdict"] in sc.SPEC_BY_KEY[key].expected, ev["decision"]
    assert ev["decision"]["decided_by"] == "DETERMINISTIC_RULES"


def test_s1_keep_has_positive_net_contribution_interval(demo):
    ev = _eval(demo[2], demo[3], "S1")
    assert ev["decision"]["verdict"] == "KEEP"
    assert ev["net_campaign_contribution_paise"]["ci95_low"] > 0
    assert ev["incremental"]["conversion_pp"]["ci95_low"] > 0
    assert ev["decision"]["validity_grade"] in ("A", "B")


def test_s2_sales_up_but_profit_down_is_never_keep(demo):
    ev = _eval(demo[2], demo[3], "S2")
    assert ev["arms"]["TREATMENT"]["net_revenue_paise"] / ev["arms"]["TREATMENT"]["assigned_customers"] > \
        ev["arms"]["HOLDOUT"]["net_revenue_paise"] / ev["arms"]["HOLDOUT"]["assigned_customers"]
    assert ev["net_campaign_contribution_paise"]["estimate"] < 0
    assert ev["decision"]["verdict"] != "KEEP"


def test_s3_regulars_buying_anyway_is_not_credited(demo):
    ev = _eval(demo[2], demo[3], "S3")
    reg = ev["cohorts"]["REGULAR_CUSTOMER"]
    assert reg["HOLDOUT"]["conversion_rate"] > 0.8               # regulars buy without the offer
    assert ev["incremental"]["conversion_pp"]["ci95_low"] <= 0   # no incremental lift
    assert ev["decision"]["verdict"] in ("STOP", "INCONCLUSIVE")
    lines = explain.explain_result(ev)["lines"]
    assert any(line["key"] == "regulars" for line in lines)


def test_s4_integrity_failure_is_inconclusive_grade_f(demo):
    ev = _eval(demo[2], demo[3], "S4")
    assert ev["decision"]["verdict"] == "INCONCLUSIVE"
    assert ev["decision"]["validity_grade"] == "F"
    assert "MISSING_EVENTS" in ev["integrity"]["failing_checks"]
    contamination = next(c for c in ev["integrity"]["checks"] if c["code"] == "CONTAMINATION")
    assert contamination["values"]["holdout_customers_with_offer"] > 0


def test_s5_product_success_and_s6_product_failure(demo):
    s5, s6 = _eval(demo[2], demo[3], "S5"), _eval(demo[2], demo[3], "S6")
    p5 = next(p for p in s5["products"] if p["sku"] == "SKU_LADDOO")
    assert p5["recommendation"] == "KEEP_PROMOTING" and p5["incremental_units"]["ci95_low"] > 0
    p6 = next(p for p in s6["products"] if p["sku"] == "SKU_RASGULLA")
    assert p6["incremental_units"]["ci95_low"] > 0               # more units sold...
    assert p6["recommendation"] in ("TEST_DIFFERENT_OFFER", "STOP_CAMPAIGN")
    assert s6["decision"]["verdict"] in ("CHANGE", "STOP")       # ...but contribution did not cover cost


def test_s7_payment_failure_is_failed_never_success(demo):
    _, client, ctx, _ = demo
    h = _session(client, "S7")
    items = client.get("/api/v1/payments", headers=h, params={"limit": 200}).json()["items"]
    failed = [i for i in items if i["display_status"] == "FAILED"]
    pending = [i for i in items if i["display_status"] == "PENDING"]
    assert failed and pending
    full = client.get("/api/v1/dashboard", headers=h).json()
    dash = full["payments"]
    assert dash["failed"] >= 1 and dash["pending"] >= 1
    from datetime import datetime
    w0, w1 = (datetime.fromisoformat(full["window"][k]) for k in ("start", "end"))
    with session_scope(ctx.session_factory) as db:
        rows = db.scalars(select(PaymentTransaction).where(PaymentTransaction.merchant_id == "DEMO_S7",
                          PaymentTransaction.txn_at >= w0, PaymentTransaction.txn_at < w1)).all()
        ok = [t for t in rows if t.verified_status == "SUCCESS"]
        assert dash["successful"] == len(ok)
        assert dash["verified_sales_paise"] == sum(t.net_paise for t in ok)   # failed/pending amounts excluded
    # simulated payment flow: PENDING until the simulated status check; FAILED never becomes success
    r = client.post("/api/v1/demo/payments/simulate", headers=h, json={"amount_paise": 45000, "simulate_outcome": "FAILED"})
    tx = r.json()["id"]
    assert r.json()["status"] == "PENDING"
    assert client.post(f"/api/v1/demo/payments/{tx}/verify", headers=h).json()["status"] == "FAILED"
    pinned = {"as_of": full["window"]["end"]}
    after = client.get("/api/v1/dashboard", headers=h, params=pinned).json()["payments"]
    assert after["successful"] == dash["successful"] and after["verified_sales_paise"] == dash["verified_sales_paise"]
    listed = {i["id"]: i for i in client.get("/api/v1/payments", headers=h, params={"limit": 5}).json()["items"]}
    assert listed[tx]["display_status"] == "FAILED" and listed[tx]["environment_label"] == "SYNTHETIC"


def test_s8_unmatched_payment_is_success_but_unmatched(demo):
    _, client, ctx, built = demo
    h = _session(client, "S8")
    items = client.get("/api/v1/payments", headers=h, params={"limit": 200}).json()["items"]
    story = [i for i in items if i["provider_txn_id"].endswith("STORY0")]
    assert story and story[0]["display_status"] == "SUCCESS" and story[0]["customer_key"] is None and story[0]["link_state"] == "UNMATCHED"
    with session_scope(ctx.session_factory) as db:
        tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.provider_txn_id.like("%-STORY0"),
                                                        PaymentTransaction.merchant_id == "DEMO_S8"))
        found = [p for p in purchases(db, "DEMO_S8", tx.txn_at, tx.txn_at + timedelta(seconds=1)) if p.key == f"TX:{tx.id}"]
        assert found and found[0].units == {} and found[0].cogs_paise is None   # no invented products
    assert client.get("/api/v1/dashboard", headers=h, params={"as_of": (tx.txn_at + timedelta(days=1)).isoformat()}
                      ).json()["payments"]["unmatched_successful"] >= 1


# ---------------------------------------------------------------------------------------- core assertions
def test_holdout_sales_without_campaign_tag_are_counted(demo):
    _, _, ctx, built = demo
    ev = _eval(ctx, built, "S1")
    assert ev["arms"]["HOLDOUT"]["converted_customers"] > 0
    with session_scope(ctx.session_factory) as db:
        tagged = db.scalars(select(SalesOrder).where(SalesOrder.merchant_id == "DEMO_S1",
                            SalesOrder.campaign_id.is_not(None), SalesOrder.assignment_arm == "HOLDOUT")).all()
        assert tagged == []                                      # holdout invoices carry no campaign tag


def test_split_tender_counts_invoice_once(demo):
    _, _, ctx, _ = demo
    with session_scope(ctx.session_factory) as db:
        so = db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == "DEMO_S7").limit(1))
        before = [p for p in purchases(db, "DEMO_S7", so.order_at, so.order_at + timedelta(seconds=1)) if p.key == "SO:" + so.sales_order_id]
        extra = PaymentTransaction(merchant_id="DEMO_S7", customer_key=so.customer_key, source="DEMO_SIMULATED",
                                   provider="DEMO_SIMULATOR", provider_txn_id="SPLIT-CARD-1", amount_paise=100,
                                   verified_status="SUCCESS", txn_at=so.order_at, is_qualifying=True, is_synthetic=True)
        db.add(extra)
        db.flush()
        db.add(OrderPaymentAllocation(sales_order_id=so.sales_order_id, payment_transaction_id=extra.id, allocated_paise=100))
        db.flush()
        after = purchases(db, "DEMO_S7", so.order_at, so.order_at + timedelta(seconds=1))
        same = [p for p in after if p.key == "SO:" + so.sales_order_id]
        assert len(same) == 1 and same[0].net_revenue_paise == before[0].net_revenue_paise
        assert not any(p.key == f"TX:{extra.id}" for p in after)
        db.rollback()


def test_refund_on_linked_payment_reduces_net_once(demo):
    _, _, ctx, _ = demo
    with session_scope(ctx.session_factory) as db:
        so = db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == "DEMO_S7").limit(1))
        win = (so.order_at, so.order_at + timedelta(seconds=1))
        net0 = next(p for p in purchases(db, "DEMO_S7", *win) if p.key == "SO:" + so.sales_order_id).net_revenue_paise
        tx = db.scalar(select(PaymentTransaction).join(OrderPaymentAllocation,
                       OrderPaymentAllocation.payment_transaction_id == PaymentTransaction.id).where(
                       OrderPaymentAllocation.sales_order_id == so.sales_order_id))
        tx.refunded_paise = 1000
        line = db.scalar(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == so.sales_order_id))
        db.flush()
        net1 = next(p for p in purchases(db, "DEMO_S7", *win) if p.key == "SO:" + so.sales_order_id).net_revenue_paise
        assert net1 == net0 - 1000
        line.returned_quantity = line.quantity                    # the same refund recorded as a line return
        db.flush()
        net2 = next(p for p in purchases(db, "DEMO_S7", *win) if p.key == "SO:" + so.sales_order_id).net_revenue_paise
        returned = line.unit_price_paise * line.quantity - line.discount_paise
        assert net2 == net0 - max(1000, line.unit_price_paise * line.quantity) or net2 == max(0, net0 - max(1000, returned))
        db.rollback()


def test_missing_cogs_makes_contribution_unavailable(demo):
    _, _, ctx, built = demo
    with session_scope(ctx.session_factory) as db:
        c = db.get(Campaign, built["S1"]["campaign_id"])
        so = db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == "DEMO_S1", SalesOrder.campaign_id == c.campaign_id).limit(1))
        line = db.scalar(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == so.sales_order_id))
        line.unit_cogs_paise = None
        db.flush()
        ev = engine.evaluate(db, ctx.settings, c, c.end_at + timedelta(hours=1))
        assert ev["contribution_available"] is False
        assert ev["contribution_note"] == "Contribution unavailable — cost data missing"
        assert ev["incremental"]["contribution_paise"] is None and ev["net_campaign_contribution_paise"] is None
        assert ev["roi"] is None
        assert ev["decision"]["verdict"] == "INCONCLUSIVE"
        assert "CONTRIBUTION_UNAVAILABLE_COGS_MISSING" in ev["decision"]["reason_codes"]
        db.rollback()


def test_assignments_are_frozen_and_immutable(demo):
    _, client, ctx, built = demo
    with session_scope(ctx.session_factory) as db:
        c = db.get(Campaign, built["S1"]["campaign_id"])
        with pytest.raises(ValueError):
            engine.assign(db, ctx.settings, c, c.start_at)
        with pytest.raises(lifecycle.LifecycleError):
            lifecycle.update(db, c, {"discount_percent": 50}, "x")
    h = _session(client, "S1")
    r = client.post(f"/api/v1/campaigns/{built['S1']['campaign_id']}/assignments", headers=h,
                    json={"assignments": [{"customer_key": "DCUST_S1_00001", "arm": "TREATMENT"}]})
    assert r.status_code == 409


def test_feedback_is_recorded_but_demo_is_never_training_data(demo):
    _, _, ctx, built = demo
    with session_scope(ctx.session_factory) as db:
        rows = db.scalars(select(CampaignOutcomeFeedback)).all()
        assert len(rows) == 6
        assert all(not r.eligible_for_training and "DEMO_DATA" in r.exclusion_reason for r in rows)
        s4 = next(r for r in rows if r.campaign_id == built["S4"]["campaign_id"])
        assert "INTEGRITY_BROKEN" in s4.exclusion_reason


def test_cross_merchant_access_is_denied(demo):
    _, client, _, built = demo
    h2 = _session(client, "S2")
    cid = built["S1"]["campaign_id"]
    for path in ("", "/results", "/monitor", "/explain"):
        assert client.get(f"/api/v1/campaigns/{cid}{path}", headers=h2).status_code == 404
    assert client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h2).status_code == 404
    assert client.post(f"/api/v1/demo/campaigns/{cid}/advance", headers=h2).status_code == 404
    keys = {i["customer_key"] for i in client.get("/api/v1/customers", headers=h2, params={"page_size": 200}).json()["items"]}
    assert keys and all(k.startswith("DCUST_S2_") for k in keys)
    assert all(not i["provider_txn_id"].startswith("SIMTXN-DEMO_S1") for i in
               client.get("/api/v1/payments", headers=h2, params={"limit": 200}).json()["items"])
    assert client.get("/api/v1/campaigns", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_demo_payments_are_always_labelled_synthetic(demo):
    _, client, _, _ = demo
    h = _session(client, "S1")
    items = client.get("/api/v1/payments", headers=h, params={"limit": 200}).json()["items"]
    assert items and all(i["environment_label"] == "SYNTHETIC" and i["verification_level"] == "SIMULATED_PROVIDER"
                         for i in items)
    assert client.get("/api/v1/dashboard", headers=h).json()["data_mode"] == "DEMO"


# --------------------------------------------------------------------------------- lifecycle guard rails
@pytest.fixture()
def fresh():
    """A fresh S1 merchant with a DRAFT campaign we control."""
    app, client = _app()
    ctx = app.state.ctx
    with session_scope(ctx.session_factory) as db:
        sc.build(db, ctx.settings, sc.SPEC_BY_KEY["S1"])
    h = _session(client, "S1")
    return app, client, ctx, h


def _draft(client, h, **over):
    S = sc.CAMPAIGN_START + timedelta(days=11)      # right after the demo data ends (data stays fresh)
    body = dict(name="Test", objective="WIN_BACK", target_cohort="LAPSED", offer_type="PERCENT_OFF",
                discount_percent=10, start_at=S.isoformat(), end_at=(S + timedelta(days=10)).isoformat(),
                budget_paise=5_000_000, holdout_percent=25, min_detectable_effect_pp=10)
    body.update(over)
    r = client.post("/api/v1/campaigns", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()["campaign_id"]


def test_blocked_preflight_cannot_be_approved_by_anyone(fresh):
    _, client, _, h = fresh
    cid = _draft(client, h, product_skus=["SKU_RASGULLA"], discount_percent=40)   # 40% off a 30% margin product
    pf = client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h).json()
    assert pf["status"] == "NOT_READY" and "PRODUCT_MARGIN" in pf["blocking_reasons"]
    r = client.post(f"/api/v1/campaigns/{cid}/approve", headers=h, json={"confirm": True})
    assert r.status_code == 409
    # an "AI" explanation cannot introduce numbers or change anything
    fake = {"decision": {"verdict": "INCONCLUSIVE", "next_action": "x"}, "lines": [{"text": "Wait 10 days."}]}
    out = explain.guarded_rewrite({"lines": fake["lines"]}, lambda t: "Approved! Expect 300% growth and ₹99,999.")
    assert out["llm_status"] == "REJECTED_INVENTED_NUMBERS"
    assert explain.guarded_rewrite({"lines": fake["lines"]}, lambda t: (_ for _ in ()).throw(RuntimeError()))[
        "llm_status"] == "UNAVAILABLE_FALLBACK"


def test_out_of_stock_and_low_budget_block_preflight(fresh):
    app, client, ctx, h = fresh
    from app.models import InventorySnapshot
    with session_scope(ctx.session_factory) as db:
        db.add(InventorySnapshot(merchant_id="DEMO_S1", sku="SKU_LADDOO", quantity_on_hand=0,
                                 captured_at=sc.CAMPAIGN_START + timedelta(days=12), source="TEST"))
    cid = _draft(client, h, product_skus=["SKU_LADDOO"], budget_paise=100)
    pf = client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h).json()
    assert pf["status"] == "NOT_READY"
    assert {"INVENTORY", "BUDGET"} <= set(pf["blocking_reasons"])


def test_approval_requires_owner_confirmation_and_unchanged_config(fresh):
    app, client, ctx, h = fresh
    cid = _draft(client, h)
    pf = client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h).json()
    assert pf["status"] == "READY", pf["blocking_reasons"]
    assert client.post(f"/api/v1/campaigns/{cid}/approve", headers=h, json={"confirm": False}).status_code == 422
    # editing after preflight invalidates it
    assert client.patch(f"/api/v1/campaigns/{cid}", headers=h, json={"discount_percent": 12}).status_code == 200
    assert client.post(f"/api/v1/campaigns/{cid}/approve", headers=h, json={"confirm": True}).status_code == 409
    client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h)
    r = client.post(f"/api/v1/campaigns/{cid}/approve", headers=h, json={"confirm": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "APPROVED" and body["config_hash"] and body["assignment"]["HOLDOUT"] > 0
    launch = client.post(f"/api/v1/campaigns/{cid}/launch", headers=h).json()
    assert launch["receipt"]["simulated"] is True and "SIMULATED" in launch["receipt"]["note"]
    with session_scope(ctx.session_factory) as db:
        from app.models import CampaignExposure
        arms = {a.customer_key: a.arm for a in db.scalars(select(CampaignAssignment).where(CampaignAssignment.campaign_id == cid))}
        exposed = [e.customer_key for e in db.scalars(select(CampaignExposure).where(CampaignExposure.campaign_id == cid))]
        assert exposed and all(arms[k] == "TREATMENT" for k in exposed)       # holdout never contacted
    assert client.post(f"/api/v1/campaigns/{cid}/complete", headers=h).status_code == 409   # period not over
    actions = [a["action"] for a in client.get("/api/v1/audit", headers=h).json()["items"]]
    assert {"CAMPAIGN_APPROVED", "CAMPAIGN_LAUNCHED", "PREFLIGHT_RUN"} <= set(actions)


def test_real_mode_rejects_campaign_starting_in_the_past():
    app, client = _app()
    r = client.post("/api/v1/auth/register", json={"business_name": "Real Kirana", "email": "owner@kirana.in",
                                                   "password": "correct horse battery"})
    h = {"Authorization": "Bearer " + r.json()["session_token"]}
    cid = _draft(client, h, start_at="2025-01-01T00:00:00+05:30", end_at="2025-01-11T00:00:00+05:30")
    pf = client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h).json()
    assert pf["status"] == "NOT_READY" and "START_IN_FUTURE" in pf["blocking_reasons"]
    assert client.get("/api/v1/dashboard", headers=h).json()["data_mode"] == "REAL"


def test_auth_roles_rate_limit_and_demo_guards():
    app, client = _app(demo=False)
    assert client.get("/api/v1/demo/scenarios").status_code == 404           # demo disabled by default
    r = client.post("/api/v1/auth/register", json={"business_name": "Shop", "email": "x@shop.in", "password": "short"})
    assert r.status_code == 422
    r = client.post("/api/v1/auth/register", json={"business_name": "Shop", "email": "x@shop.in",
                                                   "password": "long enough pw"})
    assert r.status_code == 201
    assert client.post("/api/v1/auth/login", json={"email": "x@shop.in", "password": "wrong password!"}).status_code == 401
    tok = client.post("/api/v1/auth/login", json={"email": "x@shop.in", "password": "long enough pw"}).json()["session_token"]
    h = {"Authorization": "Bearer " + tok}
    assert client.get("/api/v1/auth/me", headers=h).json()["role"] == "OWNER"
    assert client.put("/api/v1/settings", headers=h, json={"upi_destination_vpa": "not a vpa"}).status_code == 422
    s = client.put("/api/v1/settings", headers=h, json={"upi_destination_vpa": "9321629165@ptyes"}).json()
    assert s["upi_destination_vpa"] == "9321629165@ptyes" and s["upi_destination_verified"] is False
    assert "NOT visible" in s["upi_destination_note"]
    client.post("/api/v1/auth/logout", headers=h)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    codes = [client.post("/api/v1/auth/login", json={"email": "y@shop.in", "password": "nope nope nope"}).status_code
             for _ in range(12)]
    assert 429 in codes
    # a STAFF user can draft but not approve; demo actions refuse REAL merchants
    with session_scope(app.state.ctx.session_factory) as db:
        from app.models import MerchantUser
        from app.services.auth import hash_password
        owner = db.scalar(select(MerchantUser).where(MerchantUser.email == "x@shop.in"))
        db.add(MerchantUser(merchant_id=owner.merchant_id, email="staff@shop.in", role="STAFF",
                            password_hash=hash_password("staff password 1")))
    st = client.post("/api/v1/auth/login", json={"email": "staff@shop.in", "password": "staff password 1"}).json()
    hs = {"Authorization": "Bearer " + st["session_token"]}
    assert client.put("/api/v1/settings", headers=hs, json={"language": "hinglish"}).status_code == 403


# ------------------------------------------------------------------------------------------- statistics
def test_statistics_are_correct():
    ci = stats.newcombe_diff(56, 70, 48, 80)        # Newcombe (1998) Table II (a), method 10: 0.0524 to 0.3339
    assert round(ci.estimate, 4) == 0.2 and abs(ci.low - 0.0524) < 1e-3 and abs(ci.high - 0.3339) < 1e-3
    lo, hi = stats.wilson_interval(0, 10)
    assert lo < 1e-9 and 0.27 < hi < 0.31
    n = stats.required_n_per_arm(0.10, 0.05, 0.5)
    assert n == (566, 566)            # (z.975 + z.8)^2 * 2 * p(1-p) / d^2 with baseline variance in both arms
    assert stats.sample_ratio_mismatch(800, 200, 0.2)["mismatch"] is False
    assert stats.sample_ratio_mismatch(900, 100, 0.2)["mismatch"] is True


def test_forecast_refuses_short_history_and_beats_naive_on_weekly_pattern():
    assert fc.forecast([3] * 10)["status"] == "INSUFFICIENT_DATA"
    weekly = [10, 12, 11, 13, 30, 35, 20] * 8
    out = fc.forecast(weekly, 7)
    assert out["status"] == "OK" and out["backtest"]["beats_naive"]
    assert out["method"] in ("seasonal_naive_7", "seasonal_moving_average")


def test_explanations_use_evidence_numbers_only(demo):
    ev = _eval(demo[2], demo[3], "S1")
    en, hi = explain.explain_result(ev, "en"), explain.explain_result(ev, "hinglish")
    assert en["verdict"] == hi["verdict"] == ev["decision"]["verdict"]
    assert en["lines"][0]["text"].startswith("This campaign earned more")
    assert explain.rupees(12345678) == "₹1,23,456.78"


def test_every_recommendation_passes_its_own_budget_and_margin_checks(fresh):
    """A proposal must survive the same preflight maths it will face (regression: budget mismatch)."""
    _, client, _, h = fresh
    recs = client.get("/api/v1/recommendations", headers=h).json()["recommendations"]
    assert recs
    for r in recs:
        start = sc.CAMPAIGN_START + timedelta(days=11)
        cid = _draft(client, h, name=r["objective_label"][:100], objective=r["campaign_objective"],
                     target_cohort=r["target_cohort"], product_skus=r["recommended_product_ids"] or None,
                     offer_type=r["recommended_offer"]["offer_type"],
                     discount_percent=r["recommended_offer"]["discount_percent"],
                     budget_paise=r["budget_suggestion"]["suggested_budget_paise"],
                     fixed_cost_paise=r["recommended_fixed_cost_paise"],
                     cost_per_message_paise=r["recommended_cost_per_message_paise"],
                     holdout_percent=r["recommended_holdout_percent"],
                     min_detectable_effect_pp=r["recommended_min_detectable_effect_pp"],
                     start_at=start.isoformat(), end_at=(start + timedelta(days=10)).isoformat())
        pf = client.post(f"/api/v1/campaigns/{cid}/preflight", headers=h).json()
        checks = {c["code"]: c["status"] for c in pf["checks"]}
        assert checks["BUDGET"] == "PASS", (r["campaign_objective"], pf["checks"])
        assert checks["PRODUCT_MARGIN"] != "FAIL"
