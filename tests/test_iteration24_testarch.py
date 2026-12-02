"""Iteration 24, second red-team wave: the test architecture itself (TA-02, TA-03, TA-05).

Each test here guards a way the suite could go green while the thing it protects is broken: a
repository-only test that can freeze the daily publication, a served file no test compares, and a
skip that fires exactly when the payload regresses.
"""
import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"


# ---------------------------------------------------------------------- TA-05

@pytest.mark.repo_hygiene
def test_no_test_skips_because_the_payload_predates_a_fix():
    """A "payload predates the fix; the lead rebuilds after merging" skip is transitional by design.
    Once the rebuild lands it is dead code that can only turn a regression, or a stale committed
    payload, into a green skip; one was even keyed on the defect's own retired sentence. A payload
    that lacks a field is a failure. Eight such branches outlived their rebuild (TA-05)."""
    offenders = []
    for path in sorted(TESTS.glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"predates", line) and re.search(r"skip|PREDATES", line):
                offenders.append(f"{path.name}:{n}")
    assert offenders == [], (
        f"a test skips because the payload predates a fix: {offenders}. Rebuild the payload and "
        f"let a missing field fail.")
