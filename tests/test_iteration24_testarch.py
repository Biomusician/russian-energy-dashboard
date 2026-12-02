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


# ---------------------------------------------------------------------- TA-03

PROCESSED = ROOT / "data" / "processed"
SERVED = ROOT / "web" / "public" / "data"

# Files allowed to differ between the two trees, each with its reason. Empty: pipeline.run copies
# the whole tree and prunes what it no longer makes, so the browser's copy is the build's copy.
MIRROR_EXCEPTIONS: dict[str, str] = {}


def _tree(root):
    return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}


def test_the_committed_payload_is_present():
    """ci.yml's "the payload must be present, or the suite skipped most of itself" step, mirrored
    into the gate's pytest step (TA-10). About 136 tests skip when their artifact is missing, so a
    checkout without the committed payload would otherwise report green. Never skips."""
    assert (PROCESSED / "snapshot.json").is_file(), "data/processed/snapshot.json is missing"
    assert (SERVED / "snapshot.json").is_file(), "web/public/data/snapshot.json is missing"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="no built payload")
def test_the_served_tree_is_the_built_tree_byte_for_byte():
    """The scope-boundary walks (no coordinate, no range-to-target field, no out-of-scope key) read
    data/processed; production serves web/public/data. Only the country and global files were ever
    byte-compared, so a coordinate in the served incidents.json, or a file present only in the
    served tree, passed every test (TA-03). The two trees must be the same set of files with the
    same bytes, apart from MIRROR_EXCEPTIONS."""
    built, served = _tree(PROCESSED), _tree(SERVED)
    only_built = sorted(set(built) - set(served) - set(MIRROR_EXCEPTIONS))
    only_served = sorted(set(served) - set(built) - set(MIRROR_EXCEPTIONS))
    assert only_served == [], f"served but never built, so no scope test read them: {only_served}"
    assert only_built == [], f"built but not served: {only_built}"
    different = sorted(n for n in set(built) & set(served) - set(MIRROR_EXCEPTIONS)
                       if built[n].read_bytes() != served[n].read_bytes())
    assert different == [], (
        f"the served copy differs from the build's, so the scope tests did not read what ships: "
        f"{different}. Rebuild with pipeline.run, which mirrors the tree; never hand-edit either copy.")
    assert len(built) > 50, "the comparison read almost nothing"
