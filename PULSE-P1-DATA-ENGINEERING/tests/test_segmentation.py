import json
from datetime import date

import pandas as pd

from pulse_p1.segmentation.eligibility import compute_eligibility
from pulse_p1.segmentation.segment_customers import assign_segments, segment_summaries


def _features():
    return pd.DataFrame({
        "customer_id": ["R", "O1", "O2", "L", "N"], "merchant_id": "MERCHANT_001",
        "recency_days": pd.array([5, 10, 40, 60, None], dtype="Int64"),
        "frequency_90d": [6, 2, 1, 3, 0],
    })


def test_segment_assignment(analytics_cfg):
    s = assign_segments(_features(), analytics_cfg["segments"]).set_index("customer_id")
    assert s.loc["R", "segment_key"] == "REGULAR"
    assert s.loc["O1", "segment_key"] == "OCCASIONAL" and s.loc["O2", "segment_key"] == "OCCASIONAL"
    assert s.loc["L", "segment_key"] == "LAPSED" and s.loc["N", "segment_key"] == "NO_PURCHASE_HISTORY"
    assert s.loc["R", "segment_id"] == "SEG_MERCHANT_001_REGULAR"


def test_threshold_boundaries(analytics_cfg):
    f = pd.DataFrame({"customer_id": ["a", "b", "c"], "merchant_id": "M",
                      "recency_days": pd.array([30, 31, 45], dtype="Int64"), "frequency_90d": [4, 4, 9]})
    s = assign_segments(f, analytics_cfg["segments"]).set_index("customer_id").segment_key
    assert (s["a"], s["b"], s["c"]) == ("REGULAR", "OCCASIONAL", "LAPSED")


def test_rule_reproducibility_and_override(analytics_cfg):
    a = assign_segments(_features(), analytics_cfg["segments"])
    b = assign_segments(_features(), analytics_cfg["segments"])
    pd.testing.assert_frame_equal(a, b)
    cfg = {**analytics_cfg["segments"], "per_merchant_overrides": {"MERCHANT_001": {"lapsed": {"min_recency_days": 35}}}}
    s = assign_segments(_features(), cfg).set_index("customer_id")
    assert s.loc["O2", "segment_key"] == "LAPSED"


def test_segment_counts_and_exclusions(analytics_cfg):
    f = _features()
    c = pd.DataFrame({"customer_id": f.customer_id, "merchant_id": "MERCHANT_001",
                      "consent_status": ["GRANTED", "UNKNOWN", "GRANTED", "GRANTED", "DENIED"],
                      "opt_out_status": ["OPTED_OUT", "NOT_OPTED_OUT", "NOT_OPTED_OUT", "NOT_OPTED_OUT", "NOT_OPTED_OUT"],
                      "customer_status": "ACTIVE", "customer_dq_flag": "OK"})
    seg = assign_segments(f, analytics_cfg["segments"])
    sums = {x["segment_name"]: x for x in segment_summaries(seg, compute_eligibility(c), analytics_cfg["segments"],
                                                           date(2026, 11, 27))}
    assert sum(x["customer_count"] for x in sums.values()) == 5
    reg = sums["Regular customers"]
    assert reg["customer_count"] == 1 and reg["eligible_count"] == 0 and reg["exclusion_breakdown"] == {"EXCL_OPTED_OUT": 1}
    occ = sums["Occasional customers"]
    assert occ["eligible_count"] == 1 and occ["exclusion_breakdown"] == {"EXCL_CONSENT_UNKNOWN": 1}


def test_pipeline_segments(pipeline):
    seg = pd.read_parquet(pipeline.segments_dir / "customer_segments.parquet")
    sums = json.loads((pipeline.segments_dir / "segment_summaries.json").read_text())["segments"]
    for mid, g in seg.groupby("merchant_id"):
        assert {"REGULAR", "OCCASIONAL", "LAPSED"} <= set(g.segment_key)
        s = [x for x in sums if x["merchant_id"] == mid]
        assert sum(x["customer_count"] for x in s) == len(g) == 1400
        for x in s:
            assert x["eligible_count"] + x["excluded_count"] == x["customer_count"]
