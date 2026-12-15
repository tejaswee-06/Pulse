"""Operational endpoints (admin token). Used by cron / ops, never by the browser."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..models import Merchant, ProviderConnection
from ..services.customers import recompute_all_summaries
from ..services.reconcile import reconcile_unresolved
from ..schemas import ProviderConnectionIn
from .deps import get_ctx, get_db, require_admin

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.post("/reconcile")
def run_reconcile(ctx: AppContext = Depends(get_ctx)):
    r = reconcile_unresolved(ctx)
    return {"checked": r.checked, "updated": r.updated, "errors": r.errors, "notes": r.notes}


@router.post("/refresh-summaries")
def refresh_summaries(ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    """Re-age recency/segments for every customer (they change with time even without a new payment)."""
    n = 0
    for mid in db.scalars(select(Merchant.merchant_id)):
        n += recompute_all_summaries(db, ctx.settings, mid)
    db.commit()
    return {"customers_refreshed": n, "as_of": date.today().isoformat()}


@router.post("/provider-connections", status_code=201)
def create_provider_connection(req: ProviderConnectionIn, db: Session = Depends(get_db)):
    """Register a provider connection only after a merchant-authorised integration arrangement exists.

    Secrets are references (for example env:PULSE_BANK_FEED_SECRET), never raw key material.
    """
    if db.get(Merchant, req.merchant_id) is None:
        from fastapi import HTTPException
        raise HTTPException(404, "Merchant not found")
    if req.status == "ACTIVE" and not req.authorisation_ref:
        from fastapi import HTTPException
        raise HTTPException(422, "An authorisation_ref is required before a connection can be activated")
    if req.access_mode == "WEBHOOK" and not req.secret_reference:
        from fastapi import HTTPException
        raise HTTPException(422, "WEBHOOK connections require a secret_reference")
    if req.access_mode == "REPORT_IMPORT" and req.channel != "STATEMENT":
        from fastapi import HTTPException
        raise HTTPException(422, "REPORT_IMPORT connections must use channel=STATEMENT")
    row = ProviderConnection(merchant_id=req.merchant_id, provider=req.provider, channel=req.channel,
                             connection_name=req.connection_name, external_account_id=req.external_account_id,
                             environment=req.environment, outlet_id=req.outlet_id, terminal_id=req.terminal_id,
                             access_mode=req.access_mode, secret_reference=req.secret_reference,
                             capabilities=req.capabilities, authorisation_ref=req.authorisation_ref,
                             status=req.status)
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "merchant_id": row.merchant_id, "provider": row.provider, "channel": row.channel,
            "access_mode": row.access_mode, "status": row.status, "secret_reference_stored": bool(row.secret_reference)}


@router.get("/provider-connections")
def admin_provider_connections(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(ProviderConnection).order_by(ProviderConnection.merchant_id, ProviderConnection.id)))
    return {"items": [{"id": r.id, "merchant_id": r.merchant_id, "provider": r.provider, "channel": r.channel,
                       "access_mode": r.access_mode, "external_account_id": r.external_account_id,
                       "outlet_id": r.outlet_id, "terminal_id": r.terminal_id, "status": r.status,
                       "authorisation_ref_present": bool(r.authorisation_ref),
                       "secret_reference_present": bool(r.secret_reference)} for r in rows]}
