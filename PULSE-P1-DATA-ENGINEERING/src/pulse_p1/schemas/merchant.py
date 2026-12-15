"""Merchant entity."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .base import INTERNAL, SYSTEM, EntitySpec, FieldSpec

MERCHANT_ID_PATTERN = r"^MERCHANT_\d{3}$"

MERCHANT_ENTITY = EntitySpec(
    name="merchant",
    description="One synthetic merchant tenant. Every other record is scoped by merchant_id.",
    storage="data/raw/merchants.csv",
    fields=[
        FieldSpec("merchant_id", "merchant", "string", "Synthetic merchant tenant key.",
                  constraints=MERCHANT_ID_PATTERN, key="PK", privacy=INTERNAL),
        FieldSpec("merchant_name_or_alias", "merchant", "string",
                  "Synthetic display alias. Never a real business name.", privacy=INTERNAL),
        FieldSpec("merchant_category", "merchant", "string", "Synthetic business category.",
                  allowed_values=["SWEETS_AND_SNACKS", "BAKERY_AND_CAFE", "GROCERY_KIRANA"]),
        FieldSpec("currency", "merchant", "string", "Settlement currency.", allowed_values=["INR"]),
        FieldSpec("timezone", "merchant", "string", "IANA timezone for merchant-local dates.",
                  constraints="valid IANA tz, e.g. Asia/Kolkata"),
        FieldSpec("scenario_id", "merchant", "string",
                  "Masterplan scenario label (A/B/C). Identifies the fixture, not its expected outcome.",
                  allowed_values=["A", "B", "C"], privacy=SYSTEM),
        FieldSpec("created_at", "merchant", "timestamp_tz", "Merchant onboarding timestamp.",
                  constraints="ISO-8601 with offset"),
        FieldSpec("is_synthetic", "merchant", "boolean", "Always true (masterplan provenance rule).",
                  allowed_values=["true"], privacy=SYSTEM),
    ],
)


class Merchant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant_id: str = Field(pattern=MERCHANT_ID_PATTERN)
    merchant_name_or_alias: str
    merchant_category: str
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    scenario_id: str
    created_at: datetime
    is_synthetic: bool = True

    @field_validator("created_at")
    @classmethod
    def _tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        return v
