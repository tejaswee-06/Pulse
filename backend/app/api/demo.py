"""DEMO MODE endpoints. Disabled unless PULSE_DEMO_MODE=1. They only ever touch DEMO_* synthetic merchants."""
from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..assurance import lifecycle
from ..context import AppContext
from ..database import utcnow
from ..demo import scenarios as sc
from ..models import Campaign, Customer, Merchant, MerchantUser, PaymentTransaction
from ..services import auth as auth_svc
from .deps import Principal, current_principal, get_ctx, get_db

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])


def _enabled(ctx: AppContext = Depends(get_ctx)) -> AppContext:
    if not ctx.settings.demo_enabled:
        raise HTTPException(404, "Demo mode is disabled on this server")
    return ctx


def _demo_principal(p: Principal = Depends(current_principal)) -> Principal:
    if not p.merchant.is_synthetic or not p.merchant.merchant_id.startswith("DEMO_"):
        raise HTTPException(403, "Demo actions are only allowed on DEMO merchants")
    return p


@router.get("/scenarios")
def scenarios(ctx: AppContext = Depends(_enabled), db: Session = Depends(get_db)):
    built = set(db.scalars(select(Merchant.merchant_id).where(Merchant.merchant_id.like("DEMO_%"))))
    return {"items": [{"key": s.key, "merchant_id": sc.merchant_id(s.key), "title": s.title, "story": s.story,
                       "expected": s.expected, "built": sc.merchant_id(s.key) in built} for s in sc.SPECS],
            "label": "DEMO — synthetic merchants, simulated providers and simulated message delivery"}


@router.post("/reset")
def reset(ctx: AppContext = Depends(_enabled), db: Session = Depends(get_db)):
    """(Re)build every demo merchant from fixed seeds. Campaigns are left RUNNING so the measurement period can
    be advanced explicitly from the app."""
    out = []
    for spec in sc.SPECS:
        r = sc.build(db, ctx.settings, spec, run_to_completion=False)
        r.pop("api_key", None)                  # demo access is via /demo/session, keys are not echoed
        out.append(r)
    db.commit()
    return {"rebuilt": out}


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: str = Field(pattern=r"^S[1-8]$")


@router.post("/session")
def demo_session(req: SessionIn, ctx: AppContext = Depends(_enabled), db: Session = Depends(get_db)):
    mid = sc.merchant_id(req.scenario)
    if db.get(Merchant, mid) is None:
        sc.build(db, ctx.settings, sc.SPEC_BY_KEY[req.scenario])
    email = f"owner@{mid.lower()}.demo.pulse"
    user = db.scalar(select(MerchantUser).where(MerchantUser.email == email))
    if user is None:
        user = MerchantUser(merchant_id=mid, email=email, role="OWNER",
                            password_hash=auth_svc.hash_password(secrets.token_urlsafe(24)))
        db.add(user)
        db.flush()
    token = auth_svc.new_session(db, user)
    db.commit()
    return {"session_token": token, "merchant_id": mid, "role": "OWNER", "data_mode": "DEMO"}


@router.post("/campaigns/{campaign_id}/advance")
def advance(campaign_id: str, ctx: AppContext = Depends(_enabled), p: Principal = Depends(_demo_principal),
            db: Session = Depends(get_db)):
    """Jump the demo clock to the end of the measurement period and produce the verdict."""
    c = db.get(Campaign, campaign_id)
    if c is None or c.merchant_id != p.merchant.merchant_id or c.data_mode != "DEMO":
        raise HTTPException(404, "Campaign not found")
    try:
        result = lifecycle.complete(db, ctx.settings, c, p.actor, now=c.end_at + timedelta(hours=1))
    except lifecycle.LifecycleError as e:
        raise HTTPException(e.status, str(e)) from None
    db.commit()
    return result


class SimPaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: int = Field(ge=100, le=20_000_000)
    customer_key: str | None = Field(default=None, max_length=64)
    simulate_outcome: str = Field(pattern=r"^(SUCCESS|FAILED|PENDING)$")


@router.post("/payments/simulate", status_code=201)
def simulate_payment(req: SimPaymentIn, ctx: AppContext = Depends(_enabled), p: Principal = Depends(_demo_principal),
                     db: Session = Depends(get_db)):
    """Create a PENDING simulated payment. Its final status only changes through /verify (simulated status API)."""
    if req.customer_key and db.get(Customer, (p.merchant.merchant_id, req.customer_key)) is None:
        raise HTTPException(422, "customer_key is not known for this merchant")
    tx = PaymentTransaction(merchant_id=p.merchant.merchant_id, customer_key=req.customer_key, source="DEMO_SIMULATED",
                            provider="DEMO_SIMULATOR", provider_txn_id="SIMTXN-" + secrets.token_hex(8).upper(),
                            source_channel="PAYTM_PG_CHECKOUT", verification_level="SIMULATED_PROVIDER",
                            data_freshness="REAL_TIME", amount_paise=req.amount_paise, payment_mode="UPI",
                            provider_status="SIMULATED_PENDING", verified_status="PENDING", txn_at=utcnow(),
                            is_qualifying=False, is_test=True, is_synthetic=True,
                            anomaly=f"SIMULATED_OUTCOME:{req.simulate_outcome}")
    db.add(tx)
    db.commit()
    ctx.broker.publish(p.merchant.merchant_id, "payment.updated", {"id": tx.id, "status": "PENDING", "simulated": True,
                                                           "amount_paise": tx.amount_paise})
    return {"id": tx.id, "status": "PENDING", "simulated": True}


@router.post("/payments/{tx_id}/verify")
def verify_simulated(tx_id: int, ctx: AppContext = Depends(_enabled), p: Principal = Depends(_demo_principal),
                     db: Session = Depends(get_db)):
    tx = db.get(PaymentTransaction, tx_id)
    if tx is None or tx.merchant_id != p.merchant.merchant_id or tx.source != "DEMO_SIMULATED":
        raise HTTPException(404, "Payment not found")
    outcome = (tx.anomaly or "").split(":", 1)[-1] if (tx.anomaly or "").startswith("SIMULATED_OUTCOME:") else None
    if tx.verified_status == "PENDING" and outcome in ("SUCCESS", "FAILED"):
        tx.verified_status = outcome
        tx.provider_status = "SIMULATED_TXN_" + ("SUCCESS" if outcome == "SUCCESS" else "FAILURE")
        tx.is_qualifying = outcome == "SUCCESS"
        tx.anomaly = None if outcome == "SUCCESS" else "SIMULATED_PROVIDER_FAILURE: payment declined (simulated)"
        db.commit()
        ctx.broker.publish(p.merchant.merchant_id, "payment.updated", {"id": tx.id, "status": tx.verified_status,
                                                               "simulated": True, "amount_paise": tx.amount_paise,
                                                               "customer_linked": bool(tx.customer_key)})
    return {"id": tx.id, "status": tx.verified_status, "simulated": True, "customer_linked": bool(tx.customer_key),
            "customer_status": "LINKED" if tx.customer_key else "UNMATCHED_CUSTOMER"}


@router.post("/internal-session")
def internal_session(request: Request, ctx: AppContext = Depends(_enabled)):
    """DEMO ONLY: a 2-hour token for the internal Paytm view (geography, field sales). Production uses
    PULSE_INTERNAL_TOKEN behind Paytm's own staff authentication."""
    from .internal import issue_demo_token
    token, exp = issue_demo_token(request)
    return {"internal_token": token, "expires_at": exp, "role": "PAYTM_INTERNAL_DEMO",
            "label": "Demo access to the internal Paytm view. Data shown there is synthetic."}
