"""Controlled data-quality fault injection.

Faults are injected into otherwise-clean raw tables. Every injected fault is
recorded (fault_type, record id, detail) in the scenario-truth layer so tests can
prove the validation layer detects them. Analytics never read this log.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd


def _shift_iso(ts: str, **delta) -> str:
    return (datetime.fromisoformat(ts) + timedelta(**delta)).isoformat()


def inject_transaction_faults(txn: pd.DataFrame, merchant_id: str, other_merchants: list[str], counts: dict[str, int],
                              rng: np.random.Generator, as_of_iso: str, unknown_customer_base: int,
                              new_txn_base: int) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    log: list[dict[str, Any]] = []
    txn = txn.copy()
    m = txn["merchant_id"] == merchant_id
    referenced = set(txn["refund_reference"].dropna()) | set(txn["reversal_reference"].dropna())
    pool_mask = (m & (txn["transaction_type"] == "PURCHASE") & (txn["payment_status"] == "SUCCESS")
                 & ~txn["transaction_id"].isin(referenced))
    pool = list(txn.index[pool_mask])
    rng.shuffle(pool)

    def take(k: int) -> list[int]:
        nonlocal pool
        chosen, pool = pool[:k], pool[k:]
        return chosen

    def rec(fault, idx, detail, record_id=None):
        log.append({"merchant_id": merchant_id, "entity": "transaction", "fault_type": fault,
                    "record_id": record_id or txn.at[idx, "transaction_id"], "detail": detail})

    new_rows: list[dict[str, Any]] = []
    c = counts

    for i in take(c.get("missing_timestamp", 0)):
        txn.at[i, "transaction_timestamp"] = None; rec("missing_timestamp", i, "transaction_timestamp blanked")
    bad_ts = ["2026-13-41T25:61:00+05:30", "not-a-date", "31/02/2026 10:00", "2026-07-00T10:00:00+05:30"]
    for k, i in enumerate(take(c.get("invalid_timestamp", 0))):
        txn.at[i, "transaction_timestamp"] = bad_ts[k % len(bad_ts)]; rec("invalid_timestamp", i, bad_ts[k % len(bad_ts)])
    for i in take(c.get("future_timestamp", 0)):
        ts = _shift_iso(as_of_iso, days=int(rng.integers(3, 20)))
        txn.at[i, "transaction_timestamp"] = ts; txn.at[i, "ingestion_timestamp"] = as_of_iso
        rec("future_timestamp", i, ts)
    for i in take(c.get("utc_offset_timestamp", 0)):
        utc = datetime.fromisoformat(txn.at[i, "transaction_timestamp"]).astimezone(timezone.utc)
        txn.at[i, "transaction_timestamp"] = utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        rec("utc_offset_timestamp", i, "same instant written in UTC (Z)")
    for i in take(c.get("naive_timestamp", 0)):
        txn.at[i, "transaction_timestamp"] = txn.at[i, "transaction_timestamp"][:19]
        rec("naive_timestamp", i, "timezone offset removed")
    for i in take(c.get("ingestion_before_transaction", 0)):
        txn.at[i, "ingestion_timestamp"] = _shift_iso(txn.at[i, "transaction_timestamp"], hours=-2)
        rec("ingestion_before_transaction", i, "ingestion 2h before transaction")
    for i in take(c.get("negative_amount", 0)):
        txn.at[i, "amount_paise"] = "-" + str(txn.at[i, "amount_paise"]); rec("negative_amount", i, "amount negated")
    for i in take(c.get("zero_amount", 0)):
        txn.at[i, "amount_paise"] = "0"; rec("zero_amount", i, "amount set to 0")
    for i in take(c.get("non_integer_amount", 0)):
        txn.at[i, "amount_paise"] = f"{int(txn.at[i, 'amount_paise']) / 100:.2f}"
        rec("non_integer_amount", i, "amount written in rupees with decimals")
    for i in take(c.get("unsupported_currency", 0)):
        txn.at[i, "currency"] = "USD"; rec("unsupported_currency", i, "currency USD")
    for i in take(c.get("invalid_status", 0)):
        txn.at[i, "transaction_status"] = "PENDING_REVIEW"; rec("invalid_status", i, "PENDING_REVIEW")
    for i in take(c.get("status_conflict", 0)):
        txn.at[i, "payment_status"] = "FAILED"; rec("status_conflict", i, "transaction SUCCESS / payment FAILED")
    for i in take(c.get("missing_merchant_id", 0)):
        txn.at[i, "merchant_id"] = None; rec("missing_merchant_id", i, "merchant_id blanked")
    for i in take(c.get("unknown_merchant_id", 0)):
        txn.at[i, "merchant_id"] = "MERCHANT_999"; rec("unknown_merchant_id", i, "MERCHANT_999")
    for k, i in enumerate(take(c.get("unknown_customer_id", 0))):
        cid = f"CUSTOMER_{unknown_customer_base + k:06d}"
        txn.at[i, "customer_id"] = cid; rec("unknown_customer_id", i, cid)
    if other_merchants:
        for k, i in enumerate(take(c.get("cross_merchant_customer", 0))):
            om = other_merchants[k % len(other_merchants)]
            txn.at[i, "merchant_id"] = om; rec("cross_merchant_customer", i, f"merchant_id changed to {om}")

    # duplicates (appended copies with identical transaction_id)
    for i in take(c.get("duplicate_exact", 0)):
        row = txn.loc[i].to_dict(); row["_order_sec"] = row["_order_sec"] + 30
        new_rows.append(row); rec("duplicate_exact", i, "identical replay")
    for i in take(c.get("duplicate_conflict", 0)):
        row = txn.loc[i].to_dict(); row["amount_paise"] = str(int(row["amount_paise"]) + 10_000)
        row["_order_sec"] = row["_order_sec"] + 45
        new_rows.append(row); rec("duplicate_conflict", i, "same id, amount +10000 paise")

    # bad refunds (new rows)
    tmpl_pool = take(c.get("orphan_refund", 0) + c.get("refund_exceeds_original", 0) + c.get("refund_before_original", 0))
    k_new = 0

    def new_refund(orig_idx, ref_id, amount, ts, fault, detail):
        nonlocal k_new
        o = txn.loc[orig_idx]
        tid = f"TXN_{new_txn_base + k_new:08d}"; k_new += 1
        new_rows.append({**o.to_dict(), "transaction_id": tid, "transaction_type": "REFUND",
                         "transaction_status": "REFUNDED", "payment_status": "SUCCESS",
                         "amount_paise": str(amount), "refund_reference": ref_id, "reversal_reference": None,
                         "transaction_timestamp": ts, "ingestion_timestamp": _shift_iso(ts, minutes=3),
                         "source_event_id": f"SRCEVT_F{tid[4:]}",
                         "_order_sec": o["_order_sec"] + 120})
        log.append({"merchant_id": merchant_id, "entity": "transaction", "fault_type": fault,
                    "record_id": tid, "detail": detail})

    it = iter(tmpl_pool)
    for _ in range(c.get("orphan_refund", 0)):
        i = next(it)
        new_refund(i, f"TXN_{new_txn_base + 900_000 + k_new:08d}", 5000,
                   _shift_iso(txn.at[i, "transaction_timestamp"], days=1), "orphan_refund", "reference does not exist")
    for _ in range(c.get("refund_exceeds_original", 0)):
        i = next(it)
        amt = int(txn.at[i, "amount_paise"]) * 3 // 2
        new_refund(i, txn.at[i, "transaction_id"], amt, _shift_iso(txn.at[i, "transaction_timestamp"], days=1),
                   "refund_exceeds_original", f"refund {amt} > original {txn.at[i, 'amount_paise']}")
    for _ in range(c.get("refund_before_original", 0)):
        i = next(it)
        new_refund(i, txn.at[i, "transaction_id"], 1000, _shift_iso(txn.at[i, "transaction_timestamp"], days=-1),
                   "refund_before_original", "refund timestamp 1 day before original")

    if new_rows:
        txn = pd.concat([txn, pd.DataFrame(new_rows)], ignore_index=True)
    return txn, log


def inject_customer_faults(cust: pd.DataFrame, merchant_id: str, counts: dict[str, int],
                           rng: np.random.Generator) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    log: list[dict[str, Any]] = []
    cust = cust.copy()
    pool = list(cust.index[cust["merchant_id"] == merchant_id])
    rng.shuffle(pool)
    new_rows = []
    k = counts.get("customer_duplicate_conflict", 0)
    for i in pool[:k]:
        row = cust.loc[i].to_dict()
        row["consent_status"] = "DENIED" if row["consent_status"] != "DENIED" else "GRANTED"
        new_rows.append(row)
        log.append({"merchant_id": merchant_id, "entity": "customer", "fault_type": "customer_duplicate_conflict",
                    "record_id": row["customer_id"], "detail": "duplicate customer row with different consent"})
    pool = pool[k:]
    k2 = counts.get("customer_invalid_consent", 0)
    for i in pool[:k2]:
        cust.at[i, "consent_status"] = "MAYBE"
        log.append({"merchant_id": merchant_id, "entity": "customer", "fault_type": "customer_invalid_consent",
                    "record_id": cust.at[i, "customer_id"], "detail": "consent_status=MAYBE"})
    pool = pool[k2:]
    for i in pool[:counts.get("customer_invalid_opt_out", 0)]:
        cust.at[i, "opt_out_status"] = "SOMETIMES"
        log.append({"merchant_id": merchant_id, "entity": "customer", "fault_type": "customer_invalid_opt_out",
                    "record_id": cust.at[i, "customer_id"], "detail": "opt_out_status=SOMETIMES"})
    if new_rows:
        cust = pd.concat([cust, pd.DataFrame(new_rows)], ignore_index=True)
    return cust, log
