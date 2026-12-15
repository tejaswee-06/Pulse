"""ONE connected system: load P1's real outputs into the database, prove parity with P1's own files, then push a
verified Paytm payment through to the same P1 customer. Uses the real P1 data in ../PULSE-P1-DATA-ENGINEERING."""
import hashlib
import json
import time
from datetime import date

import pandas as pd
import pytest
from sqlalchemy import func, select

from app.config import PAYTM_HOSTS, Settings
from app.database import Base, make_engine, make_session_factory, session_scope
from app.integrations.paytm.client import PaytmClient, PaytmCredentials
from app.main import create_app
from app.models import Customer, CustomerPaymentSummary, Merchant, PaymentTransaction
from app.services.seed import create_api_key, ensure_paytm_connection, seed_from_p1
from conftest import FakePaytm, MERCHANT_KEY, MID_A, P1_DIR, ist_now_str

PROC, SEG = P1_DIR / "data" / "processed", P1_DIR / "data" / "segments"
P1_FILES = sorted(list(PROC.glob("*.csv")) + list(SEG.glob("*.csv")) + list(SEG.glob("*.json")))

pytestmark = pytest.mark.skipif(not (PROC / "purchase_ledger.csv").is_file(), reason="P1 outputs not generated")


def _sha(paths):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


@pytest.fixture(scope="module")
def seeded():
    settings = Settings(database_url="sqlite://", p1_project_dir=P1_DIR, paytm_mid=MID_A,
                        paytm_callback_url="https://api.example.com/cb", admin_token="adm")
    before = _sha(P1_FILES)
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    sf = make_session_factory(engine)
    t0 = time.time()
    with session_scope(sf) as db:
        counts = seed_from_p1(db, settings)
    elapsed = time.time() - t0
    return dict(settings=settings, sf=sf, engine=engine, counts=counts, before=before, elapsed=elapsed)


def test_seed_counts_match_p1_files_and_p1_files_are_untouched(seeded):
    led = pd.read_csv(PROC / "purchase_ledger.csv")
    cust = pd.read_csv(PROC / "customers_clean.csv")
    mer = pd.read_csv(PROC / "merchants_clean.csv")
    c = seeded["counts"]
    assert (c["merchants"], c["customers"], c["transactions"]) == (len(mer), len(cust), len(led))
    assert c["summaries"] == len(cust)
    with seeded["sf"]() as db:
        assert db.scalar(select(func.count()).select_from(PaymentTransaction)) == len(led)
        ids = set(db.scalars(select(PaymentTransaction.provider_txn_id)))
        assert ids == set(led.transaction_id)                              # original TXN_######## ids preserved
        keys = set(db.execute(select(Customer.merchant_id, Customer.customer_key)).all())
        assert keys == set(zip(cust.merchant_id, cust.customer_id))        # original CUSTOMER_###### keys preserved
    assert _sha(P1_FILES) == seeded["before"]                              # P1 outputs byte-identical after seeding
    print(f"seed took {seeded['elapsed']:.1f}s for {len(led)} ledger rows / {len(cust)} customers")


def test_db_segments_equal_p1_customer_segments(seeded):
    expected = pd.read_csv(SEG / "customer_segments.csv").set_index(["merchant_id", "customer_id"])
    with seeded["sf"]() as db:
        got = {(s.merchant_id, s.customer_key): s for s in db.scalars(select(CustomerPaymentSummary))}
    assert len(got) == len(expected)
    bad = [(k, row.segment_key, got[k].segment_key) for k, row in expected.iterrows()
           if got[k].segment_key != row.segment_key or got[k].segment_id != row.segment_id]
    assert bad == [], bad[:5]


def test_db_counts_and_money_equal_p1_ledger(seeded):
    led = pd.read_csv(PROC / "purchase_ledger.csv")
    q = led[led.is_qualifying]
    exp = q.groupby(["merchant_id", "customer_id"]).agg(n=("transaction_id", "count"), gross=("gross_paise", "sum"),
                                                         net=("net_paise", "sum"))
    with seeded["sf"]() as db:
        got = {(s.merchant_id, s.customer_key): s for s in db.scalars(select(CustomerPaymentSummary))}
    for (m, c), r in exp.iterrows():
        s = got[(m, c)]
        assert (s.successful_payment_count, s.gross_paid_paise, s.net_paid_paise) == (r.n, r.gross, r.net), (m, c)
    no_purchase = [k for k in got if k not in exp.index]
    assert all(got[k].successful_payment_count == 0 and got[k].net_paid_paise == 0 for k in no_purchase)


def test_db_first_and_last_purchase_dates_equal_p1_ledger(seeded):
    led = pd.read_csv(PROC / "purchase_ledger.csv")
    q = led[led.is_qualifying].assign(ts=lambda d: pd.to_datetime(d.purchase_timestamp, utc=True))
    exp = q.groupby(["merchant_id", "customer_id"]).ts.agg(["min", "max"])
    with seeded["sf"]() as db:
        got = {(s.merchant_id, s.customer_key): s for s in db.scalars(select(CustomerPaymentSummary))}
    for (m, c), r in exp.iterrows():
        assert pd.Timestamp(got[(m, c)].first_paid_at) == r["min"] and pd.Timestamp(got[(m, c)].last_paid_at) == r["max"]


def test_seed_is_idempotent(seeded):
    with session_scope(seeded["sf"]) as db:
        again = seed_from_p1(db, seeded["settings"])
    assert (again["merchants"], again["customers"], again["transactions"]) == (0, 0, 0)
    with seeded["sf"]() as db:
        assert db.scalar(select(func.count()).select_from(Customer)) == 4200


def test_live_verified_payment_updates_the_same_p1_customer(monkeypatch):
    """Full path on real P1 data: LAPSED customer -> create order -> signed webhook -> Paytm status verified ->
    same CUSTOMER_###### gets +1 purchase, new dates/spend and a new segment. Paytm itself is the test double."""
    monkeypatch.setenv("PAYTM_MERCHANT_KEY", MERCHANT_KEY)
    settings = Settings(database_url="sqlite://", p1_project_dir=P1_DIR, paytm_mid=MID_A, paytm_merchant_key=MERCHANT_KEY,
                        paytm_callback_url="https://api.example.com/cb", frontend_url="https://pulse.example.com")
    fake = FakePaytm(keys={MID_A: MERCHANT_KEY})

    def factory(conn):
        return PaytmClient(PaytmCredentials(conn.mid, MERCHANT_KEY, conn.website_name, PAYTM_HOSTS[conn.environment]),
                           transport=fake)

    app = create_app(settings, client_factory=factory, create_tables=True)
    ctx = app.state.ctx
    with session_scope(ctx.session_factory) as db:
        seed_from_p1(db, settings)
        ensure_paytm_connection(db, settings)
        key = create_api_key(db, "MERCHANT_001", "t")
    from fastapi.testclient import TestClient
    client, h = TestClient(app), {"X-Pulse-Api-Key": key}

    seg = pd.read_csv(SEG / "customer_segments.csv")
    lapsed = seg[(seg.merchant_id == "MERCHANT_001") & (seg.segment_key == "LAPSED")].customer_id.iloc[0]
    led = pd.read_csv(PROC / "purchase_ledger.csv")
    hist = led[(led.customer_id == lapsed) & led.is_qualifying]
    other = seg[(seg.merchant_id == "MERCHANT_001") & (seg.segment_key == "REGULAR")].customer_id.iloc[0]
    other_before = client.get(f"/api/v1/customers/{other}/payments", headers=h).json()["summary"]

    before = client.get(f"/api/v1/customers/{lapsed}/payments", headers=h).json()
    assert before["summary"]["segment_key"] == "LAPSED" and before["summary"]["successful_payment_count"] == len(hist)
    assert before["summary"]["eligibility_status"] in ("ELIGIBLE", "INELIGIBLE")     # P1 eligibility rules reused
    assert {p["provider_txn_id"] for p in before["payments"]} == set(hist.transaction_id) | set(
        led[(led.customer_id == lapsed) & ~led.is_qualifying].transaction_id)

    r = client.post("/api/v1/payments/create-order", json={"amount_paise": 25000, "customer_key": lapsed}, headers=h)
    assert r.status_code == 201, r.text
    oid = r.json()["order_id"]
    # the browser/callback path alone never marks it paid:
    assert client.get(f"/api/v1/payments/orders/{oid}", headers=h).json()["verified_status"] == "PENDING"
    fake.settle(oid, "TXN_SUCCESS", "2026112911121280010016999999999")
    from app.integrations.paytm.checksum import generate_signature
    p = {"MID": MID_A, "ORDERID": oid, "TXNID": "2026112911121280010016999999999", "TXNAMOUNT": "250.00",
         "CURRENCY": "INR", "STATUS": "TXN_SUCCESS", "TXNDATE": ist_now_str()}
    p["CHECKSUMHASH"] = generate_signature(dict(p), MERCHANT_KEY)
    assert client.post("/api/v1/webhooks/paytm/payment-status", data=p).status_code == 200

    after = client.get(f"/api/v1/customers/{lapsed}/payments", headers=h).json()
    s = after["summary"]
    assert s["successful_payment_count"] == len(hist) + 1 and s["live_payment_count"] == 1
    assert s["gross_paid_paise"] == int(hist.gross_paise.sum()) + 25000
    assert s["segment_key"] != "LAPSED" and s["lifecycle_label"] == "REACTIVATED"
    assert s["recency_days"] in (0, 1) and s["last_paid_at"] > before["summary"]["last_paid_at"]
    assert s["first_paid_at"] == before["summary"]["first_paid_at"]                 # first purchase unchanged
    assert len(after["payments"]) == len(before["payments"]) + 1
    assert client.get(f"/api/v1/customers/{other}/payments", headers=h).json()["summary"] == other_before
    # replays still do not double count
    for _ in range(3):
        client.post("/api/v1/webhooks/paytm/payment-status", data=p)
    assert client.get(f"/api/v1/customers/{lapsed}/payments", headers=h).json()["summary"][
        "successful_payment_count"] == len(hist) + 1
