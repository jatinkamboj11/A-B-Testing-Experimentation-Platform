"""Experiment lifecycle API: create -> assign users -> record outcomes ->
read results (with the guardrailed verdict). Plus a traffic simulator so
the live demo can be driven from the dashboard."""

from __future__ import annotations

import random
import sys
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.database import arm_counts, get_db                     # noqa: E402
from stats.engine import (required_sample_size,                 # noqa: E402
                          verdict, ztest_two_proportions)

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


class NewExperiment(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    hypothesis: str = Field(default="", max_length=500)
    baseline_rate: float = Field(gt=0, lt=1,
                                 description="expected control conversion rate")
    mde_rel: float = Field(gt=0, le=2,
                           description="relative lift worth detecting, e.g. 0.1")
    alpha: float = Field(default=0.05, gt=0, lt=0.2)
    power: float = Field(default=0.8, ge=0.5, lt=0.99)


@router.get("")
def list_experiments(db=Depends(get_db)):
    rows = [dict(r) for r in db.execute(
        "SELECT * FROM experiments ORDER BY id DESC")]
    for r in rows:
        counts = arm_counts(db, r["id"], r["source"])
        r["control_users"], r["control_conversions"] = counts["control"]
        r["treatment_users"], r["treatment_conversions"] = counts["treatment"]
    return {"experiments": rows}


@router.post("", status_code=201)
def create_experiment(body: NewExperiment, db=Depends(get_db)):
    planned = required_sample_size(body.baseline_rate, body.mde_rel,
                                   body.alpha, body.power)
    cur = db.execute(
        """INSERT INTO experiments
           (name, hypothesis, status, source, baseline_rate, mde_rel,
            alpha, power, planned_n_per_arm)
           VALUES (?, ?, 'running', 'live', ?, ?, ?, ?, ?)""",
        (body.name, body.hypothesis, body.baseline_rate, body.mde_rel,
         body.alpha, body.power, planned))
    db.commit()
    return {"id": cur.lastrowid, "planned_n_per_arm": planned}


def _get_exp(db, exp_id: int):
    row = db.execute("SELECT * FROM experiments WHERE id = ?",
                     (exp_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"experiment {exp_id} not found")
    return dict(row)


@router.post("/{exp_id}/assign")
def assign_user(exp_id: int, db=Depends(get_db)):
    """Randomize a new user 50/50 into an arm (live experiments only)."""
    exp = _get_exp(db, exp_id)
    if exp["source"] != "live" or exp["status"] != "running":
        raise HTTPException(400, "assignment only valid for running live experiments")
    user_ref = uuid.uuid4().hex[:12]
    arm = random.choice(["control", "treatment"])
    db.execute("INSERT INTO assignments VALUES (?, ?, ?, 0)",
               (exp_id, user_ref, arm))
    db.commit()
    return {"user_ref": user_ref, "arm": arm}


class Outcome(BaseModel):
    user_ref: str
    converted: bool


@router.post("/{exp_id}/outcome")
def record_outcome(exp_id: int, body: Outcome, db=Depends(get_db)):
    _get_exp(db, exp_id)
    cur = db.execute(
        "UPDATE assignments SET converted = ? "
        "WHERE experiment_id = ? AND user_ref = ?",
        (1 if body.converted else 0, exp_id, body.user_ref))
    if cur.rowcount == 0:
        raise HTTPException(404, "user_ref not assigned in this experiment")
    db.commit()
    return {"ok": True}


class Traffic(BaseModel):
    users: int = Field(default=200, ge=1, le=5000)
    true_control_rate: float = Field(default=0.05, gt=0, lt=1)
    true_treatment_rate: float = Field(default=0.06, gt=0, lt=1)


@router.post("/{exp_id}/simulate-traffic")
def simulate_traffic(exp_id: int, body: Traffic, db=Depends(get_db)):
    """Demo helper: push a batch of simulated users through assignment +
    outcome, as if a day of real traffic hit the experiment."""
    exp = _get_exp(db, exp_id)
    if exp["source"] != "live" or exp["status"] != "running":
        raise HTTPException(400, "traffic only valid for running live experiments")
    rng = random.Random()
    rows = []
    for _ in range(body.users):
        arm = rng.choice(["control", "treatment"])
        rate = body.true_control_rate if arm == "control" else body.true_treatment_rate
        rows.append((exp_id, uuid.uuid4().hex[:12], arm,
                     1 if rng.random() < rate else 0))
    db.executemany("INSERT INTO assignments VALUES (?, ?, ?, ?)", rows)
    db.commit()
    return {"added": body.users}


@router.post("/{exp_id}/complete")
def complete_experiment(exp_id: int, db=Depends(get_db)):
    _get_exp(db, exp_id)
    db.execute("UPDATE experiments SET status = 'completed' WHERE id = ?",
               (exp_id,))
    db.commit()
    return {"ok": True}


@router.get("/{exp_id}/results")
def results(exp_id: int, db=Depends(get_db)):
    """Rates, lift, CI, p-value — and the guardrailed verdict."""
    exp = _get_exp(db, exp_id)
    counts = arm_counts(db, exp_id, exp["source"])
    (n_c, x_c), (n_t, x_t) = counts["control"], counts["treatment"]
    if min(n_c, n_t) < 20:
        return {"experiment": exp, "result": None,
                "verdict": {"state": "collecting",
                            "label": "Not enough data yet",
                            "detail": "Fewer than 20 users per arm.",
                            "progress_pct": 0.0}}
    r = ztest_two_proportions(x_c, n_c, x_t, n_t, exp["alpha"])
    v = verdict(r, exp["planned_n_per_arm"])
    return {"experiment": exp, "result": r.dict(), "verdict": v}
