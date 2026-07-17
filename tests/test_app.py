"""Tests for the A/B Testing Experimentation Platform.

Prereq: python etl/load_data.py
Run:    pytest -q
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from stats.engine import (peeking_simulation, required_sample_size,
                          verdict, ztest_two_proportions)

client = TestClient(app)


# ---------- engine math ----------

def test_ztest_on_real_dataset_numbers():
    """The resume claim, verified: 588,101 users, ~43% lift, p < 0.001."""
    r = ztest_two_proportions(420, 23524, 14423, 564577)
    assert r.control_rate == pytest.approx(0.01785, abs=1e-4)
    assert r.treatment_rate == pytest.approx(0.02555, abs=1e-4)
    assert r.rel_lift_pct == pytest.approx(43.1, abs=0.2)
    assert r.p_value < 0.001
    assert r.significant
    assert r.ci_low > 0                      # CI clears zero


def test_ztest_null_case_not_significant():
    r = ztest_two_proportions(500, 10000, 505, 10000)
    assert not r.significant
    assert r.ci_low < 0 < r.ci_high          # CI straddles zero


def test_sample_size_sane_and_monotonic():
    n_small_effect = required_sample_size(0.05, 0.05)
    n_big_effect = required_sample_size(0.05, 0.20)
    assert n_small_effect > n_big_effect     # smaller effects need more users
    assert required_sample_size(0.02, 0.10) > 50_000  # rare events are expensive


def test_sample_size_rejects_bad_input():
    with pytest.raises(ValueError):
        required_sample_size(0.0, 0.1)
    with pytest.raises(ValueError):
        required_sample_size(0.9, 0.5)       # target above 1


def test_verdict_guardrail_blocks_early_significance():
    """A currently-significant result below planned n must NOT be called."""
    r = ztest_two_proportions(40, 1000, 65, 1000)      # p < 0.05
    assert r.significant
    v = verdict(r, planned_n_per_arm=5000)
    assert v["state"] == "collecting"                   # guardrail wins
    v2 = verdict(r, planned_n_per_arm=1000)
    assert v2["state"] == "significant"                 # callable at plan


def test_peeking_inflates_false_positives():
    d = peeking_simulation(sims=400, looks=5, n_per_look=1000)
    assert d["false_positive_rate_with_peeking_pct"] > \
        d["false_positive_rate_single_test_pct"]


# ---------- API flows ----------

def test_experiments_listed_with_real_import():
    exps = client.get("/api/experiments").json()["experiments"]
    assert any(e["source"] == "imported" for e in exps)
    real = next(e for e in exps if e["source"] == "imported")
    assert real["control_users"] + real["treatment_users"] == 588101


def test_real_experiment_results_significant():
    exps = client.get("/api/experiments").json()["experiments"]
    real = next(e for e in exps if e["source"] == "imported")
    d = client.get(f"/api/experiments/{real['id']}/results").json()
    assert d["verdict"]["state"] == "significant"
    assert d["result"]["rel_lift_pct"] == pytest.approx(43.1, abs=0.2)


def test_demo_experiment_guardrailed():
    exps = client.get("/api/experiments").json()["experiments"]
    demo = next(e for e in exps if e["source"] == "live")
    d = client.get(f"/api/experiments/{demo['id']}/results").json()
    assert d["verdict"]["state"] == "collecting"        # despite low p

def test_create_assign_outcome_flow():
    made = client.post("/api/experiments", json={
        "name": "pytest flow", "baseline_rate": 0.1, "mde_rel": 0.2}).json()
    exp_id = made["id"]
    assert made["planned_n_per_arm"] > 0
    a = client.post(f"/api/experiments/{exp_id}/assign").json()
    assert a["arm"] in ("control", "treatment")
    ok = client.post(f"/api/experiments/{exp_id}/outcome",
                     json={"user_ref": a["user_ref"], "converted": True})
    assert ok.status_code == 200
    bad = client.post(f"/api/experiments/{exp_id}/outcome",
                      json={"user_ref": "nope", "converted": True})
    assert bad.status_code == 404


def test_sample_size_endpoint_and_validation():
    d = client.get("/api/stats/sample-size",
                   params={"baseline_rate": 0.05, "mde_rel": 0.1}).json()
    assert d["required_n_total"] == 2 * d["required_n_per_arm"]
    assert client.get("/api/stats/sample-size",
                      params={"baseline_rate": 0.9, "mde_rel": 0.5}).status_code == 400


def test_pages_render():
    for path in ["/", "/experiment/1"]:
        r = client.get(path)
        assert r.status_code == 200 and "<html" in r.text
