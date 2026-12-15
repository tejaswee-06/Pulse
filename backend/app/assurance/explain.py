"""Merchant explanation layer.

Every sentence is rendered from a template whose numbers come ONLY from the backend evidence object.
An optional LLM rewriter may be plugged in, but its output is accepted only if every number it contains is
present in the evidence; otherwise the deterministic text is returned. The LLM can never change the verdict.
"""
from __future__ import annotations

import re
from collections.abc import Callable

VERDICT_TEXT = {
    "KEEP": ("This campaign earned more than it cost.", "Is campaign ne kharche se zyada kamaaya."),
    "CHANGE": ("Customers responded, but the offer is not paying for itself.",
               "Customers aaye, lekin offer ka kharcha zyada pad raha hai."),
    "STOP": ("This campaign did not bring extra customers and lost money.",
             "Is campaign se extra customers nahi aaye aur paisa gaya."),
    "INCONCLUSIVE": ("We cannot say yet whether this campaign worked.",
                     "Abhi pakka nahi keh sakte ki campaign chala ya nahi."),
}


def rupees(paise: int | None) -> str:
    if paise is None:
        return "unavailable"
    sign = "-" if paise < 0 else ""
    r = abs(paise) / 100
    whole = int(r)
    s = str(whole)
    if len(s) > 3:                                 # Indian grouping: 12,34,567
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = head + "," + tail
    frac = round((r - whole) * 100)
    return f"{sign}₹{s}" + (f".{frac:02d}" if frac else "")


def explain_result(result: dict, language: str = "en") -> dict:
    d = result["decision"]
    arms, inc = result["arms"], result["incremental"]
    t, h = arms["TREATMENT"], arms["HOLDOUT"]
    hi = language == "hinglish"
    lines: list[dict] = []

    def add(key, en, hg, **nums):
        lines.append({"key": key, "text": hg if hi else en, "numbers": nums})

    add("verdict", *VERDICT_TEXT[d["verdict"]], verdict=d["verdict"])
    if t["conversion_rate"] is not None and h["conversion_rate"] is not None:
        tp, hp = round(t["conversion_rate"] * 100, 1), round(h["conversion_rate"] * 100, 1)
        add("groups",
            f"{tp}% of the {t['assigned_customers']} customers who got the offer bought, versus {hp}% of the "
            f"{h['assigned_customers']} customers who did not.",
            f"Offer wale {t['assigned_customers']} customers mein se {tp}% ne kharida, bina offer wale "
            f"{h['assigned_customers']} mein se {hp}% ne.",
            treatment_rate=tp, holdout_rate=hp)
    reg = result.get("cohorts", {}).get("REGULAR_CUSTOMER")
    if reg and reg["HOLDOUT"]["assigned"]:
        hr = round((reg["HOLDOUT"]["conversion_rate"] or 0) * 100, 1)
        add("regulars",
            f"{hr}% of your regular customers bought even without the offer, so their purchases are not credited to the campaign.",
            f"Aapke regular customers mein se {hr}% ne bina offer ke bhi kharida, isliye unki khareedari campaign ki nahi maani gayi.",
            regular_holdout_rate=hr)
    if not result["contribution_available"]:
        add("cogs", "Profit impact is unavailable because product cost data is missing.",
            "Product ki cost ka data nahi hai, isliye profit ka hisaab nahi ho sakta.")
    else:
        net = result["net_campaign_contribution_paise"]
        ic = inc["contribution_paise"]
        add("money",
            f"Extra contribution from the campaign: {rupees(ic['estimate'])} (likely between {rupees(ic['ci95_low'])} "
            f"and {rupees(ic['ci95_high'])}). After {rupees(result['campaign_cost_paise'])} campaign cost, net: "
            f"{rupees(net['estimate'])}.",
            f"Campaign se extra kamaai: {rupees(ic['estimate'])} (lagbhag {rupees(ic['ci95_low'])} se "
            f"{rupees(ic['ci95_high'])}). {rupees(result['campaign_cost_paise'])} kharcha ghata ke: {rupees(net['estimate'])}.",
            incremental_contribution=ic["estimate"], net=net["estimate"], cost=result["campaign_cost_paise"])
    if result["unmatched"]["purchases"]:
        add("unmatched",
            f"{result['unmatched']['purchases']} verified payments could not be linked to a customer and are not used to judge the campaign.",
            f"{result['unmatched']['purchases']} payments kisi customer se link nahi hue, isliye campaign ke faisle mein nahi gine gaye.",
            unmatched=result["unmatched"]["purchases"])
    if result["integrity"]["status"] == "BROKEN":
        add("integrity", "The experiment data has problems: " + ", ".join(result["integrity"]["failing_checks"]) + ".",
            "Experiment ke data mein gadbad hai: " + ", ".join(result["integrity"]["failing_checks"]) + ".")
    add("next", d["next_action"], d["next_action"])
    return {"language": "hinglish" if hi else "en", "verdict": d["verdict"], "lines": lines,
            "source": "DETERMINISTIC_TEMPLATE", "numbers_from": "campaign evaluation evidence object"}


_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".").lstrip("-") for n in _NUM.findall(text)}


def guarded_rewrite(explanation: dict, rewriter: Callable[[str], str] | None) -> dict:
    """Let an optional LLM rephrase the text; reject the rewrite if it introduces any number not in the evidence."""
    base = " ".join(line["text"] for line in explanation["lines"])
    if rewriter is None:
        return explanation
    try:
        candidate = rewriter(base)
    except Exception:                                    # provider unavailable -> deterministic text
        return {**explanation, "llm_status": "UNAVAILABLE_FALLBACK"}
    if not numbers_in(candidate) <= numbers_in(base):
        return {**explanation, "llm_status": "REJECTED_INVENTED_NUMBERS"}
    return {**explanation, "llm_text": candidate, "llm_status": "ACCEPTED"}
