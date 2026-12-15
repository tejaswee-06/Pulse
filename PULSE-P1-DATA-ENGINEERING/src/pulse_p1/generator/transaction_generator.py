"""Transaction history: purchases, payment failures/retries, refunds, reversals, ingestion lag."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .customer_generator import DAY, CustomerPopulation
from .merchant_scenarios import ScenarioParams

STATUS_VARIANTS = {
    "SUCCESS": ["success", "Succeeded", "SUCCESSFUL"],
    "FAILED": ["failed", "DECLINED"],
    "REFUNDED": ["refunded"],
    "REVERSED": ["reversed"],
}


def _intensity(p: ScenarioParams, pop: CustomerPopulation, D: int, history_start_dow: int) -> np.ndarray:
    n = len(pop.rate_per_day)
    days = np.arange(D)
    dow = np.array(p.dow_profile)[(history_start_dow + days) % 7]
    season = np.ones(D)
    for ev in p.seasonal_events:
        season[int(ev["start_day"]):int(ev["end_day"]) + 1] *= float(ev["multiplier"])
    created_day = np.floor_divide(pop.created_sec, DAY)
    # purchases by Poisson process start the day after registration (registration day has the forced purchase)
    first_poisson_day = np.where(created_day >= 0, created_day + 1, 0)
    alive = (days[None, :] >= first_poisson_day[:, None]) & (days[None, :] < pop.churn_day[:, None])
    lam = pop.rate_per_day[:, None] * dow[None, :] * season[None, :] * alive
    ls = p.lapse_shock
    if ls.enabled:
        shock = np.ones((n, D))
        shock[np.ix_(pop.lapse_affected, days >= ls.start_day)] = ls.rate_multiplier
        lam = lam * shock
    return lam


def generate_transactions(p: ScenarioParams, pop: CustomerPopulation, gen_cfg: dict[str, Any],
                          rng: np.random.Generator, D: int, history_start_dow: int, to_iso) -> pd.DataFrame:
    pay, ing = gen_cfg["payments"], gen_cfg["ingestion"]
    n = len(pop.rate_per_day)
    end_sec = D * DAY
    as_of_sec = end_sec + 2 * 3600

    # ---- purchase intentions ------------------------------------------------
    lam = _intensity(p, pop, D, history_start_dow)
    counts = rng.poisson(lam)
    ci, day = np.nonzero(counts)
    reps = counts[ci, day]
    ci, day = np.repeat(ci, reps), np.repeat(day, reps)
    hw = np.array(p.hour_weights, dtype=float)
    hour = rng.choice(len(hw), size=len(ci), p=hw / hw.sum())
    sec = day * DAY + (p.hour_start + hour) * 3600 + rng.integers(0, 3600, size=len(ci))

    created_day = np.floor_divide(pop.created_sec, DAY)
    forced = np.nonzero((created_day >= 0) & np.isin(pop.archetype, ["regular", "occasional", "rare", "one_time"]))[0]
    ci = np.concatenate([forced, ci])
    sec = np.concatenate([pop.created_sec[forced], sec])

    sigma = p.basket_sigma
    raw_amt = pop.basket_paise[ci] * rng.lognormal(-(sigma ** 2) / 2, sigma, size=len(ci))
    rupees = np.maximum(10, np.rint(raw_amt / 100)).astype(np.int64)
    amount = rupees * 100 + np.where(rng.random(len(ci)) < 0.1, 50, 0)
    method = np.where(rng.random(len(ci)) < 0.9, pop.pay_method[ci],
                      rng.choice(np.array(list(pay["payment_method_mix"]), dtype=object), size=len(ci)))

    # ---- payment attempts: failures and retries -----------------------------
    fail = rng.random(len(ci)) < pay["failure_rate"]
    retry = fail & (rng.random(len(ci)) < pay["retry_after_failure"])
    rows = {"ci": [], "sec": [], "type": [], "tstat": [], "amount": [], "method": [], "ref": []}

    def add(c, s, t, st, a, m, ref):
        rows["ci"].append(c); rows["sec"].append(s); rows["type"].append(t)
        rows["tstat"].append(st); rows["amount"].append(a); rows["method"].append(m); rows["ref"].append(ref)

    # failed attempts
    add(ci[fail], sec[fail], np.full(fail.sum(), "PURCHASE"), np.full(fail.sum(), "FAILED"),
        amount[fail], method[fail], np.full(fail.sum(), -1))
    succ_mask = ~fail | retry
    succ_sec = np.where(retry, sec + rng.integers(60, 600, size=len(ci)), sec)[succ_mask]
    s_ci, s_amt, s_method = ci[succ_mask], amount[succ_mask], method[succ_mask]
    n_fail = int(fail.sum())
    n_succ = len(s_ci)
    add(s_ci, succ_sec, np.full(n_succ, "PURCHASE"), np.full(n_succ, "SUCCESS"), s_amt, s_method, np.full(n_succ, -1))
    succ_row_idx = np.arange(n_fail, n_fail + n_succ)  # row index of each success in the concatenated table

    # ---- refunds and reversals (on successful purchases only) ---------------
    r = rng.random(n_succ)
    refund = r < pay["refund_rate"]
    reversal = (~refund) & (rng.random(n_succ) < pay["reversal_rate"])
    partial = rng.random(n_succ) < pay["partial_refund_share"]
    frac = rng.uniform(0.2, 0.8, size=n_succ)
    ref_amt = np.where(partial, np.maximum(100, (np.rint(s_amt * frac / 100) * 100)).astype(np.int64), s_amt)
    ref_sec = succ_sec + rng.integers(600, int(pay["max_refund_delay_days"]) * DAY + 1, size=n_succ)
    rev_sec = succ_sec + rng.integers(300, int(pay["max_reversal_delay_days"]) * DAY + 1, size=n_succ)
    refund &= ref_sec < end_sec
    reversal &= rev_sec < end_sec
    add(s_ci[refund], ref_sec[refund], np.full(refund.sum(), "REFUND"), np.full(refund.sum(), "REFUNDED"),
        ref_amt[refund], s_method[refund], succ_row_idx[refund])
    add(s_ci[reversal], rev_sec[reversal], np.full(reversal.sum(), "REVERSAL"), np.full(reversal.sum(), "REVERSED"),
        s_amt[reversal], s_method[reversal], succ_row_idx[reversal])

    df = pd.DataFrame({k: np.concatenate([np.asarray(x) for x in v]) for k, v in rows.items()})
    df["orig_row"] = np.arange(len(df))
    df = df.sort_values(["sec", "orig_row"], kind="stable").reset_index(drop=True)
    base = p.index * 10_000_000
    df["transaction_id"] = [f"TXN_{base + k + 1:08d}" for k in range(len(df))]
    id_by_orig = pd.Series(df["transaction_id"].to_numpy(), index=df["orig_row"].to_numpy())
    ref_ids = df["ref"].map(lambda x: id_by_orig[x] if x >= 0 else None)

    # ---- ingestion timestamps & late arrivals --------------------------------
    delay = rng.integers(5, int(ing["normal_delay_seconds_max"]) + 1, size=len(df))
    late = rng.random(len(df)) < ing["late_arrival_rate"]
    late_delay = rng.integers(int(ing["late_delay_hours_min"]) * 3600, int(ing["late_delay_hours_max"]) * 3600 + 1,
                              size=len(df))
    ing_sec = np.minimum(df["sec"].to_numpy() + np.where(late, late_delay, delay), as_of_sec)

    tstat = df["tstat"].to_numpy().astype(object)
    variant = rng.random(len(df)) < pay["status_variant_share"]
    for canon, opts in STATUS_VARIANTS.items():
        m = variant & (tstat == canon)
        tstat[m] = rng.choice(np.array(opts, dtype=object), size=int(m.sum()))
    pstat = np.where(df["tstat"].to_numpy() == "FAILED", "FAILED", "SUCCESS")

    cust_ids = pop.customers["customer_id"].to_numpy()
    out = pd.DataFrame({
        "transaction_id": df["transaction_id"],
        "merchant_id": p.merchant_id,
        "customer_id": cust_ids[df["ci"].to_numpy()],
        "transaction_timestamp": to_iso(df["sec"].to_numpy()),
        "ingestion_timestamp": to_iso(ing_sec),
        "amount_paise": df["amount"].astype("int64").astype(str),
        "currency": "INR",
        "transaction_status": tstat,
        "payment_status": pstat,
        "transaction_type": df["type"].to_numpy(),
        "payment_method": df["method"].to_numpy(),
        "refund_reference": np.where(df["type"] == "REFUND", ref_ids, None),
        "reversal_reference": np.where(df["type"] == "REVERSAL", ref_ids, None),
        "source_event_id": [f"SRCEVT_{p.index}{k + 1:09d}" for k in range(len(df))],
        "is_synthetic": True,
        "_order_sec": ing_sec,
        "_sec": df["sec"].to_numpy(),
        "_late_truth": late,
    })

    # first_purchase_at on the customer master (source-reported)
    purchasing = np.isin(pop.archetype, ["regular", "occasional", "rare", "one_time"])
    fp = np.where(purchasing, pop.customers["customer_created_at"].to_numpy(), None)
    pop.customers["first_purchase_at"] = fp
    return out
