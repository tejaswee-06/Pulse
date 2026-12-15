import json

import pandas as pd


def test_primary_metric_traceable_to_source_records(pipeline):
    ev = pd.read_parquet(pipeline.evidence_dir / "repeat_purchase_evidence.parquet")
    led = pd.read_parquet(pipeline.processed_dir / "purchase_ledger.parquet").set_index("transaction_id")
    for mid in ("MERCHANT_001", "MERCHANT_002", "MERCHANT_003"):
        pack = json.loads((pipeline.exports_dir / "merchant_evidence_pack" / f"merchant_evidence_pack_{mid}.json").read_text())
        h = pack["headline"]
        cur_id = h["evidence_ids"][1]
        rows = ev[ev.evidence_id == cur_id]
        assert rows.in_denominator.sum() == h["current_denominator"]
        assert rows.in_numerator.sum() == h["current_numerator"]
        assert set(rows.merchant_id) == {mid}
        # every referenced purchase exists, is qualifying, belongs to the customer and lies in the window
        w = pack["analysis_period"]["current_window"]
        ids = [t for s in rows.window_purchase_ids for t in s.split(";") if t]
        sub = led.loc[ids]
        assert sub.is_qualifying.all() and set(sub.merchant_id) == {mid}
        dates = pd.to_datetime(sub.purchase_date).dt.date.astype(str)
        assert dates.min() >= w["start"] and dates.max() <= w["end"]
        num = rows[rows.in_numerator]
        assert (num.window_purchase_count > 0).all() and (num.base_purchase_count > 0).all()


def test_evidence_refs_resolve(pipeline):
    pack = json.loads((pipeline.exports_dir / "merchant_evidence_pack" / "merchant_evidence_pack_MERCHANT_001.json").read_text())
    for ref in pack["evidence_refs"]:
        assert (pipeline.data_dir / ref["source_file"]).exists(), ref["source_file"]
        assert len(ref["source_snapshot_sha256"]) == 64
    ids = [r["evidence_id"] for r in pack["evidence_refs"]]
    assert len(ids) == len(set(ids))
    assert set(pack["headline"]["evidence_ids"]) <= set(ids)


def test_net_value_reference_matches_ledger(pipeline):
    led = pd.read_parquet(pipeline.processed_dir / "purchase_ledger.parquet")
    pack = json.loads((pipeline.exports_dir / "merchant_evidence_pack" / "merchant_evidence_pack_MERCHANT_002.json").read_text())
    m = led[led.merchant_id == "MERCHANT_002"]
    tm = pack["transaction_metrics"]
    assert tm["gross_transaction_value_paise"] == m.gross_paise.sum()
    assert tm["net_transaction_value_paise"] == m.net_paise.sum()
    assert tm["refund_value_paise"] == m.refunded_paise.sum()


def test_signal_evidence_matches_masterplan_expectation(pipeline):
    idx = json.loads((pipeline.exports_dir / "merchant_evidence_pack" / "index.json").read_text())["packs"]
    sig = {p["merchant_id"]: p["signal_all_criteria_met"] for p in idx}
    assert sig == {"MERCHANT_001": True, "MERCHANT_002": True, "MERCHANT_003": False}
