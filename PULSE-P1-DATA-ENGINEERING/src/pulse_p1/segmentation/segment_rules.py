"""Configurable, ordered, explainable segment rules (first match wins)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

SEGMENT_RULE_VERSION = "p1.segments.1.0.0"


@dataclass(frozen=True)
class SegmentRule:
    key: str
    name: str
    definition: str
    params: dict[str, Any]
    predicate: Callable[[pd.DataFrame], pd.Series]


def build_rules(seg_cfg: dict[str, Any], merchant_id: str | None = None) -> list[SegmentRule]:
    cfg = {**seg_cfg}
    ov = (seg_cfg.get("per_merchant_overrides") or {}).get(merchant_id or "", {})
    for k, v in ov.items():
        cfg[k] = {**cfg.get(k, {}), **v}
    lb = int(cfg["lookback_days"])
    reg, lap = cfg["regular"], cfg["lapsed"]
    max_r, min_f, lap_r = int(reg["max_recency_days"]), int(reg["min_frequency"]), int(lap["min_recency_days"])
    return [
        SegmentRule("NO_PURCHASE_HISTORY", "No purchase history",
                    "No qualifying purchase anywhere in the history window.", {},
                    lambda f: f["recency_days"].isna()),
        SegmentRule("LAPSED", "Lapsed customers",
                    f"Bought before, but last qualifying purchase was >= {lap_r} days before the analysis date.",
                    {"min_recency_days": lap_r},
                    lambda f: f["recency_days"].fillna(-1) >= lap_r),
        SegmentRule("REGULAR", "Regular customers",
                    f"Last purchase within {max_r} days AND >= {min_f} qualifying purchases in the last {lb} days.",
                    {"max_recency_days": max_r, "min_frequency": min_f, "lookback_days": lb},
                    lambda f: (f["recency_days"].fillna(10 ** 6) <= max_r) & (f["frequency_90d"] >= min_f)),
        SegmentRule("OCCASIONAL", "Occasional customers",
                    f"Bought within the last {lap_r} days but does not meet the Regular rule.",
                    {"max_recency_days": lap_r - 1},
                    lambda f: f["recency_days"].notna()),
    ]


def segment_id(merchant_id: str, key: str) -> str:
    return f"SEG_{merchant_id}_{key}"
