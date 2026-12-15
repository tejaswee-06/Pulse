"""Paytm order-specific Dynamic QR creation.

This adapter follows Paytm's Create QR Code API. It does not imply that a merchant's static QR
account is subscribed to a live transaction feed; the merchant must separately be enabled for DQR.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .checksum import compact_json, generate_signature
from .client import HttpTransport, RequestsTransport, PaytmError, verify_response_signature, paise_to_amount_str

CREATE_QR_PATH = "/paymentservices/qr/create"


class PaytmQRError(PaytmError):
    pass


@dataclass(frozen=True)
class PaytmQRResult:
    qr_code_id: str | None
    qr_data: str
    image_base64: str | None
    result_code: str | None
    result_message: str | None
    signature_valid: bool


class PaytmDynamicQRClient:
    def __init__(self, *, mid: str, merchant_key: str, client_id: str, host: str,
                 channel_id: str = "WEB", transport: HttpTransport | None = None, timeout: int = 20):
        if not mid or not merchant_key or not client_id:
            raise ValueError("MID, merchant key reference and Paytm client_id are required for Dynamic QR")
        if not host.startswith("https://"):
            raise ValueError("Paytm Dynamic QR host must use HTTPS")
        self.mid, self.merchant_key, self.client_id = mid, merchant_key, client_id
        self.host, self.channel_id = host.rstrip("/"), channel_id
        self.transport = transport or RequestsTransport()
        self.timeout = timeout

    def create_qr(self, *, order_id: str, amount_paise: int, pos_id: str,
                  order_details: str | None = None, invoice_details: str | None = None,
                  display_name: str | None = None, expiry_date: str | None = None) -> PaytmQRResult:
        if amount_paise <= 0 or not order_id or not pos_id or len(pos_id) > 50:
            raise ValueError("Positive amount, order_id and a valid pos_id are required")
        body: dict[str, Any] = {
            "mid": self.mid, "orderId": order_id,
            "amount": paise_to_amount_str(amount_paise),
            "businessType": "UPI_QR_CODE", "posId": pos_id, "imageRequired": True,
        }
        if order_details: body["orderDetails"] = order_details[:200]
        if invoice_details: body["invoiceDetails"] = invoice_details[:100]
        if display_name: body["displayName"] = display_name[:50]
        if expiry_date: body["expiryDate"] = expiry_date
        body_text = compact_json(body)
        signature = generate_signature(body_text, self.merchant_key)
        request_payload = {
            "body": body,
            "head": {"clientId": self.client_id, "version": "v1", "channelId": self.channel_id,
                     "signature": signature},
        }
        try:
            status, response_text = self.transport.post(
                self.host + CREATE_QR_PATH, compact_json(request_payload), self.timeout)
        except Exception as exc:
            raise PaytmQRError(f"Paytm Dynamic QR request failed: {type(exc).__name__}") from None
        if status >= 500:
            raise PaytmQRError(f"Paytm Dynamic QR returned HTTP {status}")
        try:
            parsed = json.loads(response_text)
        except ValueError:
            raise PaytmQRError(f"Paytm Dynamic QR returned non-JSON (HTTP {status})") from None
        rbody = parsed.get("body") if isinstance(parsed, dict) else None
        if not isinstance(rbody, dict):
            raise PaytmQRError("Paytm Dynamic QR response has no body")
        rhead = parsed.get("head") or {}
        sig = rhead.get("signature")
        signature_valid = verify_response_signature(response_text, rbody, sig, self.merchant_key)
        info = rbody.get("resultInfo") or {}
        if not signature_valid:
            raise PaytmQRError("Paytm Dynamic QR response signature is invalid")
        if str(info.get("resultStatus", "")).upper() != "SUCCESS":
            raise PaytmQRError("Paytm Dynamic QR rejected: "
                               f"code={info.get('resultCode') or 'unknown'} "
                               f"message={str(info.get('resultMsg') or 'unknown')[:120]}")
        qr_data = rbody.get("qrData")
        if not isinstance(qr_data, str) or not qr_data:
            raise PaytmQRError("Paytm Dynamic QR response did not include qrData")
        return PaytmQRResult(qr_code_id=rbody.get("qrCodeId"), qr_data=qr_data,
                             image_base64=rbody.get("image"), result_code=info.get("resultCode"),
                             result_message=info.get("resultMsg"), signature_valid=True)
