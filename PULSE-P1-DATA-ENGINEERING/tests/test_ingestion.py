import json

import pandas as pd

from pulse_p1.ingestion.loader import load_raw, read_raw_file
from pulse_p1.utils import sha256_file


def test_formats_load_identically(pipeline, tmp_path):
    src = pipeline.raw_dir / "consent_events.csv"
    base = read_raw_file(src)
    raw = pd.read_csv(src, dtype=str, keep_default_na=False)
    raw.to_json(tmp_path / "consent_events.json", orient="records")
    raw.to_json(tmp_path / "consent_events.jsonl", orient="records", lines=True)
    raw.to_parquet(tmp_path / "consent_events.parquet", index=False)
    for ext in ("json", "jsonl", "parquet"):
        other = read_raw_file(tmp_path / f"consent_events.{ext}")
        pd.testing.assert_frame_equal(base.drop(columns="source_file"), other.drop(columns="source_file"),
                                      check_dtype=False)


def test_raw_values_preserved_as_strings(pipeline):
    tables, manifest = load_raw(pipeline.raw_dir)
    t = tables["transactions"]
    assert t["raw_row_number"].tolist() == list(range(1, len(t) + 1))
    assert "PENDING_REVIEW" in set(t["transaction_status"].dropna())   # malformed values survive ingestion
    assert manifest["transactions"]["rows"] == len(t)


def test_raw_not_modified_by_pipeline(pipeline):
    meta = json.loads((pipeline.metadata_dir / "generator_metadata.json").read_text())
    for name, info in meta["raw_files"].items():
        assert sha256_file(pipeline.data_dir / info["path"]) == info["sha256"], name


def test_raw_to_processed_traceability(pipeline):
    raw = pd.read_csv(pipeline.raw_dir / "transactions.csv", dtype=str)
    clean = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    q = pd.read_csv(pipeline.processed_dir / "quarantine_transactions.csv", dtype=str)
    # every raw row is either in the clean table or in quarantine — nothing silently dropped
    assert len(clean) + len(q) == len(raw)
    assert set(clean.raw_row_number) | set(q.raw_row_number.astype(int)) == set(range(1, len(raw) + 1))
    row = clean.iloc[100]
    assert raw.iloc[row.raw_row_number - 1].transaction_id == row.transaction_id
