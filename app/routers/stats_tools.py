"""Standalone statistics tools: the sample-size calculator and the
peeking Monte-Carlo demo."""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from stats.engine import peeking_simulation, required_sample_size  # noqa: E402

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/sample-size")
def sample_size(
    baseline_rate: float = Query(gt=0, lt=1),
    mde_rel: float = Query(gt=0, le=2),
    alpha: float = Query(0.05, gt=0, lt=0.2),
    power: float = Query(0.8, ge=0.5, lt=0.99),
):
    """Users per arm needed to detect a relative MDE at alpha/power."""
    try:
        n = required_sample_size(baseline_rate, mde_rel, alpha, power)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"baseline_rate": baseline_rate, "mde_rel": mde_rel,
            "alpha": alpha, "power": power,
            "required_n_per_arm": n, "required_n_total": 2 * n,
            "target_rate": round(baseline_rate * (1 + mde_rel), 5)}


@lru_cache(maxsize=8)
def _cached_peeking(looks: int) -> dict:
    return peeking_simulation(looks=looks, sims=1500)


@router.get("/peeking-demo")
def peeking_demo(looks: int = Query(5, ge=2, le=10)):
    """A/A Monte-Carlo: false-positive rate of peek-and-stop vs one test."""
    return _cached_peeking(looks)
