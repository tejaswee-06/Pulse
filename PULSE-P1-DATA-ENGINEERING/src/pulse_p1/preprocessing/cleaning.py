"""Build cleaned, typed and traceable processed tables from a ValidationResult.

Cleaning rules (documented in docs/data_quality_rules.md):
  C1  Raw files are never modified; processed tables are new files.
  C2  Every processed row keeps ``raw_row_number`` + ``source_file``.
  C3  Exact duplicate copies are excluded (first copy kept); conflicting duplicates are all quarantined.
  C4  Records with any ERROR rule are quarantined with ``exclusion_reason`` (never silently dropped).
  C5  Timestamps are converted to merchant-local tz-aware values; naive values are read as merchant-local.
  C6  Status spellings are normalised to canonical values.
  C7  Amounts are integer paise; currency upper-cased.
  C8  Failed payments stay as FAILED attempts and are never purchases.
  C9  Valid refunds/reversals are attributed to their original purchase (purchase-date basis).
  C10 Late-arriving records are kept and counted in their event-time window.
"""
from __future__ import annotations

import pandas as pd

from ..preprocessing.refunds import refunds_by_purchase
from ..preprocessing.reversals import reversals_by_purchase
from ..preprocessing.timestamp_normalization import local_date
from ..validation.data_quality import ValidationResult

CLEAN_TXN_COLUMNS = ["transaction_id", "merchant_id", "customer_id", "transaction_timestamp", "transaction_date",
                     "ingestion_timestamp", "amount_paise", "currency", "transaction_status", "payment_status",
                     "transaction_type", "payment_method", "refund_reference", "reversal_reference", "source_event_id",
                     "is_late_arrival", "ingestion_lag_seconds", "dq_status", "dq_warning_rules", "dq_info_rules",
                     "raw_row_number", "source_file", "is_synthetic"]


def clean_transactions(t: pd.DataFrame) -> pd.DataFrame:
    v = t[t["dq_status"] != "EXCLUDED"].copy()
    out = pd.DataFrame({
        "transaction_id": v["transaction_id"],
        "merchant_id": v["merchant_id"],
        "customer_id": v["customer_id"],
        "transaction_timestamp": v["transaction_ts"],
        "transaction_date": local_date(v["transaction_ts"]).dt.date,
        "ingestion_timestamp": v["ingestion_ts"],
        "amount_paise": v["amount_int"].astype("int64"),
        "currency": v["currency_clean"],
        "transaction_status": v["transaction_status_clean"],
        "payment_status": v["payment_status_clean"],
        "transaction_type": v["transaction_type_clean"],
        "payment_method": v["payment_method"],
        "refund_reference": v["refund_reference"],
        "reversal_reference": v["reversal_reference"],
        "source_event_id": v["source_event_id"],
        "is_late_arrival": v["is_late_arrival"].astype(bool),
        "ingestion_lag_seconds": v["ingestion_lag_seconds"],
        "dq_status": v["dq_status"],
        "dq_warning_rules": v["dq_warning_rules"],
        "dq_info_rules": v["dq_info_rules"],
        "raw_row_number": v["raw_row_number"].astype("int64"),
        "source_file": v["source_file"],
        "is_synthetic": True,
    })
    return out.sort_values(["merchant_id", "transaction_timestamp", "transaction_id"], kind="stable").reset_index(drop=True)


def quarantine_transactions(t: pd.DataFrame) -> pd.DataFrame:
    q = t[t["dq_status"] == "EXCLUDED"]
    raw_cols = ["raw_row_number", "source_file", "transaction_id", "merchant_id", "customer_id", "transaction_timestamp",
                "ingestion_timestamp", "amount_paise", "currency", "transaction_status", "payment_status",
                "transaction_type", "payment_method", "refund_reference", "reversal_reference", "source_event_id"]
    return q[raw_cols + ["dq_error_rules", "dq_warning_rules", "exclusion_reason"]].reset_index(drop=True)


def build_purchase_ledger(clean: pd.DataFrame) -> pd.DataFrame:
    """One row per valid successful purchase with refund/reversal attribution."""
    p = clean[(clean["transaction_type"] == "PURCHASE") & (clean["transaction_status"] == "SUCCESS")].copy()
    rf = refunds_by_purchase(clean.rename(columns={"transaction_type": "transaction_type_clean",
                                                   "amount_paise": "amount_int"}))
    rv = reversals_by_purchase(clean.rename(columns={"transaction_type": "transaction_type_clean",
                                                     "amount_paise": "amount_int"}))
    led = pd.DataFrame({
        "transaction_id": p["transaction_id"],
        "merchant_id": p["merchant_id"],
        "customer_id": p["customer_id"],
        "purchase_timestamp": p["transaction_timestamp"],
        "purchase_date": p["transaction_date"],
        "gross_paise": p["amount_paise"].astype("int64"),
    })
    led = led.join(rf, on="transaction_id").join(rv, on="transaction_id")
    led["refunded_paise"] = led["refunded_paise"].fillna(0).astype("int64")
    led["refund_count"] = led["refund_count"].fillna(0).astype("int64")
    led["reversed_paise"] = led["reversed_paise"].fillna(0).astype("int64")
    led["is_reversed"] = led["reversed_paise"] > 0
    led["net_paise"] = (led["gross_paise"] - led["refunded_paise"] - led["reversed_paise"]).astype("int64")
    led["is_fully_refunded"] = (led["refunded_paise"] >= led["gross_paise"]) & ~led["is_reversed"]
    led["is_qualifying"] = (~led["is_reversed"]) & (led["net_paise"] > 0)
    led["refund_ids"] = led["refund_ids"].astype(object).where(led["refund_ids"].notna(), None)
    led["reversal_id"] = led["reversal_id"].astype(object).where(led["reversal_id"].notna(), None)
    return led.sort_values(["merchant_id", "purchase_timestamp", "transaction_id"], kind="stable").reset_index(drop=True)


def clean_customers(c: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    kept = c[c["is_kept_record"]]
    out = pd.DataFrame({
        "customer_id": kept["customer_id"],
        "merchant_id": kept["merchant_id"],
        "customer_created_at": kept["created_ts"],
        "first_purchase_at_source": kept["first_purchase_at"],
        "consent_status": kept["consent_status_clean"],
        "opt_out_status": kept["opt_out_status_clean"],
        "customer_status": kept["customer_status_clean"],
        "acquisition_channel": kept["acquisition_channel"],
        "customer_dq_flag": kept["customer_dq_flag"],
        "dq_error_rules": kept["dq_error_rules"],
        "dq_warning_rules": kept["dq_warning_rules"],
        "raw_row_number": kept["raw_row_number"].astype("int64"),
        "is_synthetic": True,
    }).sort_values("customer_id", kind="stable").reset_index(drop=True)
    q = c[~c["is_kept_record"]][["raw_row_number", "customer_id", "merchant_id", "consent_status", "opt_out_status",
                                  "customer_status", "dq_error_rules", "dq_warning_rules"]].reset_index(drop=True)
    return out, q


def clean_consent_events(e: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    ok = e[e["dq_status"] != "EXCLUDED"]
    out = ok[["event_id", "merchant_id", "customer_id", "event_type", "event_ts", "source", "raw_row_number"]] \
        .rename(columns={"event_ts": "event_timestamp"}).reset_index(drop=True)
    q = e[e["dq_status"] == "EXCLUDED"][["raw_row_number", "event_id", "merchant_id", "customer_id", "event_type",
                                         "event_timestamp", "dq_error_rules"]].reset_index(drop=True)
    return out, q


def build_processed(vr: ValidationResult) -> dict[str, pd.DataFrame]:
    clean = clean_transactions(vr.transactions)
    cust, cust_q = clean_customers(vr.customers)
    ev, ev_q = clean_consent_events(vr.consent_events)
    return {
        "transactions_clean": clean,
        "quarantine_transactions": quarantine_transactions(vr.transactions),
        "purchase_ledger": build_purchase_ledger(clean),
        "customers_clean": cust,
        "quarantine_customers": cust_q,
        "consent_events_clean": ev,
        "quarantine_consent_events": ev_q,
        "merchants_clean": vr.merchants.drop(columns=["source_file"]),
    }
