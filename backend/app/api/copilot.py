"""Merchant-scoped PULSE copilot endpoints. Data tools are deterministic and read-only."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..assurance import lifecycle
from ..database import utcnow
from ..growth import accounts, loyalty as loyalty_engine
from ..growth.data import GrowthData
from ..intelligence import copilot_tools as gtools, gemini
from ..intelligence.copilot import _synthetic_evidence_lines, deterministic_answer, llm_answer
from ..intelligence.dataset_tools import build_dataset_evidence
from ..intelligence.recommend import recommend
from ..models import Campaign
from ..services.auth import copilot_limiter
from . import assurance as assurance_api
from . import pages as pages_api
from .deps import Principal, current_principal, get_ctx, get_db, require_role


router = APIRouter(prefix="/api/v1/copilot", tags=["merchant-copilot"])


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1200)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1200)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    language: Literal["en", "hi", "hinglish", "auto"] = "en"
    # Which existing PULSE page the merchant is on (page-aware answers) and an optional advisor role.
    page: str | None = Field(default=None, max_length=40, pattern=r"^[a-z_]+$")
    agent: Literal["auto", "cfo", "cmo", "ops"] = "auto"
    channel: Literal["text", "voice"] = "text"


class RewardDraftIn(BaseModel):
    audience: Literal["NEW", "REGULAR", "INACTIVE", "HIGH_VALUE", "ALL"]
    reward_type: Literal["BONUS_POINTS", "PERCENT_OFF", "FLAT_OFF", "FREE_ITEM"] = "BONUS_POINTS"
    value: int = Field(ge=1, le=5000)
    points_cost: int = Field(default=0, ge=0, le=100_000)
    name: str = Field(min_length=2, max_length=120)


class DraftIn(BaseModel):
    objective: Literal["WIN_BACK", "GROW_OCCASIONAL", "RETAIN_REGULAR", "WELCOME_NEW", "PRODUCT_PUSH"]
    name: str | None = Field(default=None, max_length=120)
    language: Literal["en", "hi", "hinglish"] = "en"




def _selected_tools(question: str) -> list[str]:
    q = question.lower()
    tools = ["business_snapshot"]
    if any(k in q for k in ("customer", "customers", "churn", "lapse", "lapsed", "repeat", "retention", "who", "grahak", "ग्राहक", "किस", "kaun")):
        tools.append("customer_intelligence")
    if any(k in q for k in ("campaign", "offer", "target", "discount", "budget", "marketing", "recommend", "next", "कैंपेन", "ऑफर", "बजट", "kya karu", "क्या करूँ", "karu", "suggest")):
        tools.append("growth_recommendations")
    if any(k in q for k in ("campaign", "worked", "result", "roi", "profit", "paid", "impact", "previous", "कैंपेन", "काम किया", "pichla", "pichhle", "safal")):
        tools.append("campaign_outcomes")
    if any(k in q for k in ("declin", "drop", "down", "sales", "revenue", "why", "insight", "trend", "गिर", "कम", "बिक्री", "kyun", "ghat")):
        tools.append("business_insights")
    return list(dict.fromkeys(tools))



def _selected_dataset_tools(question: str) -> list[str]:
    """Route English/Hindi/Hinglish questions to merchant-scoped, aggregate-only tools."""
    q = question.lower()
    tools: list[str] = []
    if any(k in q for k in ("product", "products", "sku", "best seller", "bestseller", "slow moving", "item", "category", "categories", "profit", "margin", "sold the most", "सबसे ज़्यादा", "उत्पाद", "प्रोडक्ट", "श्रेणी", "मुनाफ़ा", "बिका")):
        tools.append("product_performance")
    if any(k in q for k in ("stock", "inventory", "reorder", "out of stock", "low stock", "stock more", "स्टॉक", "इन्वेंटरी", "स्टॉक बढ़", "कम हो रहा")):
        tools.append("inventory")
    if any(k in q for k in ("support", "ticket", "complaint", "complaints", "complaining", "complain", "customer issue", "refund issue", "शिकायत", "शिकायत कर", "समस्या")):
        tools.append("support_summary")
    if any(k in q for k in ("policy", "return policy", "opening hours", "store hours", "timing", "loyalty", "points rule", "payment method", "payment methods", "payment options", "upi", "भुगतान", "लॉयल्टी", "लॉयल्टी पॉइंट", "वापसी", "दुकान कितने बजे", "कितने बजे खुल", "नीति", "समय", "open hoti", "shop kitne baje", "store kitne baje", "opening time")):
        tools.extend(["merchant_profile", "knowledge_base"])
    if any(k in q for k in ("sales", "revenue", "payment", "failed payment", "payment failures", "refund", "बिक्री", "रेवेन्यू", "पेमेंट", "भुगतान फेल", "sell yesterday", "store sell", "sold yesterday", "how much did my store sell")):
        tools.append("sales_performance")
    if any(k in q for k in ("customer", "customers", "churn", "retention", "repeat", "lapsed", "inactive", "highest value", "high value", "valuable", "buying has slowed", "buying slow", "more than once", "एक से ज़्यादा", "खरीदारी कम", "ग्राहक", "कस्टमर")):
        tools.append("customer_health")
    if any(k in q for k in ("campaign", "offer", "roi", "impact", "worked", "holdout", "कैंपेन", "ऑफर", "पिछले कैंपेन")):
        tools.append("campaign_simulation")
    return list(dict.fromkeys(tools))

def _requested_sales_date(question: str) -> str | None:
    """Return an explicit date or a supported relative-date token for exact sales queries."""
    q = question.lower()
    for pattern, fmt in ((r"\b(20\d{2}-\d{2}-\d{2})\b", "%Y-%m-%d"),
                         (r"\b(\d{2}/\d{2}/20\d{2})\b", "%d/%m/%Y"),
                         (r"\b(\d{2}-\d{2}-20\d{2})\b", "%d-%m-%Y")):
        match = re.search(pattern, q)
        if match:
            try:
                return datetime.strptime(match.group(1), fmt).date().isoformat()
            except ValueError:
                return "UNSPECIFIED"
    if any(k in q for k in ("yesterday", "kal meri", "kal ki", "कल मेरी", "कल की")):
        return "YESTERDAY"
    if any(k in q for k in ("today", "aaj", "आज")):
        return "TODAY"
    if any(k in q for k in ("exact date", "date with no records", "exact sales for a date", "specific date")):
        return "UNSPECIFIED"
    return None


def _draft_suggestion(question: str, recs: list[dict]) -> dict | None:
    q = question.lower()
    objective = None
    if any(k in q for k in ("win back", "win-back", "lapsed", "inactive", "bring back", "वापस", "band ho", "lapse")):
        objective = "WIN_BACK"
    elif any(k in q for k in ("occasional", "grow visits", "increase frequency", "कम आते", "kabhi", "frequency")):
        objective = "GROW_OCCASIONAL"
    elif any(k in q for k in ("regular", "loyal", "retain", "loyalty", "नियमित")):
        objective = "RETAIN_REGULAR"
    elif any(k in q for k in ("new customer", "welcome new", "first purchase", "नए ग्राहक")):
        objective = "WELCOME_NEW"
    elif any(k in q for k in ("product", "sku", "promote", "item", "उत्पाद")):
        objective = "PRODUCT_PUSH"
    match = next((r for r in recs if r.get("campaign_objective") == objective), None) if objective else None
    if not match and any(k in q for k in ("campaign", "offer", "discount", "target", "कैंपेन", "ऑफर")):
        match = recs[0] if recs else None
    if not match:
        return None
    return {"objective": match.get("campaign_objective"), "label": match.get("objective_label"),
            "target_cohort": match.get("target_cohort"), "status": "PROPOSAL_REQUIRES_MERCHANT_REVIEW"}


DEVANAGARI = re.compile(r"[\u0900-\u097F]")
HINGLISH_WORDS = ("kya", "kaise", "kitna", "kitni", "mera", "meri", "mere", "dukaan", "dukan", "grahak", "bikri",
                  "kal ", "aaj", "kyun", "karu", "karo", "chahiye", "hai", "nahi", "batao", "bataiye")


def detect_language(text: str, requested: str) -> str:
    if requested != "auto":
        return requested
    if DEVANAGARI.search(text):
        return "hi"
    t = f" {text.lower()} "
    return "hinglish" if sum(1 for w in HINGLISH_WORDS if w in t) >= 2 else "en"


def _reward_suggestion(question: str, lang: str) -> dict | None:
    q = question.lower()
    if not any(k in q for k in ("loyalty", "reward", "points", "लॉयल्टी", "इनाम", "रिवॉर्ड", "पॉइंट")):
        return None
    if not any(k in q for k in ("create", "make", "start", "set up", "offer", "banao", "बनाओ", "बनाएँ", "शुरू", "chalu")):
        return None
    audience = ("INACTIVE" if any(k in q for k in ("inactive", "lapsed", "bring back", "वापस", "wapas")) else
                "NEW" if any(k in q for k in ("new", "first", "नए", "naye")) else
                "HIGH_VALUE" if any(k in q for k in ("high value", "best", "vip", "कीमती")) else "REGULAR")
    base = {"NEW": (50, "Welcome bonus: 50 points on the first purchase", "स्वागत बोनस: पहली ख़रीद पर 50 पॉइंट"),
            "REGULAR": (20, "Thank-you points for regulars", "नियमित ग्राहकों के लिए धन्यवाद पॉइंट"),
            "INACTIVE": (100, "Come-back bonus: 100 points on return", "वापसी बोनस: लौटने पर 100 पॉइंट"),
            "HIGH_VALUE": (150, "VIP bonus: 150 points", "VIP बोनस: 150 पॉइंट")}[audience]
    return {"audience": audience, "reward_type": "BONUS_POINTS", "value": base[0], "points_cost": 0,
            "name": base[2] if lang == "hi" else base[1], "status": "PROPOSAL_REQUIRES_MERCHANT_REVIEW"}


def _speakable(text: str, limit: int) -> str:
    t = re.sub(r"[*_#`>]+", "", text)
    t = re.sub(r"\s*\n+\s*", " ", t).strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def _campaign_tool(db: Session, merchant_id: str) -> dict:
    rows = list(db.scalars(select(Campaign).where(Campaign.merchant_id == merchant_id)
                           .order_by(Campaign.created_at.desc()).limit(12)))
    items = []
    for c in rows:
        ev = (c.result or {}).get("evaluation") or {}
        dec = (ev.get("decision") or {}).get("verdict")
        net = (ev.get("net_campaign_contribution_paise") or {}).get("estimate")
        items.append({"campaign_id": c.campaign_id, "name": c.name, "status": c.status,
                     "objective": c.objective, "target_cohort": c.target_cohort, "verdict": dec,
                     "net_contribution_paise": net, "data_mode": c.data_mode})
    return {"items": items, "source": "PULSE campaign records; only stored evaluations are reported"}



@router.post("/chat")
def chat(req: ChatIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
        ctx=Depends(get_ctx)):
    merchant_id = p.merchant.merchant_id
    if not copilot_limiter.allow(merchant_id):
        raise HTTPException(429, "Copilot request limit reached. Please wait and try again.")
    accounts.consume(db, p.merchant, "assistant_messages")
    db.commit()
    language = detect_language(req.message, req.language)
    selected = _selected_tools(req.message)
    facts = {}
    tool_errors = []
    if "business_snapshot" in selected:
        try:
            facts["business_snapshot"] = assurance_api.dashboard(days=30, as_of=None, p=p, db=db, ctx=ctx)
        except Exception:
            facts["business_snapshot"] = {"unavailable": True}
            tool_errors.append("business_snapshot unavailable")
    if "business_insights" in selected:
        try:
            facts["insights"] = pages_api.insights(as_of=None, p=p, db=db, ctx=ctx)
        except Exception:
            facts["insights"] = {"unavailable": True}
            tool_errors.append("business_insights unavailable")
    if "customer_intelligence" in selected:
        try:
            customer_data = assurance_api.customers(cohort=None, q=None, status=None, page=1, page_size=25, p=p, db=db, ctx=ctx)
            # Exclude individual pseudonymous customer rows; expose only aggregate cohorts.
            facts["customer_intelligence"] = {"total": customer_data.get("total"),
                                              "cohorts": customer_data.get("cohorts"),
                                              "source": customer_data.get("source")}
        except Exception:
            facts["customer_intelligence"] = {"unavailable": True}
            tool_errors.append("customer_intelligence unavailable")
    if "growth_recommendations" in selected:
        try:
            facts["recommendations"] = assurance_api.recommendations(as_of=None, p=p, db=db, ctx=ctx)
        except Exception:
            facts["recommendations"] = {"recommendations": [], "unavailable": True}
            tool_errors.append("growth_recommendations unavailable")
    if "campaign_outcomes" in selected:
        try:
            facts["campaign_outcomes"] = _campaign_tool(db, merchant_id)
        except Exception:
            facts["campaign_outcomes"] = {"items": [], "unavailable": True}
            tool_errors.append("campaign_outcomes unavailable")

    # Growth tools (health, money, marketing, operations, loyalty...), chosen by intent, page and advisor role.
    growth_names, agent = gtools.select_growth_tools(req.message, req.page, req.agent)
    growth: dict = {}
    locked: list[dict] = []
    if growth_names:
        try:
            g = GrowthData(db, ctx.settings, p.merchant)
            growth, errs, locked = gtools.run(g, growth_names)
            tool_errors.extend(errs)
            db.commit()
        except Exception:
            db.rollback()
            tool_errors.append("growth_tools unavailable")
    if growth:
        facts["growth"] = growth
        selected.extend(f"growth:{n}" for n in growth)

    # The expanded merchant dataset is a synthetic demonstration source. It is accessible only
    # to already-authenticated synthetic tenants with an exact merchant_id match in that dataset.
    dataset_selected: list[str] = []
    if p.merchant.is_synthetic:
        dataset_selected = _selected_dataset_tools(req.message)
        if dataset_selected:
            try:
                project_root = ctx.settings.p1_project_dir.resolve().parent
                dataset_evidence = build_dataset_evidence(project_root, merchant_id, dataset_selected, language,
                    requested_sales_date=_requested_sales_date(req.message))
                if dataset_evidence.get("available") and dataset_evidence.get("merchant_found", True):
                    facts["dataset_evidence"] = dataset_evidence
                    selected.extend([f"dataset:{name}" for name in dataset_selected
                                     if name in dataset_evidence])
                elif dataset_evidence.get("reason") and dataset_evidence.get("merchant_found", True):
                    # A shop that is simply not part of the synthetic dataset is normal, not an error.
                    tool_errors.append("expanded_dataset: " + str(dataset_evidence["reason"]))
            except Exception:
                tool_errors.append("expanded_dataset unavailable")

    recommendation_rows = (facts.get("recommendations") or {}).get("recommendations") or []
    if not recommendation_rows and "cmo_brief" in growth and _draft_suggestion(req.message, [{"campaign_objective": "X"}]):
        try:
            recommendation_rows = assurance_api.recommendations(as_of=None, p=p, db=db, ctx=ctx).get("recommendations") or []
        except Exception:
            recommendation_rows = []
    reward_suggestion = _reward_suggestion(req.message, language)
    draft_suggestion = None if reward_suggestion else _draft_suggestion(req.message, recommendation_rows)

    # Verified fact lines: the only sentences an LLM may rephrase.
    fact_lines: list[str] = gtools.lead_lines(req.message, growth, "hi" if language == "hi" else "en")
    for name, data in growth.items():
        fact_lines.extend(gtools.render(name, data, "hi" if language == "hi" else "en"))
    if reward_suggestion:
        fact_lines.insert(0, {"hi": f"मैं एक ड्राफ़्ट तैयार कर सकता हूँ: “{reward_suggestion['name']}”। आप देखकर ही इसे चालू करेंगे।",
                              "hinglish": f"Main ek draft bana sakta hoon: “{reward_suggestion['name']}”. Aap review karke hi activate karenge.",
                              "en": f"I can prepare a draft reward: “{reward_suggestion['name']}”. You review and switch it on yourself."}[language])
    if draft_suggestion:
        fact_lines.insert(0, {"hi": f"मैं “{draft_suggestion['label'] or draft_suggestion['objective']}” का ड्राफ़्ट कैंपेन बना सकता हूँ; उसे तैयारी जाँच और आपकी मंज़ूरी चाहिए।",
                              "hinglish": f"Main “{draft_suggestion['label'] or draft_suggestion['objective']}” ka draft campaign bana sakta hoon; readiness check aur aapki approval zaroori hai.",
                              "en": f"I can prepare a draft campaign: “{draft_suggestion['label'] or draft_suggestion['objective']}”. It still needs the readiness check and your approval."}[language])
    fact_lines = list(dict.fromkeys(fact_lines))
    ds_lines = _synthetic_evidence_lines(facts.get("dataset_evidence") or {}, language)

    allowed_actions = gtools.open_page_actions(list(growth), language)
    if draft_suggestion:
        allowed_actions.insert(0, {"type": "CREATE_CAMPAIGN_DRAFT", "ref": f"draft:{draft_suggestion['objective']}",
                                   "label": "Prepare this campaign as a draft" if language != "hi" else "यह कैंपेन ड्राफ़्ट के रूप में तैयार करें",
                                   "objective": draft_suggestion["objective"]})
    if reward_suggestion:
        allowed_actions.insert(0, {"type": "CREATE_REWARD_DRAFT", "ref": f"reward:{reward_suggestion['audience']}",
                                   "label": ("Prepare this reward as a draft" if language != "hi" else "यह रिवॉर्ड ड्राफ़्ट के रूप में तैयार करें"),
                                   **{k: reward_suggestion[k] for k in ("audience", "reward_type", "value", "points_cost", "name")}})
    if "whatif_compare" in growth:
        allowed_actions.append({"type": "RUN_SIMULATION", "ref": "simulate:compare",
                                "label": "Compare strategies" if language != "hi" else "रणनीतियों की तुलना करें", "to": "/app/campaigns#whatif"})
    for lk in locked:
        allowed_actions.append({"type": "OPEN_PAGE", "ref": f"upgrade:{lk['feature']}", "to": "/app/settings/plan",
                                "label": f"Unlock with {accounts.PLANS[lk['required_plan']]['name']}"})

    history = [m.model_dump() for m in req.history[-10:]]
    requested_day = ((facts.get("dataset_evidence") or {}).get("sales_performance") or {}).get("requested_day")
    exact_day_unavailable = requested_day is not None and not requested_day.get("available")
    answer, key_points, actions, provider = None, [], [], "PULSE_DATA_FALLBACK"
    guard = None
    # Missing exact-date evidence is handled deterministically so an optional LLM cannot
    # distract with a different day or a broad period when the merchant asked for an exact date.
    if not exact_day_unavailable:
        gm = gemini.copilot_answer(ctx.settings, req.message, history, "\n".join(fact_lines + ds_lines), facts,
                                   language, allowed_actions, req.page, agent)
        if gm and gm.get("rejected"):
            guard = gm["rejected"]
        elif gm:
            answer, key_points, actions, provider = gm["answer"], gm["key_points"], gm["actions"], "GEMINI_GROUNDED"
        if answer is None:
            other = llm_answer(ctx.settings, req.message, history, facts, language)
            if other:
                answer, provider = other, "LLM_GROUNDED"
    if answer and (facts.get("dataset_evidence") or {}).get("synthetic"):
        # Enforce the demo-data boundary in the server response, not only in an LLM prompt.
        label = {"hi": "नोट: ये synthetic demo आँकड़े हैं, live merchant records नहीं। ",
                 "hinglish": "Note: ye synthetic demo data hai, live merchant records nahi. ",
                 "en": "Note: these are synthetic demo data, not live merchant records. "}[language]
        if "synthetic demo" not in answer.lower() and "synthetic" not in answer.lower():
            answer = label + answer
    if not answer:
        if fact_lines:
            head = {"hi": "आपके रिकॉर्ड के अनुसार:", "hinglish": "Aapke PULSE records ke hisaab se:",
                    "en": "Here is what your records show:"}[language]
            tail = []
            if any(n in growth for n in ("cmo_brief", "whatif_compare", "budget_plan")):
                tail.append({"hi": "कोई भी कैंपेन आपकी मंज़ूरी के बिना शुरू नहीं होता; असर तुलना समूह से ही मापा जाता है।",
                             "hinglish": "Koi campaign aapki approval ke bina start nahi hota; asar comparison group se hi measure hota hai.",
                             "en": "Nothing starts without your approval, and real impact is only measured against customers who did not get the offer."}[language])
            answer = "\n".join([head, *fact_lines[:7], *ds_lines, *tail])
        else:
            answer = deterministic_answer(req.message, facts, language)
        actions = allowed_actions
    else:
        actions = actions or allowed_actions[:2]
    if p.merchant.is_synthetic and provider != "PULSE_DATA_FALLBACK" and "demo" not in answer.lower() and "डेमो" not in answer:
        answer += {"hi": " (डेमो दुकान: synthetic डेटा)", "hinglish": " (Demo shop: synthetic data)",
                   "en": " (Demo shop: synthetic data.)"}[language]
    return {"message": answer, "key_points": key_points, "language": language, "source": provider, "agent": agent,
            "page": req.page, "tools_used": selected, "evidence": facts, "draft_suggestion": draft_suggestion,
            "reward_suggestion": reward_suggestion, "actions": actions, "tool_errors": tool_errors,
            "guard": guard, "locked": locked, "speak": _speakable(answer, ctx.settings.voice_max_chars),
            "note": "Aggregate merchant data only. Campaign outcomes are stored evidence; recommendations are proposals."}


@router.post("/drafts", status_code=201)
def create_campaign_draft(req: DraftIn, p: Principal = Depends(require_role("OWNER", "STAFF")),
                         db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    """Create a campaign DRAFT from PULSE's existing recommendation engine. No preflight, approval, or execution is bypassed."""
    now = assurance_api.reference_time(db, p.merchant)
    rec_pack = recommend(db, ctx.settings, p.merchant.merchant_id, now)
    rec = next((r for r in rec_pack.get("recommendations", []) if r.get("campaign_objective") == req.objective), None)
    if rec is None:
        raise HTTPException(422, "PULSE has no eligible recommendation for that objective; inspect recommendations and audience feasibility first.")
    days = int(rec.get("recommended_duration_days") or 7)
    offer = rec.get("recommended_offer") or {}
    budget = (rec.get("budget_suggestion") or {}).get("suggested_budget_paise") or 0
    start = now + timedelta(days=1)
    end = start + timedelta(days=days)
    data = {
        "name": req.name or f"Copilot draft — {rec.get('objective_label', req.objective)}",
        "objective": req.objective,
        "target_cohort": rec.get("target_cohort", "ALL_ELIGIBLE"),
        "product_skus": rec.get("recommended_product_ids") or None,
        "offer_type": offer.get("offer_type", "NON_PRICE"),
        "discount_percent": int(offer.get("discount_percent") or 0),
        "flat_discount_paise": 0,
        "channel": rec.get("recommended_channel", "SIMULATED_MESSAGE"),
        "start_at": start,
        "end_at": end,
        "baseline_days": 30,
        "budget_paise": int(budget),
        "fixed_cost_paise": int(rec.get("recommended_fixed_cost_paise") or 0),
        "cost_per_message_paise": int(rec.get("recommended_cost_per_message_paise") or 0),
        "holdout_percent": int(rec.get("recommended_holdout_percent") or 20),
        "target_audience_size": int((rec.get("audience") or {}).get("eligible") or 0),
        "expected_metric": "CONTRIBUTION",
        "min_detectable_effect_pp": float(rec.get("recommended_min_detectable_effect_pp") or 5),
        "recommendation": rec,
    }
    try:
        c = lifecycle.create(db, p.merchant.merchant_id, data, p.actor,
                            "DEMO" if p.merchant.is_synthetic else "REAL", now=utcnow())
        db.commit()
    except lifecycle.LifecycleError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from None
    return {"campaign_id": c.campaign_id, "name": c.name, "status": c.status,
            "objective": c.objective, "target_cohort": c.target_cohort, "data_mode": c.data_mode,
            "start_at": c.start_at.isoformat(), "end_at": c.end_at.isoformat(),
            "recommendation": rec, "next_step": "Run preflight, review all checks, and obtain merchant owner approval before execution."}


@router.post("/reward-drafts", status_code=201)
def create_reward_draft(req: RewardDraftIn, p: Principal = Depends(require_role("OWNER", "STAFF")),
                        db: Session = Depends(get_db)):
    """Create a DRAFT reward offer from an assistant suggestion. Only the owner can activate it (Loyalty page)."""
    try:
        o = loyalty_engine.create_offer(db, p.merchant.merchant_id, req.model_dump(), p.actor, source="COPILOT_DRAFT")
    except loyalty_engine.RewardError as exc:
        db.rollback()
        raise HTTPException(exc.status, str(exc)) from None
    db.commit()
    return {**loyalty_engine.offer_out(o), "next_step": "Review the reward on the Loyalty page and activate it if you agree."}
