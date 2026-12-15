"""Public Paytm endpoints: Payment Status webhook, Refund webhook and the browser checkout callback.

Order of operations (guide §9): parse -> verify CHECKSUMHASH -> persist the event once -> acknowledge ->
verify with the Transaction Status API in the background. Nothing here marks a payment successful by itself.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session
from urllib.parse import urlencode

from ..context import AppContext
from ..services.webhooks import ingest, process_event
from ..api.deps import get_ctx, get_db

router = APIRouter(tags=["paytm-webhooks"])
MAX_BODY_BYTES = 64 * 1024


async def read_params(request: Request) -> dict[str, str]:
    """Paytm posts key/value form data; JSON-bodied notifications are accepted too (newer products)."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise HTTPException(413, "Payload too large")
    ctype = request.headers.get("content-type", "").lower()
    if "application/json" in ctype:
        data = await request.json()
        if not isinstance(data, dict):
            raise HTTPException(400, "Expected a JSON object")
        return {str(k): (v if isinstance(v, str) else json.dumps(v, separators=(",", ":"))) for k, v in data.items()
                if v is not None}
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


def _handle(event_type: str):
    async def endpoint(request: Request, background: BackgroundTasks, ctx: AppContext = Depends(get_ctx),
                       db: Session = Depends(get_db)):
        params = await read_params(request)
        result = ingest(db, event_type, params)
        if result.process and result.event_id is not None:
            background.add_task(process_event, ctx, result.event_id)
        return JSONResponse(result.body, status_code=result.http_status)
    return endpoint


router.add_api_route("/api/v1/webhooks/paytm/payment-status", _handle("PAYMENT_STATUS"), methods=["POST"])
router.add_api_route("/api/v1/webhooks/paytm/refund-status", _handle("REFUND_STATUS"), methods=["POST"])


@router.post("/api/v1/payments/paytm/callback")
async def paytm_callback(request: Request, background: BackgroundTasks, ctx: AppContext = Depends(get_ctx),
                         db: Session = Depends(get_db)):
    """Checkout callback (browser POST). A SECONDARY signal: it may be intermediate, so it only triggers a
    server-to-server status check and then sends the customer back to the frontend without claiming success."""
    params = await read_params(request)
    order_id = params.get("ORDERID", "")
    result = ingest(db, "CALLBACK", params)
    if result.http_status in (401, 404, 400):
        raise HTTPException(result.http_status, result.body["detail"])
    if result.process and result.event_id is not None:
        background.add_task(process_event, ctx, result.event_id)
    target = f"{ctx.settings.frontend_url.rstrip('/')}/payments/result?{urlencode({'orderId': order_id})}"
    return RedirectResponse(target, status_code=303)
