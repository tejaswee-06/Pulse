"""Merchant application API: accounts, settings, dashboard, customers, products, recommendations,
campaign lifecycle (preflight / approval / launch / monitor / results), explanations and the audit trail.

Every route is merchant-scoped through the authenticated principal. Every response says whether the data is
DEMO (synthetic) or REAL.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assurance import engine, explain, lifecycle
from ..assurance.data import merchant_tz, p1_features, purchases
from ..context import AppContext
from ..database import utcnow
from ..intelligence.recommend import product_insights, recommend
from ..models import (AuditLog, Campaign, Merchant, MerchantSettings, MerchantPaytmConnection, PaymentTransaction, ReconciliationIssue)
from ..schemas import display_status
from ..services import auth as auth_svc
from .deps import Principal, current_principal, get_ctx, get_db, require_role

router = APIRouter(prefix="/api/v1", tags=["merchant-app"])
VPA = re.compile(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z][a-zA-Z0-9]{1,63}$")


def mode(m: Merchant) -> str:
    return "DEMO" if m.is_synthetic else "REAL"


def reference_time(db: Session, m: Merchant) -> datetime:
    """'Now' for analytics. REAL merchants: the actual time. Synthetic merchants: just after their data ends,
    so demo charts are not padded with empty days (the demo clock is always labelled)."""
    now = utcnow()
    if not m.is_synthetic:
        return now
    from ..models import SalesOrder
    latest = max([t for t in (
        db.scalar(select(func.max(PaymentTransaction.txn_at)).where(PaymentTransaction.merchant_id == m.merchant_id)),
        db.scalar(select(func.max(SalesOrder.order_at)).where(SalesOrder.merchant_id == m.merchant_id))) if t],
        default=None)
    return min(now, latest.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)) if latest else now


# ------------------------------------------------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    paytm_mid: str | None = Field(default=None, max_length=64)
    paytm_environment: Literal["staging", "production"] = "staging"
    referral_code: str | None = Field(default=None, max_length=16, pattern=r"^[A-Za-z0-9]{4,16}$")


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


def _client_key(request: Request, email: str) -> str:
    return f"{request.client.host if request.client else '?'}|{email.lower()}"


@router.post("/auth/register", status_code=201)
def register(req: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if not auth_svc.login_limiter.allow(_client_key(request, "register")):
        raise HTTPException(429, "Too many attempts. Try again later.")
    try:
        user, token = auth_svc.register(db, req.business_name, req.email, req.password, req.category)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    if req.paytm_mid and req.paytm_mid.strip():
        # A MID alone is not an active integration. Keep it pending until the merchant
        # completes server-side secret setup and Paytm authorisation. Never store a key here.
        db.add(MerchantPaytmConnection(merchant_id=user.merchant_id, mid=req.paytm_mid.strip(),
            environment=req.paytm_environment, secret_reference="pending:merchant_key_and_paytm_approval_required",
            website_name="WEBSTAGING" if req.paytm_environment == "staging" else "WEB",
            webhook_enabled=False, status="PENDING_SETUP"))
    db.add(AuditLog(merchant_id=user.merchant_id, actor=f"user:{user.email}", action="ACCOUNT_REGISTERED",
                    entity_type="merchant", entity_id=user.merchant_id))
    if req.referral_code:
        from ..growth.accounts import record_signup
        ref = record_signup(db, req.referral_code, db.get(Merchant, user.merchant_id), req.email,
                            request.client.host if request.client else None)
        if ref is not None:
            db.add(AuditLog(merchant_id=ref.referrer_merchant_id, actor="system", action="REFERRAL_SIGNUP",
                            entity_type="merchant_referral", entity_id=str(ref.id), detail={"status": ref.status}))
    db.commit()
    return {"session_token": token, "merchant_id": user.merchant_id, "role": user.role,
            "expires_in_hours": auth_svc.SESSION_HOURS}


@router.post("/auth/login")
def login(req: LoginIn, request: Request, db: Session = Depends(get_db)):
    if not auth_svc.login_limiter.allow(_client_key(request, req.email)):
        raise HTTPException(429, "Too many attempts. Try again later.")
    try:
        user, token = auth_svc.login(db, req.email, req.password)
    except PermissionError:
        raise HTTPException(401, "Invalid email or password") from None
    db.commit()
    return {"session_token": token, "merchant_id": user.merchant_id, "role": user.role,
            "expires_in_hours": auth_svc.SESSION_HOURS}


@router.post("/auth/logout")
def logout(request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    authz = request.headers.get("authorization", "")
    if authz.lower().startswith("bearer "):
        auth_svc.logout(db, authz[7:].strip())
        db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    s = db.get(MerchantSettings, p.merchant.merchant_id)
    return {"merchant_id": p.merchant.merchant_id, "business_name": p.merchant.name, "role": p.role,
            "actor": p.actor, "data_mode": mode(p.merchant),
            "reference_time": reference_time(db, p.merchant).isoformat(),
            "reference_time_note": "Actual time" if not p.merchant.is_synthetic else "DEMO clock (end of synthetic data)",
            "display_name": s.display_name if s else p.merchant.name, "language": s.language if s else "en"}


# --------------------------------------------------------------------------------------------------- settings
class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, max_length=120)
    upi_destination_vpa: str | None = Field(default=None, max_length=100)
    language: Literal["en", "hi", "hinglish"] | None = None
    monthly_campaign_budget_paise: int | None = Field(default=None, ge=0, le=10_000_000_000)

    @field_validator("upi_destination_vpa")
    @classmethod
    def _vpa(cls, v):
        if v is not None and v != "" and not VPA.match(v.strip()):
            raise ValueError("Not a valid UPI ID (example: name@bank)")
        return v.strip() if v else None


def _settings_out(m: Merchant, s: MerchantSettings | None) -> dict:
    return {"merchant_id": m.merchant_id, "data_mode": mode(m),
            "display_name": (s.display_name if s else None) or m.name,
            "upi_destination_vpa": s.upi_destination_vpa if s else None,
            "upi_destination_verified": bool(s and s.upi_destination_verified),
            "upi_destination_note": "Reference only. Payments to a static UPI ID are NOT visible to PULSE unless "
                                    "the acquiring bank/PSP provides an authorised feed or statement. PULSE never "
                                    "marks a payment successful from a QR scan or screenshot.",
            "language": s.language if s else "en",
            "monthly_campaign_budget_paise": s.monthly_campaign_budget_paise if s else None}


@router.get("/settings")
def get_settings(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return _settings_out(p.merchant, db.get(MerchantSettings, p.merchant.merchant_id))


@router.put("/settings")
def put_settings(req: SettingsIn, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    s = db.get(MerchantSettings, p.merchant.merchant_id)
    if s is None:
        s = MerchantSettings(merchant_id=p.merchant.merchant_id)
        db.add(s)
    changed = req.model_dump(exclude_unset=True)
    for k, v in changed.items():
        setattr(s, k, v)
    if "upi_destination_vpa" in changed:
        s.upi_destination_verified = False          # ownership must be verified out of band before production use
    db.add(AuditLog(merchant_id=p.merchant.merchant_id, actor=p.actor, action="SETTINGS_UPDATED",
                    entity_type="merchant_settings", entity_id=p.merchant.merchant_id, detail={"fields": sorted(changed)}))
    db.commit()
    return _settings_out(p.merchant, s)


# -------------------------------------------------------------------------------------------------- dashboard
@router.get("/dashboard")
def dashboard(days: int = Query(30, ge=1, le=365), as_of: datetime | None = None,
              p: Principal = Depends(current_principal), db: Session = Depends(get_db),
              ctx: AppContext = Depends(get_ctx)):
    m = p.merchant
    end = as_of or reference_time(db, m)
    if end.tzinfo is None:
        raise HTTPException(422, "as_of must include a timezone")
    start = end - timedelta(days=days)
    txs = list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.merchant_id == m.merchant_id,
                PaymentTransaction.txn_at >= start, PaymentTransaction.txn_at < end,
                PaymentTransaction.source != "P1_HISTORY")))
    hist = db.scalar(select(func.count()).select_from(PaymentTransaction).where(
        PaymentTransaction.merchant_id == m.merchant_id, PaymentTransaction.source == "P1_HISTORY",
        PaymentTransaction.txn_at >= start, PaymentTransaction.txn_at < end)) or 0
    by_status = defaultdict(int)
    for t in txs:
        by_status[display_status(t)] += 1
    verified = [t for t in txs if t.verified_status == "SUCCESS"]
    pur = purchases(db, m.merchant_id, start, end)
    buyers = defaultdict(int)
    for x in pur:
        if x.customer_key:
            buyers[x.customer_key] += 1
    tz = merchant_tz(db, m.merchant_id)
    feats = p1_features(db, ctx.settings.p1_project_dir, m.merchant_id, end.astimezone(tz).date())
    seg = feats["segment_key"].value_counts().to_dict() if not feats.empty else {}
    first_in_window = 0
    if not feats.empty:
        fp = feats["first_purchase_date"].dropna()
        first_in_window = int(sum(1 for d in fp if d >= start.astimezone(tz).date()))
    units = defaultdict(int)
    names = {}
    for x in pur:
        for sku, u in x.units.items():
            units[sku] += u
    from ..models import Product
    for prod in db.scalars(select(Product).where(Product.merchant_id == m.merchant_id)):
        names[prod.sku] = prod.name
    camps = list(db.scalars(select(Campaign).where(Campaign.merchant_id == m.merchant_id)
                            .order_by(Campaign.created_at.desc())))
    completed_net = [c.result["evaluation"]["net_campaign_contribution_paise"]["estimate"] for c in camps
                     if c.status == "COMPLETED" and c.result and c.result.get("evaluation", {}).get(
                         "net_campaign_contribution_paise")]
    alerts = []
    stale_pending = [t for t in txs if t.verified_status == "PENDING" and t.txn_at and t.txn_at < end - timedelta(minutes=30)]
    if stale_pending:
        alerts.append({"severity": "MEDIUM", "code": "PENDING_PAYMENTS",
                       "text": f"{len(stale_pending)} payment(s) still waiting for provider verification."})
    if by_status.get("FAILED"):
        alerts.append({"severity": "LOW", "code": "FAILED_PAYMENTS",
                       "text": f"{by_status['FAILED']} payment(s) failed. They are not counted as sales."})
    open_issues = db.scalar(select(func.count()).select_from(ReconciliationIssue).where(
        ReconciliationIssue.merchant_id == m.merchant_id, ReconciliationIssue.status == "OPEN")) or 0
    if open_issues:
        alerts.append({"severity": "MEDIUM", "code": "RECONCILIATION_ISSUES", "text": f"{open_issues} open reconciliation issue(s)."})
    for c in camps:
        if c.status == "RUNNING":
            integ = engine.integrity(db, ctx.settings, c, end)
            if integ["status"] != "OK":
                alerts.append({"severity": "HIGH" if integ["status"] == "BROKEN" else "MEDIUM",
                               "code": "CAMPAIGN_INTEGRITY", "text": f"{c.name}: experiment {integ['status'].lower()} "
                               f"({', '.join(integ['failing_checks'] + integ['warning_checks'])})."})
    net = sum(t.net_paise for t in verified)
    one_plus = len(buyers)
    return {
        "merchant_id": m.merchant_id, "data_mode": mode(m), "window": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
        "payments": {"verified_sales_paise": net, "successful": len(verified), "pending": by_status.get("PENDING", 0),
                     "failed": by_status.get("FAILED", 0), "unknown": by_status.get("UNKNOWN", 0),
                     "refunded": by_status.get("REFUNDED", 0) + by_status.get("PARTIALLY_REFUNDED", 0),
                     "unmatched_successful": sum(1 for t in verified if not t.customer_key),
                     "simulated": all(t.source == "DEMO_SIMULATED" for t in txs) if txs else None,
                     "source": "payment_transaction (excludes P1 synthetic history)", "p1_history_rows_in_window": hist},
        "customers": {"segments_now": seg, "first_purchase_in_window": first_in_window,
                      "buying_customers": one_plus, "repeat_buyers": sum(1 for v in buyers.values() if v >= 2),
                      "repeat_purchase_rate": round(sum(1 for v in buyers.values() if v >= 2) / one_plus, 4) if one_plus else None,
                      "source": "P1 segment rules over the unified ledger"},
        "sales": {"purchases": len(pur), "average_order_value_paise": round(sum(x.net_revenue_paise for x in pur) / len(pur)) if pur else None,
                  "net_revenue_paise": sum(x.net_revenue_paise for x in pur),
                  "top_products": [{"sku": s, "name": names.get(s, s), "units": u} for s, u in
                                   sorted(units.items(), key=lambda kv: -kv[1])[:5]],
                  "source": "invoice line items (verified payments without invoices count as revenue only)"},
        "campaigns": {"active": sum(1 for c in camps if c.status in ("APPROVED", "RUNNING")),
                      "completed": sum(1 for c in camps if c.status == "COMPLETED"),
                      "net_campaign_contribution_paise": sum(completed_net) if completed_net else None,
                      "latest": [{"campaign_id": c.campaign_id, "name": c.name, "status": c.status,
                                  "verdict": (c.result or {}).get("evaluation", {}).get("decision", {}).get("verdict")}
                                 for c in camps[:5]]},
        "alerts": alerts,
    }


# -------------------------------------------------------------------------------------------------- customers
@router.get("/customers")
def customers(cohort: str | None = None, q: str | None = Query(None, max_length=64),
              status: str | None = Query(None, max_length=20, description="Regular | At risk | Returning | New | Not seen lately | Not bought yet"),
              page: int = Query(1, ge=1),
              page_size: int = Query(25, ge=1, le=200), p: Principal = Depends(current_principal),
              db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    """Pseudonymous customer list with P1 features. No payer name/VPA/phone is stored or returned."""
    tz = merchant_tz(db, p.merchant.merchant_id)
    feats = p1_features(db, ctx.settings.p1_project_dir, p.merchant.merchant_id,
                        reference_time(db, p.merchant).astimezone(tz).date())
    if feats.empty:
        return {"data_mode": mode(p.merchant), "total": 0, "items": [], "cohorts": []}
    total_all = len(feats)
    cohorts = []
    for key, g in feats.groupby("segment_key"):
        cohorts.append({"segment_key": key, "count": int(len(g)), "percent": round(len(g) / total_all * 100, 1),
                        "avg_purchases_90d": round(float(g["frequency_90d"].mean()), 2),
                        "net_revenue_paise": int(g["net_purchase_paise"].sum()),
                        "avg_transaction_value_paise": int(g["avg_transaction_value_paise"].dropna().mean())
                        if g["avg_transaction_value_paise"].notna().any() else None,
                        "last_purchase": str(g["last_purchase_date"].dropna().max()) if g["last_purchase_date"].notna().any() else None,
                        "eligible_for_campaigns": int((g["eligibility_status"] == "ELIGIBLE").sum())})
    f = feats
    if cohort:
        f = f[f["segment_key"] == cohort]
    if q:
        f = f[f["customer_id"].str.contains(re.escape(q.strip()), case=False)]
    if status:
        from .pages import status_label
        f = f[f.apply(status_label, axis=1) == status]
    f = f.sort_values(["net_purchase_paise", "customer_id"], ascending=[False, True])
    chunk = f.iloc[(page - 1) * page_size: page * page_size]
    from .pages import status_label
    items = [{"customer_key": r.customer_id, "segment_key": r.segment_key,
              "status": status_label({"segment_key": r.segment_key, "activity_trend": r.activity_trend,
                                      "qualifying_purchase_count": r.qualifying_purchase_count}),
              "payments": int(r.total_successful_txn_count),
              "purchases_90d": int(r.frequency_90d), "recency_days": None if r.recency_days is None or str(r.recency_days) == "<NA>" else int(r.recency_days),
              "net_revenue_paise": int(r.net_purchase_paise), "last_purchase": str(r.last_purchase_date) if str(r.last_purchase_date) not in ("None", "nan", "NaT", "<NA>") else None,
              "activity_trend": r.activity_trend, "eligibility": r.eligibility_status,
              "eligibility_reasons": r.eligibility_reason_codes} for r in chunk.itertuples()]
    return {"data_mode": mode(p.merchant), "as_of": str(feats["analysis_date"].iloc[0]), "total": int(len(f)),
            "page": page, "page_size": page_size, "items": items, "cohorts": cohorts,
            "source": "P1 compute_customer_features + assign_segments + compute_eligibility"}


# --------------------------------------------------------------------------------------------- intelligence
@router.get("/products/insights")
def products_insights(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    return {"data_mode": mode(p.merchant), "as_of": reference_time(db, p.merchant).isoformat(),
            "items": product_insights(db, p.merchant.merchant_id, reference_time(db, p.merchant)),
            "note": "Product figures come from invoice line items, never from payment amounts."}


@router.get("/recommendations")
def recommendations(as_of: datetime | None = None, p: Principal = Depends(current_principal),
                    db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    out = recommend(db, ctx.settings, p.merchant.merchant_id, as_of or reference_time(db, p.merchant))
    out["data_mode"] = mode(p.merchant)
    return out


# -------------------------------------------------------------------------------------------------- campaigns
class CampaignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    objective: Literal["WIN_BACK", "GROW_OCCASIONAL", "RETAIN_REGULAR", "WELCOME_NEW", "PRODUCT_PUSH"]
    target_cohort: Literal["REGULAR", "OCCASIONAL", "LAPSED", "NEW_TO_OBSERVED_HISTORY", "ALL_ELIGIBLE"]
    product_skus: list[str] | None = Field(default=None, max_length=20)
    offer_type: Literal["PERCENT_OFF", "FLAT_OFF", "NON_PRICE"] = "PERCENT_OFF"
    discount_percent: int = Field(default=0, ge=0, le=90)
    flat_discount_paise: int = Field(default=0, ge=0)
    channel: Literal["SIMULATED_MESSAGE", "IN_STORE_MANUAL"] = "SIMULATED_MESSAGE"
    start_at: datetime
    end_at: datetime
    baseline_days: int = Field(default=30, ge=7, le=180)
    budget_paise: int = Field(default=0, ge=0)
    fixed_cost_paise: int = Field(default=0, ge=0)
    cost_per_message_paise: int = Field(default=0, ge=0)
    holdout_percent: int = Field(default=20, ge=5, le=50)
    target_audience_size: int | None = Field(default=None, ge=0)
    expected_metric: Literal["CONVERSION", "CONTRIBUTION", "UNITS"] = "CONVERSION"
    min_detectable_effect_pp: float = Field(default=5.0, gt=0, le=50)
    recommendation: dict | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, v: datetime):
        if v.tzinfo is None:
            raise ValueError("must include a timezone")
        return v.astimezone(timezone.utc)


class CampaignPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=2, max_length=120)
    product_skus: list[str] | None = None
    offer_type: Literal["PERCENT_OFF", "FLAT_OFF", "NON_PRICE"] | None = None
    discount_percent: int | None = Field(default=None, ge=0, le=90)
    flat_discount_paise: int | None = Field(default=None, ge=0)
    channel: Literal["SIMULATED_MESSAGE", "IN_STORE_MANUAL"] | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    budget_paise: int | None = Field(default=None, ge=0)
    fixed_cost_paise: int | None = Field(default=None, ge=0)
    cost_per_message_paise: int | None = Field(default=None, ge=0)
    holdout_percent: int | None = Field(default=None, ge=5, le=50)
    min_detectable_effect_pp: float | None = Field(default=None, gt=0, le=50)


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool


def _campaign(db: Session, p: Principal, campaign_id: str) -> Campaign:
    c = db.get(Campaign, campaign_id)
    if c is None or c.merchant_id != p.merchant.merchant_id:     # never reveal another tenant's campaign
        raise HTTPException(404, "Campaign not found")
    return c


def _out(c: Campaign) -> dict:
    ev = (c.result or {}).get("evaluation")
    return {"campaign_id": c.campaign_id, "name": c.name, "objective": c.objective, "target_cohort": c.target_cohort,
            "product_skus": c.product_skus, "offer_type": c.offer_type, "discount_percent": c.discount_percent,
            "flat_discount_paise": c.flat_discount_paise, "channel": c.channel,
            "start_at": c.start_at.isoformat(), "end_at": c.end_at.isoformat(), "baseline_days": c.baseline_days,
            "budget_paise": c.budget_paise, "fixed_cost_paise": c.fixed_cost_paise,
            "cost_per_message_paise": c.cost_per_message_paise, "holdout_percent": c.holdout_percent,
            "min_detectable_effect_pp": c.min_detectable_effect_pp, "status": c.status, "data_mode": c.data_mode,
            "config_hash": c.config_hash, "approved_by": c.approved_by,
            "approved_at": c.approved_at.isoformat() if c.approved_at else None,
            "preflight_status": (c.preflight or {}).get("status"), "recommendation": c.recommendation,
            "assignment": (c.result or {}).get("assignment"), "dispatch": (c.result or {}).get("dispatch"),
            "verdict": ev["decision"]["verdict"] if ev else None}


def _err(e: lifecycle.LifecycleError):
    raise HTTPException(e.status, str(e))


@router.post("/campaigns", status_code=201)
def create_campaign(req: CampaignIn, p: Principal = Depends(require_role("OWNER", "STAFF")),
                    db: Session = Depends(get_db)):
    try:
        c = lifecycle.create(db, p.merchant.merchant_id, req.model_dump(), p.actor, mode(p.merchant))
    except lifecycle.LifecycleError as e:
        _err(e)
    db.commit()
    return _out(c)


@router.get("/campaigns")
def list_campaigns(p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    rows = db.scalars(select(Campaign).where(Campaign.merchant_id == p.merchant.merchant_id)
                      .order_by(Campaign.created_at.desc()))
    return {"data_mode": mode(p.merchant), "items": [_out(c) for c in rows]}


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    c = _campaign(db, p, campaign_id)
    return {**_out(c), "preflight": c.preflight}


@router.patch("/campaigns/{campaign_id}")
def patch_campaign(campaign_id: str, req: CampaignPatch, p: Principal = Depends(require_role("OWNER", "STAFF")),
                   db: Session = Depends(get_db)):
    c = _campaign(db, p, campaign_id)
    data = req.model_dump(exclude_unset=True)
    for k in ("start_at", "end_at"):
        if k in data and data[k] is not None:
            if data[k].tzinfo is None:
                raise HTTPException(422, f"{k} must include a timezone")
            data[k] = data[k].astimezone(timezone.utc)
    try:
        lifecycle.update(db, c, data, p.actor)
    except lifecycle.LifecycleError as e:
        _err(e)
    db.commit()
    return _out(c)


@router.post("/campaigns/{campaign_id}/preflight")
def campaign_preflight(campaign_id: str, p: Principal = Depends(require_role("OWNER", "STAFF")),
                       db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    c = _campaign(db, p, campaign_id)
    try:
        result = lifecycle.run_preflight(db, ctx.settings, c, p.actor)
    except lifecycle.LifecycleError as e:
        _err(e)
    db.commit()
    return result


@router.post("/campaigns/{campaign_id}/approve")
def campaign_approve(campaign_id: str, req: ApproveIn, p: Principal = Depends(current_principal),
                     db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    c = _campaign(db, p, campaign_id)
    try:
        lifecycle.approve(db, ctx.settings, c, p.actor, p.role, req.confirm)
    except lifecycle.LifecycleError as e:
        db.rollback()
        _err(e)
    db.commit()
    return _out(c)


@router.post("/campaigns/{campaign_id}/launch")
def campaign_launch(campaign_id: str, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db)):
    c = _campaign(db, p, campaign_id)
    try:
        receipt = lifecycle.launch(db, c, p.actor)
    except lifecycle.LifecycleError as e:
        _err(e)
    db.commit()
    return {**_out(c), "receipt": receipt}


@router.get("/campaigns/{campaign_id}/monitor")
def campaign_monitor(campaign_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
                     ctx: AppContext = Depends(get_ctx)):
    c = _campaign(db, p, campaign_id)
    now = c.completed_at if c.status == "COMPLETED" else utcnow()
    return {"data_mode": c.data_mode, **lifecycle.monitor(db, ctx.settings, c, now)}


@router.post("/campaigns/{campaign_id}/complete")
def campaign_complete(campaign_id: str, p: Principal = Depends(require_role("OWNER")), db: Session = Depends(get_db),
                      ctx: AppContext = Depends(get_ctx)):
    c = _campaign(db, p, campaign_id)
    try:
        result = lifecycle.complete(db, ctx.settings, c, p.actor)
    except lifecycle.LifecycleError as e:
        _err(e)
    db.commit()
    return result


@router.get("/campaigns/{campaign_id}/results")
def campaign_results(campaign_id: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
                     ctx: AppContext = Depends(get_ctx)):
    c = _campaign(db, p, campaign_id)
    ev = (c.result or {}).get("evaluation")
    if ev is None:
        if c.status not in ("RUNNING",):
            raise HTTPException(409, "No results yet: the campaign has not run")
        ev = engine.evaluate(db, ctx.settings, c)
        ev["interim"] = True
    return ev


@router.get("/campaigns/{campaign_id}/explain")
def campaign_explain(campaign_id: str, language: Literal["en", "hinglish"] = "en",
                     p: Principal = Depends(current_principal), db: Session = Depends(get_db),
                     ctx: AppContext = Depends(get_ctx)):
    ev = campaign_results(campaign_id, p, db, ctx)
    return explain.explain_result(ev, language)


@router.get("/audit")
def audit_log(limit: int = Query(100, ge=1, le=500), p: Principal = Depends(current_principal),
              db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.merchant_id == p.merchant.merchant_id)
                      .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit))
    return {"items": [{"at": r.at.isoformat(), "actor": r.actor, "action": r.action, "entity_type": r.entity_type,
                       "entity_id": r.entity_id, "detail": r.detail} for r in rows]}
