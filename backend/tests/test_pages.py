"""Blueprint page APIs: insights, customer movement/profile, campaign impact, payments overview + search."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import session_scope
from app.demo import scenarios as sc
from app.main import create_app

P1 = Path(__file__).resolve().parents[2] / "PULSE-P1-DATA-ENGINEERING"


@pytest.fixture(scope="module")
def env():
    app = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, demo_enabled=True), create_tables=True)
    with session_scope(app.state.ctx.session_factory) as db:
        for k in ("S1", "S7"):
            sc.build(db, app.state.ctx.settings, sc.SPEC_BY_KEY[k], run_to_completion=True)
    c = TestClient(app)
    h = lambda k: {"Authorization": "Bearer " + c.post("/api/v1/demo/session", json={"scenario": k}).json()["session_token"]}  # noqa: E731
    return c, h("S1"), h("S7")


def test_insights_explain_what_data_why_and_next(env):
    c, h1, _ = env
    out = c.get("/api/v1/insights", headers=h1).json()
    assert out["data_mode"] == "DEMO" and out["window_days"] == 28
    ids = {i["id"] for i in out["items"]}
    assert {"comeback", "sales", "habits", "at_risk"} <= ids
    for i in out["items"]:
        assert i["headline"] and i["how_calculated"] and i["why_it_matters"] and i["next_steps"] and "data" in i
        assert i["evidence_type"] == "DESCRIPTIVE"
    cb = c.get("/api/v1/insights/comeback", headers=h1).json()
    d = cb["data"]
    assert cb["previous"]["value"] == round(d["previous"]["returned"] / d["previous"]["of"], 4)
    assert cb["change"]["value"] == round((cb["current"]["value"] - cb["previous"]["value"]) * 100, 2) or \
        abs(cb["change"]["value"] - (cb["current"]["value"] - cb["previous"]["value"]) * 100) < 0.02
    assert c.get("/api/v1/insights/nope", headers=h1).status_code == 404


def test_insights_refuse_to_invent_when_data_is_thin():
    app = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, demo_enabled=False), create_tables=True)
    c = TestClient(app)
    tok = c.post("/api/v1/auth/register", json={"business_name": "Empty Shop", "email": "e@shop.in",
                                                 "password": "long password 1"}).json()["session_token"]
    h = {"Authorization": "Bearer " + tok}
    items = c.get("/api/v1/insights", headers=h).json()["items"]
    assert items and all(i["status"] == "insufficient" for i in items if i["id"] in ("comeback", "sales"))
    assert all("change" not in i for i in items if i["status"] == "insufficient")
    ov = c.get("/api/v1/payments/overview", headers=h).json()
    assert ov["paytm"]["state"] == "NOT_CONNECTED" and ov["total_received_paise"] == 0 and ov["data_mode"] == "REAL"


def test_customer_movement_profile_and_campaign_impact(env):
    c, h1, h7 = env
    m = c.get("/api/v1/customers/movement", headers=h1).json()
    assert set(m["movement"]) == {"new", "reactivated", "retained", "at_risk"} and m["definitions"]
    lst = c.get("/api/v1/customers", headers=h1).json()["items"]
    assert all("status" in x and "payments" in x for x in lst)
    key = lst[0]["customer_key"]
    pr = c.get(f"/api/v1/customers/{key}/profile", headers=h1).json()
    assert pr["customer_key"] == key and pr["activity"] and "names" in pr["note"]
    assert c.get(f"/api/v1/customers/{key}/profile", headers=h7).status_code == 404     # other tenant
    imp = c.get("/api/v1/customers/campaign-impact", headers=h1).json()
    assert imp["campaign"]["verdict"] == "KEEP" and imp["reactivated"] > 0 and imp["lift_pp"]["ci95_low"] > 0
    assert c.get("/api/v1/customers/campaign-impact", headers=h7).json()["campaign"] is None


def test_payments_overview_labels_simulation_and_search_works(env):
    c, h1, h7 = env
    ov = c.get("/api/v1/payments/overview", headers=h7, params={"days": 60}).json()
    assert ov["paytm"]["state"] == "SIMULATED" and "not connected to Paytm" in ov["paytm"]["label"]
    assert ov["failed"] >= 1 and ov["pending"] >= 1 and ov["simulated"] is True
    assert sum(d["amount_paise"] for d in ov["daily"]) == ov["total_received_paise"]
    one = c.get("/api/v1/payments", headers=h7, params={"limit": 1}).json()["items"][0]
    found = c.get("/api/v1/payments", headers=h7, params={"q": one["provider_txn_id"][-6:]}).json()["items"]
    assert any(i["id"] == one["id"] for i in found)
    assert c.get("/api/v1/payments", headers=h1, params={"q": one["provider_txn_id"]}).json()["total"] == 0


def test_demo_reset_works_after_someone_signed_in():
    """Regression: reset used to fail (FK) once a demo session/user existed."""
    app = create_app(Settings(database_url="sqlite://", p1_project_dir=P1, demo_enabled=True), create_tables=True)
    c = TestClient(app)
    tok = c.post("/api/v1/demo/session", json={"scenario": "S7"}).json()["session_token"]
    assert c.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + tok}).status_code == 200
    assert c.post("/api/v1/demo/reset").status_code == 200
    assert c.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + tok}).status_code == 401   # old demo session gone
    assert c.post("/api/v1/demo/session", json={"scenario": "S7"}).status_code == 200
