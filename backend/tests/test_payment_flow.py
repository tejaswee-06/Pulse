"""Payment verification, deduplication, failure/pending handling and customer updates (through the real HTTP routes,
the real services and a database; only Paytm's HTTP endpoint is the test double)."""
from datetime import timedelta

from sqlalchemy import select

from app.database import utcnow
from app.models import (CustomerPaymentSummary, PaymentEvent, PaymentOrder, PaymentTransaction,
                        StatusCheckAttempt)
from app.services.reconcile import reconcile_unresolved
from conftest import MERCHANT_KEY, MID_A, MID_B, OTHER_KEY


def _summary(env, key):
    return env.customer(key)["summary"]


def _events(env, **flt):
    with env.db() as db:
        q = select(PaymentEvent)
        for k, v in flt.items():
            q = q.where(getattr(PaymentEvent, k) == v)
        return list(db.scalars(q))


# ---------------------------------------------------------------- success path -------------------------------------
def test_create_order_saves_order_before_paytm_and_never_marks_paid(env):
    o = env.create_order(customer_key="CUSTOMER_100004")
    assert o["txn_token"].startswith("tok_") and o["environment_label"] == "TEST" and o["link_state"] == "LINKED"
    assert o["checkout_script_url"].endswith(f"/merchantpgpui/checkoutjs/merchants/{MID_A}.js")
    v = env.order_view(o["order_id"]).json()
    assert v["verified_status"] == "PENDING" and v["display_status"] == "PENDING" and v["net_paise"] == 0
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0


def test_verified_success_counts_exactly_once_and_updates_customer(env):
    before = _summary(env, "CUSTOMER_100004")
    assert before["successful_payment_count"] == 0 and before["segment_key"] == "NO_PURCHASE_HISTORY"
    oid = env.pay("CUSTOMER_100004")
    s = _summary(env, "CUSTOMER_100004")
    assert s["successful_payment_count"] == 1 and s["live_payment_count"] == 1
    assert s["gross_paid_paise"] == 12000 and s["net_paid_paise"] == 12000
    assert s["first_paid_at"] and s["last_paid_at"] and s["recency_days"] in (0, 1)   # 1 only if the test straddles IST midnight
    assert s["segment_key"] == "OCCASIONAL" and s["lifecycle_label"] == "NEW"
    live = env.payments(source="PAYTM_LIVE")["items"]
    assert [p["order_id"] for p in live] == [oid]
    assert live[0]["display_status"] == "SUCCESS" and live[0]["environment_label"] == "TEST"
    assert live[0]["link_state"] == "LINKED" and live[0]["customer_key"] == "CUSTOMER_100004"
    published = [e for e in env.published if e[1] == "payment.updated"]
    assert len(published) == 1 and published[0][0] == "MERCHANT_001"
    assert published[0][2]["payment"]["order_id"] == oid and published[0][2]["customer"]["successful_payment_count"] == 1


def test_segment_and_label_follow_p1_rules(env):
    env.pay("CUSTOMER_100001")                       # REGULAR already (4 recent purchases) -> still REGULAR
    assert _summary(env, "CUSTOMER_100001")["segment_key"] == "REGULAR"
    assert _summary(env, "CUSTOMER_100001")["successful_payment_count"] == 5
    assert _summary(env, "CUSTOMER_100002")["segment_key"] == "LAPSED"
    env.pay("CUSTOMER_100002")                       # a LAPSED customer pays again -> REACTIVATED
    s = _summary(env, "CUSTOMER_100002")
    assert s["segment_key"] != "LAPSED" and s["lifecycle_label"] == "REACTIVATED" and s["successful_payment_count"] == 2
    counts = env.client.get("/api/v1/segments/summary", headers=env.h()).json()
    assert sum(counts["segments"].values()) == 5 and counts["segments"].get("LAPSED", 0) == 0


# ---------------------------------------------------------------- duplicates ---------------------------------------
def test_replayed_webhook_is_acknowledged_but_never_double_counts(env):
    oid = env.pay("CUSTOMER_100004", txn_id="TXN-R1")
    n_pub = len(env.published)
    ev = _events(env, order_id=oid)[0]
    # identical redelivery (same payload)
    with env.db() as db:
        payload = dict(db.get(PaymentEvent, ev.id).payload)
    r = env.webhook(oid, txn_id="TXN-R1", extra={"TXNDATE": payload["TXNDATE"]})
    assert r.status_code == 200 and r.json().get("duplicate") is True
    for _ in range(3):
        env.webhook(oid, txn_id="TXN-R1", extra={"TXNDATE": payload["TXNDATE"]})
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1
    assert _events(env, order_id=oid)[0].delivery_count >= 4
    assert len(env.published) == n_pub                      # nothing re-published for a duplicate
    # a *different* payload for the same paid order (e.g. Paytm re-sends with other metadata) is also idempotent
    env.webhook(oid, txn_id="TXN-R1", extra={"RESPMSG": "again"})
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1
    with env.db() as db:
        assert len(list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.order_id == oid)))) == 1


# ---------------------------------------------------------------- authenticity -------------------------------------
def test_invalid_checksum_is_rejected_and_mutates_nothing(env):
    o = env.create_order(customer_key="CUSTOMER_100004")
    oid = o["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-X")
    r = env.webhook(oid, tamper=True)
    assert r.status_code == 401
    assert env.order_view(oid).json()["verified_status"] == "PENDING"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    assert [e.processing_state for e in _events(env, order_id=oid)] == ["REJECTED_BAD_SIGNATURE"]
    assert not [c for c in env.fake.calls if c[0].endswith("/v3/order/status")]      # never even asked Paytm


def test_wrong_key_and_missing_checksum_rejected(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    assert env.webhook(oid, key=OTHER_KEY).status_code == 401
    assert env.webhook(oid, checksum=False).status_code == 400
    assert env.order_view(oid).json()["verified_status"] == "PENDING"


def test_unknown_mid_is_404_and_unknown_order_is_quarantined(env):
    assert env.webhook("PLSDOESNOTEXIST", mid="NOT_A_MID").status_code == 404
    r = env.webhook("PLSDOESNOTEXIST")                       # valid signature, but no such order
    assert r.status_code == 200
    ev = _events(env, order_id="PLSDOESNOTEXIST")
    assert ev and ev[-1].processing_state == "QUARANTINED"
    assert env.payments(source="PAYTM_LIVE")["total"] == 0


# ---------------------------------------------------------------- amount checks ------------------------------------
def test_amount_mismatch_in_webhook_is_quarantined(env):
    oid = env.create_order(customer_key="CUSTOMER_100004", amount_paise=12000)["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-M1")
    assert env.webhook(oid, amount="1.00", txn_id="TXN-M1").status_code == 200   # validly signed, wrong amount
    assert _events(env, order_id=oid)[0].processing_state == "QUARANTINED"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    assert env.order_view(oid).json()["verified_status"] != "SUCCESS"


def test_amount_mismatch_from_status_api_is_not_counted(env):
    oid = env.create_order(customer_key="CUSTOMER_100004", amount_paise=12000)["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-M2", report_amount="1.00")     # Paytm itself reports another amount
    env.webhook(oid, amount="120.00", txn_id="TXN-M2")
    v = env.order_view(oid).json()
    assert v["verified_status"] == "UNKNOWN" and v["anomaly"] == "AMOUNT_MISMATCH" and v["net_paise"] == 0
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    with env.db() as db:
        assert db.get(PaymentOrder, oid).status == "AMOUNT_MISMATCH"


# ---------------------------------------------------------------- failed / pending / reconcile ---------------------
def test_failed_payment_is_recorded_but_not_counted(env):
    oid = env.pay("CUSTOMER_100004", status="TXN_FAILURE")
    v = env.order_view(oid).json()
    assert v["verified_status"] == "FAILED" and v["display_status"] == "FAILED"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0


def test_pending_then_paid_after_later_reconcile(env):
    o = env.create_order(customer_key="CUSTOMER_100004")
    oid = o["order_id"]
    env.webhook(oid, status="TXN_PENDING", txn_id="TXN-P1")           # fake Paytm still says PENDING
    assert env.order_view(oid).json()["verified_status"] == "PENDING"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-P1")
    rep = reconcile_unresolved(env.ctx, now=utcnow() + timedelta(days=5))
    assert rep.checked >= 1 and rep.updated == 1
    assert env.order_view(oid).json()["verified_status"] == "SUCCESS"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1
    assert reconcile_unresolved(env.ctx, now=utcnow() + timedelta(days=5)).checked == 0   # terminal -> not re-queried


def test_status_api_down_then_reconcile_catches_up(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-D1")
    env.fake.down = True
    assert env.webhook(oid, txn_id="TXN-D1").status_code == 200      # Paytm still gets its 200
    assert _events(env, order_id=oid)[0].processing_state == "PROCESS_ERROR"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    env.fake.down = False
    rep = reconcile_unresolved(env.ctx, now=utcnow() + timedelta(hours=1))
    assert rep.updated == 1
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1
    # and a redelivered webhook for an event stuck in PROCESS_ERROR is reprocessed safely
    env.webhook(oid, txn_id="TXN-D1")
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1


def test_callback_claiming_success_does_not_pay_when_status_api_says_pending(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    from app.integrations.paytm.checksum import generate_signature
    p = {"MID": MID_A, "ORDERID": oid, "TXNID": "T1", "TXNAMOUNT": "120.00", "CURRENCY": "INR", "STATUS": "TXN_SUCCESS"}
    p["CHECKSUMHASH"] = generate_signature(dict(p), MERCHANT_KEY)
    r = env.client.post("/api/v1/payments/paytm/callback", data=p, follow_redirects=False)
    assert r.status_code == 303 and f"orderId={oid}" in r.headers["location"]
    assert r.headers["location"].startswith("https://pulse.example.com/payments/result")
    assert env.order_view(oid).json()["verified_status"] == "PENDING"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0
    env.fake.settle(oid, "TXN_SUCCESS", "T1")                       # once Paytm itself confirms, a callback pays
    p2 = {**p, "RESPMSG": "second"}
    p2.pop("CHECKSUMHASH")
    p2["CHECKSUMHASH"] = generate_signature(dict(p2), MERCHANT_KEY)
    env.client.post("/api/v1/payments/paytm/callback", data=p2, follow_redirects=False)
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1


def test_callback_with_bad_signature_is_rejected(env):
    oid = env.create_order()["order_id"]
    r = env.client.post("/api/v1/payments/paytm/callback", data={"MID": MID_A, "ORDERID": oid, "STATUS": "TXN_SUCCESS",
                                                                  "CHECKSUMHASH": "forged"}, follow_redirects=False)
    assert r.status_code == 401


def test_webhook_success_but_status_api_failure_means_failure(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    env.fake.settle(oid, "TXN_FAILURE", "TXN-F1")
    env.webhook(oid, status="TXN_SUCCESS", txn_id="TXN-F1")
    assert env.order_view(oid).json()["verified_status"] == "FAILED"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 0


def test_confirmed_success_is_never_downgraded(env):
    oid = env.pay("CUSTOMER_100004", txn_id="TXN-S1")
    env.fake.settle(oid, "TXN_FAILURE", "TXN-S1")                   # a later contradictory answer
    env.webhook(oid, status="TXN_FAILURE", txn_id="TXN-S1", extra={"RESPMSG": "late failure"})
    r = env.client.post(f"/api/v1/payments/orders/{oid}/verify", headers=env.h())
    assert r.status_code == 200 and r.json()["verified_status"] == "SUCCESS"
    assert _summary(env, "CUSTOMER_100004")["successful_payment_count"] == 1


def test_forged_status_response_signature_is_not_trusted(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-G1")
    env.fake.sign_keys[MID_A] = "badmerchantkey16"                  # responses now signed with a different key
    env.webhook(oid, txn_id="TXN-G1")
    assert env.order_view(oid).json()["verified_status"] == "PENDING"
    with env.db() as db:
        att = list(db.scalars(select(StatusCheckAttempt).where(StatusCheckAttempt.order_id == oid)))
    assert att and any(a.outcome == "INVALID_RESPONSE_SIGNATURE" for a in att)


# ---------------------------------------------------------------- guests / validation / auth ----------------------
def test_guest_checkout_is_unmatched_and_changes_no_customer(env):
    seg_before = env.client.get("/api/v1/segments/summary", headers=env.h()).json()
    oid = env.pay(None)
    p = env.order_view(oid).json()
    assert p["verified_status"] == "SUCCESS" and p["link_state"] == "UNMATCHED" and p["customer_key"] is None
    assert env.payments(linked="false")["total"] == 1
    assert env.client.get("/api/v1/segments/summary", headers=env.h()).json() == seg_before


def test_order_validation_and_authentication(env):
    post = lambda body, key=None: env.client.post("/api/v1/payments/create-order", json=body,
                                                  headers={"X-Pulse-Api-Key": key} if key else {})
    assert post({"amount_paise": 12000}).status_code == 401
    assert post({"amount_paise": 12000}, "pk_bad").status_code == 401
    assert post({"amount_paise": 50}, env.keys["MERCHANT_001"]).status_code == 422          # below minimum
    assert post({"amount_paise": 99_999_999_999}, env.keys["MERCHANT_001"]).status_code == 422
    assert post({}, env.keys["MERCHANT_001"]).status_code == 422
    assert post({"amount_paise": 100, "merchant_id": "MERCHANT_002"}, env.keys["MERCHANT_001"]).status_code == 422
    items = [{"sku": "A", "unit_price_paise": 5000, "quantity": 2}]
    assert post({"items": items, "amount_paise": 9999}, env.keys["MERCHANT_001"]).status_code == 422
    ok = post({"items": items}, env.keys["MERCHANT_001"])
    assert ok.status_code == 201 and ok.json()["amount_paise"] == 10000          # server computed the total
    assert post({"amount_paise": 12000, "customer_key": "CUSTOMER_NOPE"}, env.keys["MERCHANT_001"]).status_code == 404


def test_initiate_failure_keeps_a_saved_order_and_returns_502(env):
    env.fake.fail_initiate = True
    r = env.client.post("/api/v1/payments/create-order", json={"amount_paise": 12000}, headers=env.h())
    assert r.status_code == 502 and "Missing mandatory" not in r.text
    with env.db() as db:
        orders = list(db.scalars(select(PaymentOrder)))
    assert len(orders) == 1 and orders[0].status == "INITIATE_FAILED"


def test_payload_minimisation_and_no_secrets_in_logs_or_responses(env, caplog):
    import json, logging
    caplog.set_level(logging.DEBUG)
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]
    env.fake.settle(oid, "TXN_SUCCESS", "TXN-PII")
    env.webhook(oid, txn_id="TXN-PII", extra={"CUSTEMAIL": "buyer@example.com", "CUSTMOBILE": "9876543210",
                                              "VPA": "buyer@okbank", "CARDNUMBER": "4111111111111111"})
    env.webhook(oid, key=OTHER_KEY, txn_id="TXN-PII", extra={"RESPMSG": "forged"})
    stored = json.dumps([e.payload for e in _events(env, order_id=oid)])
    for secret in ("buyer@example.com", "9876543210", "buyer@okbank", "4111111111111111"):
        assert secret not in stored
    blob = caplog.text + env.client.get("/api/v1/payments", headers=env.h()).text + json.dumps(
        env.create_order()) + env.client.get("/api/v1/config/public").text
    for key in (MERCHANT_KEY, OTHER_KEY):
        assert key not in blob


def test_admin_endpoints_need_the_admin_token(env):
    assert env.client.post("/api/v1/admin/reconcile").status_code == 403
    assert env.client.post("/api/v1/admin/reconcile", headers={"X-Admin-Token": "nope"}).status_code == 403
    r = env.client.post("/api/v1/admin/reconcile", headers={"X-Admin-Token": "adm-secret"})
    assert r.status_code == 200 and set(r.json()) == {"checked", "updated", "errors", "notes"}
    assert env.client.post("/api/v1/admin/refresh-summaries", headers={"X-Admin-Token": "adm-secret"}).status_code == 200
