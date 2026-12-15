"""Customer population: archetypes, lifecycles, consent and hidden truth labels.

Time is handled internally as integer seconds from ``history_start 00:00`` in
merchant-local time ("local seconds"); conversion to ISO strings happens once.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .merchant_scenarios import ARCHETYPES, ScenarioParams

DAY = 86_400


@dataclass
class CustomerPopulation:
    customers: pd.DataFrame        # raw customer records (strings/None), no truth columns
    consent_events: pd.DataFrame   # raw consent events
    truth: pd.DataFrame            # hidden per-customer labels (scenario truth only)
    # arrays used by the transaction generator (aligned with truth rows)
    created_sec: np.ndarray
    rate_per_day: np.ndarray
    churn_day: np.ndarray
    lapse_affected: np.ndarray
    archetype: np.ndarray
    basket_paise: np.ndarray
    pay_method: np.ndarray


def customer_id(index: int, i: int) -> str:
    return f"CUSTOMER_{index * 100_000 + i + 1:06d}"


def generate_customers(p: ScenarioParams, gen_cfg: dict[str, Any], rng: np.random.Generator,
                       history_days: int, to_iso) -> CustomerPopulation:
    n = int(gen_cfg["customers_per_merchant"])
    ccfg, consent_cfg, pay = gen_cfg["customers"], gen_cfg["consent"], gen_cfg["payments"]
    D = history_days

    # --- archetype assignment (registered-only carved out first) -------------
    never = rng.random(n) < ccfg["never_purchased_share"]
    probs = np.array([p.archetype_mix[a] for a in ARCHETYPES])
    arche = rng.choice(np.array(ARCHETYPES, dtype=object), size=n, p=probs)
    arche = np.where(never, "registered_only", arche).astype(object)

    # --- registration time ---------------------------------------------------
    pre = rng.random(n) < ccfg["pre_existing_share"]
    pre_age = rng.integers(1, int(ccfg["pre_existing_max_age_days"]) + 1, size=n)
    w = 1.0 + p.acquisition_trend * (np.arange(D) / max(D - 1, 1) - 0.5) * 2
    w = np.clip(w, 0.05, None)
    new_day = rng.choice(D, size=n, p=w / w.sum())
    created_day = np.where(pre, -pre_age, new_day)
    created_sec = created_day * DAY + (p.hour_start * 3600) + rng.integers(0, 13 * 3600, size=n)

    # --- purchase rate, churn and lapse shock --------------------------------
    base_rate = np.array([p.archetypes.get(a, {}).get("rate_per_30d", 0.0) if a in p.archetypes else 0.0
                          for a in arche], dtype=float)
    rate_noise = rng.lognormal(mean=-0.045, sigma=0.3, size=n)
    rate_per_day = base_rate * rate_noise / 30.0
    monthly_churn = np.array([p.archetypes.get(a, {}).get("churn_monthly", 1.0) if a in p.archetypes else 1.0
                              for a in arche], dtype=float)
    daily_h = 1.0 - np.power(1.0 - np.clip(monthly_churn, 1e-6, 0.999999), 1.0 / 30.0)
    start_day = np.maximum(created_day, 0)
    churn_after = rng.geometric(daily_h)
    churn_day = start_day + churn_after  # first day with zero rate

    ls = p.lapse_shock
    lapse_affected = np.zeros(n, dtype=bool)
    if ls.enabled and ls.affected_share > 0:
        pool = np.isin(arche, ["regular", "occasional"]) & (created_day < ls.start_day - 28) & (churn_day > ls.start_day)
        lapse_affected = pool & (rng.random(n) < ls.affected_share)

    # --- basket size & payment preference ------------------------------------
    basket_paise = (p.basket_mean_rupees * 100 *
                    rng.lognormal(-(p.customer_basket_sigma ** 2) / 2, p.customer_basket_sigma, size=n))
    methods = list(pay["payment_method_mix"].keys())
    mprobs = np.array(list(pay["payment_method_mix"].values()), dtype=float)
    pay_method = rng.choice(np.array(methods, dtype=object), size=n, p=mprobs / mprobs.sum())

    # --- consent ---------------------------------------------------------------
    u = rng.random(n)
    g, d = consent_cfg["initial_granted"], consent_cfg["initial_denied"]
    consent = np.where(u < g, "GRANTED", np.where(u < g + d, "DENIED", None)).astype(object)
    opt_out = (consent == "GRANTED") & (rng.random(n) < consent_cfg["opt_out_during_history"])
    opt_lo = np.maximum(created_sec, 0) + 3600
    opt_out_sec = opt_lo + (rng.random(n) * np.maximum(D * DAY - opt_lo - 3600, 3600)).astype(np.int64)
    status = np.where(rng.random(n) < ccfg["deactivated_share"], "DEACTIVATED", "ACTIVE")

    ids = [customer_id(p.index, i) for i in range(n)]
    channel = np.where(pre, "IMPORTED_HISTORY", np.where(arche == "registered_only", "QR_OPT_IN", "QR_PAYMENT"))

    customers = pd.DataFrame({
        "customer_id": ids,
        "merchant_id": p.merchant_id,
        "customer_created_at": to_iso(created_sec),
        "first_purchase_at": None,  # filled by the transaction generator
        "consent_status": consent,
        "opt_out_status": np.where(opt_out, "OPTED_OUT", "NOT_OPTED_OUT"),
        "customer_status": status,
        "acquisition_channel": channel,
        "is_synthetic": True,
    })

    # --- consent events --------------------------------------------------------
    ev_rows = []
    for i in range(n):
        if consent[i] is not None:
            ev_rows.append((i, "CONSENT_GRANTED" if consent[i] == "GRANTED" else "CONSENT_DENIED",
                            int(created_sec[i]), "IMPORT" if pre[i] else "QR_FLOW"))
        if opt_out[i]:
            ev_rows.append((i, "OPT_OUT", int(opt_out_sec[i]), "MERCHANT_APP"))
    ev = pd.DataFrame(ev_rows, columns=["ci", "event_type", "sec", "source"]).sort_values(["sec", "ci"], kind="stable")
    ev_ing = ev["sec"].to_numpy() + rng.integers(5, 600, size=len(ev))
    consent_events = pd.DataFrame({
        "event_id": [f"EVT_{p.index * 10_000_000 + k + 1:08d}" for k in range(len(ev))],
        "merchant_id": p.merchant_id,
        "customer_id": [ids[i] for i in ev["ci"]],
        "event_type": ev["event_type"].to_numpy(),
        "event_timestamp": to_iso(ev["sec"].to_numpy()),
        "ingestion_timestamp": to_iso(ev_ing),
        "source": ev["source"].to_numpy(),
        "is_synthetic": True,
    })

    truth = pd.DataFrame({
        "customer_id": ids,
        "merchant_id": p.merchant_id,
        "scenario_id": p.scenario_id,
        "archetype": arche,
        "pre_existing": pre,
        "created_day": created_day,
        "base_rate_per_30d": np.round(rate_per_day * 30, 4),
        "churn_day": churn_day,
        "churned_within_history": churn_day < D,
        "lapse_shock_affected": lapse_affected,
    })
    return CustomerPopulation(customers, consent_events, truth, created_sec, rate_per_day, churn_day,
                              lapse_affected, arche, basket_paise, pay_method)
