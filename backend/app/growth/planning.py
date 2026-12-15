"""B4 What-If Business Simulator, B5 Intelligent Growth Budget Allocator, B6 Campaign Cannibalisation Detector.

The simulator is an arithmetic model with every input visible:

    incremental orders  = treated customers × assumed extra conversion (low / likely / high)
    extra profit        = incremental orders × average bill × (margin − discount)
    discount on buyers who would have bought anyway
                        = treated customers × usual conversion × average bill × discount
    net                 = extra profit − that discount − message cost − fixed cost
    break-even          = the extra conversion at which net = 0

"Usual conversion" is the same historical cohort backtest the campaign preflight uses. The extra conversion is an
ASSUMPTION unless PULSE has a valid measured campaign for the same customer group, in which case that measured
result is used as the likely case and labelled as such. Estimates are never presented as guaranteed results.
"""
from __future__ import annotations

import math
from datetime import timedelta

from ..assurance import engine, stats
from ..intelligence.scoring import propensity_rank_score
from ..models import Campaign, CampaignOutcomeFeedback
from .data import GrowthData, reliability
from sqlalchemy import select

SIM_VERSION = "pulse.whatif.1.0.0"

STRATEGIES = {
    "NEW_CUSTOMERS": {"cohort": "NEW_TO_OBSERVED_HISTORY", "objective": "WELCOME_NEW",
                      "label": "Welcome new customers", "label_hi": "नए ग्राहकों का स्वागत",
                      "lift_pp": (2.0, 5.0, 9.0), "default_discount": 10,
                      "note": "Registered customers who have not bought yet. People outside your records cannot be estimated from your data."},
    "REPEAT_PURCHASE": {"cohort": "OCCASIONAL", "objective": "GROW_OCCASIONAL",
                        "label": "Get occasional customers to come back more", "label_hi": "कभी-कभार आने वालों को ज़्यादा बुलाना",
                        "lift_pp": (2.0, 5.0, 10.0), "default_discount": 10},
    "WIN_BACK": {"cohort": "LAPSED", "objective": "WIN_BACK",
                 "label": "Bring back customers who stopped visiting", "label_hi": "जो ग्राहक आना बंद कर चुके हैं उन्हें वापस लाना",
                 "lift_pp": (3.0, 7.0, 12.0), "default_discount": 10},
    "BASKET_SIZE": {"cohort": "ALL_ELIGIBLE", "objective": "PRODUCT_PUSH",
                    "label": "Grow the bill size (spend more, save more)", "label_hi": "बिल बढ़ाना (ज़्यादा ख़रीदें, ज़्यादा बचाएँ)",
                    "lift_pp": (1.0, 3.0, 6.0), "default_discount": 5, "aov_uplift": (0.03, 0.06, 0.10)},
    "LOYALTY": {"cohort": "ALL_ELIGIBLE", "objective": "RETAIN_REGULAR",
                "label": "Run a points loyalty programme", "label_hi": "पॉइंट्स लॉयल्टी कार्यक्रम",
                "lift_pp": (1.0, 2.5, 5.0), "default_discount": 1, "reward_rate": True},
    "PROMO_OFFER": {"cohort": "ALL_ELIGIBLE", "objective": "PRODUCT_PUSH",
                    "label": "Shop-wide promotional offer", "label_hi": "पूरी दुकान पर ऑफ़र",
                    "lift_pp": (1.0, 4.0, 8.0), "default_discount": 15},
}
COHORT_SEGMENT = {"NEW_TO_OBSERVED_HISTORY": "NO_PURCHASE_HISTORY", "OCCASIONAL": "OCCASIONAL", "LAPSED": "LAPSED",
                  "REGULAR": "REGULAR"}
DEFAULT_FIXED = 100_000
DEFAULT_MSG = 50


def _measured_lift(g: GrowthData, cohort: str) -> dict | None:
    """Most recent valid (grade A/B) measured incremental conversion for this cohort, if any."""
    rows = list(g.db.scalars(select(CampaignOutcomeFeedback).where(CampaignOutcomeFeedback.merchant_id == g.mid)
                             .order_by(CampaignOutcomeFeedback.recorded_at.desc())))
    seg = COHORT_SEGMENT.get(cohort, cohort)
    for fb in rows:
        if fb.validity_grade in ("A", "B") and fb.incremental_conversion_pp is not None and fb.target_cohort in (cohort, seg):
            return {"campaign_id": fb.campaign_id, "lift_pp": float(fb.incremental_conversion_pp),
                    "verdict": fb.verdict, "grade": fb.validity_grade}
    return None


def _hist(g: GrowthData, cohort: str, days: int) -> dict:
    """Preflight's own historical-cohort backtest, cached per request (it recomputes P1 features)."""
    cache = g.__dict__.setdefault("_hist_cache", {})
    if (cohort, days) not in cache:
        probe = Campaign(merchant_id=g.mid, target_cohort=cohort, start_at=g.ref, end_at=g.ref + timedelta(days=days))
        cache[(cohort, days)] = engine.historical_cohort_conversion(g.db, g.settings, probe)
    return cache[(cohort, days)]


def _audience(g: GrowthData, cohort: str) -> int:
    sc = g.segment_counts
    if cohort == "ALL_ELIGIBLE":
        return sum(v["eligible"] for k, v in sc.items() if k != "NO_PURCHASE_HISTORY")
    return sc.get(COHORT_SEGMENT.get(cohort, cohort), {}).get("eligible", 0)


def simulate(g: GrowthData, strategy: str, *, discount_percent: int | None = None, duration_days: int = 10,
             budget_paise: int | None = None, holdout_percent: int = 20) -> dict:
    if strategy not in STRATEGIES:
        raise ValueError("unknown strategy")
    s = STRATEGIES[strategy]
    cohort = s["cohort"]
    disc = s["default_discount"] if discount_percent is None else int(discount_percent)
    duration_days = max(3, min(60, int(duration_days)))
    n = _audience(g, cohort)
    aov = g.aov_30d()
    margin = g.margin_rate["rate"]
    hist = _hist(g, cohort, duration_days)
    p0 = hist["rate"]
    assumptions = [
        f"Usual conversion is a backtest: of customers in this group {duration_days} days ago, the share who bought in the next {duration_days} days.",
        "Extra conversion (low / likely / high) is an assumption, not a prediction.",
        "Only customers who agreed to be contacted are counted.",
        f"{holdout_percent}% of the group is kept aside so the real effect can be measured.",
    ]
    if s.get("note"):
        assumptions.append(s["note"])
    measured = _measured_lift(g, cohort)
    lifts = list(s["lift_pp"])
    lift_source = "ASSUMED"
    if measured:
        lifts[1] = max(0.0, measured["lift_pp"])
        lifts[0] = max(0.0, min(lifts[0], lifts[1]))
        lifts[2] = max(lifts[2], lifts[1])
        lift_source = "MEASURED_PAST_CAMPAIGN"
        assumptions.append(f"Likely case uses your own measured campaign result ({measured['lift_pp']:+.1f} pts, grade {measured['grade']}).")
    n_h = round(n * holdout_percent / 100)
    n_t = n - n_h
    blocked = []
    if n_t == 0:
        blocked.append("NO_ELIGIBLE_CUSTOMERS")
    if aov is None:
        blocked.append("NO_RECENT_SALES")
    if p0 is None:
        blocked.append("NO_HISTORY_FOR_BASELINE")
    if margin is None:
        assumptions.append("Product costs are missing, so profit cannot be estimated — only extra sales are shown.")
    reward = disc / 100
    if s.get("reward_rate"):
        assumptions.append(f"Points reward worth about {disc}% of each bill.")
    msg = n_t * DEFAULT_MSG
    fixed = DEFAULT_FIXED
    scenarios = []
    if not blocked:
        for label, lift in zip(("low", "likely", "high"), lifts):
            extra_orders = n_t * lift / 100
            aov_up = (s.get("aov_uplift") or (0, 0, 0))[("low", "likely", "high").index(label)]
            bill = aov * (1 + aov_up)
            extra_sales = extra_orders * bill * (1 - reward) + (n_t * p0 * aov * aov_up * (1 - reward))
            # every buyer (usual + extra) receives the discount / reward
            usual_discount = n_t * p0 * bill * reward
            extra_discount = extra_orders * bill * reward
            if margin is not None:
                extra_profit = extra_orders * bill * (margin - reward) + n_t * p0 * aov * aov_up * (margin - reward)
                net = extra_profit - usual_discount - msg - fixed
            else:
                extra_profit = net = None
            scenarios.append({"case": label, "extra_conversion_pp": round(lift, 2),
                              "extra_orders": round(extra_orders, 1),
                              "extra_sales_paise": round(extra_sales),
                              "discount_cost_paise": round(usual_discount + extra_discount),
                              "discount_on_usual_buyers_paise": round(usual_discount),
                              "message_cost_paise": msg, "fixed_cost_paise": fixed,
                              "total_cost_paise": round(usual_discount + extra_discount + msg + fixed),
                              "extra_profit_paise": round(extra_profit) if extra_profit is not None else None,
                              "net_after_costs_paise": round(net) if net is not None else None})
    breakeven = None
    if not blocked and margin is not None:
        per_order = aov * (margin - reward)
        if per_order <= 0:
            breakeven = {"possible": False, "reason": "The discount is larger than your product margin, so every extra order loses money."}
        else:
            need = (n_t * p0 * aov * reward + msg + fixed) / (n_t * per_order) * 100
            breakeven = {"possible": need <= 100, "extra_conversion_pp": round(need, 2),
                         "plain": f"It pays for itself only if about {need:.1f} more out of every 100 customers buy because of it."}
    spend = scenarios[1]["total_cost_paise"] if scenarios else None
    over_budget = budget_paise is not None and spend is not None and spend > budget_paise
    mde = stats.mde_two_proportions(p0, n_t, n_h) if p0 is not None and n_t and n_h else None
    return {"strategy": strategy, "label": s["label"], "label_hi": s["label_hi"], "objective": s["objective"],
            "cohort": cohort, "inputs": {"discount_percent": disc, "duration_days": duration_days,
                                         "holdout_percent": holdout_percent, "budget_paise": budget_paise},
            "audience": {"eligible": n, "treatment": n_t, "holdout": n_h},
            "baseline": {"usual_conversion": round(p0, 4) if p0 is not None else None, "history_n": hist.get("n"),
                         "average_bill_paise": aov, "margin_rate": margin},
            "lift_source": lift_source, "measured_reference": measured, "scenarios": scenarios,
            "break_even": breakeven, "blocked": blocked, "over_budget": over_budget,
            "measurable": {"detectable_lift_pp": round(mde * 100, 1) if mde else None,
                           "plain": (f"With this group size PULSE can detect a change of about {mde * 100:.1f} pts."
                                     if mde else "Group too small to measure reliably.")},
            "reliability": reliability(hist.get("n"), g.min_n),
            "assumptions": assumptions, "version": SIM_VERSION, "data_mode": g.data_mode,
            "disclaimer": "Estimates, not guaranteed results. The real effect is only known after a measured campaign."}


def compare(g: GrowthData, budget_paise: int | None = None, duration_days: int = 10) -> dict:
    items = [simulate(g, k, duration_days=duration_days, budget_paise=budget_paise) for k in STRATEGIES]
    def likely(i):
        sc = i["scenarios"][1] if i["scenarios"] else None
        return sc["net_after_costs_paise"] if sc and sc["net_after_costs_paise"] is not None else float("-inf")
    ranked = sorted(items, key=lambda i: -likely(i))
    return {"items": ranked, "data_mode": g.data_mode, "budget_paise": budget_paise,
            "note": "Ranked by the likely case after all costs. Compare before you spend; measure before you scale."}


# --------------------------------------------------------------------------------------- B5 budget allocator
BUCKETS = {
    "WIN_BACK": ("Retention", "ग्राहक बनाए रखना"), "REPEAT_PURCHASE": ("Retention", "ग्राहक बनाए रखना"),
    "LOYALTY": ("Retention", "ग्राहक बनाए रखना"), "NEW_CUSTOMERS": ("Acquisition", "नए ग्राहक"),
    "BASKET_SIZE": ("Discounts", "छूट"), "PROMO_OFFER": ("Discounts", "छूट"),
}


def allocate(g: GrowthData, budget_paise: int | None = None) -> dict:
    ms = g.settings_row
    budget = budget_paise if budget_paise is not None else (ms.monthly_campaign_budget_paise if ms else None)
    budget_source = "REQUEST" if budget_paise is not None else ("YOUR_SETTINGS" if budget else "DEFAULT")
    if not budget:
        budget = 2_000_000                                   # Rs 20,000 placeholder, clearly labelled
    sims = {k: simulate(g, k) for k in STRATEGIES}
    past = {e["objective"]: e for e in reversed(g.evaluations) if e["validity_grade"] in ("A", "B")}
    options = []
    for k, sim in sims.items():
        sc = sim["scenarios"][1] if sim["scenarios"] else None
        if not sc or sc["net_after_costs_paise"] is None:
            options.append({"strategy": k, "label": sim["label"], "label_hi": sim["label_hi"], "eligible": False,
                            "reason": "Not enough data or product costs to estimate profit." if not sim["blocked"]
                            else "Not enough data: " + ", ".join(sim["blocked"]).lower().replace("_", " ")})
            continue
        cost = sc["total_cost_paise"]
        roi = sc["net_after_costs_paise"] / cost if cost else 0
        ev = past.get(sim["objective"])
        verified = None
        if ev:
            verified = {"campaign_id": ev["campaign_id"], "verdict": ev["verdict"], "net_paise": ev["net_paise"]}
            if ev["verdict"] == "STOP":
                roi -= 1.0                                    # measured failure: strongly deprioritise
            elif ev["verdict"] == "KEEP" and (ev["net_paise"] or 0) > 0:
                roi += 0.5
        options.append({"strategy": k, "label": sim["label"], "label_hi": sim["label_hi"], "eligible": roi > 0,
                        "bucket": BUCKETS[k][0], "bucket_hi": BUCKETS[k][1], "needed_paise": cost,
                        "likely_net_paise": sc["net_after_costs_paise"], "return_per_rupee": round(roi, 2),
                        "verified_past": verified, "break_even": sim["break_even"],
                        "reason": None if roi > 0 else "Likely to lose money after costs."})
    rank = sorted([o for o in options if o["eligible"]], key=lambda o: -o["return_per_rupee"])
    left = budget
    alloc = []
    for o in rank:
        if left <= 0:
            break
        amt = min(left, o["needed_paise"])
        if amt < 50_000:                                       # do not spread money too thin (< Rs 500)
            continue
        alloc.append({"strategy": o["strategy"], "label": o["label"], "label_hi": o["label_hi"], "bucket": o["bucket"],
                      "bucket_hi": o["bucket_hi"], "amount_paise": int(amt), "likely_net_paise": o["likely_net_paise"],
                      "why": ("Measured before and it paid off." if o["verified_past"] and o["verified_past"]["verdict"] == "KEEP"
                              else "Best estimated return per rupee among your options."),
                      "test_first": not (o["verified_past"] and o["verified_past"]["verdict"] == "KEEP")})
        left -= amt
    sponsored = {"bucket": "Sponsored campaigns", "bucket_hi": "प्रायोजित कैंपेन", "available": False,
                 "reason": "Paid ads through Paytm Pi / Facebook / Instagram need an authorised connection. Not connected.",
                 "reason_hi": "Paytm Pi / Facebook / Instagram विज्ञापन के लिए अधिकृत कनेक्शन चाहिए। अभी जुड़ा नहीं है।"}
    return {"budget_paise": budget, "budget_source": budget_source, "allocations": alloc,
            "keep_in_reserve_paise": int(left), "options": options, "sponsored": sponsored,
            "data_mode": g.data_mode,
            "principle": "Spend first where your own measured results are positive; test small elsewhere; keep the rest until evidence arrives.",
            "principle_hi": "पहले वहाँ ख़र्च करें जहाँ आपके मापे गए नतीजे अच्छे हैं; बाकी जगह छोटा टेस्ट करें; बाकी पैसा सबूत आने तक बचाएँ।",
            "note": "Allocation uses estimates for untested options. Nothing is spent without your approval."}


# ------------------------------------------------------------------------------------- B6 cannibalisation
def cannibalisation(g: GrowthData) -> dict:
    """Who would probably buy without a discount — kept strictly apart from measured campaign effects."""
    f = g.feats
    groups = []
    if not f.empty:
        elig = f[f["eligibility_status"] == "ELIGIBLE"].copy()
        if not elig.empty:
            elig["organic"] = propensity_rank_score(elig).to_numpy()
            for seg, sub in elig.groupby("segment_key"):
                if seg == "NO_PURCHASE_HISTORY":
                    continue
                likely = int((sub["organic"] >= 0.55).sum())
                groups.append({"segment_key": seg, "customers": int(len(sub)), "likely_to_buy_anyway": likely,
                               "share": round(likely / len(sub), 4) if len(sub) else None})
    measured = []
    for e in g.evaluations:
        arms = e["arms"]
        t, h = arms.get("TREATMENT") or {}, arms.get("HOLDOUT") or {}
        if not t or not h or e["validity_grade"] not in ("A", "B"):
            continue
        tr, hr = t.get("conversion_rate"), h.get("conversion_rate")
        if not tr or hr is None:
            continue
        anyway_share = min(1.0, hr / tr)
        measured.append({"campaign_id": e["campaign_id"], "name": e["name"], "target_cohort": e["target_cohort"],
                         "offer_conversion": tr, "no_offer_conversion": hr,
                         "share_of_buyers_who_would_buy_anyway": round(anyway_share, 4),
                         "discount_paise": t.get("discounts_paise"),
                         "discount_on_would_buy_anyway_paise": round((t.get("discounts_paise") or 0) * anyway_share),
                         "verdict": e["verdict"], "grade": e["validity_grade"],
                         "plain": f"{hr * 100:.0f}% of customers who did NOT get the offer bought anyway, vs "
                                  f"{tr * 100:.0f}% who got it."})
    total_waste = sum(m["discount_on_would_buy_anyway_paise"] for m in measured)
    return {"likely_to_buy_anyway": groups, "measured": measured, "measured_waste_paise": total_waste,
            "data_mode": g.data_mode,
            "how_to_read": {
                "likely": "“Likely to buy anyway” is a ranking from how recently and often each customer buys. It is NOT "
                          "proof that an offer would be wasted on them.",
                "measured": "Measured figures come from campaigns with a comparison group: the share of customers who "
                            "bought without the offer is real evidence of purchases that would have happened anyway."},
            "advice": "Do not discount customers who buy anyway. Use a thank-you or loyalty points instead.",
            "advice_hi": "जो ग्राहक वैसे भी ख़रीदते हैं उन्हें छूट न दें। धन्यवाद संदेश या लॉयल्टी पॉइंट्स दें।",
            "version": "pulse.cannibalisation.1.0.0"}


def safe_int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


__all__ = ["simulate", "compare", "allocate", "cannibalisation", "STRATEGIES", "math"]
