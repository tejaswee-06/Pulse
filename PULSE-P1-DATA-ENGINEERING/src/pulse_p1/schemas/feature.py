"""Customer feature definitions and record schema.

Every feature carries: formula, time window, units, null handling, source fields
and calculation version. ``FEATURE_SPECS`` is the single source used for the
data dictionary, metric docs and the CustomerFeaturePack field list.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FEATURE_VERSION = "p1.features.1.0.0"

QP = "qualifying purchase (successful PURCHASE, not reversed, not fully refunded, passed validation)"


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    type: str
    formula: str
    window: str
    units: str
    null_handling: str
    source_fields: str
    version: str = FEATURE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


H = "full history (history_start .. analysis_date)"
FEATURE_SPECS: list[FeatureSpec] = [
    FeatureSpec("first_purchase_date", "date", f"min(date of {QP})", H, "merchant-local date",
                "null if no qualifying purchase", "purchase_ledger.purchase_date"),
    FeatureSpec("last_purchase_date", "date", f"max(date of {QP})", H, "merchant-local date",
                "null if no qualifying purchase", "purchase_ledger.purchase_date"),
    FeatureSpec("recency_days", "integer", "analysis_date - last_purchase_date", H, "days",
                "null if no qualifying purchase (never 0 or a sentinel)", "last_purchase_date, analysis_date"),
    FeatureSpec("tenure_days", "integer", "analysis_date - first_purchase_date", H, "days",
                "null if no qualifying purchase", "first_purchase_date"),
    FeatureSpec("account_age_days", "integer", "analysis_date - date(customer_created_at)", "as of analysis_date",
                "days", "null if customer_created_at invalid", "customers.customer_created_at"),
    FeatureSpec("total_successful_txn_count", "integer",
                "count(valid PURCHASE rows with status SUCCESS), including ones later refunded/reversed", H,
                "count", "0 if none", "transactions_clean"),
    FeatureSpec("qualifying_purchase_count", "integer", f"count({QP})", H, "count", "0 if none",
                "purchase_ledger.is_qualifying"),
    FeatureSpec("repeat_purchase_count", "integer", "max(qualifying_purchase_count - 1, 0)", H, "count",
                "0 if none", "qualifying_purchase_count"),
    FeatureSpec("repeat_status", "string", "REPEAT if qualifying_purchase_count>=2; ONE_TIME if ==1; else NO_PURCHASE",
                H, "category", "never null", "qualifying_purchase_count"),
    FeatureSpec("failed_payment_count", "integer", "count(valid PURCHASE rows with status FAILED)", H, "count",
                "0 if none", "transactions_clean"),
    FeatureSpec("total_gross_paise", "integer", "sum(amount_paise of successful PURCHASE rows)", H, "paise",
                "0 if none", "purchase_ledger.gross_paise"),
    FeatureSpec("refund_paise", "integer", "sum(valid REFUND amounts attributed to the customer's purchases)", H,
                "paise", "0 if none", "purchase_ledger.refunded_paise"),
    FeatureSpec("reversal_paise", "integer", "sum(valid REVERSAL amounts attributed to the customer's purchases)", H,
                "paise", "0 if none", "purchase_ledger.reversed_paise"),
    FeatureSpec("net_purchase_paise", "integer", "total_gross_paise - refund_paise - reversal_paise", H, "paise",
                "0 if none", "purchase_ledger"),
    FeatureSpec("avg_transaction_value_paise", "integer",
                "round_half_up(total_gross_paise / total_successful_txn_count)", H, "paise",
                "null if total_successful_txn_count = 0", "purchase_ledger"),
    FeatureSpec("frequency_90d", "integer", f"count({QP}) with purchase_date in (analysis_date-90, analysis_date]",
                "rolling 90 days", "count", "0 if none", "purchase_ledger"),
    FeatureSpec("monetary_gross_90d_paise", "integer", "sum(gross_paise) of successful purchases in the 90-day window",
                "rolling 90 days", "paise", "0 if none", "purchase_ledger"),
    FeatureSpec("monetary_net_90d_paise", "integer", "sum(net_paise) of purchases in the 90-day window",
                "rolling 90 days", "paise", "0 if none", "purchase_ledger"),
    FeatureSpec("purchases_last_30d", "integer", f"count({QP}) in (analysis_date-30, analysis_date]", "rolling 30 days",
                "count", "0 if none", "purchase_ledger"),
    FeatureSpec("purchases_last_60d", "integer", f"count({QP}) in (analysis_date-60, analysis_date]", "rolling 60 days",
                "count", "0 if none", "purchase_ledger"),
    FeatureSpec("purchases_current_28d", "integer", f"count({QP}) in (analysis_date-28, analysis_date]",
                "current four-week window", "count", "0 if none", "purchase_ledger"),
    FeatureSpec("purchases_previous_28d", "integer", f"count({QP}) in (analysis_date-56, analysis_date-28]",
                "previous four-week window", "count", "0 if none", "purchase_ledger"),
    FeatureSpec("purchase_frequency_per_30d", "float", "frequency_90d / 3", "rolling 90 days",
                "purchases per 30 days", "0.0 if none", "frequency_90d"),
    FeatureSpec("activity_trend", "string",
                "Compare purchases_current_28d (c) vs purchases_previous_28d (p): INACTIVE if c=p=0; "
                "INSUFFICIENT_DATA if c+p < min_purchases_for_trend; NEW_ACTIVITY if p=0<c; "
                "DECLINING / INCREASING if (c-p)/p beyond +-threshold; else STABLE",
                "two adjacent 28-day windows", "category", "never null", "purchases_current_28d, purchases_previous_28d"),
    FeatureSpec("r_score", "integer", "quintile (1..5) of -recency_days among customers with >=1 qualifying purchase; 5 = most recent",
                "within merchant, as of analysis_date", "score", "null if no qualifying purchase", "recency_days"),
    FeatureSpec("f_score", "integer", "quintile (1..5) of frequency_90d among the same customers; 5 = most frequent",
                "within merchant, 90 days", "score", "null if no qualifying purchase", "frequency_90d"),
    FeatureSpec("m_score", "integer", "quintile (1..5) of monetary_net_90d_paise among the same customers",
                "within merchant, 90 days", "score", "null if no qualifying purchase", "monetary_net_90d_paise"),
    FeatureSpec("rfm_code", "string", "concat(r_score, f_score, m_score), e.g. '545'", "as above", "code",
                "null if no qualifying purchase", "r_score, f_score, m_score"),
    FeatureSpec("segment_id", "string", "see segment rules (docs/metric_definitions.md)", "segment lookback",
                "category", "never null", "recency_days, frequency_90d"),
    FeatureSpec("eligibility_status", "string", "ELIGIBLE only if every eligibility rule passes", "as of analysis_date",
                "category", "never null", "customers, validation"),
    FeatureSpec("eligibility_reason_codes", "string", "';'-joined reason codes (ELIG_OK or EXCL_*)", "as of analysis_date",
                "codes", "never empty", "eligibility module"),
    FeatureSpec("dq_warning_txn_count", "integer", "count(customer's valid transactions carrying >=1 WARNING)", H,
                "count", "0 if none", "dq_issues"),
    FeatureSpec("dq_excluded_txn_count", "integer", "count(customer's transactions excluded by ERROR rules)", H,
                "count", "0 if none", "dq_issues"),
]

FEATURE_NAMES = [f.name for f in FEATURE_SPECS]


class CustomerFeatureRecord(BaseModel):
    """One row of the CustomerFeaturePack (P1 -> P2)."""
    model_config = ConfigDict(extra="forbid")

    merchant_id: str
    customer_id: str = Field(pattern=r"^CUSTOMER_\d{6}$")
    analysis_date: date
    consent_status: Literal["GRANTED", "DENIED", "UNKNOWN"]
    opt_out_status: Literal["NOT_OPTED_OUT", "OPTED_OUT", "INVALID"]
    customer_status: Literal["ACTIVE", "DEACTIVATED", "INVALID"]
    first_purchase_date: date | None
    last_purchase_date: date | None
    recency_days: int | None
    tenure_days: int | None
    account_age_days: int | None
    total_successful_txn_count: int = Field(ge=0)
    qualifying_purchase_count: int = Field(ge=0)
    repeat_purchase_count: int = Field(ge=0)
    repeat_status: Literal["REPEAT", "ONE_TIME", "NO_PURCHASE"]
    failed_payment_count: int = Field(ge=0)
    total_gross_paise: int = Field(ge=0)
    refund_paise: int = Field(ge=0)
    reversal_paise: int = Field(ge=0)
    net_purchase_paise: int = Field(ge=0)
    avg_transaction_value_paise: int | None
    frequency_90d: int = Field(ge=0)
    monetary_gross_90d_paise: int = Field(ge=0)
    monetary_net_90d_paise: int = Field(ge=0)
    purchases_last_30d: int = Field(ge=0)
    purchases_last_60d: int = Field(ge=0)
    purchases_current_28d: int = Field(ge=0)
    purchases_previous_28d: int = Field(ge=0)
    purchase_frequency_per_30d: float = Field(ge=0)
    activity_trend: Literal["INACTIVE", "INSUFFICIENT_DATA", "NEW_ACTIVITY", "DECLINING", "INCREASING", "STABLE"]
    r_score: int | None = Field(default=None, ge=1, le=5)
    f_score: int | None = Field(default=None, ge=1, le=5)
    m_score: int | None = Field(default=None, ge=1, le=5)
    rfm_code: str | None
    segment_id: str
    segment_name: str
    eligibility_status: Literal["ELIGIBLE", "INELIGIBLE"]
    eligibility_reason_codes: str
    dq_warning_txn_count: int = Field(ge=0)
    dq_excluded_txn_count: int = Field(ge=0)
    customer_dq_flag: Literal["OK", "WARNING", "ERROR"]
    feature_version: str
    calculation_timestamp: datetime
