from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.integrations.paytm.checksum import compact_json, generate_signature, verify_signature
from app.integrations.paytm.pos import PaytmPOSClient


class FakePOSTransport:
    def __init__(self):
        self.calls = []

    def post(self, url, data, timeout):
        req = json.loads(data)
        self.calls.append((url, req))
        body_text = compact_json(req["body"])
        assert verify_signature(body_text, "abcdefghijklmnop", req["head"]["checksum"])
        path = urlparse(url).path
        if path.endswith("/ecr/payment/request"):
            payload = {"resultInfo": {"resultStatus": "A", "resultCode": "ACCEPTED_SUCCESS",
                                       "resultMsg": "accepted"}}
        else:
            payload = {"paytmMid": "MID1", "paytmTid": "TID1",
                       "merchantTransactionId": req["body"]["merchantTransactionId"],
                       "transactionAmount": "1250", "acquirementId": "ACQ1",
                       "retrievalReferenceNo": "RRN1", "payMethod": "UPI",
                       "resultInfo": {"resultStatus": "S", "resultCode": "0000", "resultMsg": "SUCCESS"}}
        return 200, json.dumps({"body": payload}, separators=(",", ":"))


def test_paytm_pos_client_signs_ecr_sale_and_status_requests():
    transport = FakePOSTransport()
    client = PaytmPOSClient(mid="MID1", terminal_id="TID1", merchant_key="abcdefghijklmnop",
                            host="https://securestage.paytmpayments.com", channel_id="RIL", transport=transport)
    at = datetime(2026, 11, 29, 12, 30, tzinfo=timezone.utc)
    sale = client.sale(merchant_transaction_id="PLS0123456789ABCDEF", amount_paise=1250,
                       transaction_at=at, merchant_reference_no="INV-1", payment_mode="ALL")
    assert sale["result_status"] == "A"  # Accepted, not paid.
    status = client.status(merchant_transaction_id="PLS0123456789ABCDEF", transaction_at=at)
    assert status["verified_status"] == "SUCCESS"
    assert status["body"]["acquirementId"] == "ACQ1"
    assert transport.calls[0][0].endswith("/ecr/payment/request")
    assert transport.calls[1][0].endswith("/ecr/V2/payment/status")


def test_paytm_pos_client_rejects_non_alphanumeric_transaction_ids():
    client = PaytmPOSClient(mid="MID1", terminal_id="TID1", merchant_key="abcdefghijklmnop",
                            host="https://securestage.paytmpayments.com", channel_id="RIL",
                            transport=FakePOSTransport())
    at = datetime(2026, 11, 29, 12, 30, tzinfo=timezone.utc)
    try:
        client.sale(merchant_transaction_id="POS-001", amount_paise=100, transaction_at=at)
    except ValueError as exc:
        assert "alphanumeric" in str(exc)
    else:
        raise AssertionError("Invalid ECR id should be rejected")
