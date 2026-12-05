"""The fast evaluation checks pass (the full suite, with plans, runs in `make evals`)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_evals  # noqa: E402


def test_physics_checks_pass() -> None:
    assert all(c["passed"] for c in run_evals.physics_checks())


def test_safety_checks_pass() -> None:
    results = run_evals.safety_checks()
    assert all(c["passed"] for c in results), [c for c in results if not c["passed"]]
