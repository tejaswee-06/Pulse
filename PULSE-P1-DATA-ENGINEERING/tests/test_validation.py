import pandas as pd
import pytest

from conftest import AS_OF, cust, txn
from pulse_p1.validation.data_quality import run_validation


def _run(make_tables, analytics_cfg, txns, customers=None, events=None):
    return run_validation(make_tables(txns, customers, events), analytics_cfg, AS_OF)


def _rules(vr, tid):
    r = vr.transactions[vr.transactions.transaction_id == f"TXN_{tid:08d}"]
    return set(";".join(r.dq_error_rules.tolist() + r.dq_warning_rules.tolist() + r.dq_info_rules.tolist()).split(";")) - {""}


def test_duplicate_detection(make_tables, analytics_cfg):
    a = txn(1)
    vr = _run(make_tables, analytics_cfg, [a, dict(a), txn(2), {**txn(2), "amount_paise": "999"}])
    t = vr.transactions
    assert t.loc[0, "dq_status"] != "EXCLUDED" and t.loc[1, "dq_status"] == "EXCLUDED"
    assert "TXN-ID-001" in t.loc[1, "dq_warning_rules"]
    assert (t.loc[2:3, "dq_error_rules"].str.contains("TXN-ID-002")).all()   # conflicting copies both quarantined


@pytest.mark.parametrize("ts,rule", [(None, "TXN-TS-001"), ("not-a-date", "TXN-TS-002"),
                                     ("2026-13-41T25:61:00+05:30", "TXN-TS-002"),
                                     ("2026-12-25T10:00:00+05:30", "TXN-TS-003")])
def test_invalid_timestamps(make_tables, analytics_cfg, ts, rule):
    vr = _run(make_tables, analytics_cfg, [txn(1, ts=ts, ing="2026-06-10T10:00:00+05:30")])
    assert rule in _rules(vr, 1) and vr.transactions.loc[0, "dq_status"] == "EXCLUDED"


def test_timezone_normalisation(make_tables, analytics_cfg):
    vr = _run(make_tables, analytics_cfg, [txn(1, ts="2026-06-10T04:30:00Z"), txn(2, ts="2026-06-10T10:00:00")])
    t = vr.transactions
    assert "TXN-TS-004" in _rules(vr, 1) and "TXN-TS-005" in _rules(vr, 2)
    assert (t.dq_status == "VALID_WITH_WARNING").all()
    assert t.loc[0, "transaction_ts"] == t.loc[1, "transaction_ts"] == pd.Timestamp("2026-06-10T10:00:00+05:30")


def test_ingestion_chronology_and_late(make_tables, analytics_cfg):
    vr = _run(make_tables, analytics_cfg, [txn(1, ing="2026-06-10T08:00:00+05:30"),
                                           txn(2, ing="2026-06-13T10:00:00+05:30")])
    assert "TXN-TS-007" in _rules(vr, 1)
    assert "TXN-TS-008" in _rules(vr, 2) and vr.transactions.loc[1, "dq_status"] == "VALID"


@pytest.mark.parametrize("amount,rule", [(None, "TXN-AMT-001"), ("12.50", "TXN-AMT-001"), ("abc", "TXN-AMT-001"),
                                         ("-500", "TXN-AMT-002"), ("0", "TXN-AMT-003")])
def test_invalid_amounts(make_tables, analytics_cfg, amount, rule):
    vr = _run(make_tables, analytics_cfg, [txn(1, amount=amount)])
    assert rule in _rules(vr, 1) and vr.transactions.loc[0, "dq_status"] == "EXCLUDED"


def test_missing_fields_and_references(make_tables, analytics_cfg):
    vr = _run(make_tables, analytics_cfg, [txn(1, merchant=None), txn(2, merchant="MERCHANT_999"),
                                           txn(3, cust="CUSTOMER_999999"), txn(4, currency="USD"),
                                           txn(5, transaction_status="PENDING_REVIEW"),
                                           txn(6, transaction_type="GIFT")])
    assert "TXN-REF-001" in _rules(vr, 1) and "TXN-REF-002" in _rules(vr, 2)
    assert "TXN-REF-003" in _rules(vr, 3) and "TXN-CUR-001" in _rules(vr, 4)
    assert "TXN-ST-001" in _rules(vr, 5) and "TXN-ST-004" in _rules(vr, 6)
    assert (vr.transactions.dq_status == "EXCLUDED").all()


def test_merchant_separation(make_tables, analytics_cfg):
    vr = _run(make_tables, analytics_cfg, [txn(1, cust="CUSTOMER_200001", merchant="MERCHANT_001")])
    assert "TXN-REF-004" in _rules(vr, 1) and vr.transactions.loc[0, "dq_status"] == "EXCLUDED"


def test_failed_payment_and_status_normalisation(make_tables, analytics_cfg):
    vr = _run(make_tables, analytics_cfg, [txn(1, status="FAILED"), txn(2, status="success"),
                                           txn(3, status="SUCCESS", pstatus="FAILED")])
    assert "TXN-PAY-001" in _rules(vr, 1) and vr.transactions.loc[0, "dq_status"] == "VALID"
    assert "TXN-ST-002" in _rules(vr, 2) and vr.transactions.loc[1, "transaction_status_clean"] == "SUCCESS"
    assert "TXN-ST-003" in _rules(vr, 3)


def test_refund_rules(make_tables, analytics_cfg):
    rows = [txn(1, amount="10000"),
            txn(2, ttype="REFUND", status="REFUNDED", amount="4000", ref="TXN_00000001", ts="2026-06-11T10:00:00+05:30"),
            txn(3, ttype="REFUND", status="REFUNDED", amount="7000", ref="TXN_00000001", ts="2026-06-12T10:00:00+05:30"),
            txn(4, ttype="REFUND", status="REFUNDED", amount="100", ref="TXN_00009999", ts="2026-06-12T10:00:00+05:30"),
            txn(5, ttype="REFUND", status="REFUNDED", amount="100", ref="TXN_00000001", ts="2026-06-09T10:00:00+05:30"),
            txn(6, status="FAILED"),
            txn(7, ttype="REFUND", status="REFUNDED", amount="100", ref="TXN_00000006", ts="2026-06-12T10:00:00+05:30"),
            txn(8, ttype="REFUND", status="REFUNDED", amount="100", ref=None, ts="2026-06-12T10:00:00+05:30")]
    vr = _run(make_tables, analytics_cfg, rows)
    assert vr.transactions.loc[1, "dq_status"] == "VALID"
    assert "TXN-RF-004" in _rules(vr, 3)            # cumulative 11000 > 10000
    assert "TXN-RF-001" in _rules(vr, 4) and "TXN-RF-001" in _rules(vr, 8)
    assert "TXN-RF-003" in _rules(vr, 5)
    assert "TXN-RF-002" in _rules(vr, 7)            # refund of a failed payment


def test_reversal_rules(make_tables, analytics_cfg):
    rows = [txn(1, amount="10000"),
            txn(2, ttype="REVERSAL", status="REVERSED", amount="10000", ref="TXN_00000001", ts="2026-06-10T12:00:00+05:30"),
            txn(3, ttype="REVERSAL", status="REVERSED", amount="10000", ref="TXN_00000001", ts="2026-06-10T13:00:00+05:30"),
            txn(4, amount="5000", ts="2026-06-15T10:00:00+05:30"),
            txn(5, ttype="REVERSAL", status="REVERSED", amount="4000", ref="TXN_00000004", ts="2026-06-15T12:00:00+05:30"),
            txn(6, ttype="REVERSAL", status="REVERSED", amount="5000", ref="TXN_00000004", ts="2026-06-14T12:00:00+05:30")]
    vr = _run(make_tables, analytics_cfg, rows)
    assert vr.transactions.loc[1, "dq_status"] == "VALID"
    assert "TXN-RV-003" in _rules(vr, 3) and "TXN-RV-003" in _rules(vr, 5)   # duplicate reversal / amount mismatch
    assert "TXN-RV-002" in _rules(vr, 6)


def test_consent_handling(make_tables, analytics_cfg):
    customers = [cust("CUSTOMER_100001", consent=None), cust("CUSTOMER_100002", consent="MAYBE"),
                 cust("CUSTOMER_100003", opt="SOMETIMES"), cust("CUSTOMER_100004"),
                 cust("CUSTOMER_100005"), {**cust("CUSTOMER_100005"), "consent_status": "DENIED"}]
    events = [{"event_id": "EVT_00000001", "merchant_id": "MERCHANT_001", "customer_id": "CUSTOMER_100004",
               "event_type": "OPT_OUT", "event_timestamp": "2026-07-01T10:00:00+05:30",
               "ingestion_timestamp": "2026-07-01T10:01:00+05:30", "source": "MERCHANT_APP", "is_synthetic": "True"}]
    vr = _run(make_tables, analytics_cfg, [txn(1)], customers, events)
    c = vr.customers.set_index("raw_row_number")
    assert c.loc[1, "consent_status_clean"] == "UNKNOWN" and "CUS-CON-001" in c.loc[1, "dq_warning_rules"]
    assert "CUS-CON-002" in c.loc[2, "dq_error_rules"] and "CUS-CON-003" in c.loc[3, "dq_error_rules"]
    assert c.loc[4, "opt_out_status_clean"] == "OPTED_OUT" and "CUS-CON-004" in c.loc[4, "dq_warning_rules"]
    assert "CUS-ID-002" in c.loc[5, "dq_error_rules"] and c.loc[5, "is_kept_record"] and not c.loc[6, "is_kept_record"]


def test_every_injected_fault_detected(pipeline):
    expected = {
        "duplicate_exact": "TXN-ID-001", "duplicate_conflict": "TXN-ID-002", "missing_timestamp": "TXN-TS-001",
        "invalid_timestamp": "TXN-TS-002", "future_timestamp": "TXN-TS-003", "utc_offset_timestamp": "TXN-TS-004",
        "naive_timestamp": "TXN-TS-005", "ingestion_before_transaction": "TXN-TS-007",
        "negative_amount": "TXN-AMT-002", "zero_amount": "TXN-AMT-003", "non_integer_amount": "TXN-AMT-001",
        "unsupported_currency": "TXN-CUR-001", "invalid_status": "TXN-ST-001", "status_conflict": "TXN-ST-003",
        "missing_merchant_id": "TXN-REF-001", "unknown_merchant_id": "TXN-REF-002",
        "unknown_customer_id": "TXN-REF-003", "cross_merchant_customer": "TXN-REF-004",
        "orphan_refund": "TXN-RF-001", "refund_exceeds_original": "TXN-RF-004",
        "refund_before_original": "TXN-RF-003", "customer_duplicate_conflict": "CUS-ID-002",
        "customer_invalid_consent": "CUS-CON-002", "customer_invalid_opt_out": "CUS-CON-003",
    }
    faults = pd.read_csv(pipeline.truth_dir / "injected_faults.csv")
    issues = pd.read_csv(pipeline.reports_dir / "dq_issues.csv")
    found = set(zip(issues.rule_id, issues.record_id))
    missed = [(f.fault_type, f.record_id) for f in faults.itertuples() if (expected[f.fault_type], f.record_id) not in found]
    assert not missed, missed[:10]
    assert set(faults.fault_type) == set(expected)


def test_quality_report_structure(pipeline):
    import json
    r = json.loads((pipeline.reports_dir / "data_quality_report.json").read_text())
    for k in ("records_processed", "valid_records", "invalid_records", "excluded_records", "warning_issue_count",
              "failed_validation_count"):
        assert k in r["totals"]
    assert set(r["by_merchant"]) == {"MERCHANT_001", "MERCHANT_002", "MERCHANT_003"}
    assert {x["severity"] for x in r["by_rule"]} == {"ERROR", "WARNING", "INFO"}
    assert all(x["dq_status"] in ("PASS", "PASS_WITH_WARNINGS", "FAIL") for x in r["by_merchant"].values())
