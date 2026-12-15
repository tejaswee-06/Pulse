"""A1 Merchant Growth Score, A2 AI Profit Leak Detector and A3 Business Health Early Warning.

All three are deterministic and explainable. Each part of the score says what it measured, the two windows it
compared, its denominator and how many points it contributed; parts without enough data are left out (and the
remaining weights are re-normalised) instead of being guessed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from .data import GrowthData, Period, clamp, pct_change, reliability

SCORE_VERSION = "pulse.growth_score.1.0.0"

# Weights sum to 1.0. Business rationale is documented in docs/GROWTH_INTELLIGENCE.md.
WEIGHTS = {
    "revenue_growth": 0.22,
    "repeat_customers": 0.20,
    "new_customers": 0.12,
    "order_value": 0.10,
    "payment_success": 0.12,
    "campaign_profit": 0.12,
    "retention_risk": 0.12,
}

LABELS = {
    "revenue_growth": ("Sales growth", "बिक्री में बढ़त"),
    "repeat_customers": ("Customers coming back", "लौटकर आने वाले ग्राहक"),
    "new_customers": ("New customers", "नए ग्राहक"),
    "order_value": ("Average bill size", "औसत बिल"),
    "payment_success": ("Payments going through", "सफल भुगतान"),
    "campaign_profit": ("Campaigns that paid off", "मुनाफ़ा देने वाले कैंपेन"),
    "retention_risk": ("Customers you may lose", "जो ग्राहक छूट सकते हैं"),
}


def _band(score: float) -> dict:
    if score >= 70:
        return {"band": "STRONG", "label": "Growing well", "label_hi": "अच्छी बढ़त", "tone": "ok"}
    if score >= 50:
        return {"band": "STEADY", "label": "Steady", "label_hi": "स्थिर", "tone": "info"}
    if score >= 35:
        return {"band": "WATCH", "label": "Needs attention", "label_hi": "ध्यान देने की ज़रूरत", "tone": "warn"}
    return {"band": "AT_RISK", "label": "At risk", "label_hi": "जोखिम में", "tone": "bad"}


def growth_score(g: GrowthData) -> dict:
    cur, prev = g.period_stats(g.period(0)), g.period_stats(g.period(1))
    parts: list[dict] = []

    def add(key, score, detail, detail_hi, measured, enough=True):
        en, hi = LABELS[key]
        parts.append({"key": key, "label": en, "label_hi": hi, "weight": WEIGHTS[key],
                      "score": round(clamp(score), 1) if enough and score is not None else None,
                      "available": bool(enough and score is not None), "detail": detail, "detail_hi": detail_hi,
                      "measured": measured})

    ch = pct_change(cur["net_revenue_paise"], prev["net_revenue_paise"])
    add("revenue_growth", None if ch is None else 50 + ch * 2.5,
        f"Verified sales changed {ch:+.1f}% versus the previous {g.window_days} days." if ch is not None
        else "Not enough sales in the previous period to compare.",
        f"पिछले {g.window_days} दिनों की तुलना में बिक्री {ch:+.1f}% बदली।" if ch is not None
        else "तुलना के लिए पिछली अवधि में पर्याप्त बिक्री नहीं है।",
        {"current_paise": cur["net_revenue_paise"], "previous_paise": prev["net_revenue_paise"], "change_percent": ch},
        enough=prev["purchases"] >= g.min_n)

    cb = g.comeback()
    if cb["current"] is not None:
        level = cb["current"] / 0.6 * 100                      # 60%+ coming back = full marks (documented assumption)
        trend = 50 + (cb["change_pp"] or 0) * 5 if cb["change_pp"] is not None else level
        add("repeat_customers", 0.5 * level + 0.5 * trend,
            f"{cb['current'] * 100:.1f}% of last period's customers came back"
            + (f" ({cb['change_pp']:+.1f} pts vs before)." if cb["change_pp"] is not None else "."),
            f"पिछली अवधि के {cb['current'] * 100:.1f}% ग्राहक दोबारा आए"
            + (f" (पहले से {cb['change_pp']:+.1f} अंक)।" if cb["change_pp"] is not None else "।"),
            cb)
    else:
        add("repeat_customers", None, f"Needs at least {g.min_n} customers in a period to measure.",
            f"मापने के लिए एक अवधि में कम से कम {g.min_n} ग्राहक चाहिए।", cb, enough=False)

    nch = pct_change(cur["new_buyers"], prev["new_buyers"])
    add("new_customers", None if nch is None else 50 + nch * 1.5,
        f"{cur['new_buyers']} first-time customers this period vs {prev['new_buyers']} before." if nch is not None
        else "Too few first-time customers to compare.",
        f"इस अवधि में {cur['new_buyers']} नए ग्राहक, पहले {prev['new_buyers']}।" if nch is not None
        else "तुलना के लिए नए ग्राहक बहुत कम हैं।",
        {"current": cur["new_buyers"], "previous": prev["new_buyers"], "change_percent": nch},
        enough=prev["new_buyers"] >= 5)

    ach = pct_change(cur["average_order_paise"], prev["average_order_paise"])
    add("order_value", None if ach is None else 50 + ach * 2.5,
        f"Average bill changed {ach:+.1f}%." if ach is not None else "No bills to compare yet.",
        f"औसत बिल {ach:+.1f}% बदला।" if ach is not None else "तुलना के लिए बिल नहीं हैं।",
        {"current_paise": cur["average_order_paise"], "previous_paise": prev["average_order_paise"], "change_percent": ach},
        enough=cur["purchases"] >= g.min_n and prev["purchases"] >= g.min_n)

    sr = cur["payment_success_rate"]
    attempts = cur["payments_success"] + cur["payments_failed"]
    add("payment_success", None if sr is None else (sr - 0.90) / 0.09 * 100,
        f"{sr * 100:.1f}% of {attempts} payment attempts succeeded." if sr is not None else "No payment attempts recorded.",
        f"{attempts} भुगतान प्रयासों में से {sr * 100:.1f}% सफल रहे।" if sr is not None else "कोई भुगतान प्रयास दर्ज नहीं है।",
        {"success_rate": sr, "attempts": attempts}, enough=attempts >= g.min_n)

    valid = [e for e in g.evaluations if e["validity_grade"] in ("A", "B") and e["net_paise"] is not None]
    if valid:
        good = sum(1 for e in valid if e["verdict"] == "KEEP" and e["net_paise"] > 0)
        add("campaign_profit", good / len(valid) * 100,
            f"{good} of {len(valid)} measured campaigns earned more than they cost.",
            f"मापे गए {len(valid)} में से {good} कैंपेन ने लागत से ज़्यादा कमाया।",
            {"measured_campaigns": len(valid), "profitable": good})
    else:
        add("campaign_profit", None, "No campaign has been measured against a comparison group yet.",
            "अभी तक किसी कैंपेन को तुलना समूह के साथ मापा नहीं गया है।", {"measured_campaigns": 0}, enough=False)

    f = g.feats
    if not f.empty:
        active = f[f["segment_key"].isin(["REGULAR", "OCCASIONAL"])]
        risky = active[active["activity_trend"] == "DECLINING"]
        share = len(risky) / len(active) if len(active) else None
        add("retention_risk", None if share is None else 100 - share * 250,
            f"{len(risky)} of {len(active)} active customers are buying less often." if share is not None
            else "No active customers yet.",
            f"{len(active)} सक्रिय ग्राहकों में से {len(risky)} कम बार ख़रीद रहे हैं।" if share is not None
            else "अभी कोई सक्रिय ग्राहक नहीं है।",
            {"declining": len(risky), "active": len(active)}, enough=len(active) >= g.min_n)
    else:
        add("retention_risk", None, "No customer history yet.", "अभी ग्राहक इतिहास नहीं है।", {}, enough=False)

    avail = [p for p in parts if p["available"]]
    wsum = sum(p["weight"] for p in avail)
    for p in parts:
        p["points"] = round(p["score"] * p["weight"] / wsum, 1) if p["available"] and wsum else None
    total = round(sum(p["points"] for p in avail), 0) if avail else None
    coverage = round(wsum, 2)
    ranked = sorted(avail, key=lambda p: p["score"])
    improving = [p for p in sorted(avail, key=lambda p: -p["score"]) if p["score"] >= 60][:2]
    attention = [p for p in ranked if p["score"] < 50][:2]
    out = {
        "score": int(total) if total is not None else None,
        **(_band(total) if total is not None else {"band": "UNKNOWN", "label": "Not enough data yet",
                                                   "label_hi": "अभी पर्याप्त डेटा नहीं", "tone": "muted"}),
        "parts": parts, "coverage": coverage,
        "reliability": reliability(cur["purchases"], g.min_n, coverage),
        "improving": [{"key": p["key"], "label": p["label"], "label_hi": p["label_hi"], "detail": p["detail"],
                       "detail_hi": p["detail_hi"]} for p in improving],
        "needs_attention": [{"key": p["key"], "label": p["label"], "label_hi": p["label_hi"], "detail": p["detail"],
                             "detail_hi": p["detail_hi"]} for p in attention],
        "periods": {"current": cur["label"], "previous": prev["label"]},
        "version": SCORE_VERSION, "data_mode": g.data_mode,
        "method": "Weighted average of the parts that have enough data (weights re-normalised). Each part maps a "
                  "measured change onto 0-100 around 50 = no change. A health indicator, not a forecast.",
    }
    return out


# ---------------------------------------------------------------------------------------------- A2 leaks
def profit_leaks(g: GrowthData) -> dict:
    cur, prev = g.period_stats(g.period(0)), g.period_stats(g.period(1))
    leaks: list[dict] = []

    # 1. Discounts growing faster than revenue
    dch = pct_change(cur["discount_paise"], prev["discount_paise"])
    rch = pct_change(cur["net_revenue_paise"], prev["net_revenue_paise"])
    if cur["discount_paise"] > 0 and dch is not None and rch is not None and dch - rch >= 10:
        leaks.append({"id": "discounts_outpacing_sales", "severity": "HIGH" if dch - rch >= 30 else "MEDIUM",
                      "title": "Discounts are growing faster than sales",
                      "title_hi": "छूट बिक्री से तेज़ बढ़ रही है",
                      "detail": f"Discounts rose {dch:+.1f}% while sales changed {rch:+.1f}%.",
                      "detail_hi": f"छूट {dch:+.1f}% बढ़ी जबकि बिक्री {rch:+.1f}% बदली।",
                      "amount_paise": cur["discount_paise"], "amount_label": "discounts given this period",
                      "fix": "Lower the discount or limit it to customers who stopped visiting.",
                      "fix_hi": "छूट कम करें या सिर्फ़ उन ग्राहकों को दें जो आना बंद कर चुके हैं।",
                      "evidence": {"discount_change_percent": dch, "sales_change_percent": rch,
                                   "current_discount_paise": cur["discount_paise"],
                                   "previous_discount_paise": prev["discount_paise"]}})

    # 2. Campaigns whose measured cost exceeded what they earned (assurance engine evaluations)
    for e in g.evaluations:
        if e["net_paise"] is not None and e["net_paise"] < 0 and e["validity_grade"] in ("A", "B", "C"):
            leaks.append({"id": f"campaign_loss:{e['campaign_id']}", "severity": "HIGH" if e["net_high"] is not None and e["net_high"] < 0 else "MEDIUM",
                          "title": f"“{e['name']}” cost more than it earned",
                          "title_hi": f"“{e['name']}” की लागत कमाई से ज़्यादा रही",
                          "detail": "Measured against customers who did not get the offer, the extra profit did not cover discounts and costs.",
                          "detail_hi": "जिन ग्राहकों को ऑफ़र नहीं मिला उनसे तुलना में, अतिरिक्त मुनाफ़ा छूट और लागत को पूरा नहीं कर पाया।",
                          "amount_paise": -e["net_paise"], "amount_label": "net loss after costs (measured)",
                          "fix": "Use a smaller discount, a non-price offer, or stop this campaign type.",
                          "fix_hi": "कम छूट या बिना छूट वाला ऑफ़र आज़माएँ, या यह कैंपेन बंद करें।",
                          "evidence": {"verdict": e["verdict"], "validity_grade": e["validity_grade"],
                                       "net_contribution_paise": e["net_paise"],
                                       "interval_paise": [e["net_low"], e["net_high"]]}})

    # 3. Promotional customers who did not come back after the campaign ended
    for e in g.evaluations:
        end = e["end_at"]
        if end is None or end + timedelta(days=14) > g.ref:
            continue
        promo_buyers = {x.customer_key for x in g.rows if x.customer_key and x.campaign_id == e["campaign_id"]
                        and x.arm == "TREATMENT" and x.discount_paise > 0}
        if len(promo_buyers) < g.min_n:
            continue
        after = {x.customer_key for x in g.rows if x.customer_key in promo_buyers and end <= x.at < end + timedelta(days=28)}
        share_lost = 1 - len(after) / len(promo_buyers)
        if share_lost >= 0.5:
            leaks.append({"id": f"promo_no_return:{e['campaign_id']}", "severity": "MEDIUM",
                          "title": "Many offer customers did not return afterwards",
                          "title_hi": "ऑफ़र वाले कई ग्राहक बाद में नहीं लौटे",
                          "detail": f"{share_lost * 100:.0f}% of the {len(promo_buyers)} customers who used “{e['name']}” have not bought since it ended.",
                          "detail_hi": f"“{e['name']}” इस्तेमाल करने वाले {len(promo_buyers)} ग्राहकों में से {share_lost * 100:.0f}% ने उसके बाद नहीं ख़रीदा।",
                          "amount_paise": None, "amount_label": None,
                          "fix": "Follow up with a loyalty reward instead of another discount.",
                          "fix_hi": "एक और छूट की जगह लॉयल्टी रिवॉर्ड से संपर्क करें।",
                          "evidence": {"offer_customers": len(promo_buyers), "bought_again_28d": len(after),
                                       "note": "Pattern only; not proof that the offer caused the drop."}})

    # 4. Lines sold below cost because of a discount
    below = defaultdict(lambda: {"lines": 0, "loss_paise": 0})
    start = g.period(0).start
    for x in g.rows:
        if x.at < start or not x.has_invoice:
            continue
        for sku, net in x.line_net.items():
            cogs = x.line_cogs.get(sku)
            if cogs is not None and net < cogs:
                below[sku]["lines"] += 1
                below[sku]["loss_paise"] += cogs - net
    for sku, v in below.items():
        name = g.products[sku].name if sku in g.products else sku
        leaks.append({"id": f"below_cost:{sku}", "severity": "HIGH",
                      "title": f"{name} was sold below its cost", "title_hi": f"{name} लागत से कम में बिका",
                      "detail": f"{v['lines']} bill line(s) this period sold {name} for less than it cost you.",
                      "detail_hi": f"इस अवधि में {v['lines']} बिल लाइनों में {name} लागत से कम में बिका।",
                      "amount_paise": v["loss_paise"], "amount_label": "money lost below cost",
                      "fix": f"Cap discounts on {name} below its margin.",
                      "fix_hi": f"{name} पर छूट उसके मार्जिन से कम रखें।",
                      "evidence": {"sku": sku, **v}})

    # 5. Low-margin best sellers
    margins = []
    for sku, p in g.products.items():
        if p.base_cogs_paise is None:
            continue
        rev = sum(x.line_net.get(sku, 0) for x in g.rows if x.at >= start)
        units = sum(x.units.get(sku, 0) for x in g.rows if x.at >= start)
        if units:
            price = rev / units
            m = (price - p.base_cogs_paise) / price if price else None
            margins.append((sku, p.name, rev, m))
    total_rev = sum(r for _, _, r, _ in margins) or 0
    for sku, name, rev, m in margins:
        if m is not None and m < 0.25 and total_rev and rev / total_rev >= 0.2:
            leaks.append({"id": f"thin_margin:{sku}", "severity": "LOW",
                          "title": f"{name} sells a lot but earns little", "title_hi": f"{name} ख़ूब बिकता है पर कम कमाता है",
                          "detail": f"It is {rev / total_rev * 100:.0f}% of product sales at about {m * 100:.0f}% margin.",
                          "detail_hi": f"यह उत्पाद बिक्री का {rev / total_rev * 100:.0f}% है, मार्जिन लगभग {m * 100:.0f}%।",
                          "amount_paise": None, "amount_label": None,
                          "fix": "Avoid discounting it; promote higher-margin items alongside it.",
                          "fix_hi": "इस पर छूट न दें; इसके साथ ज़्यादा मार्जिन वाले उत्पाद बढ़ाएँ।",
                          "evidence": {"sku": sku, "share_of_product_sales": round(rev / total_rev, 4),
                                       "margin_rate": round(m, 4)}})

    sev = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    leaks.sort(key=lambda l: (sev[l["severity"]], -(l["amount_paise"] or 0)))
    return {"items": leaks, "data_mode": g.data_mode,
            "periods": {"current": cur["label"], "previous": prev["label"]},
            "revenue_vs_profit": {
                "en": "Higher sales do not always mean higher profit. Every rupee of discount, campaign cost, refund "
                      "and product cost comes out of what you keep. PULSE shows profit only where product costs are known.",
                "hi": "ज़्यादा बिक्री का मतलब हमेशा ज़्यादा मुनाफ़ा नहीं होता। छूट, कैंपेन लागत, रिफ़ंड और उत्पाद लागत का हर "
                      "रुपया आपकी कमाई से घटता है। PULSE मुनाफ़ा सिर्फ़ वहीं दिखाता है जहाँ उत्पाद लागत पता है।"},
            "margin": g.margin_rate,
            "note": "Leaks are patterns found in your records. Only campaign losses are measured against a comparison group."}


# ------------------------------------------------------------------------------------------- A3 warnings
def early_warnings(g: GrowthData) -> dict:
    cur, prev = g.period_stats(g.period(0)), g.period_stats(g.period(1))
    out: list[dict] = []

    def warn(code, severity, title, title_hi, detail, detail_hi, action, action_hi, to, evidence):
        out.append({"code": code, "severity": severity, "title": title, "title_hi": title_hi, "detail": detail,
                    "detail_hi": detail_hi, "action": action, "action_hi": action_hi, "action_to": to,
                    "evidence": evidence})

    rch = pct_change(cur["net_revenue_paise"], prev["net_revenue_paise"])
    if rch is not None and rch <= -10 and prev["purchases"] >= g.min_n:
        warn("FALLING_SALES", "HIGH" if rch <= -20 else "MEDIUM", "Sales are falling", "बिक्री गिर रही है",
             f"Verified sales are down {abs(rch):.1f}% versus the previous {g.window_days} days.",
             f"पिछले {g.window_days} दिनों की तुलना में बिक्री {abs(rch):.1f}% कम है।",
             "See which customers stopped buying", "देखें किन ग्राहकों ने ख़रीदना बंद किया", "/app/insights",
             {"current_paise": cur["net_revenue_paise"], "previous_paise": prev["net_revenue_paise"], "change_percent": rch})

    bch = pct_change(cur["buyers"], prev["buyers"])
    if bch is not None and bch <= -10 and prev["buyers"] >= g.min_n:
        warn("FEWER_CUSTOMERS", "MEDIUM", "Fewer customers are visiting", "कम ग्राहक आ रहे हैं",
             f"{cur['buyers']} customers bought this period, down from {prev['buyers']}.",
             f"इस अवधि में {cur['buyers']} ग्राहकों ने ख़रीदा, पहले {prev['buyers']}।",
             "Plan a win-back idea", "वापस लाने की योजना बनाएँ", "/app/campaigns",
             {"current": cur["buyers"], "previous": prev["buyers"], "change_percent": bch})

    cb = g.comeback()
    if cb["change_pp"] is not None and cb["change_pp"] <= -g.decline_pp:
        warn("REPEAT_DECLINING", "HIGH", "Fewer customers are coming back", "कम ग्राहक लौटकर आ रहे हैं",
             f"{cb['current'] * 100:.1f}% came back, down {abs(cb['change_pp']):.1f} points.",
             f"{cb['current'] * 100:.1f}% ग्राहक लौटे, {abs(cb['change_pp']):.1f} अंक कम।",
             "Start a loyalty reward or win-back test", "लॉयल्टी रिवॉर्ड या वापसी टेस्ट शुरू करें", "/app/customers",
             cb)

    pay_ch = pct_change(cur["payments_success"], prev["payments_success"])
    if pay_ch is not None and pay_ch <= -15 and prev["payments_success"] >= g.min_n:
        warn("PAYMENTS_DOWN", "MEDIUM", "Fewer payments are coming in", "कम भुगतान आ रहे हैं",
             f"{cur['payments_success']} verified payments vs {prev['payments_success']} before.",
             f"{cur['payments_success']} सत्यापित भुगतान, पहले {prev['payments_success']}।",
             "Check your payment connection", "भुगतान कनेक्शन जाँचें", "/app/payments",
             {"current": cur["payments_success"], "previous": prev["payments_success"], "change_percent": pay_ch})
    sr, psr = cur["payment_success_rate"], prev["payment_success_rate"]
    if sr is not None and sr < 0.95 and (cur["payments_success"] + cur["payments_failed"]) >= g.min_n:
        warn("PAYMENT_FAILURES", "MEDIUM", "More payments are failing", "ज़्यादा भुगतान फ़ेल हो रहे हैं",
             f"{(1 - sr) * 100:.1f}% of payment attempts failed" + (f" (was {(1 - psr) * 100:.1f}%)." if psr is not None else "."),
             f"{(1 - sr) * 100:.1f}% भुगतान प्रयास फ़ेल हुए।",
             "See failed payments", "फ़ेल भुगतान देखें", "/app/payments", {"success_rate": sr, "previous_success_rate": psr})

    # Short-term dip: last 7 days vs the average of the four weeks before (same length, all weekdays covered).
    last7 = g.period_stats(Period(g.ref - timedelta(days=7), g.ref))
    base = [g.period_stats(Period(g.ref - timedelta(days=7 * (k + 1)), g.ref - timedelta(days=7 * k)))["net_revenue_paise"]
            for k in range(1, 5)]
    avg = sum(base) / 4 if base else 0
    if avg > 0 and last7["purchases"] >= 5:
        dip = (last7["net_revenue_paise"] - avg) / avg * 100
        if dip <= -15:
            warn("SHORT_TERM_DIP", "LOW", "This week is slower than usual", "यह हफ़्ता सामान्य से धीमा है",
                 f"The last 7 days are {abs(dip):.0f}% below your usual week. It may be seasonal; watch next week.",
                 f"पिछले 7 दिन आपके सामान्य हफ़्ते से {abs(dip):.0f}% कम हैं। यह मौसमी हो सकता है।",
                 "See weekly pattern", "साप्ताहिक पैटर्न देखें", "/app/insights",
                 {"last_7_days_paise": last7["net_revenue_paise"], "usual_week_paise": round(avg), "change_percent": round(dip, 1)})

    measured = [e for e in g.evaluations if e["validity_grade"] in ("A", "B")]
    if len(measured) >= 1 and measured[0]["verdict"] in ("STOP", "CHANGE"):
        e = measured[0]
        warn("CAMPAIGN_EFFECTIVENESS", "LOW", "Your latest campaign did not pay off", "आपका पिछला कैंपेन फ़ायदेमंद नहीं रहा",
             f"“{e['name']}” was measured as “{'stop it' if e['verdict'] == 'STOP' else 'change it'}”.",
             f"“{e['name']}” का नतीजा: {'बंद करें' if e['verdict'] == 'STOP' else 'बदलें'}।",
             "See why", "कारण देखें", f"/app/results/{e['campaign_id']}", {"verdict": e["verdict"], "grade": e["validity_grade"]})

    for e in [x for x in g.campaigns if x.status == "RUNNING"]:
        from ..assurance import engine
        try:
            integ = engine.integrity(g.db, g.settings, e, g.ref)
        except Exception:      # an integrity read failure must not hide the other warnings
            integ = {}
        if integ.get("status") in ("BROKEN", "WARNING"):
            warn("CAMPAIGN_DATA", "HIGH" if integ["status"] == "BROKEN" else "MEDIUM",
                 f"Campaign results may be inaccurate: {e.name}", f"कैंपेन नतीजे गलत हो सकते हैं: {e.name}",
                 "PULSE found a problem checking whether this campaign's results are accurate.",
                 "PULSE को इस कैंपेन के नतीजों की जाँच में समस्या मिली।",
                 "Open the campaign monitor", "कैंपेन मॉनिटर खोलें", "/app/monitor", {"integrity": integ.get("status")})

    sev = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    out.sort(key=lambda w: sev[w["severity"]])
    status = "OK" if not out else ("ALERT" if any(w["severity"] == "HIGH" for w in out) else "WATCH")
    return {"status": status, "items": out, "data_mode": g.data_mode,
            "periods": {"current": cur["label"], "previous": prev["label"]},
            "note": "Early warnings compare your own recent records. They show what changed, not why."}
