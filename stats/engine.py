"""The statistics engine. Every number the platform reports comes from here.

Methods (all standard, all verifiable against scipy/statsmodels):
- two-proportion z-test (pooled SE for the test statistic)
- 95% CI on the absolute difference (unpooled SE, Wald)
- relative lift
- required sample size per arm for a target baseline/MDE/alpha/power
- verdict logic with the 'don't peek' guardrail: a result is only
  callable once the planned sample size is reached; before that the
  platform reports progress, never a verdict
- a Monte-Carlo peeking demo that shows *why*: repeatedly checking an
  A/A test (no true effect) and stopping at the first p<alpha inflates
  the false-positive rate far above alpha
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
from scipy import stats as sps


@dataclass
class TestResult:
    control_users: int
    control_conversions: int
    treatment_users: int
    treatment_conversions: int
    control_rate: float
    treatment_rate: float
    abs_diff: float
    rel_lift_pct: float
    z_stat: float
    p_value: float
    ci_low: float
    ci_high: float
    significant: bool

    def dict(self) -> dict:
        return asdict(self)


def ztest_two_proportions(x_c: int, n_c: int, x_t: int, n_t: int,
                          alpha: float = 0.05) -> TestResult:
    """Two-sided two-proportion z-test; CI on (treatment - control)."""
    if min(n_c, n_t) == 0:
        raise ValueError("both arms need at least one user")
    p_c, p_t = x_c / n_c, x_t / n_t
    diff = p_t - p_c

    p_pool = (x_c + x_t) / (n_c + n_t)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_c + 1 / n_t))
    z = diff / se_pool if se_pool > 0 else 0.0
    p_value = 2 * (1 - sps.norm.cdf(abs(z)))

    se_unpooled = math.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    z_crit = sps.norm.ppf(1 - alpha / 2)
    ci_low, ci_high = diff - z_crit * se_unpooled, diff + z_crit * se_unpooled

    return TestResult(
        control_users=n_c, control_conversions=x_c,
        treatment_users=n_t, treatment_conversions=x_t,
        control_rate=round(p_c, 5), treatment_rate=round(p_t, 5),
        abs_diff=round(diff, 5),
        rel_lift_pct=round(100 * diff / p_c, 1) if p_c > 0 else float("inf"),
        z_stat=round(z, 3), p_value=float(f"{p_value:.3g}"),
        ci_low=round(ci_low, 5), ci_high=round(ci_high, 5),
        significant=bool(p_value < alpha),
    )


def required_sample_size(baseline_rate: float, mde_rel: float,
                         alpha: float = 0.05, power: float = 0.8) -> int:
    """Users needed PER ARM to detect a relative MDE at given alpha/power.

    Standard normal-approximation formula for two proportions.
    mde_rel is relative: baseline 0.02 with mde_rel 0.10 targets 0.022.
    """
    if not (0 < baseline_rate < 1):
        raise ValueError("baseline_rate must be between 0 and 1")
    if mde_rel <= 0:
        raise ValueError("mde must be positive")
    p1 = baseline_rate
    p2 = baseline_rate * (1 + mde_rel)
    if p2 >= 1:
        raise ValueError("baseline * (1+mde) must stay below 1")
    z_a = sps.norm.ppf(1 - alpha / 2)
    z_b = sps.norm.ppf(power)
    p_bar = (p1 + p2) / 2
    num = (z_a * math.sqrt(2 * p_bar * (1 - p_bar))
           + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def verdict(result: TestResult, planned_n_per_arm: int | None) -> dict:
    """The guardrail. No verdict until the planned sample is collected."""
    n_min = min(result.control_users, result.treatment_users)
    if planned_n_per_arm and n_min < planned_n_per_arm:
        pct = round(100 * n_min / planned_n_per_arm, 1)
        return {
            "state": "collecting",
            "label": f"Keep collecting — {pct}% of planned sample",
            "detail": (
                "The test has not reached its planned sample size. Current "
                "p-values at interim looks are unreliable (peeking inflates "
                "false positives), so no ship/no-ship call is made yet."),
            "progress_pct": pct,
        }
    if result.significant:
        direction = "treatment wins" if result.abs_diff > 0 else "control wins"
        return {"state": "significant",
                "label": f"Significant — {direction}",
                "detail": (f"p = {result.p_value} (< 0.05). 95% CI for the "
                           f"difference: [{result.ci_low}, {result.ci_high}]."),
                "progress_pct": 100.0}
    return {"state": "not_significant",
            "label": "No significant difference",
            "detail": (f"p = {result.p_value} (>= 0.05) at the planned sample "
                       "size. Shipping either variant is a product call, not "
                       "a statistics call."),
            "progress_pct": 100.0}


def peeking_simulation(alpha: float = 0.05, looks: int = 5,
                       n_per_look: int = 2000, sims: int = 2000,
                       base_rate: float = 0.05, seed: int = 7) -> dict:
    """Monte-Carlo A/A demo: how often does 'stop at first p<alpha' produce
    a false positive, vs testing once at the end?"""
    rng = np.random.default_rng(seed)
    fp_peeking = fp_single = 0
    for _ in range(sims):
        c = rng.binomial(1, base_rate, looks * n_per_look)
        t = rng.binomial(1, base_rate, looks * n_per_look)
        stopped = False
        for k in range(1, looks + 1):
            n = k * n_per_look
            r = ztest_two_proportions(int(c[:n].sum()), n, int(t[:n].sum()), n,
                                      alpha)
            if r.significant and not stopped:
                fp_peeking += 1
                stopped = True
        n = looks * n_per_look
        r = ztest_two_proportions(int(c.sum()), n, int(t.sum()), n, alpha)
        if r.significant:
            fp_single += 1
    return {
        "alpha": alpha, "looks": looks, "sims": sims,
        "false_positive_rate_single_test_pct": round(100 * fp_single / sims, 1),
        "false_positive_rate_with_peeking_pct": round(100 * fp_peeking / sims, 1),
        "note": ("Both arms are identical (A/A). A single test at the end "
                 "holds the false-positive rate near alpha; stopping at the "
                 "first significant interim look inflates it several-fold. "
                 "This is why the platform withholds verdicts before the "
                 "planned sample size."),
    }
