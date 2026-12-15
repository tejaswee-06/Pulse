"""Refund validation and application.

Financial treatment
-------------------
* A refund is money returned to the customer for an earlier successful purchase.
  It is never a purchase and never increases purchase counts.
* A valid refund is attributed to its original purchase (purchase-date basis):
  ``net_paise = gross_paise - refunded_paise - reversed_paise``.
* Partial refunds keep the purchase "qualifying" while ``net_paise > 0``;
  a purchase refunded to zero is no longer a qualifying purchase.
"""
from __future__ import annotations

import pandas as pd


def originals_index(t: pd.DataFrame, base_ok: pd.Series) -> pd.DataFrame:
    """One row per transaction_id that could be an original purchase (first non-duplicate copy)."""
    cand = t[~t["is_duplicate_copy"]].drop_duplicates("transaction_id", keep="first")
    o = cand[["transaction_id", "merchant_id", "customer_id", "transaction_ts", "amount_int",
              "transaction_type_clean", "transaction_status_clean"]].copy()
    o["qualifying_original"] = (base_ok[cand.index] & (o["transaction_type_clean"] == "PURCHASE")
                                & (o["transaction_status_clean"] == "SUCCESS"))
    return o.set_index("transaction_id")


def validate_refunds(t: pd.DataFrame, base_ok: pd.Series, orig: pd.DataFrame) -> dict[str, pd.Series]:
    flags = {k: pd.Series(False, index=t.index) for k in ("TXN-RF-001", "TXN-RF-002", "TXN-RF-003", "TXN-RF-004")}
    is_ref = base_ok & (t["transaction_type_clean"] == "REFUND")
    r = t[is_ref]
    ref = r["refund_reference"]
    exists = ref.notna() & ref.isin(orig.index)
    flags["TXN-RF-001"].loc[r.index] = ~exists
    o = orig.reindex(ref.where(exists))
    o.index = r.index
    bad_orig = exists & (~o["qualifying_original"].fillna(False).astype(bool)
                         | (o["merchant_id"] != r["merchant_id"]) | (o["customer_id"] != r["customer_id"]))
    flags["TXN-RF-002"].loc[r.index] = bad_orig
    before = exists & ~bad_orig & (r["transaction_ts"] < o["transaction_ts"])
    flags["TXN-RF-003"].loc[r.index] = before
    ok = exists & ~bad_orig & ~before
    rr = r[ok].assign(_orig_amt=o.loc[ok[ok].index, "amount_int"])
    rr = rr.sort_values(["refund_reference", "transaction_ts", "raw_row_number"], kind="stable")
    cum = rr.groupby("refund_reference")["amount_int"].cumsum()
    flags["TXN-RF-004"].loc[rr.index] = (cum > rr["_orig_amt"]).to_numpy()
    return flags


def refunds_by_purchase(valid: pd.DataFrame) -> pd.DataFrame:
    r = valid[valid["transaction_type_clean"] == "REFUND"]
    g = r.groupby("refund_reference")
    return pd.DataFrame({
        "refunded_paise": g["amount_int"].sum().astype("int64"),
        "refund_count": g.size().astype("int64"),
        "refund_ids": g["transaction_id"].agg(lambda s: ";".join(sorted(s))),
    })
