"""Small, auditable statistics used by preflight and the causal/economic engine.

Everything is closed-form and deterministic (stdlib only) so a reviewer can re-derive every number.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist

_N = NormalDist()


def z(alpha_two_sided: float = 0.05) -> float:
    return _N.inv_cdf(1 - alpha_two_sided / 2)


def wilson_interval(successes: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    if n <= 0:
        return (math.nan, math.nan)
    zz = z(alpha)
    p = successes / n
    denom = 1 + zz * zz / n
    centre = (p + zz * zz / (2 * n)) / denom
    half = zz * math.sqrt(p * (1 - p) / n + zz * zz / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True)
class DiffCI:
    estimate: float
    low: float
    high: float
    method: str

    @property
    def excludes_zero(self) -> bool:
        return self.low > 0 or self.high < 0

    def as_dict(self, scale: float = 1.0, digits: int = 4) -> dict:
        return {"estimate": round(self.estimate * scale, digits), "ci95_low": round(self.low * scale, digits),
                "ci95_high": round(self.high * scale, digits), "method": self.method}


def newcombe_diff(x1: int, n1: int, x2: int, n2: int, alpha: float = 0.05) -> DiffCI:
    """Newcombe (1998) hybrid score interval for p1 - p2. Well behaved for small counts and rates near 0."""
    p1, p2 = x1 / n1, x2 / n2
    l1, u1 = wilson_interval(x1, n1, alpha)
    l2, u2 = wilson_interval(x2, n2, alpha)
    d = p1 - p2
    low = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    high = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return DiffCI(d, low, high, "newcombe_hybrid_score")


def welch_mean_diff(values_t: list[float], values_h: list[float], alpha: float = 0.05) -> DiffCI:
    """Difference in means (treatment - holdout) with a normal-approximation Welch interval.

    Used for per-assigned-customer revenue / contribution / units (zeros included for non-buyers)."""
    nt, nh = len(values_t), len(values_h)
    if nt < 2 or nh < 2:
        return DiffCI(math.nan, math.nan, math.nan, "welch_normal")
    mt, mh = sum(values_t) / nt, sum(values_h) / nh
    vt = sum((v - mt) ** 2 for v in values_t) / (nt - 1)
    vh = sum((v - mh) ** 2 for v in values_h) / (nh - 1)
    se = math.sqrt(vt / nt + vh / nh)
    d = mt - mh
    zz = z(alpha)
    return DiffCI(d, d - zz * se, d + zz * se, "welch_normal")


def mde_two_proportions(p_base: float, n_t: int, n_h: int, alpha: float = 0.05, power: float = 0.8) -> float | None:
    """Minimum detectable absolute lift (in probability units) for a two-sided test, normal approximation."""
    if n_t <= 0 or n_h <= 0:
        return None
    p = min(max(p_base, 0.005), 0.995)
    se = math.sqrt(p * (1 - p) * (1 / n_t + 1 / n_h))
    return (z(alpha) + _N.inv_cdf(power)) * se


def required_n_per_arm(p_base: float, mde_abs: float, holdout_fraction: float, alpha: float = 0.05,
                       power: float = 0.8) -> tuple[int, int] | None:
    """Treatment and holdout sizes needed to detect ``mde_abs`` with the given split.

    Approximation: the baseline variance p(1-p) is used for both arms (standard planning shortcut; slightly
    optimistic when the lift is large)."""
    if mde_abs <= 0 or not (0 < holdout_fraction < 1):
        return None
    p = min(max(p_base, 0.005), 0.995)
    k = (z(alpha) + _N.inv_cdf(power)) ** 2 * p * (1 - p) / (mde_abs ** 2)
    # n_t = total*(1-h), n_h = total*h ; need 1/n_t + 1/n_h = 1/k
    total = k * (1 / (1 - holdout_fraction) + 1 / holdout_fraction)
    return (math.ceil(total * (1 - holdout_fraction)), math.ceil(total * holdout_fraction))


def sample_ratio_mismatch(n_t: int, n_h: int, expected_holdout_fraction: float) -> dict:
    """Chi-square goodness-of-fit (1 df) on the observed arm split. p < 0.001 is a broken randomisation flag."""
    total = n_t + n_h
    if total == 0:
        return {"chi2": None, "p_value": None, "mismatch": False}
    e_h = total * expected_holdout_fraction
    e_t = total - e_h
    chi2 = (n_t - e_t) ** 2 / e_t + (n_h - e_h) ** 2 / e_h
    p_value = math.erfc(math.sqrt(chi2 / 2))           # survival of chi-square with 1 df
    return {"chi2": round(chi2, 4), "p_value": round(p_value, 6), "mismatch": p_value < 0.001}
