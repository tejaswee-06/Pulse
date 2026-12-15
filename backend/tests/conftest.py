"""Test harness: in-memory DB, a fake Paytm server that signs like the real one, helpers to sign webhooks."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.config import PAYTM_HOSTS, Settings  # noqa: E402
from app.context import default_client_factory  # noqa: E402
from app.database import Base, make_engine, make_session_factory, session_scope, utcnow  # noqa: E402
from app.integrations.paytm.checksum import compact_json, generate_signature  # noqa: E402
from app.integrations.paytm.client import PaytmClient, PaytmCredentials, paise_to_amount_str  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (Customer, Merchant, MerchantPaytmConnection, PaymentTransaction)  # noqa: E402
from app.services.customers import recompute_all_summaries  # noqa: E402
from app.services.seed import create_api_key  # noqa: E402

def ist_now_str(minutes_ago: int = 0) -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return (datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S.0")


MERCHANT_KEY = "abcdefghijklmnop"          # fake 16-char staging key (tests only)
OTHER_KEY = "ZYXWVUTSRQPONMLK"
MID_A, MID_B = "TESTMID_A_0001", "TESTMID_B_0001"
P1_DIR = BACKEND.parent / "PULSE-P1-DATA-ENGINEERING"


@dataclass
class FakePaytm:
    """Stands in for securestage.paytmpayments.com: initiate + status + refund-status, with signed responses."""
    keys: dict[str, str]                                   # mid -> merchant key
    orders: dict[str, dict] = field(default_factory=dict)  # order_id -> {mid, amount, status, txn_id, ...}
    refunds: dict[tuple[str, str], dict] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    down: bool = False
    fail_initiate: bool = False
    on_initiate: object = None
    default_json_style: bool = False                       # sign over json.dumps() default spacing instead
    sign_keys: dict[str, str] = field(default_factory=dict)   # mid -> key used to sign RESPONSES (forgery tests)

    def post(self, url: str, data: str, timeout: int):
        path = urlparse(url).path
        self.calls.append((path, data))
        if self.down:
            import requests
            raise requests.ConnectionError("down")
        req = json.loads(data)
        body = req["body"]
        mid = body["mid"]
        key = self.keys[mid]
        # the signature on the REQUEST must verify over the exact body substring we were sent
        from app.integrations.paytm.checksum import verify_signature
        raw_body = data[len('{"body":'):data.index(',"head"')]
        assert verify_signature(raw_body, key, req["head"]["signature"]), "request signature invalid"
        key = self.sign_keys.get(mid, key)                 # responses may be signed with a different (wrong) key
        if path.endswith("/initiateTransaction"):
            if self.on_initiate:
                self.on_initiate(body)
            if self.fail_initiate:
                return 200, self._sign({"resultInfo": {"resultStatus": "F", "resultCode": "1007",
                                                       "resultMsg": "Missing mandatory element"}}, key)
            self.orders[body["orderId"]] = {"mid": mid, "amount": body["txnAmount"]["value"], "status": "PENDING",
                                            "txn_id": None, "bank_txn_id": None, "mode": "UPI"}
            return 200, self._sign({"resultInfo": {"resultStatus": "S", "resultCode": "0000",
                                                   "resultMsg": "Success"}, "txnToken": "tok_" + body["orderId"]}, key)
        if path.endswith("/v3/order/status"):
            o = self.orders.get(body["orderId"])
            if o is None or o["mid"] != mid:
                return 200, self._sign({"resultInfo": {"resultStatus": "NO_RECORD_FOUND", "resultCode": "311",
                                                       "resultMsg": "No Record Found"}}, key)
            out = {"resultInfo": {"resultStatus": o["status"], "resultCode": "01", "resultMsg": "msg"},
                   "txnId": o["txn_id"], "bankTxnId": o["bank_txn_id"], "orderId": body["orderId"], "mid": mid,
                   "txnAmount": o.get("report_amount", o["amount"]), "paymentMode": o["mode"],
                   "txnDate": o.get("txn_date") or ist_now_str()}
            return 200, self._sign(out, key)
        if path.endswith("/v2/refund/status"):
            r = self.refunds.get((body["orderId"], body["refId"]))
            if r is None:
                return 200, self._sign({"resultInfo": {"resultStatus": "TXN_FAILURE", "resultCode": "601",
                                                       "resultMsg": "no refund"}}, key)
            return 200, self._sign({"resultInfo": {"resultStatus": r["status"], "resultCode": "10",
                                                   "resultMsg": "ok"}, "orderId": body["orderId"], "mid": mid,
                                    "refundId": body["refId"], "refundAmount": r["amount"]}, key)
        raise AssertionError(f"unexpected path {path}")

    def _sign(self, body: dict, key: str) -> str:
        body_str = json.dumps(body) if self.default_json_style else compact_json(body)
        sig = generate_signature(body_str, key)
        return f'{{"head":{{"responseTimestamp":"1","version":"v1","signature":"{sig}"}},"body":{body_str}}}'

    # scenario helpers ------------------------------------------------------------------------------------
    def settle(self, order_id: str, status: str, txn_id: str | None = None, **extra):
        o = self.orders[order_id]
        o["status"] = status
        o["txn_id"] = txn_id or f"2026112911121280010016{abs(hash(order_id)) % 10**9:09d}"
        o["bank_txn_id"] = "BANK" + o["txn_id"][-6:]
        o.update(extra)
        return o["txn_id"]


@dataclass
class Env:
    client: TestClient
    ctx: object
    fake: FakePaytm
    keys: dict[str, str]                 # merchant_id -> pulse api key
    published: list = field(default_factory=list)

    def h(self, merchant="MERCHANT_001"):
        return {"X-Pulse-Api-Key": self.keys[merchant]}

    def create_order(self, merchant="MERCHANT_001", **body):
        body.setdefault("amount_paise", 12000)
        r = self.client.post("/api/v1/payments/create-order", json=body, headers=self.h(merchant))
        assert r.status_code == 201, r.text
        return r.json()

    def webhook(self, order_id, *, status="TXN_SUCCESS", amount="120.00", mid=MID_A, key=MERCHANT_KEY,
                txn_id="TXNID-1", path="/api/v1/webhooks/paytm/payment-status", extra=None, tamper=False,
                checksum=True):
        params = {"MID": mid, "ORDERID": order_id, "TXNID": txn_id, "TXNAMOUNT": amount, "CURRENCY": "INR",
                  "STATUS": status, "RESPCODE": "01", "RESPMSG": "Txn Success", "PAYMENTMODE": "UPI",
                  "BANKTXNID": "B1", "TXNDATE": ist_now_str(), **(extra or {})}
        if checksum:
            params["CHECKSUMHASH"] = generate_signature({k: v for k, v in params.items()}, key)
        if tamper:
            params["TXNAMOUNT"] = "1.00"
        return self.client.post(path, data=params)

    def payments(self, merchant="MERCHANT_001", **q):
        r = self.client.get("/api/v1/payments", params=q, headers=self.h(merchant))
        assert r.status_code == 200, r.text
        return r.json()

    def customer(self, key, merchant="MERCHANT_001"):
        r = self.client.get(f"/api/v1/customers/{key}/payments", headers=self.h(merchant))
        assert r.status_code == 200, r.text
        return r.json()

    def db(self):
        return self.ctx.session_factory()

    def order_view(self, order_id, merchant="MERCHANT_001"):
        return self.client.get(f"/api/v1/payments/orders/{order_id}", headers=self.h(merchant))

    def pay(self, customer=None, amount=12000, txn_id=None, merchant="MERCHANT_001", status="TXN_SUCCESS", **order_kw):
        """Create an order, let the fake Paytm settle it, deliver the signed webhook. Returns the order id."""
        if customer:
            order_kw["customer_key"] = customer
        o = self.create_order(merchant=merchant, amount_paise=amount, **order_kw)
        oid = o["order_id"]
        txn_id = txn_id or f"TXN-{oid}"
        self.fake.settle(oid, status, txn_id)
        mid, key = (MID_A, MERCHANT_KEY) if merchant == "MERCHANT_001" else (MID_B, OTHER_KEY)
        r = self.webhook(oid, status=status, amount=f"{amount // 100}.{amount % 100:02d}", mid=mid, key=key,
                         txn_id=txn_id)
        assert r.status_code == 200, r.text
        return oid


def _seed_small(db, settings):
    now = utcnow()
    for mid, name in (("MERCHANT_001", "Sweet Shop"), ("MERCHANT_002", "Bakery")):
        db.add(Merchant(merchant_id=mid, name=name, category="X", timezone="Asia/Kolkata", is_synthetic=True))
    db.flush()
    cust = {"MERCHANT_001": ["CUSTOMER_100001", "CUSTOMER_100002", "CUSTOMER_100003", "CUSTOMER_100004",
                             "CUSTOMER_100005"],
            "MERCHANT_002": ["CUSTOMER_200001"]}
    for m, keys in cust.items():
        for k in keys:
            db.add(Customer(merchant_id=m, customer_key=k, consent_status="GRANTED", opt_out_status="NOT_OPTED_OUT",
                            customer_status="ACTIVE", customer_dq_flag="OK", is_synthetic=True))
    db.flush()

    def hist(m, c, days_ago, n, amt=10000):
        for i in range(n):
            t = now - timedelta(days=days_ago + i)
            db.add(PaymentTransaction(merchant_id=m, customer_key=c, source="P1_HISTORY", provider="P1_SYNTHETIC",
                                      provider_txn_id=f"TXN_{m[-3:]}{c[-3:]}{days_ago}{i}", amount_paise=amt,
                                      verified_status="SUCCESS", txn_at=t, is_qualifying=True, is_synthetic=True))
    hist("MERCHANT_001", "CUSTOMER_100001", 2, 4)         # >=4 in last 90d, recent  -> REGULAR
    hist("MERCHANT_001", "CUSTOMER_100002", 100, 1)       # long ago                  -> LAPSED
    hist("MERCHANT_001", "CUSTOMER_100003", 5, 1)         # one recent purchase       -> OCCASIONAL
    # CUSTOMER_100004 / 100005: no history
    hist("MERCHANT_002", "CUSTOMER_200001", 3, 1)
    db.flush()
    for m in ("MERCHANT_001", "MERCHANT_002"):
        recompute_all_summaries(db, settings, m)
    db.add(MerchantPaytmConnection(merchant_id="MERCHANT_001", mid=MID_A, environment="staging",
                                   secret_reference="env:T_KEY_A", website_name="WEBSTAGING", status="ACTIVE"))
    db.add(MerchantPaytmConnection(merchant_id="MERCHANT_002", mid=MID_B, environment="staging",
                                   secret_reference="env:T_KEY_B", website_name="WEBSTAGING", status="ACTIVE"))
    db.flush()
    return {m: create_api_key(db, m, "test") for m in ("MERCHANT_001", "MERCHANT_002")}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("T_KEY_A", MERCHANT_KEY)
    monkeypatch.setenv("T_KEY_B", OTHER_KEY)
    settings = Settings(paytm_mid=MID_A, paytm_merchant_key=MERCHANT_KEY, paytm_callback_url="https://api.example.com/cb",
                        database_url="sqlite://", p1_project_dir=P1_DIR, admin_token="adm-secret",
                        frontend_url="https://pulse.example.com")
    fake = FakePaytm(keys={MID_A: MERCHANT_KEY, MID_B: OTHER_KEY})

    def factory(conn):
        key = os.environ["T_KEY_A" if conn.mid == MID_A else "T_KEY_B"]
        return PaytmClient(PaytmCredentials(conn.mid, key, conn.website_name, PAYTM_HOSTS[conn.environment]),
                           transport=fake)

    app = create_app(settings, client_factory=factory, create_tables=True)
    ctx = app.state.ctx
    with session_scope(ctx.session_factory) as db:
        keys = _seed_small(db, settings)
    e = Env(TestClient(app), ctx, fake, keys)
    real_publish = ctx.broker.publish

    def spy(merchant_id, event_type, data):
        e.published.append((merchant_id, event_type, data))
        return real_publish(merchant_id, event_type, data)
    ctx.broker.publish = spy
    return e
