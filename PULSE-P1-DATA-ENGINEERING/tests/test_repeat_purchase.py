import json
from datetime import date

from analytics_fixtures import customers, ledger
from pulse_p1.analytics.repeat_purchase import compare, measure_window, repeat_purchase_for_merchant
from pulse_p1.analytics.time_windows import Window, trailing_window

HS = date(2026, 6, 1)
AD = date(2026, 11, 27)


def _measure(led, w, min_den=1, eligible=frozenset()):
    q = led[led.is_qualifying]
    return measure_window(q, w, "MERCHANT_001", HS, AD, set(eligible), set(), q.groupby("customer_id").purchase_date.min(),
                          min_den, "r1", "0" * 64)


def test_numerator_denominator_rate():
    # base window B = 11-03..11-16? -> for W=last 14d: W=11-14..11-27, B=10-31..11-13
    w = trailing_window(AD, 14)
    led = ledger([("C1", "2026-11-01", 100), ("C1", "2026-11-20", 100),   # base + returns  -> numerator
                  ("C2", "2026-11-05", 100),                            # base, no return
                  ("C3", "2026-11-10", 100, 0, 100), ("C3", "2026-11-22", 100),  # base purchase reversed -> not in base
                  ("C4", "2026-11-25", 100), ("C4", "2026-11-26", 100)])  # new in W only
    rec, ev = _measure(led, w, eligible={"C1"})
    assert (rec["denominator"], rec["numerator"]) == (2, 1)
    assert rec["rate"] == 0.5 and rec["status"] == "OK" and rec["non_repeat_count"] == 1
    assert rec["active_customers_in_window"] == 3 and rec["multi_purchase_customers_in_window"] == 1
    assert rec["campaign_eligible_in_denominator"] == 1
    assert ev[ev.in_denominator].customer_id.tolist() == ["C1", "C2"] and ev[ev.in_numerator].customer_id.tolist() == ["C1"]


def test_refund_only_partially_keeps_qualifying():
    w = trailing_window(AD, 14)
    led = ledger([("C1", "2026-11-01", 100, 50), ("C1", "2026-11-20", 100, 100)])   # window purchase fully refunded
    rec, _ = _measure(led, w)
    assert (rec["denominator"], rec["numerator"]) == (1, 0)


def test_insufficient_sample_is_null_not_zero():
    w = trailing_window(AD, 14)
    rec, _ = _measure(ledger([("C1", "2026-11-01", 100)]), w, min_den=30)
    assert rec["status"] == "INSUFFICIENT_DATA" and rec["rate"] is None and rec["denominator"] == 1


def test_incomplete_window_flagged():
    w = Window("early", date(2026, 6, 10), date(2026, 6, 30))  # base would start before history
    rec, _ = _measure(ledger([("C1", "2026-06-12", 100)]), w)
    assert rec["status"] == "INCOMPLETE_WINDOW" and rec["rate"] is None and not rec["is_complete"]


def test_time_window_comparison():
    prev = {"status": "OK", "rate": 0.60, "days": 28}
    cur = {"status": "OK", "rate": 0.51, "days": 28}
    c = compare(prev, cur)
    assert c["absolute_change_pp"] == -9.0 and c["relative_change_pct"] == -15.0 and c["comparison_status"] == "COMPARABLE"
    c2 = compare({**prev, "status": "INCOMPLETE_WINDOW", "rate": None}, cur)
    assert c2["absolute_change_pp"] is None and c2["comparison_status"] == "NOT_COMPARABLE"


def test_full_merchant_windows(analytics_cfg):
    led = ledger([(f"C{i}", "2026-10-05", 100) for i in range(40)] + [(f"C{i}", "2026-11-10", 100) for i in range(20)])
    rp, ev = repeat_purchase_for_merchant(led, customers([f"C{i}" for i in range(40)]), "MERCHANT_001", AD, HS, 180,
                                          analytics_cfg, set(), "r1", "0" * 64)
    by = {c["window_days"]: c for c in rp["comparisons"]}
    assert by[28]["current"]["denominator"] == 40 and by[28]["current"]["numerator"] == 20
    assert by[28]["current"]["rate"] == 0.5
    assert by[90]["previous"]["status"] == "INCOMPLETE_WINDOW"          # needs 270 days of history
    assert len(rp["monthly_trend"]) == 6 and rp["monthly_trend"][0]["status"] == "INCOMPLETE_WINDOW"
    window_ids = {c[s]["evidence_id"] for c in rp["comparisons"] for s in ("previous", "current")}
    window_ids |= {w["evidence_id"] for w in rp["monthly_trend"]}
    # 4 comparisons x 2 + 6 periods = 14, but current/previous 30d windows equal periods P06/P05 -> same id
    assert set(ev.evidence_id) <= window_ids and len(window_ids) == 12


def test_pipeline_windows_have_denominators(pipeline):
    rp = json.loads((pipeline.evidence_dir / "repeat_purchase_metrics.json").read_text())["merchants"]
    for mid, m in rp.items():
        for c in m["comparisons"]:
            for side in ("previous", "current"):
                w = c[side]
                assert "denominator" in w and "numerator" in w and w["evidence_id"].startswith("EVD_")
                if w["status"] != "OK":
                    assert w["rate"] is None
        assert m["primary"]["current"]["denominator"] >= 500, mid
