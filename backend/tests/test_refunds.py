"""Refund / reversal handling: full, partial, duplicate and excess refunds; originals are never erased."""
from sqlalchemy import select

from app.models import PaymentTransaction, RefundEvent
from conftest import MID_A

REFUND_PATH = "/api/v1/webhooks/paytm/refund-status"


def _refund(env, oid, refund_id, amount, *, status="TXN_SUCCESS", register=True, extra=None):
    if register:
        env.fake.refunds[(oid, refund_id)] = {"status": status, "amount": amount}
    return env.webhook(oid, path=REFUND_PATH, extra={"REFUNDID": refund_id, "REFUNDAMOUNT": amount, **(extra or {})})


def _tx(env, oid):
    with env.db() as db:
        return db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == oid))


def test_partial_then_full_refund_updates_net_and_customer_counts(env):
    oid = env.pay("CUSTOMER_100004", amount=12000)
    assert _refund(env, oid, "R1", "50.00").status_code == 200
    t = _tx(env, oid)
    assert t.refunded_paise == 5000 and t.is_qualifying and t.verified_status == "SUCCESS"
    v = env.order_view(oid).json()
    assert v["display_status"] == "PARTIALLY_REFUNDED" and v["net_paise"] == 7000
    s = env.customer("CUSTOMER_100004")["summary"]
    assert s["successful_payment_count"] == 1 and s["refunded_paise"] == 5000 and s["net_paid_paise"] == 7000
    assert _refund(env, oid, "R2", "70.00").status_code == 200       # the rest
    t = _tx(env, oid)
    assert t.refunded_paise == 12000 and not t.is_qualifying and t.verified_status == "SUCCESS"   # row kept
    assert env.order_view(oid).json()["display_status"] == "REFUNDED"
    s = env.customer("CUSTOMER_100004")["summary"]
    assert s["successful_payment_count"] == 0 and s["lifecycle_label"] == "NONE"


def test_duplicate_refund_notification_applies_once(env):
    oid = env.pay("CUSTOMER_100004", amount=12000)
    _refund(env, oid, "R1", "50.00")
    _refund(env, oid, "R1", "50.00", register=False)                                   # identical redelivery
    _refund(env, oid, "R1", "50.00", register=False, extra={"RESPMSG": "retry"})       # same refund, new payload
    assert _tx(env, oid).refunded_paise == 5000
    with env.db() as db:
        assert len(list(db.scalars(select(RefundEvent)))) == 1


def test_excess_refund_is_recorded_but_never_applied(env):
    oid = env.pay("CUSTOMER_100004", amount=12000)
    _refund(env, oid, "R1", "50.00")
    _refund(env, oid, "R9", "100.00")                              # 50 + 100 > 120
    assert _tx(env, oid).refunded_paise == 5000
    with env.db() as db:
        rf = db.scalar(select(RefundEvent).where(RefundEvent.refund_id == "R9"))
    assert rf.anomaly == "REFUND_EXCEEDS_PAYMENT" and rf.applied is False


def test_pending_or_failed_refund_does_not_reduce_net(env):
    oid = env.pay("CUSTOMER_100004", amount=12000)
    _refund(env, oid, "RP", "20.00", status="PENDING")
    _refund(env, oid, "RF", "20.00", status="TXN_FAILURE")
    assert _tx(env, oid).refunded_paise == 0
    env.fake.refunds[(oid, "RP")]["status"] = "TXN_SUCCESS"                           # later it succeeds
    _refund(env, oid, "RP", "20.00", register=False, extra={"RESPMSG": "done"})
    assert _tx(env, oid).refunded_paise == 2000


def test_refund_for_unconfirmed_or_unknown_payment_is_quarantined(env):
    oid = env.create_order(customer_key="CUSTOMER_100004")["order_id"]                 # never paid
    _refund(env, oid, "RX", "10.00")
    assert _tx(env, oid).refunded_paise == 0
    _refund(env, "PLSNOPE", "RY", "10.00", register=False)
    with env.db() as db:
        assert list(db.scalars(select(RefundEvent))) == []


def test_refund_with_bad_signature_rejected(env):
    oid = env.pay("CUSTOMER_100004", amount=12000)
    r = env.webhook(oid, path=REFUND_PATH, tamper=True, extra={"REFUNDID": "RZ", "REFUNDAMOUNT": "10.00"})
    assert r.status_code == 401 and _tx(env, oid).refunded_paise == 0
