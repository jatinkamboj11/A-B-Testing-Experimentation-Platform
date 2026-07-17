"""Load the real Marketing A/B dataset as a completed, imported experiment,
and seed one in-flight demo experiment for live mode.

The real dataset (data/raw/marketing_AB.csv, Kaggle 'Marketing A/B
Testing', 588,101 users): control = 'psa' (public-service announcement),
treatment = 'ad'. This is the validation case - the platform's engine
must reproduce the known result (~43% relative lift, p << 0.001).

The demo experiment ('Checkout button copy test') is seeded mid-flight
BELOW its planned sample size with a currently-'significant' p-value -
deliberately, so the dashboard demonstrates the don't-peek guardrail
refusing to call it.

Run: python etl/load_data.py
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import DB_PATH, connect          # noqa: E402
from stats.engine import required_sample_size      # noqa: E402

RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "marketing_AB.csv"


def import_real_experiment(con) -> None:
    df = pd.read_csv(RAW)
    psa = df[df["test group"] == "psa"]
    ad = df[df["test group"] == "ad"]
    cur = con.execute(
        """INSERT INTO experiments
           (name, hypothesis, metric, status, source, alpha, power)
           VALUES (?, ?, 'conversion', 'completed', 'imported', 0.05, 0.8)""",
        ("Ads vs PSA — real Marketing A/B dataset",
         "Showing product ads (treatment) converts more users than a "
         "public-service announcement (control). 588,101 real users."))
    exp_id = cur.lastrowid
    con.executemany(
        "INSERT INTO imported_arms VALUES (?, ?, ?, ?)",
        [(exp_id, "control", len(psa), int(psa["converted"].sum())),
         (exp_id, "treatment", len(ad), int(ad["converted"].sum()))])
    print(f"imported real experiment #{exp_id}: "
          f"psa {len(psa):,}/{int(psa.converted.sum()):,} vs "
          f"ad {len(ad):,}/{int(ad.converted.sum()):,}")


def seed_demo_experiment(con) -> None:
    baseline, mde = 0.05, 0.15
    planned = required_sample_size(baseline, mde)          # ~7.4K per arm
    cur = con.execute(
        """INSERT INTO experiments
           (name, hypothesis, metric, status, source,
            baseline_rate, mde_rel, alpha, power, planned_n_per_arm)
           VALUES (?, ?, 'conversion', 'running', 'live', ?, ?, 0.05, 0.8, ?)""",
        ("Checkout button copy test (demo)",
         "Changing 'Buy now' to 'Get yours' lifts checkout conversion by "
         "at least 15% relative on a 5% baseline.",
         baseline, mde, planned))
    exp_id = cur.lastrowid

    # mid-flight: ~22% of planned sample, with a lucky early 'significant' gap
    rng = random.Random(11)
    n_so_far = int(planned * 0.22)
    rows = []
    for i in range(n_so_far):
        rows.append((exp_id, f"demo_c_{i}", "control",
                     1 if rng.random() < 0.048 else 0))
        rows.append((exp_id, f"demo_t_{i}", "treatment",
                     1 if rng.random() < 0.061 else 0))
    con.executemany("INSERT INTO assignments VALUES (?, ?, ?, ?)", rows)
    print(f"seeded demo experiment #{exp_id}: {n_so_far:,}/{planned:,} per arm "
          "(mid-flight, guardrail active)")


def main() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = connect()
    import_real_experiment(con)
    seed_demo_experiment(con)
    con.commit()
    con.close()
    print(f"ready: {DB_PATH}")


if __name__ == "__main__":
    main()
