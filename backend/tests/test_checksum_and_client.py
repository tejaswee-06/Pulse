import json

import pytest

from app.integrations.paytm.checksum import (compact_json, generate_signature, params_to_string, verify_signature)
from app.integrations.paytm.client import (PaytmClient, PaytmCredentials, amount_to_paise, extract_raw_body,
                                           paise_to_amount_str, PaytmSignatureError)
from conftest import FakePaytm, MERCHANT_KEY, MID_A

KEY = "abcdefghijklmnop"


def test_checksum_matches_reference_vectors():
    """Vectors produced by Paytm's reference PaytmChecksum.calculateChecksum with fixed salt 'Xy12'."""
    assert generate_signature("A|B|10.00", KEY, salt="Xy12") == \
        "IVQiQQzEzbZ0zNQ+8PwcerSeWOCBBFhg/lgNQEw5+DByxleLP/FWsQ/FE2LJKkM2YmlIn1GgPpCM+XiBAgKLWX6/I+aH55RR+gmKbjwuj5s="
    p = {"MID": "M1", "ORDERID": "O1", "TXNAMOUNT": "10.00"}
    assert generate_signature(p, KEY, salt="Xy12") == \
        "WgE3MI5rGGmB/D7wE7Qh7ka9ezUg2tEO7F7ypFFyaCZFokfqeaNA5e8gAOs+OGnSaPu5yXZM9WwJ65ftUT8SrMIp9kS1VsrtxozyRuCbVT8="


def test_checksum_roundtrip_tamper_and_wrong_key():
    p = {"MID": "M1", "ORDERID": "O1", "STATUS": "TXN_SUCCESS", "TXNAMOUNT": "10.00", "RESPMSG": None}
    sig = generate_signature(p, KEY)
    assert verify_signature(p, KEY, sig)
    assert verify_signature({**p, "CHECKSUMHASH": "ignored"}, KEY, sig)
    assert not verify_signature({**p, "TXNAMOUNT": "11.00"}, KEY, sig)
    assert not verify_signature(p, "ZYXWVUTSRQPONMLK", sig)
    assert not verify_signature(p, KEY, "not-base64!!")
    assert not verify_signature(p, "short", sig)           # invalid key length never raises
    assert generate_signature(p, KEY) != generate_signature(p, KEY)   # random salt per signature


def test_params_to_string_sorted_and_null_blank():
    assert params_to_string({"b": "2", "a": "1", "c": None, "d": "null"}) == "1|2||"


def test_amount_conversion_is_exact():
    assert amount_to_paise("123.45") == 12345 and amount_to_paise("1") == 100 and amount_to_paise("0.10") == 10
    assert amount_to_paise("1.005") is None and amount_to_paise("abc") is None and amount_to_paise("-1.00") is None
    assert paise_to_amount_str(12345) == "123.45" and paise_to_amount_str(5) == "0.05"


def test_extract_raw_body_handles_nested_and_whitespace():
    text = '{"head": {"signature": "x"}, "body" : {"a": {"b": [1, 2]}, "s": "}"} }'
    assert extract_raw_body(text) == '{"a": {"b": [1, 2]}, "s": "}"}'


def _client(fake):
    return PaytmClient(PaytmCredentials(MID_A, MERCHANT_KEY, "WEBSTAGING", "https://securestage.paytmpayments.com"),
                       transport=fake)


def test_initiate_request_is_signed_over_exact_body_and_shape():
    fake = FakePaytm(keys={MID_A: MERCHANT_KEY})
    token = _client(fake).initiate_transaction(order_id="PLS1", amount_paise=12345, cust_id="CUSTOMER_1",
                                               callback_url="https://x/cb")
    assert token == "tok_PLS1"
    path, data = fake.calls[0]
    assert path == "/theia/api/v1/initiateTransaction"
    body = json.loads(data)["body"]
    assert body == {"requestType": "Payment", "mid": MID_A, "websiteName": "WEBSTAGING", "orderId": "PLS1",
                    "txnAmount": {"value": "123.45", "currency": "INR"}, "userInfo": {"custId": "CUSTOMER_1"},
                    "callbackUrl": "https://x/cb"}
    assert MERCHANT_KEY not in data                         # the key is never sent


@pytest.mark.parametrize("style", [False, True])
def test_status_response_signature_verified_for_both_serialisations(style):
    fake = FakePaytm(keys={MID_A: MERCHANT_KEY}, default_json_style=style)
    c = _client(fake)
    c.initiate_transaction(order_id="PLS2", amount_paise=5000, cust_id="C", callback_url="https://x/cb")
    fake.settle("PLS2", "TXN_SUCCESS", "T1")
    r = c.transaction_status("PLS2")
    assert r.signature_valid and r.verified_status == "SUCCESS" and r.amount_paise == 5000 and r.txn_id == "T1"


def test_status_response_with_bad_signature_is_flagged():
    fake = FakePaytm(keys={MID_A: MERCHANT_KEY})
    c = _client(fake)
    c.initiate_transaction(order_id="PLS3", amount_paise=5000, cust_id="C", callback_url="https://x/cb")
    fake.settle("PLS3", "TXN_SUCCESS", "T1")
    orig = fake.post

    def forged(url, data, timeout):
        s, t = orig(url, data, timeout)
        return s, t.replace("TXN_SUCCESS", "TXN_FAILURE") if "order/status" in url else t
    fake.post = forged
    assert not c.transaction_status("PLS3").signature_valid


def test_credentials_repr_hides_key():
    assert MERCHANT_KEY not in repr(PaytmCredentials(MID_A, MERCHANT_KEY, "W", "h"))
