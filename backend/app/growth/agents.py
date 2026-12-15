"""E13 AI Merchant CFO, E14 AI Merchant CMO, E15 AI Merchant Operations Agent — deterministic briefs.

These are not separate chatbots. Each brief is a set of verified facts (with English and Hindi wording) built from
the growth modules. The one PULSE assistant uses them as tools; Home, Insights and Campaigns show them as cards.
The language model may rephrase a brief but never adds numbers to it.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from ..models import Campaign, MerchantReferral, NetworkProfile, Partnership, RewardOffer
from ..format_helpers import rupees
from .data import GrowthData, Period, pct_change
from . import health, operations, planning

CHANNELS = [
    {"id": "SIMULATED_MESSAGE", "label": "PULSE message (simulated)", "label_hi": "PULSE संदेश (सिम्युलेटेड)",
     "state": "SIMULATED", "note": "Nothing is sent; delivery is simulated and labelled. Measurement is real."},
    {"id": "IN_STORE_MANUAL", "label": "At the counter", "label_hi": "काउंटर पर", "state": "AVAILABLE",
     "note": "You apply the offer when the customer visits."},
    {"id": "PAYTM_PI", "label": "Paytm Pi campaign", "label_hi": "Paytm Pi कैंपेन", "state": "SIMULATED",
     "note": "Channel adapter is a labelled simulator until Pi access is authorised."},
    {"id": "WHATSAPP", "label": "WhatsApp", "label_hi": "व्हाट्सऐप", "state": "NOT_CONNECTED",
     "note": "Needs WhatsApp Business API, approved templates and recorded consent."},
    {"id": "SMS", "label": "SMS", "label_hi": "SMS", "state": "NOT_CONNECTED",
     "note": "Needs DLT registration and an SMS provider."},
    {"id": "FACEBOOK_INSTAGRAM", "label": "Facebook / Instagram ads", "label_hi": "फ़ेसबुक / इंस्टाग्राम विज्ञापन",
     "state": "NOT_CONNECTED", "note": "Needs an authorised ads account and connection."},
]


def _fact(key, en, hi, **data):
    return {"key": key, "en": en, "hi": hi, "data": data}


# ------------------------------------------------------------------------------------------------- E15 Ops
def daily_summary(g: GrowthData) -> dict:
    day = Period(g.ref - timedelta(days=1), g.ref)
    st = g.period_stats(day)
    same = [g.period_stats(Period(day.start - timedelta(days=7 * k), day.end - timedelta(days=7 * k)))["net_revenue_paise"]
            for k in range(1, 5)]
    usual = round(sum(same) / len(same)) if same else 0
    ch = pct_change(st["net_revenue_paise"], usual)
    facts = [_fact("yesterday_sales",
                   f"Yesterday ({day.label(g.tz).split(' – ')[0]}) you made {rupees(st['net_revenue_paise'])} from {st['purchases']} bills"
                   + (f", {abs(ch):.0f}% {'above' if ch >= 0 else 'below'} a usual {day.start.astimezone(g.tz):%A}." if ch is not None else "."),
                   f"कल ({day.label(g.tz).split(' – ')[0]}) {st['purchases']} बिलों से {rupees(st['net_revenue_paise'])} की बिक्री हुई"
                   + (f", सामान्य {_hi_weekday(day.start.astimezone(g.tz).weekday())} से {abs(ch):.0f}% {'ज़्यादा' if ch >= 0 else 'कम'}।" if ch is not None else "।"),
                   sales_paise=st["net_revenue_paise"], bills=st["purchases"], usual_paise=usual, change_percent=ch)]
    pend = [t for t in g.txns if t.verified_status == "PENDING"]
    failed_day = [t for t in g.txns_in(day) if t.verified_status == "FAILED"]
    if pend or failed_day:
        facts.append(_fact("payments", f"{len(pend)} payment(s) waiting for confirmation and {len(failed_day)} failed yesterday.",
                           f"{len(pend)} भुगतान पुष्टि के इंतज़ार में, कल {len(failed_day)} फ़ेल हुए।",
                           pending=len(pend), failed=len(failed_day)))
    stock = [d for d in operations.demand(g)["items"] if d["restock_needed"]]
    if stock:
        names = ", ".join(s["name"] for s in stock[:3])
        facts.append(_fact("stock", f"Running low: {names}.", f"स्टॉक कम: {names}।", items=[s["sku"] for s in stock]))
    warn = health.early_warnings(g)
    if warn["items"]:
        w = warn["items"][0]
        facts.append(_fact("warning", f"{w['title']}: {w['detail']}", f"{w['title_hi']}: {w['detail_hi']}", code=w["code"]))
    actions = pending_actions(g)
    todo = []
    for a in actions:
        todo.append({"text": a["text"], "text_hi": a["text_hi"], "to": a["to"]})
    if warn["items"]:
        w = warn["items"][0]
        todo.append({"text": w["action"], "text_hi": w["action_hi"], "to": w["action_to"]})
    if stock:
        todo.append({"text": f"Reorder {stock[0]['name']}", "text_hi": f"{stock[0]['name']} दोबारा मँगाएँ", "to": "/app/insights/products"})
    if not todo:
        todo.append({"text": "Check your best idea to bring customers back", "text_hi": "ग्राहकों को वापस लाने का सबसे अच्छा सुझाव देखें",
                     "to": "/app/campaigns"})
    return {"date": day.label(g.tz).split(" – ")[0], "facts": facts, "today": todo[:3], "pending_actions": actions,
            "data_mode": g.data_mode, "agent": "OPERATIONS"}


def _hi_weekday(i: int) -> str:
    return ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"][i]


def pending_actions(g: GrowthData) -> list[dict]:
    db, mid = g.db, g.mid
    out = []
    by = {s: [c for c in g.campaigns if c.status == s] for s in ("DRAFT", "PREFLIGHT_READY", "PREFLIGHT_BLOCKED", "APPROVED")}
    for c in by["PREFLIGHT_READY"]:
        out.append({"kind": "APPROVE_CAMPAIGN", "text": f"“{c.name}” passed its readiness check — approve or decline it.",
                    "text_hi": f"“{c.name}” तैयार है — मंज़ूर करें या मना करें।", "to": f"/app/campaigns/{c.campaign_id}"})
    for c in by["DRAFT"] + by["PREFLIGHT_BLOCKED"]:
        out.append({"kind": "FINISH_CAMPAIGN", "text": f"“{c.name}” is a draft — run its readiness check.",
                    "text_hi": f"“{c.name}” ड्राफ़्ट है — तैयारी जाँच चलाएँ।", "to": f"/app/campaigns/{c.campaign_id}"})
    for c in by["APPROVED"]:
        out.append({"kind": "LAUNCH_CAMPAIGN", "text": f"“{c.name}” is approved but not started.",
                    "text_hi": f"“{c.name}” मंज़ूर है पर शुरू नहीं हुआ।", "to": f"/app/campaigns/{c.campaign_id}"})
    drafts = db.scalar(select(func.count()).select_from(RewardOffer).where(RewardOffer.merchant_id == mid, RewardOffer.status == "DRAFT")) or 0
    if drafts:
        out.append({"kind": "REVIEW_REWARD", "text": f"{drafts} reward offer draft(s) waiting for you.",
                    "text_hi": f"{drafts} रिवॉर्ड ऑफ़र ड्राफ़्ट आपका इंतज़ार कर रहे हैं।", "to": "/app/settings/loyalty"})
    q = db.scalar(select(func.count()).select_from(MerchantReferral).where(MerchantReferral.referrer_merchant_id == mid,
                                                                          MerchantReferral.status == "QUALIFIED")) or 0
    if q:
        out.append({"kind": "APPROVE_REFERRAL", "text": f"{q} referral reward(s) ready to approve.",
                    "text_hi": f"{q} रेफ़रल रिवॉर्ड मंज़ूरी के लिए तैयार।", "to": "/app/settings/referrals"})
    mine = db.scalar(select(NetworkProfile.id).where(NetworkProfile.merchant_id == mid))
    if mine:
        inc = db.scalar(select(func.count()).select_from(Partnership).where(Partnership.partner_profile_id == mine,
                                                                           Partnership.status == "PROPOSED")) or 0
        if inc:
            out.append({"kind": "PARTNER_REQUEST", "text": f"{inc} partner shop request(s) to review.",
                        "text_hi": f"{inc} पार्टनर दुकान अनुरोध देखें।", "to": "/app/settings/network"})
    return out


# ------------------------------------------------------------------------------------------------- E13 CFO
def cfo_brief(g: GrowthData) -> dict:
    cur, prev = g.period_stats(g.period(0)), g.period_stats(g.period(1))
    facts = []
    rch = pct_change(cur["net_revenue_paise"], prev["net_revenue_paise"])
    facts.append(_fact("revenue", f"Sales revenue was {rupees(cur['net_revenue_paise'])} in the last {g.window_days} days"
                       + (f" ({rch:+.1f}% vs before)." if rch is not None else "."),
                       f"पिछले {g.window_days} दिनों में बिक्री आय {rupees(cur['net_revenue_paise'])}"
                       + (f" (पहले से {rch:+.1f}%)।" if rch is not None else "।"),
                       current_paise=cur["net_revenue_paise"], previous_paise=prev["net_revenue_paise"], change_percent=rch))
    if cur["gross_margin_paise"] is not None and prev["gross_margin_paise"] is not None:
        mch = pct_change(cur["gross_margin_paise"], prev["gross_margin_paise"])
        mr = cur["gross_margin_paise"] / cur["invoice_net_revenue_paise"] if cur["invoice_net_revenue_paise"] else None
        pmr = prev["gross_margin_paise"] / prev["invoice_net_revenue_paise"] if prev["invoice_net_revenue_paise"] else None
        why = []
        if rch is not None and rch < 0:
            why.append(("lower sales", "कम बिक्री"))
        if mr is not None and pmr is not None and mr < pmr - 0.01:
            why.append(("thinner margins per bill", "हर बिल पर कम मार्जिन"))
        dch = pct_change(cur["discount_paise"], prev["discount_paise"])
        if dch is not None and dch > 10:
            why.append(("more discounts", "ज़्यादा छूट"))
        facts.append(_fact("gross_margin", f"Gross margin after product costs: {rupees(cur['gross_margin_paise'])}"
                           + (f" ({mch:+.1f}%)" if mch is not None else "")
                           + (f", mainly because of {', '.join(w[0] for w in why)}." if why and (mch or 0) < 0 else "."),
                           f"उत्पाद लागत के बाद सकल मार्जिन: {rupees(cur['gross_margin_paise'])}"
                           + (f" ({mch:+.1f}%)" if mch is not None else "")
                           + (f", मुख्य कारण: {', '.join(w[1] for w in why)}।" if why and (mch or 0) < 0 else "।"),
                           current_paise=cur["gross_margin_paise"], previous_paise=prev["gross_margin_paise"],
                           change_percent=mch, margin_rate=round(mr, 4) if mr is not None else None,
                           previous_margin_rate=round(pmr, 4) if pmr is not None else None))
    else:
        facts.append(_fact("gross_margin", "Profit cannot be calculated yet: some products have no cost price recorded.",
                           "मुनाफ़ा अभी नहीं निकाला जा सकता: कुछ उत्पादों की लागत दर्ज नहीं है।"))
    share = cur["discount_paise"] / cur["gross_paise"] if cur["gross_paise"] else None
    if share is not None:
        facts.append(_fact("discounts", f"You gave {rupees(cur['discount_paise'])} in discounts — {share * 100:.1f}% of sales before discount"
                           + (" (that is high; most shops aim for under 10%)." if share > 0.10 else "."),
                           f"आपने {rupees(cur['discount_paise'])} की छूट दी — छूट से पहले की बिक्री का {share * 100:.1f}%"
                           + (" (यह ज़्यादा है)।" if share > 0.10 else "।"),
                           discount_paise=cur["discount_paise"], share=round(share, 4)))
    best = sorted([e for e in g.evaluations if e["net_paise"] is not None and e["validity_grade"] in ("A", "B")],
                  key=lambda e: -e["net_paise"])
    if best and best[0]["net_paise"] > 0:
        b = best[0]
        facts.append(_fact("best_campaign", f"Best measured campaign: “{b['name']}”, {rupees(b['net_paise'])} extra profit after costs.",
                           f"सबसे अच्छा मापा गया कैंपेन: “{b['name']}”, लागत के बाद {rupees(b['net_paise'])} अतिरिक्त मुनाफ़ा।",
                           campaign_id=b["campaign_id"], net_paise=b["net_paise"], verdict=b["verdict"]))
    elif best:
        b = best[0]
        facts.append(_fact("best_campaign", f"No measured campaign has paid for itself yet; “{b['name']}” lost {rupees(-b['net_paise'])} after costs.",
                           f"अभी तक किसी मापे गए कैंपेन ने लागत नहीं निकाली; “{b['name']}” में लागत के बाद {rupees(-b['net_paise'])} का नुकसान हुआ।",
                           campaign_id=b["campaign_id"], net_paise=b["net_paise"], verdict=b["verdict"]))
    alloc = planning.allocate(g)
    acq = [a for a in alloc["allocations"] if a["bucket"] == "Acquisition"]
    facts.append(_fact("acquisition", (f"Suggested spend on new customers: {rupees(acq[0]['amount_paise'])} — test it first."
                                       if acq else "No spend on new-customer offers is suggested right now: the estimate does not pay back."),
                       (f"नए ग्राहकों पर सुझाया ख़र्च: {rupees(acq[0]['amount_paise'])} — पहले टेस्ट करें।"
                        if acq else "अभी नए ग्राहकों के ऑफ़र पर ख़र्च का सुझाव नहीं: अनुमान फ़ायदा नहीं दिखाता।"),
                       amount_paise=acq[0]["amount_paise"] if acq else 0))
    m = operations.margin(g)
    for r in m["rising_costs"]:
        facts.append(_fact("rising_cost", f"{r['category'].title()} costs rose {r['change_percent']:.0f}% this month.",
                           f"{r['category']} का ख़र्च इस महीने {r['change_percent']:.0f}% बढ़ा।", **r))
    if "OPERATING_EXPENSES" in m["missing"]:
        facts.append(_fact("expenses_missing", "Add rent, staff and other costs in Settings → Expenses to see real profit.",
                           "असली मुनाफ़ा देखने के लिए Settings → Expenses में किराया, स्टाफ़ आदि जोड़ें।"))
    leaks = health.profit_leaks(g)["items"]
    if leaks:
        facts.append(_fact("top_leak", f"Biggest profit leak: {leaks[0]['title']}.", f"सबसे बड़ा मुनाफ़ा रिसाव: {leaks[0]['title_hi']}।",
                           id=leaks[0]["id"]))
    return {"agent": "CFO", "facts": facts, "data_mode": g.data_mode,
            "note": "Money advice uses only verified sales, recorded product costs, stored campaign results and entered expenses."}


# ------------------------------------------------------------------------------------------------- E14 CMO
def cmo_brief(g: GrowthData, recommendations: dict | None = None) -> dict:
    from ..intelligence.recommend import recommend
    from .customers import clusters
    recs = recommendations or recommend(g.db, g.settings, g.mid, g.ref)
    items = recs.get("recommendations") or []
    facts = []
    if items:
        r = items[0]
        facts.append(_fact("top_idea", f"Best idea now: {r['objective_label']} — {r['audience']['eligible']} customers you may contact, "
                           f"{r['recommended_offer']['description']}.",
                           f"अभी सबसे अच्छा सुझाव: {planning.STRATEGIES.get(_strategy_for(r['campaign_objective']), {}).get('label_hi', r['objective_label'])} — "
                           f"{r['audience']['eligible']} ग्राहक जिनसे संपर्क कर सकते हैं।",
                           objective=r["campaign_objective"], eligible=r["audience"]["eligible"],
                           budget_paise=r["budget_suggestion"]["suggested_budget_paise"], days=r["recommended_duration_days"]))
    cl = clusters(g)
    top = sorted(cl["items"], key=lambda c: -c["net_revenue_90d_paise"])[:3]
    if top:
        facts.append(_fact("segments", "Your customer groups: " + "; ".join(f"{c['label']} {c['customers']}" for c in top) + ".",
                           "आपके ग्राहक समूह: " + "; ".join(f"{c['label_hi']} {c['customers']}" for c in top) + "।",
                           groups=[{"key": c["key"], "customers": c["customers"]} for c in top]))
    can = planning.cannibalisation(g)
    if can["measured"]:
        m0 = can["measured"][0]
        facts.append(_fact("cannibalisation", f"In “{m0['name']}”, {m0['no_offer_conversion'] * 100:.0f}% bought without the offer — "
                           "don't discount people who buy anyway.",
                           f"“{m0['name']}” में {m0['no_offer_conversion'] * 100:.0f}% ने बिना ऑफ़र के भी ख़रीदा — जो वैसे भी ख़रीदते हैं उन्हें छूट न दें।",
                           campaign_id=m0["campaign_id"]))
    cmp = planning.compare(g)
    best = [i for i in cmp["items"] if i["scenarios"] and i["scenarios"][1]["net_after_costs_paise"] is not None][:2]
    for b in best:
        sc = b["scenarios"][1]
        facts.append(_fact(f"whatif_{b['strategy'].lower()}",
                           f"What-if “{b['label']}”: likely {rupees(round(sc['net_after_costs_paise'], -2))} after costs (estimate).",
                           f"अगर “{b['label_hi']}”: लागत के बाद अनुमानित {rupees(round(sc['net_after_costs_paise'], -2))}।",
                           strategy=b["strategy"], net_paise=sc["net_after_costs_paise"]))
    return {"agent": "CMO", "facts": facts, "channels": channel_advice(g), "data_mode": g.data_mode,
            "note": "Ideas are proposals. Every campaign passes a readiness check and needs your approval."}


def _strategy_for(objective: str) -> str:
    return {"WIN_BACK": "WIN_BACK", "GROW_OCCASIONAL": "REPEAT_PURCHASE", "WELCOME_NEW": "NEW_CUSTOMERS",
            "RETAIN_REGULAR": "LOYALTY", "PRODUCT_PUSH": "PROMO_OFFER"}.get(objective, "WIN_BACK")


def channel_advice(g: GrowthData) -> dict:
    f = g.feats
    contactable = int((f["eligibility_status"] == "ELIGIBLE").sum()) if not f.empty else 0
    total = int(len(f)) if not f.empty else 0
    rec = "SIMULATED_MESSAGE" if contactable >= 2 * g.min_n else "IN_STORE_MANUAL"
    return {"recommended": rec, "contactable_customers": contactable, "customers": total, "channels": CHANNELS,
            "why": ("Enough customers agreed to hear from you for a measured message test." if rec == "SIMULATED_MESSAGE"
                    else "Too few customers agreed to be contacted; use the counter."),
            "why_hi": ("काफ़ी ग्राहकों ने संदेश के लिए सहमति दी है।" if rec == "SIMULATED_MESSAGE"
                       else "बहुत कम ग्राहकों ने सहमति दी है; काउंटर पर ऑफ़र दें।")}


AD_TEMPLATES = {
    "WIN_BACK": ("We miss you at {shop}! Come back this week and enjoy {offer}. Reply STOP to opt out.",
                 "{shop} पर हम आपको याद कर रहे हैं! इस हफ़्ते आइए और पाइए {offer_hi}। संदेश बंद करने के लिए STOP लिखें।"),
    "GROW_OCCASIONAL": ("Thanks for shopping at {shop}. Your next visit this week gets {offer}. Reply STOP to opt out.",
                        "{shop} पर ख़रीदारी के लिए धन्यवाद। इस हफ़्ते अगली बार आने पर {offer_hi}। संदेश बंद करने के लिए STOP लिखें।"),
    "RETAIN_REGULAR": ("You are one of our favourite customers at {shop} — thank you! New items are in; see you soon. Reply STOP to opt out.",
                       "आप {shop} के हमारे ख़ास ग्राहक हैं — धन्यवाद! नया सामान आया है; जल्द मिलते हैं। संदेश बंद करने के लिए STOP लिखें।"),
    "WELCOME_NEW": ("Welcome to {shop}! Enjoy {offer} on your first purchase. Reply STOP to opt out.",
                    "{shop} में आपका स्वागत है! पहली ख़रीद पर पाइए {offer_hi}। संदेश बंद करने के लिए STOP लिखें।"),
    "PRODUCT_PUSH": ("Fresh at {shop}: {products}. This week only, {offer}. Reply STOP to opt out.",
                     "{shop} पर ताज़ा: {products}। सिर्फ़ इस हफ़्ते {offer_hi}। संदेश बंद करने के लिए STOP लिखें।"),
}


def ad_copy_templates(shop: str, objective: str, discount_percent: int, products: list[str]) -> list[dict]:
    en, hi = AD_TEMPLATES.get(objective, AD_TEMPLATES["WIN_BACK"])
    offer = f"{discount_percent}% off" if discount_percent else "a special thank-you"
    offer_hi = f"{discount_percent}% की छूट" if discount_percent else "एक ख़ास तोहफ़ा"
    prod = ", ".join(products) if products else "our best sellers"
    return [{"language": "en", "text": en.format(shop=shop, offer=offer, products=prod), "source": "TEMPLATE"},
            {"language": "hi", "text": hi.format(shop=shop, offer_hi=offer_hi, products=prod), "source": "TEMPLATE"}]
