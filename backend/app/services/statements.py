"""Merchant-authorised provider statement import with provenance, idempotency and reconciliation issues."""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from ..config import Settings
from ..database import utcnow
from ..models import (ProviderConnection, ReconciliationIssue, SalesOrder, StatementImportBatch,
                      PaymentTransaction, Customer)
from .all_channels import ingest_payment, parse_provider_datetime

MAX_STATEMENT_BYTES = 10 * 1024 * 1024
REQUIRED_COLUMNS = {"provider_txn_id", "status", "txn_at"}


def _money_paise(row: dict[str, str]) -> int:
    raw_paise = (row.get("amount_paise") or "").strip()
    if raw_paise:
        return int(raw_paise)
    raw_rupees = (row.get("amount") or "").strip()
    if not raw_rupees:
        raise ValueError("amount_paise or amount is required")
    try:
        value = Decimal(raw_rupees)
    except InvalidOperation as exc:
        raise ValueError("amount is not a valid decimal") from exc
    paise = value * 100
    if paise != paise.to_integral_value():
        raise ValueError("amount has more than two decimal places")
    return int(paise)


def import_statement(db, settings: Settings, connection: ProviderConnection, filename: str,
                     content: bytes) -> dict:
    if connection.status != "ACTIVE" or connection.access_mode != "REPORT_IMPORT":
        raise ValueError("This connection is not active for statement imports")
    if not content or len(content) > MAX_STATEMENT_BYTES:
        raise ValueError("Statement must be between 1 byte and 10 MB")
    if not filename.lower().endswith(".csv"):
        raise ValueError("Only CSV reports are supported")
    digest = hashlib.sha256(content).hexdigest()
    prior = db.scalar(select(StatementImportBatch).where(StatementImportBatch.connection_id == connection.id,
                                                         StatementImportBatch.file_sha256 == digest))
    if prior:
        return {"batch_id": prior.id, "status": prior.status, "duplicate_file": True,
                "rows": prior.row_count, "accepted": prior.accepted_count,
                "duplicates": prior.duplicate_count, "rejected": prior.rejected_count}

    try:
        decoded = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
        if not reader.fieldnames:
            raise ValueError("CSV header row is missing")
        reader.fieldnames = [f.strip().lower() for f in reader.fieldnames]
        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")
        rows = list(reader)
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc

    safe_filename = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[:160] or "statement.csv"
    batch = StatementImportBatch(merchant_id=connection.merchant_id, connection_id=connection.id,
                                 provider=connection.provider, file_sha256=digest, safe_filename=safe_filename,
                                 row_count=len(rows), status="PROCESSING")
    db.add(batch)
    db.flush()
    accepted = duplicate = rejected = 0
    timestamps = []
    for line_no, raw in enumerate(rows, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            with db.begin_nested():
                txn_id = row.get("provider_txn_id", "")
                amount = _money_paise(row)
                status = row.get("status", "").upper()
                status_map = {"TXN_SUCCESS": "SUCCESS", "SUCCESS": "SUCCESS", "PAID": "SUCCESS",
                              "TXN_FAILURE": "FAILED", "FAILURE": "FAILED", "FAILED": "FAILED",
                              "PENDING": "PENDING", "UNKNOWN": "UNKNOWN"}
                if status not in status_map:
                    raise ValueError("unrecognised status")
                txn_at = parse_provider_datetime(row.get("txn_at"))
                if not txn_id:
                    raise ValueError("provider_txn_id is blank")
                external_ref = row.get("external_order_ref") or row.get("invoice_ref") or None
                customer_key = row.get("customer_key") or None
                order = db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == connection.merchant_id,
                                                            SalesOrder.external_order_ref == external_ref)) if external_ref else None
                if order:
                    customer_key = order.customer_key
                if customer_key and db.get(Customer, (connection.merchant_id, customer_key)) is None:
                    # A merchant may upload a combined customer + payment export. Create the
                    # pseudonymous customer record in this merchant's tenant before linking
                    # the payment. Missing consent is deliberately UNKNOWN (not marketable).
                    created_at_raw = row.get("customer_created_at") or row.get("customer_since") or ""
                    customer_created_at = parse_provider_datetime(created_at_raw) if created_at_raw else None
                    consent_status = (row.get("consent_status") or "UNKNOWN").upper()
                    opt_out_status = (row.get("opt_out_status") or "NOT_OPTED_OUT").upper()
                    customer_status = (row.get("customer_status") or "ACTIVE").upper()
                    if consent_status not in {"GRANTED", "DENIED", "UNKNOWN"}:
                        raise ValueError("consent_status must be GRANTED, DENIED or UNKNOWN")
                    if opt_out_status not in {"OPTED_OUT", "NOT_OPTED_OUT"}:
                        raise ValueError("opt_out_status must be OPTED_OUT or NOT_OPTED_OUT")
                    if customer_status not in {"ACTIVE", "INACTIVE", "DEACTIVATED"}:
                        raise ValueError("customer_status must be ACTIVE, INACTIVE or DEACTIVATED")
                    db.add(Customer(
                        merchant_id=connection.merchant_id,
                        customer_key=customer_key,
                        customer_created_at=customer_created_at,
                        consent_status=consent_status,
                        opt_out_status=opt_out_status,
                        customer_status=customer_status,
                        acquisition_channel=(row.get("acquisition_channel") or "STATEMENT_IMPORT")[:40],
                        is_synthetic=(row.get("is_synthetic") or "").strip().lower() in {"1", "true", "yes"},
                    ))
                    db.flush()
                tx, created = ingest_payment(
                    db, settings, connection, provider_txn_id=txn_id, amount_paise=amount,
                    currency=(row.get("currency") or "INR").upper(), status=status_map[status], txn_at=txn_at,
                    payment_mode=row.get("payment_mode") or None, bank_txn_id=row.get("bank_txn_id") or None,
                    external_order_ref=external_ref, customer_key_hint=customer_key, terminal_id=row.get("terminal_id") or None,
                    outlet_id=row.get("outlet_id") or None, verification_level="AUTHORITATIVE_REPORT",
                    data_freshness="BATCH", source="STATEMENT_IMPORT")
                if created:
                    accepted += 1
                    timestamps.append(txn_at)
                else:
                    duplicate += 1
        except Exception as exc:
            rejected += 1
            db.add(ReconciliationIssue(merchant_id=connection.merchant_id, connection_id=connection.id,
                                       issue_type="STATEMENT_ROW_REJECTED", severity="WARNING",
                                       detail=f"CSV row {line_no}: {type(exc).__name__}: {str(exc)[:350]}"))
    batch.accepted_count, batch.duplicate_count, batch.rejected_count = accepted, duplicate, rejected
    batch.status = "COMPLETED_WITH_ERRORS" if rejected else "COMPLETED"
    if timestamps:
        batch.period_start, batch.period_end = min(timestamps), max(timestamps)
    db.flush()
    return {"batch_id": batch.id, "status": batch.status, "duplicate_file": False,
            "rows": batch.row_count, "accepted": accepted, "duplicates": duplicate, "rejected": rejected,
            "data_freshness": "BATCH", "verification_level": "AUTHORITATIVE_REPORT"}
