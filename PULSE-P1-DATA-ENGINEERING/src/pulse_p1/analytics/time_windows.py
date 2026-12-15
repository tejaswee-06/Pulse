"""Explicit, inclusive date windows. All windows are merchant-local calendar dates."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd


@dataclass(frozen=True)
class Window:
    label: str
    start: date   # inclusive
    end: date     # inclusive

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def contains(self, d: pd.Series) -> pd.Series:
        return (d >= self.start) & (d <= self.end)

    def is_within_history(self, history_start: date, history_end: date) -> bool:
        return self.start >= history_start and self.end <= history_end


def trailing_window(analysis_date: date, days: int, windows_back: int = 0, label: str | None = None) -> Window:
    """Window of ``days`` ending ``windows_back`` windows before ``analysis_date`` (inclusive)."""
    end = analysis_date - timedelta(days=days * windows_back)
    start = end - timedelta(days=days - 1)
    return Window(label or f"last_{days}d_minus_{windows_back}", start, end)


def preceding(w: Window) -> Window:
    """The window of equal length immediately before ``w``."""
    end = w.start - timedelta(days=1)
    return Window(f"{w.label}_base", end - timedelta(days=w.days - 1), end)


def rolling_periods(history_start: date, history_days: int, period_days: int) -> list[Window]:
    """Consecutive periods from history start; a trailing remainder is returned as an incomplete period."""
    out, k = [], 0
    while k * period_days < history_days:
        s = history_start + timedelta(days=k * period_days)
        e = min(s + timedelta(days=period_days - 1), history_start + timedelta(days=history_days - 1))
        out.append(Window(f"P{k + 1:02d}", s, e))
        k += 1
    return out


def calendar_months(history_start: date, history_end: date) -> list[tuple[Window, bool]]:
    """Calendar months overlapping the history, with a completeness flag."""
    out = []
    cur = history_start.replace(day=1)
    while cur <= history_end:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        m_end = nxt - timedelta(days=1)
        s, e = max(cur, history_start), min(m_end, history_end)
        out.append((Window(cur.strftime("%Y-%m"), s, e), s == cur and e == m_end))
        cur = nxt
    return out
