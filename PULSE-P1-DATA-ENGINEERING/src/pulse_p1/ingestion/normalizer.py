"""Convert raw string records into typed internal columns (without dropping anything).

Typed columns are added next to the raw ones with a ``_clean`` / ``_parsed``
suffix so the raw value is always preserved for audit.
"""
from __future__ import annotations

import pandas as pd

from ..preprocessing.timestamp_normalization import parse_timestamps
from ..schemas import STATUS_NORMALISATION

INT_RE = r"^-?\d+$"


def normalise_status(s: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (canonical_status or None if unrecognised, was_variant flag)."""
    up = s.astype(object).where(s.notna(), None)
    key = up.map(lambda v: v.strip().upper() if isinstance(v, str) else None)
    canon = key.map(lambda k: STATUS_NORMALISATION.get(k) if k else None)
    variant = canon.notna() & (up != canon)
    return canon, variant


def normalise_transactions(txn: pd.DataFrame, merchant_tz: dict[str, str], default_tz: str) -> pd.DataFrame:
    t = txn.copy()
    tz = t["merchant_id"].map(merchant_tz).fillna(default_tz)
    t["transaction_ts"], t["ts_parse_status"] = parse_timestamps(t["transaction_timestamp"], tz)
    t["ingestion_ts"], t["ing_parse_status"] = parse_timestamps(t["ingestion_timestamp"], tz)

    amt = t["amount_paise"].astype(object)
    is_int = amt.fillna("").astype(str).str.match(INT_RE)
    t["amount_int"] = pd.array([int(v) if ok else pd.NA for v, ok in zip(amt, is_int)], dtype="Int64")
    t["amount_is_integer"] = is_int

    t["transaction_status_clean"], t["tstatus_variant"] = normalise_status(t["transaction_status"])
    t["payment_status_clean"], t["pstatus_variant"] = normalise_status(t["payment_status"])
    t["payment_status_clean"] = t["payment_status_clean"].where(
        t["payment_status_clean"].isin(["SUCCESS", "FAILED"]), None)
    tt = t["transaction_type"].map(lambda v: v.strip().upper() if isinstance(v, str) else None)
    t["transaction_type_clean"] = tt.where(tt.isin(["PURCHASE", "REFUND", "REVERSAL"]), None)
    t["currency_clean"] = t["currency"].map(lambda v: v.strip().upper() if isinstance(v, str) else None)
    return t


CONSENT_VALUES = {"GRANTED", "DENIED"}
OPT_OUT_VALUES = {"NOT_OPTED_OUT", "OPTED_OUT"}
CUSTOMER_STATUS_VALUES = {"ACTIVE", "DEACTIVATED"}


def normalise_customers(cust: pd.DataFrame, merchant_tz: dict[str, str], default_tz: str) -> pd.DataFrame:
    c = cust.copy()
    tz = c["merchant_id"].map(merchant_tz).fillna(default_tz)
    c["created_ts"], c["created_parse_status"] = parse_timestamps(c["customer_created_at"], tz)
    up = lambda v: v.strip().upper() if isinstance(v, str) else None  # noqa: E731
    cs = c["consent_status"].map(up)
    c["consent_missing"] = cs.isna()
    c["consent_invalid"] = cs.notna() & ~cs.isin(CONSENT_VALUES | {"UNKNOWN"})
    c["consent_status_clean"] = cs.where(cs.isin(CONSENT_VALUES), "UNKNOWN")
    oo = c["opt_out_status"].map(up)
    c["opt_out_invalid"] = ~oo.isin(OPT_OUT_VALUES)
    c["opt_out_status_clean"] = oo.where(oo.isin(OPT_OUT_VALUES), "INVALID")
    st = c["customer_status"].map(up)
    c["customer_status_clean"] = st.where(st.isin(CUSTOMER_STATUS_VALUES), "INVALID")
    return c
