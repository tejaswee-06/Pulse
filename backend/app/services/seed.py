"""Load the P1 data foundation into the live database so there is ONE connected system.

Reads P1's *own outputs* (data/processed/*.csv, data/segments/segment_summaries.json); P1's files remain the
analytics source of truth and are never modified. History rows are tagged ``source='P1_HISTORY'`` /
``is_synthetic=True`` and keep their original ``TXN_########`` ids and ``CUSTOMER_######`` keys.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import (Customer, Merchant, MerchantApiKey, MerchantPaytmConnection, PaymentTransaction)
from .customers import recompute_all_summaries


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_api_key(db: Session, merchant_id: str, label: str = "default") -> str:
    key = "pk_" + secrets.token_urlsafe(32)
    db.add(MerchantApiKey(merchant_id=merchant_id, key_hash=hash_api_key(key), label=label))
    db.flush()
    return key


def _s(v):
    """CSV NaN -> None so it becomes SQL NULL rather than a float in a text column."""
    return None if pd.isna(v) else str(v)


def _ts(v) -> pd.Timestamp | None:
    if pd.isna(v):
        return None
    t = pd.Timestamp(v)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def seed_from_p1(db: Session, settings: Settings, *, p1_dir: Path | None = None, batch: int = 5000) -> dict:
    p1 = Path(p1_dir or settings.p1_project_dir)
    proc, seg = p1 / "data" / "processed", p1 / "data" / "segments"
    for f in (proc / "merchants_clean.csv", proc / "customers_clean.csv", proc / "purchase_ledger.csv"):
        if not f.is_file():
            raise FileNotFoundError(f"{f} not found - run `pulse-p1 all` in the P1 project first")

    merchants = pd.read_csv(proc / "merchants_clean.csv")
    customers = pd.read_csv(proc / "customers_clean.csv")
    ledger = pd.read_csv(proc / "purchase_ledger.csv")

    counts = {"merchants": 0, "customers": 0, "transactions": 0}
    existing_m = set(db.scalars(select(Merchant.merchant_id)))
    for r in merchants.itertuples():
        if r.merchant_id not in existing_m:
            db.add(Merchant(merchant_id=r.merchant_id, name=r.merchant_name_or_alias, category=r.merchant_category,
                            timezone=r.timezone, scenario_id=r.scenario_id, is_synthetic=True))
            counts["merchants"] += 1
    db.flush()

    existing_c = set(db.execute(select(Customer.merchant_id, Customer.customer_key)).all())
    rows = []
    for r in customers.itertuples():
        if (r.merchant_id, r.customer_id) in existing_c:
            continue
        created = _ts(r.customer_created_at)
        rows.append(dict(merchant_id=r.merchant_id, customer_key=r.customer_id,
                         customer_created_at=created.to_pydatetime() if created is not None else None,
                         consent_status=_s(r.consent_status) or "UNKNOWN",
                         opt_out_status=_s(r.opt_out_status) or "NOT_OPTED_OUT",
                         customer_status=_s(r.customer_status) or "ACTIVE",
                         customer_dq_flag=_s(r.customer_dq_flag),
                         acquisition_channel=_s(r.acquisition_channel), is_synthetic=True))
    for i in range(0, len(rows), batch):
        db.bulk_insert_mappings(Customer, rows[i:i + batch])
    counts["customers"] = len(rows)
    db.flush()

    existing_t = set(db.scalars(select(PaymentTransaction.provider_txn_id).where(
        PaymentTransaction.provider == "P1_SYNTHETIC")))
    tx_rows = []
    for r in ledger.itertuples():
        if r.transaction_id in existing_t:
            continue
        ts = _ts(r.purchase_timestamp)
        tx_rows.append(dict(
            merchant_id=r.merchant_id, order_id=None, customer_key=r.customer_id, source="P1_HISTORY",
            provider="P1_SYNTHETIC", provider_txn_id=r.transaction_id, amount_paise=int(r.gross_paise),
            currency="INR", verified_status="SUCCESS", provider_status="P1_LEDGER", txn_at=ts.to_pydatetime(),
            refunded_paise=int(r.refunded_paise), reversed_paise=int(r.reversed_paise),
            is_qualifying=bool(r.is_qualifying), is_test=False, is_synthetic=True))
    for i in range(0, len(tx_rows), batch):
        db.bulk_insert_mappings(PaymentTransaction, tx_rows[i:i + batch])
    counts["transactions"] = len(tx_rows)
    db.flush()

    # Summaries/segments as of P1's own analysis date, so the DB starts identical to P1's segment files.
    as_of = None
    sj = seg / "segment_summaries.json"
    if sj.is_file():
        as_of = date.fromisoformat(json.loads(sj.read_text())["analysis_date"])
    counts["summaries"] = sum(recompute_all_summaries(db, settings, m, as_of)
                              for m in db.scalars(select(Merchant.merchant_id).where(Merchant.is_synthetic.is_(True))))
    counts["analysis_date"] = as_of.isoformat() if as_of else None
    return counts


def ensure_paytm_connection(db: Session, settings: Settings) -> MerchantPaytmConnection | None:
    """Bind the single staging MID from the environment to the configured Pulse merchant (hackathon proof)."""
    if not settings.paytm_mid:
        return None
    conn = db.scalar(select(MerchantPaytmConnection).where(MerchantPaytmConnection.mid == settings.paytm_mid))
    if conn is None:
        if db.get(Merchant, settings.paytm_pulse_merchant_id) is None:
            raise ValueError(f"Merchant {settings.paytm_pulse_merchant_id} not found; seed first")
        conn = MerchantPaytmConnection(
            merchant_id=settings.paytm_pulse_merchant_id, mid=settings.paytm_mid, environment=settings.paytm_env,
            secret_reference="env:PAYTM_MERCHANT_KEY", website_name=settings.paytm_website_name,
            webhook_enabled=bool(settings.paytm_payment_webhook_url), status="ACTIVE")
        db.add(conn)
        db.flush()
    return conn
