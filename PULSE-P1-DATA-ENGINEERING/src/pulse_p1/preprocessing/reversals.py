"""Reversal validation and application.

A reversal (e.g. auto-reversal or chargeback) cancels the full amount of a
successful purchase. A reversed purchase stays in *gross* value (money was
captured), its reversal amount is subtracted for *net*, and it is never a
qualifying purchase for frequency / repeat metrics.
"""
from __future__ import annotations

import pandas as pd


def validate_reversals(t: pd.DataFrame, base_ok: pd.Series, orig: pd.DataFrame,
                       refunded_ids: set[str]) -> dict[str, pd.Series]:
    flags = {k: pd.Series(False, index=t.index) for k in ("TXN-RV-001", "TXN-RV-002", "TXN-RV-003")}
    is_rev = base_ok & (t["transaction_type_clean"] == "REVERSAL")
    r = t[is_rev]
    ref = r["reversal_reference"]
    exists = ref.notna() & ref.isin(orig.index)
    o = orig.reindex(ref.where(exists))
    o.index = r.index
    bad = ~exists | ~o["qualifying_original"].fillna(False).astype(bool) \
        | (o["merchant_id"] != r["merchant_id"]) | (o["customer_id"] != r["customer_id"])
    flags["TXN-RV-001"].loc[r.index] = bad
    before = ~bad & (r["transaction_ts"] < o["transaction_ts"])
    flags["TXN-RV-002"].loc[r.index] = before
    ok = ~bad & ~before
    rr = r[ok].sort_values(["reversal_reference", "transaction_ts", "raw_row_number"], kind="stable")
    dup = rr.duplicated("reversal_reference", keep="first")
    amt_mismatch = rr["amount_int"] != o.loc[rr.index, "amount_int"]
    already_refunded = rr["reversal_reference"].isin(refunded_ids)
    flags["TXN-RV-003"].loc[rr.index] = (dup | amt_mismatch | already_refunded).to_numpy()
    return flags


def reversals_by_purchase(valid: pd.DataFrame) -> pd.DataFrame:
    r = valid[valid["transaction_type_clean"] == "REVERSAL"]
    g = r.groupby("reversal_reference")
    return pd.DataFrame({
        "reversed_paise": g["amount_int"].sum().astype("int64"),
        "reversal_id": g["transaction_id"].first(),
    })
