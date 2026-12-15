"""Server-side Paytm Payment Gateway client (Initiate Transaction, Transaction Status v3, Refund Status).

* Request bodies are serialised ONCE (compact JSON); that exact string is signed and sent.
* Response signatures are verified before anything is trusted.
* The HTTP layer is injectable so tests (and a future SDK swap) never need the network.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

import requests

from .checksum import compact_json, generate_signature, verify_signature

log = logging.getLogger("pulse.paytm")

INITIATE_PATH = "/theia/api/v1/initiateTransaction"
STATUS_PATH = "/v3/order/status"
REFUND_STATUS_PATH = "/v2/refund/status"

# Paytm Transaction Status result statuses -> Pulse verified status (guide §10).
STATUS_MAP = {"TXN_SUCCESS": "SUCCESS", "TXN_FAILURE": "FAILED", "PENDING": "PENDING", "NO_RECORD_FOUND": "UNKNOWN"}


class PaytmError(RuntimeError):
    """Transport / contract problem talking to Paytm. Message never contains secrets."""


class PaytmSignatureError(PaytmError):
    pass


class HttpTransport(Protocol):
    def post(self, url: str, data: str, timeout: int) -> tuple[int, str]: ...


class RequestsTransport:
    def post(self, url: str, data: str, timeout: int) -> tuple[int, str]:
        r = requests.post(url, data=data.encode("utf-8"), headers={"Content-Type": "application/json"},
                          timeout=timeout)
        return r.status_code, r.text


@dataclass(frozen=True)
class PaytmCredentials:
    mid: str
    merchant_key: str
    website_name: str
    host: str

    def __repr__(self) -> str:  # never leak the key through logs / tracebacks
        return f"PaytmCredentials(mid={self.mid!r}, website_name={self.website_name!r}, host={self.host!r})"


@dataclass(frozen=True)
class StatusResult:
    mid: str | None
    order_id: str | None
    txn_id: str | None
    bank_txn_id: str | None
    result_status: str           # raw Paytm resultStatus
    verified_status: str         # SUCCESS | FAILED | PENDING | UNKNOWN
    result_code: str | None
    result_msg: str | None
    amount_paise: int | None
    currency: str | None
    payment_mode: str | None
    txn_date: str | None
    signature_valid: bool


def amount_to_paise(value: Any) -> int | None:
    """'123.45' -> 12345. Rejects fractions of a paisa instead of silently rounding."""
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        return None
    paise = d * 100
    if paise != paise.to_integral_value() or paise < 0:
        return None
    return int(paise)


def paise_to_amount_str(paise: int) -> str:
    return f"{paise // 100}.{paise % 100:02d}"


def extract_raw_body(text: str) -> str | None:
    """Exact JSON text of the top-level "body" member (what Paytm signed), if it can be located."""
    dec = json.JSONDecoder()
    try:
        obj = json.loads(text)
        if not isinstance(obj, dict) or "body" not in obj:
            return None
        key_pos = text.index('"body"')
        i = text.index(":", key_pos) + 1
        while text[i].isspace():
            i += 1
        _, end = dec.raw_decode(text, i)
        return text[i:end]
    except (ValueError, IndexError):
        return None


def verify_response_signature(text: str, body: Any, signature: str | None, key: str) -> bool:
    """Try the raw body text first, then the two common re-serialisations."""
    if not signature:
        return False
    candidates: list[str] = []
    raw = extract_raw_body(text)
    if raw is not None:
        candidates.append(raw)
    candidates.append(compact_json(body))
    candidates.append(json.dumps(body))
    return any(verify_signature(c, key, signature) for c in dict.fromkeys(candidates))


class PaytmClient:
    def __init__(self, creds: PaytmCredentials, transport: HttpTransport | None = None, timeout: int = 20):
        self.creds = creds
        self.transport = transport or RequestsTransport()
        self.timeout = timeout

    # -- internals -------------------------------------------------------------------------------
    def _signed_payload(self, body: dict[str, Any]) -> str:
        body_str = compact_json(body)
        sig = generate_signature(body_str, self.creds.merchant_key)
        return f'{{"body":{body_str},"head":{{"signature":{json.dumps(sig)}}}}}'

    def _post(self, path: str, body: dict[str, Any], query: str = "") -> tuple[str, Any]:
        url = f"{self.creds.host}{path}{query}"
        try:
            status, text = self.transport.post(url, self._signed_payload(body), self.timeout)
        except requests.RequestException as exc:
            raise PaytmError(f"Paytm request failed: {type(exc).__name__}") from None
        if status >= 500:
            raise PaytmError(f"Paytm returned HTTP {status}")
        try:
            return text, json.loads(text)
        except ValueError:
            raise PaytmError(f"Paytm returned non-JSON (HTTP {status})") from None

    # -- Initiate Transaction ----------------------------------------------------------------------
    def initiate_transaction(self, *, order_id: str, amount_paise: int, cust_id: str, callback_url: str) -> str:
        """Returns txnToken (valid ~15 minutes). Raises PaytmError on any failure."""
        body = {
            "requestType": "Payment",
            "mid": self.creds.mid,
            "websiteName": self.creds.website_name,
            "orderId": order_id,
            "txnAmount": {"value": paise_to_amount_str(amount_paise), "currency": "INR"},
            "userInfo": {"custId": cust_id},
            "callbackUrl": callback_url,
        }
        text, parsed = self._post(INITIATE_PATH, body, f"?mid={self.creds.mid}&orderId={order_id}")
        rbody = parsed.get("body") or {}
        info = rbody.get("resultInfo") or {}
        sig = (parsed.get("head") or {}).get("signature")
        if sig and not verify_response_signature(text, rbody, sig, self.creds.merchant_key):
            raise PaytmSignatureError("Initiate Transaction response signature is invalid")
        token = rbody.get("txnToken")
        if info.get("resultStatus") != "S" or not token:
            raise PaytmError(f"Initiate Transaction rejected: code={info.get('resultCode')} msg={info.get('resultMsg')}")
        return token

    # -- Transaction Status (v3) -------------------------------------------------------------------
    def transaction_status(self, order_id: str) -> StatusResult:
        text, parsed = self._post(STATUS_PATH, {"mid": self.creds.mid, "orderId": order_id})
        body = parsed.get("body")
        if not isinstance(body, dict):
            raise PaytmError("Transaction Status response has no body")
        sig = (parsed.get("head") or {}).get("signature")
        valid = verify_response_signature(text, body, sig, self.creds.merchant_key)
        info = body.get("resultInfo") or {}
        raw_status = str(info.get("resultStatus", ""))
        return StatusResult(
            mid=body.get("mid"), order_id=body.get("orderId"), txn_id=body.get("txnId"),
            bank_txn_id=body.get("bankTxnId"), result_status=raw_status,
            verified_status=STATUS_MAP.get(raw_status, "UNKNOWN"),
            result_code=info.get("resultCode"), result_msg=info.get("resultMsg"),
            amount_paise=amount_to_paise(body["txnAmount"]) if body.get("txnAmount") is not None else None,
            currency=body.get("currency") or "INR", payment_mode=body.get("paymentMode"),
            txn_date=body.get("txnDate"), signature_valid=valid,
        )

    # -- Refund status -----------------------------------------------------------------------------
    def refund_status(self, order_id: str, refund_id: str) -> dict[str, Any]:
        """Signed Refund Status query. Returns {'signature_valid', 'body'}; caller interprets fields."""
        text, parsed = self._post(REFUND_STATUS_PATH, {"mid": self.creds.mid, "orderId": order_id, "refId": refund_id})
        body = parsed.get("body") or {}
        sig = (parsed.get("head") or {}).get("signature")
        return {"signature_valid": verify_response_signature(text, body, sig, self.creds.merchant_key), "body": body}
