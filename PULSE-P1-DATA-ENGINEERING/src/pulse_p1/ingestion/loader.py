"""Raw data loader.

Reads raw files *as strings* (so malformed values survive for validation), never
modifies them, and stamps each row with ``raw_row_number`` and ``source_file``
for raw-to-processed traceability. Supports CSV, JSON (array), JSON Lines and
Parquet.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..utils import get_logger, sha256_file

log = get_logger(__name__)

RAW_TABLES = ("merchants", "customers", "transactions", "consent_events")
SUPPORTED = (".csv", ".parquet", ".jsonl", ".json")


def _find(raw_dir: Path, name: str) -> Path:
    for ext in SUPPORTED:
        p = raw_dir / f"{name}{ext}"
        if p.exists():
            return p
    raise FileNotFoundError(f"Raw table '{name}' not found in {raw_dir} (looked for {SUPPORTED}). "
                            "Run `pulse-p1 generate` first.")


def read_raw_file(path: Path) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".csv":
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[])
    elif ext == ".parquet":
        df = pd.read_parquet(path).astype("string").astype(object)
    elif ext == ".jsonl":
        df = pd.read_json(path, lines=True, dtype=False).astype(object)
    elif ext == ".json":
        df = pd.read_json(path, dtype=False).astype(object)
    else:
        raise ValueError(f"Unsupported raw format: {path}")
    # Uniform representation: every value is a str or None (empty string -> None)
    df = df.map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA
                or (isinstance(v, str) and v.strip() == "") else str(v))
    df.insert(0, "raw_row_number", range(1, len(df) + 1))
    df.insert(1, "source_file", path.name)
    return df


def load_raw(raw_dir: Path) -> tuple[dict[str, pd.DataFrame], dict[str, dict]]:
    tables, manifest = {}, {}
    for name in RAW_TABLES:
        p = _find(raw_dir, name)
        tables[name] = read_raw_file(p)
        manifest[name] = {"path": p.name, "rows": len(tables[name]), "sha256": sha256_file(p)}
        log.info("Loaded raw %s: %d rows from %s", name, len(tables[name]), p.name)
    return tables, manifest
