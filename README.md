# A/B Testing Experimentation Platform

**Runs A/B tests end to end — sample-size planning, user assignment, outcome collection, and statistically sound readouts with a "don't peek" guardrail. The statistics engine is validated on a real 588,101-user marketing experiment.**

## The business problem

Most A/B tests fail before they start: teams launch without knowing how many users they need, check the dashboard daily, and ship the first time p dips under 0.05. That last habit — *peeking* — is the biggest silent killer of experiment validity: this repo's own Monte-Carlo demo shows that checking 5 times and stopping early turns a 5% false-positive rate into **~15%** — three times as many "winners" that are actually noise.

This platform is the tool that enforces doing it right:

- **Plan first** — every experiment gets a required sample size (per arm) computed from baseline rate, minimum detectable effect, α, and power before it can run
- **Assign & collect** — 50/50 randomized assignment and outcome recording via API (with a traffic simulator for demos)
- **Guardrailed verdicts** — the platform *refuses to call a result* until the planned sample is reached; before that it reports progress only, no matter how tempting the interim p-value looks
- **Visible significance** — results show the 95% confidence interval drawn against zero, so "significant" is something you can *see* (the band clears the line), not just a p-value to take on faith

## Validated on real data

The shipped database includes the real **Marketing A/B Testing dataset** (Kaggle) — 588,101 users, control = PSA, treatment = ads — as an imported, completed experiment. The engine reproduces the known result:

| | Control (PSA) | Treatment (Ads) |
|---|---|---|
| Users | 23,524 | 564,577 |
| Conversion | **1.79%** | **2.55%** |

**Relative lift +43.1%, z = 7.37, p = 1.7×10⁻¹³, 95% CI [+0.60pp, +0.94pp] — significant.** The unbalanced arms (96/4 split) are handled correctly by the two-proportion z-test — a deliberately realistic wrinkle, since production experiments are rarely tidy 50/50s.

The seeded demo experiment shows the guardrail in action: it sits at ~22% of its planned sample with an interim p of ~0.03 — a naive tool would declare a winner; this one says **"Keep collecting."**

## The statistics (all standard, all testable)

- **Two-proportion z-test** (pooled SE for the test statistic), two-sided
- **95% Wald CI** on the absolute difference (unpooled SE)
- **Sample size per arm**: normal-approximation formula from baseline, relative MDE, α (default 0.05), power (default 0.8)
- **Peeking Monte-Carlo**: repeated A/A simulations quantifying the false-positive inflation from early stopping

Everything lives in [`stats/engine.py`](stats/engine.py) — one readable module, verified by tests against known values.

## Run it

```bash
pip install -r requirements.txt
python etl/load_data.py          # import the real 588K experiment + seed the demo
uvicorn app.main:app --reload    # http://127.0.0.1:8000
```

- Dashboard: `http://127.0.0.1:8000/`
- API docs (Swagger): `http://127.0.0.1:8000/docs`
- Tests: `pytest -q` — 12 tests covering the engine math (including the real-dataset numbers), the guardrail refusing early significance, sample-size monotonicity, and the full create→assign→outcome API flow

## API at a glance

| Endpoint | What it does |
|---|---|
| `POST /api/experiments` | Create a test — returns the required sample size |
| `POST /api/experiments/{id}/assign` | Randomize a user into an arm |
| `POST /api/experiments/{id}/outcome` | Record whether that user converted |
| `POST /api/experiments/{id}/simulate-traffic` | Demo helper: a batch of users at chosen true rates |
| `GET /api/experiments/{id}/results` | Rates, lift, CI, p — and the guardrailed verdict |
| `GET /api/stats/sample-size` | Standalone calculator |
| `GET /api/stats/peeking-demo` | The A/A false-positive inflation demo |

## What I'd build next

- Sequential testing (e.g. O'Brien–Fleming bounds) so *valid* early stopping becomes possible, rather than forbidden
- Multiple-metric support with multiple-comparison correction
- Segmented readouts (does the effect differ by platform / geography?) with interaction tests

## Stack

Python · FastAPI · SciPy/NumPy (statistics) · SQLite · Jinja2 · pytest

---

*Portfolio project. Dataset: "Marketing A/B Testing" (Kaggle), 588,101 real users; included in `data/raw/` for reproducibility.*
