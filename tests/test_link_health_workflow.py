"""The weekly link-health workflow (.github/workflows/link-health.yml) and its guard.

repo_hygiene: asserts about the repository's automation, not about the payload.

What must hold: it runs on a schedule and on demand; it is not part of the daily publication build;
it commits only the three public link-health files; it never removes a file or stages the candidate
queue; it validates before committing; and the guard refuses a capped run and a file the build would
refuse. The YAML is read as text (stdlib only, like the pipeline).
"""

import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.repo_hygiene

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
LINK = (WORKFLOWS / "link-health.yml").read_text(encoding="utf-8")
PUBLIC = {"data/curated/systems/source_link_health.json",
          "data/curated/global_impacts/link_health.json",
          "data/curated/theatre_link_health.json"}

spec = importlib.util.spec_from_file_location("link_health_guard", ROOT / "scripts" / "link_health_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def _code(text):
    """The workflow without its comments, so a rule stated in prose is not mistaken for a command."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _on_block(text):
    m = re.search(r"(?ms)^on:\s*\n(.*?)(?=^\S)", text)
    assert m, "no top-level on: block"
    return m.group(1)


def test_it_runs_weekly_and_on_demand():
    on = _on_block(_code(LINK))
    assert re.search(r"^\s+schedule:\s*$", on, re.M)
    cron = re.search(r'cron:\s*"([^"]+)"', on)
    assert cron, "no cron line"
    fields = cron.group(1).split()
    assert len(fields) == 5 and fields[4] not in ("*",), "the schedule must be weekly, not daily"
    assert re.search(r"^\s+workflow_dispatch:", on, re.M)


def test_it_never_removes_a_file():
    code = _code(LINK)
    assert "git rm" not in code
    assert not re.search(r"\brm\s+-", code)


def test_it_commits_only_the_three_public_link_health_files():
    adds = [line for line in _code(LINK).splitlines() if re.search(r"\bgit add\b", line)]
    assert adds, "no git add: the test would pass vacuously"
    for line in adds:
        assert "data/candidates" not in line
        paths = set(line.split("--", 1)[1].split()) if "--" in line else set()
        assert paths == PUBLIC, line
    assert "git add -A" not in LINK and "git add ." not in LINK and "git commit -a" not in LINK


def test_it_runs_the_three_checks_in_order_with_a_bounded_cap_and_validates_before_committing():
    code = _code(LINK)
    country = code.index("python scripts/check_source_links.py\n")
    impacts = code.index("check_source_links.py --impacts")
    theatre = code.index("check_source_links.py --theatre")
    assert country < impacts < theatre
    cap = re.search(r'EDM_LINK_MAX_REQUESTS:\s*"(\d+)"', code)
    assert cap and 0 < int(cap.group(1)) <= 1500
    assert code.index("link_health_guard.py preflight") < country
    validate = code.index("link_health_guard.py validate")
    assert theatre < validate < code.index("git commit")


def test_it_is_not_part_of_the_publication_build():
    code = _code(LINK)
    assert "pipeline.run" not in code and "staging_paths" not in code
    # The daily refresh and CI never run the link check.
    for name in ("refresh.yml", "ci.yml"):
        assert "check_source_links" not in (WORKFLOWS / name).read_text(encoding="utf-8"), name
    assert re.search(r"(?m)^concurrency:\s*\n\s+group:\s*link-health", LINK)


def test_the_preflight_refuses_a_corpus_larger_than_the_cap():
    assert guard.preflight_problems({"impact_layer": 610, "theatre": 150}, 900) == []
    problems = guard.preflight_problems({"impact_layer": 610, "theatre": 150}, 600)
    assert len(problems) == 1 and "impact_layer" in problems[0]


def test_the_preflight_counts_match_the_checker():
    lc = guard.checker()
    counts = guard.address_counts(lc)
    assert set(counts) == {"country_systems", "impact_layer", "theatre"}
    assert all(n > 0 for n in counts.values())


def test_the_theatre_file_may_name_only_served_citations_and_known_states():
    lc = guard.checker()
    cited = ["https://news.example/a", "https://news.example/b"]
    vocab = lc.impact_states()
    ok = {"link_states": {cited[0]: "reachable", cited[1]: "deleted"}}
    assert guard.theatre_problems(ok, cited, vocab) == []
    bad = {"link_states": {cited[0]: "unchecked", "https://withdrawn.example/x": "dead", cited[1]: "fine"}}
    problems = guard.theatre_problems(bad, cited, vocab)
    assert len(problems) == 3


def test_validate_passes_on_the_committed_files_without_the_impact_gate():
    # The impact gate needs the Natural Earth cache; its link-state rule is pinned by the build's own
    # tests (test_iteration22_round2). Here: the file-level checks on what is committed.
    assert guard.validate_problems(impact_gate=None) == []


def test_validate_runs_the_impact_gate_by_default():
    import inspect
    assert inspect.signature(guard.validate_problems).parameters["impact_gate"].default is guard.impact_gate_problems
    calls = []
    guard.validate_problems(impact_gate=lambda: calls.append(1) or ["x"])
    assert calls == [1]


def test_the_public_list_in_the_guard_is_the_workflows():
    assert set(guard.PUBLIC_FILES) == PUBLIC
