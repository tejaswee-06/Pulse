"""Merchant growth API: health score, warnings, profit leaks, what-if, budget, cannibalisation, demand, peak hours,
margin & expenses, lifetime value, customer & payment analytics, agent briefs, loyalty & rewards, subscription,
referrals, partner network and the Paytm capability map.

Tenant is always the authenticated principal's merchant. Plan entitlements are enforced here, server-side.
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..growth import accounts, agents, customers as gcust, health, loyalty, network, operations, paytm, planning
from ..growth.data import GrowthData
from ..models import AuditLog, LoyaltyLedger, MerchantExpense
from .deps import Principal, current_principal, get_ctx, get_db, require_role

router = APIRouter(prefix="/api/v1", tags=["growth"])
feature = accounts.require_feature


def _g(p: Principal, db: Session, ctx: AppContext) -> GrowthData:
    return GrowthData(db, ctx.settings, p.merchant)


# ------------------------------------------------------------------------------------------- health (Home)
@router.get("/growth/overview")
def overview(p: Principal = Depends(feature("growth_score")), db: Session = Depends(get_db),
             ctx: AppContext = Depends(get_ctx)):
    g = _g(p, db, ctx)
    warn = health.early_warnings(g)
    return {"data_mode": g.data_mode, "as_of": g.ref.isoformat(), "score": health.growth_score(g),
            "daily": agents.daily_summary(g), "warnings": {**warn, "items": warn["items"][:3]},
            "local": paytm.local_suggestions(db, p.merchant),
            "plan": accounts.subscription(db, p.merchant).plan}


@router.get("/growth/score")
def score(p: Principal = Depends(feature("growth_score")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return health.growth_score(_g(p, db, ctx))


@router.get("/growth/warnings")
def warnings(p: Principal = Depends(feature("early_warning")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return health.early_warnings(_g(p, db, ctx))


@router.get("/growth/daily-summary")
def daily(p: Principal = Depends(feature("daily_summary")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return agents.daily_summary(_g(p, db, ctx))


@router.get("/growth/leaks")
def leaks(p: Principal = Depends(feature("profit_leaks")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return health.profit_leaks(_g(p, db, ctx))


# ------------------------------------------------------------------------------------------- planning
@router.get("/growth/simulate")
def simulate(strategy: Literal["NEW_CUSTOMERS", "REPEAT_PURCHASE", "WIN_BACK", "BASKET_SIZE", "LOYALTY", "PROMO_OFFER"],
             discount_percent: int | None = Query(None, ge=0, le=60), duration_days: int = Query(10, ge=3, le=60),
             budget_paise: int | None = Query(None, ge=0, le=10_000_000_000), holdout_percent: int = Query(20, ge=5, le=50),
             p: Principal = Depends(feature("what_if")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    accounts.consume(db, p.merchant, "simulations")
    out = planning.simulate(_g(p, db, ctx), strategy, discount_percent=discount_percent, duration_days=duration_days,
                            budget_paise=budget_paise, holdout_percent=holdout_percent)
    db.commit()
    return out


@router.get("/growth/simulate/compare")
def simulate_compare(budget_paise: int | None = Query(None, ge=0, le=10_000_000_000),
                     duration_days: int = Query(10, ge=3, le=60),
                     p: Principal = Depends(feature("what_if")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    accounts.consume(db, p.merchant, "simulations")
    out = planning.compare(_g(p, db, ctx), budget_paise, duration_days)
    db.commit()
    return out


@router.get("/growth/budget")
def budget(budget_paise: int | None = Query(None, ge=0, le=10_000_000_000),
           p: Principal = Depends(feature("budget_allocator")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return planning.allocate(_g(p, db, ctx), budget_paise)


@router.get("/growth/cannibalisation")
def cannibalisation(p: Principal = Depends(feature("cannibalisation")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return planning.cannibalisation(_g(p, db, ctx))


# ----------------------------------------------------------------------------------------- operations
@router.get("/growth/demand")
def demand(horizon: int = Query(7, ge=3, le=28), p: Principal = Depends(feature("demand_forecast")),
           db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return operations.demand(_g(p, db, ctx), horizon)


@router.get("/growth/peak-hours")
def peak_hours(weeks: int = Query(8, ge=2, le=24), p: Principal = Depends(feature("staffing")),
               db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return operations.peak_hours(_g(p, db, ctx), weeks)


MONTH = re.compile(r"^20\d{2}-(0[1-9]|1[0-2])$")


@router.get("/growth/margin")
def margin(month: str | None = Query(None, max_length=7), p: Principal = Depends(feature("margin")),
           db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    if month is not None and not MONTH.match(month):
        raise HTTPException(422, "month must look like 2026-11")
    return operations.margin(_g(p, db, ctx), month)


class ExpenseItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["RENT", "STAFF", "UTILITIES", "PAYMENT_CHARGES", "MARKETING", "OTHER"]
    amount_paise: int = Field(ge=0, le=10_000_000_000)
    note: str | None = Field(default=None, max_length=200)


class ExpensesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
    items: list[ExpenseItem] = Field(max_length=12)


@router.put("/growth/expenses")
def put_expenses(req: ExpensesIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db),
                 ctx=Depends(get_ctx)):
    if not accounts.has_feature(db, p.merchant, "margin"):
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": "margin", "required_plan": "PRO",
                                  "message": "Expenses & profit is part of the Pro plan."})
    mid = p.merchant.merchant_id
    for it in req.items:
        row = db.scalar(select(MerchantExpense).where(MerchantExpense.merchant_id == mid, MerchantExpense.month == req.month,
                                                      MerchantExpense.category == it.category))
        if it.amount_paise == 0 and row is not None:
            db.delete(row)
            continue
        if row is None:
            row = MerchantExpense(merchant_id=mid, month=req.month, category=it.category, amount_paise=it.amount_paise)
            db.add(row)
        row.amount_paise, row.note = it.amount_paise, it.note
    db.add(AuditLog(merchant_id=mid, actor=p.actor, action="EXPENSES_UPDATED", entity_type="merchant_expense",
                    entity_id=req.month, detail={"categories": [i.category for i in req.items]}))
    db.commit()
    return operations.margin(_g(p, db, ctx), req.month)


# ---------------------------------------------------------------------------------- customers & payments
@router.get("/growth/clv")
def clv(p: Principal = Depends(feature("lifetime_value")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return gcust.clv(_g(p, db, ctx))


@router.get("/growth/customers/analytics")
def customer_analytics(p: Principal = Depends(feature("customer_groups")), db: Session = Depends(get_db),
                       ctx=Depends(get_ctx)):
    g = _g(p, db, ctx)
    out = {"clusters": gcust.clusters(g), "flow": gcust.customer_flow(g), "data_mode": g.data_mode}
    out["cohorts"] = gcust.cohorts(g) if accounts.has_feature(db, p.merchant, "cohorts") else {"locked": True, "required_plan": "PRO"}
    return out


@router.get("/growth/payments/analytics")
def payment_analytics(days: int = Query(30, ge=7, le=180), p: Principal = Depends(feature("payment_analytics")),
                      db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return gcust.payment_analytics(_g(p, db, ctx), days)


# ----------------------------------------------------------------------------------------------- agents
AGENT_FEATURE = {"cfo": "ai_cfo", "cmo": "ai_cmo", "ops": "daily_summary"}


@router.get("/growth/briefs/{agent}")
def brief(agent: Literal["cfo", "cmo", "ops"], p: Principal = Depends(current_principal), db: Session = Depends(get_db),
          ctx=Depends(get_ctx)):
    if not accounts.has_feature(db, p.merchant, AGENT_FEATURE[agent]):
        need = accounts.min_plan_for(AGENT_FEATURE[agent])
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": AGENT_FEATURE[agent], "required_plan": need,
                                  "message": f"This advisor is part of the {accounts.PLANS[need]['name']} plan."})
    g = _g(p, db, ctx)
    return {"cfo": agents.cfo_brief, "cmo": agents.cmo_brief, "ops": agents.daily_summary}[agent](g)


class AdCopyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Literal["WIN_BACK", "GROW_OCCASIONAL", "RETAIN_REGULAR", "WELCOME_NEW", "PRODUCT_PUSH"]
    discount_percent: int = Field(default=0, ge=0, le=60)
    products: list[str] = Field(default_factory=list, max_length=5)
    tone: Literal["friendly", "festive", "simple"] = "friendly"


@router.post("/growth/ad-copy")
def ad_copy(req: AdCopyIn, p: Principal = Depends(feature("ad_copy")), db: Session = Depends(get_db),
            ctx: AppContext = Depends(get_ctx)):
    from ..intelligence.gemini import draft_ad_copy
    from ..models import MerchantSettings
    s = db.get(MerchantSettings, p.merchant.merchant_id)
    shop = re.sub(r"\s*\(DEMO[^)]*\)|DEMO · ", "", s.display_name if s and s.display_name else p.merchant.name).strip()[:60]
    products = [x[:40] for x in req.products]
    base = agents.ad_copy_templates(shop, req.objective, req.discount_percent, products)
    ai = None
    if ctx.settings.gemini_api_key:
        accounts.consume(db, p.merchant, "assistant_messages")
        ai = draft_ad_copy(ctx.settings, shop, req.objective, req.discount_percent, products, req.tone)
        db.commit()
    return {"drafts": (ai or []) + base, "provider": "GEMINI" if ai else "TEMPLATE",
            "rules": ["Only facts you choose (shop name, offer, products) appear in the copy.",
                      "Every message includes an opt-out line.", "Messages are sent only after campaign approval."],
            "creative_note": "Image/video creative generation is not connected in this build; PULSE drafts text only."}


@router.get("/growth/channels")
def channels(p: Principal = Depends(current_principal), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    return agents.channel_advice(_g(p, db, ctx))


@router.get("/growth/local")
def local(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return paytm.local_suggestions(db, p.merchant)


@router.get("/integrations/paytm-capabilities")
def capabilities(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return paytm.capability_map(db, p.merchant)


# ------------------------------------------------------------------------------------------------ loyalty
def _now(p: Principal, db: Session):
    from .assurance import reference_time
    return reference_time(db, p.merchant)


def _rerr(e: loyalty.RewardError):
    raise HTTPException(e.status, {"code": e.code, "message": str(e)})


@router.get("/loyalty")
def loyalty_home(p: Principal = Depends(feature("loyalty_basic")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    now = _now(p, db)
    sync = loyalty.sync(db, p.merchant.merchant_id, now)
    db.commit()
    out = loyalty.analytics(db, p.merchant.merchant_id, now)
    g = _g(p, db, ctx)
    advanced = accounts.has_feature(db, p.merchant, "loyalty_advanced")
    out["suggestions"] = loyalty.suggestions(gcust.clv(g).get("groups", []), g.segment_counts) if advanced else []
    out["advanced"] = advanced
    out["sync"] = sync
    b = loyalty.balances(db, p.merchant.merchant_id)
    out["top_members"] = [{"customer_key": k, **v} for k, v in sorted(b.items(), key=lambda kv: -kv[1]["balance"])[:10]]
    out["data_mode"] = g.data_mode
    return out


class ProgramIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    points_per_100_rupees: int | None = Field(default=None, ge=1, le=20)
    point_value_paise: int | None = Field(default=None, ge=1, le=100)
    min_redeem_points: int | None = Field(default=None, ge=10, le=10_000)
    expiry_days: int | None = Field(default=None, ge=30, le=730)
    repeat_every_n: int | None = Field(default=None, ge=0, le=50)
    repeat_bonus_points: int | None = Field(default=None, ge=0, le=1000)


@router.put("/loyalty/program")
def loyalty_program(req: ProgramIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    prog = loyalty.program(db, p.merchant.merchant_id)
    changed = req.model_dump(exclude_unset=True)
    for k, v in changed.items():
        setattr(prog, k, v)
    db.add(AuditLog(merchant_id=p.merchant.merchant_id, actor=p.actor, action="LOYALTY_PROGRAM_UPDATED",
                    entity_type="loyalty_program", entity_id=p.merchant.merchant_id, detail={"fields": sorted(changed)}))
    db.commit()
    return loyalty.program_out(prog)


class OfferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    audience: Literal["NEW", "REGULAR", "INACTIVE", "HIGH_VALUE", "ALL"]
    reward_type: Literal["BONUS_POINTS", "PERCENT_OFF", "FLAT_OFF", "FREE_ITEM"]
    value: int = Field(ge=0, le=1_000_000)
    points_cost: int = Field(default=0, ge=0, le=100_000)
    max_per_customer: int = Field(default=1, ge=1, le=10)


@router.post("/loyalty/offers", status_code=201)
def create_offer(req: OfferIn, p: Principal = Depends(require_role("OWNER", "STAFF")), db: Session = Depends(get_db)):
    try:
        o = loyalty.create_offer(db, p.merchant.merchant_id, req.model_dump(), p.actor)
    except loyalty.RewardError as e:
        db.rollback()
        _rerr(e)
    db.commit()
    return loyalty.offer_out(o)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACTIVE", "PAUSED", "ENDED"]


@router.post("/loyalty/offers/{offer_id}/status")
def offer_status(offer_id: int, req: StatusIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    try:
        o = loyalty.set_offer_status(db, p.merchant.merchant_id, offer_id, req.status, p.actor)
    except loyalty.RewardError as e:
        db.rollback()
        _rerr(e)
    db.commit()
    return loyalty.offer_out(o)


@router.get("/loyalty/customers/{customer_key}")
def loyalty_customer(customer_key: str, p: Principal = Depends(feature("loyalty_basic")), db: Session = Depends(get_db)):
    now = _now(p, db)
    loyalty.sync(db, p.merchant.merchant_id, now)
    db.commit()
    try:
        return loyalty.customer_profile(db, p.merchant.merchant_id, customer_key, now)
    except loyalty.RewardError as e:
        _rerr(e)


class RedeemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_key: str = Field(min_length=1, max_length=64)
    points: int = Field(default=0, ge=0, le=1_000_000)
    offer_id: int | None = None
    idempotency_key: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_\-:.]+$")


@router.post("/loyalty/redeem")
def redeem(req: RedeemIn, p: Principal = Depends(require_role("OWNER", "STAFF")), db: Session = Depends(get_db)):
    try:
        out = loyalty.redeem(db, p.merchant.merchant_id, req.customer_key, req.points, req.idempotency_key, p.actor,
                             offer_id=req.offer_id, now=_now(p, db))
    except loyalty.RewardError as e:
        db.rollback()
        _rerr(e)
    db.commit()
    return out


@router.get("/loyalty/ledger")
def ledger(limit: int = Query(50, ge=1, le=200), p: Principal = Depends(feature("loyalty_basic")), db: Session = Depends(get_db)):
    rows = db.scalars(select(LoyaltyLedger).where(LoyaltyLedger.merchant_id == p.merchant.merchant_id)
                      .order_by(LoyaltyLedger.earned_at.desc(), LoyaltyLedger.id.desc()).limit(limit))
    return {"items": [{"customer_key": r.customer_key, "type": r.entry_type, "points": r.points, "reason": r.reason,
                       "at": r.earned_at.isoformat()} for r in rows]}


# ------------------------------------------------------------------------------------------- subscription
@router.get("/subscription")
def get_subscription(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    out = accounts.subscription_out(db, p.merchant)
    db.commit()
    return out


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: Literal["STARTER", "GROWTH", "PRO"]


@router.post("/subscription/change")
def change_plan(req: PlanIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    out = accounts.change_plan(db, p.merchant, req.plan, p.actor)
    db.commit()
    return out


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume: bool = False


@router.post("/subscription/cancel")
def cancel_plan(req: CancelIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    out = accounts.cancel(db, p.merchant, p.actor, resume=req.resume)
    db.commit()
    return out


# ---------------------------------------------------------------------------------------------- referrals
@router.get("/referrals")
def referrals(p: Principal = Depends(feature("referrals")), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    out = accounts.referrals_out(db, p.merchant, ctx.settings.frontend_url)
    db.commit()
    return out


@router.post("/referrals/{referral_id}/approve")
def approve_referral(referral_id: int, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db),
                     ctx=Depends(get_ctx)):
    accounts.approve_referral(db, p.merchant.merchant_id, referral_id, p.actor)
    db.commit()
    return accounts.referrals_out(db, p.merchant, ctx.settings.frontend_url)


# ------------------------------------------------------------------------------------------------ network
@router.get("/network")
def get_network(p: Principal = Depends(feature("partner_network")), db: Session = Depends(get_db)):
    out = network.discover(db, p.merchant)
    db.commit()
    return out


class NetworkProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=80, pattern=r"^[A-Z_]+$")
    city: str | None = Field(default=None, max_length=60)
    area: str | None = Field(default=None, max_length=80)
    blurb: str | None = Field(default=None, max_length=240)
    opted_in: bool | None = None


@router.put("/network/profile")
def put_network_profile(req: NetworkProfileIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    if not accounts.has_feature(db, p.merchant, "partner_network"):
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": "partner_network", "required_plan": "GROWTH",
                                  "message": "Partner shops is part of the Growth plan."})
    network.upsert_profile(db, p.merchant, req.model_dump(exclude_unset=True), p.actor)
    db.commit()
    return network.discover(db, p.merchant)


class ProposalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    partner_profile_id: int
    offer_text: str = Field(min_length=5, max_length=300)
    proposer_share_percent: int = Field(default=50, ge=0, le=100)


@router.post("/network/partnerships", status_code=201)
def propose(req: ProposalIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    if not accounts.has_feature(db, p.merchant, "partner_network"):
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": "partner_network", "required_plan": "GROWTH",
                                  "message": "Partner shops is part of the Growth plan."})
    out = network.propose(db, p.merchant, req.partner_profile_id, req.offer_text, req.proposer_share_percent, p.actor)
    db.commit()
    return out


class PartnershipStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "DECLINED", "ACTIVE", "ENDED"]


@router.post("/network/partnerships/{partnership_id}/status")
def partnership_status(partnership_id: int, req: PartnershipStatusIn, p: Principal = Depends(require_role("OWNER")),
                       db: Session = Depends(get_db)):
    out = network.set_status(db, p.merchant, partnership_id, req.status, p.actor)
    db.commit()
    return out


def new_idempotency_key() -> str:
    return "rk_" + uuid.uuid4().hex


__all__ = ["router", "timedelta"]
