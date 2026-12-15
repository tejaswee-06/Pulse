"""Merchant accounts and sessions. Passwords use scrypt; only token hashes are stored."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import Merchant, MerchantSettings, MerchantUser, UserSession

SESSION_HOURS = 12
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, s, d = stored.split("$")
        dk = hashlib.scrypt(pw.encode(), salt=base64.b64decode(s), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk, base64.b64decode(d))
    except Exception:
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def register(db: Session, business_name: str, email: str, password: str, category: str | None) -> tuple[MerchantUser, str]:
    email = email.strip().lower()
    if not _EMAIL.match(email):
        raise ValueError("Enter a valid email address")
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters")
    if db.scalar(select(MerchantUser).where(MerchantUser.email == email)):
        raise ValueError("An account with this email already exists")
    mid = "M_" + secrets.token_hex(5).upper()
    db.add(Merchant(merchant_id=mid, name=business_name.strip()[:200], category=category, is_synthetic=False))
    db.flush()
    db.add(MerchantSettings(merchant_id=mid, display_name=business_name.strip()[:120]))
    user = MerchantUser(merchant_id=mid, email=email, password_hash=hash_password(password), role="OWNER")
    db.add(user)
    db.flush()
    return user, new_session(db, user)


def new_session(db: Session, user: MerchantUser) -> str:
    token = "ps_" + secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=token_hash(token), user_id=user.id, merchant_id=user.merchant_id,
                       expires_at=utcnow() + timedelta(hours=SESSION_HOURS)))
    return token


def login(db: Session, email: str, password: str) -> tuple[MerchantUser, str]:
    user = db.scalar(select(MerchantUser).where(MerchantUser.email == email.strip().lower(), MerchantUser.active.is_(True)))
    if user is None or not verify_password(password, user.password_hash):
        raise PermissionError("Invalid email or password")
    return user, new_session(db, user)


def session_user(db: Session, token: str) -> MerchantUser | None:
    s = db.get(UserSession, token_hash(token))
    if s is None or s.revoked or s.expires_at <= utcnow():
        return None
    return db.get(MerchantUser, s.user_id)


def logout(db: Session, token: str) -> None:
    s = db.get(UserSession, token_hash(token))
    if s:
        s.revoked = True


class RateLimiter:
    """In-process sliding window. Multi-worker deployments must replace this with Redis (documented)."""

    def __init__(self, limit: int, window_s: int):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


login_limiter = RateLimiter(limit=10, window_s=300)


# Copilot calls are rate-limited per merchant to control optional provider cost.
copilot_limiter = RateLimiter(limit=20, window_s=60)
# Voice synthesis/transcription calls are rate-limited per merchant (ElevenLabs usage is billed).
voice_limiter = RateLimiter(limit=30, window_s=60)
