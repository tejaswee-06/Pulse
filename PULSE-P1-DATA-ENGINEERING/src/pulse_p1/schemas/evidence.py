"""Evidence, metric and handoff-pack schemas (P1 -> P2 / P3 contracts)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

WindowStatus = Literal["OK", "INSUFFICIENT_DATA", "INCOMPLETE_WINDOW"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceRef(_Strict):
    evidence_id: str
    merchant_id: str
    metric: str
    window_start: date
    window_end: date
    rule_version: str
    metric_version: str
    numerator: int | None = None
    denominator: int | None = None
    value: float | None = None
    source_file: str
    source_filter: str
    source_snapshot_sha256: str
    description: str


class RepeatRateWindow(_Strict):
    """Repeat-purchase measurement for one window W, with its base window B (the L days before W)."""
    window_label: str
    days: int
    base_start_date: date
    base_end_date: date
    start_date: date
    end_date: date
    is_complete: bool
    # primary metric: repeat-purchase (return) rate
    numerator: int                  # base-cohort customers with >=1 qualifying purchase in W
    denominator: int                # customers with >=1 qualifying purchase in B (base cohort)
    rate: float | None              # null when status != OK — never a fake zero
    status: WindowStatus
    non_repeat_count: int           # denominator - numerator
    # secondary metric: within-window repeat rate
    active_customers_in_window: int
    one_time_customers_in_window: int
    multi_purchase_customers_in_window: int
    within_window_repeat_rate: float | None
    within_window_status: WindowStatus
    new_customer_count: int | None
    new_customer_measurable: bool
    campaign_eligible_in_denominator: int
    evidence_id: str


class RepeatRateComparison(_Strict):
    window_days: int
    previous: RepeatRateWindow
    current: RepeatRateWindow
    absolute_change_pp: float | None
    relative_change_pct: float | None
    comparison_status: Literal["COMPARABLE", "NOT_COMPARABLE"]
    comparison_note: str


class SignalEvidence(_Strict):
    signal_type: Literal["REPEAT_RATE_DECLINE"]
    window_days: int
    change_pp: float | None
    decline_threshold_pp: float
    min_customers_in_window: int
    current_denominator: int
    meets_decline_threshold: bool | None
    meets_min_sample: bool
    data_fresh: bool
    all_criteria_met: bool
    criteria_source: str
    note: str


class SegmentSummary(_Strict):
    segment_id: str
    merchant_id: str
    segment_name: str
    definition: str
    segmentation_rules: dict[str, Any]
    customer_count: int
    eligible_count: int
    excluded_count: int
    exclusion_breakdown: dict[str, int]
    analysis_date: date
    rule_version: str


class DataQualityFlag(_Strict):
    rule_id: str
    severity: Literal["ERROR", "WARNING", "INFO"]
    count: int
    analytics_affected: bool
    description: str


class MerchantEvidencePack(_Strict):
    pack_type: Literal["MerchantEvidencePack"]
    schema_version: str
    export_version: str
    metric_version: str
    rule_version: str
    dataset_id: str
    is_synthetic: Literal[True]
    merchant_id: str
    merchant_alias: str
    analysis_date: date
    as_of_timestamp: datetime
    calculation_timestamp: datetime
    analysis_period: dict[str, Any]
    headline: dict[str, Any]
    data_freshness: dict[str, Any]
    customer_counts: dict[str, int]
    transaction_metrics: dict[str, Any]
    repeat_purchase: dict[str, Any]
    signal_evidence: SignalEvidence
    segment_summaries: list[SegmentSummary]
    data_quality: dict[str, Any]
    evidence_refs: list[EvidenceRef]
    metric_definitions: dict[str, str]
    limitations: list[str]


class CustomerFeaturePackManifest(_Strict):
    pack_type: Literal["CustomerFeaturePack"]
    schema_version: str
    export_version: str
    feature_version: str
    segment_rule_version: str
    eligibility_rule_version: str
    dataset_id: str
    is_synthetic: Literal[True]
    analysis_date: date
    analysis_windows: dict[str, Any]
    calculation_timestamp: datetime
    merchants: list[dict[str, Any]]
    record_count: int
    files: dict[str, str]
    fields: list[dict[str, Any]]
    eligibility_semantics: dict[str, str]
    data_quality_indicators: dict[str, Any]
    excluded_from_pack: list[str]


class DataQualityReport(_Strict):
    report_type: Literal["DataQualityReport"]
    schema_version: str
    rule_version: str
    dataset_id: str
    generated_at: datetime
    as_of_timestamp: datetime
    totals: dict[str, Any]
    by_entity: dict[str, Any]
    by_merchant: dict[str, Any]
    by_rule: list[dict[str, Any]]
    analytics_impact: dict[str, Any]
    files: dict[str, str]
    raw_inputs: dict[str, Any] = Field(default_factory=dict)


class RepeatPurchaseRateSpec(_Strict):
    """Machine-readable definition of the repeat-purchase rate (documentation aid)."""
    qualifying_purchase: str = Field(default="successful PURCHASE, not reversed, not fully refunded, validated")
    denominator: str = Field(default="distinct customers with >=1 qualifying purchase in the window")
    numerator: str = Field(default="denominator customers with >=2 qualifying purchases in the window")
