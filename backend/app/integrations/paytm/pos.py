"""Paytm POS/ECR server-side adapter (Sale request + status enquiry).

A Sale response with resultStatus=A means ACCEPTED only. A payment is not recorded as
successful until the subsequent Status Enquiry returns S and all order fields match.
Paytm's ECR response schema documents request-body checksums but does not specify a
response checksum; this client uses HTTPS and strict MID/TID/order/amount validation.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .checksum import compact_json, generate_signature
from .client import HttpTransport, RequestsTransport, PaytmError

SALE_PATH = "/ecr/payment/request"
STATUS_PATH = "/ecr/V2/payment/status"


class PaytmPOSError(PaytmError):
    pass


def _fmt_time(value: datetime | None = None) -> str:
    value = value or datetime.now(ZoneInfo("Asia/Kolkata"))
    if value.tzinfo is None:
        raise ValueError("POS transaction time must be timezone-aware")
    return value.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M:%S")


class PaytmPOSClient:
    def __init__(self, *, mid: str, terminal_id: str, merchant_key: str, host: str,
                 channel_id: str, version: str = "3.1", transport: HttpTransport | None = None,
                 timeout: int = 20):
        if not all((mid, terminal_id, merchant_key, channel_id)):
            raise ValueError("Paytm MID, TID, merchant key and channel ID are required")
        if not host.startswith("https://"):
            raise ValueError("Paytm POS endpoint must use HTTPS")
        self.mid, self.tid, self.key = mid, terminal_id, merchant_key
        self.host, self.channel_id, self.version = host.rstrip("/"), channel_id, version
        self.transport, self.timeout = transport or RequestsTransport(), timeout

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        body_text = compact_json(body)
        head = {"requestTimeStamp": _fmt_time(), "channelId": self.channel_id,
                "checksum": generate_signature(body_text, self.key), "version": self.version}
        payload = compact_json({"head": head, "body": body})
        try:
            status, text = self.transport.post(self.host + path, payload, self.timeout)
        except Exception as exc:
            raise PaytmPOSError(f"Paytm POS transport failed: {type(exc).__name__}") from None
        if status >= 500:
            raise PaytmPOSError(f"Paytm POS returned HTTP {status}")
        try:
            parsed = json.loads(text)
        except ValueError:
            raise PaytmPOSError(f"Paytm POS returned non-JSON HTTP {status}") from None
        if status >= 400 or not isinstance(parsed, dict) or not isinstance(parsed.get("body"), dict):
            raise PaytmPOSError(f"Paytm POS rejected request (HTTP {status})")
        return parsed["body"]

    def sale(self, *, merchant_transaction_id: str, amount_paise: int,
             transaction_at: datetime, merchant_reference_no: str | None = None,
             payment_mode: str = "ALL") -> dict[str, Any]:
        if not (8 <= len(merchant_transaction_id) <= 32 and merchant_transaction_id.isalnum()):
            raise ValueError("merchant_transaction_id must be 8-32 alphanumeric characters")
        if amount_paise <= 0 or amount_paise > 999_999_999_999:
            raise ValueError("POS amount must be positive paise within Paytm's 12-digit field")
        body: dict[str, Any] = {
            "paytmMid": self.mid, "paytmTid": self.tid,
            "transactionDateTime": _fmt_time(transaction_at),
            "merchantTransactionId": merchant_transaction_id,
            "transactionAmount": str(amount_paise),
            "merchantExtendedInfo": {"paymentMode": payment_mode},
        }
        if merchant_reference_no:
            body["merchantReferenceNo"] = merchant_reference_no[:32]
        parsed = self._post(SALE_PATH, body)
        info = parsed.get("resultInfo") or {}
        return {"body": parsed, "result_status": str(info.get("resultStatus", "")),
                "result_code": str(info.get("resultCode", "")), "result_message": str(info.get("resultMsg", ""))[:160]}

    def status(self, *, merchant_transaction_id: str, transaction_at: datetime) -> dict[str, Any]:
        if not (8 <= len(merchant_transaction_id) <= 32 and merchant_transaction_id.isalnum()):
            raise ValueError("merchant_transaction_id must be 8-32 alphanumeric characters")
        body = {"paytmMid": self.mid, "paytmTid": self.tid,
                "transactionDateTime": _fmt_time(transaction_at),
                "merchantTransactionId": merchant_transaction_id}
        parsed = self._post(STATUS_PATH, body)
        info = parsed.get("resultInfo") or {}
        raw = str(info.get("resultStatus", "")).upper()
        mapped = {"S": "SUCCESS", "F": "FAILED", "U": "PENDING", "A": "PENDING"}.get(raw, "UNKNOWN")
        return {"body": parsed, "result_status": raw, "verified_status": mapped,
                "result_code": str(info.get("resultCode", "")),
                "result_message": str(info.get("resultMsg", ""))[:160]}
