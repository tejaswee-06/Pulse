"""Stable contract implemented by each merchant-authorised bank, PSP, QR, POS or billing adapter.

This contract deliberately contains no screen-scraping or consumer-app access methods. Concrete providers
must verify their own signatures and status data before returning a CanonicalPayment.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderCapabilities:
    inbound_webhook: bool = False
    transaction_status: bool = False
    refunds: bool = False
    transaction_reports: bool = False
    settlements: bool = False
    dynamic_qr: bool = False
    pos_ecr: bool = False
    sales_orders: bool = False
    inventory: bool = False


@dataclass(frozen=True)
class CanonicalPayment:
    provider: str
    provider_txn_id: str
    amount_paise: int
    currency: str
    status: str
    txn_at: datetime
    payment_mode: str | None = None
    bank_txn_id: str | None = None
    external_order_ref: str | None = None
    terminal_id: str | None = None
    outlet_id: str | None = None


@runtime_checkable
class ProviderAdapter(Protocol):
    """Provider adapter protocol. Verify raw provider signatures before normalising events."""
    provider: str

    def verify_inbound_event(self, raw_body: bytes, headers: dict[str, str], secret: str) -> bool: ...

    def normalise_payment(self, payload: dict, connection: object) -> CanonicalPayment: ...

    @property
    def capabilities(self) -> ProviderCapabilities: ...
