"""Small shared helpers: logging, table IO, hashing, integer money maths."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format=LOG_FORMAT, force=True)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def write_table(df: pd.DataFrame, stem: Path, formats: Iterable[str] = ("parquet", "csv")) -> list[Path]:
    """Write ``df`` to ``stem.<fmt>`` for each format. Returns written paths."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for fmt in formats:
        p = stem.with_suffix(f".{fmt}")
        if fmt == "parquet":
            df.to_parquet(p, index=False)
        elif fmt == "csv":
            df.to_csv(p, index=False)
        else:
            raise ValueError(fmt)
        out.append(p)
    return out


def read_table(stem: Path) -> pd.DataFrame:
    """Read ``stem`` preferring parquet (keeps dtypes), falling back to CSV."""
    pq, csv = stem.with_suffix(".parquet"), stem.with_suffix(".csv")
    if pq.exists():
        return pd.read_parquet(pq)
    if csv.exists():
        return pd.read_csv(csv)
    raise FileNotFoundError(f"No table at {stem}.parquet or {stem}.csv — run the earlier pipeline stage first.")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_dataframe(df: pd.DataFrame) -> str:
    """Order-sensitive content hash of a DataFrame (used for reproducibility checks)."""
    h = hashlib.sha256()
    h.update("|".join(map(str, df.columns)).encode())
    h.update(pd.util.hash_pandas_object(df.astype(str), index=False).values.tobytes())
    return h.hexdigest()


def stable_id(prefix: str, *parts: Any, length: int = 12) -> str:
    raw = "|".join(str(p) for p in parts)
    return f"{prefix}_{hashlib.sha256(raw.encode()).hexdigest()[:length].upper()}"


def round_half_up_div(numer: int | np.ndarray | pd.Series, denom: int | np.ndarray | pd.Series):
    """Integer division rounded half-up (for paise averages). Denominator must be > 0."""
    n = np.asarray(numer, dtype="int64")
    d = np.asarray(denom, dtype="int64")
    return (2 * n + d) // (2 * d)


def rate(numer: int, denom: int, ndigits: int = 4) -> float | None:
    return None if denom == 0 else round(numer / denom, ndigits)


class _Encoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, (datetime, date, pd.Timestamp)):
            return o.isoformat()
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return None if np.isnan(o) else float(o)
        if isinstance(o, np.bool_):
            return bool(o)
        if isinstance(o, Path):
            return str(o)
        return super().default(o)


def write_json(obj: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, cls=_Encoder, ensure_ascii=False), encoding="utf-8")
    return path


def to_jsonable(obj: Any) -> Any:
    return json.loads(json.dumps(obj, cls=_Encoder))


def none_if_nan(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v
