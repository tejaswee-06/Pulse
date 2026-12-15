"""Internal Paytm views: geographic expansion intelligence, field sales, capability map, monetisation levers.

Separate from every merchant screen. Access needs either the configured PULSE_INTERNAL_TOKEN (server-to-server or a
Paytm-internal gateway) or, in demo mode only, a short-lived signed demo token from /api/v1/demo/internal-session.
A merchant session or API key is never accepted here.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import Counter

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..growth import accounts, paytm
from ..models import Merchant, MerchantReferral, MerchantSubscription
from .deps import get_db

router = APIRouter(prefix="/api/v1/internal", tags=["internal-paytm"])
DEMO_TTL = 2 * 3600


def _secret(request: Request) -> bytes:
    st = request.app.state
    if not getattr(st, "internal_secret", None):
        s = request.app.state.ctx.settings
        st.internal_secret = (s.internal_token or s.admin_token or secrets.token_urlsafe(32)).encode()
    return st.internal_secret


def issue_demo_token(request: Request) -> tuple[str, int]:
    exp = int(time.time()) + DEMO_TTL
    payload = base64.urlsafe_b64encode(f"internal-demo|{exp}".encode()).decode().rstrip("=")
    sig = hmac.new(_secret(request), payload.encode(), hashlib.sha256).hexdigest()
    return f"pid_{payload}.{sig}", exp


def require_internal(request: Request, x_pulse_internal_token: str | None = Header(default=None)) -> str:
    settings = request.app.state.ctx.settings
    tok = (x_pulse_internal_token or "").strip()
    if not tok:
        raise HTTPException(403, "Internal Paytm access required")
    if settings.internal_token and hmac.compare_digest(tok, settings.internal_token):
        return "internal-token"
    if settings.demo_enabled and tok.startswith("pid_") and "." in tok:
        payload, sig = tok[4:].rsplit(".", 1)
        good = hmac.new(_secret(request), payload.encode(), hashlib.sha256).hexdigest()
        try:
            exp = int(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode().split("|")[1])
        except Exception:
            exp = 0
        if hmac.compare_digest(good, sig) and exp > time.time():
            return "internal-demo"
    raise HTTPException(403, "Internal Paytm access required")


@router.get("/geo")
def geo(city: str | None = Query(None, max_length=40), category: str | None = Query(None, max_length=40),
        who: str = Depends(require_internal), db: Session = Depends(get_db)):
    return {**paytm.geo_overview(db, city, category), "access": who}


@router.get("/field-sales")
def field_sales(city: str | None = Query(None, max_length=40), category: str | None = Query(None, max_length=40),
                who: str = Depends(require_internal), db: Session = Depends(get_db)):
    return {**paytm.field_sales(db, city, category), "access": who}


@router.get("/capabilities")
def capabilities(who: str = Depends(require_internal), db: Session = Depends(get_db)):
    return paytm.capability_map(db)


@router.get("/monetisation")
def monetisation(who: str = Depends(require_internal), db: Session = Depends(get_db)):
    """Paytm revenue levers PULSE supports — counts from this PULSE database only, no projections."""
    plans = Counter(p for p, in db.execute(select(MerchantSubscription.plan)))
    merchants = db.scalar(select(func.count()).select_from(Merchant)) or 0
    synthetic = db.scalar(select(func.count()).select_from(Merchant).where(Merchant.is_synthetic.is_(True))) or 0
    referrals = Counter(s for s, in db.execute(select(MerchantReferral.status)))
    mrr = sum(accounts.PLANS[k]["price_paise"] * v for k, v in plans.items())
    return {"merchants": merchants, "synthetic_merchants": synthetic, "plans": dict(plans),
            "demo_monthly_subscription_value_paise": mrr, "referrals": dict(referrals),
            "levers": [
                {"lever": "Premium AI subscriptions (Starter / Growth / Pro)", "status": "Implemented (demo billing)"},
                {"lever": "Marketing services & sponsored campaigns", "status": "Channel adapters simulated; needs authorised ads integration"},
                {"lever": "Voucher & promotional partnerships", "status": "Partner network implemented; vouchers not connected"},
                {"lever": "Payment activity & merchant retention", "status": "Retention signals from verified payments (internal view)"},
                {"lever": "Soundbox / POS adoption", "status": "Device suggestions in field-sales view (synthetic prospects)"},
                {"lever": "Financial-services distribution via authorised partners", "status": "Not connected; conversation flag only"},
                {"lever": "Enterprise AI services", "status": "Not implemented in this build"},
                {"lever": "Cross-merchant sponsored discovery", "status": "Partner network implemented; sponsorship not connected"},
            ],
            "note": "Not every UPI merchant QR payment generates a fee. Better merchant performance supports engagement, "
                    "retention and ecosystem adoption; it is not booked revenue. Values here are demo counts."}
