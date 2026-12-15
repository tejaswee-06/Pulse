"""Hand-built ledgers for exact analytics tests."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd


def ledger(rows: list[tuple]) -> pd.DataFrame:
    """rows: (customer_id, 'YYYY-MM-DD', gross, refunded=0, reversed=0, merchant='MERCHANT_001')"""
    out = []
    for i, r in enumerate(rows):
        cid, d, gross, *rest = r
        refunded = rest[0] if len(rest) > 0 else 0
        reversed_ = rest[1] if len(rest) > 1 else 0
        mid = rest[2] if len(rest) > 2 else "MERCHANT_001"
        net = gross - refunded - reversed_
        out.append({"transaction_id": f"TXN_{i + 1:08d}", "merchant_id": mid, "customer_id": cid,
                    "purchase_date": date.fromisoformat(d), "gross_paise": gross, "refunded_paise": refunded,
                    "reversed_paise": reversed_, "net_paise": net, "is_reversed": reversed_ > 0,
                    "is_qualifying": reversed_ == 0 and net > 0})
    return pd.DataFrame(out)


def customers(ids: list[str], merchant: str = "MERCHANT_001", **kw) -> pd.DataFrame:
    return pd.DataFrame({
        "customer_id": ids, "merchant_id": merchant,
        "customer_created_at": pd.Timestamp("2026-01-01T10:00:00+05:30"),
        "consent_status": kw.get("consent", "GRANTED"), "opt_out_status": kw.get("opt", "NOT_OPTED_OUT"),
        "customer_status": "ACTIVE", "customer_dq_flag": "OK",
    })


CALC_TS = datetime(2026, 11, 28, 1, 0)
