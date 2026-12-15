import pandas as pd

from pulse_p1.segmentation.eligibility import compute_eligibility


def _c(**kw):
    base = {"customer_id": "C1", "merchant_id": "M", "consent_status": "GRANTED", "opt_out_status": "NOT_OPTED_OUT",
            "customer_status": "ACTIVE", "customer_dq_flag": "OK"}
    base.update(kw)
    return base


def test_reason_codes():
    rows = [_c(), _c(customer_id="C2", opt_out_status="OPTED_OUT"), _c(customer_id="C3", consent_status="UNKNOWN"),
            _c(customer_id="C4", consent_status="DENIED"), _c(customer_id="C5", customer_status="DEACTIVATED"),
            _c(customer_id="C6", customer_dq_flag="ERROR"),
            _c(customer_id="C7", consent_status="UNKNOWN", opt_out_status="OPTED_OUT")]
    e = compute_eligibility(pd.DataFrame(rows)).set_index("customer_id")
    assert e.loc["C1", "eligibility_status"] == "ELIGIBLE" and e.loc["C1", "eligibility_reason_codes"] == "ELIG_OK"
    assert e.loc["C2", "eligibility_reason_codes"] == "EXCL_OPTED_OUT"
    assert e.loc["C3", "eligibility_reason_codes"] == "EXCL_CONSENT_UNKNOWN"
    assert e.loc["C4", "eligibility_reason_codes"] == "EXCL_CONSENT_DENIED"
    assert e.loc["C5", "eligibility_reason_codes"] == "EXCL_CUSTOMER_DEACTIVATED"
    assert e.loc["C6", "eligibility_reason_codes"] == "EXCL_DQ_CUSTOMER_RECORD"
    assert e.loc["C7", "eligibility_reason_codes"] == "EXCL_OPTED_OUT;EXCL_CONSENT_UNKNOWN"
    assert (e.drop(index="C1").eligibility_status == "INELIGIBLE").all()


def test_pipeline_eligibility(pipeline):
    e = pd.read_parquet(pipeline.segments_dir / "customer_eligibility.parquet")
    c = pd.read_parquet(pipeline.processed_dir / "customers_clean.parquet")
    j = e.merge(c, on=["customer_id", "merchant_id"])
    assert not ((j.opt_out_status == "OPTED_OUT") & (j.eligibility_status == "ELIGIBLE")).any()
    assert not ((j.consent_status == "UNKNOWN") & (j.eligibility_status == "ELIGIBLE")).any()
    assert not ((j.customer_dq_flag == "ERROR") & (j.eligibility_status == "ELIGIBLE")).any()
    assert (j.eligibility_reason_codes != "").all()
    assert (j.eligibility_status == "INELIGIBLE").sum() > 0
