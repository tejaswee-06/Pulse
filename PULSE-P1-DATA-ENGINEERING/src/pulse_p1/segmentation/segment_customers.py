"""Customer segment assignment and merchant-level segment summaries."""
from __future__ import annotations

from datetime import date

import pandas as pd

from .segment_rules import SEGMENT_RULE_VERSION, build_rules, segment_id


def assign_segments(features: pd.DataFrame, seg_cfg: dict) -> pd.DataFrame:
    parts = []
    for mid, f in features.groupby("merchant_id", sort=True):
        rules = build_rules(seg_cfg, mid)
        key = pd.Series(None, index=f.index, dtype=object)
        name = pd.Series(None, index=f.index, dtype=object)
        for r in rules:
            m = key.isna() & r.predicate(f)
            key[m], name[m] = r.key, r.name
        parts.append(pd.DataFrame({"customer_id": f["customer_id"], "merchant_id": mid,
                                   "segment_key": key, "segment_name": name,
                                   "segment_id": [segment_id(mid, k) for k in key],
                                   "segment_rule_version": SEGMENT_RULE_VERSION}))
    return pd.concat(parts).sort_values("customer_id", kind="stable").reset_index(drop=True)


def segment_summaries(segments: pd.DataFrame, eligibility: pd.DataFrame, seg_cfg: dict,
                      analysis_date: date) -> list[dict]:
    s = segments.merge(eligibility, on=["customer_id", "merchant_id"], how="left", validate="one_to_one")
    out = []
    for mid in sorted(s["merchant_id"].unique()):
        for r in build_rules(seg_cfg, mid):
            g = s[(s["merchant_id"] == mid) & (s["segment_key"] == r.key)]
            inel = g[g["eligibility_status"] != "ELIGIBLE"]
            breakdown = {}
            for codes in inel["eligibility_reason_codes"]:
                for code in codes.split(";"):
                    breakdown[code] = breakdown.get(code, 0) + 1
            out.append({
                "segment_id": segment_id(mid, r.key), "merchant_id": mid, "segment_name": r.name,
                "definition": r.definition, "segmentation_rules": {"key": r.key, **r.params,
                                                                   "evaluation_order": [x.key for x in build_rules(seg_cfg, mid)]},
                "customer_count": int(len(g)), "eligible_count": int((g["eligibility_status"] == "ELIGIBLE").sum()),
                "excluded_count": int(len(inel)), "exclusion_breakdown": dict(sorted(breakdown.items())),
                "analysis_date": analysis_date, "rule_version": SEGMENT_RULE_VERSION,
            })
    return out
