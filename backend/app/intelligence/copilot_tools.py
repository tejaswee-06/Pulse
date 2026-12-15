"""Growth tools for the ONE PULSE assistant (CFO, CMO and Operations roles are modes of it, not separate bots).

Each tool is deterministic, tenant-scoped and plan-gated. Each renderer turns a tool's output into short verified
fact lines in English or Hindi — the only sentences the language model is allowed to rephrase.
"""
from __future__ import annotations

from typing import Callable

from ..format_helpers import rupees
from ..growth import accounts, agents, customers as gcust, health, loyalty, operations, paytm, planning
from ..growth.data import GrowthData

# tool -> (plan feature, function)
TOOLS: dict[str, tuple[str, Callable]] = {
    "growth_score": ("growth_score", health.growth_score),
    "early_warnings": ("early_warning", health.early_warnings),
    "profit_leaks": ("profit_leaks", health.profit_leaks),
    "daily_summary": ("daily_summary", agents.daily_summary),
    "cfo_brief": ("ai_cfo", agents.cfo_brief),
    "cmo_brief": ("ai_cmo", agents.cmo_brief),
    "whatif_compare": ("what_if", planning.compare),
    "budget_plan": ("budget_allocator", planning.allocate),
    "cannibalisation": ("cannibalisation", planning.cannibalisation),
    "demand_forecast": ("demand_forecast", operations.demand),
    "peak_hours": ("staffing", operations.peak_hours),
    "margin": ("margin", operations.margin),
    "lifetime_value": ("lifetime_value", gcust.clv),
    "customer_groups": ("customer_groups", lambda g: {"clusters": gcust.clusters(g), "flow": gcust.customer_flow(g)}),
    "payment_analytics": ("payment_analytics", gcust.payment_analytics),
    "loyalty": ("loyalty_basic", lambda g: (loyalty.sync(g.db, g.mid, g.ref), loyalty.analytics(g.db, g.mid, g.ref))[1]),
    "referrals": ("referrals", lambda g: accounts.referrals_out(g.db, g.merchant, g.settings.frontend_url)),
    "subscription": ("assistant", lambda g: accounts.subscription_out(g.db, g.merchant)),
    "local_ideas": ("assistant", lambda g: paytm.local_suggestions(g.db, g.merchant)),
}

PAGE_DEFAULTS = {
    "home": ["daily_summary", "growth_score"], "customers": ["customer_groups", "lifetime_value"],
    "customer": ["customer_groups"], "payments": ["payment_analytics"], "campaigns": ["cmo_brief"],
    "campaign": ["cmo_brief"], "results": [], "monitor": [], "insights": ["profit_leaks", "early_warnings"],
    "products": ["demand_forecast"], "settings": ["subscription"], "loyalty": ["loyalty"], "money": ["cfo_brief"],
}
AGENT_TOOLS = {"cfo": ["cfo_brief", "profit_leaks"], "cmo": ["cmo_brief"], "ops": ["daily_summary", "demand_forecast"]}

INTENTS: list[tuple[tuple[str, ...], list[str], str | None]] = [
    (("profit", "margin", "expense", "cost", "costs", " rent", "salary", "मुनाफ़", "मुनाफा", "लागत", "खर्च", "ख़र्च",
      "munafa", "kharcha", "kharch", "nuksan", "loss", "नुकसान"), ["cfo_brief", "profit_leaks"], "cfo"),
    (("discount", "छूट", "chhoot", "chhut"), ["cfo_brief", "cannibalisation"], "cfo"),
    (("how is my business", "how's my business", "business doing", "how am i doing", "health", "score",
      "dhanda kaisa", "business kaisa", "दुकान कैसी", "व्यापार कैसा", "धंधा कैसा", "kaisa chal"), ["growth_score", "early_warnings"], None),
    (("today", "aaj", "आज", "daily", "summary", "सारांश"), ["daily_summary"], "ops"),
    (("stock", "inventory", "reorder", "स्टॉक", "माल"), ["demand_forecast"], "ops"),
    (("busy", "rush", "peak", "staff", "hours", "भीड़", "स्टाफ", "kab zyada"), ["peak_hours"], "ops"),
    (("promote", "promotion", "which product", "kya promote", "प्रमोट", "कौन सा उत्पाद"), ["demand_forecast", "cmo_brief"], "cmo"),
    (("campaign", "marketing", "advert", " ad ", "ads", "message", "whatsapp", "target", "कैंपेन", "विज्ञापन", "प्रचार"),
     ["cmo_brief"], "cmo"),
    (("bring back", "inactive", "win back", "lapsed", "वापस", "wapas", "vapas"), ["cmo_brief", "lifetime_value"], "cmo"),
    (("loyalty", "points", "reward", "redeem", "redemption", "लॉयल्टी", "पॉइंट", "इनाम", "रिवॉर्ड"), ["loyalty"], "cmo"),
    (("payment fail", "failure", "failed", "refund", "upi", "पेमेंट", "भुगतान", "रिफ़ंड", "fail"), ["payment_analytics"], "ops"),
    (("what if", "simulate", "compare", "agar", "अगर", "तुलना"), ["whatif_compare"], "cmo"),
    (("budget", "invest", "spend", "where should i put", "बजट", "निवेश", "kitna kharch"), ["budget_plan"], "cfo"),
    (("lifetime", "valuable", "high value", "most valuable", "may not return", "leave", "छोड़", "कीमती"), ["lifetime_value"], "cmo"),
    (("who should i target", "which customers", "kis grahak", "किन ग्राहकों", "segment"), ["customer_groups", "cmo_brief"], "cmo"),
    (("referral", " refer ", " refer a", "रेफ़र", "रेफर"), ["referrals"], None),
    (("my plan", "subscription", "upgrade", "pro plan", "growth plan", "starter plan", "प्लान", "सदस्यता"), ["subscription"], None),
    (("area", "location", "nearby", "local", "इलाक", "आसपास"), ["local_ideas"], None),
    (("decline", "declining", "falling", "drop", "down", "गिर", "kam ho", "ghat"), ["early_warnings", "growth_score"], None),
]


def select_growth_tools(question: str, page: str | None, agent: str) -> tuple[list[str], str]:
    q = f" {question.lower()} "
    tools: list[str] = []
    detected = None
    for keys, ts, ag in INTENTS:
        if any(k in q for k in keys):
            tools.extend(ts)
            detected = detected or ag
    chosen = agent if agent in AGENT_TOOLS else (detected or {"money": "cfo", "campaigns": "cmo", "campaign": "cmo",
                                                                "products": "ops", "home": "ops"}.get(page or "", "ops"))
    if agent in AGENT_TOOLS:
        tools.extend(AGENT_TOOLS[agent])
    if not tools:
        tools.extend(PAGE_DEFAULTS.get(page or "", []))
    return list(dict.fromkeys(tools))[:5], chosen


def run(g: GrowthData, names: list[str]) -> tuple[dict, list[str], list[dict]]:
    out, errors, locked = {}, [], []
    for n in names:
        feat, fn = TOOLS[n]
        if not accounts.has_feature(g.db, g.merchant, feat):
            need = accounts.min_plan_for(feat)
            locked.append({"tool": n, "feature": feat, "required_plan": need})
            errors.append(f"{n} needs the {accounts.PLANS[need]['name']} plan")
            continue
        try:
            out[n] = fn(g)
        except Exception:
            errors.append(f"{n} unavailable")
    return out, errors, locked


def _pick(fact: dict, lang: str) -> str:
    return fact["hi"] if lang == "hi" else fact["en"]


def render(name: str, data: dict, lang: str) -> list[str]:
    hi = lang == "hi"
    L: list[str] = []
    if name == "growth_score":
        if data.get("score") is None:
            L.append("व्यापार स्वास्थ्य स्कोर के लिए अभी पर्याप्त डेटा नहीं है।" if hi else "There is not enough data yet for a business health score.")
        else:
            L.append((f"व्यापार स्वास्थ्य स्कोर {data['score']}/100 ({data['label_hi']})।" if hi
                      else f"Business health score is {data['score']}/100 ({data['label']})."))
            for p in data.get("improving", [])[:1]:
                L.append(("अच्छा: " + p["detail_hi"]) if hi else ("Going well: " + p["detail"]))
            for p in data.get("needs_attention", [])[:2]:
                L.append(("ध्यान दें: " + p["detail_hi"]) if hi else ("Needs attention: " + p["detail"]))
    elif name == "early_warnings":
        for w in data.get("items", [])[:3]:
            L.append(f"{w['title_hi']}: {w['detail_hi']}" if hi else f"{w['title']}: {w['detail']}")
        if not data.get("items"):
            L.append("कोई चेतावनी नहीं — पिछली अवधि जैसा ही चल रहा है।" if hi else "No warning signs compared with the previous period.")
    elif name == "profit_leaks":
        for x in data.get("items", [])[:3]:
            amt = f" ({rupees(x['amount_paise'])} {x['amount_label']})" if x.get("amount_paise") else ""
            L.append(f"{x['title_hi']}: {x['detail_hi']}" if hi else f"{x['title']}: {x['detail']}{amt}")
        L.append(data["revenue_vs_profit"]["hi" if hi else "en"])
    elif name in ("daily_summary", "cfo_brief", "cmo_brief"):
        for f in data.get("facts", [])[:5]:
            L.append(_pick(f, lang))
        if name == "daily_summary" and data.get("today"):
            L.append(("आज के काम: " if hi else "Today: ") + "; ".join(t["text_hi" if hi else "text"].rstrip("।.") for t in data["today"]) + ("।" if hi else "."))
    elif name == "whatif_compare":
        for i in data.get("items", [])[:3]:
            sc = i["scenarios"][1] if i["scenarios"] else None
            if sc and sc["net_after_costs_paise"] is not None:
                be = (i.get("break_even") or {}).get("extra_conversion_pp")
                L.append((f"अगर {i['label_hi']}: लागत के बाद अनुमानित {rupees(round(sc['net_after_costs_paise'], -2))}"
                          + (f"; फ़ायदा तभी जब हर 100 में {be} ज़्यादा ग्राहक ख़रीदें" if be is not None else "") + " (अनुमान)।") if hi else
                         (f"If you {i['label'].lower()}: likely {rupees(round(sc['net_after_costs_paise'], -2))} after costs"
                          + (f"; it pays off only if about {be} more in every 100 customers buy" if be is not None else "") + " (estimate)."))
        L.append("ये अनुमान हैं, पक्के नतीजे नहीं।" if hi else "These are estimates, not guaranteed results.")
    elif name == "budget_plan":
        for a in data.get("allocations", [])[:3]:
            L.append((f"{a['label_hi']}: {rupees(a['amount_paise'])}" if hi else f"{a['label']}: {rupees(a['amount_paise'])} — {a['why']}"))
        L.append((f"बजट {rupees(data['budget_paise'])}; बचाकर रखें {rupees(data['keep_in_reserve_paise'])}।" if hi
                  else f"Budget {rupees(data['budget_paise'])}; keep {rupees(data['keep_in_reserve_paise'])} in reserve until results arrive."))
    elif name == "cannibalisation":
        for m in data.get("measured", [])[:2]:
            L.append((f"“{m['name']}” में ऑफ़र न पाने वाले {m['no_offer_conversion'] * 100:.0f}% ग्राहकों ने भी ख़रीदा।" if hi else m["plain"]))
        L.append(data["advice_hi" if hi else "advice"])
    elif name == "demand_forecast":
        low = [i for i in data.get("items", []) if i["restock_needed"]]
        if low:
            L.append(("स्टॉक कम: " if hi else "Low stock: ") + ", ".join(i["name"] for i in low[:3]))
        for i in data.get("items", [])[:3]:
            if i["forecast_units"] is not None:
                L.append((f"{i['name']}: अगले {i['horizon_days']} दिनों में लगभग {i['forecast_units']} यूनिट (अनुमान)।" if hi
                          else f"{i['name']}: about {i['forecast_units']} units in the next {i['horizon_days']} days (estimate)."))
        promo = [i for i in data.get("items", []) if i.get("promote")]
        if promo:
            L.append(("प्रमोट करने लायक (धीमा पर अच्छा मार्जिन): " if hi else "Worth promoting (slowing, good margin): ") + ", ".join(i["name"] for i in promo[:2]))
    elif name == "peak_hours":
        if data.get("status") != "OK":
            L.append("व्यस्त समय बताने के लिए पर्याप्त बिल नहीं हैं।" if hi else "Not enough bills yet to show busy hours.")
        else:
            for r in data.get("recommendations", [])[:3]:
                L.append(r["text_hi" if hi else "text"])
    elif name == "margin":
        if data.get("operating_profit_paise") is not None:
            L.append((f"{data['month']} का अनुमानित परिचालन मुनाफ़ा: {rupees(data['operating_profit_paise'])}।" if hi
                      else f"Operating profit for {data['month']}: {rupees(data['operating_profit_paise'])} (recorded costs only)."))
        else:
            L.append(data["note"])
    elif name == "lifetime_value":
        for gr in data.get("groups", []):
            L.append((f"{gr['label_hi']}: {gr['customers']} ग्राहक" if hi else f"{gr['label']}: {gr['customers']} customers ({gr['description']})"))
        if data.get("status") == "OK":
            L.append("यह आसान अनुमान है, पक्का नहीं।" if hi else "Customer value is a simple estimate of spend, not profit.")
    elif name == "customer_groups":
        for c in sorted(data["clusters"].get("items", []), key=lambda c: -c["customers"])[:4]:
            L.append(f"{c['label_hi']}: {c['customers']}" if hi else f"{c['label']}: {c['customers']} customers")
        fl = data["flow"]["current"]
        L.append((f"इस अवधि में {fl['new']} नए, {fl['repeat']} लौटे, {fl['lost']} छूटे।" if hi
                  else f"This period: {fl['new']} new, {fl['repeat']} returning and {fl['lost']} lost customers."))
    elif name == "payment_analytics":
        s = data["summary"]
        L.append((f"पिछले {data['window_days']} दिन: {s['successful']} सफल, {s['failed']} फ़ेल, {s['pending']} लंबित भुगतान।" if hi
                  else f"Last {data['window_days']} days: {s['successful']} successful, {s['failed']} failed and {s['pending']} pending payments"
                       + (f" ({s['success_rate'] * 100:.1f}% success)." if s["success_rate"] is not None else ".")))
        for r in data.get("recommendations", [])[:2]:
            L.append(r["text_hi" if hi else "text"])
    elif name == "loyalty":
        L.append((f"लॉयल्टी: {data['members']} सदस्य, {data['points_issued']} पॉइंट दिए, {data['points_redeemed']} रिडीम हुए; "
                  f"बकाया देनदारी {rupees(data['liability_paise'])}।" if hi else
                  f"Loyalty: {data['members']} members, {data['points_issued']} points issued, {data['points_redeemed']} redeemed; "
                  f"outstanding reward liability {rupees(data['liability_paise'])}."))
    elif name == "referrals":
        a = data["analytics"]
        L.append((f"आपका रेफ़रल कोड {data['code']}। {a['invited']} दुकानें आईं, {a['QUALIFIED']} योग्य।" if hi else
                  f"Your referral code is {data['code']}. {a['invited']} shops joined, {a['QUALIFIED']} qualified."))
    elif name == "subscription":
        L.append((f"आपका प्लान: {data['plan_name']} ({data['status']})।" if hi else f"Your plan: {data['plan_name']} ({data['status'].lower()})."))
    elif name == "local_ideas":
        for i in data.get("ideas", [])[:2]:
            L.append(i["text_hi" if hi else "text"])
    return [x for x in L if x]


DOWN_WORDS = ("decrease", "decreas", "declin", "falling", "fall", "drop", "down", "less", "low", "गिर", "कम", "घट",
              "kam ", "ghat", "gir ")
UP_WORDS = ("increas", "rising", "more failures", "बढ़", "badh")


def lead_lines(question: str, growth: dict, lang: str) -> list[str]:
    """A direct first sentence for common questions, computed from the same tool outputs (never guessed)."""
    q = f" {question.lower()} "
    hi = lang == "hi"
    out: list[str] = []
    asks_down = any(w in q for w in DOWN_WORDS)
    asks_up = any(w in q for w in UP_WORDS)
    cfo = growth.get("cfo_brief") or {}
    facts = {f["key"]: f for f in cfo.get("facts", [])}
    if asks_down and ("profit" in q or "munafa" in q or "मुनाफ" in q or "margin" in q) and "gross_margin" in facts:
        ch = facts["gross_margin"]["data"].get("change_percent")
        if ch is not None:
            out.append((f"आपका सकल मार्जिन घटा नहीं, {ch:+.1f}% बढ़ा है।" if hi else f"Your gross margin did not fall — it changed {ch:+.1f}%.")
                       if ch >= 0 else (f"हाँ, सकल मार्जिन {abs(ch):.1f}% घटा है।" if hi else f"Yes — gross margin fell {abs(ch):.1f}%."))
    if ("discount" in q or "छूट" in q or "chhoot" in q) and "discounts" in facts:
        out.append(_pick(facts["discounts"], lang))
    gs = growth.get("growth_score") or {}
    if asks_down and any(w in q for w in ("sale", "बिक्री", "bikri", "revenue")):
        rev = next((p for p in gs.get("parts", []) if p["key"] == "revenue_growth" and p["available"]), None)
        if rev:
            ch = rev["measured"].get("change_percent")
            if ch is not None:
                out.append((f"आपकी बिक्री गिर नहीं रही — {ch:+.1f}% बदली है।" if hi else f"Your sales are not falling — they changed {ch:+.1f}%.")
                           if ch >= 0 else (f"हाँ, बिक्री {abs(ch):.1f}% कम हुई है।" if hi else f"Yes — sales are down {abs(ch):.1f}%."))
    pa = growth.get("payment_analytics")
    if pa and asks_up and ("fail" in q or "फ़ेल" in q or "फेल" in q):
        cur, prev = pa["summary"]["failed"], pa["previous"]["failed"]
        out.append((f"फ़ेल भुगतान {'बढ़ रहे हैं' if cur > prev else 'नहीं बढ़ रहे'}: इस अवधि {cur}, पिछली अवधि {prev}।" if hi else
                    f"Payment failures are {'increasing' if cur > prev else 'not increasing'}: {cur} this period vs {prev} before."))
    return out


TOOL_PAGE = {"growth_score": "/app", "daily_summary": "/app", "early_warnings": "/app/insights",
             "profit_leaks": "/app/insights", "cfo_brief": "/app/insights", "cmo_brief": "/app/campaigns",
             "whatif_compare": "/app/campaigns", "budget_plan": "/app/campaigns", "cannibalisation": "/app/campaigns",
             "demand_forecast": "/app/insights/products", "peak_hours": "/app/insights/products",
             "margin": "/app/insights", "lifetime_value": "/app/customers", "customer_groups": "/app/customers",
             "payment_analytics": "/app/payments", "loyalty": "/app/settings/loyalty", "referrals": "/app/settings/referrals",
             "subscription": "/app/settings/plan", "local_ideas": "/app/settings/network"}
TOOL_LABEL = {"growth_score": ("See business health", "व्यापार स्वास्थ्य देखें"),
              "daily_summary": ("Open Home", "होम खोलें"), "early_warnings": ("See warnings", "चेतावनियाँ देखें"),
              "profit_leaks": ("See profit leaks", "मुनाफ़ा रिसाव देखें"), "cfo_brief": ("See money details", "पैसे का विवरण देखें"),
              "cmo_brief": ("See campaign ideas", "कैंपेन सुझाव देखें"), "whatif_compare": ("Open the what-if planner", "अगर-तो प्लानर खोलें"),
              "budget_plan": ("Open the budget planner", "बजट प्लानर खोलें"), "cannibalisation": ("See who buys anyway", "देखें कौन वैसे भी ख़रीदता है"),
              "demand_forecast": ("See stock & demand", "स्टॉक और माँग देखें"), "peak_hours": ("See busy hours", "व्यस्त समय देखें"),
              "margin": ("See expenses & profit", "ख़र्च और मुनाफ़ा देखें"), "lifetime_value": ("See valuable customers", "कीमती ग्राहक देखें"),
              "customer_groups": ("See customer groups", "ग्राहक समूह देखें"), "payment_analytics": ("See payment insights", "भुगतान जानकारी देखें"),
              "loyalty": ("Open loyalty", "लॉयल्टी खोलें"), "referrals": ("Open referrals", "रेफ़रल खोलें"),
              "subscription": ("See plans", "प्लान देखें"), "local_ideas": ("See partner shops", "पार्टनर दुकानें देखें")}


def open_page_actions(names: list[str], lang: str) -> list[dict]:
    out = []
    for n in names:
        if n in TOOL_PAGE:
            en, hi = TOOL_LABEL[n]
            out.append({"type": "OPEN_PAGE", "ref": f"open:{n}", "label": hi if lang == "hi" else en, "to": TOOL_PAGE[n]})
    return out[:3]
