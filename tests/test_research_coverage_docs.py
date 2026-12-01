"""The two research-coverage pages say what the curated research logs say.

docs/GULF_RESEARCH_COVERAGE.md described the iteration-19 pass for five iterations after two
continuation passes had changed sixteen lanes, and docs/GLOBAL_RESEARCH_COVERAGE.md listed as
"stopped by a search cap" lanes that had since run in full or turned out blocked (iteration-24
coverage matrix). Both pages now list lanes by name under the reader's state, and these tests
recompute every cell from the logs: a pass logged without updating the page fails here, not in a
reader's hands.

repo_hygiene: it checks prose against curated files; the daily refresh never waits on it.
"""
import json
from pathlib import Path

import pytest

from pipeline import build_systems as B
from pipeline import systems

pytestmark = pytest.mark.repo_hygiene

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

# The reader terms, as web/src/global/laneCoverage.ts defines them (GLOBAL_METHODOLOGY, "Reader terms").
TERM_STATE = {
    "Every published item read": "universe_searched",
    "Searched through the publisher's latest release": "current_through_latest_release",
    "Planned searches run (not exhaustive)": "declared_query_set_run",
    "Partly searched": "partially_searched",
    "Source unavailable": "blocked_by_source",
    "Stopped at this site's search limit": "stopped_by_search_limit",
    "Not started": "not_started",
}
NAME_ID = {s["name"]: s["id"] for s in systems.SYSTEMS}


def _newest_systematic(cc):
    """The pass the country page reads lanes from (build_systems.data_quality)."""
    log = json.loads((ROOT / "data" / "curated" / "systems" / cc / "research_log.json").read_text(encoding="utf-8"))
    passes = [p for p in log["passes"] if p["kind"] == "systematic"]
    return max(enumerate(passes), key=lambda ix: (ix[1]["date"], ix[0]))[1]


def _tables(text):
    """Every markdown table in the text, as (header cells, [row cells])."""
    out, rows = [], []
    for line in text.splitlines() + [""]:
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif rows:
            out.append((rows[0], [r for r in rows[2:]]))
            rows = []
    return out


def _lane_table(doc):
    tables = [t for t in _tables((DOCS / doc).read_text(encoding="utf-8"))
              if t[0][0] == "System" and set(t[0]) & set(TERM_STATE)]
    assert len(tables) == 1, f"{doc}: expected one lane-state table"
    return tables[0]


def _lanes(cell):
    return set() if cell == "none" else {x.strip() for x in cell.split(",")}


@pytest.mark.parametrize("doc,members", [
    ("GULF_RESEARCH_COVERAGE.md", systems.GROUPS["gulf_littoral"]["members"]),
    ("GLOBAL_RESEARCH_COVERAGE.md", tuple(c for c in systems.COUNTRY_SYSTEMS
                                          if c not in systems.GROUPS["gulf_littoral"]["members"])),
])
def test_every_lane_is_listed_under_the_state_its_log_gives_it(doc, members):
    header, rows = _lane_table(doc)
    by_system = {NAME_ID[r[0]]: r for r in rows}
    assert set(by_system) == set(members), doc
    term_cols = [(i, TERM_STATE[h]) for i, h in enumerate(header) if h in TERM_STATE]
    for cc, row in by_system.items():
        newest = _newest_systematic(cc)
        actual = {}
        for lane in newest["lanes"]:
            actual.setdefault(B.lane_summary_state(lane), set()).add(lane["lane"])
        shown = {state: _lanes(row[i]) for i, state in term_cols}
        # A state with lanes must have a column; a column lists exactly that state's lanes.
        assert set(actual) <= set(shown), (doc, cc, sorted(set(actual) - set(shown)))
        for state, listed in shown.items():
            assert listed == actual.get(state, set()), (doc, cc, state, sorted(listed), sorted(actual.get(state, set())))
        if "Last systematic pass" in header:
            assert row[header.index("Last systematic pass")] == newest["date"], (doc, cc)


def test_the_gulf_language_table_names_every_lane_short_of_a_required_language():
    tables = [t for t in _tables((DOCS / "GULF_RESEARCH_COVERAGE.md").read_text(encoding="utf-8"))
              if t[0][:2] == ["System", "Languages the plan requires"]]
    assert len(tables) == 1
    header, rows = tables[0]
    short_col = header.index("Lanes that did not run in every required language")
    for row in rows:
        cc = NAME_ID[row[0]]
        lanes = _newest_systematic(cc)["lanes"]
        required = sorted({x for lane in lanes for x in lane.get("languages_required") or []})
        short = {lane["lane"] for lane in lanes
                 if not set(lane.get("languages_required") or []) <= set(lane.get("languages_executed") or [])}
        assert _lanes(row[1]) == set(required), (cc, row[1], required)
        assert _lanes(row[short_col]) == short, (cc, row[short_col], sorted(short))
