"""Tenant isolation (orders, lists, customers, assignments, webhooks, SSE) and campaign attribution."""
import asyncio
import json
from datetime import timedelta

from sqlalchemy import select

from app.api.payments import stream_payments
from app.database import utcnow
from app.models import Customer, Merchant, PaymentOrder, PaymentTransaction
from app.services.events import EventBroker
from conftest import MID_A, MID_B, MERCHANT_KEY, OTHER_KEY


# ---------------------------------------------------------------- tenant isolation ---------------------------------
def test_merchants_cannot_see_or_touch_each_others_data(env):
    oid = env.pay("CUSTOMER_100004", merchant="MERCHANT_001")
    oid2 = env.pay("CUSTOMER_200001", merchant="MERCHANT_002")
    # orders
    assert env.order_view(oid, merchant="MERCHANT_002").status_code == 404
    assert env.order_view(oid2, merchant="MERCHANT_001").status_code == 404
    assert env.client.post(f"/api/v1/payments/orders/{oid}/verify", headers=env.h("MERCHANT_002")).status_code == 404
    # lists
    m1 = {p["order_id"] for p in env.payments("MERCHANT_001", source="PAYTM_LIVE")["items"]}
    m2 = {p["order_id"] for p in env.payments("MERCHANT_002", source="PAYTM_LIVE")["items"]}
    assert m1 == {oid} and m2 == {oid2}
    assert env.payments("MERCHANT_002", customer_key="CUSTOMER_100004")["total"] == 0
    # customers
    assert env.client.get("/api/v1/customers/CUSTOMER_100004/payments", headers=env.h("MERCHANT_002")).status_code == 404
    # create-order with another merchant's customer behaves exactly like an unknown customer
    r = env.client.post("/api/v1/payments/create-order", json={"amount_paise": 12000, "customer_key": "CUSTOMER_100004"},
                        headers=env.h("MERCHANT_002"))
    assert r.status_code == 404
    # assignments
    r = env.client.post("/api/v1/campaigns/C1/assignments", headers=env.h("MERCHANT_002"),
                        json={"assignments": [{"customer_key": "CUSTOMER_100004", "arm": "TREATMENT"}]})
    assert r.status_code == 422
    # segment counts are per merchant
    s2 = env.client.get("/api/v1/segments/summary", headers=env.h("MERCHANT_002")).json()
    assert s2["merchant_id"] == "MERCHANT_002" and sum(s2["segments"].values()) == 1


def test_webhook_for_another_merchants_order_is_never_attached(env):
    oid = env.create_order("MERCHANT_001", customer_key="CUSTOMER_100004")["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-X1")
    # merchant B's MID with a perfectly valid B signature, but naming merchant A's order
    r = env.webhook(oid, mid=MID_B, key=OTHER_KEY, txn_id="TXN-X1")
    assert r.status_code == 200
    assert env.order_view(oid).json()["verified_status"] == "PENDING"
    assert env.client.get("/api/v1/customers/CUSTOMER_100004/payments", headers=env.h()).json()["summary"][
        "successful_payment_count"] == 0


def test_broker_delivers_only_to_the_matching_merchant():
    async def run():
        b = EventBroker()
        q1, q2 = b.subscribe("MERCHANT_001"), b.subscribe("MERCHANT_002")
        assert b.publish("MERCHANT_001", "payment.updated", {"x": 1}) == 1
        await asyncio.sleep(0)
        assert q1.qsize() == 1 and q2.qsize() == 0
        b.unsubscribe("MERCHANT_001", q1); b.unsubscribe("MERCHANT_002", q2)
        assert b.subscriber_count("MERCHANT_001") == 0
    asyncio.run(run())


def test_sse_route_streams_ready_event_heartbeat_and_only_own_events(env):
    env.ctx.settings.sse_heartbeat_seconds = 0.05

    class FakeRequest:
        disconnected = False
        async def is_disconnected(self):
            return self.disconnected

    async def run():
        with env.db() as db:
            merchant = db.get(Merchant, "MERCHANT_001")
        req = FakeRequest()
        resp = await stream_payments(req, merchant, env.ctx)
        assert resp.media_type == "text/event-stream"
        it = resp.body_iterator
        first = await it.__anext__()
        assert first.startswith("event: ready") and "MERCHANT_001" in first
        assert env.ctx.broker.subscriber_count("MERCHANT_001") == 1
        env.ctx.broker.publish("MERCHANT_002", "payment.updated", {"secret": "other tenant"})
        env.ctx.broker.publish("MERCHANT_001", "payment.updated", {"payment": {"order_id": "PLS1"}})
        chunk = await it.__anext__()
        assert "event: payment.updated" in chunk and "PLS1" in chunk and "other tenant" not in chunk
        assert (await it.__anext__()).startswith(": keep-alive")             # heartbeat, and nothing from tenant 2
        req.disconnected = True
        try:
            while True:
                await it.__anext__()
        except StopAsyncIteration:
            pass
        assert env.ctx.broker.subscriber_count("MERCHANT_001") == 0         # cleaned up on disconnect
    asyncio.run(run())


def test_stream_requires_api_key(env):
    assert env.client.get("/api/v1/payments/stream").status_code == 401


def test_verified_payment_is_published_to_its_own_merchant_only(env):
    env.pay("CUSTOMER_100004", merchant="MERCHANT_001")
    env.pay("CUSTOMER_200001", merchant="MERCHANT_002")
    got = {(m, d["payment"]["customer_key"]) for m, t, d in env.published if t == "payment.updated"}
    assert got == {("MERCHANT_001", "CUSTOMER_100004"), ("MERCHANT_002", "CUSTOMER_200001")}


# ---------------------------------------------------------------- campaigns ----------------------------------------
def _add_customers(env, merchant, n):
    keys = [f"CUSTOMER_9{i:05d}" for i in range(n)]
    with env.db() as db:
        for k in keys:
            db.add(Customer(merchant_id=merchant, customer_key=k, consent_status="GRANTED",
                            opt_out_status="NOT_OPTED_OUT", customer_status="ACTIVE", customer_dq_flag="OK"))
        db.commit()
    return keys


def _qualifying_payment(env, merchant, key, when, n):
    with env.db() as db:
        db.add(PaymentTransaction(merchant_id=merchant, customer_key=key, source="PAYTM_LIVE", provider="PAYTM",
                                  provider_txn_id=f"CAMP-{n}-{key}", amount_paise=10000, verified_status="SUCCESS",
                                  txn_at=when, is_qualifying=True, is_test=True))
        db.commit()


def test_campaign_attribution_on_orders_and_assignments_are_idempotent(env):
    oid = env.pay("CUSTOMER_100004", campaign_id="DIWALI", experiment_id="EXP1", assignment_arm="TREATMENT",
                  exposure_ref="MSG-1")
    p = env.payments(source="PAYTM_LIVE")["items"][0]
    assert p["campaign_id"] == "DIWALI" and p["assignment_arm"] == "TREATMENT"
    with env.db() as db:
        o = db.get(PaymentOrder, oid)
        assert (o.campaign_id, o.experiment_id, o.assignment_arm, o.exposure_ref) == ("DIWALI", "EXP1", "TREATMENT", "MSG-1")
    body = {"assignments": [{"customer_key": "CUSTOMER_100004", "arm": "TREATMENT"},
                            {"customer_key": "CUSTOMER_100005", "arm": "HOLDOUT"}]}
    r1 = env.client.post("/api/v1/campaigns/DIWALI/assignments", json=body, headers=env.h())
    r2 = env.client.post("/api/v1/campaigns/DIWALI/assignments", json=body, headers=env.h())
    assert r1.json()["added"] == 2 and r2.json()["added"] == 0 and r2.json()["ignored_existing"] == 2
    bad = env.client.post("/api/v1/campaigns/DIWALI/assignments", headers=env.h(),
                          json={"assignments": [{"customer_key": "CUSTOMER_100004", "arm": "MAYBE"}]})
    assert bad.status_code == 422
    imp = env.client.get("/api/v1/campaigns/DIWALI/customer-impact", headers=env.h()).json()
    assert imp["observed"]["campaign_tagged_paid_orders"] == 1 and imp["observed"]["campaign_tagged_gross_paise"] == 12000
    assert imp["holdout_adjusted"]["status"] == "INSUFFICIENT_DATA"           # 1 vs 1 customers: no fake lift
    assert imp["holdout_adjusted"]["lift_pp"] is None


def test_holdout_adjusted_lift_needs_minimum_customers_per_arm(env):
    keys = _add_customers(env, "MERCHANT_001", 70)
    t_keys, h_keys = keys[:35], keys[35:]
    assigned = utcnow() - timedelta(days=10)
    body = {"assigned_at": assigned.isoformat(),
            "assignments": [{"customer_key": k, "arm": "TREATMENT"} for k in t_keys] +
                           [{"customer_key": k, "arm": "HOLDOUT"} for k in h_keys]}
    assert env.client.post("/api/v1/campaigns/BIG/assignments", json=body, headers=env.h()).json()["added"] == 70
    for i, k in enumerate(t_keys[:20]):
        _qualifying_payment(env, "MERCHANT_001", k, utcnow() - timedelta(days=5), i)      # 20 / 35 treatment pay
    for i, k in enumerate(h_keys[:10]):
        _qualifying_payment(env, "MERCHANT_001", k, utcnow() - timedelta(days=5), i)      # 10 / 35 holdout pay
    _qualifying_payment(env, "MERCHANT_001", h_keys[20], utcnow() - timedelta(days=30), 99)  # paid BEFORE assignment
    imp = env.client.get("/api/v1/campaigns/BIG/customer-impact", headers=env.h()).json()
    arms = imp["observed"]["arms"]
    assert arms["TREATMENT"]["assigned"] == 35 and arms["TREATMENT"]["paying_customers"] == 20
    assert arms["HOLDOUT"]["assigned"] == 35 and arms["HOLDOUT"]["paying_customers"] == 10   # pre-assignment pay ignored
    adj = imp["holdout_adjusted"]
    assert adj["status"] == "OK" and adj["min_customers_per_arm"] == 30
    assert abs(adj["lift_pp"] - 28.57) < 0.01 and abs(adj["incremental_paying_customers"] - 10.0) < 0.05
    assert "not causal" in imp["observed"]["note"]


def test_one_arm_below_minimum_is_insufficient_even_if_the_other_is_large(env):
    keys = _add_customers(env, "MERCHANT_001", 40)
    body = {"assignments": [{"customer_key": k, "arm": "TREATMENT"} for k in keys[:35]] +
                           [{"customer_key": k, "arm": "HOLDOUT"} for k in keys[35:]]}
    env.client.post("/api/v1/campaigns/SKEW/assignments", json=body, headers=env.h())
    imp = env.client.get("/api/v1/campaigns/SKEW/customer-impact", headers=env.h()).json()
    assert imp["holdout_adjusted"]["status"] == "INSUFFICIENT_DATA"


def test_other_merchants_cannot_read_a_campaign(env):
    env.client.post("/api/v1/campaigns/PRIV/assignments", headers=env.h(),
                    json={"assignments": [{"customer_key": "CUSTOMER_100004", "arm": "TREATMENT"}]})
    imp = env.client.get("/api/v1/campaigns/PRIV/customer-impact", headers=env.h("MERCHANT_002")).json()
    assert imp["observed"]["arms"]["TREATMENT"]["assigned"] == 0
