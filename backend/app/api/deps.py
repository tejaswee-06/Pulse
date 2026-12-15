"""Request dependencies: app context, DB session, merchant authentication, admin authentication."""
from __future__ import annotations

import hmac
import base64
import hashlib
import time
from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..models import Merchant, MerchantApiKey
from ..services.seed import hash_api_key


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(ctx: AppContext = Depends(get_ctx)) -> Iterator[Session]:
    db = ctx.session_factory()
    try:
        yield db
    finally:
        db.close()


def merchant_from_key(db: Session, key: str | None) -> Merchant:
    if not key:
        raise HTTPException(401, "Missing API key", headers={"WWW-Authenticate": "ApiKey"})
    row = db.scalar(select(MerchantApiKey).where(MerchantApiKey.key_hash == hash_api_key(key),
                                                 MerchantApiKey.active.is_(True)))
    merchant = db.get(Merchant, row.merchant_id) if row else None
    if merchant is None:
        raise HTTPException(401, "Invalid API key", headers={"WWW-Authenticate": "ApiKey"})
    return merchant


class Principal:
    """Who is calling: the merchant (tenant), a human-readable actor and a role."""

    def __init__(self, merchant: Merchant, actor: str, role: str):
        self.merchant, self.actor, self.role = merchant, actor, role


def current_principal(x_pulse_api_key: str | None = Header(default=None),
                      authorization: str | None = Header(default=None),
                      db: Session = Depends(get_db)) -> Principal:
    """Tenant is resolved ONLY from a server-side credential (session token or API key); never from body/URL."""
    if authorization and authorization.lower().startswith("bearer "):
        from ..services.auth import session_user
        user = session_user(db, authorization[7:].strip())
        if user is None:
            raise HTTPException(401, "Session expired or invalid", headers={"WWW-Authenticate": "Bearer"})
        return Principal(db.get(Merchant, user.merchant_id), f"user:{user.email}", user.role)
    merchant = merchant_from_key(db, x_pulse_api_key)
    return Principal(merchant, "api-key", "OWNER")


def current_merchant(p: Principal = Depends(current_principal)) -> Merchant:
    return p.merchant


def require_role(*roles: str):
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if p.role not in roles:
            raise HTTPException(403, f"Requires role: {' or '.join(roles)}")
        return p
    return dep


def issue_stream_token(db: Session, merchant_id: str, ttl_seconds: int = 120) -> tuple[str, int]:
    from ..services.seed import create_api_key
    if db.scalar(select(MerchantApiKey).where(MerchantApiKey.merchant_id == merchant_id,
                                              MerchantApiKey.active.is_(True))) is None:
        create_api_key(db, merchant_id, "stream-signing")   # session-only merchants need a signing key
        db.commit()
    """Issue a short-lived token for EventSource clients; permanent API keys never go in query strings."""
    row = db.scalar(select(MerchantApiKey).where(MerchantApiKey.merchant_id == merchant_id,
                                                  MerchantApiKey.active.is_(True)).order_by(MerchantApiKey.id))
    if row is None:
        raise HTTPException(401, "No active merchant API key")
    expires = int(time.time()) + ttl_seconds
    payload = f"{merchant_id}|{expires}".encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    signature = hmac.new(row.key_hash.encode("ascii"), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}", expires


def merchant_from_stream_token(db: Session, token: str | None) -> Merchant:
    if not token or "." not in token:
        raise HTTPException(401, "Missing short-lived stream token")
    encoded, supplied = token.rsplit(".", 1)
    try:
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8")
        merchant_id, expiry = payload.rsplit("|", 1)
        if int(expiry) < int(time.time()):
            raise ValueError("expired")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(401, "Invalid or expired stream token") from None
    rows = list(db.scalars(select(MerchantApiKey).where(MerchantApiKey.merchant_id == merchant_id,
                                    MerchantApiKey.active.is_(True))))
    valid = any(hmac.compare_digest(
        hmac.new(row.key_hash.encode("ascii"), encoded.encode("ascii"), hashlib.sha256).hexdigest(), supplied)
        for row in rows)
    merchant = db.get(Merchant, merchant_id) if valid else None
    if merchant is None:
        raise HTTPException(401, "Invalid or expired stream token")
    return merchant


def current_merchant_stream(stream_token: str | None = Query(default=None),
                            ctx: AppContext = Depends(get_ctx)) -> Merchant:
    """EventSource uses a 2-minute token minted by an authenticated POST; long-lived API keys stay out of URLs."""
    db = ctx.session_factory()
    try:
        return merchant_from_stream_token(db, stream_token)
    finally:
        db.close()


def require_admin(request: Request, x_admin_token: str | None = Header(default=None)) -> None:
    expected = request.app.state.ctx.settings.admin_token
    if not expected or not x_admin_token or not hmac.compare_digest(expected, x_admin_token):
        raise HTTPException(403, "Admin token required")
