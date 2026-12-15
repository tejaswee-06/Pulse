from datetime import date

import pandas as pd

from analytics_fixtures import CALC_TS, customers, ledger
from pulse_p1.analytics.customer_features import compute_customer_features
from pulse_p1.analytics.rfm import compute_rfm

AD = date(2026, 11, 27)


def test_recency_frequency_monetary():
    led = ledger([("C1", "2026-11-20", 1000), ("C1", "2026-11-25", 3000), ("C1", "2026-07-01", 9999),  # 07-01 outside 90d
                  ("C2", "2026-10-01", 500)])
    r = compute_rfm(led, customers(["C1", "C2", "C3"]), AD, 90).set_index("customer_id")
    assert r.loc["C1", "recency_days"] == 2 and r.loc["C2", "recency_days"] == 57
    assert r.loc["C1", "frequency_90d"] == 2 and r.loc["C2", "frequency_90d"] == 1
    assert r.loc["C1", "monetary_net_90d_paise"] == 4000
    assert r.loc["C1", "r_score"] > r.loc["C2", "r_score"]


def test_refund_treatment_in_monetary_and_frequency():
    led = ledger([("C1", "2026-11-20", 1000, 400), ("C1", "2026-11-21", 1000, 1000), ("C1", "2026-11-22", 1000, 0, 1000)])
    r = compute_rfm(led, customers(["C1"]), AD, 90).set_index("customer_id")
    assert r.loc["C1", "frequency_90d"] == 1               # fully refunded + reversed purchases do not count
    assert r.loc["C1", "monetary_gross_90d_paise"] == 3000
    assert r.loc["C1", "monetary_net_90d_paise"] == 600    # 3000 - 1400 refunds - 1000 reversal
    assert r.loc["C1", "recency_days"] == 7                # last QUALIFYING purchase was 11-20


def test_empty_history_is_null_not_zero():
    r = compute_rfm(ledger([("C1", "2026-11-20", 1000)]), customers(["C1", "C2"]), AD, 90).set_index("customer_id")
    assert pd.isna(r.loc["C2", "recency_days"]) and pd.isna(r.loc["C2", "r_score"]) and pd.isna(r.loc["C2", "rfm_code"])
    assert r.loc["C2", "frequency_90d"] == 0


def test_customer_features(analytics_cfg):
    led = ledger([("C1", "2026-11-20", 1000), ("C1", "2026-11-26", 2001), ("C1", "2026-10-10", 3000, 3000),
                  ("C2", "2026-09-01", 500)])
    clean = pd.DataFrame({"transaction_type": ["PURCHASE"], "transaction_status": ["FAILED"], "customer_id": ["C1"],
                          "raw_row_number": [99]})
    issues = pd.DataFrame(columns=["entity", "severity", "raw_row_number"])
    f = compute_customer_features(led, clean, customers(["C1", "C2", "C3"]), issues, AD, analytics_cfg, CALC_TS)
    f = f.set_index("customer_id")
    assert f.loc["C1", "total_successful_txn_count"] == 3 and f.loc["C1", "qualifying_purchase_count"] == 2
    assert f.loc["C1", "repeat_status"] == "REPEAT" and f.loc["C2", "repeat_status"] == "ONE_TIME"
    assert f.loc["C3", "repeat_status"] == "NO_PURCHASE" and pd.isna(f.loc["C3", "avg_transaction_value_paise"])
    assert f.loc["C1", "avg_transaction_value_paise"] == 2000      # round_half_up(6001 / 3)
    assert f.loc["C1", "net_purchase_paise"] == 3001 and f.loc["C1", "refund_paise"] == 3000
    assert f.loc["C1", "failed_payment_count"] == 1
    assert f.loc["C1", "first_purchase_date"] == date(2026, 11, 20)   # refunded 10-10 purchase does not qualify
    assert f.loc["C1", "purchases_current_28d"] == 2 and f.loc["C1", "activity_trend"] == "NEW_ACTIVITY"
    assert f.loc["C3", "activity_trend"] == "INACTIVE"
