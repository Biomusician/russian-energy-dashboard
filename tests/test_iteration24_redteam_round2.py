"""Iteration 24 red team, second round: the build ledger, What's New, recovery and coverage.

Each test here failed on the code before its fix. The payload tests read the committed
data/processed files, which the lead rebuilds after merging; where a payload predates these fixes
they skip with the reason, keyed on a field the fixes added, never on a defect's own text.

  PV-03 / AN-01  fingerprints that cannot be compared served "separable"; citation corrections
                 beside a moved index were the only visible reason it moved.
  AN-02          a record shown before, held and published again was listed as a research find.
  RE-01          every partial restart reached a "service restored" stage and distribution.
  RE-05          a class median pooled evidence families ("Refining 47d", a reconstitution and
                 three unit restarts).
  RE-07          primary_unit_offline read as facility reconstitution; throughput and capacity
                 restored read as "a specific unit restarted".
  RE-08          "modelled" read as "no source reported anything".
  PV-04          home-page citations and late sole citations never reached parser_warnings.
  PV-08          the reviewer-opened count exceeded the published sources on ordinary records.
  RE-10          an effect's as_of_date predated the article it cites.
  AN-03 / AN-07  nothing said how much of the headline rests on unbenchmarked events; Help's
                 coverage line dropped the benchmark window.
  AN-08          two definitions of the ESDI left out its transmission event-count part.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from pipeline import build_index as B
from pipeline import build_systems, diff_builds, fetch_wikipedia as FW, horizon_sensitivity
from pipeline import lifecycle, recovery, run
from pipeline import whats_new as W
from tests import test_whats_new as T

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"


def _json(name):
    return json.loads((PROCESSED / name).read_text(encoding="utf-8"))


def _predates():
    """A payload built before this round: it carries no modelled_with_unscored_recovery_report."""
    return "modelled_with_unscored_recovery_report" not in _json("snapshot.json")["recovery_stats"]


PREDATES = "payload predates the iteration-24 second-round fixes; the lead rebuilds after merging"


# ------------------------------------------------------------------ PV-03 / AN-01: the ledger

def _snap(as_of, esdi, groups):
    s = T._snap(as_of, esdi)
    s["build_inputs"] = {"groups": dict(groups)}
    return s


def _src_change(cat="source_revised", iid="omsk-refinery:2026-10-08"):
    return {"category": cat, "nature": "data", "record_class": "correction", "id": iid}


def _incidents(date, publisher):
    return [{"incident_id": "omsk-refinery:2026-10-08", "asset_id": "omsk-refinery", "asset_name": "Omsk",
             "date": date, "cause": "kinetic_strike", "confidence": "probable",
             "sources": [{"url": "https://news.example/a", "publisher": publisher, "date": "8 October 2026"}]}]


def test_fingerprints_that_cannot_be_compared_are_never_served_as_separable():
    old = _snap("2026-11-30", 4.99, {"incident_corpus": "x"})                    # no scoring_code group
    new = _snap("2026-12-01", 4.91, {"incident_corpus": "y", "scoring_code": "z"})
    led = diff_builds.diff(old, new, _incidents("2026-10-08", "Old"), _incidents("2026-10-08", "New"), [], [])
    assert led["input_fingerprints_comparable"] is False
    assert [c["category"] for c in led["changes"]] == ["source_revised"]
    assert led["attribution_separable"] is False
    assert led["non_separable_reason"].startswith("The two builds' input fingerprints cannot be compared")
    assert all(not r["attribution_exact"] for r in led["facility_attribution"])
    assert all("cannot be compared" in r["non_additive_reason"] for r in led["facility_attribution"])
    # A comparable pair with no measurement change stays separable.
    same = diff_builds.diff(_snap("2026-11-30", 4.99, {"scoring_code": "z"}), _snap("2026-12-01", 4.91, {"scoring_code": "z"}),
                            _incidents("2026-10-08", "Old"), _incidents("2026-10-08", "New"), [], [])
    assert same["attribution_separable"] is True and same["non_separable_reason"] is None


def test_only_citation_rows_beside_a_moved_index_say_they_do_not_enter_it():
    led = diff_builds.diff(_snap("2026-11-30", 4.99, {"scoring_code": "z"}), _snap("2026-12-01", 4.91, {"scoring_code": "z"}),
                           _incidents("2026-10-08", "Old"), _incidents("2026-10-08", "New"), [], [])
    assert led["changes_enter_index"] is False
    assert led["inert_changes_note"] == diff_builds.INERT_CHANGES_NOTE
    (row,) = W.theatre_changes(led)
    assert row["category"] == "data_correction"
    assert diff_builds.INERT_CHANGES_NOTE in row["notes"]
    assert "time decay" in diff_builds.INERT_CHANGES_NOTE and "enters the index" in diff_builds.INERT_CHANGES_NOTE


def test_a_row_that_can_move_the_index_gets_no_inert_note():
    rows = [_src_change(), {"category": "incident_revised", "nature": "data", "record_class": "correction", "id": "x"}]
    assert diff_builds.changes_enter_index(rows) is True
    assert diff_builds.changes_enter_index([_src_change(), {"category": "incident_corpus_changed"}]) is False
    assert diff_builds.changes_enter_index([{"category": "incident_corpus_changed"}]) is True
    assert diff_builds.changes_enter_index([]) is None
    led = {"changes": rows, "esdi_delta": -0.08, "input_fingerprints_comparable": True}
    for c in W.theatre_changes(led):
        assert diff_builds.INERT_CHANGES_NOTE not in c["notes"]
    # An unmoved index needs no note either.
    led = diff_builds.diff(_snap("2026-11-30", 4.99, {"scoring_code": "z"}), _snap("2026-12-01", 4.99, {"scoring_code": "z"}),
                           _incidents("2026-10-08", "Old"), _incidents("2026-10-08", "New"), [], [])
    assert led["inert_changes_note"] is None
    assert diff_builds.INERT_CHANGES_NOTE not in json.dumps(W.theatre_changes(led))


def test_whats_new_says_which_reason_makes_the_index_inseparable():
    old = _snap("2026-11-30", 4.99, {"incident_corpus": "x"})
    new = _snap("2026-12-01", 4.91, {"incident_corpus": "y", "scoring_code": "z"})
    led = diff_builds.diff(old, new, _incidents("2026-10-08", "Old"), _incidents("2026-10-08", "New"), [], [])
    panel = W.derive(T._state(), T._state(), led, T.CMP)
    theatre = next(r for r in panel["systems"] if r["system_id"] == "ru")
    assert theatre["index"]["separable"] is False and theatre["index"]["fingerprints_comparable"] is False


def test_the_served_ledger_is_never_separable_without_comparable_fingerprints():
    led = _json("build_changes.json")
    if "changes_enter_index" not in led:
        pytest.skip(PREDATES)
    if led.get("input_fingerprints_comparable") is False and not led.get("unavailable_reason"):
        assert led["attribution_separable"] is False


# ------------------------------------------------------------------ AN-02: held and published again

def _country(events):
    return {"system": {"id": "us"}, "events": {"events": events}}


def _event(eid, date="2024-09-26", figure=1323821, **over):
    e = {"event_id": eid, "date": date, "date_precision": "day", "region_name": "Florida", "asset_class": "system_wide",
         "capacity_affected": {"value": figure}, "sources": [{"url": "https://www.energy.gov/x"}]}
    e.update(over)
    return e


def test_a_record_shown_before_and_held_is_not_listed_as_a_research_find():
    held = _event("us-2024-09-26-helene", figure=1690000)
    back = _event("us-2024-09-26-helene")
    new = _event("us-2025-01-01-new", date="2025-01-01")
    earlier = {"us-2024-09-26-helene": {"shown_until": "2026-11-15", "record": held}}
    rows = W._record_changes([], [back, new], "2026-11-30", False, {}, earlier)
    added = rows[0]
    assert added["category"] == "records_added" and added["includes_returned"] is True and added["all_returned"] is False
    by_id = {it["record_id"]: it for it in added["items"]}
    assert by_id["us-2024-09-26-helene"]["returned"] == {"shown_until": "2026-11-15", "fields": ["reported figure"]}
    assert "returned" not in by_id["us-2025-01-01-new"]
    # Under the campaign rule nothing about which record came back, or what changed, is said.
    rows = W._record_changes([], [back], "2026-11-30", True, {}, earlier)
    assert "returned" not in json.dumps(rows) and "includes_returned" not in rows[0]


def test_earlier_records_walks_older_served_builds_newest_first():
    prev = {"systems": {"us": _country([])}}
    curr = {"systems": {"us": _country([_event("a"), _event("b")])}}
    store = {
        ("c2", "systems/us/events.json"): {"events": [_event("a", figure=1)]},
        ("c2", "snapshot.json"): {"as_of": "2026-11-20"},
        ("c1", "systems/us/events.json"): {"events": [_event("a", figure=2), _event("b")]},
        ("c1", "snapshot.json"): {"as_of": "2026-11-15"},
    }
    found = W.earlier_records(prev, curr, ["c2", "c1"], lambda sha, rel: store.get((sha, rel)))
    assert found["us"]["a"]["shown_until"] == "2026-11-20" and found["us"]["a"]["record"]["capacity_affected"]["value"] == 1
    assert found["us"]["b"]["shown_until"] == "2026-11-15"
    assert W.earlier_records(prev, curr, [], lambda *_: None) == {}


# ------------------------------------------------------------------ RE-01 / RE-07: evidence families

def test_a_partial_restart_is_its_own_family_whatever_its_kind():
    for kind in ("partial_operations_resumed", "grid_reenergised", "partial_throughput_resumed", "loadings_resumed",
                 "unit_restarted", None):
        assert recovery.evidence_family("partial_restart", kind) == "partial_operations", kind
    assert recovery.evidence_family("partial_restart", "flow_rerouted") == "flow_rerouting"


def test_only_a_full_reconstitution_status_is_facility_reconstitution():
    assert recovery.evidence_family("partial_restart", "primary_unit_offline") != "facility_reconstitution"
    assert recovery.evidence_family("substantially_restored", "primary_unit_offline") == "unknown"
    for kind in ("unit_rebuilt", "substation_rebuilt", "transformer_replaced"):
        assert recovery.evidence_family("substantially_restored", kind) != "facility_reconstitution"
    assert recovery.evidence_family("fully_reconstituted", "unit_restarted") == "facility_reconstitution"
    # Output or throughput back is the service, not a named unit.
    assert recovery.evidence_family("substantially_restored", "throughput_restored") == "service_restoration"
    assert recovery.evidence_family("substantially_restored", "capacity_restored") == "service_restoration"
    assert recovery.evidence_family("substantially_restored", "unit_restarted") == "unit_restart"


def _lc(status="partial_restart", family="service_restoration", partial="2026-06-05"):
    import datetime as dt
    inc = {"incident_id": "lc1", "asset_id": "a-lc1", "asset_name": "T", "asset_class": "substation",
           "region_code": "RU-X", "date": "2026-06-01", "date_precision": "day", "cause": "uav_strike",
           "confidence": "confirmed", "status": "damaged"}
    event = {"incident_id": "lc1", "episode_id": "lc1", "asset_class": "substation", "incident_date": "2026-06-01",
             "evidence_date": partial, "evidence_date_kind": "partial_restart", "evidence_family": family,
             "recovery_status": status, "scoring_evidence_kind": "modelled", "observed_days": None,
             "sources": [{"url": "https://example.org/r"}], "what_source_establishes": "x"}
    record = {"recovery_status": status, "evidence_family": family, "partial_operations_resumed_at": partial,
              "what_source_establishes": "x", "sources": [{"url": "https://example.org/r"}]}
    timeline = [dt.date(2026, 6, 1) + dt.timedelta(days=7 * i) for i in range(4)]
    return lifecycle.build([inc], {"lc1": record}, [event], timeline, weight_fn=lambda *a: 0.5,
                           trace_fn=lambda *a: {"initial_impairment": 0.75, "half_life_days": 50.0,
                                                "half_life_kind": "modelled"})


def test_a_partial_restart_never_reaches_a_restoration_stage_or_distribution():
    out = _lc()
    (e,) = out["episodes"]
    stages = [m["stage"] for m in e["milestones"]]
    assert stages == ["disruption", "partial_operations_resumed"]
    assert e["evidence_family"] == "partial_operations" and e["duration_end"] == "partial_operations_resumed"
    assert e["duration_days"] == 4
    assert set(out["distributions"]["by_class_family"]) == {"substation|partial_operations"}
    assert "service_restoration" not in out["distributions"]["by_family"]
    # A substantially restored record with a partial date still reaches its own stage.
    stages = [m["stage"] for m in _lc(status="substantially_restored")["episodes"][0]["milestones"]]
    assert stages == ["disruption", "partial_operations_resumed", "service_restoration"]


def test_no_served_partial_restart_episode_reaches_a_restoration():
    if _predates():
        pytest.skip(PREDATES)
    lc = _json("recovery_lifecycle.json")
    bad = [e["episode_id"] for e in lc["episodes"] if e["recovery_status"] == "partial_restart"
           and ({m["stage"] for m in e["milestones"]} & {"service_restoration", "unit_restart", "physical_reconstitution"}
                or e["duration_end"] in ("service_restoration", "unit_restart", "physical_reconstitution"))]
    assert bad == []
    partial_ids = {e["incident_id"] for e in lc["episodes"] if e["recovery_status"] == "partial_restart"}
    assert partial_ids


# ------------------------------------------------------------------ RE-05: class medians

def _inc(iid, cls="refinery"):
    return {"incident_id": iid, "episode_id": iid, "asset_class": cls, "asset_id": f"a-{iid}", "date": "2026-01-10",
            "region_code": "RU-X", "confidence": "confirmed", "cause": "uav_strike", "status": "damaged"}


def _rec(status, kind, days):
    return {"recovery_status": status, "recovery_kind": kind, "source_confidence": "high",
            "observed_date": "2026-03-01", "observed_days": days,
            "evidence_family": recovery.evidence_family(status, kind)}


def test_a_class_median_never_mixes_evidence_families():
    incidents = [_inc(x) for x in ("a", "b", "c", "d")]
    recs = {"a": _rec("substantially_restored", "unit_restarted", 7),
            "b": _rec("substantially_restored", "unit_restarted", 22),
            "c": _rec("substantially_restored", "unit_restarted", 72),
            "d": _rec("fully_reconstituted", "primary_unit_repaired", 98)}
    rs = B._recovery_stats([], incidents, recs, {})
    ref = rs["by_sector"]["refining"]
    assert ref["mixed_evidence_families"] is True
    assert ref["median_observed_restoration_days"] is None and "refining" not in rs["sector_medians"]
    assert ref["observed_restoration_by_family"] == {"facility_reconstitution": [98], "unit_restart": [7, 22, 72]}
    assert ref["median_by_family"] == {"unit_restart": 22} and rs["sector_family_medians"] == {"refining": {"unit_restart": 22}}
    # One family: the class median stands, and says which family it is.
    rs = B._recovery_stats([], incidents[:3], {k: recs[k] for k in "abc"}, {})
    ref = rs["by_sector"]["refining"]
    assert ref["median_observed_restoration_days"] == 22 and ref["median_evidence_family"] == "unit_restart"


def test_no_served_class_median_mixes_evidence_families():
    if _predates():
        pytest.skip(PREDATES)
    rs = _json("snapshot.json")["recovery_stats"]
    for sector, m in rs["by_sector"].items():
        if m["median_observed_restoration_days"] is not None:
            assert len(m["observed_restoration_by_family"]) == 1, sector
            assert m["mixed_evidence_families"] is False, sector


# ------------------------------------------------------------------ RE-08: what "modelled" means

def test_modelled_says_what_drives_the_decay_and_counts_the_shown_reports():
    note = horizon_sensitivity._reach({"modelled": 48}, 5)
    assert "none has observed" not in note
    assert "for none does an observed restoration or a sourced estimate drive the decay" in note
    assert "5 of them carry a partial-restart or undated restoration report that is shown" in note
    live = [{"recovery": {"scoring_evidence_kind": "modelled", "recovery_status": s, "resolved": False,
                          "impairment_age_days": 10}} for s in ("impaired", "partial_restart", "substantially_restored")]
    assert B._recovery_stats(live, [], {}, {})["modelled_with_unscored_recovery_report"] == 2


def test_the_served_horizon_note_counts_the_shown_reports():
    if _predates():
        pytest.skip(PREDATES)
    snap = _json("snapshot.json")
    n = snap["recovery_stats"]["modelled_with_unscored_recovery_report"]
    live = [x for x in snap["live_disruptions"] if x["recovery"]["scoring_evidence_kind"] == "modelled"
            and x["recovery"]["recovery_status"] not in ("impaired", "unknown", None)]
    assert n == len(live)
    if n:
        assert f"{n} of them carry a partial-restart" in snap["recovery_horizon_sensitivity"]["note"]


# ------------------------------------------------------------------ PV-04: weak strike-table citations

def test_a_home_page_citation_and_a_late_sole_citation_reach_parser_warnings():
    salavat = {"date": "2025-09-18", "confidence": "confirmed", "sources": [
        {"url": "https://kyivindependent.com/ukraine-struck-russian-oil-facilities/", "date": "18 September 2025"},
        {"url": "https://euromaidanpress.com/", "date": "18 September 2025"}]}
    w = FW.citation_warnings("Gazprom Neftekhim Salavat", salavat)
    assert w == ["Gazprom Neftekhim Salavat 2025-09-18: a citation is a publisher's home page (euromaidanpress.com), "
                 "not an article; it is still counted as an outlet toward occurrence confidence"]
    ryazan = {"date": "2025-01-24", "sources": [{"url": "https://newsukraine.rbc.ua/news/x.html", "date": "23 October 2025"}]}
    (w,) = FW.citation_warnings("Ryazan refinery", ryazan)
    assert "only citation is dated 2025-10-23" in w and "more than 30 days after" in w
    # Inside 30 days, an undated citation, or a second citation: no flag, and no guess.
    assert FW.citation_warnings("X", {"date": "2025-01-24", "sources": [{"url": "https://a.example/x", "date": "20 February 2025"}]}) == []
    assert FW.citation_warnings("X", {"date": "2025-01-24", "sources": [{"url": "https://a.example/x", "date": None}]}) == []
    assert FW.citation_warnings("X", {"date": "2025-01-24", "sources": [
        {"url": "https://a.example/x", "date": "23 October 2025"}, {"url": "https://b.example/y", "date": "24 January 2025"}]}) == []
    # The flag changes nothing it flags.
    assert FW._confidence(salavat["sources"]) == "confirmed"


def test_the_flags_reach_the_builds_warnings(monkeypatch):
    row = ("| Synthetic Refinery || Moscow || Synthetic Operator || 5.0 || 987654 || "
           "{{dts|2025-01-24}},<ref>{{cite web|url=https://synthetic.example/|title=t|work=W|date=23 October 2025}}</ref>\n")
    table = ('{| class="wikitable"\n! Facility !! Region !! Operator !! Capacity by Mtpa !! Distance (km) !! '
             "Date of strike(s)\n|-\n" + row + "|}\n")
    wikitext = "Intro.\n" + FW.SECTION_HEADING + " ==\n" + table + "\nText.\n" + table + "\n== Next ==\n"
    monkeypatch.setattr(FW, "load_wikitext", lambda as_of=None, max_age_hours=12: (wikitext, 1))
    monkeypatch.setattr(FW, "log", lambda *a, **k: None)
    _facilities, incidents, warnings, _ = FW.build()
    assert any("home page (synthetic.example)" in w for w in warnings), warnings
    assert any("only citation is dated 2025-10-23" in w for w in warnings), warnings
    assert all(i["confidence"] == "probable" for i in incidents)
    assert "987654" not in json.dumps([incidents, warnings]), "the distance column was read"


# ------------------------------------------------------------------ PV-08: opened never exceeds published

def _import():
    spec = importlib.util.spec_from_file_location("imp", ROOT / "scripts" / "import_candidates.py")
    imp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imp)
    return imp


def test_the_reviewer_opened_count_never_exceeds_the_published_sources():
    imp = _import()
    base = {"candidate_id": "us-x", "geography_precision": "admin1", "admin1_code": "US-TX", "date": "2026-01-01",
            "asset_class": "refinery", "cause": "technical", "summary": "s",
            "sources": [{"url": "https://example.org/a", "opened": True}],
            "independent_review": {"completed": "2026-10-31", "disposition": "corrected", "sources_opened": 4}}
    ev = imp.to_event("us", base)
    assert ev["review"]["sources_opened_by_reviewer"] == 1 == len(ev["sources"])
    # The build caps a record imported before the fix, and leaves a count within the sources alone.
    assert build_systems._opened_within_sources({"sources_opened_by_reviewer": 5}, 2)["sources_opened_by_reviewer"] == 2
    assert build_systems._opened_within_sources({"sources_opened_by_reviewer": 1}, 2)["sources_opened_by_reviewer"] == 1
    assert build_systems._opened_within_sources(None, 2) is None


def test_no_served_country_record_claims_more_pages_opened_than_it_shows():
    if _predates():
        pytest.skip(PREDATES)
    over = []
    for path in (PROCESSED / "systems").glob("*/events.json"):
        for e in json.loads(path.read_text(encoding="utf-8"))["events"]:
            n = (e.get("review") or {}).get("sources_opened_by_reviewer")
            if isinstance(n, int) and n > len(e["sources"]):
                over.append(e["event_id"])
    assert over == []


# ------------------------------------------------------------------ RE-10: an effect's report date

def test_an_effect_dated_before_the_report_it_cites_is_refused():
    row = {"incident_id": "x:2026-06-02", "as_of_date": "2026-06-10",
           "value_text": "Ukrainska Pravda (22 Aug 2026): a June 2026 drone attack caused a suspension."}
    (p,) = recovery.effect_report_date_problems([row])
    assert "2026-06-10" in p and "2026-08-22" in p
    assert recovery.effect_report_date_problems([{**row, "as_of_date": "2026-08-22"}]) == []
    # A later as_of (an updated article), no stated date, or a date outside the lead parenthesis: no refusal.
    assert recovery.effect_report_date_problems([{**row, "value_text": "Kyiv Independent (21 May 2026, updated 26 May): x",
                                                  "as_of_date": "2026-05-26"}]) == []
    assert recovery.effect_report_date_problems([{**row, "value_text": "Reuters (via Moscow Times): as of 20 May 2026"}]) == []
    assert recovery.stated_report_date("Moscow Times (17 Jul 2024): x").isoformat() == "2024-07-17"


def test_every_curated_effect_is_dated_no_earlier_than_its_report():
    from pipeline.util import read_csv
    rows = read_csv(ROOT / "data" / "curated" / "effects.csv")
    assert recovery.effect_report_date_problems(rows) == []
    novo = [r for r in rows if r["incident_id"] == "novokuibyshevsk-refinery:2026-06-02"]
    assert [r["as_of_date"] for r in novo] == ["2026-08-22"]


def test_the_build_refuses_an_effect_dated_before_its_report(tmp_path, monkeypatch):
    src = (ROOT / "data" / "curated" / "effects.csv").read_text(encoding="utf-8")
    bad = src.replace(",2026-08-22,\"Ukrainska Pravda (22 Aug 2026)", ",2026-06-10,\"Ukrainska Pravda (22 Aug 2026)")
    assert bad != src
    (tmp_path / "effects.csv").write_text(bad, encoding="utf-8")
    monkeypatch.setattr(run, "CURATED", tmp_path)
    with pytest.raises(ValueError, match="earlier than the publication date"):
        run.load_effects(set())


# ------------------------------------------------------------------ AN-03 / AN-07: coverage

def _expl():
    return {"headline": {"contributions": [
        {"sector": "refining", "included": True, "raw_effective_weight": 0.5},
        {"sector": "transmission", "included": True, "raw_effective_weight": 0.25},
        {"sector": "gas", "included": False, "raw_effective_weight": None}]},
        "sectors": {
            "refining": {"contributing": [{"driving_incident_id": "late", "raw_sector_points": 8.0},
                                          {"driving_incident_id": "early", "raw_sector_points": 2.0}]},
            "transmission": {"contributing": [{"driving_incident_id": "nodate", "raw_sector_points": 4.0}]}}}


def test_the_share_of_the_headline_after_the_benchmark_window_is_computed_from_the_decomposition():
    incidents = [{"incident_id": "late", "date": "2026-10-08"}, {"incident_id": "early", "date": "2026-06-30"}]
    h = run.headline_after_window({"explanations": _expl()}, incidents, "2026-06-30")
    assert (h["index_points_after"], h["index_points_within"], h["index_points_unmatched"]) == (4.0, 1.0, 1.0)
    assert h["share"] == round(4.0 / 6.0, 2) and h["window_end"] == "2026-06-30"
    assert run.headline_after_window({"explanations": _expl()}, incidents, None) is None
    assert run.newest_event_date(incidents + [{"incident_id": "f", "date": "2026-12-05"}], "2026-12-01") == "2026-10-08"


def test_the_served_coverage_states_what_the_ratio_can_speak_for():
    if _predates():
        pytest.skip(PREDATES)
    snap = _json("snapshot.json")
    cov = snap["coverage"]
    h = cov["headline_after_window"]
    assert h["window_end"] == cov["numerator_window_end"]
    assert abs(h["index_points_after"] + h["index_points_within"] + h["index_points_unmatched"] - snap["esdi"]) < 0.05
    incidents = _json("incidents.json")
    assert cov["newest_event_date"] == max(i["date"] for i in incidents if i["date"][:10] <= snap["as_of"])
    facts = _json("global/help_facts.json")["theatre"]["coverage"]
    for key in ("numerator_window_end", "enumerated_after_window"):
        assert facts[key] == cov["oil_benchmark"][key]
    assert facts["headline_after_window"] == h and facts["newest_event_date"] == cov["newest_event_date"]
    assert facts["incidents_capacity_applicable"] == snap["capacity_measurement_audit"]["applicable_events"]


def test_help_and_methodology_word_the_unbenchmarked_share_from_served_figures():
    help_derived = (ROOT / "web" / "src" / "global" / "help" / "HelpDerived.tsx").read_text(encoding="utf-8")
    meth = (ROOT / "web" / "src" / "components" / "Methodology.tsx").read_text(encoding="utf-8")
    ribbon = (ROOT / "web" / "src" / "components" / "Ribbon.tsx").read_text(encoding="utf-8")
    for text in (help_derived, meth, ribbon):
        assert re.search(r"unbenchmarked(Label|Short|Title)\(", text) and "headline_after_window" in text
    assert "numerator_window_end" in help_derived and "enumerated_after_window" in help_derived
    # No figure typed by hand: the label takes everything from its arguments.
    assert not re.search(r"\b95%|\b4\.68\b|10 Oct 2026", help_derived + meth + ribbon)


# ------------------------------------------------------------------ AN-08: what the headline measures

def _headline_scale():
    ts = (ROOT / "web" / "src" / "briefing.ts").read_text(encoding="utf-8")
    share = re.search(r'HEADLINE_SHARE = "([^"]+)"', ts).group(1)
    weighting = re.search(r'HEADLINE_WEIGHTING = "([^"]+)"', ts).group(1)
    return f"{share}, {weighting}"


def test_every_definition_of_the_headline_names_its_transmission_part():
    scale = _headline_scale()
    assert "plus a transmission event count" in scale
    meaning = build_systems.THEATRE_HEADLINE_MEANING
    assert meaning == scale[0].upper() + scale[1:] + "; not measured loss."
    content = (ROOT / "web" / "src" / "global" / "help" / "content.ts").read_text(encoding="utf-8")
    esdi = re.search(r'id: "esdi",\s*(?://[^\n]*\n\s*)*answer: "([^"]+)"', content).group(1)
    assert scale in esdi, esdi
    assert "showing how much tracked energy capacity" not in esdi


def test_the_served_manifest_carries_the_full_headline_meaning():
    manifest = _json("global/manifest.json")
    ru = next(s for s in manifest["systems"] if s["id"] == "ru")
    if "plus a transmission event count" not in ru["headline"]["meaning"] and _predates():
        pytest.skip(PREDATES)
    assert ru["headline"]["meaning"] == build_systems.THEATRE_HEADLINE_MEANING
