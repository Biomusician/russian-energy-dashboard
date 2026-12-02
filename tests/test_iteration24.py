"""Iteration 24: data fidelity. Tests for behaviour added this iteration, grouped by area."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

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


@pytest.mark.repo_hygiene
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


@pytest.mark.repo_hygiene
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


@pytest.mark.repo_hygiene
def test_a_correction_to_a_field_a_source_does_not_have_is_refused_not_dropped():
    I = T22.I
    record = {"sources": [{"ref": "s1", "url": "https://example.org/a"}]}
    I.set_path(record, "sources[s1].origin", "Example")
    assert record["sources"][0]["origin"] == "Example"
    import pytest
    with pytest.raises(ValueError, match="not a source field"):
        I.set_path(record, "sources[s1].relays", "s2")


@pytest.mark.repo_hygiene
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


@pytest.mark.repo_hygiene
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

# Absence semantics (AB-01..AB-12): what the index cannot measure is null with a reason, never 0.0
# --------------------------------------------------------------------------

PROCESSED = ROOT / "data" / "processed"
needs_build = pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")


def _processed(name):
    return json.loads((PROCESSED / name).read_text(encoding="utf-8"))


def _absence_build():
    """Invented records, one shape per absence:
    RA  a sized refinery (10 MTPA) and an UNSIZED one, plus a struck gas plant (unscored sector);
    RK  1,000 MW in the census and one struck plant the census does not list (Kostroma's shape);
    RB  a struck plant and no census capacity at all (Crimea's shape);
    RM  only an unsized refinery (Moscow's shape);
    RQ  nothing recorded (a quiet region)."""
    from pipeline import build_index as B
    inc = lambda iid, aid, cls, region: {
        "incident_id": iid, "asset_id": aid, "asset_class": cls, "region_code": region, "date": "2026-11-01",
        "date_precision": "day", "cause": "kinetic_strike", "confidence": "confirmed", "status": "damaged",
        "asset_name": aid, "attribution": "none", "attribution_confidence": "not_applicable"}
    incidents = [inc("i1", "ref-a", "refinery", "RA"), inc("i2", "ref-unsized", "refinery", "RA"),
                 inc("i3", "gpp-a", "gas_processing", "RA"), inc("i4", "plant-k", "power_plant_thermal", "RK"),
                 inc("i5", "plant-b", "power_plant_thermal", "RB"), inc("i6", "ref-m", "refinery", "RM")]
    facilities = [{"asset_id": "ref-a", "asset_class": "refinery", "region_code": "RA", "capacity_mtpa": 10, "name": "A"}]
    assets = [{"asset_id": "plant-x", "asset_class": "power_plant_thermal", "region_code": "RK", "capacity_mw": 1000, "name": "X"}]
    meta = {c: {"name": f"SYNTHETIC {c}", "district": "X", "country": "RU"} for c in ("RA", "RK", "RB", "RM", "RQ")}
    return B.build(incidents, facilities, assets, 100.0, meta, "2026-11-20")


def test_an_unsized_facility_serves_null_share_and_points_not_zero():
    """AB-01. Moscow refinery read "0.00% x 0.336 ... 0.00": a measurement never made."""
    snap = _absence_build()[2]
    rows = {c["asset_id"]: c for c in snap["explanations"]["sectors"]["refining"]["contributing"]}
    unsized, sized = rows["ref-unsized"], rows["ref-a"]
    assert unsized["capacity_value"] is None and unsized["unsized"] is True
    assert unsized["capacity_share_pct"] is None
    assert unsized["sector_points"] is None and unsized["raw_sector_points"] is None
    assert "not zero" in unsized["unsized_reason"]
    assert sized["unsized"] is False and sized["capacity_share_pct"] > 0 and sized["sector_points"] > 0
    # Measured rows first; the sum identity is over the measured ones, skipping nulls by name.
    sector = snap["explanations"]["sectors"]["refining"]
    assert [c["asset_id"] for c in sector["contributing"]][0] == "ref-a"
    assert [c["unsized"] for c in sector["contributing"]] == [False, True, True]
    assert sector["unsized_count"] == 2      # RA's and RM's
    assert abs(sector["raw_sum_of_contributions"] - sized["raw_sector_points"]) <= 1e-12


def test_a_region_whose_struck_plant_is_unsized_has_no_intensity_not_zero():
    """AB-02. Kostroma read intensity 0.0 with nothing missing."""
    snap = _absence_build()[2]
    rk = snap["regions"]["RK"]["regional_intensity"]
    assert rk["sectors"]["electric_generation"] is None and rk["composite"] is None
    assert "electric_generation" in rk["missing_sectors"] and rk["unsized_sectors"] == ["electric_generation"]
    # Crimea's shape: no base at all. Missing for want of a denominator, which is the reason given.
    rb = snap["regions"]["RB"]["regional_intensity"]
    assert "electric_generation" in rb["missing_sectors"] and rb["unsized_sectors"] == []
    # A quiet region keeps what it had: nothing disrupted is not an unsized disruption.
    assert snap["regions"]["RQ"]["regional_intensity"]["unsized_sectors"] == []


def test_a_partly_sized_generation_sector_sums_only_what_it_can_size():
    from pipeline import build_index as B
    info = {"p1": {"sector": "electric_generation", "capacity_mw": 100},
            "p2": {"sector": "electric_generation", "capacity_mw": None}}
    live = [{"asset_id": "p1", "disruption_weight": 0.5}, {"asset_id": "p2", "disruption_weight": 0.5}]
    out = B._regional_intensity("RX", live, info, 1000, 0.0)
    assert out["sectors"]["electric_generation"] == 5.0          # 100 MW x 0.5 of 1,000 MW
    assert out["unsized_sectors"] == ["electric_generation"]     # a lower bound, said so
    assert "electric_generation" not in out["missing_sectors"]


def test_a_regions_scored_sector_with_only_unsized_facilities_is_null():
    """AB-04. Moscow's refining drew an empty bar at 0.0; its fuel-production effect read 0.0."""
    nat, reg, snap = _absence_build()[:3]
    rm, ra, rk = snap["regions"]["RM"], snap["regions"]["RA"], snap["regions"]["RK"]
    assert rm["sectors"]["refining"] is None and rm["unsized_sectors"] == ["refining"]
    assert rm["effects"]["fuel_production"] is None
    assert rk["sectors"]["electric_generation"] is None and rk["effects"]["generation_margin"] is None
    # Partly sized: a number (a lower bound), flagged.
    assert ra["sectors"]["refining"] > 0 and ra["unsized_sectors"] == ["refining"]
    assert ra["effects"]["fuel_production"] > 0
    # Only the as-of figure changed: the series that drives the index still holds its 0.0.
    assert reg["RM"]["sectors"]["refining"][-1] == 0.0 and reg["RM"]["esdi"][-1] == 0.0
    assert set(snap["effects_null_reasons"]) >= {"fuel_production", "generation_margin", "recurrence"}


def test_the_zero_basis_still_reads_the_unsized_regions():
    """The region record's unsized list feeds the zero taxonomy, from the full live list."""
    out = _absence_build()
    snap, regional = out[2], out[3]
    assert snap["regions"]["RM"]["zero_basis"] == "COVERED_IMPAIRMENT_WITH_NO_CAPACITY_FIGURE"
    assert snap["regions"]["RK"]["zero_basis"] == "COVERED_IMPAIRMENT_WITH_NO_CAPACITY_FIGURE"
    assert regional["RM"]["unsized_sectors"] == ["refining"]
    assert snap["regions"]["RQ"]["zero_basis"] == "NO_RECORDED_IMPAIRMENT"


def test_the_regional_decomposition_agrees_with_the_snapshot_on_what_it_could_not_measure():
    """Review of AB-04. The snapshot served Moscow refining as null while the same build's
    regional decomposition served it as sector_value 0.0, index_points 0.0: two answers to one
    question in the published files. The partly sized region keeps its number."""
    out = _absence_build()
    snap, regional = out[2], out[3]
    rm ={c["sector"]: c for c in regional["RM"]["contributions"]}["refining"]
    assert snap["regions"]["RM"]["sectors"]["refining"] is None
    for k in ("sector_value", "raw_sector_value", "index_points", "raw_index_points"):
        assert rm[k] is None, k
    assert "not zero" in rm["unmeasured_reason"] and rm["effective_weight"] > 0
    # Kostroma's shape, the generation sector: the same.
    rk = {c["sector"]: c for c in regional["RK"]["contributions"]}["electric_generation"]
    assert rk["index_points"] is None and snap["regions"]["RK"]["sectors"]["electric_generation"] is None
    # Partly sized (RA): a measured number, no reason. Quiet (RQ): a measured 0.0, no reason.
    ra = {c["sector"]: c for c in regional["RA"]["contributions"]}["refining"]
    assert ra["index_points"] > 0 and "unmeasured_reason" not in ra
    rq = {c["sector"]: c for c in regional["RQ"]["contributions"]}["refining"]
    assert rq["index_points"] == 0.0 and "unmeasured_reason" not in rq
    # The sums are untouched: the null sector added nothing before, and adds nothing now.
    for code, r in regional.items():
        measured = sum(c["raw_index_points"] for c in r["contributions"] if c["raw_index_points"] is not None)
        assert abs(measured - r["raw_sum_of_contributions"]) <= 1e-12, code
        assert r["reconciles_raw"] is True, code


def test_a_regional_sector_with_a_measured_signal_is_never_nulled():
    """The null is only for a sector the index saw nothing in. A sector named unmeasured that
    nonetheless carries a value keeps it, so the decomposition can never drop index points."""
    from pipeline import explain
    weights = {"refining": 0.5, "transmission": 0.5}
    out = explain.regional_explanations(
        {}, {"RX": {"name": "X"}}, weights, ["refining", "transmission"],
        {"RX": {"refining": 0.2}}, unmeasured_by_region={"RX": ["refining"]})
    row = {c["sector"]: c for c in out["RX"]["contributions"]}["refining"]
    assert row["index_points"] == 10.0 and "unmeasured_reason" not in row


def test_an_excluded_sector_serves_null_contribution_not_zero():
    """AB-05. Gas and coal carried sector_value, effective_weight and index_points of 0.0."""
    from pipeline import explain
    from pipeline.config import SECTORS
    covered = ["refining", "transmission"]
    weights = {s: 0.2 for s in SECTORS}
    fracs = {"refining": 0.1, "transmission": 0.05, "gas": 0.3}
    raw = sum(0.5 * fracs[s] * 100 for s in covered)
    h = explain.headline_explanation(fracs, weights, covered, round(raw, 2), raw, "2026-01-01", {})
    for c in h["contributions"]:
        if c["sector"] in covered:
            assert c["included"] and c["index_points"] is not None and c["effective_weight"] == 0.5
        else:
            assert not c["included"] and c["excluded_reason"]
            for k in ("sector_value", "raw_sector_value", "effective_weight", "raw_effective_weight",
                      "index_points", "raw_index_points"):
                assert c[k] is None, (c["sector"], k)
            assert h["effective_weights"][c["sector"]] is None
    # The identity skips the excluded sectors explicitly; it still holds exactly.
    assert h["reconciles_raw"] is True and h["reconciles_published"] is True


def test_an_unscored_sectors_facilities_serve_null_points_and_the_sector_has_no_zero_basis():
    """AB-05/AB-06. Gas said "no sector has a usable denominator" beside four that do."""
    snap = _absence_build()[2]
    gas = snap["explanations"]["sectors"]["gas"]
    assert gas["value"] is None and gas["sum_of_contributions"] is None
    assert gas["zero_basis"] is None and gas["zero_note"] is None
    assert "not scored" in gas["unscored_note"] and "Excluded is not zero" in gas["unscored_note"]
    assert "1 facility" in gas["unscored_note"]
    (row,) = gas["contributing"]
    assert row["sector_points"] is None and row["raw_sector_points"] is None and row["unscored_reason"]


def _ledger_snap(gas_points, gas_facility_points, included=False):
    gas = {"sector": "gas", "included": included, "sector_value": gas_points,
           "effective_weight": gas_points, "index_points": gas_points}
    ref = {"sector": "refining", "included": True, "sector_value": 10.0, "effective_weight": 0.5,
           "index_points": 5.0}
    return {"explanations": {
        "headline": {"value": 5.0, "contributions": [ref, gas]},
        "sectors": {"gas": {"contributing": [{"asset_id": "gpp", "name": "G", "sector_points": gas_facility_points}]},
                    "refining": {"value": 10.0, "contributing": [
                        {"asset_id": "r", "name": "R", "sector_points": 10.0}]}}}}


def test_the_ledger_reports_nothing_when_only_the_representation_of_absence_changed():
    """AB-05. A build that serves null where the previous one served 0.0 changed no number, so
    What's New must not report a change."""
    from pipeline import diff_builds as D
    before = _ledger_snap(0.0, 0.0)      # the pre-iteration-24 shape
    after = _ledger_snap(None, None)     # this iteration's shape
    sa = D._sector_attribution(before, after, set())
    assert [r["sector"] for r in sa["rows"]] == ["refining"] and sa["exact"] is True
    assert sa["rows"][0]["delta"] == 0.0
    assert D._facility_attribution(before, after, set(), True) == []


def test_the_ledger_shows_a_facility_gaining_a_capacity_figure_as_not_measured_before():
    from pipeline import diff_builds as D
    before, after = _ledger_snap(None, None), _ledger_snap(None, None)
    before["explanations"]["sectors"]["refining"]["contributing"].append(
        {"asset_id": "r2", "name": "R2", "sector_points": None})
    after["explanations"]["sectors"]["refining"]["contributing"].append(
        {"asset_id": "r2", "name": "R2", "sector_points": 1.5})
    (row,) = D._facility_attribution(before, after, set(), True)
    assert row["asset_id"] == "r2" and row["sector_points_before"] is None
    assert row["sector_points_after"] == 1.5 and row["delta"] == 1.5 and not row["entered"]


def test_an_included_sector_without_points_is_refused_by_the_ledger():
    from pipeline import diff_builds as D
    with pytest.raises(ValueError):
        D._headline_points({"sector": "refining", "included": True, "index_points": None})


def test_quiet_regions_have_no_recurrence_and_no_oldest_age():
    """AB-11. Recurrence read 0.00 and oldest_unresolved_days 0 for 45 regions with nothing struck."""
    snap = _absence_build()[2]
    rq = snap["regions"]["RQ"]
    assert rq["effects"]["recurrence"] is None
    assert rq["oldest_unresolved_days"] is None and rq["median_unresolved_age_days"] is None
    assert snap["regions"]["RA"]["effects"]["recurrence"] == 1.0   # 3 events on 3 facilities
    assert rq["past_modelled_horizon_count"] == 0


@needs_build
def test_a_zero_backlog_with_a_still_counted_facility_says_it_is_past_its_horizon():
    """AB-10. Nine regions read a backlog of 0 days with a facility still in the index."""
    snap = _processed("snapshot.json")
    complete = len(snap["live_disruptions"]) < 80       # the payload copy is capped at 80 rows
    for code, r in snap["regions"].items():
        unresolved = [d for d in snap["live_disruptions"]
                      if d["region_code"] == code and not d["recovery"]["resolved"]]
        past = [d for d in unresolved
                if d["recovery"]["impairment_age_days"] >= d["recovery"]["reconstitution_horizon_days"]]
        if complete:
            assert r["past_modelled_horizon_count"] == len(past), code
        if r["unresolved_count"] and r["reconstitution_backlog_days"] == 0:
            assert r["past_modelled_horizon_count"] == r["unresolved_count"], code
        if not r["unresolved_count"]:
            assert r["oldest_unresolved_days"] is None, code


def test_inventory_counts_come_from_the_inventory_behind_each_sector():
    """AB-12. Refining read 3 assets beside a 34-refinery denominator; oil logistics read 0."""
    from pipeline import run
    snap = {"refinery_reconciliation": {"facility_count": 34}}
    fc = {"refinery": 3, "substation": 5}
    classes = {"refining": ["refinery"], "transmission": ["substation", "transmission_line"],
               "oil_logistics": ["oil_terminal", "pipeline_oil"]}
    assert run._inventory("refining", fc, classes, snap)[:2] == (34, "refinery_registry")
    count, source, note = run._inventory("oil_logistics", fc, classes, snap)
    assert count is None and source is None and "Not inventoried" in note
    assert run._inventory("transmission", fc, classes, snap) == (5, "asset_layer", None)
    # Without the registry the refining count is unknown, never the asset layer's 3.
    assert run._inventory("refining", fc, classes, {})[0] is None


@needs_build
def test_the_served_payload_carries_no_zero_for_what_it_could_not_measure():
    """The whole section against the real build."""
    snap = _processed("snapshot.json")
    ex = snap["explanations"]
    for c in ex["headline"]["contributions"]:
        if not c["included"]:
            assert c["index_points"] is None and c["effective_weight"] is None, c["sector"]
    for name, sector in ex["sectors"].items():
        for c in sector["contributing"]:
            if c["mechanism"] == "capacity_share" and c.get("capacity_value") is None:
                assert c["capacity_share_pct"] is None and c["sector_points"] is None, (name, c["asset_id"])
            if c["mechanism"] == "unscored":
                assert c["sector_points"] is None, (name, c["asset_id"])
        if sector["value"] is None:
            assert sector["zero_basis"] is None, name
    reg = _processed("index_regional.json")["regions"]
    rex = _processed("explanations_regional.json")
    for code, r in snap["regions"].items():
        rows = {c["sector"]: c for c in rex[code]["contributions"]}
        for s, v in r["sectors"].items():
            if v is None and s in snap["sectors_covered"]:
                assert s in r["unsized_sectors"], (code, s)
                assert reg[code]["sectors"][s][-1] == 0.0, (code, s)   # the index saw nothing
                # The regional decomposition says the same, not "measured, 0.0".
                assert rows[s]["index_points"] is None and rows[s]["sector_value"] is None, (code, s)
        if not r["struck_facility_count"]:
            assert r["effects"]["recurrence"] is None, code
    cm = snap["coverage_matrix"]
    assert cm["oil_logistics"]["asset_inventory_count"] is None and cm["oil_logistics"]["asset_inventory_note"]
    assert cm["refining"]["asset_inventory_count"] == snap["refinery_reconciliation"]["facility_count"]


# --------------------------------------------------------------------------
# Guards the mutation campaign needed (scripts/mutation_campaign.py, ITER24_MUTATIONS): each test
# runs the code the guard lives in, so a mutant there cannot pass on the committed payload alone.
# --------------------------------------------------------------------------

def test_the_theatre_loader_types_an_address_only_when_the_counts_match():
    """SR-02, at the loader. The payload test above reads data/processed, which a code change
    does not rebuild; this one calls the loader on the curated file."""
    from pipeline import run
    curated = run.load_curated_incidents()
    mismatched = [i for i in curated if len(i["source_types"]) != len(i["sources"])]
    matched = [i for i in curated if i["source_types"] and len(i["source_types"]) == len(i["sources"])]
    assert mismatched and matched
    for inc in mismatched:
        assert all(s["source_type"] is None for s in inc["sources"]), inc["incident_id"]
    for inc in matched:
        assert [s["source_type"] for s in inc["sources"]] == inc["source_types"], inc["incident_id"]


def test_the_country_import_prunes_the_link_file_after_it_writes(tmp_path, monkeypatch):
    """24-14: a record the import holds or withdraws must leave the country link file with it, or
    the next build refuses a link state nothing cites. Run on an empty synthetic queue, with the
    link checker replaced by a recorder; nothing outside tmp_path is written."""
    import types
    IC = _load("import_candidates")
    sid = "us"
    (tmp_path / "data" / "candidates").mkdir(parents=True)
    (tmp_path / "data" / "candidates" / f"{sid}.json").write_text("[]", encoding="utf-8")
    system_dir = tmp_path / "data" / "curated" / "systems" / sid
    system_dir.mkdir(parents=True)
    (system_dir / "system.json").write_text(json.dumps({"geography": {}}), encoding="utf-8")
    edits = tmp_path / "review_edits.json"
    edits.write_text(json.dumps({"edits": []}), encoding="utf-8")
    monkeypatch.setattr(IC, "ROOT", tmp_path)
    monkeypatch.setattr(IC, "EDITS", edits)
    monkeypatch.setattr(IC.build_systems, "load_admin1", lambda: [])
    monkeypatch.setattr(IC.build_systems, "load_admin0", lambda: [])
    monkeypatch.setattr(IC.build_systems, "units", lambda *a, **k: [])
    calls = []

    def prune_public():
        # Pruning reads what was published, so it must run after the events file is written.
        calls.append((system_dir / "events.json").exists())
        return ["https://gone.example/x"]

    monkeypatch.setattr(IC, "_link_check", lambda: types.SimpleNamespace(prune_public=prune_public))
    IC.run(sid)
    assert calls == [True]
    assert json.loads((system_dir / "events.json").read_text(encoding="utf-8"))["events"] == []


from tests.test_iteration21_testarch import needs_bundler, run_ts  # noqa: E402


@needs_bundler
def test_a_regions_zero_reason_is_given_only_at_the_publication_date(tmp_path_factory):
    """AB-07: zero_basis is worked out for the publication date, so at an earlier timeline step
    the reason beside a 0.00 can be false both ways. It is given at the latest step only."""
    out = run_ts(tmp_path_factory, {"absence": "absence.ts"}, """
      const basis = "NO_RECORDED_IMPAIRMENT";
      return {
        latest: absence.zeroReasonAt(0, basis, true),
        earlier: absence.zeroReasonAt(0, basis, false),
        nonzero: absence.zeroReasonAt(1.5, basis, true),
        nobasis: absence.zeroReasonAt(0, undefined, true),
      };
    """)
    assert out["latest"] and isinstance(out["latest"], str)
    assert out["earlier"] is None
    assert out["nonzero"] is None and out["nobasis"] is None


def test_a_build_keeps_the_date_it_started_on_across_midnight(monkeypatch):
    # 2026-12-01: the daily refresh started at 23:54 UTC and fetched Wikipedia at 00:06 UTC. Each
    # step read the wall clock, so the build found its own as-of date in the past, pinned the
    # article revision, served itself as a reconstruction and failed its tests. The build's date
    # is now read once (wikirev.BUILD_TODAY, set first thing in run.main). A date long past stands
    # in for "the clock has moved on" here.
    import argparse
    from pipeline import run, wikirev
    monkeypatch.setattr(wikirev, "BUILD_TODAY", "2026-01-01")
    assert not wikirev.is_historical("2026-01-01")
    assert wikirev.is_historical("2025-12-31")
    concept = run.history_concept(argparse.Namespace(as_of="2026-01-01", mode="current"))
    assert concept["mode"] == "current_build", concept
    monkeypatch.setattr(wikirev, "BUILD_TODAY", None)
    assert wikirev.is_historical("2026-01-01")          # without a build date, the clock decides
    main_src = (ROOT / "pipeline" / "run.py").read_text(encoding="utf-8")
    body = main_src[main_src.index("def main():"):]
    assert body.index("wikirev.BUILD_TODAY = ") < body.index("ap.add_argument(\"--as-of\"")
    # The clock is read exactly once before the build starts: the line that fixes BUILD_TODAY.
    assert body[:body.index("log(\"=\" * 62)")].count("dt.date.today()") == 1


# --------------------------------------------------------------------------
# Strike table: two dates in one fragment with no comma between them (moscow-refinery 2026-06-18
# and 2026-09-20 each carried all four of the fragment's citations)
# --------------------------------------------------------------------------

UNSEPARATED_CELL = (
    '{{dts|2026-05-17|format=dmy}},<ref name="p">{{cite web|url=https://p.example/0}}</ref> '
    '{{dts|2026-06-18|format=dmy}}<ref name="a">{{cite web|url=https://a.example/1}}</ref>'
    '<ref name="b">{{cite web|url=https://b.example/2}}</ref>'
    '{{dts|2026-09-20|format=dmy}}<ref name="c">[https://c.example/3 C]</ref>'
    '<ref name="d">[https://d.example/4 D]</ref>')


def test_two_dates_with_no_comma_between_them_are_flagged_not_reassigned():
    """The source wrote date<ref><ref>date<ref><ref> with no comma, so realignment cannot split the
    fragment and each date gets all four citations. Guessing which refs belong to which date is what
    the malformed-source rule forbids: the attribution stays as it was and the fragment is reported."""
    from pipeline import fetch_wikipedia as FW
    from pipeline import wikitext as W
    protected, spans = W.protect(UNSEPARATED_CELL)
    unseparated = []
    incs = FW._incidents_for("x", "X", "refinery", "RU-MOW", protected, spans, {}, [], unseparated)
    got = {i["date"]: sorted(c["url"] for c in i["sources"]) for i in incs}
    four = ["https://a.example/1", "https://b.example/2", "https://c.example/3", "https://d.example/4"]
    assert got == {"2026-05-17": ["https://p.example/0"], "2026-06-18": four, "2026-09-20": four}
    assert unseparated == [("x", ["2026-06-18", "2026-09-20"], 4)]


def test_the_flagged_citation_count_is_what_each_incident_carries():
    """The warning says each date "was given all N" citations, so N is counted after a reused named
    ref collapses to one source and after an unreadable ref is dropped -- not the raw ref count."""
    from pipeline import fetch_wikipedia as FW
    from pipeline import wikitext as W
    cell = ('{{dts|2026-06-18|format=dmy}}<ref name="a">[https://a.example/1 A]</ref>'
            '<ref>no link here</ref>'
            '{{dts|2026-09-20|format=dmy}}<ref name="a"/>')
    protected, spans = W.protect(cell)
    named_refs = FW.build_named_refs(cell)
    unreadable, unseparated = [], []
    incs = FW._incidents_for("x", "X", "refinery", "RU-MOW", protected, spans, named_refs,
                             unreadable, unseparated)
    assert {i["date"]: len(i["sources"]) for i in incs} == {"2026-06-18": 1, "2026-09-20": 1}
    assert len(unreadable) == 1
    assert unseparated == [("x", ["2026-06-18", "2026-09-20"], 1)]


def test_a_list_under_one_citation_a_series_and_a_normal_cell_are_not_flagged():
    from pipeline import fetch_wikipedia as FW
    from pipeline import wikitext as W
    cells = (
        # Port of Primorsk's shape: one list, one citation run after it.
        '22–23 and 25 March 2026<ref name="a">{{cite web|url=https://a.example/1}}</ref>',
        # The source's own convention, including a citation inside a footnote.
        '5 April 2026,<ref name="a">{{cite web|url=https://a.example/1}}</ref> '
        '20 May 2026,{{efn|Disputed.<ref name="m">{{cite web|url=https://m.example/9}}</ref>}} '
        '24 June 2026<ref name="c">{{cite web|url=https://c.example/3}}</ref>',
        # Ilsky's shape: an unenumerated series.
        'At least 16 times between May 2023 and 2 June 2026<ref name="a">{{cite web|url=https://a.example/1}}</ref>',
        # Sheskharis's shape: one date written twice, for two sub-facilities, with no comma. One
        # incident either way, so nothing is misattributed.
        '23 May 2026<ref name="a"/><br />Grushovaya: 23 May 2026,'
        '<ref name="a">{{cite web|url=https://a.example/1}}</ref> 8 June 2026',
    )
    for cell in cells:
        protected, spans = W.protect(cell)
        unseparated = []
        assert FW._incidents_for("x", "X", "refinery", "RU-SAM", protected, spans, {}, [], unseparated)
        assert unseparated == [], cell


@pytest.mark.repo_hygiene
def test_the_generation_audit_states_its_open_owner_decisions_itself():
    """The audit points at owner packet OQ-24-23, which is filed separately from this document; a
    reader must still learn from the audit alone which decisions are open and that none is applied."""
    text = (ROOT / "docs" / "GENERATION_DENOMINATOR_AUDIT.md").read_text(encoding="utf-8")
    section = text[text.index("## Vendor-row errors"):text.index("## Recommendation")]
    assert "**not applied**" in section
    assert "vendor-override layer" in section
    assert "like-for-like factors" in section
    assert "decision 2" not in text, "a bare packet decision number reads as nothing without the packet"


def test_a_parser_warning_prints_dates_as_the_pages_do_never_iso():
    """parser_warnings are sentences in the Methodology dialog, which prints no ISO date (its browser
    test forbids one). The first warnings to carry dates (24-28) printed them ISO; the served
    snapshot and the formatter are both held here."""
    from pipeline import fetch_wikipedia as FW
    assert FW.reader_date("2026-06-18") == "18 Jun 2026"
    assert FW.reader_date("2025-08") == "Aug 2025"
    assert FW.reader_date("late 2024") == "late 2024"
    snap = json.loads((ROOT / "data" / "processed" / "snapshot.json").read_text(encoding="utf-8"))
    iso = [w for w in snap.get("parser_warnings") or [] if re.search(r"\d{4}-\d{2}-\d{2}", w)]
    assert not iso, iso


def test_the_unseparated_fragment_reaches_parser_warnings_with_facility_and_dates(monkeypatch):
    from pipeline import fetch_wikipedia as FW
    row = ("| Synthetic Refinery || Moscow || Synthetic Operator || 5.0 || 987654 || "
           + UNSEPARATED_CELL + "\n")
    table = ('{| class="wikitable"\n! Facility !! Region !! Operator !! Capacity by Mtpa !! Distance (km) !! '
             "Date of strike(s)\n|-\n" + row + "|}\n")
    wikitext = "Intro.\n" + FW.SECTION_HEADING + " ==\n" + table + "\nText.\n" + table + "\n== Next ==\n"
    monkeypatch.setattr(FW, "load_wikitext", lambda as_of=None, max_age_hours=12: (wikitext, 1))
    monkeypatch.setattr(FW, "log", lambda *a, **k: None)
    _facilities, incidents, warnings, _ = FW.build()
    flagged = [w for w in warnings if "no comma" in w]
    assert len(flagged) == 2, warnings          # one per table row
    assert flagged[0].startswith("Synthetic Refinery: dates 18 Jun 2026, 20 Sep 2026 ")
    assert "all 4 of the fragment's citations" in flagged[0]
    assert "987654" not in json.dumps([incidents, warnings]), "the distance column was read"
