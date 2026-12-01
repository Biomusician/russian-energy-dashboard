"""Iteration 24: data fidelity. Tests for behaviour added this iteration, grouped by area."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LC = _load("check_source_links")


# --------------------------------------------------------------------------
# Theatre link health (its citations had never been checked)
# --------------------------------------------------------------------------

def test_the_theatre_check_covers_every_published_theatre_citation():
    incidents = json.loads((ROOT / "data" / "processed" / "incidents.json").read_text(encoding="utf-8"))
    cited = {s["url"] for i in incidents for s in (i.get("sources") or []) if s.get("url")}
    assert set(LC.theatre_urls()) == cited and cited


def test_the_theatre_public_file_carries_states_only_in_the_impact_vocabulary():
    urls = ["https://a.example/1", "https://b.example/2", "https://c.example/3", "https://d.example/4"]
    results = {
        urls[0]: {"state": "reachable", "title": "SECRET TITLE", "hash": "abc", "final_url": "https://x"},
        urls[1]: {"state": "blocked"},
        urls[2]: {"state": "deleted"},
        "https://not-cited.example/": {"state": "dead"},
    }
    public = LC.theatre_public(results, urls)
    assert set(public) == {"checked", "note", "counts", "link_states"}
    assert public["link_states"] == {urls[0]: "reachable", urls[1]: "blocked", urls[2]: "deleted"}
    assert "https://not-cited.example/" not in public["link_states"]   # only published citations
    assert urls[3] not in public["link_states"]                        # never visited is absent, not a state
    text = json.dumps(public)
    assert "SECRET TITLE" not in text and "final_url" not in text and "abc" not in text
    assert set(public["link_states"].values()) <= set(LC.impact_states())
    assert "not that the page is gone" in public["note"]   # blocked is not dead


# --------------------------------------------------------------------------
# Recovery lifecycle durations (recovery-horizon study: two served day counts were wrong)
# --------------------------------------------------------------------------

def _lc(date="2026-06-01", precision="day", observed_date=None, observed_days=None, evidence_date="2026-06-10"):
    from pipeline import lifecycle
    import datetime as dt
    incident = {"incident_id": "lc1", "asset_id": "a-lc1", "asset_name": "Test Facility", "asset_class": "refinery",
                "region_code": "RU-X", "date": date, "date_precision": precision, "cause": "uav_strike",
                "confidence": "confirmed", "status": "damaged"}
    event = {"incident_id": "lc1", "episode_id": "lc1", "asset_id": "a-lc1", "asset_name": "Test Facility",
             "asset_class": "refinery", "sector": "refining", "region_code": "RU-X", "incident_date": date,
             "evidence_date": evidence_date, "evidence_date_kind": "partial", "evidence_family": "service_restoration",
             "recovery_status": "partial_restart", "scoring_evidence_kind": "observed",
             "observed_days": observed_days, "sources": [{"url": "https://example.org/r"}]}
    record = {"evidence_family": "service_restoration", "recovery_status": "partial_restart",
              "observed_date": observed_date, "observed_days": observed_days,
              "sources": [{"url": "https://example.org/r"}]}
    timeline = [dt.date(2026, 6, 1) + dt.timedelta(days=7 * i) for i in range(8)]
    out = lifecycle.build([incident], {"lc1": record}, [event], timeline,
                          weight_fn=lambda inc, when, rec: 0.5,
                          trace_fn=lambda inc, rec: {"initial_impairment": 0.75, "half_life_days": 54.0, "half_life_kind": "modelled"})
    return out["episodes"][0]


def test_a_day_precise_incident_still_gets_a_derived_duration():
    assert _lc()["duration_days"] == 9


def test_no_duration_is_counted_from_a_month_precision_incident_date():
    """'2025-08' was read as 1 August: a served 27 days for a flow resumed about a week after."""
    e = _lc(date="2026-06", precision="month")
    assert e["duration_days"] is None and e["duration_start"] is None


def test_a_count_the_curator_left_blank_is_not_derived():
    """An observed date with observed_days deliberately blank: the row says the day label misleads."""
    assert _lc(observed_date="2026-06-10", observed_days=None)["duration_days"] is None
    assert _lc(observed_date="2026-06-10", observed_days=9)["duration_days"] == 9


# --------------------------------------------------------------------------
# Refinery denominator: two refineries sharing a display name (refinery-basis study)
# --------------------------------------------------------------------------

def _refinery_build(monkeypatch, lines):
    from pipeline import fetch_refineries as F
    text = "===Russia in Europe===\n" + "\n".join(lines) + "\n==Next==\n"
    monkeypatch.setattr(F, "load_wikitext", lambda as_of=None, **kw: (text, 1))
    monkeypatch.setattr(F, "log", lambda *a, **k: None)
    refineries = F.build(as_of="2026-12-01")[0]
    return {r.get("canonical_id"): r for r in refineries}


TANECO_LINE = "* [[Nizhnekamsk]] Refinery ([[Tatneft]], TANEKO), {{cvt|150000|oilbbl/d}}"
TAIF_LINE = "* Nizhnekamsk Refinery (TAIF), {{cvt|143000|oilbbl/d}}"


def test_a_shared_refinery_name_keeps_the_operator_that_matches_whatever_the_order(monkeypatch):
    """First-wins kept TANECO's figure only because the article lists it first; reordered, TAIF's
    143,000 bbl/d would have become TANECO's capacity."""
    from pipeline import fetch_refineries as F
    for order in ([TANECO_LINE, TAIF_LINE], [TAIF_LINE, TANECO_LINE]):
        by_id = _refinery_build(monkeypatch, order)
        assert by_id["taneco"]["capacity_mtpa"] == round(150000 * F.BBL_PER_DAY_TO_MTPA, 3), order
        # TAIF-NK still comes from the curated supplement, once.
        assert by_id["taif-nk"]["capacity_mtpa"] == 8.5


# --------------------------------------------------------------------------
# Impact import: the country-queue reconcile window (XL-01)
# --------------------------------------------------------------------------

from tests import test_iteration22_impacts as T22  # noqa: E402  (its import fixtures)


def test_a_held_country_record_three_days_from_an_impact_candidate_still_blocks_it(tmp_path):
    """One record dates an incident from detection, the other from disclosure: a rejected Canadian
    utility ransomware event published through the impact layer three days off (iteration 24)."""
    held = T22._country_row("us-2026-02-17-synthetic-held-terminal", date="2026-02-17")
    paths = T22.make_queue(tmp_path, {"na": [T22.candidate(T22.USA)]}, country={"us": [held]})
    report = T22.run(paths)
    assert T22.curated_records(paths) == {}
    assert "reconcile with us" in T22.reasons(report, T22.USA)


def test_a_held_country_record_four_days_away_does_not_match_outside_cyber(tmp_path):
    held = T22._country_row("us-2026-02-18-synthetic-held-terminal", date="2026-02-18")
    paths = T22.make_queue(tmp_path, {"na": [T22.candidate(T22.USA)]}, country={"us": [held]})
    report = T22.run(paths)
    assert "reconcile with us" not in T22.reasons(report, T22.USA)


def test_a_cyber_pair_is_matched_across_a_disclosure_lag_of_weeks():
    I = T22.I
    record = {"date": "2025-04-01", "cause_family": "cyber", "domain": "energy", "sector": "electricity"}
    assert I.reconcile_days(record, {"cause": "cyber"}) == I.RECONCILE_DAYS_CYBER
    assert I.reconcile_days(record, {"cause": "technical"}) == I.RECONCILE_DAYS
    assert I.within_a_day("2025-04-01", "2025-04-28", days=I.reconcile_days(record, {"cause": "cyber"}))
    assert not I.within_a_day("2025-04-01", "2025-04-28", days=I.reconcile_days(record, {"cause": "technical"}))


def test_a_withdrawn_records_link_states_leave_the_link_file_with_it(tmp_path):
    """The build refuses a link state nobody cites; a withdrawal must not break the next build."""
    paths = T22.make_queue(tmp_path, {"na": [T22.candidate(T22.USA)]})
    T22.run(paths)
    cited = [s["url"] for s in T22.curated_records(paths)[T22.USA]["sources"]]
    link = paths["curated"] / "link_health.json"
    link.write_text(json.dumps({"checked": "2026-11-20", "note": "n",
                                "link_states": {u: "reachable" for u in cited}}), encoding="utf-8")
    # A reviewer now rejects the candidate: its record is withdrawn, and its addresses go with it.
    T22.edit_review(paths, "evidence", "na", T22.USA, verdict="reject", reason="Synthetic withdrawal.")
    report = T22.run(paths)
    assert report["withdrawn"] == [T22.USA]
    assert sorted(report["link_states_dropped"]) == sorted(set(cited))
    assert json.loads(link.read_text(encoding="utf-8"))["link_states"] == {}


# --------------------------------------------------------------------------
# What's New: a daily refresh does not "revise" the regional context (D52-01 / XL-02)
# --------------------------------------------------------------------------

from tests import test_iteration22_whats_new as WN  # noqa: E402


def test_a_day_older_context_with_the_same_statements_is_not_reported_revised():
    base = [WN._rec("imp-a", "2024-01-01")]
    src = {"url": "https://example.org/a", "link_check": {"state": "reachable", "checked": "2026-11-20"}}
    yesterday = {"id": "ctx-1", "claim": "a", "age_days": 29, "is_latest_of_type": True, "sources": [src]}
    today = dict(yesterday, age_days=30, sources=[dict(src, link_check={"state": "blocked", "checked": "2026-12-01"})])
    assert WN._impact(WN._layer(base, [yesterday]), WN._layer(base, [today])) == []
    # What a statement says still counts.
    revised = WN._impact(WN._layer(base, [yesterday]), WN._layer(base, [dict(today, claim="a, corrected")]))
    assert revised[0]["notes"] == ["Statements in the regional context were revised or withdrawn."]


def test_a_month_shaped_end_date_runs_to_the_end_of_its_month():
    """D52-09: a record dated 2022-07 to 2023-08 ended on 31 Jul 2022 for this reader."""
    W = WN.W
    r = {"date": "2022-07", "date_end": "2023-08", "first_published": "2023-09-20"}
    assert W.impact_timing(r) == "new_event"       # ended 31 Aug 2023, published 20 days later
    assert W.impact_timing({**r, "date_end": "2022-08"}) == "backfill"
    assert W.impact_timing({**r, "date_end": None}) == "backfill"


def test_a_withdrawn_attempt_is_reported_like_a_withdrawn_disruption():
    attempt = WN._rec("imp-att", "2025-04-25", record_kind="attempt_no_service_impact")
    prev = WN._layer([WN._rec("imp-a", "2024-01-01")])
    prev["impacts"]["attempts"] = [attempt]
    curr = WN._layer([WN._rec("imp-a", "2024-01-01")])
    curr["impacts"]["attempts"] = []
    assert [c["category"] for c in WN._impact(prev, curr)] == ["records_withdrawn"]
    # And an added attempt is listed as an added record.
    assert [c["category"] for c in WN._impact(curr, prev)] == ["impact_record_added"]


# --------------------------------------------------------------------------
# Theatre source types are not paired with addresses by position (SR-02)
# --------------------------------------------------------------------------

def test_a_theatre_source_type_is_attached_to_an_address_only_when_the_counts_match():
    incidents = json.loads((ROOT / "data" / "processed" / "incidents.json").read_text(encoding="utf-8"))
    curated = [i for i in incidents if i.get("origin") == "curated"]
    assert curated
    for inc in curated:
        srcs = inc["sources"]
        types = inc["source_types"]
        if len(types) == len(srcs):
            assert [s["source_type"] for s in srcs] == types
        else:
            assert all(s["source_type"] is None for s in srcs), inc["incident_id"]
    # The case the audit found: two types, one address, and the first type is not the address's.
    mismatched = [i for i in curated if len(i["source_types"]) > len(i["sources"])]
    assert mismatched


def test_a_correction_to_a_field_a_source_does_not_have_is_refused_not_dropped():
    I = T22.I
    record = {"sources": [{"ref": "s1", "url": "https://example.org/a"}]}
    I.set_path(record, "sources[s1].origin", "Example")
    assert record["sources"][0]["origin"] == "Example"
    import pytest
    with pytest.raises(ValueError, match="not a source field"):
        I.set_path(record, "sources[s1].relays", "s2")


def test_a_reviewers_note_on_a_source_is_an_annotation_not_a_refusal():
    I = T22.I
    record = {"sources": [{"ref": "s1", "url": "https://example.org/a"}]}
    for key in I.REVIEWER_SOURCE_NOTES:
        I.set_path(record, f"sources[s1].{key}", "Read through the publisher's own mirror.")


def test_an_encyclopedia_is_reported_as_a_discovery_aid_not_specialist_media():
    from pipeline import build_systems as B
    wiki = {"source_role": "aggregator", "publisher": "Wikipedia", "url": "https://en.wikipedia.org/wiki/X"}
    assert B._source_family(wiki) == "discovery_aid"
    assert "not one" in B.SOURCE_FAMILY_LABEL["discovery_aid"]


def test_pruning_the_country_link_file_drops_uncited_addresses_and_recounts(tmp_path):
    path = tmp_path / "source_link_health.json"
    path.write_text(json.dumps({
        "checked": "2026-12-01", "note": "n", "by_system": {"us": {"reachable": 2, "blocked": 0, "dead": 1}},
        "page_stated_dates": {"https://a.example/1": "2024-01-01", "https://gone.example/x": "2024-02-02"},
        "final_addresses": {"https://short.example/x": "https://gone.example/x"},
        "link_states": {"https://a.example/1": "reachable", "https://b.example/2": "reachable",
                        "https://gone.example/x": "dead"}}), encoding="utf-8")
    cited = {"https://a.example/1": {"us"}, "https://b.example/2": {"us"}}
    dropped = LC.prune_public(urls=cited, path=path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert dropped == ["https://gone.example/x"]
    assert set(doc["link_states"]) == set(cited) and doc["final_addresses"] == {}
    assert list(doc["page_stated_dates"]) == ["https://a.example/1"]
    assert doc["by_system"]["us"]["reachable"] == 2 and doc["by_system"]["us"]["dead"] == 0
