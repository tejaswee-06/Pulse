"""Campaign recommendation engine (P2). Produces PROPOSALS only; nothing here can approve or execute.

Inputs are P1 features/segments/eligibility (computed by P1 code), invoice-level product data, inventory,
merchant budget and past campaign outcomes that are eligible for learning.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..assurance import engine, stats
from ..assurance.data import latest_stock, merchant_tz, p1_features, product_unit_economics, purchases, sku_daily_units
from ..database import utcnow
from ..models import Campaign, CampaignOutcomeFeedback, Merchant, MerchantSettings, Product
from ..p1_bridge import load_analytics_config
from . import forecast as fc
from .scoring import MODEL_VERSION, OBJECTIVES, score_customers

DEFAULT_DURATION = 10
DEFAULT_HOLDOUT = 20
DEFAULT_FIXED_COST_PAISE = 100_000          # Rs 1,000 (merchant edits it in the builder)
DEFAULT_MESSAGE_COST_PAISE = 50
DEFAULT_TARGET_LIFT_PP = 10.0
BUDGET_HEADROOM = 1.2


def product_insights(db: Session, merchant_id: str, as_of: datetime, lookback_days: int = 56,
                     horizon: int = DEFAULT_DURATION) -> list[dict]:
    """Per-SKU normal demand, margin, stock cover, trend and an evaluated forecast (or INSUFFICIENT_DATA)."""
    out = []
    start = as_of - timedelta(days=lookback_days)
    for p in db.scalars(select(Product).where(Product.merchant_id == merchant_id, Product.active.is_(True))):
        daily = sku_daily_units(db, merchant_id, p.sku, start, as_of)
        series = list(daily.values())
        rate = sum(series) / len(series) if series else 0
        half = len(series) // 2
        prev, cur = sum(series[:half]), sum(series[half:])
        trend = "INSUFFICIENT_DATA" if prev + cur < 10 else (
            "DECLINING" if cur < 0.8 * prev else ("INCREASING" if cur > 1.2 * prev else "STABLE"))
        econ = product_unit_economics(db, merchant_id, p.sku)
        stock = latest_stock(db, merchant_id, p.sku)
        f = fc.forecast(series, horizon)
        cover = round(stock / rate, 1) if stock is not None and rate > 0 else None
        out.append({**econ, "normal_units_per_day": round(rate, 3), "trend": trend, "stock_units": stock,
                    "stock_cover_days": cover, "forecast": f,
                    "needs_promotion": trend == "DECLINING" or (rate > 0 and cover is not None and cover > 45),
                    "restock_needed": cover is not None and cover < 7})
    return sorted(out, key=lambda r: (-r["normal_units_per_day"], r["sku"]))


def _past_outcomes(db: Session, merchant_id: str, include_demo: bool) -> dict[str, list[dict]]:
    q = select(CampaignOutcomeFeedback).where(CampaignOutcomeFeedback.merchant_id == merchant_id)
    if not include_demo:
        q = q.where(CampaignOutcomeFeedback.eligible_for_training.is_(True))
    out = defaultdict(list)
    for fb in db.scalars(q):
        if fb.validity_grade in ("A", "B"):
            out[fb.target_cohort].append({"campaign_id": fb.campaign_id, "verdict": fb.verdict,
                                          "discount_percent": (fb.recommendation or {}).get("recommended_offer", {})
                                          .get("discount_percent")})
    return out


def recommend(db: Session, settings, merchant_id: str, as_of: datetime | None = None, max_items: int = 3) -> dict:
    as_of = as_of or utcnow()
    tz = merchant_tz(db, merchant_id)
    feats = p1_features(db, settings.p1_project_dir, merchant_id, (as_of - timedelta(days=1)).astimezone(tz).date())
    min_n = int(load_analytics_config(str(settings.p1_project_dir))["repeat_purchase"]["min_denominator_for_rate"])
    merchant = db.get(Merchant, merchant_id)
    ms = db.get(MerchantSettings, merchant_id)
    budget_cap = ms.monthly_campaign_budget_paise if ms and ms.monthly_campaign_budget_paise else None
    products = product_insights(db, merchant_id, as_of)
    past = _past_outcomes(db, merchant_id, include_demo=bool(merchant and merchant.is_synthetic))
    base = purchases(db, merchant_id, as_of - timedelta(days=30), as_of)
    aov = round(sum(p.net_revenue_paise for p in base) / len(base)) if base else None

    # Product candidates: known margin, enough stock, and either declining or slow-moving.
    promo = [p for p in products if p["unit_margin_percent"] is not None and p["unit_margin_percent"] >= 20
             and (p["stock_cover_days"] is None or p["stock_cover_days"] >= 2 * DEFAULT_DURATION)
             and p["needs_promotion"]]
    promo.sort(key=lambda p: (-p["unit_margin_percent"], p["sku"]))

    recs, skipped = [], []
    for objective, meta in OBJECTIVES.items():
        scored = score_customers(feats, objective) if not feats.empty else None
        n = 0 if scored is None else len(scored)
        needed = math.ceil(min_n / (DEFAULT_HOLDOUT / 100))
        if n < needed:
            skipped.append({"objective": objective, "reason": "AUDIENCE_TOO_SMALL_FOR_MEASURABLE_TEST",
                            "eligible_customers": n, "needed": needed})
            continue
        reasons = [f"SEGMENT_{meta['segment']}", f"ELIGIBLE_AUDIENCE_{n}"]
        assumptions = ["Opportunity score is a deterministic ranking, not a probability.",
                       "Impact is unknown until measured against a holdout group."]
        mean_score = float(scored["opportunity_score"].mean())
        top = scored.head(max(1, n // 5))
        codes = defaultdict(int)
        for rc in top["reason_codes"]:
            for code in filter(None, rc.split(";")):
                codes[code] += 1
        reasons += [k for k, _ in sorted(codes.items(), key=lambda kv: -kv[1])[:3]]

        # Offer: never a discount to stable regulars; discount bounded by product margin.
        sel = [p["sku"] for p in promo[:2]] if objective in ("GROW_OCCASIONAL", "WIN_BACK") else []
        margins = [p["unit_margin_percent"] for p in promo if p["sku"] in sel]
        if objective == "RETAIN_REGULAR":
            declining = int((scored["reason_codes"].str.contains("VISITS_DECLINING")).sum())
            if declining < needed:
                skipped.append({"objective": objective, "reason": "REGULARS_BUY_ANYWAY_NO_DISCOUNT_NEEDED",
                                "declining_regulars": declining, "needed": needed})
                continue
            offer = {"offer_type": "NON_PRICE", "discount_percent": 0,
                     "description": "Thank-you message / early access. No discount: regulars already buy."}
            reasons.append("REGULARS_BUY_ANYWAY_AVOID_DISCOUNT")
        elif margins:
            disc = max(5, min(15, int(min(margins) * 0.4 // 5 * 5)))
            offer = {"offer_type": "PERCENT_OFF", "discount_percent": disc,
                     "description": f"{disc}% off selected products",
                     "max_discount_rule": "<= 40% of the lowest selected product margin"}
        else:
            offer = {"offer_type": "NON_PRICE", "discount_percent": 0,
                     "description": "Reminder message without a discount (product margin unknown)"}
            assumptions.append("No discount proposed because product cost (COGS) is missing or no product qualified.")

        # Learning loop: adjust using valid past outcomes for this cohort.
        prior = past.get(meta["segment"], [])
        factor = 1.0
        for o in prior:
            if o["verdict"] == "KEEP":
                factor *= 1.1
                reasons.append("PAST_TEST_KEEP")
            elif o["verdict"] == "STOP":
                factor *= 0.7
                reasons.append("PAST_TEST_STOPPED")
            elif o["verdict"] == "CHANGE" and offer["discount_percent"] and o["discount_percent"]:
                offer["discount_percent"] = max(5, min(offer["discount_percent"], o["discount_percent"] - 5))
                offer["description"] = f"{offer['discount_percent']}% off selected products"
                reasons.append("PAST_TEST_UNPROFITABLE_LOWER_DISCOUNT")

        n_h = round(n * DEFAULT_HOLDOUT / 100)
        n_t = n - n_h
        feas = min(1.0, n / (4 * needed))
        opp = round(min(100.0, (0.7 * mean_score + 30 * feas) * factor), 1)
        # Same historical baseline and spend estimator as preflight, plus headroom.
        target = "NEW_TO_OBSERVED_HISTORY" if meta["segment"] == "NO_PURCHASE_HISTORY" else meta["segment"]
        probe = Campaign(merchant_id=merchant_id, target_cohort=target, start_at=as_of,
                         end_at=as_of + timedelta(days=DEFAULT_DURATION))
        hist = engine.historical_cohort_conversion(db, settings, probe)
        p_base = hist["rate"] if hist["rate"] is not None else 0.1
        spend = engine.estimate_spend(n_t, p_base, DEFAULT_TARGET_LIFT_PP / 100, aov, offer["offer_type"],
                                      offer["discount_percent"], 0, DEFAULT_FIXED_COST_PAISE, DEFAULT_MESSAGE_COST_PAISE)
        suggested = math.ceil(spend["estimated_spend_paise"] * BUDGET_HEADROOM / 100_000) * 100_000   # whole Rs 1,000s
        if budget_cap is not None and suggested > budget_cap:
            reasons.append("ESTIMATED_SPEND_EXCEEDS_MERCHANT_BUDGET_CAP")
            assumptions.append("Estimated spend is above your monthly campaign budget; reduce the audience or discount.")
        mde = stats.mde_two_proportions(p_base, n_t, n_h)
        recs.append({
            "campaign_objective": objective,
            "objective_label": meta["label"],
            "target_segment_id": f"SEG_{merchant_id}_{meta['segment']}",
            "target_cohort": meta["segment"] if meta["segment"] != "NO_PURCHASE_HISTORY" else "NEW_TO_OBSERVED_HISTORY",
            "recommended_product_ids": sel,
            "recommended_offer": offer,
            "recommended_channel": "SIMULATED_MESSAGE",
            "recommended_duration_days": DEFAULT_DURATION,
            "recommended_holdout_percent": DEFAULT_HOLDOUT,
            "budget_suggestion": {"suggested_budget_paise": suggested, **spend,
                                  "basis": "same estimator as preflight: treatment x (historical cohort conversion + "
                                           "10 pt target lift) x average order x discount + messages + fixed cost, "
                                           "+20% headroom, rounded up to Rs 1,000",
                                  "historical_cohort_conversion": round(p_base, 4),
                                  "merchant_budget_cap_paise": budget_cap, "average_order_paise": aov},
            "recommended_fixed_cost_paise": DEFAULT_FIXED_COST_PAISE,
            "recommended_cost_per_message_paise": DEFAULT_MESSAGE_COST_PAISE,
            "recommended_min_detectable_effect_pp": DEFAULT_TARGET_LIFT_PP,
            "audience": {"eligible": n, "treatment": n_t, "holdout": n_h,
                         "approx_detectable_lift_pp": round(mde * 100, 1) if mde else None},
            "opportunity_score": opp,
            "reason_codes": reasons,
            "evidence_refs": [f"p1:customer_features@{(as_of - timedelta(days=1)).astimezone(tz).date()}",
                              f"p1:segment_rules:{meta['segment']}", "p1:eligibility_rules",
                              "pulse:sales_order_items", "pulse:inventory_snapshot"]
                             + [f"feedback:{o['campaign_id']}" for o in prior],
            "assumptions": assumptions,
            "model_version": MODEL_VERSION,
            "status": "PROPOSAL_REQUIRES_MERCHANT_APPROVAL",
        })
    recs.sort(key=lambda r: (-r["opportunity_score"], r["campaign_objective"]))
    return {"merchant_id": merchant_id, "as_of": as_of.isoformat(), "recommendations": recs[:max_items],
            "not_recommended": skipped, "products": products,
            "note": "Proposals only. A campaign runs only after preflight READY and explicit owner approval."}
