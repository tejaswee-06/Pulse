"""Daily demand forecasting with honest baselines.

Candidate methods are compared on a chronologically held-out tail; the winner must beat the naive baseline to be
used. With fewer than ``MIN_HISTORY_DAYS`` days, no forecast is produced.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence

MIN_HISTORY_DAYS = 28
BACKTEST_DAYS = 14


def _naive(train: Sequence[float], h: int) -> list[float]:
    return [float(train[-1])] * h


def _seasonal_naive(train: Sequence[float], h: int, m: int = 7) -> list[float]:
    return [float(train[-m + (i % m)]) for i in range(h)]


def _moving_average(k: int) -> Callable[[Sequence[float], int], list[float]]:
    def f(train: Sequence[float], h: int) -> list[float]:
        w = train[-k:]
        return [sum(w) / len(w)] * h
    f.__name__ = f"moving_average_{k}"
    return f


def _ses(train: Sequence[float], h: int) -> list[float]:
    """Simple exponential smoothing; alpha picked by one-step-ahead SSE on the training data only."""
    best = None
    for alpha in (0.05, 0.1, 0.2, 0.3, 0.5, 0.7):
        level, sse = float(train[0]), 0.0
        for y in train[1:]:
            sse += (y - level) ** 2
            level = alpha * y + (1 - alpha) * level
        if best is None or sse < best[0]:
            best = (sse, level)
    return [best[1]] * h


def _seasonal_ma(train: Sequence[float], h: int) -> list[float]:
    """28-day mean x day-of-week index (multiplicative, from the last 28 days)."""
    n = len(train)
    first = n - 28
    w = list(train[first:])
    mean = sum(w) / len(w)
    if mean <= 0:
        return [0.0] * h
    by_class: dict[int, list[float]] = {k: [] for k in range(7)}
    for j, y in enumerate(w):
        by_class[(first + j) % 7].append(y)
    idx = {k: (sum(v) / len(v)) / mean for k, v in by_class.items()}
    return [mean * idx[(n + i) % 7] for i in range(h)]


METHODS: dict[str, Callable[[Sequence[float], int], list[float]]] = {
    "naive": _naive,
    "seasonal_naive_7": _seasonal_naive,
    "moving_average_7": _moving_average(7),
    "moving_average_28": _moving_average(28),
    "exponential_smoothing": _ses,
    "seasonal_moving_average": _seasonal_ma,
}


def errors(actual: Sequence[float], pred: Sequence[float], train: Sequence[float]) -> dict:
    n = len(actual)
    mae = sum(abs(a - p) for a, p in zip(actual, pred)) / n
    rmse = math.sqrt(sum((a - p) ** 2 for a, p in zip(actual, pred)) / n)
    scale = sum(abs(train[i] - train[i - 7]) for i in range(7, len(train))) / max(len(train) - 7, 1)
    return {"mae": round(mae, 3), "rmse": round(rmse, 3), "mase": round(mae / scale, 3) if scale else None}


def rolling_backtest(series: Sequence[float], method: str, test_days: int, horizon: int = 7) -> dict:
    """Rolling-origin evaluation over the last ``test_days``: refit at each origin, forecast ``horizon`` days."""
    f = METHODS[method]
    preds, acts = [], []
    start = len(series) - test_days
    for origin in range(start, len(series), horizon):
        train = series[:origin]
        h = min(horizon, len(series) - origin)
        preds += f(train, h)
        acts += list(series[origin:origin + h])
    return {"method": method, **errors(acts, preds, series[:start])}


def forecast(series: Sequence[float], horizon: int = 10) -> dict:
    """Choose the best method on a held-out tail; fall back to INSUFFICIENT_DATA rather than guessing."""
    series = [float(x) for x in series]
    if len(series) < MIN_HISTORY_DAYS:
        return {"status": "INSUFFICIENT_DATA", "history_days": len(series), "min_history_days": MIN_HISTORY_DAYS,
                "forecast": None}
    results = [rolling_backtest(series, m, BACKTEST_DAYS) for m in METHODS]
    naive = next(r for r in results if r["method"] == "naive")
    best = min(results, key=lambda r: (r["mae"], r["method"]))
    pred = METHODS[best["method"]](series, horizon)
    return {"status": "OK", "method": best["method"], "history_days": len(series), "horizon_days": horizon,
            "forecast_units_per_day": [round(max(0.0, p), 2) for p in pred],
            "forecast_total_units": round(sum(max(0.0, p) for p in pred), 1),
            "backtest": {"window_days": BACKTEST_DAYS, "chosen": best, "naive_baseline": naive,
                         "beats_naive": best["mae"] < naive["mae"], "all_methods": results},
            "note": "Statistical baseline forecast of normal demand. Not a guarantee and not a campaign-lift estimate."}
