"""SQLite layer: schema, connection, and experiment queries.

Two tables:
- experiments: definition + plan (baseline, MDE, alpha, power, planned n)
- assignments: one row per assigned user (arm + outcome), which is what
  makes live mode real rather than counter-twiddling
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get(
    "AB_DB", Path(__file__).resolve().parents[1] / "data" / "ab.db"))

DDL = """
CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    hypothesis TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT 'conversion',
    status TEXT NOT NULL DEFAULT 'running',      -- running | completed
    source TEXT NOT NULL DEFAULT 'live',         -- live | imported
    baseline_rate REAL,
    mde_rel REAL,
    alpha REAL NOT NULL DEFAULT 0.05,
    power REAL NOT NULL DEFAULT 0.8,
    planned_n_per_arm INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS assignments (
    experiment_id INTEGER NOT NULL REFERENCES experiments(id),
    user_ref TEXT NOT NULL,
    arm TEXT NOT NULL CHECK (arm IN ('control', 'treatment')),
    converted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (experiment_id, user_ref)
);
CREATE INDEX IF NOT EXISTS idx_assign_exp_arm ON assignments(experiment_id, arm);

-- imported experiments store aggregates (588K rows don't belong in SQLite rows)
CREATE TABLE IF NOT EXISTS imported_arms (
    experiment_id INTEGER NOT NULL REFERENCES experiments(id),
    arm TEXT NOT NULL,
    users INTEGER NOT NULL,
    conversions INTEGER NOT NULL,
    PRIMARY KEY (experiment_id, arm)
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(DDL)
    return con


def get_db():
    con = connect()
    try:
        yield con
    finally:
        con.close()


def arm_counts(con: sqlite3.Connection, exp_id: int, source: str) -> dict:
    """{'control': (users, conversions), 'treatment': (...)} for either source."""
    if source == "imported":
        rows = con.execute(
            "SELECT arm, users, conversions FROM imported_arms "
            "WHERE experiment_id = ?", (exp_id,)).fetchall()
        out = {r["arm"]: (r["users"], r["conversions"]) for r in rows}
    else:
        rows = con.execute(
            "SELECT arm, COUNT(*) AS users, SUM(converted) AS conversions "
            "FROM assignments WHERE experiment_id = ? GROUP BY arm",
            (exp_id,)).fetchall()
        out = {r["arm"]: (r["users"], r["conversions"] or 0) for r in rows}
    for arm in ("control", "treatment"):
        out.setdefault(arm, (0, 0))
    return out
