"""Timestamp parsing and normalisation to merchant-local, timezone-aware values."""
from __future__ import annotations

import pandas as pd

OFFSET_RE = r"(?:Z|[+-]\d{2}:?\d{2})$"

# parse status codes
TS_OK, TS_MISSING, TS_INVALID, TS_OTHER_OFFSET, TS_NAIVE = "OK", "MISSING", "INVALID", "OTHER_OFFSET", "NAIVE"


def expected_offset(tz: str) -> str:
    """'+05:30' style offset string for a fixed-offset zone (uses an arbitrary reference date)."""
    off = pd.Timestamp("2026-01-15", tz=tz).strftime("%z")
    return off[:3] + ":" + off[3:]


def parse_timestamps(values: pd.Series, tz: pd.Series | str) -> tuple[pd.Series, pd.Series]:
    """Parse ISO-8601 strings to merchant-local tz-aware timestamps.

    Returns (timestamps, status) where status is one of OK / MISSING / INVALID /
    OTHER_OFFSET (valid instant, non-merchant offset, converted) / NAIVE (no offset,
    interpreted as merchant-local).
    """
    values = values.astype(object)
    tz_s = tz if isinstance(tz, pd.Series) else pd.Series(tz, index=values.index)
    status = pd.Series(TS_OK, index=values.index, dtype=object)
    out = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns, UTC]")

    missing = values.isna()
    status[missing] = TS_MISSING
    s = values[~missing].astype(str).str.strip()
    has_off = s.str.contains(OFFSET_RE, regex=True)

    # with offset -> exact instant
    with_off = s[has_off]
    parsed = pd.to_datetime(with_off, format="ISO8601", utc=True, errors="coerce")
    out.loc[parsed.index] = parsed
    # naive -> merchant-local wall time
    naive = s[~has_off]
    for zone, idx in tz_s[naive.index].groupby(tz_s[naive.index]).groups.items():
        p = pd.to_datetime(naive[idx], format="ISO8601", errors="coerce")
        p = p.dt.tz_localize(zone, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        out.loc[idx] = p
    status[naive.index] = TS_NAIVE

    invalid = (~missing) & out.isna()
    status[invalid] = TS_INVALID
    # offset consistency
    off = with_off.str.extract("(" + OFFSET_RE[:-1] + ")$", expand=False).str.replace(r"^([+-]\d{2})(\d{2})$", r"\1:\2", regex=True)
    exp = tz_s[with_off.index].map(expected_offset)
    other = (off != exp) & ~invalid[with_off.index]
    status[other[other].index] = TS_OTHER_OFFSET

    # convert to merchant-local per tz (single tz in practice); keep a uniform dtype
    zones = tz_s.dropna().unique()
    if len(zones) == 1:
        local = out.dt.tz_convert(zones[0])
    else:  # pragma: no cover - multi-tz support kept simple: store UTC
        local = out
    return local, status


def local_date(ts: pd.Series) -> pd.Series:
    """Merchant-local calendar date for tz-aware timestamps (NaT -> NaT)."""
    return ts.dt.tz_localize(None).dt.normalize()
