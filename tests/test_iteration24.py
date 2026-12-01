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
