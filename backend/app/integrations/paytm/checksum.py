"""Paytm checksum / signature utilities.

Re-implementation of Paytm's published checksum algorithm (the same one used by the official
``PaytmChecksum`` utilities): ``sha256(values|salt) + salt`` encrypted with AES-128/192/256-CBC
using the Merchant Key and Paytm's fixed IV, then base64 encoded.

It is implemented here (with ``cryptography``) instead of depending on the third-party ``paytmchecksum``
PyPI package, which is not published by Paytm. Tests pin the algorithm against known vectors.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import string
from typing import Any

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_IV = b"@@@@&&&&####$$$$"
_SALT_CHARS = string.ascii_letters + string.digits
_VALID_KEY_LENGTHS = (16, 24, 32)


class ChecksumError(ValueError):
    pass


def _key_bytes(key: str) -> bytes:
    kb = key.encode("utf-8")
    if len(kb) not in _VALID_KEY_LENGTHS:
        raise ChecksumError("Merchant key has an invalid length")
    return kb


def _encrypt(plain: str, key: str) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(plain.encode("utf-8")) + padder.finalize()
    enc = Cipher(algorithms.AES(_key_bytes(key)), modes.CBC(_IV)).encryptor()
    return base64.b64encode(enc.update(data) + enc.finalize()).decode("ascii")


def _decrypt(token: str, key: str) -> str:
    raw = base64.b64decode(token, validate=True)
    dec = Cipher(algorithms.AES(_key_bytes(key)), modes.CBC(_IV)).decryptor()
    data = dec.update(raw) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return (unpadder.update(data) + unpadder.finalize()).decode("utf-8")


def params_to_string(params: dict[str, Any]) -> str:
    """Values joined with '|' ordered by sorted key; None / 'null' become empty (Paytm convention)."""
    out = []
    for k in sorted(params):
        v = params[k]
        out.append("" if v is None or str(v).lower() == "null" else str(v))
    return "|".join(out)


def _hash_with_salt(text: str, salt: str) -> str:
    return hashlib.sha256(f"{text}|{salt}".encode("utf-8")).hexdigest() + salt


def generate_signature(payload: dict[str, Any] | str, key: str, *, salt: str | None = None) -> str:
    text = params_to_string(payload) if isinstance(payload, dict) else payload
    if not isinstance(text, str):
        raise ChecksumError("dict or str expected")
    salt = salt or "".join(secrets.choice(_SALT_CHARS) for _ in range(4))
    return _encrypt(_hash_with_salt(text, salt), key)


def verify_signature(payload: dict[str, Any] | str, key: str, checksum: str) -> bool:
    """Constant-time verification. Returns False (never raises) on any malformed input."""
    try:
        if isinstance(payload, dict):
            payload = {k: v for k, v in payload.items() if k != "CHECKSUMHASH"}
            text = params_to_string(payload)
        else:
            text = payload
        expected_hash = _decrypt(checksum, key)
        salt = expected_hash[-4:]
        return hmac.compare_digest(expected_hash.encode("utf-8"), _hash_with_salt(text, salt).encode("utf-8"))
    except Exception:  # bad base64 / padding / key length / unicode => not valid
        return False


def compact_json(obj: Any) -> str:
    """The exact string that is signed AND sent for request bodies (no whitespace)."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
