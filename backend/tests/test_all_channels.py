from __future__ import annotations

import hashlib
import hmac
import json
from datetime import timedelta

from sqlalchemy import func, select

from app.database import utcnow
from app.models import (CampaignAssignment, OrderPaymentAllocation, PaymentTransaction, Product,
                        ProviderConnection, ProviderEvent, ReconciliationIssue, SalesOrder, SalesOrderItem, PaymentOrder, Customer)
from app.schemas import SalesOrderIn
from app.services.all_channels import ingest_payment
from app.services.sales import create_sales_order, product_campaign_impact, customer_campaign_cohorts, product_demand_outlook
from app.services.statements import import_statement


def _connection(db, merchant="MERCHANT_001", *, provider="HDFC", channel="STATEMENT",
                access="REPORT_IMPORT", secret=None):
    conn = ProviderConnection(merchant_id=merchant, provider=provider, channel=channel,
                              connection_name=f"{provider} {channel}", external_account_id="ACCT-1",
                              environment="production", terminal_id="TERM-1", outlet_id="OUTLET-1",
                              access_mode=access, secret_reference=secret, authorisation_ref="merchant-consent-001",
                              status="ACTIVE")
    db.add(conn); db.flush()
    return conn


def _sales_order(db, *, external_ref, customer="CUSTOMER_100004", status="OPEN", campaign=None,
                 arm=None, order_at=None, quantity=1, sku="SKU-SWEET", cogs=400):
    merchant = db.get(__import__("app.models", fromlist=["Merchant"]).Merchant, "MERCHANT_001")
    payload = SalesOrderIn.model_validate({
        "external_order_ref": external_ref, "customer_key": customer,
        "order_at": (order_at or utcnow()).isoformat(), "status": status,
        "campaign_id": campaign, "assignment_arm": arm,
        "items": [{"sku": sku, "name": "Kaju Katli", "category": "Sweets", "quantity": quantity,
                   "unit_price_paise": 1000, "unit_cogs_paise": cogs}],
    })
    return create_sales_order(db, merchant, payload, source="MERCHANT_POS")


def test_statement_import_links_customer_from_invoice_and_is_idempotent(env):
    db = env.db()
    try:
        conn = _connection(db)
        invoice = _sales_order(db, external_ref="BILL-2026-001", customer="CUSTOMER_100004")
        db.commit()
        csv_bytes = (
            "provider_txn_id,status,txn_at,amount_paise,external_order_ref,payment_mode\n"
            f"BANK-TXN-1,SUCCESS,2026-11-28T12:00:00+05:30,1000,{invoice.external_order_ref},UPI\n"
        ).encode()
        first = import_statement(db, env.ctx.settings, conn, "paytm-settlement.csv", csv_bytes)
        db.commit()
        assert first["accepted"] == 1 and first["rejected"] == 0
        tx = db.scalar(select(PaymentTransaction).where(PaymentTransaction.provider_txn_id == "BANK-TXN-1"))
        assert tx.customer_key == "CUSTOMER_100004"
        assert tx.verification_level == "AUTHORITATIVE_REPORT"
        assert tx.data_freshness == "BATCH"
        # Exact same upload is rejected as a duplicate file, without creating more ledger rows.
        second = import_statement(db, env.ctx.settings, conn, "paytm-settlement.csv", csv_bytes)
        assert second["duplicate_file"] is True
        assert db.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.provider_txn_id == "BANK-TXN-1")) == 1
    finally:
        db.close()


def test_bad_statement_row_does_not_rollback_good_rows(env):
    db = env.db()
    try:
        conn = _connection(db)
        db.commit()
        content = (
            "provider_txn_id,status,txn_at,amount_paise,customer_key\n"
            "GOOD-1,SUCCESS,2026-11-28T12:00:00+05:30,1200,CUSTOMER_100004\n"
            "BAD-1,SUCCESS,2026-11-28T12:01:00+05:30,,CUSTOMER_100004\n"
            "GOOD-2,SUCCESS,2026-11-28T12:02:00+05:30,1400,CUSTOMER_100005\n"
        ).encode()
        result = import_statement(db, env.ctx.settings, conn, "mixed.csv", content)
        db.commit()
        assert (result["accepted"], result["rejected"], result["rows"]) == (2, 1, 3)
        ids = set(db.scalars(select(PaymentTransaction.provider_txn_id).where(
            PaymentTransaction.provider_txn_id.in_(["GOOD-1", "BAD-1", "GOOD-2"]))))
        assert ids == {"GOOD-1", "GOOD-2"}
    finally:
        db.close()


def test_split_tender_updates_invoice_paid_only_after_full_allocation(env):
    db = env.db()
    try:
        conn = _connection(db, provider="BANK_ACQUIRER", channel="UPI_ACQUIRER")
        invoice = _sales_order(db, external_ref="SPLIT-1", status="OPEN", quantity=1)
        # Order total is 1,000 paise. A first partial tender cannot mark it PAID.
        first, created1 = ingest_payment(db, env.ctx.settings, conn, provider_txn_id="UPI-PART-1",
                                         amount_paise=300, status="SUCCESS", txn_at=utcnow(),
                                         external_order_ref="SPLIT-1")
        assert created1 is True
        assert invoice.status == "PARTIALLY_PAID"
        second, created2 = ingest_payment(db, env.ctx.settings, conn, provider_txn_id="CARD-PART-2",
                                          amount_paise=700, status="SUCCESS", txn_at=utcnow(),
                                          external_order_ref="SPLIT-1")
        assert created2 is True
        db.flush()
        assert invoice.status == "PAID"
        assert db.scalar(select(func.sum(OrderPaymentAllocation.allocated_paise)).where(
            OrderPaymentAllocation.sales_order_id == invoice.sales_order_id)) == 1000
    finally:
        db.close()


def test_unmatched_payment_is_not_assigned_an_invented_customer(env):
    db = env.db()
    try:
        conn = _connection(db, provider="ICICI", channel="UPI_ACQUIRER")
        tx, created = ingest_payment(db, env.ctx.settings, conn, provider_txn_id="ANON-UPI-1",
                                     amount_paise=5000, status="SUCCESS", txn_at=utcnow())
        db.flush()
        assert created is True
        assert tx.customer_key is None
        assert tx.is_qualifying is True  # payment is real; it is simply not customer-attributed
    finally:
        db.close()


def test_signed_provider_invalid_event_id_cannot_poison_valid_delivery(env, monkeypatch):
    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "a-test-secret")
    db = env.db()
    try:
        conn = _connection(db, provider="BANK_ACQUIRER", channel="UPI_ACQUIRER",
                           access="WEBHOOK", secret="env:BANK_WEBHOOK_SECRET")
        db.commit()
        payload = {"event_id": "BANK-EVENT-1", "event_type": "PAYMENT_STATUS",
                   "provider_txn_id": "BANK-TXN-EVENT-1", "amount_paise": 5500,
                   "currency": "INR", "status": "SUCCESS", "txn_at": "2026-11-28T12:00:00+05:30",
                   "payment_mode": "UPI"}
        raw = json.dumps(payload, separators=(",", ":")).encode()
        bad = env.client.post(f"/api/v1/webhooks/connections/{conn.id}", content=raw,
                              headers={"Content-Type": "application/json", "X-Pulse-Signature": "0" * 64})
        assert bad.status_code == 401
        db.expire_all()
        assert db.scalar(select(func.count()).select_from(ProviderEvent).where(
            ProviderEvent.connection_id == conn.id)) == 0
        valid_sig = hmac.new(b"a-test-secret", raw, hashlib.sha256).hexdigest()
        good = env.client.post(f"/api/v1/webhooks/connections/{conn.id}", content=raw,
                               headers={"Content-Type": "application/json", "X-Pulse-Signature": valid_sig})
        assert good.status_code == 200, good.text
        assert good.json()["verified_status"] == "SUCCESS"
        assert db.scalar(select(func.count()).select_from(ProviderEvent).where(
            ProviderEvent.connection_id == conn.id)) == 1
    finally:
        db.close()


def test_product_campaign_lift_includes_unexposed_holdout_invoices(env):
    db = env.db()
    try:
        now = utcnow()
        campaign_id = "DIWALI-2026"
        # The treatment order is campaign-tagged; the holdout order is intentionally not.
        treatment = "CUSTOMER_100001"  # existing regular buyer
        holdout = "CUSTOMER_100002"    # lapsed buyer
        baseline = _sales_order(db, external_ref="BASELINE-1", customer=treatment,
                                status="PAID", order_at=now - timedelta(days=10), quantity=10)
        db.add_all([
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign_id,
                               customer_key=treatment, arm="TREATMENT", assigned_at=now - timedelta(days=6)),
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign_id,
                               customer_key=holdout, arm="HOLDOUT", assigned_at=now - timedelta(days=6)),
        ])
        _sales_order(db, external_ref="TREATMENT-1", customer=treatment, status="PAID",
                     campaign=campaign_id, arm="TREATMENT", order_at=now - timedelta(days=2), quantity=4)
        _sales_order(db, external_ref="HOLDOUT-1", customer=holdout, status="PAID",
                     campaign=None, arm=None, order_at=now - timedelta(days=2), quantity=2)
        db.commit()
        result = product_campaign_impact(db, "MERCHANT_001", campaign_id,
                                         now - timedelta(days=5), now + timedelta(days=1),
                                         lookback_days=30, min_customers_per_arm=1)
        item = next(x for x in result["items"] if x["sku"] == "SKU-SWEET")
        assert item["campaign_units"] == 4
        assert item["treatment_customers"] == 1
        assert item["holdout_customers"] == 1
        assert item["evidence_type"] == "HOLDOUT_COMPARISON"
        assert item["holdout_adjusted_unit_lift_percent"] == 100.0
    finally:
        db.close()


def test_sales_order_validation_and_product_catalogue_is_merchant_scoped(env):
    db = env.db()
    try:
        invoice = _sales_order(db, external_ref="PRODUCT-1", customer="CUSTOMER_100004", status="PAID")
        db.flush()
        product = db.get(Product, ("MERCHANT_001", "SKU-SWEET"))
        assert product.name == "Kaju Katli"
        assert db.scalar(select(func.count()).select_from(SalesOrderItem).where(
            SalesOrderItem.sales_order_id == invoice.sales_order_id)) == 1
        assert db.get(Product, ("MERCHANT_002", "SKU-SWEET")) is None
    finally:
        db.close()


def test_customer_campaign_cohorts_split_new_regular_and_reactivated_with_holdout(env):
    db = env.db()
    try:
        now = utcnow()
        campaign = "COHORT-CAMPAIGN"
        db.add_all([
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100001", arm="TREATMENT", assigned_at=now - timedelta(days=5)),
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100002", arm="HOLDOUT", assigned_at=now - timedelta(days=5)),
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100003", arm="TREATMENT", assigned_at=now - timedelta(days=5)),
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100004", arm="TREATMENT", assigned_at=now - timedelta(days=5)),
        ])
        # Holdout invoice is intentionally untagged, but must still be counted in the experiment.
        experiment_start = now + timedelta(seconds=1)
        experiment_order_at = now + timedelta(seconds=2)
        _sales_order(db, external_ref="COHORT-REGULAR", customer="CUSTOMER_100001",
                     status="PAID", order_at=experiment_order_at, campaign=campaign, quantity=2)
        _sales_order(db, external_ref="COHORT-LAPSED", customer="CUSTOMER_100002",
                     status="PAID", order_at=experiment_order_at, campaign=None, quantity=1)
        _sales_order(db, external_ref="COHORT-OCCASIONAL", customer="CUSTOMER_100003",
                     status="PAID", order_at=experiment_order_at, campaign=campaign, quantity=1)
        _sales_order(db, external_ref="COHORT-NEW", customer="CUSTOMER_100004",
                     status="PAID", order_at=experiment_order_at, campaign=campaign, quantity=1)
        db.commit()
        result = customer_campaign_cohorts(db, "MERCHANT_001", campaign,
                                           experiment_start, now + timedelta(days=1), env.ctx.settings)
        assert result["experiment_arms"]["TREATMENT"]["unique_customers"] == 3
        assert result["experiment_arms"]["HOLDOUT"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["TREATMENT"]["REGULAR_CUSTOMER"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["TREATMENT"]["OCCASIONAL_CUSTOMER"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["TREATMENT"]["NEW_TO_OBSERVED_HISTORY"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["HOLDOUT"]["REACTIVATED"]["unique_customers"] == 1
    finally:
        db.close()

def test_product_demand_outlook_separates_normal_and_campaign_sales(env):
    db = env.db()
    try:
        now = utcnow()
        _sales_order(db, external_ref="DEMAND-NORMAL", customer="CUSTOMER_100001", status="PAID",
                     order_at=now - timedelta(days=10), quantity=30, campaign=None)
        _sales_order(db, external_ref="DEMAND-CAMPAIGN", customer="CUSTOMER_100001", status="PAID",
                     order_at=now - timedelta(days=2), quantity=10, campaign="DIWALI")
        result = product_demand_outlook(db, "MERCHANT_001", now - timedelta(days=5), now + timedelta(days=1),
                                        lookback_days=30, forecast_days=14)
        row = next(x for x in result["items"] if x["sku"] == "SKU-SWEET")
        assert row["campaign_units_observed"] == 10
        assert row["normal_units_observed"] == 30
        assert row["naive_normal_run_rate_estimate_next_period_units"] >= 0
        assert result["method"] == "DETERMINISTIC_HISTORICAL_RUN_RATE_NOT_ML"
    finally:
        db.close()

def test_payment_list_exposes_provider_channel_and_verification_metadata(env):
    db = env.db()
    try:
        conn = _connection(db, provider="BANK_ACQUIRER", channel="UPI_ACQUIRER")
        ingest_payment(db, env.ctx.settings, conn, provider_txn_id="META-TXN-1", amount_paise=12500,
                       status="SUCCESS", txn_at=utcnow(), verification_level="PROVIDER_WEBHOOK",
                       data_freshness="NEAR_REAL_TIME")
        db.commit()
        response = env.client.get("/api/v1/payments", params={"source": "PROVIDER_FEED"}, headers=env.h())
        assert response.status_code == 200, response.text
        payment = response.json()["items"][0]
        assert payment["provider"] == "BANK_ACQUIRER"
        assert payment["source_channel"] == "UPI_ACQUIRER"
        assert payment["verification_level"] == "PROVIDER_WEBHOOK"
        assert payment["data_freshness"] == "NEAR_REAL_TIME"
    finally:
        db.close()


def test_paytm_dynamic_qr_creates_order_specific_qr_for_open_invoice(env, monkeypatch):
    from app.integrations.paytm.qr import PaytmDynamicQRClient, PaytmQRResult
    monkeypatch.setenv("DQR_MERCHANT_KEY", "abcdefghijklmnop")
    db = env.db()
    try:
        conn = ProviderConnection(merchant_id="MERCHANT_001", provider="PAYTM", channel="DYNAMIC_QR",
            connection_name="Paytm DQR staging", external_account_id="TESTMID_A_0001", environment="staging",
            terminal_id="POS-01", access_mode="API", secret_reference="env:DQR_MERCHANT_KEY",
            capabilities={"client_id": "PAYTM-CLIENT-1", "channel_id": "WEB"},
            authorisation_ref="PAYTM-DQR-APPROVAL-REF", status="ACTIVE")
        db.add(conn)
        invoice = _sales_order(db, external_ref="DQR-INVOICE-1", customer="CUSTOMER_100004", status="OPEN", quantity=2)
        db.commit()
        monkeypatch.setattr(PaytmDynamicQRClient, "create_qr", lambda self, **kwargs: PaytmQRResult(
            "QR-001", "upi://pay?pa=merchant@paytm&am=20.00", "BASE64IMAGE", "SUCCESS", "ok", True))
        response = env.client.post("/api/v1/payments/dynamic-qr", headers=env.h(),
                                   json={"sales_order_id": invoice.sales_order_id, "display_name": "Sunita Sweets"})
        assert response.status_code == 201, response.text
        data = response.json()
        assert data["qr_code_id"] == "QR-001" and data["amount_paise"] == 2000
        assert data["verification_state"] == "PENDING_PAYMENT"
        db.expire_all()
        order = db.scalar(select(PaymentOrder).where(PaymentOrder.order_id == data["order_id"]))
        assert order.status == "QR_CREATED" and order.sales_order_id == invoice.sales_order_id
    finally:
        db.close()

def test_stream_token_endpoint_does_not_accept_permanent_key_in_url(env):
    token = env.client.post("/api/v1/payments/stream-token", headers=env.h())
    assert token.status_code == 200, token.text
    assert token.json()["expires_in_seconds"] == 120
    # Permanent API keys are no longer accepted in the EventSource query string.
    legacy = env.client.get("/api/v1/payments/stream", params={"api_key": env.keys["MERCHANT_001"]})
    assert legacy.status_code == 401


def test_paytm_pos_ecr_flow_does_not_mark_accepted_terminal_request_as_paid(env, monkeypatch):
    from app.integrations.paytm.pos import PaytmPOSClient
    from app.models import CustomerPaymentSummary

    monkeypatch.setenv("POS_MERCHANT_KEY", "abcdefghijklmnop")
    db = env.db()
    try:
        conn = ProviderConnection(merchant_id="MERCHANT_001", provider="PAYTM", channel="POS_CARD",
            connection_name="Paytm ECR staging", external_account_id="TESTMID_A_0001", environment="staging",
            terminal_id="POS-01", access_mode="API", secret_reference="env:POS_MERCHANT_KEY",
            capabilities={"channel_id": "RIL", "version": "3.1"},
            authorisation_ref="PAYTM-POS-APPROVAL-REF", status="ACTIVE")
        db.add(conn)
        invoice = _sales_order(db, external_ref="POS-INVOICE-1", customer="CUSTOMER_100004", status="OPEN", quantity=1)
        db.commit()

        monkeypatch.setattr(PaytmPOSClient, "sale", lambda self, **kwargs: {
            "body": {"resultInfo": {"resultStatus": "A"}}, "result_status": "A",
            "result_code": "ACCEPTED_SUCCESS", "result_message": "accepted"})
        initiated = env.client.post("/api/v1/payments/paytm-pos/initiate", headers=env.h(),
                                    json={"sales_order_id": invoice.sales_order_id, "payment_mode": "ALL"})
        assert initiated.status_code == 201, initiated.text
        assert initiated.json()["request_state"] == "POS_ACCEPTED"
        order_id = initiated.json()["order_id"]
        # A terminal accepted the request, but customer has not yet paid.
        before = env.customer("CUSTOMER_100004")["summary"]
        assert before["live_payment_count"] == 0

        monkeypatch.setattr(PaytmPOSClient, "status", lambda self, **kwargs: {
            "body": {"paytmMid": "TESTMID_A_0001", "paytmTid": "POS-01",
                     "merchantTransactionId": order_id, "transactionAmount": "1000",
                     "acquirementId": "PAYTM-ECR-ACQ-0001", "retrievalReferenceNo": "RRN-0001",
                     "payMethod": "UPI"},
            "result_status": "S", "verified_status": "SUCCESS",
            "result_code": "0000", "result_message": "success"})
        verified = env.client.post(f"/api/v1/payments/paytm-pos/{order_id}/verify", headers=env.h())
        assert verified.status_code == 200, verified.text
        assert verified.json()["verified_status"] == "SUCCESS"
        assert verified.json()["verification_level"] == "POS_STATUS_VERIFIED"
        assert verified.json()["source_channel"] == "PAYTM_POS_ECR"
        db.expire_all()
        refreshed = db.get(SalesOrder, invoice.sales_order_id)
        assert refreshed.status == "PAID"
        summary = db.get(CustomerPaymentSummary, ("MERCHANT_001", "CUSTOMER_100004"))
        assert summary.live_payment_count == 1
    finally:
        db.close()


def test_customer_cohorts_use_real_payment_ledger_when_no_invoice_feed_exists(env):
    """PG/QR/card transactions still inform customer cohorts when POS invoice feed is absent."""
    db = env.db()
    try:
        from app.database import utcnow
        now = utcnow()
        campaign = "PAYMENT-ONLY-COHORT"
        db.add_all([
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100001", arm="TREATMENT", assigned_at=now),
            CampaignAssignment(merchant_id="MERCHANT_001", campaign_id=campaign,
                               customer_key="CUSTOMER_100002", arm="HOLDOUT", assigned_at=now),
        ])
        db.commit()
        # There are no SalesOrder records for these payments. Cohorts must use PaymentOrder +
        # verified PaymentTransaction records and the P1 transaction history.
        db.close()
        start, end = now - timedelta(minutes=2), now + timedelta(minutes=5)
        env.pay("CUSTOMER_100001", campaign_id=campaign, assignment_arm="TREATMENT")
        env.pay("CUSTOMER_100002", assignment_arm="HOLDOUT")
        db2 = env.db()
        try:
            result = customer_campaign_cohorts(db2, "MERCHANT_001", campaign, start, end, env.ctx.settings)
        finally:
            db2.close()
        assert result["experiment_arms"]["TREATMENT"]["unique_customers"] == 1
        assert result["experiment_arms"]["HOLDOUT"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["TREATMENT"]["REGULAR_CUSTOMER"]["unique_customers"] == 1
        assert result["cohorts_by_arm"]["HOLDOUT"]["REACTIVATED"]["unique_customers"] == 1
        assert result["payment_transaction_count"] == 2
    finally:
        try:
            db.close()
        except Exception:
            pass



def test_statement_import_creates_customer_from_combined_customer_payment_csv(env):
    db = env.db()
    try:
        conn = _connection(db)
        db.commit()
        content = (
            "provider_txn_id,status,txn_at,amount,customer_key,customer_created_at,"
            "consent_status,opt_out_status,customer_status,acquisition_channel,is_synthetic\n"
            "NOREN-TEST-001,TXN_SUCCESS,2026-11-28T12:00:00+05:30,1299.00,"
            "NOREN_CUST_001,2026-10-01T10:00:00+05:30,GRANTED,NOT_OPTED_OUT,ACTIVE,INSTAGRAM,true\n"
            "NOREN-TEST-002,TXN_SUCCESS,2026-11-29T12:00:00+05:30,1599.00,"
            "NOREN_CUST_001,2026-10-01T10:00:00+05:30,GRANTED,NOT_OPTED_OUT,ACTIVE,INSTAGRAM,true\n"
        ).encode()
        result = import_statement(db, env.ctx.settings, conn, "noren-combined.csv", content)
        db.commit()
        customer = db.get(Customer, (conn.merchant_id, "NOREN_CUST_001"))
        assert result["accepted"] == 2
        assert result["rejected"] == 0
        assert customer is not None
        assert customer.consent_status == "GRANTED"
        assert customer.opt_out_status == "NOT_OPTED_OUT"
        linked = list(db.scalars(select(PaymentTransaction).where(
            PaymentTransaction.merchant_id == conn.merchant_id,
            PaymentTransaction.customer_key == "NOREN_CUST_001")))
        assert len(linked) == 2
    finally:
        db.close()



def test_noren_demo_csv_imports_customers_and_repeat_payments(env):
    from pathlib import Path
    db = env.db()
    try:
        conn = _connection(db)
        db.commit()
        sample = Path(__file__).resolve().parents[2] / "docs" / "demo-data" / "NOREN_clothing_customers_and_payments_demo.csv"
        result = import_statement(db, env.ctx.settings, conn, sample.name, sample.read_bytes())
        db.commit()
        assert result["rows"] == 120
        assert result["accepted"] == 120
        assert result["rejected"] == 0
        assert db.scalar(select(func.count()).select_from(Customer).where(
            Customer.merchant_id == conn.merchant_id,
            Customer.customer_key.like("NOREN_CUST_%"))) == 40
        assert db.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.merchant_id == conn.merchant_id,
            PaymentTransaction.customer_key.like("NOREN_CUST_%"))) == 120
    finally:
        db.close()
