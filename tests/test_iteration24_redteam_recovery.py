"""Iteration 24 red team: theatre recovery and number honesty.

Each test here failed on the code before its fix. The payload tests read the committed
data/processed files, which the lead rebuilds after merging; where a payload predates a fix they
skip with the reason, rather than fail or be weakened.

  M-01  full_reconstitution_episodes also counted substantially_restored (10 served, 2 real).
  M-02  a partial-restart record was emitted twice in recovery_events, once as a restoration.
  M-06  the horizon note said "almost the whole headline ... a handful of facilities" beside
        evidence_kind_counts {modelled: 48} of 48.
  M-07  a lifecycle episode with a record and no dated event was labelled "estimated" beside
        half_life_kind "modelled", and served recovery_status null.
  AB-13 Help could not tell a real 0.004-point contribution from a zero.
"""

import json
from pathlib import Path

import pytest

from pipeline import build_index as B
from pipeline import help_facts, history, horizon_sensitivity, lifecycle, recovery

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"


def _json(name):
    return json.loads((PROCESSED / name).read_text(encoding="utf-8"))


def _payload_predates_the_fixes():
    """True for a payload built before this branch. Keyed on a field the fixes added
    (recovery_stats.substantially_restored_episodes, M-01), never on the defect's own text: a skip
    keyed on "handful of facilities" skipped exactly when a regression brought that text back."""
    return "substantially_restored_episodes" not in _json("snapshot.json")["recovery_stats"]


PREDATES = "payload predates the iteration-24 red-team fixes; the lead rebuilds after merging"


def _inc(iid, episode=None, cls="refinery", date="2026-01-10"):
    return {"incident_id": iid, "episode_id": episode or iid, "asset_class": cls, "asset_id": f"a-{iid}",
            "date": date, "region_code": "RU-X", "confidence": "confirmed", "cause": "uav_strike",
            "status": "damaged"}


def _rec(status, **over):
    rec = {"recovery_status": status, "source_confidence": "high"}
    rec.update(over)
    return rec


# ---------------------------------------------------------------------- M-01

def test_full_reconstitution_counts_only_fully_reconstituted_episodes():
    incidents = [_inc("full"), _inc("sub1"), _inc("sub2"), _inc("part"),
                 # One episode carrying both claims (a multi-day strike): it is fully reconstituted,
                 # and counted once, there only.
                 _inc("both-a", episode="both"), _inc("both-b", episode="both")]
    recs = {
        "full": _rec("fully_reconstituted", observed_date="2026-03-01", observed_days=50),
        "sub1": _rec("substantially_restored", observed_date="2026-02-01", observed_days=22),
        "sub2": _rec("substantially_restored", observed_date="2026-02-03", observed_days=24),
        "part": _rec("partial_restart", partial_operations_resumed_at="2026-01-20"),
        "both-a": _rec("substantially_restored", observed_date="2026-02-10", observed_days=31),
        "both-b": _rec("fully_reconstituted", observed_date="2026-04-10", observed_days=90),
    }
    rs = B._recovery_stats([], incidents, recs, {})
    assert rs["full_reconstitution_episodes"] == 2          # "full" and "both"
    assert rs["substantially_restored_episodes"] == 2       # sub1, sub2; "both" is not counted twice
    assert rs["partial_restart_episodes"] == 1


def test_served_full_reconstitutions_equal_the_curated_fully_reconstituted_episodes():
    snap = _json("snapshot.json")
    rs = snap["recovery_stats"]
    if "substantially_restored_episodes" not in rs:
        pytest.skip("payload predates the M-01 fix; the lead rebuilds after merging")
    incidents = _json("incidents.json")
    kept, _policy = recovery.apply_campaign_embargo(recovery.load_recovery_records(), incidents, snap["as_of"])
    by_id = {i["incident_id"]: i for i in incidents}

    def episodes(status):
        return {by_id[iid].get("episode_id") or iid for iid, rec in kept.items()
                if iid in by_id and rec.get("recovery_status") == status}

    full = episodes("fully_reconstituted")
    assert rs["full_reconstitution_episodes"] == len(full)
    assert rs["substantially_restored_episodes"] == len(episodes("substantially_restored") - full)


def _recovery_line(rs):
    from pipeline import current_state
    md = current_state.render({"recovery_stats": rs}, 0)
    return next(line for line in md.splitlines() if line.startswith("- **Recovery records"))


def test_current_state_never_prints_the_old_combined_count_as_fully_reconstituted():
    """The renderer printed full_reconstitution_episodes under "fully reconstituted" whatever the
    snapshot. On a payload built before the split, that field is the old combined 10 (2 real), so
    docs/CURRENT_STATE.md restated the M-01 error. It is "not served" there, as in the frontend."""
    old = {"recovery_record_count": 23, "partial_restart_episodes": 13, "full_reconstitution_episodes": 10,
           "estimate_episodes": 0}
    line = _recovery_line(old)
    assert line.endswith(": 23 / 13 / not served / not served / 0")
    assert "10" not in line
    fixed = dict(old, full_reconstitution_episodes=2, substantially_restored_episodes=8)
    assert _recovery_line(fixed).endswith(": 23 / 13 / 8 / 2 / 0")
    # A served zero is a count, never "not served".
    assert _recovery_line(dict(fixed, full_reconstitution_episodes=0)).endswith(": 23 / 13 / 8 / 0 / 0")


def test_the_committed_current_state_doc_states_no_unsplit_full_count():
    from pipeline import current_state
    line = next(line for line in current_state.DOC.read_text(encoding="utf-8").splitlines()
                if line.startswith("- **Recovery records"))
    rs = _json("snapshot.json")["recovery_stats"]
    if "substantially_restored_episodes" not in rs:
        assert line.endswith("/ not served / not served / 0"), line
    else:
        assert f"/ {rs['substantially_restored_episodes']} / {rs['full_reconstitution_episodes']} /" in line


def test_reconstitutions_to_date_counts_only_the_reconstitution_itself():
    """history.reconstitutions_to_date counted every row of a fully reconstituted record, so its
    earlier partial-restart row dated the reconstitution to the restart and counted it twice."""
    events = [
        {"evidence_date": "2026-01-20", "evidence_date_kind": "partial_restart", "recovery_status": "fully_reconstituted"},
        {"evidence_date": "2026-03-01", "evidence_date_kind": "observed_restoration", "recovery_status": "fully_reconstituted"},
    ]
    dates = ["2026-01-01", "2026-02-01", "2026-04-01"]
    h = history.build(dates, [{}, {}, {}], [[], [], []], {"refining": 1.0}, ["refining"],
                      {"esdi": [0.0, 0.0, 0.0]}, [], events)
    assert h["reconstitutions_to_date"] == [0, 0, 1]
    assert h["recovery_evidence_to_date"] == [0, 1, 2]


# ---------------------------------------------------------------------- M-02

def test_a_partial_restart_record_is_never_emitted_as_a_restoration():
    # The Orenburg shape: a partial restart whose record also fills observed_date with the restart.
    incidents = [_inc("orenburg"), _inc("salavat")]
    recs = {
        "orenburg": _rec("partial_restart", observed_date="2025-10-22",
                         partial_operations_resumed_at="2025-10-22"),
        "salavat": _rec("substantially_restored", observed_date="2026-07-20", observed_days=7),
    }
    rows = B._recovery_events(incidents, recs, {})
    kinds = [(r["episode_id"], r["evidence_date_kind"]) for r in rows]
    assert kinds.count(("orenburg", "partial_restart")) == 1
    assert ("orenburg", "observed_restoration") not in kinds
    assert ("salavat", "observed_restoration") in kinds


def test_no_served_restoration_row_belongs_to_a_partial_restart():
    events = _json("snapshot.json").get("recovery_events") or []
    stale = [e["episode_id"] for e in events
             if e["evidence_date_kind"] == "observed_restoration" and e["recovery_status"] not in B.RESTORED_STATUSES]
    if stale and _payload_predates_the_fixes():
        pytest.skip(PREDATES)
    assert stale == []
    # And no (episode, date-kind) pair twice.
    keys = [(e["episode_id"], e["evidence_date_kind"]) for e in events]
    assert len(keys) == len(set(keys))


# ---------------------------------------------------------------------- M-06

def test_the_horizon_note_derives_its_reach_from_the_served_counts():
    # Reworded in iteration 24's second red-team round (RE-08): "none has ... recovery timing" read
    # as "no source reported anything" beside facilities that show a reported partial restart.
    assert horizon_sensitivity._reach({"modelled": 48}) == (
        "All 48 facilities still in the index decay on it: for none does an observed restoration or a "
        "sourced estimate drive the decay.")
    mixed = horizon_sensitivity._reach({"modelled": 40, "observed": 5, "estimated": 3})
    assert mixed.startswith("40 of the 48 facilities still in the index decay on it")
    assert "other 8" in mixed
    assert "no facility" in horizon_sensitivity._reach({})


class _StubBuilder:
    """Stands in for build_index in horizon_sensitivity.build: the headline it returns follows the
    scaled refinery horizon, so the sweep has a real range, without a full build."""

    @staticmethod
    def build(**_kwargs):
        return [{"esdi": [round(recovery.FALLBACK["refinery"] / 30, 2)]}]


@pytest.mark.parametrize("kinds", [{"modelled": 48}, {"modelled": 40, "observed": 5, "estimated": 3}, {}])
def test_the_built_horizon_note_states_the_reach_its_counts_give(kinds):
    """build() itself must put the derived reach in the note. The _reach unit test alone passed
    when build() went back to the hard-coded "handful of facilities" sentence (fix-round review)."""
    declared = dict(recovery.FALLBACK)
    snap = {"recovery_stats": {"evidence_kind_counts": kinds}, "esdi": 4.91, "esdi_excluding_transmission": 3.0}
    out = horizon_sensitivity.build(_StubBuilder, {}, snap)
    assert recovery.FALLBACK == declared                  # the sweep restored the model
    assert horizon_sensitivity._reach(kinds) in out["note"]
    assert "handful" not in out["note"] and "Almost the whole headline" not in out["note"]
    assert f"halves every {out['declared_refinery_half_life_days']:g} days" in out["note"]
    assert out["evidence_kind_counts"] == kinds


def test_the_served_horizon_note_matches_its_own_counts():
    snap = _json("snapshot.json")
    sens = snap["recovery_horizon_sensitivity"]
    if _payload_predates_the_fixes():
        pytest.skip(PREDATES)
    # The second red-team round (RE-08) reworded the reach and added the count of shown-but-unscored
    # reports; a payload built before it carries no such count, and the lead rebuilds after merging.
    if "modelled_with_unscored_recovery_report" not in snap["recovery_stats"]:
        pytest.skip("payload predates the iteration-24 second-round RE-08 wording; the lead rebuilds after merging")
    kinds = sens["evidence_kind_counts"]
    assert "handful of facilities" not in sens["note"]
    assert horizon_sensitivity._reach(kinds, snap["recovery_stats"]["modelled_with_unscored_recovery_report"]) in sens["note"]
    # The half-life sentence is kept.
    assert f"halves every {sens['declared_refinery_half_life_days']:g} days" in sens["note"]
    assert sens["note"] == _json("global/help_facts.json")["theatre"]["recovery_horizon_sensitivity"]["note"]


# ---------------------------------------------------------------------- M-07

def _episode(record, event=None, cls="refinery"):
    inc = _inc("volgograd", cls=cls, date="2026-06-01")
    trace = lambda i, r: {"half_life_kind": recovery.assess(i["asset_class"], r)[1], "half_life_days": 45.2}
    return lifecycle.build_episode(inc, record, event, [], lambda *a: 0.0, trace)


def test_a_record_without_a_dated_event_takes_its_scoring_kind_from_the_resolver():
    # Volgograd's shape: a source reported it substantially restored, with no date and no usable
    # timing, so no recovery_events row exists and the decay stays modelled.
    ep = _episode(_rec("substantially_restored", recovery_kind="unit_restarted", evidence_family="unit_restart"))
    assert ep["scoring_evidence_kind"] == "modelled" == ep["half_life_kind"]
    assert ep["recovery_status"] == "substantially_restored"
    assert ep["undated_restoration_claim"] is True
    ep = _episode(_rec("partial_restart", recovery_kind="unit_restarted"))
    assert ep["scoring_evidence_kind"] == "modelled" and ep["recovery_status"] == "partial_restart"


def test_a_record_with_a_sourced_estimate_still_reads_estimated():
    ep = _episode(_rec("impaired", estimate_central_days=60))
    assert ep["scoring_evidence_kind"] == "estimated" == ep["half_life_kind"]
    assert ep["recovery_status"] == "impaired"


def test_no_served_lifecycle_episode_contradicts_its_own_half_life_kind():
    lc = _json("recovery_lifecycle.json")
    bad = [e["incident_id"] for e in lc["episodes"]
           if e.get("half_life_kind") and e["scoring_evidence_kind"] != e["half_life_kind"]]
    # Keyed on the added field, not on recovery_status being null: that null is half the defect.
    if bad and _payload_predates_the_fixes():
        pytest.skip(PREDATES)
    assert bad == []


# ---------------------------------------------------------------------- AB-13

def test_help_facts_serve_the_unrounded_contribution_beside_the_rounded_one():
    snap = {"explanations": {"headline": {"contributions": [
        {"sector": "electric_generation", "included": True, "sector_value": 0.02, "raw_sector_value": 0.0171,
         "nominal_weight": 0.2, "effective_weight": 0.2353, "index_points": 0.0, "raw_index_points": 0.00402,
         "excluded_reason": None},
        {"sector": "gas", "included": False, "sector_value": None, "raw_sector_value": None, "nominal_weight": 0.1,
         "effective_weight": None, "index_points": None, "raw_index_points": None, "excluded_reason": "no base"},
    ]}}}
    gen, gas = help_facts._contributions(snap)
    assert gen["index_points"] == 0.0            # the served number is unchanged
    assert gen["raw_index_points"] == 0.00402    # and the reader can tell it from a zero
    assert gen["raw_sector_value"] == 0.0171
    assert gas["raw_index_points"] is None and gas["raw_sector_value"] is None
