"""Merchant scenario parameters (masterplan A/B/C) and merchant records."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

ARCHETYPES = ("regular", "occasional", "rare", "one_time")
SCENARIO_INDEX = {"A": 1, "B": 2, "C": 3}  # fixed so a single-scenario run reproduces the same rows


@dataclass(frozen=True)
class LapseShock:
    enabled: bool
    start_day: int
    affected_share: float
    rate_multiplier: float


@dataclass(frozen=True)
class ScenarioParams:
    scenario_id: str
    index: int
    merchant_id: str
    merchant_alias: str
    merchant_category: str
    archetype_mix: dict[str, float]
    archetypes: dict[str, dict[str, float]]
    basket_mean_rupees: float
    basket_sigma: float
    customer_basket_sigma: float
    acquisition_trend: float
    lapse_shock: LapseShock
    masterplan: dict[str, Any]
    downstream_truth: dict[str, Any]
    dow_profile: list[float]
    hour_weights: list[float]
    hour_start: int
    seasonal_events: list[dict[str, Any]] = field(default_factory=list)


def load_scenarios(scenario_cfg: dict[str, Any], ids: list[str]) -> list[ScenarioParams]:
    common = scenario_cfg.get("common", {})
    out = []
    for sid in ids:
        m = scenario_cfg["merchants"][sid]
        mix = m["archetype_mix"]
        total = sum(mix.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Scenario {sid}: archetype_mix must sum to 1 (got {total})")
        if len(common["dow_profile"]) != 7:
            raise ValueError("dow_profile must have 7 values")
        out.append(ScenarioParams(
            scenario_id=sid,
            index=SCENARIO_INDEX.get(sid, 9),
            merchant_id=m["merchant_id"],
            merchant_alias=m["merchant_alias"],
            merchant_category=m["merchant_category"],
            archetype_mix={k: float(mix.get(k, 0.0)) for k in ARCHETYPES},
            archetypes=m["archetypes"],
            basket_mean_rupees=float(m["basket_mean_rupees"]),
            basket_sigma=float(m["basket_sigma"]),
            customer_basket_sigma=float(m["customer_basket_sigma"]),
            acquisition_trend=float(m.get("acquisition_trend", 0.0)),
            lapse_shock=LapseShock(**m["lapse_shock"]),
            masterplan=m.get("masterplan", {}),
            downstream_truth=m.get("downstream_truth", {}),
            dow_profile=list(common["dow_profile"]),
            hour_weights=list(common["hour_weights"]),
            hour_start=int(common["hour_start"]),
            seasonal_events=list(common.get("seasonal_events") or []),
        ))
    return out


def merchant_record(p: ScenarioParams, history_start: date, tz: str, currency: str) -> dict[str, Any]:
    created = datetime.combine(history_start - timedelta(days=730), datetime.min.time(), ZoneInfo(tz))
    created = created.replace(hour=10)
    return {
        "merchant_id": p.merchant_id,
        "merchant_name_or_alias": p.merchant_alias,
        "merchant_category": p.merchant_category,
        "currency": currency,
        "timezone": tz,
        "scenario_id": p.scenario_id,
        "created_at": created.isoformat(),
        "is_synthetic": True,
    }
