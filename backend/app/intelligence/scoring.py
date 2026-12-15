"""Deterministic opportunity scoring on P1 customer features.

The score is an OPPORTUNITY SCORE (0-100) for a given objective, built from documented P1 features. It is a
ranking aid with reason codes; it is NOT a probability and must never be displayed as one.
"""
from __future__ import annotations

import math

import pandas as pd

MODEL_VERSION = "pulse.opportunity.deterministic.1.0.0"

OBJECTIVES = {
    "WIN_BACK": {"segment": "LAPSED", "label": "Bring back customers who stopped visiting"},
    "GROW_OCCASIONAL": {"segment": "OCCASIONAL", "label": "Turn occasional customers into regulars"},
    "RETAIN_REGULAR": {"segment": "REGULAR", "label": "Protect regular customers whose visits are slowing"},
    "WELCOME_NEW": {"segment": "NO_PURCHASE_HISTORY", "label": "Welcome customers who have not bought yet"},
}


def _pct_rank(s: pd.Series) -> pd.Series:
    s = pd.to_numeric(s, errors="coerce").fillna(0)
    return s.rank(pct=True, method="average") if len(s) > 1 else pd.Series(1.0, index=s.index)


def score_customers(feats: pd.DataFrame, objective: str) -> pd.DataFrame:
    """Return customer_id, opportunity_score, reason_codes for the objective's P1 segment (eligible only)."""
    seg = OBJECTIVES[objective]["segment"]
    f = feats[(feats["segment_key"] == seg) & (feats["eligibility_status"] == "ELIGIBLE")].copy()
    if f.empty:
        return pd.DataFrame(columns=["customer_id", "opportunity_score", "reason_codes"])
    value = _pct_rank(f["net_purchase_paise"])
    repeat = (pd.to_numeric(f["qualifying_purchase_count"], errors="coerce").fillna(0) >= 2).astype(float)
    rec = pd.to_numeric(f["recency_days"], errors="coerce")
    reasons = [[] for _ in range(len(f))]
    if objective == "WIN_BACK":
        # 45-90 days since last visit is the most recoverable; very old lapses are harder.
        closeness = rec.map(lambda d: 1.0 if pd.notna(d) and d <= 90 else (0.6 if pd.notna(d) and d <= 150 else 0.25))
        score = 45 * value + 30 * repeat + 25 * closeness
        for i, (v, r, c) in enumerate(zip(value, repeat, closeness)):
            reasons[i] += ["HIGH_PAST_VALUE"] if v >= 0.7 else []
            reasons[i] += ["WAS_REPEAT_CUSTOMER"] if r else []
            reasons[i] += ["RECENTLY_LAPSED"] if c == 1.0 else (["LONG_LAPSED"] if c < 0.5 else [])
    elif objective == "GROW_OCCASIONAL":
        cur = pd.to_numeric(f["purchases_current_28d"], errors="coerce").fillna(0)
        freq = _pct_rank(f["frequency_90d"])
        trend_up = f["activity_trend"].isin(["INCREASING", "NEW_ACTIVITY"]).astype(float)
        score = 35 * freq + 25 * value + 20 * trend_up + 20 * (cur > 0).astype(float)
        for i, (fr, t, cc) in enumerate(zip(freq, trend_up, cur)):
            reasons[i] += ["CLOSE_TO_REGULAR_FREQUENCY"] if fr >= 0.7 else []
            reasons[i] += ["ACTIVITY_INCREASING"] if t else []
            reasons[i] += ["BOUGHT_IN_LAST_28_DAYS"] if cc > 0 else []
    elif objective == "RETAIN_REGULAR":
        declining = (f["activity_trend"] == "DECLINING").astype(float)
        score = 50 * declining + 30 * value + 20 * repeat
        for i, (dcl, v) in enumerate(zip(declining, value)):
            reasons[i] += ["VISITS_DECLINING"] if dcl else ["STABLE_REGULAR_BUYS_ANYWAY"]
            reasons[i] += ["HIGH_PAST_VALUE"] if v >= 0.7 else []
    else:  # WELCOME_NEW
        age = pd.to_numeric(f["account_age_days"], errors="coerce")
        fresh = age.map(lambda a: 1.0 if pd.notna(a) and a <= 30 else (0.6 if pd.notna(a) and a <= 90 else 0.3))
        score = 100 * fresh
        for i, fr in enumerate(fresh):
            reasons[i] += ["RECENTLY_REGISTERED"] if fr == 1.0 else ["REGISTERED_LONG_AGO_NO_PURCHASE"]
    out = pd.DataFrame({"customer_id": f["customer_id"].to_numpy(),
                        "opportunity_score": score.round(1).to_numpy(),
                        "reason_codes": [";".join(r) for r in reasons]})
    return out.sort_values(["opportunity_score", "customer_id"], ascending=[False, True]).reset_index(drop=True)


def propensity_rank_score(feats: pd.DataFrame) -> pd.Series:
    """Generic deterministic 'likely to buy soon anyway' rank used in the ML evaluation baseline.

    Higher = more recent and more frequent. Used to AVOID discounting customers who buy anyway."""
    rec = pd.to_numeric(feats["recency_days"], errors="coerce")
    r = rec.map(lambda d: 0.0 if pd.isna(d) else math.exp(-d / 30))
    f = pd.to_numeric(feats["frequency_90d"], errors="coerce").fillna(0)
    return (0.6 * r + 0.4 * (f / (f + 3))).astype(float)
