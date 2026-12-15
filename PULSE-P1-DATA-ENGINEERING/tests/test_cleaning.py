import pandas as pd

from conftest import AS_OF, txn
from pulse_p1.preprocessing.cleaning import build_processed
from pulse_p1.validation.data_quality import run_validation


def _ledger(make_tables, analytics_cfg, rows):
    out = build_processed(run_validation(make_tables(rows), analytics_cfg, AS_OF))
    return out, out["purchase_ledger"].set_index("transaction_id")


def test_financial_treatment(make_tables, analytics_cfg):
    rows = [txn(1, amount="10000"),                                   # partial refund
            txn(2, ttype="REFUND", status="REFUNDED", amount="3000", ref="TXN_00000001", ts="2026-06-11T10:00:00+05:30"),
            txn(3, amount="5000", ts="2026-06-12T10:00:00+05:30"),    # full refund
            txn(4, ttype="REFUND", status="REFUNDED", amount="5000", ref="TXN_00000003", ts="2026-06-13T10:00:00+05:30"),
            txn(5, amount="8000", ts="2026-06-14T10:00:00+05:30"),    # reversed
            txn(6, ttype="REVERSAL", status="REVERSED", amount="8000", ref="TXN_00000005", ts="2026-06-14T11:00:00+05:30"),
            txn(7, amount="2000", status="FAILED", ts="2026-06-15T10:00:00+05:30")]
    out, led = _ledger(make_tables, analytics_cfg, rows)
    assert list(led.index) == ["TXN_00000001", "TXN_00000003", "TXN_00000005"]   # refunds/failed are not purchases
    assert led.loc["TXN_00000001", "net_paise"] == 7000 and led.loc["TXN_00000001", "is_qualifying"]
    assert led.loc["TXN_00000003", "net_paise"] == 0 and not led.loc["TXN_00000003", "is_qualifying"]
    assert led.loc["TXN_00000005", "is_reversed"] and not led.loc["TXN_00000005", "is_qualifying"]
    assert (led.net_paise == led.gross_paise - led.refunded_paise - led.reversed_paise).all()
    assert led.gross_paise.sum() == 23000 and led.net_paise.sum() == 7000
    assert out["transactions_clean"].amount_paise.dtype == "int64"


def test_excluded_records_are_preserved(make_tables, analytics_cfg):
    out, _ = _ledger(make_tables, analytics_cfg, [txn(1), txn(2, amount="-5"), txn(3, ts=None)])
    q = out["quarantine_transactions"]
    assert set(q.transaction_id) == {"TXN_00000002", "TXN_00000003"}
    assert q.exclusion_reason.notna().all() and q.raw_row_number.tolist() == ["2", "3"] or q.raw_row_number.tolist() == [2, 3]
    assert len(out["transactions_clean"]) == 1


def test_timestamps_tz_aware_merchant_local(pipeline):
    t = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    assert str(t.transaction_timestamp.dt.tz) == "Asia/Kolkata"
    assert set(t.transaction_status) <= {"SUCCESS", "FAILED", "REFUNDED", "REVERSED"}
    assert set(t.currency) == {"INR"}


def test_ledger_consistency_on_full_data(pipeline):
    led = pd.read_parquet(pipeline.processed_dir / "purchase_ledger.parquet")
    clean = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    refunds = clean[clean.transaction_type == "REFUND"].amount_paise.sum()
    reversals = clean[clean.transaction_type == "REVERSAL"].amount_paise.sum()
    assert led.refunded_paise.sum() == refunds and led.reversed_paise.sum() == reversals
    assert (led.refunded_paise <= led.gross_paise).all()
    assert led.transaction_id.is_unique
