"""Campaign-contact eligibility (P1 supplies it; it does NOT approve campaigns).

A customer is ELIGIBLE only if every check passes. Each failed check adds a reason
code, so every exclusion is independently traceable:

  EXCL_DQ_CUSTOMER_RECORD   customer record failed validation (conflicting duplicate, invalid consent/opt-out/status)
  EXCL_OPTED_OUT            opt_out_status = OPTED_OUT (opt-out always wins)
  EXCL_CONSENT_DENIED       consent_status = DENIED
  EXCL_CONSENT_UNKNOWN      consent_status = UNKNOWN (missing consent is never treated as consent)
  EXCL_CUSTOMER_DEACTIVATED customer_status != ACTIVE
"""
from __future__ import annotations

import pandas as pd

ELIGIBILITY_RULE_VERSION = "p1.eligibility.1.0.0"

REASONS = {
    "EXCL_DQ_CUSTOMER_RECORD": "Customer record failed data-quality validation.",
    "EXCL_OPTED_OUT": "Customer opted out of marketing contact.",
    "EXCL_CONSENT_DENIED": "Customer denied marketing consent.",
    "EXCL_CONSENT_UNKNOWN": "Consent state unknown/missing — not treated as consent.",
    "EXCL_CUSTOMER_DEACTIVATED": "Customer account not active.",
    "ELIG_OK": "All eligibility checks passed.",
}


def compute_eligibility(customers: pd.DataFrame) -> pd.DataFrame:
    c = customers
    checks = {
        "EXCL_DQ_CUSTOMER_RECORD": c["customer_dq_flag"] == "ERROR",
        "EXCL_OPTED_OUT": c["opt_out_status"] == "OPTED_OUT",
        "EXCL_CONSENT_DENIED": c["consent_status"] == "DENIED",
        "EXCL_CONSENT_UNKNOWN": c["consent_status"] == "UNKNOWN",
        "EXCL_CUSTOMER_DEACTIVATED": c["customer_status"] != "ACTIVE",
    }
    reasons = pd.Series("", index=c.index, dtype=object)
    for code, mask in checks.items():
        reasons = reasons + mask.astype(bool).map({True: code + ";", False: ""}).astype(object)
    reasons = reasons.str.rstrip(";")
    eligible = reasons == ""
    out = pd.DataFrame({
        "customer_id": c["customer_id"],
        "merchant_id": c["merchant_id"],
        "eligibility_status": eligible.map({True: "ELIGIBLE", False: "INELIGIBLE"}),
        "eligibility_reason_codes": reasons.where(~eligible, "ELIG_OK"),
        "eligibility_rule_version": ELIGIBILITY_RULE_VERSION,
    })
    for code, mask in checks.items():
        out[code.lower()] = mask.to_numpy()
    return out
