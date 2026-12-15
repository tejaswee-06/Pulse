"""Shared fixtures.

* ``pipeline`` runs the complete default pipeline (seed 20261128, 3 x 1,400 customers, 180 days) once
  per test session into a temporary directory and returns its Settings.
* ``make_tables`` builds tiny hand-written raw tables for exact unit tests.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from pulse_p1.pipeline.run_pipeline import run_all
from pulse_p1.settings import load_settings
from pulse_p1.utils import setup_logging

setup_logging("WARNING")

TXN_COLS = ["transaction_id", "merchant_id", "customer_id", "transaction_timestamp", "ingestion_timestamp",
            "amount_paise", "currency", "transaction_status", "payment_status", "transaction_type",
            "payment_method", "refund_reference", "reversal_reference", "source_event_id", "is_synthetic"]
CUST_COLS = ["customer_id", "merchant_id", "customer_created_at", "first_purchase_at", "consent_status",
             "opt_out_status", "customer_status", "acquisition_channel", "is_synthetic"]


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory):
    d = tmp_path_factory.mktemp("pulse_data")
    s = load_settings(data_dir=d)
    s.ensure_dirs()
    run_all(s)
    return s


def _raw(rows: list[dict], cols: list[str], name: str) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=cols).astype(object)
    df = df.map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
    df.insert(0, "raw_row_number", range(1, len(df) + 1))
    df.insert(1, "source_file", f"{name}.csv")
    return df


def txn(tid: int, cust: str = "CUSTOMER_100001", ts: str = "2026-06-10T10:00:00+05:30", amount="10000",
        ttype="PURCHASE", status="SUCCESS", pstatus=None, merchant="MERCHANT_001", ref=None, ing=None, **kw) -> dict:
    pstatus = pstatus or ("FAILED" if status == "FAILED" else "SUCCESS")
    row = {"transaction_id": f"TXN_{tid:08d}", "merchant_id": merchant, "customer_id": cust,
           "transaction_timestamp": ts, "ingestion_timestamp": ing or ts, "amount_paise": amount, "currency": "INR",
           "transaction_status": status, "payment_status": pstatus, "transaction_type": ttype,
           "payment_method": "UPI", "refund_reference": ref if ttype == "REFUND" else None,
           "reversal_reference": ref if ttype == "REVERSAL" else None,
           "source_event_id": f"SRCEVT_{tid:010d}", "is_synthetic": "True"}
    row.update(kw)
    return row


def cust(cid: str, merchant: str = "MERCHANT_001", consent="GRANTED", opt="NOT_OPTED_OUT", status="ACTIVE",
         created="2026-01-01T10:00:00+05:30") -> dict:
    return {"customer_id": cid, "merchant_id": merchant, "customer_created_at": created, "first_purchase_at": None,
            "consent_status": consent, "opt_out_status": opt, "customer_status": status,
            "acquisition_channel": "QR_PAYMENT", "is_synthetic": "True"}


@pytest.fixture
def make_tables():
    def _make(txns: list[dict], customers: list[dict] | None = None, events: list[dict] | None = None):
        customers = customers if customers is not None else [cust("CUSTOMER_100001"), cust("CUSTOMER_100002"),
                                                             cust("CUSTOMER_200001", "MERCHANT_002")]
        merchants = pd.DataFrame([
            {"merchant_id": m, "merchant_name_or_alias": m, "merchant_category": "GROCERY_KIRANA", "currency": "INR",
             "timezone": "Asia/Kolkata", "scenario_id": "A", "created_at": "2025-01-01T10:00:00+05:30",
             "is_synthetic": "True"} for m in ("MERCHANT_001", "MERCHANT_002")])
        merchants.insert(0, "raw_row_number", range(1, 3)); merchants.insert(1, "source_file", "merchants.csv")
        ev_cols = ["event_id", "merchant_id", "customer_id", "event_type", "event_timestamp", "ingestion_timestamp",
                   "source", "is_synthetic"]
        return {"merchants": merchants, "customers": _raw(customers, CUST_COLS, "customers"),
                "transactions": _raw(txns, TXN_COLS, "transactions"),
                "consent_events": _raw(events or [], ev_cols, "consent_events")}
    return _make


AS_OF = pd.Timestamp("2026-11-28T02:00:00+05:30")


@pytest.fixture
def analytics_cfg():
    return load_settings().analytics


def d(s: str) -> date:
    return date.fromisoformat(s)
