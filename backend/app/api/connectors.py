"""Merchant-facing list and authorised statement-import routes for all payment sources."""
from __future__ import annotations
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..context import AppContext
from ..models import Merchant, ProviderConnection
from ..services.statements import MAX_STATEMENT_BYTES, import_statement
from .deps import current_merchant, get_ctx, get_db

router = APIRouter(prefix="/api/v1/connectors", tags=["connectors"])


def connection_out(c: ProviderConnection) -> dict:
    return {"id": c.id, "provider": c.provider, "channel": c.channel,
            "connection_name": c.connection_name, "external_account_id": c.external_account_id,
            "outlet_id": c.outlet_id, "terminal_id": c.terminal_id, "environment": c.environment,
            "access_mode": c.access_mode, "capabilities": c.capabilities or {}, "status": c.status,
            "authorisation_ref_present": bool(c.authorisation_ref), "secret_configured": bool(c.secret_reference)}


@router.get("")
def list_connections(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(ProviderConnection).where(
        ProviderConnection.merchant_id == merchant.merchant_id).order_by(ProviderConnection.id)))
    return {"items": [connection_out(c) for c in rows]}


@router.post("/{connection_id}/statements", status_code=201)
async def upload_statement(connection_id: int, file: UploadFile = File(...),
                           merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                           ctx: AppContext = Depends(get_ctx)):
    conn = db.scalar(select(ProviderConnection).where(
        ProviderConnection.id == connection_id, ProviderConnection.merchant_id == merchant.merchant_id))
    if conn is None:
        raise HTTPException(404, "Provider connection not found")
    content = await file.read(MAX_STATEMENT_BYTES + 1)
    if len(content) > MAX_STATEMENT_BYTES:
        raise HTTPException(413, "Statement exceeds 10 MB")
    try:
        result = import_statement(db, ctx.settings, conn, file.filename or "statement.csv", content)
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    except Exception:
        db.rollback()
        raise


@router.post("/paytm-csv", status_code=201)
async def upload_paytm_csv(file: UploadFile = File(...),
                           merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                           ctx: AppContext = Depends(get_ctx)):
    """Import a merchant-uploaded Paytm statement as batch data, never as a live feed."""
    content = await file.read(MAX_STATEMENT_BYTES + 1)
    if len(content) > MAX_STATEMENT_BYTES:
        raise HTTPException(413, "Statement exceeds 10 MB")
    conn = db.scalar(select(ProviderConnection).where(
        ProviderConnection.merchant_id == merchant.merchant_id,
        ProviderConnection.provider == "PAYTM",
        ProviderConnection.channel == "STATEMENT",
        ProviderConnection.access_mode == "REPORT_IMPORT"))
    if conn is None:
        conn = ProviderConnection(merchant_id=merchant.merchant_id, provider="PAYTM",
            channel="STATEMENT", connection_name="Paytm CSV statement upload",
            external_account_id="MERCHANT_UPLOADED_CSV", environment="production",
            access_mode="REPORT_IMPORT", capabilities={"batch_import": True},
            status="ACTIVE")
        db.add(conn)
        db.flush()
    try:
        result = import_statement(db, ctx.settings, conn, file.filename or "paytm-statement.csv", content)
        db.commit()
        return {**result, "source": "CSV_IMPORT", "data_freshness": "BATCH",
                "message": "Imported from your Paytm CSV. These are batch records, not live transactions."}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    except Exception:
        db.rollback()
        raise
