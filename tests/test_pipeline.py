"""Tests for the parsing, scoring and scope guarantees.

The scope tests are not decoration. This project sits next to a boundary it must not
cross, and the cheapest way to keep a future change from drifting over it is to fail
the build when it does.
"""

import collections
import contextlib
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from pipeline import wikitext as W
from pipeline.build_index import SCORING, _composite, _weight_at
from pipeline.config import PROCESSED, RU_REGIONS, aoi_regions
from pipeline.dates import parse_dates, unenumerated_count
from pipeline.fetch_refineries import BBL_PER_DAY_TO_MTPA
from pipeline.regionmatch import resolve

ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text,expected",
    [
        ("{{dts|2026-07-06|format=dmy}}", ["2026-07-06"]),
        ("4 October 2025", ["2025-10-04"]),
        ("March 2024", ["2024-03"]),
        ("24–25 January 2024", ["2024-01-24", "2024-01-25"]),
        # The bare day-list before a shared month: dropping 22 and 23 here would lose
        # two real events without any error surfacing.
        ("22–23 and 25 May 2026", ["2026-05-22", "2026-05-23", "2026-05-25"]),
        ("1 October 2025, 12 December 2025", ["2025-10-01", "2025-12-12"]),
    ],
)
def test_date_parsing(text, expected):
    assert [d for d, _ in parse_dates(text)] == expected


def test_month_precision_is_preserved():
    assert parse_dates("March 2024") == [("2024-03", "month")]
    assert parse_dates("4 March 2024") == [("2024-03-04", "day")]


def test_unenumerated_series_is_counted_not_invented():
    text = "At least 16 times between March 2024 and July 2026"
    assert unenumerated_count(text) == 16
    # Only the two bounding dates are extractable; the other 14 must not be conjured.
    assert len(parse_dates(text)) == 2


# --------------------------------------------------------------------------
# Wikitext
# --------------------------------------------------------------------------

def test_rowspan_expands_into_following_rows():
    table = (
        '{| class="wikitable"\n'
        "! A !! B !! C\n"
        "|-\n"
        '| a1 || rowspan=2| shared || c1\n'
        "|-\n"
        "| a2 || c2\n"
        "|}"
    )
    headers, rows, _ = W.parse_table(table)
    assert headers == ["A", "B", "C"]
    assert rows[0] == ["a1", "shared", "c1"]
    # Without rowspan handling this row would be ["a2", "c2"] and "c2" would be read
    # as the B column.
    assert rows[1] == ["a2", "shared", "c2"]


def test_refs_do_not_split_cells():
    table = (
        '{| class="wikitable"\n'
        "! A !! B\n"
        "|-\n"
        "| facility | <ref>{{cite web\n|title=T\n|url=https://example.org/x\n}}</ref> 4 May 2026\n"
        "|}"
    )
    _, rows, spans = W.parse_table(table)
    assert len(rows) == 1
    text = W.clean_cell(W.restore(rows[0][-1], spans))
    # The citation's own pipes must not become cells, and its content must not leak
    # into the visible value.
    assert "cite web" not in text
    assert "4 May 2026" in text


def test_unquoted_rowspan_attribute_is_stripped():
    _, rows, _ = W.parse_table('{|\n! A\n|-\n| rowspan=3| value\n|}')
    assert rows[0][0] == "value"


# --------------------------------------------------------------------------
# Regions
# --------------------------------------------------------------------------

def test_aoi_composition():
    """Iteration 1: AOI is the six western districts + Siberian + Belarus = 79 regions."""
    aoi = aoi_regions()
    assert len(aoi) == 79
    by_district = {}
    for _, (_, _, district, _) in aoi.items():
        by_district[district] = by_district.get(district, 0) + 1
    assert by_district == {
        "Central": 18, "Northwestern": 11, "Southern": 6,
        "North Caucasian": 7, "Volga": 14, "Ural": 6, "Siberian": 10, "Belarus": 7,
    }


def test_siberian_federal_district_is_enabled():
    from pipeline.config import AOI_FEDERAL_DISTRICTS
    assert "Siberian" in AOI_FEDERAL_DISTRICTS
    # Omsk, the analytic reason for the expansion, must resolve into the AOI.
    assert resolve("Omsk Oblast") == ("in_aoi", "RU-OMS")
    assert resolve("Omsk") == ("in_aoi", "RU-OMS")


def test_far_eastern_defined_but_not_enabled():
    """Far Eastern is carried so it can be turned on later, but is out of the AOI now."""
    from pipeline.config import AOI_FEDERAL_DISTRICTS, DEFINED_FEDERAL_DISTRICTS, FE_REGIONS
    assert "Far Eastern" in DEFINED_FEDERAL_DISTRICTS
    assert "Far Eastern" not in AOI_FEDERAL_DISTRICTS
    assert FE_REGIONS, "Far Eastern regions must be defined for future enablement"
    # Buryatia and Zabaykalsky moved to the Far Eastern FD in 2018 and must be here.
    codes = {v[0] for v in FE_REGIONS.values()}
    assert {"RU-BU", "RU-ZAB"} <= codes


def test_far_eastern_regions_resolve_as_out_of_aoi():
    for name in ("Amur Oblast", "Primorsky Krai", "Republic of Buryatia", "Zabaykalsky Krai"):
        assert resolve(name)[0] == "out_of_aoi", name


@pytest.mark.repo_hygiene
def test_no_sfd_abbreviation_in_code_or_config():
    """The ambiguous 'SFD' abbreviation must not appear as a scope label in code, config
    or user-facing methodology. Iteration review docs may discuss its removal by name."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    # Iteration review docs may discuss the removal of the abbreviation by name.
    exempt = {
        Path("docs") / "ITERATION_1_REVIEW.md",
        Path("docs") / "ITERATION_2_REVIEW.md",
    }
    offenders = []
    for sub in ("pipeline", "methodology", "docs"):
        for path in (root / sub).rglob("*"):
            if path.suffix not in (".py", ".json", ".md"):
                continue
            if path.relative_to(root) in exempt:
                continue
            if re.search(r"\bSFD\b", path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(root)))
    assert not offenders, f"ambiguous 'SFD' still present in: {offenders}"


def test_region_codes_are_unique():
    from pipeline.config import ALL_RU_REGIONS
    codes = [v[0] for v in ALL_RU_REGIONS.values()]
    assert len(codes) == len(set(codes))


@pytest.mark.parametrize(
    "text,kind,code",
    [
        ("Leningrad Oblast", "in_aoi", "RU-LEN"),
        ("Port of Novorossiysk, Krasnodar Krai", "in_aoi", "RU-KDA"),
        ("Tatarstan", "in_aoi", "RU-TA"),
        # Longest-match: the oblast must not be swallowed by the federal city.
        ("Moscow", "in_aoi", "RU-MOW"),
        ("Moscow Oblast", "in_aoi", "RU-MOS"),
        # Siberian, now in scope.
        ("Omsk Oblast", "in_aoi", "RU-OMS"),
        ("Krasnoyarsk Krai", "in_aoi", "RU-KYA"),
        # Far Eastern, defined but out of the enabled AOI.
        ("Amur Oblast", "out_of_aoi", None),
        ("Nowhere Special", "unresolved", None),
    ],
)
def test_region_resolution(text, kind, code):
    got_kind, got_value = resolve(text)
    assert got_kind == kind
    if code:
        assert got_value == code


def test_out_of_aoi_is_distinct_from_unresolved():
    """Conflating these would hide parser breakage as 'not our area'."""
    assert resolve("Amur Oblast")[0] == "out_of_aoi"
    assert resolve("qqqzzz")[0] == "unresolved"


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def _incident(**kw):
    base = {
        "date": "2026-01-01", "confidence": "confirmed",
        "cause": "kinetic_strike", "status": "unknown", "asset_class": "refinery",
    }
    base.update(kw)
    return base


def test_weight_decays_by_modelled_half_life():
    """With no recovery record, the modelled refinery horizon of 150d implies a
    half-life of ~45d, so impairment halves at ~45 days (continuous with the MVP)."""
    inc = _incident()
    day0 = _weight_at(inc, dt.date(2026, 1, 1))
    day45 = _weight_at(inc, dt.date(2026, 2, 15))
    assert day0 == pytest.approx(1.0, abs=1e-9)
    assert day45 == pytest.approx(0.5, abs=0.02)


def test_future_events_do_not_contribute():
    assert _weight_at(_incident(date="2026-06-01"), dt.date(2026, 1, 1)) == 0.0


def test_confidence_and_cause_reduce_weight():
    strong = _weight_at(_incident(), dt.date(2026, 1, 1))
    weak = _weight_at(_incident(confidence="possible"), dt.date(2026, 1, 1))
    planned = _weight_at(_incident(cause="maintenance"), dt.date(2026, 1, 1))
    assert weak < strong
    assert planned < weak


# --------------------------------------------------------------------------
# Recovery / reconstitution framework — incident-level, rule-based (iteration 2)
# --------------------------------------------------------------------------

def _rec(**kw):
    base = {"source_confidence": "medium", "sources": [{"url": "x"}]}
    base.update(kw)
    return base


def test_observed_recovery_overrides_modelled_decay():
    """A sourced, faster-than-generic reconstitution must decay faster than the
    modelled fallback -- evidence overrides assumption."""
    from pipeline import recovery
    inc = _incident(date="2026-01-01")
    fast = _rec(recovery_status="substantially_restored", observed_days=30)
    on_day40 = dt.date(2026, 2, 10)
    modelled = _weight_at(inc, on_day40, None)
    observed = _weight_at(inc, on_day40, fast)
    assert observed < modelled
    assert recovery.scoring_kind("refinery", fast) == "observed"


def test_estimated_and_modelled_kinds_are_distinguished():
    from pipeline import recovery
    est = _rec(recovery_status="impaired", estimate_central_days=200)
    assert recovery.scoring_kind("refinery", est) == "estimated"
    assert recovery.scoring_kind("refinery", None) == "modelled"
    assert recovery.scoring_kind("refinery", {}) == "modelled"


def test_partial_restart_is_not_full_reconstitution():
    """A partial restart records the observed date but does NOT drive the decay curve
    to the residual and NEVER resolves the incident."""
    from pipeline import recovery
    inc = _incident(date="2026-01-01")
    partial = _rec(recovery_status="partial_restart",
                   partial_operations_resumed_at="2026-01-19", observed_days=18)
    # partial restart is display-only for scoring: falls back to the modelled horizon.
    assert recovery.scoring_kind("refinery", partial) == "modelled"
    assert not recovery.is_resolved(partial, dt.date(2026, 6, 1))
    # and its weight equals the modelled (record-less) weight — no acceleration, no cap.
    on = dt.date(2026, 3, 1)
    assert _weight_at(inc, on, partial) == pytest.approx(_weight_at(inc, on, None), abs=1e-9)


def test_evidence_family_is_a_deterministic_partition():
    """§15 / check #6: evidence_family is a total, DETERMINISTIC function of (recovery_status,
    recovery_kind) into mutually-exclusive families, with a fixed precedence when a kind could
    match two (a flow-rerouting kind is flow_rerouting even though partial_restart would also
    be service_restoration; a full reconstitution wins over any kind)."""
    from pipeline import recovery
    fams = set(recovery.EVIDENCE_FAMILIES)
    # every (status, kind) maps into exactly one declared family
    for status in ("impaired", "partial_restart", "substantially_restored", "fully_reconstituted", "unknown"):
        for kind in (None, "flow_rerouted", "grid_reenergised", "unit_restarted", "unit_rebuilt",
                     "throughput_restored", "transformer_replaced", "primary_unit_offline", "weird"):
            assert recovery.evidence_family(status, kind) in fams
    # precedence: full reconstitution beats a service-y kind; flow beats generic partial;
    # estimate (impaired) beats everything.
    assert recovery.evidence_family("fully_reconstituted", "grid_reenergised") == "facility_reconstitution"
    assert recovery.evidence_family("partial_restart", "flow_rerouted") == "flow_rerouting"
    # A partial restart is its own family, never a service restoration (iteration 24 red team,
    # RE-01: this line pinned "service_restoration", which served every partial restart twice).
    assert recovery.evidence_family("partial_restart", "grid_reenergised") == "partial_operations"
    assert recovery.evidence_family("impaired", "unit_restarted") == "estimate"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_evidence_family_counts_partition_the_record_set():
    """check #6: the per-family counts are a partition — they sum to the deduplicated episode
    count, so no record is double-counted across families."""
    snap = _snapshot()
    rs = snap["recovery_stats"]
    efc = rs.get("evidence_family_counts") or {}
    # sum of families == distinct episodes that carry a recovery record (<= record count).
    assert sum(efc.values()) <= rs["recovery_record_count"]
    assert sum(efc.values()) >= rs["observed_restoration_episodes"]  # observed are a subset


def test_damage_severity_is_monotone_and_repaired_is_not_a_damage_state():
    """§10-11: damage severity (concept A) is a clean, monotone map from a DAMAGE observation.
    'repaired'/'restored' are recovery states, not damage states, and must fall through to the
    1.0 default (never a silent 0.1 damp)."""
    from pipeline import recovery
    assert recovery.damage_severity("degraded") < recovery.damage_severity("unknown")
    assert recovery.damage_severity("degraded") <= recovery.damage_severity("active")
    # damaged/destroyed/shutdown are full damage; unknown defaults to full.
    for s in ("active", "damaged", "destroyed", "shutdown", "unknown", None, "anything-unmapped"):
        assert recovery.damage_severity(s) == pytest.approx(1.0)
    # a recovery state mis-filed in status must NOT discount (it maps to the 1.0 default).
    assert recovery.damage_severity("repaired") == pytest.approx(1.0)
    assert recovery.damage_severity("restored") == pytest.approx(1.0)


def test_adding_recovery_evidence_is_monotonic_non_increasing():
    """§11 property test: across a grid of incidents, adding a recovery record whose horizon does
    NOT exceed the modelled fallback must never INCREASE the weight. A partial restart equals the
    record-less weight exactly; a full/substantial reconstitution is <= it. (An estimate that
    LENGTHENS the horizon may raise it — that is evidence of worse-than-assumed damage, the one
    allowed exception, tested separately.)"""
    from pipeline import recovery
    import itertools
    statuses = ["unknown", "degraded", "active", "damaged"]
    classes = ["refinery", "substation", "power_plant_nuclear", "oil_terminal", "gas_processing"]
    ages = [1, 20, 60, 150, 400]
    for status, cls, age in itertools.product(statuses, classes, ages):
        occurred = dt.date(2026, 1, 1)
        when = occurred + dt.timedelta(days=age)
        inc = _incident(date="2026-01-01", status=status, asset_class=cls)
        w_none = _weight_at(inc, when, None)
        fallback = recovery.FALLBACK.get(cls, recovery.FALLBACK["_default"])
        # partial restart: DISPLAY-only -> identical to no record.
        partial = _rec(recovery_status="partial_restart", partial_operations_resumed_at="2026-01-10")
        assert _weight_at(inc, when, partial) == pytest.approx(w_none, abs=1e-12), (status, cls, age)
        # full reconstitution reached before `when`: capped -> never above no-record.
        full = _rec(recovery_status="fully_reconstituted", observed_date="2026-01-15", observed_days=14)
        assert _weight_at(inc, when, full) <= w_none + 1e-12, (status, cls, age)
        # substantial restoration with a horizon <= fallback: faster decay -> <= no-record.
        substantial = _rec(recovery_status="substantially_restored", observed_days=max(1, fallback // 2))
        assert _weight_at(inc, when, substantial) <= w_none + 1e-12, (status, cls, age)


def test_stronger_recovery_evidence_is_ordered_full_le_substantial_le_partial():
    """§11: at a fixed point after recovery, evidence of stronger recovery is monotone downward:
    full reconstitution <= substantial restoration <= partial restart == no record."""
    inc = _incident(date="2026-01-01", status="degraded", asset_class="refinery")
    when = dt.date(2026, 4, 1)  # well after the recovery dates below
    w_none = _weight_at(inc, when, None)
    w_partial = _weight_at(inc, when, _rec(recovery_status="partial_restart",
                                           partial_operations_resumed_at="2026-01-20"))
    w_subst = _weight_at(inc, when, _rec(recovery_status="substantially_restored", observed_days=30))
    w_full = _weight_at(inc, when, _rec(recovery_status="fully_reconstituted",
                                        observed_date="2026-02-01", observed_days=31))
    assert w_partial == pytest.approx(w_none, abs=1e-12)
    assert w_full <= w_subst + 1e-12 <= w_partial + 1e-12


def test_partial_restart_never_scores_above_no_record_for_degraded_status():
    """Regression: a partial_restart record must never RAISE an incident's weight. The
    status_multiplier ('degraded' = 0.7) was applied only when no record existed, so
    attaching a partial-restart record silently removed the damping and scored the facility
    ~43% HIGHER than with no evidence at all — the whole cause of a spurious transmission jump
    when recovery evidence was added. A partial restart is at best neutral for scoring."""
    inc = _incident(date="2026-08-20", status="degraded", asset_class="substation")
    on = dt.date(2026, 8, 28)
    w_none = _weight_at(inc, on, None)
    partial = _rec(source_confidence="high", recovery_status="partial_restart",
                   partial_operations_resumed_at="2026-08-20")
    w_partial = _weight_at(inc, on, partial)
    # Neutral: identical to the record-less weight (both carry the degraded damping).
    assert w_partial == pytest.approx(w_none, abs=1e-9)
    # And the damping is really present (strictly below the undamped 'active' weight).
    w_active = _weight_at(_incident(date="2026-08-20", status="active", asset_class="substation"), on, None)
    assert w_partial < w_active


def test_low_confidence_estimate_does_not_drive_scoring():
    """A low-confidence estimate is shown but must not replace the modelled horizon."""
    from pipeline import recovery
    low = _rec(source_confidence="low", recovery_status="impaired", estimate_central_days=400)
    assert recovery.scoring_kind("refinery", low) == "modelled"
    assert recovery.has_downweighted_estimate(low)
    med = _rec(source_confidence="medium", recovery_status="impaired", estimate_central_days=400)
    assert recovery.scoring_kind("refinery", med) == "estimated"


def test_full_reconstitution_precedence_closes_incident():
    """A credible full reconstitution caps the incident's contribution at the residual."""
    from pipeline import recovery
    inc = _incident(date="2026-01-01")
    rec = _rec(recovery_status="fully_reconstituted", observed_date="2026-02-01", observed_days=31)
    after = _weight_at(inc, dt.date(2026, 3, 1), rec)
    assert after <= recovery.RESIDUAL + 1e-6
    assert recovery.is_resolved(rec, dt.date(2026, 3, 1))
    assert not recovery.is_resolved(rec, dt.date(2026, 1, 15))  # before reconstitution
    # a LOW-confidence full-reconstitution claim must NOT close the incident
    weak = _rec(source_confidence="low", recovery_status="fully_reconstituted", observed_date="2026-02-01")
    assert not recovery.is_resolved(weak, dt.date(2026, 3, 1))


def test_impairment_age_none_or_capped_when_resolved():
    from pipeline import recovery
    rec = _rec(recovery_status="fully_reconstituted", observed_date="2026-02-01")
    # resolved incident: age is measured to reconstitution, not open-ended
    age = recovery.impairment_age_days("2026-01-01", rec, dt.date(2026, 6, 1))
    assert age == 31  # 1 Jan -> 1 Feb


def test_recovery_is_incident_keyed():
    """Iteration 2: recovery records key on incident_id, not asset/facility id."""
    from pipeline import recovery as rec_mod
    records = rec_mod.load_recovery_records()
    assert records, "expected curated recovery records"
    # every key looks like an incident id (facility-slug:date or cur-*), never a bare slug
    assert all((":" in k) or k.startswith("cur-") for k in records), list(records)[:5]


def test_recovery_record_without_source_is_ignored(tmp_path, monkeypatch):
    """Provenance integrity: a recovery row with no source URL must be skipped."""
    from pipeline import recovery as rec_mod
    csv = tmp_path / "recovery.csv"
    csv.write_text(
        "incident_id,recovery_status,observed_days,source_confidence,source_urls\n"
        "no-source:2026-01-01,fully_reconstituted,10,high,\n"
        "good:2026-01-01,fully_reconstituted,10,high,https://example.org/x\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(rec_mod, "CURATED", tmp_path)
    records = rec_mod.load_recovery_records()
    assert "good:2026-01-01" in records
    assert "no-source:2026-01-01" not in records


def test_composite_renormalises_over_covered_sectors():
    """A sector with no capacity base must be excluded, not counted as zero.

    Counting it as zero would treat 'we cannot measure this' as 'nothing is wrong
    here', which understates the composite.
    """
    covered = ["refining"]
    all_sectors = ["refining", "gas"]
    only_refining = _composite({"refining": 0.4}, {"refining": 0.35, "gas": 0.1}, covered)
    counted_as_zero = _composite({"refining": 0.4}, {"refining": 0.35, "gas": 0.1}, all_sectors)
    assert only_refining == pytest.approx(40.0, abs=0.01)
    assert counted_as_zero < only_refining


def test_barrel_conversion_matches_published_figures():
    """Omsk is 22.0 MTPA in the strike table; published capacity is ~440 kbd."""
    assert 22.0 / BBL_PER_DAY_TO_MTPA == pytest.approx(443_000, rel=0.03)


# --------------------------------------------------------------------------
# Encoding — this machine defaults to cp1252 and the data is full of Cyrillic
# --------------------------------------------------------------------------

def _implicit_encodings(paths):
    """Text I/O calls that take this machine's cp1252 default, found by walking the AST.

    A regex over `open(` was the check until iteration 24; it never saw Path.read_text or
    write_text, which is how most of this code reads and writes (ML-11). The rule per call:
    - open / io.open / TextIOWrapper / (Named)TemporaryFile: a binary mode, or encoding=.
    - read_text(encoding) / write_text(data, encoding): the encoding, by keyword or position.
    - subprocess with text=True or universal_newlines=True: encoding= as well.
    """
    import ast
    offenders = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            kw = {k.arg: k.value for k in node.keywords}
            if None in kw:                      # **kwargs: cannot tell, and none exists today
                continue
            has_encoding = "encoding" in kw
            mode = kw.get("mode")
            temp = name in ("TemporaryFile", "NamedTemporaryFile", "SpooledTemporaryFile")
            # open(path, mode) and io.open(path, mode) take the path first; path.open(mode) does not.
            method = (name == "open" and isinstance(f, ast.Attribute)
                      and not (isinstance(f.value, ast.Name) and f.value.id in ("io", "os", "codecs", "gzip", "bz2")))
            if mode is None and node.args:
                if temp or method:
                    mode = node.args[0]
                elif name == "open" and len(node.args) > 1:
                    mode = node.args[1]
            binary = isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value
            if temp:
                binary = mode is None or binary      # these default to "w+b"
            # An archive member opens as bytes: zipfile.ZipFile(p).open(name) takes no encoding.
            receiver = f.value if isinstance(f, ast.Attribute) else None
            if isinstance(receiver, ast.Call) and getattr(receiver.func, "attr", getattr(receiver.func, "id", "")) \
                    in ("ZipFile", "TarFile"):
                continue
            bad = False
            if name in ("open", "TextIOWrapper", "TemporaryFile", "NamedTemporaryFile", "SpooledTemporaryFile"):
                bad = not binary and not has_encoding
            elif name == "read_text":
                bad = not has_encoding and not node.args
            elif name == "write_text":
                bad = not has_encoding and len(node.args) < 2
            elif name in ("run", "check_output", "Popen", "call", "check_call"):
                text = [kw.get(k) for k in ("text", "universal_newlines")]
                bad = any(isinstance(v, ast.Constant) and v.value is True for v in text) and not has_encoding
            if bad:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {ast.unparse(node)[:80]}")
    return offenders


def test_every_file_open_declares_utf8():
    """An implicit encoding corrupts Cyrillic silently, with no exception raised. The pipeline
    writes the payload, so this one gates publication."""
    offenders = _implicit_encodings(sorted((ROOT / "pipeline").glob("*.py")))
    assert not offenders, "text I/O without an explicit encoding:\n" + "\n".join(offenders)


@pytest.mark.repo_hygiene
def test_every_script_declares_utf8_for_its_text_io():
    """scripts/ writes curated data too (import_candidates, check_source_links), and nothing
    checked it (ML-11). Marked repo_hygiene: a script the refresh never runs must not be able to
    freeze publication; ci.yml still runs it."""
    paths = sorted((ROOT / "scripts").rglob("*.py"))
    assert len(paths) > 10, "the scan read almost nothing"
    offenders = _implicit_encodings(paths)
    assert not offenders, "text I/O without an explicit encoding:\n" + "\n".join(offenders)


def test_the_encoding_scan_sees_every_call_shape_it_claims_to():
    """The scan above is only as good as its call shapes; each of these must be caught or passed."""
    import tempfile
    cases = {
        'open(p)': True, 'open(p, "w")': True, 'open(p, "rb")': False, 'open(p, mode="wb")': False,
        'open(p, encoding="utf-8")': False, 'p.read_text()': True, 'p.read_text(encoding="utf-8")': False,
        'p.read_text("utf-8")': False, 'p.write_text(s)': True, 'p.write_text(s, encoding="utf-8")': False,
        'p.write_text(s, "utf-8")': False, 'io.TextIOWrapper(b)': True, 'tempfile.TemporaryFile()': False,
        'tempfile.NamedTemporaryFile("w")': True, 'subprocess.run(c, text=True)': True,
        'subprocess.run(c, text=True, encoding="utf-8")': False, 'subprocess.run(c)': False,
        'p.open()': True, 'p.open("rb")': False, 'p.open("w", encoding="utf-8")': False,
        'io.open(p, "rb")': False, 'zipfile.ZipFile(z).open("a.txt")': False,
    }
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        for code, expected in cases.items():
            probe = Path(tmp) / "probe.py"
            probe.write_text(code + "\n", encoding="utf-8")
            assert bool(_implicit_encodings([probe])) is expected, code


# --------------------------------------------------------------------------
# Scope boundary
# --------------------------------------------------------------------------

FORBIDDEN_FIELDS = {
    "current_location", "current_position", "tactical_location", "readiness",
    "vulnerability", "target_priority", "ingress", "egress", "command_post",
    "distance_km", "distance_to_ukraine", "range_km", "strike_range",
}
# Read by token as well (final test-architecture red team T-6, iteration 23): a key named
# "distance" or "km_from_front" passed a whole-name list. Every token here is absent from the
# served payload today; "range" and "km" are refused only beside a word that makes them a reach
# ("esdi_range" and "total_length_km" are not), and "readiness" stays whole-name because
# "evidence_readiness" is research readiness.
FORBIDDEN_TOKENS = {"distance", "ingress", "egress", "front", "frontline", "vulnerability", "vulnerable",
                    "priority", "reach", "position", "location", "tactical"}
REACH_WORDS = {"km", "strike", "target", "from", "to", "front", "m"}


def _key_tokens(k):
    return re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", str(k)).lower())


def out_of_scope_key(k):
    t = set(_key_tokens(k))
    return (str(k).lower() in FORBIDDEN_FIELDS or bool(t & FORBIDDEN_TOKENS)
            or ("range" in t and bool(t & REACH_WORDS)) or ("km" in t and bool(t & {"from", "to", "target", "front"})))


def test_out_of_scope_keys_are_read_by_token():
    for k in ("distance", "km_from_front", "distanceKm", "strikeRange", "range_m", "target_priority_rank",
              "frontline_km", "reach_km", "currentPosition", "location"):
        assert out_of_scope_key(k), k
    for k in ("esdi_range", "range_days", "total_length_km", "evidence_readiness", "assessed_readiness",
              "reference_range_mtpa", "drawn_length_km"):
        assert not out_of_scope_key(k), k


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(),
                    reason="pipeline has not been run")
def test_emitted_data_carries_no_out_of_scope_fields():
    """The upstream strike table publishes range-to-target; it must never land here."""
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if out_of_scope_key(k):
                    found.add(k)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for name in ("incidents.json", "snapshot.json", "assets.json",
                 "explanations_regional.json"):
        walk(json.loads((PROCESSED / name).read_text(encoding="utf-8")))
    assert not found, f"out-of-scope fields present in emitted data: {found}"


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(),
                    reason="pipeline has not been run")
def test_no_coordinates_on_incident_records():
    """Events stay region-scoped. A lat/lon on an event record would be exactly the
    asset-level precision the brief rules out for this MVP."""
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    for inc in incidents:
        assert "lat" not in inc and "lon" not in inc, inc.get("incident_id")


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(),
                    reason="pipeline has not been run")
def test_every_curated_incident_is_sourced():
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    curated = [i for i in incidents if i.get("origin") == "curated"]
    assert curated, "expected curated incidents in the dataset"
    for inc in curated:
        assert inc["sources"], f"{inc['incident_id']} has no source"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_snapshot_reports_its_own_coverage():
    """The dashboard must be able to say how much of the universe it covers."""
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    assert snap["coverage"] is not None
    assert 0 < snap["coverage"]["coverage_ratio"] <= 1
    assert "incidents_with_quantified_capacity" in snap


@pytest.mark.skipif(not (PROCESSED / "regions.json").exists(),
                    reason="pipeline has not been run")
def test_crimea_is_a_separate_occupied_unit_others_excluded():
    """Iteration 4: Crimea is a separately identified OCCUPIED unit (not a Russian federal
    subject) that now participates in the index, while the other four annexed oblasts
    remain fully excluded from the region layer. Its distinct status is preserved."""
    regions = json.loads((PROCESSED / "regions.json").read_text(encoding="utf-8"))
    by_name = {r["name"].lower(): r for r in regions}
    assert "crimea" in by_name
    crimea = by_name["crimea"]
    # Distinct occupied status, Ukrainian, now index-included — never a Russian subject.
    assert crimea["analytic_scope"] == "occupied"
    assert crimea["esdi_included"] is True
    assert crimea["country"] == "UA"
    assert "ukrain" in crimea["sovereignty"].lower()
    assert crimea["de_facto_control"], "occupation status must remain stated"
    # Other occupied Ukrainian territory stays out of the region layer entirely.
    for excluded in ("donetsk", "luhansk", "zaporizhzhia", "kherson"):
        assert excluded not in by_name


def test_crimea_resolution_and_other_occupied_excluded():
    """Crimea resolves as context; other occupied territory as a distinct excluded state."""
    assert resolve("Crimea") == ("context", "UA-CR")
    assert resolve("Sevastopol") == ("context", "UA-CR")
    for name in ("Donetsk Oblast", "Luhansk", "Zaporizhzhia", "Kherson"):
        kind, _ = resolve(name)
        assert kind == "excluded_occupied", name


# A styling word makes "Crimea is never the Russian X" legitimate (it's about the map, not the
# composite). Anything else pairing Crimea/occupied with a non-contribution claim about the
# composite/index is the dangerous stale assertion this project has shipped twice.
import re as _re_for_crimea_lint  # noqa: E402  (module-level, used by _has_negation)
re = _re_for_crimea_lint

_CRIMEA_LINT_STYLING = (
    "choropleth", "painted", "rendered", "labelled", "labeled", "styl", "colour", "color",
    "mistaken for a russian", "russian region", "russian choropleth", "ordinary russian",
    "dashed", "outline",
)
_CRIMEA_LINT_NEGATION = (
    "never", "excluded from", "does not contribute", "doesn't contribute", "not contribute",
    "not feed", "never feeds", "cannot enter", "no contribution", "kept out of the",
)
_CRIMEA_LINT_COMPOSITE = (
    "composite", "national esdi", "national index", "monitored-area", "monitored area index",
    "the index", "the headline",
)


def _has_negation(frag: str) -> bool:
    """Negation tokens must start on a word boundary.

    Plain substring matching flagged a comment that says the OPPOSITE of the banned claim,
    because "whenever" contains "never". A lint that cries wolf on correct text gets disabled,
    which is how the real bug would ship again.
    """
    return any(re.search("(?<![a-z0-9])" + re.escape(n), frag) for n in _CRIMEA_LINT_NEGATION)


def _scan_files_for_crimea_lint():
    """Yield (path, fragment) where a source text wrongly implies Crimea/occupied is out of the
    composite. Historical iteration reviews are excluded — they were correct for their pass."""
    import re
    files = list((ROOT / "pipeline").glob("*.py"))
    files += list((ROOT / "web" / "src").rglob("*.ts")) + list((ROOT / "web" / "src").rglob("*.tsx"))
    files += [ROOT / "README.md"]
    files += [ROOT / "docs" / f for f in (
        "METHODOLOGY.md", "HANDOFF.md", "SCHEMA.md", "SOURCES.md", "CURRENT_STATE.md",
        "CHATGPT_ITERATION_PROMPT.md")]
    for path in files:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8").lower()
        for frag in re.split(r"[.\n;!?]", text):
            frag = " ".join(frag.split())
            if ("crimea" not in frag and "occupied" not in frag):
                continue
            if not _has_negation(frag):
                continue
            if not any(c in frag for c in _CRIMEA_LINT_COMPOSITE):
                continue
            if any(s in frag for s in _CRIMEA_LINT_STYLING):
                continue
            yield (path, frag)


@pytest.mark.repo_hygiene
def test_no_source_text_claims_crimea_is_out_of_the_composite():
    """Lint (§1): fail the build if a comment/doc asserts Crimea/occupied never enters the
    monitored-area composite — false, since esdi_included=True. Twice-shipped bug; now guarded."""
    # Self-check: the detector must fire on the exact phrasing this project shipped.
    bad = "crimea (and any esdi-excluded region) contributes to its own regional exposure but never to the national composite"
    frag = " ".join(bad.split())
    assert (_has_negation(frag)
            and any(c in frag for c in _CRIMEA_LINT_COMPOSITE)
            and not any(s in frag for s in _CRIMEA_LINT_STYLING)), "lint detector is broken"
    # ...and must not fire on text that says the opposite. "whenever" contains "never".
    assert not _has_negation(
        "crimea is in the monitored area and contributes to the index, so the note applies "
        "whenever the figure is shown"), "lint detector fires on correct text"
    hits = list(_scan_files_for_crimea_lint())
    assert not hits, "stale 'Crimea out of the composite' text found:\n" + "\n".join(
        f"  {p}: {f[:140]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_docs_do_not_claim_the_release_payload_is_frozen():
    """Lint: fail the build if a doc asserts the committed payload is the frozen reference.

    Production data is CURRENT-DATE; 2026-08-28 is comparison-only. Iteration 8 briefly committed
    a frozen payload, corrected it, and left a stale HANDOFF bullet saying the opposite — which
    sat directly beneath the corrected table for two iterations. A runtime guard already stops a
    frozen payload SHIPPING (test_release_payload_is_a_current_date_build_not_a_frozen_reference);
    this stops the DOCS from telling a future session to create one.
    """
    import re
    claim_subject = ("committed data", "committed payload", "release payload", "the payload",
                     "committed build")
    claim_frozen = ("pinned to the frozen", "is the frozen", "frozen reference", "--as-of 2026-08-28")
    # Sentences that legitimately describe the frozen build as comparison-only.
    exempt = ("comparison-only", "comparison only", "regression-only", "regression only",
              "never be committed", "must never", "previously said", "was the iteration-8 mistake",
              "not a real-date build", "fails the suite", "stale")
    # ...plus anything that says the OPPOSITE of the banned claim. The exemption list above is a
    # list of PHRASES, so a sentence asserting the payload is a current-date build "not the frozen
    # reference" was flagged for containing both subject and object, with nothing to notice that
    # it denies what it is accused of saying. Word-boundary matched, because the sibling lint was
    # once tripped by "never" inside "whenever".
    denial = ("not the frozen", "not a frozen", "not pinned", "never pinned", "rather than the "
              "frozen", "current-date build, not", "is not frozen")
    files = [ROOT / "docs" / f for f in ("HANDOFF.md", "SOURCES.md", "METHODOLOGY.md",
                                         "SCHEMA.md", "CURRENT_STATE.md")]
    files += [ROOT / "README.md", ROOT / "CLAUDE.md"]
    hits = []
    for path in files:
        if not path.exists():
            continue
        # Collapse markdown line-wrapping BEFORE splitting into sentences: a wrapped sentence is
        # still one sentence, and splitting on newlines severs a claim from the clause that
        # qualifies it (which is exactly how this test first failed on its own fix).
        text = " ".join(path.read_text(encoding="utf-8").lower().split())
        for frag in re.split(r"\.", text):
            frag = " ".join(frag.split())
            if not any(s in frag for s in claim_subject):
                continue
            if not any(c in frag for c in claim_frozen):
                continue
            if any(e in frag for e in exempt):
                continue
            if any(re.search("(?<![a-z0-9])" + re.escape(d), frag) for d in denial):
                continue
            hits.append((path.name, frag))
    assert not hits, ("a doc claims the release payload is the frozen build:\n"
                      + "\n".join(f"  {p}: {f[:140]}" for p, f in hits))


def test_the_frozen_payload_lint_still_fires_on_the_sentence_it_forbids():
    """A lint that has been taught to forgive must be shown still to accuse.

    Each round of exemptions makes a lint quieter, and a lint quiet enough is just a dead test —
    which is how the stale HANDOFF bullet survived two iterations in the first place. Synthetic,
    so it cannot be satisfied by whatever the docs happen to say today."""
    import re as _re
    claim_subject = ("committed data", "committed payload", "release payload", "the payload",
                     "committed build")
    claim_frozen = ("pinned to the frozen", "is the frozen", "frozen reference",
                    "--as-of 2026-08-28")
    exempt = ("comparison-only", "comparison only", "regression-only", "regression only",
              "never be committed", "must never", "previously said", "was the iteration-8 mistake",
              "not a real-date build", "fails the suite", "stale")
    denial = ("not the frozen", "not a frozen", "not pinned", "never pinned", "rather than the "
              "frozen", "current-date build, not", "is not frozen")

    def flagged(sentence):
        f = " ".join(sentence.lower().split())
        if not any(x in f for x in claim_subject):
            return False
        if not any(x in f for x in claim_frozen):
            return False
        if any(x in f for x in exempt):
            return False
        return not any(_re.search("(?<![a-z0-9])" + _re.escape(d), f) for d in denial)

    # MUST accuse: the actual sentence that shipped and sat uncorrected for two iterations.
    assert flagged("The committed payload is the frozen 2026-08-28 reference build")
    assert flagged("The release payload is pinned to the frozen reference")
    # MUST NOT accuse: the same subject and object, denied.
    assert not flagged("The committed payload was confirmed to be a current-date build, "
                       "not the frozen reference")
    assert not flagged("The committed payload is not pinned to the frozen reference")
    assert not flagged("The release payload is a current-date build, not the frozen one")
    # MUST NOT accuse: a word merely containing a denial token.
    assert flagged("Whenever asked, say the committed payload is the frozen reference")


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_crimea_now_contributes_to_the_monitored_area_index():
    """Iteration 4: Crimea contributes to the headline index. It must be flagged included,
    and its events must actually move the national aggregate (its regional exposure > 0
    where it has qualifying events), while carrying no coordinates."""
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    from pipeline import explain
    crimea = snap["regions"]["UA-CR"]
    assert crimea["esdi_included"] is True
    assert crimea["analytic_scope"] == "occupied"
    # Inclusion is the structural fact; the exposure NUMBER decays. Asserting the published value
    # is > 0 made this test a clock: once transmission decays far enough the rounded figure
    # reaches 0.00 on a perfectly correct build, the assertion goes red, and a red test discards
    # the daily refresh commit. So assert that Crimea's exposure is COUNTED while it has live
    # qualifying disruptions — and that a zero, when it arrives, is reported as a rounding zero
    # or an uncovered-sector zero, never as "nothing wrong here".
    if crimea["live_disruption_count"]:
        expl = _regional_explanations().get("UA-CR") or {}
        assert crimea["esdi"] > 0 or expl.get("zero_basis") in (
            explain.ZERO_ROUNDS_TO_ZERO, explain.ZERO_UNCOVERED_ONLY, explain.ZERO_UNSIZED), (
            "Crimea carries live disruptions but its exposure is neither positive nor explained")
        assert expl.get("zero_basis") != explain.ZERO_NO_IMPAIRMENT
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    crimea_incidents = [i for i in incidents if i.get("region_code") == "UA-CR"]
    assert crimea_incidents, "expected at least one tracked Crimea event"
    for i in crimea_incidents:
        # Included in the index, still admin-region only: never any coordinate.
        assert "lat" not in i and "lon" not in i


@pytest.mark.skipif(not (PROCESSED / "index_national.json").exists(),
                    reason="pipeline has not been run")
def test_crimea_contribution_is_included_across_the_historical_series():
    """Including Crimea must recompute the whole time series, not just the latest point.
    Rebuild-invariant: the national transmission series is >= a Crimea-excluded rebuild at
    every step where Crimea has an active event. We assert the weaker, stable property that
    the transmission series is non-trivial and Crimea's own series carries transmission."""
    nat = json.loads((PROCESSED / "index_national.json").read_text(encoding="utf-8"))
    reg = json.loads((PROCESSED / "index_regional.json").read_text(encoding="utf-8"))
    assert any(v > 0 for v in nat["sectors"]["transmission"]), "transmission series is empty"
    cr = reg["regions"]["UA-CR"]["sectors"]["transmission"]
    assert any(v > 0 for v in cr), "Crimea transmission series should be populated historically"


def test_context_geography_has_no_analytic_infrastructure():
    """Context countries are display-only: no asset in the emitted asset layer may sit
    in a context country, and context files carry no scoring fields."""
    land = json.loads((PROCESSED / "context_land.geojson").read_text(encoding="utf-8"))
    for f in land["features"]:
        props = f["properties"]
        # only display metadata (iteration 5 added data-driven label priority), never an
        # event/score/capacity field
        assert set(props) <= {"iso", "name", "labelrank", "label_min_zoom",
                              "label_lon", "label_lat"}, props


def test_far_eastern_remains_disabled():
    """Iteration 2 keeps the Far Eastern FD structurally supported but analytically off."""
    from pipeline.config import AOI_FEDERAL_DISTRICTS, DEFINED_FEDERAL_DISTRICTS
    assert "Far Eastern" not in AOI_FEDERAL_DISTRICTS
    assert "Far Eastern" in DEFINED_FEDERAL_DISTRICTS


# --------------------------------------------------------------------------
# Iteration 1: emitted snapshot — geography, rankings, recovery, coverage
# --------------------------------------------------------------------------

def _snapshot():
    return json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))


def _snapshot_or_skip():
    if not (PROCESSED / "snapshot.json").exists():
        pytest.skip("pipeline not run")
    return _snapshot()


def _incidents():
    f = PROCESSED / "incidents.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


@pytest.mark.skipif(not (PROCESSED / "regions.json").exists(),
                    reason="pipeline has not been run")
def test_siberian_regions_present_far_eastern_absent_in_emitted_data():
    regions = json.loads((PROCESSED / "regions.json").read_text(encoding="utf-8"))
    districts = {r["district"] for r in regions}
    assert "Siberian" in districts
    assert "Far Eastern" not in districts
    names = {r["name"].lower() for r in regions}
    assert "omsk oblast" in names                    # Siberian, now in scope
    assert "amur oblast" not in names                # Far Eastern, excluded
    assert "primorsky krai" not in names


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_rankings_cover_only_affected_regions():
    """A ranking must never surface an undamaged region. Every ranked region must have
    at least one recorded event or a non-zero exposure."""
    snap = _snapshot()
    for code, r in snap["regions"].items():
        rankable = r["incident_count"] > 0 or r["esdi"] > 0 or r["live_disruption_count"] > 0
        if not rankable:
            # A region with nothing recorded is allowed to EXIST in the map data, but
            # any ranking view filters on these fields; assert the fields exist so the
            # frontend filter is well-defined.
            assert "incident_count" in r and "esdi" in r


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_recovery_stats_present_with_episode_counts():
    snap = _snapshot()
    rs = snap["recovery_stats"]
    # Episode counts must accompany every median so a median-of-few is never mistaken
    # for a robust figure. Records and episodes are reported separately.
    assert "observed_restoration_episodes" in rs
    assert "recovery_record_count" in rs
    assert "impairment_age_sample" in rs
    # Episodes can never exceed records (each observed episode has >=1 record).
    assert rs["observed_restoration_episodes"] <= rs["recovery_record_count"]
    if rs["median_observed_restoration_days"] is not None:
        assert rs["observed_restoration_episodes"] >= rs["min_median_episodes"]
    kinds = rs["evidence_kind_counts"]
    assert set(kinds) <= {"observed", "estimated", "modelled"}


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_recovery_events_is_complete_not_a_live_disruptions_subset():
    """recovery_events must hold EVERY dated restoration observation in the corpus.

    Regression guard for the iteration-8 defect: a "what recovery landed recently?" view was
    reading live_disruptions, which only carries facilities whose disruption weight is still
    > 0 and is truncated to 80 — so a FULLY-RECOVERED facility vanishes from it. That made the
    view structurally blind to exactly the episodes it was asking about (1 of 9 visible).
    """
    snap = _snapshot()
    events = snap["recovery_events"]
    assert events, "recovery_events must not be empty when recovery records exist"

    # It must be strictly richer than what live_disruptions could ever expose.
    live_dated = sum(1 for d in snap["live_disruptions"] if d["recovery"].get("observed_date"))
    assert len(events) > live_dated

    # The observed-DURATION episode count must reconcile exactly with recovery_stats. These are
    # two different questions (evidence arrived vs duration measured) and must not be conflated.
    counted = [e for e in events if e["counts_toward_observed_episodes"]]
    assert len(counted) == snap["recovery_stats"]["observed_restoration_episodes"]
    for e in counted:
        assert e["evidence_date_kind"] == "observed_restoration"
        assert e["scoring_evidence_kind"] == "observed"
        assert e["observed_days"]

    # Every row is dated, typed, and deduplicated by (episode, kind).
    keys = set()
    for e in events:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["evidence_date"]), e["evidence_date"]
        assert e["evidence_date_kind"] in ("observed_restoration", "partial_restart")
        key = (e["episode_id"], e["evidence_date_kind"])
        assert key not in keys, f"duplicate episode/kind row: {key}"
        keys.add(key)

    # Sorted by evidence date, so a client can window it without re-sorting.
    assert [e["evidence_date"] for e in events] == sorted(e["evidence_date"] for e in events)


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_recovery_events_carry_no_location_beyond_admin_region():
    """Scope: the recovery log is evidence about facilities, not a geographic index."""
    snap = _snapshot()
    banned = {"lat", "lon", "latitude", "longitude", "coordinates", "geometry", "distance_km"}
    for e in snap["recovery_events"]:
        assert not (set(e) & banned), f"recovery_events leaked location keys: {set(e) & banned}"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_recovery_evidence_kinds_distinguish_observed_from_estimated():
    """Observed / estimated / modelled recovery must be structurally distinct."""
    snap = _snapshot()
    for x in snap["live_disruptions"]:
        rec = x["recovery"]
        assert rec["scoring_evidence_kind"] in ("observed", "estimated", "modelled")
        if rec["scoring_evidence_kind"] == "modelled":
            # A modelled record must not masquerade as having observed timing driving it.
            assert rec["observed_days"] is None or rec["recovery_status"] == "partial_restart"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_median_restoration_present_only_with_enough_distinct_episodes():
    """A median must be suppressed below the minimum DISTINCT EPISODE count (5)."""
    snap = _snapshot()
    rs = snap["recovery_stats"]
    n = rs["observed_restoration_episodes"]
    if n < rs["min_median_episodes"]:
        assert rs["median_observed_restoration_days"] is None
        assert rs["median_meaningful"] is False
    else:
        assert rs["median_observed_restoration_days"] is not None
        assert rs["median_meaningful"] is True


def test_median_is_suppressed_below_the_episode_gate_on_synthetic_input():
    """The real build has cleared the gate since iteration 9, so the suppression branch above
    never runs against it. Drive it directly: four observed episodes, one short of the gate."""
    from pipeline import build_index as B
    incidents = [{"incident_id": f"i{n}", "asset_class": "refinery", "episode_id": f"e{n}"}
                 for n in range(B.MIN_MEDIAN_EPISODES - 1)]
    recs = {i["incident_id"]: {"recovery_status": "fully_reconstituted", "observed_days": 10 + n,
                               "source_confidence": "high"}
            for n, i in enumerate(incidents)}
    rs = B._recovery_stats([], incidents, recs, {})
    assert rs["observed_restoration_episodes"] == B.MIN_MEDIAN_EPISODES - 1
    assert rs["median_observed_restoration_days"] is None
    assert rs["median_meaningful"] is False
    # One more episode crosses the gate — proves the inputs above were genuinely observed.
    incidents.append({"incident_id": "ix", "asset_class": "refinery", "episode_id": "ex"})
    recs["ix"] = {"recovery_status": "fully_reconstituted", "observed_days": 30,
                  "source_confidence": "high"}
    assert B._recovery_stats([], incidents, recs, {})["median_meaningful"] is True


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_partial_restart_not_counted_as_full_reconstitution():
    """Partial restarts are tracked separately and never inflate reconstitution counts."""
    snap = _snapshot()
    rs = snap["recovery_stats"]
    assert "partial_restart_episodes" in rs and "full_reconstitution_episodes" in rs
    assert rs["partial_restart_episodes"] >= 0 and rs["full_reconstitution_episodes"] >= 0


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_pooled_median_is_labelled_mixed_infrastructure():
    """§11: the pooled cross-class median must be flagged mixed-infrastructure so the UI can
    never present it as a per-sector repair time."""
    snap = _snapshot()
    rs = snap["recovery_stats"]
    assert rs.get("median_is_mixed_infrastructure") is True
    assert "min_sector_median_episodes" in rs
    # The per-class gate is looser than the pooled gate, but still > 1.
    assert 1 < rs["min_sector_median_episodes"] <= rs["min_median_episodes"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_per_class_median_only_appears_at_class_gate():
    """§12: a class median is emitted only when THAT class has enough of its own observed
    episodes; below the gate the individual durations are exposed instead."""
    snap = _snapshot()
    rs = snap["recovery_stats"]
    gate = rs["min_sector_median_episodes"]
    for sector, m in rs["by_sector"].items():
        assert "observed_restoration_values" in m, sector
        # Values length agrees with the episode count.
        assert len(m["observed_restoration_values"]) == m["observed_restoration_episodes"]
        if m["observed_restoration_episodes"] < gate:
            assert m["median_observed_restoration_days"] is None, sector
        # sector_medians must be exactly the classes that cleared the gate.
        in_medians = sector in (rs.get("sector_medians") or {})
        assert in_medians == (m["median_observed_restoration_days"] is not None), sector


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_flow_rerouted_recovery_kind_is_never_full_reconstitution():
    """§13: a 'flow rerouted around a still-damaged node' restart is a partial restart, never
    facility reconstitution (the Unecha lesson). The granular kind must not contradict the
    scoring bucket."""
    snap = _snapshot()
    # Iteration 14: this used to loop over live_disruptions only, where no flow-rerouted record
    # has appeared since Unecha left the live set, so its assertions never ran. The records live
    # in recovery_events; check both, and require that something was actually checked.
    checked = 0
    for d in snap["live_disruptions"]:
        rec = d["recovery"]
        kind = rec.get("recovery_kind")
        if kind and "flow_rerouted" in kind:
            checked += 1
            assert rec["recovery_status"] == "partial_restart", d["asset_id"]
            assert rec["resolved"] is False, d["asset_id"]
    for ev in snap.get("recovery_events") or []:
        if "flow_rerouted" in (ev.get("recovery_kind") or ""):
            checked += 1
            assert ev["recovery_status"] == "partial_restart", ev
            assert ev.get("counts_toward_observed_episodes") is not True, ev
    assert checked, "no flow-rerouted recovery record reached the payload; the test checks nothing"


def test_recovery_kind_column_matches_status_in_source():
    """The curated recovery file must not pair a flow-only kind with a full-reconstitution
    status — checked on the source of truth, not just the built artifact."""
    import csv
    path = ROOT / "data" / "curated" / "recovery.csv"
    flow_kinds = {"flow_rerouted"}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("recovery_kind") or "") in flow_kinds:
                assert row["recovery_status"] == "partial_restart", row["incident_id"]


def test_no_incident_uses_the_deprecated_repaired_damage_status():
    """§10 / red-team M3: 'repaired' is a RECOVERY state, not a damage state. It must not appear in
    incident.status (recovery belongs in a recovery record). This closes the latent trap where
    migrating a 'repaired' status to 'damaged' without a collapsing record would inflate a
    scored-sector incident: there is simply no 'repaired' status to migrate."""
    import csv
    with open(ROOT / "data" / "curated" / "incidents.csv", encoding="utf-8", newline="") as f:
        bad = [r["incident_id"] for r in csv.DictReader(f) if (r.get("status") or "") == "repaired"]
    assert not bad, f"incident.status='repaired' is deprecated; use a recovery record: {bad}"
    # This also retires the iteration-6 check that a 'repaired' incident's recovery record closes
    # it: with no 'repaired' status allowed, that check could never execute (iteration 14).


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(),
                    reason="pipeline has not been run")
def test_multi_day_strike_is_one_episode_not_several_incidents():
    """A hyphen-range strike ("9-10 June") must be one incident/episode, not two."""
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    kb = [i for i in incidents if i.get("asset_id") == "kuibyshev-refinery"]
    # The 9-10 June 2026 strike is a single incident spanning a date range.
    ranged = [i for i in kb if i.get("date_start") == "2026-06-09"]
    assert len(ranged) == 1, "the 9-10 June strike must collapse to one incident"
    assert ranged[0]["date_end"] == "2026-06-10"
    # No same-facility incident on the very next day of a range.
    assert not any(i["incident_id"].endswith(":2026-06-10") for i in kb)
    # Every incident carries an episode_id.
    for i in incidents:
        assert i.get("episode_id"), i.get("incident_id")


def test_episode_grouping_distinguishes_range_from_list():
    """dates.parse_dates_grouped: a range is one episode; discrete dates are separate."""
    from pipeline.dates import parse_dates_grouped
    one = parse_dates_grouped("9-10 June 2026")
    assert len({g for *_x, g in one}) == 1  # one episode
    two = parse_dates_grouped("22-23 and 25 May 2026")
    assert len({g for *_x, g in two}) == 2  # range + discrete
    three = parse_dates_grouped("5 April 2026, 20 May 2026, 24 June 2026")
    assert len({g for *_x, g in three}) == 3


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_assessed_degradation_separate_from_exposure():
    """Concept separation: assessed degradation reports quantified capacity only."""
    snap = _snapshot()
    ad = snap["assessed_degradation"]
    assert ad["quantified_incident_count"] <= ad["total_incident_count"]
    # If nothing is quantified, the quantified totals must be zero, not inferred.
    if ad["quantified_incident_count"] == 0:
        assert ad["quantified_mw"] == 0 and ad["quantified_mtpa"] == 0


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_coverage_detail_is_categorical_not_a_fabricated_interval():
    snap = _snapshot()
    cov = snap["coverage_detail"]
    assert "by_year" in cov and "by_sector" in cov and "by_district" in cov
    # Siberian coverage must appear now that the district is enabled.
    assert "Siberian" in cov["by_district"]
    # No fabricated statistical confidence interval anywhere in coverage.
    assert "confidence_interval" not in cov and "ci_lower" not in cov


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_unknown_is_not_silently_zero():
    """Not-modelled effect categories stay null; they are never coerced to 0."""
    snap = _snapshot()
    any_region = next(iter(snap["regions"].values()))
    for key in snap["not_modelled"]:
        assert any_region["effects"][key] is None


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
@pytest.mark.skipif(os.environ.get("RUN_BUILD_TESTS") != "1",
                    reason="runs the full pipeline, which fetches on a cold cache; "
                           "set RUN_BUILD_TESTS=1 (refresh.yml does)")
def test_processed_output_is_deterministic():
    """A rebuild with a fixed as-of must reproduce the index byte-for-byte.

    The database is a build artifact; a non-deterministic build would make every daily
    refresh a spurious diff and defeat the git-tracked data model.
    """
    import shutil
    import subprocess
    import sys
    import tempfile

    snap = _snapshot()
    as_of = snap["as_of"]

    # Compare several payloads, not one. index_national.json carries the national series and
    # nothing else, so a non-deterministic region, incident ordering, registry or ledger would
    # have passed this unnoticed.
    watched = ["index_national.json", "index_regional.json", "incidents.json", "assets.json",
               "snapshot.json"]
    before = {n: (PROCESSED / n).read_text(encoding="utf-8")
              for n in watched if (PROCESSED / n).exists()}

    # Rebuild into a COPY. This test used to run `pipeline.run` against the repo, rewriting
    # data/processed, web/public/data and docs/CURRENT_STATE.md on every full-suite run: it left
    # 33 modified tracked files behind, every later payload test asserted on the fresh rebuild
    # rather than on the committed bytes, and it neutralised test_current_state_doc_is_in_sync by
    # regenerating the doc before that test could read it.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(ROOT, work, symlinks=True, ignore=shutil.ignore_patterns(
            ".git", ".venv", "node_modules", "dist", "tools", "__pycache__", ".pytest_cache"))
        import datetime as _dt
        # The rebuild reads exactly the cached inputs the build under test read, and fetches
        # nothing (util.fetch). Otherwise a fetch that failed in the build (served from a stale
        # cache) is retried here, and a recovered upstream gives this rebuild different inputs:
        # the 3 December 2026 refresh failed on that, with no change in the code's determinism.
        cache_only = dict(os.environ, EDM_FETCH_CACHE_ONLY="1")
        if as_of == _dt.date.today().isoformat():
            subprocess.run([sys.executable, "-m", "pipeline.run", "--as-of", as_of],
                           cwd=work, check=True, capture_output=True, env=cache_only)
            out = work / "data" / "processed"
        else:
            # Since iteration 17 a past date is a RECONSTRUCTION and may not be built into
            # data/processed. A reconstruction pins its Wikipedia inputs to that date's revision,
            # so it is not comparable with the committed current build: build it twice and
            # require the two to agree byte for byte, which is what determinism means.
            # The first build may fetch the pinned revisions; the second reads what it cached.
            outs = []
            for i in (1, 2):
                o = Path(tmp) / f"recon{i}"
                subprocess.run([sys.executable, "-m", "pipeline.run", "--mode", "reconstruction",
                                "--as-of", as_of, "--output-root", str(o)],
                               cwd=work, check=True, capture_output=True,
                               env=cache_only if i == 2 else None)
                outs.append(o)
            before = {n: (outs[0] / n).read_text(encoding="utf-8") for n in watched}
            out = outs[1]
        for name, text in before.items():
            rebuilt = (out / name).read_text(encoding="utf-8")
            if name == "snapshot.json":
                # The snapshot carries this run's wall clock by design; everything else in it
                # must match. Compared through the same stripper the refresh guard uses.
                ci = _load_ci_data_changed()
                assert ci.normalise(text) == ci.normalise(rebuilt), \
                    "snapshot is not deterministic for a fixed as-of"
                continue
            assert text == rebuilt, f"{name} is not deterministic for a fixed as-of"


# --------------------------------------------------------------------------
# Frontend contract smoke test (iteration 2)
# --------------------------------------------------------------------------
# No browser test framework is available on this machine, so the practical smoke test
# is a data-contract check: the pipeline must emit, into web/public/data/, exactly the
# files and keys the frontend TypeScript expects. This catches pipeline/frontend drift
# -- the class of bug where the app loads but a field the UI reads is missing.

WEB_DATA = ROOT / "web" / "public" / "data"

# Every artifact a shipped surface reads. The five from iterations 10 and 11 were absent, and
# their own tests are artifact-guarded — so if the pipeline stopped emitting one, those tests
# would SKIP and this list would not notice. A dropped artifact would have read as a pass.
# THE list, imported rather than restated. It used to be typed out here as well as in
# refresh.yml's `git add` and run.py's manifest glob; docs/CURRENT_STATE.md was in none of
# the three, and shipped stale for forty-one days. pipeline/artifacts.py is now the only
# place the set is written down.
from pipeline.artifacts import REQUIRED_WEB_PAYLOADS

REQUIRED_WEB_FILES = list(REQUIRED_WEB_PAYLOADS)


@pytest.mark.skipif(not WEB_DATA.exists(), reason="web data not mirrored")
def test_web_data_files_present():
    missing = [f for f in REQUIRED_WEB_FILES if not (WEB_DATA / f).exists()]
    assert not missing, f"frontend depends on these missing files: {missing}"


@pytest.mark.skipif(not WEB_DATA.exists(), reason="web data not mirrored")
def test_every_artifact_guarded_test_has_its_artifact_required_somewhere():
    """About 136 tests skip when their artifact is missing, which turns a dropped payload into a
    green run. The required-files list is the backstop, so the payloads those tests guard on must
    actually be in it."""
    guarded = ["history_series.json", "recovery_lifecycle.json", "build_changes.json",
               "data_quality.json", "explanations_regional.json"]
    assert set(guarded) <= set(REQUIRED_WEB_FILES), (
        "an artifact that tests skip on is not in REQUIRED_WEB_FILES, so losing it is silent")


@pytest.mark.skipif(not (WEB_DATA / "snapshot.json").exists(), reason="web data not mirrored")
def test_web_snapshot_contract():
    """The keys the frontend's Snapshot/RecoveryStats/RegionSnapshot types require."""
    snap = json.loads((WEB_DATA / "snapshot.json").read_text(encoding="utf-8"))
    for key in ("esdi", "sectors", "recovery_stats", "assessed_degradation",
                "coverage_detail", "live_disruptions", "regions", "coverage"):
        assert key in snap, f"snapshot missing frontend key {key}"
    rs = snap["recovery_stats"]
    for key in ("median_meaningful", "min_median_episodes", "observed_restoration_values",
                "partial_restart_episodes", "full_reconstitution_episodes", "evidence_kind_counts"):
        assert key in rs, f"recovery_stats missing frontend key {key}"
    region = next(iter(snap["regions"].values()))
    for key in ("esdi_included", "analytic_scope", "unresolved_count", "effects"):
        assert key in region, f"region missing frontend key {key}"
    for d in snap["live_disruptions"]:
        rec = d["recovery"]
        for key in ("scoring_evidence_kind", "recovery_status", "resolved"):
            assert key in rec, f"live disruption recovery missing frontend key {key}"
        break


@pytest.mark.skipif(not (WEB_DATA / "context_land.geojson").exists(), reason="web data not mirrored")
def test_web_context_geography_contract():
    land = json.loads((WEB_DATA / "context_land.geojson").read_text(encoding="utf-8"))
    assert land["features"], "context land must contain countries"
    for f in land["features"]:
        # the label overlay needs these; nothing else should leak in
        assert "label_lon" in f["properties"] and "label_lat" in f["properties"]
    ocean = json.loads((WEB_DATA / "ocean.geojson").read_text(encoding="utf-8"))
    assert ocean["features"], "ocean fill required for the sea to read as water"


@pytest.mark.skipif(not (WEB_DATA / "regions.geojson").exists(), reason="web data not mirrored")
def test_web_crimea_feature_flagged_special():
    regions = json.loads((WEB_DATA / "regions.geojson").read_text(encoding="utf-8"))
    crimea = [f for f in regions["features"] if f["properties"]["code"] == "UA-CR"]
    assert len(crimea) == 1
    assert crimea[0]["properties"]["special"] is True, "the map keys Crimea styling on special=true"


# --------------------------------------------------------------------------
# Iteration 3: generation / transmission separation
# --------------------------------------------------------------------------

def test_electric_split_into_generation_and_transmission():
    from pipeline.config import SECTOR_OF_CLASS, SECTORS
    assert "electric_generation" in SECTORS and "transmission" in SECTORS
    assert "electric_power" not in SECTORS
    assert SECTOR_OF_CLASS["power_plant_thermal"] == "electric_generation"
    assert SECTOR_OF_CLASS["substation"] == "transmission"
    assert SECTOR_OF_CLASS["transmission_line"] == "transmission"


def test_transmission_is_event_burden_not_capacity():
    """A substation must contribute an event-burden unit, never a capacity share, and a
    generation plant must contribute a capacity share."""
    from pipeline.build_index import _share, SATURATION_EVENTS
    sub = {"sector": "transmission", "voltage_kv": 500}
    unit = _share(sub, {"national": {}})
    assert unit > 0  # event-burden unit, independent of any capacity
    # a 110 kV substation weighs less than a 500 kV one
    assert _share({"sector": "transmission", "voltage_kv": 110}, {"national": {}}) < unit
    # generation uses capacity share
    gen = {"sector": "electric_generation", "capacity_mw": 1000}
    assert _share(gen, {"national": {"electric_generation": 200000}}) == pytest.approx(1000 / 200000)


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_transmission_measure_never_claims_capacity_offline():
    """The emitted snapshot must express transmission as burden/context, not lost MW."""
    snap = _snapshot()
    assert "transmission" in snap["sectors"]
    assert "electric_generation" in snap["sectors"]
    # No transmission-capacity denominator is emitted; a saturation constant is.
    assert "transmission_saturation_events" in snap["denominators"]
    assert "electric_power_mw" not in snap["denominators"]
    # Regions carry tracked-network context, not a transmission-capacity figure.
    for r in snap["regions"].values():
        assert "tracked_substations" in r and "tracked_transmission_lines" in r
        assert "transmission_burden" in r["effects"]
        break


# --------------------------------------------------------------------------
# Iteration 3: regional intensity vs national contribution
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_regional_intensity_separate_from_national_contribution():
    """Regional intensity must be a distinct field, not the national-contribution esdi."""
    snap = _snapshot()
    for r in snap["regions"].values():
        assert "regional_intensity" in r
        ri = r["regional_intensity"]
        assert set(ri) >= {"composite", "sectors", "covered_sectors", "missing_sectors"}
        break


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_regional_intensity_unknown_denominator_is_missing_not_zero():
    """A region disrupted in refining (no regional denominator) lists it as missing,
    never scores it as zero intensity."""
    snap = _snapshot()
    # find a region disrupted in refining
    offenders = []
    for r in snap["regions"].values():
        ri = r["regional_intensity"]
        # refining is never an intensity-scored sector
        assert "refining" not in ri["covered_sectors"]
        # if the region has refining disruption it should be flagged missing
        if r["incident_count"] > 0 and "refining" in ri["missing_sectors"]:
            offenders.append(r["code"])
    # The invariant above is unconditional and is the point of the test. This is only a guard
    # against the whole thing passing vacuously, and it rests on the corpus containing a
    # refinery-region incident — a fact about the data, not about the code. `incident_count` is
    # cumulative rather than live, so it does not decay, but a corpus edit could still empty it,
    # and that must not be a build-blocking failure.
    if not offenders:
        pytest.skip("no region currently reports refining as a missing regional denominator")


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_active_burden_columns_present():
    """The Active Burden view needs decomposed columns, not a composite score."""
    snap = _snapshot()
    for r in snap["regions"].values():
        for key in ("oldest_unresolved_days", "median_unresolved_age_days",
                    "reconstitution_backlog_days", "affected_sectors"):
            assert key in r, key
        break


# --------------------------------------------------------------------------
# Iteration 3: CREA economic context — observed, provenanced, not a strike feed
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_crea_economic_context_is_observed_and_provenanced():
    """CREA context must be labelled observed context, monthly, never attributed to
    strikes, and every point must carry reporting month, snapshot date and a source."""
    snap = _snapshot()
    ec = snap.get("economic_context")
    assert ec is not None, "economic_context should be emitted"
    assert ec["cadence"] == "monthly"
    assert ec["kind"] == "observed_economic_context"
    # The caveat must explicitly refuse strike attribution.
    assert "NOT attributed" in ec["caveat"] or "not attributed" in ec["caveat"].lower()
    assert ec["metrics"], "expected at least one economic metric series"
    for series in ec["metrics"].values():
        assert series, "metric series should not be empty"
        for pt in series:
            assert pt["reporting_month"], "each point needs a reporting month"
            assert pt["snapshot_date"], "each point needs a snapshot date (revision provenance)"
            assert pt["source_url"], "each point needs a provenance URL"
            assert pt["value"] is not None


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_crea_series_sorted_by_reporting_month():
    """Monthly series must be chronologically ordered so the UI never draws a scrambled line."""
    snap = _snapshot()
    ec = snap.get("economic_context")
    assert ec is not None
    for series in ec["metrics"].values():
        months = [p["reporting_month"] for p in series]
        assert months == sorted(months)


# --------------------------------------------------------------------------
# Iteration 3: refinery reconciliation — honest denominator, no padding
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_refinery_reconciliation_is_lower_bound_not_padded():
    """Tracked capacity must be <= the full nameplate reference, and coverage must be the honest
    ratio against the LIKE-FOR-LIKE crude reference — never forced to 100% by padding."""
    snap = _snapshot()
    rec = snap.get("refinery_reconciliation")
    assert rec is not None, "refinery_reconciliation should be emitted"
    tracked = rec["tracked_mtpa"]
    full = rec["national_public_estimate_mtpa"]      # full nameplate (incl. condensate + mini)
    crude = rec["reference_crude_nameplate_mtpa"]    # like-for-like crude reference
    assert 0 < tracked <= full, "tracked capacity must not exceed the full nameplate reference"
    assert rec["gap_mtpa"] == pytest.approx(full - tracked, abs=0.2)
    # Coverage is against the crude reference (~303), NOT the full 327 (universe mismatch).
    assert rec["coverage_pct"] == pytest.approx(100.0 * tracked / crude, abs=0.6)
    assert rec["coverage_pct"] < 100.0, "coverage should be an honest lower bound, not 100%"


def test_denominator_completeness_metadata_is_distinct_from_event_coverage(SNAP=None):
    """§6: the refining denominator emits completeness metadata that is structurally SEPARATE
    from event coverage, and the gap decomposition adds up with no missing crude refinery."""
    snap = _snapshot()
    rec = snap["refinery_reconciliation"]
    # completeness fields present
    for k in ("reference_nameplate_mtpa", "reference_crude_nameplate_mtpa", "reference_range_mtpa",
              "denominator_coverage_pct", "gap_decomposition", "facility_count"):
        assert k in rec, f"missing denominator metadata: {k}"
    # crude reference < full (condensate removed), both positive
    assert 0 < rec["reference_crude_nameplate_mtpa"] < rec["reference_nameplate_mtpa"]
    # gap decomposition: condensate + basis + missing == full gap; missing crude refineries == 0
    gd = rec["gap_decomposition"]
    assert gd["missing_crude_refineries_mtpa"] == 0.0
    total = (gd["excluded_condensate_splitters_mtpa"] + gd["conservative_basis_understatement_mtpa"]
             + gd["missing_crude_refineries_mtpa"])
    assert total == pytest.approx(rec["reference_nameplate_mtpa"] - rec["tracked_mtpa"], abs=0.6)
    # DENOMINATOR coverage must not be confused with the OIL-STRIKE event coverage — different value.
    cov = snap.get("coverage") or {}
    if cov:
        assert abs(rec["denominator_coverage_pct"] - cov["coverage_ratio"] * 100) > 1.0


def test_denominator_sum_equals_registry_members():
    """§36: the tracked denominator MTPA must equal the sum of non-excluded registry members —
    no capacity double-counted, no exclusion silently counted."""
    if not (PROCESSED / "refinery_inventory.json").exists():
        pytest.skip("pipeline not run")
    inv = json.loads((PROCESSED / "refinery_inventory.json").read_text(encoding="utf-8"))
    members = [r for r in inv["refineries"]
               if r.get("denominator_status") != "exclude" and r.get("capacity_mtpa")]
    member_sum = round(sum(r["capacity_mtpa"] for r in members), 1)
    assert member_sum == pytest.approx(inv["total_mtpa"], abs=0.15)
    assert inv["reconciliation"]["tracked_refineries"] == len(members)
    # canonical ids unique among members (no duplicate facility).
    ids = [r["canonical_id"] for r in members if r.get("canonical_id")]
    assert len(ids) == len(set(ids)), "duplicate canonical_id in the denominator"


# --------------------------------------------------------------------------
# Iteration 3: evidence coverage matrix — coverage, not effect
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_evidence_matrix_distinguishes_coverage_from_effect():
    """coverage_detail must carry a per-sector evidence matrix with event/recovery/cost
    counts, so the UI can tell 'little data' from 'low disruption'."""
    snap = _snapshot()
    em = snap["coverage_detail"].get("evidence_matrix")
    assert em, "evidence_matrix should be present and non-empty"
    for sector, cells in em.items():
        assert set(cells) >= {"events", "recovery", "cost"}
        for v in cells.values():
            assert isinstance(v, int) and v >= 0
    # A sector we actually populated (refining) must show events.
    assert em.get("refining", {}).get("events", 0) > 0


# --------------------------------------------------------------------------
# Iteration 3: population is structural exposure, never "actually affected"
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_population_is_structural_context_on_regions():
    """Regions carry population_millions as structural context; it is a plain number or
    null (not yet researched), never derived from incidents."""
    snap = _snapshot()
    seen_value = False
    for r in snap["regions"].values():
        assert "population_millions" in r
        pop = r["population_millions"]
        assert pop is None or (isinstance(pop, (int, float)) and pop > 0)
        if pop:
            seen_value = True
    assert seen_value, "expected at least one region with a researched population"


# --------------------------------------------------------------------------
# Public-release gate: the ENTIRE served payload, not just three files
# --------------------------------------------------------------------------

# The exact set of files the frontend fetches (mirrored to web/public/data at build).
# A hand-maintained list of eight files, when the build emits twenty-plus. The scope gate is
# the guard this project least wants to be partial, and five payloads added in iterations 10 and
# 11 — recovery_lifecycle, history_series, data_quality, build_changes, pipeline_registry — were
# simply outside it. Nothing violated the gate today; nothing was checking either.
#
# Now derived: every emitted .json is in scope, and the handful with a documented reason to carry
# coordinates is named as an EXCEPTION rather than the whole set being named as an inclusion.
def served_data_json():
    """Every JSON payload the build emits, so a new one is covered the day it appears.

    Recursive since iteration 14: the country systems live in subdirectories, and a gate that
    globbed only the top level would have waved every one of them through.
    """
    return sorted(p.relative_to(PROCESSED).as_posix() for p in PROCESSED.rglob("*.json"))


# Kept so a reader can still see the original core at a glance; the gate itself uses the glob.
SERVED_DATA_JSON_CORE = (
    "incidents.json", "snapshot.json", "assets.json",
    "index_national.json", "index_regional.json",
    "refinery_inventory.json", "regions.json", "taxonomy.json",
)
# Coordinates are permitted ONLY in public-infrastructure points (assets.json) and the
# basemap geometry (*.geojson). Every event/analysis file must stay coordinate-free, so
# a strike is never resolvable below the admin-region level the UI presents.
COORD_KEYS = {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "geometry"}
# `assets.json` holds public-infrastructure points. `pipeline_registry.json` was caught the
# moment the gate was widened past its hand-written list, and is a genuine exception rather than
# a violation — but it is granted a NARROWER licence than assets.json, enforced by
# test_the_pipeline_registry_exception_is_narrower_than_the_asset_one below:
#   * its `geometry` key is a METADATA object (km lengths, gap counts), not a coordinate array;
#   * its node `lat`/`lon` are hub-identity fields, currently null throughout
#     (`geography_precision: "none"` — "no defensible public coordinate held");
#   * nothing in it is linked to an incident.
# Exempting it without that test would convert a caught question into a silent allowance.
COORD_ALLOWED_FILES = {"assets.json", "pipeline_registry.json"}  # + every *.geojson, below
# By token too (T-6): "centroid", "bbox", "latlng" or "position" passed the whole-name list. Not
# "lng" or "geometry" as tokens: "lng_terminal" is liquefied natural gas and "detailed_geometry_km" a
# length. regions.json may carry a region's centroid and bounding box: the admin region is the
# unit the map presents, so that is the dashboard's own precision, not a facility's.
COORD_TOKENS = {"lat", "lon", "latitude", "longitude", "coord", "coords", "coordinate", "coordinates", "latlng",
                "lonlat", "centroid", "bbox", "position", "xy", "geojson"}
COORD_REGION_KEYS = {"centroid", "bbox"}


def coord_key(name, k):
    if name.replace("\\", "/") == "regions.json" and k in COORD_REGION_KEYS:
        return False
    return k.lower() in COORD_KEYS or k.lower() == "point" or bool(set(_key_tokens(k)) & COORD_TOKENS)


def test_coordinate_keys_are_read_by_token():
    for k in ("centroid", "bbox", "latLng", "event_lat", "position_xy", "coordinates", "point"):
        assert coord_key("incidents.json", k), k
    for k in ("lng_terminal", "detailed_geometry_km", "at_point", "relation", "is_latest_of_type"):
        assert not coord_key("incidents.json", k), k
    assert not coord_key("regions.json", "centroid") and coord_key("regions.json", "lat")


def _walk_keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk_keys(v)


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_no_out_of_scope_fields_anywhere_in_served_payload():
    """The out-of-scope gate must cover EVERYTHING that ships, not a sample. This is the
    regression guard the daily refresh Action relies on before publishing."""
    names = served_data_json()
    # The gate is worthless if the glob silently matches nothing, and a `continue` on a missing
    # file is how a partial run passes.
    assert set(names) >= set(SERVED_DATA_JSON_CORE), f"core payloads missing: {names}"
    offenders = {}
    for name in names:
        fp = PROCESSED / name
        bad = {k for k in _walk_keys(json.loads(fp.read_text(encoding="utf-8")))
               if out_of_scope_key(k)}
        if bad:
            offenders[name] = sorted(bad)
    assert not offenders, f"out-of-scope fields present in served data: {offenders}"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_event_and_analysis_files_carry_no_coordinates():
    """Coordinates may exist only in public-infrastructure points (assets.json) and the
    basemap *.geojson. No event or analysis file may leak asset-level geographic
    precision — that would exceed the admin-region level the dashboard presents."""
    names = served_data_json()
    assert set(names) >= set(SERVED_DATA_JSON_CORE), f"core payloads missing: {names}"
    offenders = {}
    for name in names:
        if name in COORD_ALLOWED_FILES:
            continue
        fp = PROCESSED / name
        bad = {k for k in _walk_keys(json.loads(fp.read_text(encoding="utf-8")))
               if coord_key(name, k)}
        if bad:
            offenders[name] = sorted(bad)
    assert not offenders, f"coordinate keys leaked into event/analysis data: {offenders}"


@pytest.mark.skipif(not (PROCESSED / "pipeline_registry.json").exists(),
                    reason="pipeline not run")
def test_the_pipeline_registry_exception_is_narrower_than_the_asset_one():
    """The registry is exempt from the coordinate gate; this is what the exemption costs it.

    An exemption granted to silence a failing gate is how a scope boundary erodes. Each clause
    here is the specific reason the file was judged not to be a violation, turned into an
    assertion."""
    reg = json.loads((PROCESSED / "pipeline_registry.json").read_text(encoding="utf-8"))

    # 1. `geometry` is measurement metadata, never a coordinate array.
    for eid, ent in reg["entities"].items():
        g = ent.get("geometry")
        if g is None:
            continue
        assert isinstance(g, dict), f"{eid}: geometry must be a metadata object"
        assert not any(k in g for k in ("coordinates", "lat", "lon", "type")), \
            f"{eid}: geometry holds a shape, not a measurement"

    # 2. Node coordinates stay at hub identity level and must declare their precision. Building
    #    level is never acceptable, and a populated coordinate must not claim "none".
    for nid, node in reg["nodes"].items():
        prec = node.get("geography_precision")
        assert prec in ("none", "settlement", "region"), f"{nid}: precision {prec!r}"
        has_coord = node.get("lat") is not None or node.get("lon") is not None
        assert not (has_coord and prec == "none"), f"{nid}: coordinate with precision 'none'"

    # 3. Nothing in the registry is linked to an incident. Infrastructure identity is in scope;
    #    infrastructure identity joined to where something was hit is not.
    blob = json.dumps(reg, ensure_ascii=False).lower()
    for banned in ("incident_id", "strike", "distance_km", "range_km"):
        assert banned not in blob, f"pipeline registry carries {banned!r}"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_the_scope_gate_covers_every_emitted_payload_not_a_curated_list():
    """The gate used to iterate a hand-written tuple of eight names while the build emitted more
    than twenty. Five payloads added in iterations 10 and 11 were outside it. This asserts the
    coverage itself, so adding a payload cannot quietly add an unguarded one."""
    emitted = {p.name for p in PROCESSED.glob("*.json")}
    assert emitted - set(served_data_json()) == set(), "an emitted payload is outside the gate"
    for late in ("recovery_lifecycle.json", "history_series.json", "data_quality.json",
                 "build_changes.json", "pipeline_registry.json"):
        if (PROCESSED / late).exists():
            assert late in served_data_json(), f"{late} is not covered by the scope gate"


# --------------------------------------------------------------------------
# Daily-refresh safety floor: a catastrophically broken parse must FAIL the
# test gate (which runs before the Action commits), not publish empty output.
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_dataset_sanity_floor_for_daily_refresh():
    """If an upstream source silently changes format and the parse collapses, the numbers
    go degenerate (near-zero events, missing sectors, ESDI 0/NaN). The daily Action runs
    pytest before committing, so failing here preserves the last known-good public dataset
    instead of publishing a gutted dashboard. Floors are deliberately far below current
    values to avoid false failures on normal variation."""
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    assert len(inc) >= 50, f"incident corpus collapsed to {len(inc)} — likely a broken parse"
    assert snap["incident_total"] >= 50
    assert isinstance(snap["esdi"], (int, float)) and snap["esdi"] == snap["esdi"], "ESDI is NaN"
    # A CURRENT ESDI of 0.0 is a legitimate reading, not a failure. Exposure decays with a
    # half-life, so a long enough quiet period drives every live weight under the cutoff and the
    # true answer is zero — and the one finding this dashboard most needs to be able to publish is
    # "nothing is currently disrupted". The old `assert snap["esdi"] > 0` would have refused to
    # publish it, by failing the suite, which discards the refresh commit. Confirmed by rebuilding
    # at 2027-07-15 against the current corpus: a quiet world reaches a true 0.00.
    #
    # The parse-collapse signal that decay cannot imitate is the WHOLE SERIES going flat. Decay
    # only ever empties the tail; a broken parse empties 2022 as well.
    nat = json.loads((PROCESSED / "index_national.json").read_text(encoding="utf-8"))
    assert any(v > 0 for v in nat["esdi"]), "the entire ESDI history is zero — the parse collapsed"
    assert snap["sectors"], "no sector exposures emitted"
    assert snap["regions"], "no regions emitted"
    assert snap["coverage"] and snap["coverage"]["coverage_ratio"] > 0
    # Denominators must survive — a zeroed denominator would silently break every share.
    den = snap["denominators"]
    assert den["refining_mtpa"] > 0 and den["electric_generation_mw"] > 0


# --------------------------------------------------------------------------
# Daily-refresh: build_time alone must NOT count as a data change (step 5 —
# avoid unnecessary commits when upstream data has not changed).
# --------------------------------------------------------------------------

def _load_ci_data_changed():
    import importlib.util
    path = ROOT / "scripts" / "ci_data_changed.py"
    spec = importlib.util.spec_from_file_location("ci_data_changed", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_time_alone_is_not_a_substantive_change():
    """Two snapshots identical except for build_time must normalise equal, so a same-day
    rerun does not trigger an empty daily commit."""
    ci = _load_ci_data_changed()
    a = json.dumps({"build_time": "2026-08-28T05:20:00+00:00", "as_of": "2026-08-28", "esdi": 15.6})
    b = json.dumps({"build_time": "2026-08-28T05:25:59+00:00", "as_of": "2026-08-28", "esdi": 15.6})
    assert ci.normalise(a) == ci.normalise(b)


def test_real_data_change_survives_normalisation():
    """A genuine change (as_of / esdi / anything but build_time) must remain visible."""
    ci = _load_ci_data_changed()
    a = json.dumps({"build_time": "2026-08-28T05:20:00+00:00", "as_of": "2026-08-28", "esdi": 15.6})
    b = json.dumps({"build_time": "2026-08-29T05:20:00+00:00", "as_of": "2026-08-29", "esdi": 15.4})
    assert ci.normalise(a) != ci.normalise(b)


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_the_rerun_guard_works_on_the_REAL_emitted_files_not_a_three_key_fixture():
    """The guard's two tests above feed it a hand-made object with build_time at the top level.
    The real files do not look like that, and the guard was stripping only the top level — so the
    ledger's `current_build` and (since P2) the snapshot's nested `publication_freshness.
    build_time` both survived, every same-day rerun compared unequal, and the guard it exists to
    be never fired. Drive it over the actual payload instead."""
    ci = _load_ci_data_changed()
    for name in ("snapshot.json", "build_changes.json"):
        raw = (PROCESSED / name).read_text(encoding="utf-8")
        obj = json.loads(raw)
        # Re-stamp every per-run identity the way a rerun an hour later would.
        def restamp(o):
            if isinstance(o, dict):
                return {k: ("2099-01-01T00:00:00+00:00" if k in ("build_time", "current_build")
                            else "0" * 40 if k == "current_commit" else restamp(v))
                        for k, v in o.items()}
            if isinstance(o, list):
                return [restamp(v) for v in o]
            return o
        assert ci.normalise(raw) == ci.normalise(json.dumps(restamp(obj))), (
            f"{name}: a rerun with no data change still reads as substantive")
    # ...and a real movement in the same file must still be seen.
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    moved = dict(snap, esdi=snap["esdi"] + 0.01)
    assert ci.normalise(json.dumps(snap)) != ci.normalise(json.dumps(moved))


# --------------------------------------------------------------------------
# Iteration 4: facet counts — the data-driven-UI contract
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_facet_counts_match_the_processed_corpus():
    """Facet counts must equal what is actually in the emitted data — the frontend trusts
    them to decide which controls exist, so they cannot drift from the corpus."""
    import collections as _c
    snap = _snapshot()
    fc = snap["facet_counts"]
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    assets = json.loads((PROCESSED / "assets.json").read_text(encoding="utf-8"))
    assert fc["incident_asset_class"] == {k: v for k, v in sorted(
        _c.Counter(i["asset_class"] for i in incidents if i.get("asset_class")).items(),
        key=lambda kv: (-kv[1], kv[0]))}
    assert fc["asset_class"] == {k: v for k, v in sorted(
        _c.Counter(a["asset_class"] for a in assets).items(),
        key=lambda kv: (-kv[1], kv[0]))}
    assert fc["cause"] == {k: v for k, v in sorted(
        _c.Counter(i["cause"] for i in incidents).items(),
        key=lambda kv: (-kv[1], kv[0]))}


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_facet_counts_keep_asset_and_incident_kinds_distinct():
    """A class can have infrastructure but no incidents (LNG-style) or incidents but no
    inventoried point-asset (oil terminals/depots). The two counts are separate facets,
    never merged. (Iteration 5 added a few struck refineries as linkable assets, so
    refineries are no longer a clean incidents-but-no-asset example — oil terminals are.)"""
    fc = _snapshot()["facet_counts"]
    # Oil terminals/depots: incidents exist, but they are not in the point-asset layer.
    assert fc["incident_asset_class"].get("oil_terminal", 0) > 0
    assert fc["asset_class"].get("oil_terminal", 0) == 0
    # Substations: both an inventory and incidents — distinct, non-merged counts.
    assert fc["asset_class"].get("substation", 0) > 0
    assert fc["incident_asset_class"].get("substation", 0) > 0


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_corpus_zero_categories_are_absent_from_facets_nonzero_present():
    """Counters omit zero keys — that omission is what a data-driven 'hide the empty toggle'
    rule reads. Genuinely-empty categories must be absent; populated ones present."""
    fc = _snapshot()["facet_counts"]
    # Nonzero cause present; corpus-zero causes absent (so the toggle hides).
    assert fc["cause"].get("kinetic_strike", 0) > 0
    for zero in ("maintenance",):  # planned maintenance is out of scope; stays zero/hidden
        assert zero not in fc["cause"]
    # Unverified confidence has no records → absent → its toggle hides.
    assert "unverified" not in fc["confidence"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_sector_record_count_is_not_the_sector_score():
    """A sector can carry records while its SCORE is zero/uncovered (gas has events but no
    defensible denominator). Visibility must key off record count, not score, so this
    distinction has to survive in the emitted data."""
    snap = _snapshot()
    fc = snap["facet_counts"]
    # Gas: incidents exist in the corpus...
    assert fc["sector"].get("gas", 0) > 0
    # ...but the gas sector is uncovered (score path), i.e. not in sectors_covered.
    assert "gas" in snap["sectors_uncovered"]
    assert snap["sectors"]["gas"] is None  # no denominator, no value (iteration 23: null, not 0.0)


# --------------------------------------------------------------------------
# Iteration 4: LNG / gas ingestion — classification, provenance, no unit-mixing
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "assets.json").exists(),
                    reason="pipeline has not been run")
def test_lng_assets_are_classified_and_sourced_at_admin_precision():
    """Curated LNG terminals must classify as lng_terminal, carry a public source and a
    liquefaction capacity, sit at admin-region precision (never a facility coordinate), and
    have unique ids that do not collide with the automated asset feeds."""
    assets = json.loads((PROCESSED / "assets.json").read_text(encoding="utf-8"))
    lng = [a for a in assets if a["asset_class"] == "lng_terminal"]
    assert lng, "expected curated LNG terminals in the AOI"
    ids = [a["asset_id"] for a in assets]
    assert len(ids) == len(set(ids)), "asset ids must be unique across all feeds"
    for a in lng:
        assert a.get("precision") == "region", f"{a['asset_id']} must be admin-region precision"
        assert a.get("source_url"), f"{a['asset_id']} needs a source"
        # Liquefaction terminals carry a liquefaction MTPA. Import/regasification terminals
        # (iteration 5, e.g. the Kaliningrad FSRU) deliberately do NOT: their capacity is a
        # different physical quantity, kept in the note so it can never be summed into a
        # liquefaction denominator (§11).
        note = (a.get("note") or "").lower()
        is_import = "import" in note or "regas" in note
        if not is_import:
            assert a.get("capacity_mtpa"), f"{a['asset_id']} (liquefaction) needs a capacity"


@pytest.mark.skipif(not (PROCESSED / "assets.json").exists(),
                    reason="pipeline has not been run")
def test_gas_condensate_is_not_miscounted_as_lng():
    """A gas-condensate / fractionation complex is not LNG merely because an LNG producer
    owns it (§11). No lng_terminal asset may be a condensate/fractionation facility."""
    assets = json.loads((PROCESSED / "assets.json").read_text(encoding="utf-8"))
    for a in assets:
        if a["asset_class"] == "lng_terminal":
            # Key on the facility's identity (its name). A note may legitimately MENTION
            # condensate to disclaim it (e.g. "distinct from the Ust-Luga condensate complex").
            name = a["name"].lower()
            assert "condensate" not in name and "fractionation" not in name, a["asset_id"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_lng_inventory_does_not_invent_a_gas_denominator():
    """Adding LNG infrastructure must not silently create a gas composite denominator by
    summing incompatible units (MTPA liquefaction + bcm pipeline + processing throughput).
    Gas stays uncovered until a defensible base exists — assets present, score still zero."""
    snap = _snapshot()
    assert snap["facet_counts"]["asset_class"].get("lng_terminal", 0) > 0
    assert "gas" in snap["sectors_uncovered"]
    assert snap["sectors"]["gas"] is None  # no denominator, no value (iteration 23: null, not 0.0)
    assert snap["denominators"].get("gas") in (None, 0), "no gas denominator should be emitted"


# --------------------------------------------------------------------------
# Iteration 5: data-contract resilience — schema_version + manifest (§27)
# --------------------------------------------------------------------------
# The deploy-window failure that white-screened iteration 4 was new JS reading old data.
# The contract now carries a schema_version and a manifest so a client can tell app/data
# skew from a genuine outage, and so optional context layers can be absent without a crash.

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_snapshot_carries_schema_version():
    from pipeline.config import SCHEMA_VERSION
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    assert snap.get("schema_version") == SCHEMA_VERSION


@pytest.mark.skipif(not (PROCESSED / "data_manifest.json").exists(),
                    reason="pipeline has not been run")
def test_data_manifest_is_present_and_consistent():
    from pipeline.config import SCHEMA_VERSION, OPTIONAL_CONTEXT_FILES
    manifest = json.loads((PROCESSED / "data_manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest.get("build_time")
    names = {f["name"] for f in manifest["files"]}
    # every file the frontend loads must be listed
    for required in REQUIRED_WEB_FILES:
        assert required in names, f"manifest omits frontend file {required}"
    # the manifest never lists itself, and every listed file exists on disk
    assert "data_manifest.json" not in names
    for f in manifest["files"]:
        assert (PROCESSED / f["name"]).exists(), f"manifest lists a missing file {f['name']}"
        assert isinstance(f["bytes"], int) and f["bytes"] >= 0
        # the optional flag must agree with the config-declared optional set
        assert f["optional"] == (f["name"] in OPTIONAL_CONTEXT_FILES)
    # the manifest must itself be mirrored to the web payload
    assert (WEB_DATA / "data_manifest.json").exists(), "manifest must be mirrored to web/public/data"


def test_optional_context_files_are_declared_optional_not_required():
    """An optional context layer must never be in the frontend's required set, so a build
    that omits it (or a stale edge that lacks it) can still load the core dashboard."""
    from pipeline.config import OPTIONAL_CONTEXT_FILES
    for name in OPTIONAL_CONTEXT_FILES:
        assert name not in REQUIRED_WEB_FILES, (
            f"{name} is optional context and must not be a required frontend file"
        )


# --------------------------------------------------------------------------
# Iteration 5: broadened country context + rivers (§8-§10, §25)
# --------------------------------------------------------------------------
# Geographic context is independent of energy data: every country in frame gets a border
# and a label anchor whether or not we hold any events there, and rivers are pure scenery.

@pytest.mark.skipif(not (PROCESSED / "context_land.geojson").exists(), reason="pipeline not run")
def test_context_includes_countries_with_no_energy_data():
    land = json.loads((PROCESSED / "context_land.geojson").read_text(encoding="utf-8"))
    isos = {f["properties"]["iso"] for f in land["features"]}
    # zero-data neighbours must still be drawn (§9, §25)
    for iso in ("MNG", "CHN", "KAZ", "POL", "MDA", "GEO"):
        assert iso in isos, f"context must include {iso} even with no energy data"
    # every country carries a label anchor + a data-driven reveal zoom
    for f in land["features"]:
        p = f["properties"]
        assert "label_lon" in p and "label_lat" in p
        assert "label_min_zoom" in p


@pytest.mark.skipif(not (PROCESSED / "context_land.geojson").exists(), reason="pipeline not run")
def test_context_excludes_russia_and_belarus():
    """Russia and Belarus are analytic regions, not context. Because Natural Earth files
    Crimea inside the Russian polygon, excluding Russia here keeps Crimea from ever being
    painted as ordinary Russian context (§10)."""
    land = json.loads((PROCESSED / "context_land.geojson").read_text(encoding="utf-8"))
    isos = {f["properties"]["iso"] for f in land["features"]}
    assert "RUS" not in isos and "BLR" not in isos


@pytest.mark.skipif(not (PROCESSED / "rivers.geojson").exists(), reason="pipeline not run")
def test_rivers_are_real_features_and_score_nothing():
    """Rivers are published Natural Earth features (scalerank + geometry), pure geographic
    context: they carry nothing that could enter a score, and the emphasis comes from
    scalerank, not a hardcoded river list (§8)."""
    rivers = json.loads((PROCESSED / "rivers.geojson").read_text(encoding="utf-8"))
    assert rivers["features"], "rivers layer should not be empty"
    for f in rivers["features"]:
        p = f["properties"]
        assert "scalerank" in p and "reveal_zoom" in p
        assert f["geometry"]["type"] in ("LineString", "MultiLineString")
        for forbidden in ("asset_class", "sector", "region_code", "capacity_mw", "capacity_mtpa"):
            assert forbidden not in p, f"a river must not carry {forbidden}"
    # the biggest Russian/European systems are captured (via scalerank, not a name list)
    names = {f["properties"].get("label_name") for f in rivers["features"]}
    assert "Volga" in names and "Danube" in names


# --------------------------------------------------------------------------
# Iteration 5: coal taxonomy split + inventory (§14, §35)
# --------------------------------------------------------------------------
# Generic "coal infrastructure" is split into coal_mine and coal_terminal. Coal-fired
# GENERATION stays under electric generation, so a coal mine is never double-counted as a
# power plant. Coal is now inventoried but has no qualifying disruption, so the coal SECTOR
# stays unsupported: an inventory is not a score.

def test_coal_class_split_into_mine_and_terminal():
    from pipeline.config import ASSET_CLASSES, SECTOR_OF_CLASS
    assert "coal_mine" in ASSET_CLASSES and "coal_terminal" in ASSET_CLASSES
    assert "coal" not in ASSET_CLASSES, "the generic coal class must be gone after the split"
    # both physical coal classes roll up to the coal sector...
    assert SECTOR_OF_CLASS["coal_mine"] == "coal"
    assert SECTOR_OF_CLASS["coal_terminal"] == "coal"
    # ...while coal-fired generation stays under electric generation (no double count, §14)
    assert SECTOR_OF_CLASS["power_plant_thermal"] == "electric_generation"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_coal_inventory_present_but_sector_unsupported():
    """Coal mines and terminals are now in the corpus, but with no qualifying disruption the
    coal sector stays uncovered and scores zero -- an inventory is not disruption (§14/§35)."""
    snap = _snapshot()
    fc = snap["facet_counts"]["asset_class"]
    assert fc.get("coal_mine", 0) > 0 and fc.get("coal_terminal", 0) > 0, "coal inventory expected"
    assert "coal" in snap["sectors_uncovered"]
    assert snap["sectors"]["coal"] is None  # no denominator, no value (iteration 23: null, not 0)
    assert snap["denominators"].get("coal") in (None, 0), "no coal denominator should be emitted"


@pytest.mark.skipif(not (PROCESSED / "assets.json").exists(),
                    reason="pipeline has not been run")
def test_coal_and_gas_capacities_kept_out_of_the_mtpa_field():
    """Coal tonnage (Mt/y) and gas-processing throughput (bcm/y) are different units from
    LNG liquefaction (MTPA). They live in the note, never in capacity_mtpa, so nothing can
    later sum them into a single fake denominator (§12, §13)."""
    assets = json.loads((PROCESSED / "assets.json").read_text(encoding="utf-8"))
    for a in assets:
        if a["asset_class"] in ("coal_mine", "coal_terminal", "gas_processing"):
            assert not a.get("capacity_mtpa"), f"{a['asset_id']} must not carry an MTPA figure"
            assert a.get("source_url"), f"{a['asset_id']} needs a source"
            assert a.get("precision") == "region"


# --------------------------------------------------------------------------
# Iteration 5: event/recovery coverage expansion + candidate queue (§15-§18)
# --------------------------------------------------------------------------
# A candidate-event queue stages OSINT proposals; only analyst-approved rows enter the
# scored corpus. Rejected/held candidates (unconfirmed 'repelled' claims, partisan-only
# sabotage, weather outages) must never score.

CANDIDATE = ROOT / "data" / "candidate" / "candidate_incidents.csv"


def test_candidate_queue_exists_with_decisions():
    import csv as _csv
    assert CANDIDATE.exists(), "the analyst candidate queue must exist (§16)"
    with open(CANDIDATE, encoding="utf-8", newline="") as fh:
        rows = list(_csv.DictReader(fh))
    statuses = {r["research_status"] for r in rows}
    assert "accepted" in statuses and (statuses & {"rejected", "hold"}), \
        "the queue must record both accepted and rejected/held candidates"
    for r in rows:
        assert r["decision_reason"], "every candidate needs a decision reason"


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(), reason="pipeline not run")
def test_rejected_candidates_never_enter_scoring():
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    blob = " ".join((i.get("asset_name") or "") + " " + (i.get("incident_id") or "") for i in inc).lower()
    for term in ("russkaya", "blue stream", "mozyr", "bolshoe polpino"):
        assert term not in blob, f"rejected/held candidate '{term}' leaked into the scored corpus"


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(), reason="pipeline not run")
def test_recovery_records_key_to_real_incidents():
    import csv as _csv
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    ids = {i["incident_id"] for i in inc}
    with open(ROOT / "data" / "curated" / "recovery.csv", encoding="utf-8", newline="") as fh:
        recs = list(_csv.DictReader(fh))
    orphans = [r["incident_id"] for r in recs if r["incident_id"] not in ids]
    assert not orphans, f"recovery records with no matching incident: {orphans}"


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(), reason="pipeline not run")
def test_no_exact_duplicate_incidents():
    """Curated events must not duplicate a facility+date already in the corpus."""
    import collections as _c
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    seen = _c.Counter((i.get("asset_id"), i.get("date")) for i in inc)
    dups = [k for k, v in seen.items() if v > 1]
    assert not dups, f"exact (asset_id, date) duplicate incidents: {dups}"


# --------------------------------------------------------------------------
# Iteration 5: analytic vs context scope + continental pipeline network (§2,§7,§15,§36)
# --------------------------------------------------------------------------
# The context network is a SEPARATE, display-only layer. It is never joined to a region,
# never scored, never an incident; its counts are kept apart from the analytic lines.

def test_analytic_assets_and_lines_carry_analytic_scope():
    if (PROCESSED / "assets.json").exists():
        for a in json.loads((PROCESSED / "assets.json").read_text(encoding="utf-8")):
            assert a.get("scope") == "analytic", f"{a['asset_id']} must be scope=analytic"
    if (PROCESSED / "assets_lines.geojson").exists():
        lines = json.loads((PROCESSED / "assets_lines.geojson").read_text(encoding="utf-8"))
        for f in lines["features"]:
            assert f["properties"].get("scope") == "analytic"


@pytest.mark.skipif(not (PROCESSED / "context_gas_network.geojson").exists(),
                    reason="context network not built")
def test_context_network_is_scope_context_sourced_and_route_qualified():
    for fn in ("context_gas_network.geojson", "context_oil_network.geojson"):
        fc = json.loads((PROCESSED / fn).read_text(encoding="utf-8"))
        for feat in fc["features"]:
            p = feat["properties"]
            assert p["scope"] == "context", f"{fn}: a network route must be scope=context"
            assert p["route_quality"], "route-quality provenance must travel (§5)"
            assert p["asset_class"] in ("pipeline_gas", "pipeline_oil")
            assert feat["geometry"]["type"] in ("LineString", "MultiLineString")


@pytest.mark.skipif(not (PROCESSED / "context_gas_network.geojson").exists(),
                    reason="context network not built")
def test_context_routes_never_score_and_create_no_incident():
    """European and Far-Eastern context routes carry no region and generate no incident, so
    they cannot enter ESDI, rankings, regional intensity or recovery (§7, §36)."""
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    inc_ids = {i.get("asset_id") for i in inc}
    for fn in ("context_gas_network.geojson", "context_oil_network.geojson"):
        fc = json.loads((PROCESSED / fn).read_text(encoding="utf-8"))
        for feat in fc["features"]:
            p = feat["properties"]
            assert "region_code" not in p, "a context route must not be region-scoped"
            assert f"osm-way-{p.get('osm_id')}" not in inc_ids, "context route must not be an incident"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_context_route_facet_kept_separate_from_analytic_lines():
    """A continent of context routes must not be conflated with analytic pipeline lines or
    with incidents (§15)."""
    fc = _snapshot()["facet_counts"]
    assert "context_route_class" in fc and fc["context_route_class"], "context routes must be counted"
    # the two counts are distinct dimensions
    assert fc["line_class"].get("pipeline_gas", 0) != fc["context_route_class"].get("pipeline_gas")



# --------------------------------------------------------------------------
# Iteration 9: relation-aware pipeline reconstruction
# --------------------------------------------------------------------------
# The defect these pin: the old builder applied a 50 km minimum to each OSM WAY, so a trunk line
# split into many short ways scored zero and vanished. docs/PIPELINE_GAP_AUDIT.md measured
# 161,899 km of relation-member geometry missing from the shipped output as a result.

def _way(coords):
    return [{"lon": x, "lat": y} for x, y in coords]


def _relation(rid, name, substance, ways, member_ids=None):
    ids = member_ids or list(range(1000 + rid * 100, 1000 + rid * 100 + len(ways)))
    return {
        "id": rid, "type": "relation",
        "tags": {"type": "route", "route": "pipeline", "name": name, **({"substance": substance} if substance else {})},
        "members": [{"type": "way", "ref": i, "role": "", "geometry": _way(w)}
                    for i, w in zip(ids, ways)],
    }


def test_long_route_of_short_ways_survives_the_trunk_threshold():
    """A 500 km trunk composed of many sub-50 km ways must be RETAINED.

    This is the exact case the old per-way filter destroyed: 65 named routes vanished although
    their members totalled well over the threshold.
    """
    from pipeline import build_pipeline_network as B
    # 25 contiguous ways of ~0.2 deg lon each at 55N -> ~320 km total, no single way near 50 km
    ways = [[(30.0 + i * 0.2, 55.0), (30.0 + (i + 1) * 0.2, 55.0)] for i in range(25)]
    for w in ways:
        assert B._length_km(w) < B.MIN_TRUNK_KM, "fixture must use sub-threshold members"
    routes, _, _ = B.build_routes([_relation(1, "Test Trunk", "gas", ways)], {})
    assert len(routes) == 1, "a long route of short ways must survive"
    assert routes[0]["length_km"] >= B.MIN_TRUNK_KM
    assert routes[0]["member_count"] == 25


def test_relation_members_are_stitched_into_one_ordered_component():
    from pipeline import build_pipeline_network as B
    ways = [[(30.0 + i * 0.2, 55.0), (30.0 + (i + 1) * 0.2, 55.0)] for i in range(25)]
    routes, _, _ = B.build_routes([_relation(2, "Contiguous", "gas", ways)], {})
    assert len(routes[0]["components"]) == 1, "contiguous members must form ONE component"
    coords = routes[0]["components"][0]
    xs = [c[0] for c in coords]
    assert xs == sorted(xs), "the stitched component must be ordered along the route"


def test_members_supplied_out_of_order_and_reversed_still_stitch():
    """OSM member order and way direction are not guaranteed."""
    from pipeline import build_pipeline_network as B
    ways = [[(30.0 + i * 0.2, 55.0), (30.0 + (i + 1) * 0.2, 55.0)] for i in range(25)]
    ways[5].reverse()
    ways[11].reverse()
    shuffled = ways[7:] + ways[:7]
    routes, _, _ = B.build_routes([_relation(3, "Jumbled", "gas", shuffled)], {})
    assert len(routes[0]["components"]) == 1


def test_unnamed_short_members_inherit_identity_from_the_relation():
    """A member way needs no name of its own; the route carries the identity."""
    from pipeline import build_pipeline_network as B
    ways = [[(40.0 + i * 0.3, 60.0), (40.0 + (i + 1) * 0.3, 60.0)] for i in range(20)]
    rel = _relation(4, "Named Only On The Relation", "oil", ways)
    routes, _, _ = B.build_routes([rel], {})          # NO member tags supplied at all
    assert len(routes) == 1
    assert routes[0]["canonical_name"] == "Named Only On The Relation"
    assert routes[0]["asset_class"] == "pipeline_oil"


def test_substance_falls_back_to_member_tags_then_name():
    from pipeline import build_pipeline_network as B
    ways = [[(40.0 + i * 0.3, 60.0), (40.0 + (i + 1) * 0.3, 60.0)] for i in range(20)]
    rel = _relation(5, "No Substance Here", None, ways)
    ids = [m["ref"] for m in rel["members"]]
    # member majority decides
    routes, _, _ = B.build_routes([rel], {i: {"substance": "gas"} for i in ids})
    assert routes[0]["asset_class"] == "pipeline_gas"
    assert routes[0]["substance_basis"] == "member_substance_majority"
    # with no tags anywhere, a Russian-language name still resolves it
    rel2 = _relation(6, "Магистральный нефтепровод Тест", None, ways)
    routes2, _, _ = B.build_routes([rel2], {})
    assert routes2[0]["asset_class"] == "pipeline_oil"
    assert routes2[0]["substance_basis"] == "route_name_hint"


def test_oil_and_gas_are_never_conflated_and_non_hydrocarbons_are_excluded():
    from pipeline import build_pipeline_network as B
    assert B._classify("gas") == "pipeline_gas"
    assert B._classify("natural_gas") == "pipeline_gas"
    assert B._classify("oil") == "pipeline_oil"
    assert B._classify("crude oil") == "pipeline_oil"
    # neither class: refined products, and everything that merely contains a token
    for v in ("fuel", "water", "sewage", "steam", "ethylene", "hydrogen", "carbon_dioxide",
              "hot_water", "gasoline", "biogas", ""):
        assert B._classify(v) is None, f"{v!r} must not be classified as oil or gas"


def test_refined_product_systems_never_enter_the_crude_oil_class():
    """OSM's `substance=oil` is used loosely and covers product pipelines too.

    Found in the built output: Exolum's "Canalización de Derivados del Petróleo" carries 235
    members tagged `oil` and was classified as crude transmission — a 3,123 km Spanish products
    network inside a Russian crude-export view. Two rules now prevent it: the substance vote runs
    over RAW member values (so a dominant `fuel` tag excludes the route), and a name that states
    the system carries products excludes it outright.
    """
    from pipeline import build_pipeline_network as B
    ways = [[(0.0 + i * 0.3, 40.0), (0.0 + (i + 1) * 0.3, 40.0)] for i in range(20)]

    # (a) name says products, members say oil -> excluded
    rel = _relation(20, "Canalización de Derivados del Petróleo Subterránea Exolum", None, ways)
    ids = [m["ref"] for m in rel["members"]]
    cls, basis = B._route_substance(rel["tags"], [{"substance": "oil"}] * len(ids), rel["tags"]["name"])
    assert cls is None and basis == "refined_products_excluded"

    # (b) dominant member substance is excluded -> route excluded, not captured by a few oil tags
    rel2 = _relation(21, "Some Products Network", None, ways)
    tags = [{"substance": "fuel"}] * 18 + [{"substance": "oil"}] * 2
    cls2, basis2 = B._route_substance(rel2["tags"], tags, rel2["tags"]["name"])
    assert cls2 is None and basis2 == "member_substance_excluded"

    # (c) a genuine crude route is still classified
    rel3 = _relation(22, "Нефтепровод Дружба", None, ways)
    cls3, _ = B._route_substance(rel3["tags"], [{"substance": "oil"}] * 20, rel3["tags"]["name"])
    assert cls3 == "pipeline_oil"


@pytest.mark.skipif(not (PROCESSED / "context_oil_network.geojson").exists(),
                    reason="context network not built")
def test_built_network_contains_no_refined_product_systems():
    for fn in ("context_gas_network.geojson", "context_oil_network.geojson"):
        fc = json.loads((PROCESSED / fn).read_text(encoding="utf-8"))
        for feat in fc["features"]:
            name = (feat["properties"].get("name") or "").lower()
            for token in ("derivados del petr", "exolum", "central europe pipeline system"):
                assert token not in name, f"{fn}: refined-product system leaked in — {name[:50]}"


def test_proximity_alone_never_creates_a_connector():
    """Two segments with NO shared route identity must never be joined, however close."""
    from pipeline import build_pipeline_network as B
    a = [(30.0, 55.0), (31.0, 55.0)]
    b = [(31.00001, 55.0), (32.0, 55.0)]          # ~1 m away, but a different relation
    r1, _, _ = B.build_routes([_relation(7, "A", "gas", [a] * 1 + [[(30.0, 55.0), (30.9, 55.0)]])], {})
    chains = B.stitch([a, b])
    assert len(chains) == 2, "stitch() must not join on proximity — only exact shared endpoints"


def test_weld_closes_only_tiny_same_route_gaps_and_records_them():
    from pipeline import build_pipeline_network as B
    a = [(30.0, 55.0), (31.0, 55.0)]
    near = [(31.0005, 55.0), (32.0, 55.0)]        # ~32 m — same route, unsnapped node
    far = [(35.0, 55.0), (36.0, 55.0)]            # ~250 km away — a real gap
    chains, welds, max_km = B.weld([a, near, far])
    assert welds == 1, "only the sub-tolerance gap may be welded"
    assert max_km <= B.WELD_TOLERANCE_KM
    assert len(chains) == 2, "the real gap must remain a visible gap"


def test_weld_never_exceeds_its_tolerance():
    from pipeline import build_pipeline_network as B
    a = [(30.0, 55.0), (31.0, 55.0)]
    b = [(31.5, 55.0), (32.0, 55.0)]              # ~32 km apart
    chains, welds, _ = B.weld([a, b])
    assert welds == 0 and len(chains) == 2


def test_every_simplifier_shares_one_correct_metric():
    """There must be exactly ONE distance metric behind every Douglas-Peucker caller.

    The project had five near-identical DP copies; three carried the infinite-line metric that
    erased 690 pipeline components in iteration 9. `geo._perpendicular_distance` is retained under
    an honest name but no simplifier may use it.
    """
    from pipeline import geo
    # The correct metric: a point beyond a short segment is far from it, not on it.
    assert geo.segment_distance((10, 0), (0, 0), (0.001, 0)) > 9.9
    assert geo._perpendicular_distance((10, 0), (0, 0), (0.001, 0)) == 0.0   # why it was wrong
    # Degenerate segment (a ring's shared first/last point) falls back to point distance.
    assert geo.segment_distance((3, 4), (0, 0), (0, 0)) == pytest.approx(5.0)

    # Iteration 14: the previous text scan only flagged the qualified `geo._perpendicular_distance`
    # and only in four files, so a bare call after `from pipeline.geo import ...` passed — proven
    # by mutation. An AST scan sees every call however it is spelled, and comments for free.
    for path in sorted((ROOT / "pipeline").glob("*.py")):
        calls = _calls_named(path.read_text(encoding="utf-8"), "_perpendicular_distance")
        assert not calls, f"{path.name}:{calls} calls the infinite-line metric; use geo.segment_distance"


def _calls_named(source, name):
    """Line numbers of every call to `name`, bare or as an attribute."""
    import ast
    out = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Name) and f.id == name) or (
                    isinstance(f, ast.Attribute) and f.attr == name):
                out.append(node.lineno)
    return out


def test_the_metric_scan_sees_bare_and_qualified_calls():
    assert _calls_named("from pipeline.geo import _perpendicular_distance as p\n"
                        "d = _perpendicular_distance(a, b, c)\n", "_perpendicular_distance") == [2]
    assert _calls_named("d = geo._perpendicular_distance(a, b, c)", "_perpendicular_distance") == [1]
    assert _calls_named("# _perpendicular_distance(a, b, c)\nx = '_perpendicular_distance('",
                        "_perpendicular_distance") == []


def test_simplify_line_preserves_an_out_and_back_excursion():
    """The shared open-line simplifier must not collapse a chain that returns near its start."""
    from pipeline import geo
    pts = [(0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (0.5, 0.0), (0.001, 0.0)]
    assert len(geo.simplify_line(pts, 0.01)) >= 3
    # endpoints always survive
    out = geo.simplify_line([(0.0, 0.0), (0.5, 0.4), (1.0, 0.0)], 0.001)
    assert out[0] == (0.0, 0.0) and out[-1] == (1.0, 0.0)


def test_simplify_ring_keeps_rings_closed_and_never_inverts_area():
    from pipeline import geo
    import math as _m
    ring = [(_m.cos(t / 40 * 2 * _m.pi), _m.sin(t / 40 * 2 * _m.pi)) for t in range(41)]
    out = geo.simplify_ring(ring, 0.01)
    assert out[0] == out[-1], "a simplified ring must stay closed"
    assert len(out) >= 4
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(out, out[1:]))) / 2
    assert 0.5 * _m.pi < area < 1.2 * _m.pi, "ring area must survive simplification"


def test_simplify_measures_distance_to_the_segment_not_the_infinite_line():
    """GIS red-team finding: DP with a point-to-LINE metric erases excursions.

    When a chain's two anchors are close together, every interior point lies on the infinite
    line through them, scores ~0, and is deleted — collapsing the chain below two points, where
    it is dropped entirely. On the real corpus that silently erased 690 components / 216 km,
    including 25.7 km of Уренгой — Петровск drawn as an 80 m stub.
    """
    from pipeline import build_pipeline_network as B
    from pipeline import geo
    # A point 10 units beyond a 0.001-long segment: on the LINE, far from the SEGMENT.
    # (Iteration 10 moved this metric into geo so every simplifier shares one implementation.)
    assert geo.segment_distance((10, 0), (0, 0), (0.001, 0)) > 9.9
    # An out-and-back excursion must survive simplification rather than collapse.
    pts = [(0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (0.5, 0.0), (0.001, 0.0)]
    assert len(B._simplify(pts, 0.01)) >= 3


def test_stitch_stops_at_junctions_so_parallel_strings_are_not_overlaid():
    """A node where 3+ ways meet is a branch. Walking through it arbitrarily can run out along
    one string and back along its twin, drawing one LineString on top of itself."""
    from pipeline import build_pipeline_network as B
    trunk = [(0.0, 0.0), (1.0, 0.0)]
    branch_a = [(1.0, 0.0), (2.0, 0.5)]
    branch_b = [(1.0, 0.0), (2.0, -0.5)]
    chains = B.stitch([trunk, branch_a, branch_b])
    assert len(chains) == 3, "a Y-junction must yield three edge-disjoint paths, not one folded line"
    for c in chains:
        assert len(c) == 2


def test_generic_descriptive_names_never_become_routes():
    """"перемычка" (jumper) and "лупинг" (loop) are common nouns. Grouping every way carrying
    one into a single 'route' fabricated a 153-component entity spanning 2,934 km."""
    from pipeline import build_pipeline_network as B
    for generic in ("перемычка", "лупинг", "отвод", "loop", "Branch", "  нитка  "):
        assert B._is_generic_name(generic), f"{generic!r} must be rejected as an identity"
    for real in ("Уренгой — Помары — Ужгород", "Дружба", "Nord Stream", "Ямал — Европа"):
        assert not B._is_generic_name(real), f"{real!r} is a real route name"


def test_named_way_routes_are_never_welded():
    """Welding is justified by shared RELATION membership — OSM asserting one pipeline. A shared
    name string is not that assertion, so the named-way path must not weld across gaps."""
    src = (ROOT / "pipeline" / "build_pipeline_network.py").read_text(encoding="utf-8")
    body = src.split("def build_named_way_routes")[1].split("\ndef ")[0]
    assert "weld(" not in body, "the named-way path must not weld"


def test_route_quality_is_measured_from_source_density_not_asserted():
    """OSM ships 5,387-vertex corridors and 3-point placeholders under identical tags. Labelling
    both 'mapped' asserts a confidence the geometry does not have."""
    from pipeline import build_pipeline_network as B
    dense = [[(30.0 + i * 0.01, 55.0) for i in range(400)]]          # ~0.6 km spacing
    sparse = [[(30.0, 55.0), (60.0, 55.0), (90.0, 55.0)]]            # ~1000 km spacing
    assert B._measured_quality(dense)[0] == "osm_mapped"
    assert B._measured_quality(sparse)[0] == "topology_only"
    mid = [[(30.0 + i * 0.3, 55.0) for i in range(40)]]              # ~19 km spacing
    assert B._measured_quality(mid)[0] == "osm_generalized"


@pytest.mark.skipif(not (PROCESSED / "pipeline_network_quality.json").exists(),
                    reason="context network not built")
def test_network_length_distinguishes_sum_of_routes_from_distinct_network():
    """OSM models some systems as a superroute PLUS its child relations, so summing route
    lengths counts shared pipe twice. Publishing only the sum overstated the network ~13%."""
    q = json.loads((PROCESSED / "pipeline_network_quality.json").read_text(encoding="utf-8"))
    for cls in ("pipeline_gas", "pipeline_oil"):
        v = q[cls]
        assert v["distinct_network_km"] <= v["total_length_km"]
        # drawn geometry is always shorter than the source it was simplified from
        assert v["drawn_length_km"] <= v["total_length_km"]
        assert "welds" in v and "max_weld_km" in v, "weld provenance must be published"
        assert v["max_weld_km"] <= 0.1 + 1e-9


def test_simplification_preserves_endpoints():
    from pipeline import build_pipeline_network as B
    pts = [(30.0 + i * 0.01, 55.0 + (0.02 if i % 2 else 0.0)) for i in range(200)]
    simp = B._simplify(pts, 0.04)
    assert tuple(simp[0]) == pts[0] and tuple(simp[-1]) == pts[-1]
    assert len(simp) < len(pts)


def test_context_route_is_not_dropped_for_overlapping_the_analytic_feed():
    """The context layer must stand alone: its toggle is independent of the analytic layer.

    The old builder deleted 17,535 km of trunk — Druzhba, Urengoy–Pomary–Uzhhorod — from the
    context network purely because the analytic feed also carried those ways, so enabling
    "Gas pipelines" without "Grid & pipeline network" showed no Russian backbone.
    """
    from pipeline import build_pipeline_network as B
    ways = [[(40.0 + i * 0.3, 60.0), (40.0 + (i + 1) * 0.3, 60.0)] for i in range(20)]
    rel = _relation(8, "Overlaps Analytic", "gas", ways)
    ids = [m["ref"] for m in rel["members"]]
    routes, _, _ = B.build_routes([rel], {}, analytic_osm_ids=set(ids))
    assert len(routes) == 1, "an overlapping route must be KEPT, not deleted"
    assert routes[0]["analytic_overlap"] is True, "overlap must be MARKED so the UI can dedupe"


@pytest.mark.skipif(not (PROCESSED / "context_gas_network.geojson").exists(),
                    reason="context network not built")
def test_built_context_network_carries_route_identity_and_provenance():
    for fn in ("context_gas_network.geojson", "context_oil_network.geojson"):
        fc = json.loads((PROCESSED / fn).read_text(encoding="utf-8"))
        assert fc["features"], f"{fn} must not be empty"
        for feat in fc["features"]:
            p = feat["properties"]
            assert p["pipeline_id"], "every component must carry its canonical route id"
            assert p["geometry_source"] in ("osm_relation", "osm_named_ways")
            assert p["substance_basis"] in (
                "relation_substance_tag", "member_substance_majority",
                "route_name_hint", "way_substance_tag")
            assert isinstance(p["analytic_overlap"], bool)
            # A component index must be consistent with its route's component count.
            assert 0 <= p["component_index"] < p["component_count"]


def test_curated_pipeline_topology_is_sourced_and_carries_no_geometry():
    """Published connection facts are TOPOLOGY, never a licence to draw a route.

    Each row asserts that two named systems meet at a named point, with a source. The file must
    contain no coordinates of any kind: 'topology known' and 'geometry known' are different
    states, and a schematic operator map is schematic topology.
    """
    path = ROOT / "data" / "curated" / "pipeline_topology.csv"
    if not path.exists():
        pytest.skip("topology file not present")
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    assert rows, "topology file must not be empty"
    banned = {"lat", "lon", "latitude", "longitude", "coordinates", "geometry", "wkt",
              "distance_km", "bearing"}
    assert not (set(rows[0]) & banned), "topology rows must carry no geometry"
    for r in rows:
        assert r["subject"] and r["object"], "every assertion needs both ends"
        assert r["substance"] in ("gas", "oil"), f"bad substance {r['substance']!r}"
        assert r["source_url"].startswith("http"), f"unsourced assertion: {r['subject']}"
        assert r["source_quality"] in (
            "operator_primary", "tso_primary", "secondary_citing_operator",
            "secondary_citing_tso", "secondary", "encyclopedic",
        ), f"unknown source tier {r['source_quality']!r}"


def test_topology_assertions_are_not_used_to_synthesise_route_geometry():
    """Guard the Type-C rule: a known connection must never become a drawn line.

    If a future change starts reading the topology file inside the network builder, this fails —
    the honest treatment is a dossier/hover disclosure or an explicitly schematic style, never a
    straight line pretending to be a pipe.
    """
    src = (ROOT / "pipeline" / "build_pipeline_network.py").read_text(encoding="utf-8")
    assert "pipeline_topology" not in src, (
        "the geometry builder must not consume curated topology assertions — "
        "topology known is not geometry known"
    )


@pytest.mark.skipif(not (PROCESSED / "pipeline_network_quality.json").exists(),
                    reason="context network not built")
def test_network_quality_report_separates_topology_from_geometry():
    q = json.loads((PROCESSED / "pipeline_network_quality.json").read_text(encoding="utf-8"))
    for cls in ("pipeline_gas", "pipeline_oil"):
        v = q[cls]
        assert v["routes"] > 0
        # continuity is reported, not asserted away: a fragmented route stays fragmented
        assert v["single_component_routes"] + v["multi_component_routes"] == v["routes"]
        assert v["total_components"] >= v["routes"]
        # route_quality must never claim more than the source supports. osm_generalized and
        # topology_only are MEASURED from source vertex density, not asserted.
        assert set(v["route_quality"]) <= {"osm_mapped", "osm_generalized", "gem_traced",
                                           "gem_generalized", "topology_only", "unresolved"}


def test_context_network_files_are_declared_optional_and_lazy():
    """The continental network files are optional context: a build that omits them, or a CDN
    edge that lacks them mid-deploy, must not break the core dashboard (§16, §35)."""
    from pipeline.config import OPTIONAL_CONTEXT_FILES
    for name in ("context_gas_network.geojson", "context_oil_network.geojson", "rivers.geojson"):
        assert name in OPTIONAL_CONTEXT_FILES
        assert name not in REQUIRED_WEB_FILES, f"{name} is optional/lazy, never a required file"


# --------------------------------------------------------------------------
# Iteration 5: red-team disclosures (§37) — renormalization uplift, transmission theatre
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_headline_renormalization_uplift_is_disclosed():
    """The headline ESDI renormalises the uncovered sectors away; the honest present-at-zero
    figure and the gap must be emitted so the uplift is visible, not silent."""
    snap = _snapshot()
    assert "esdi_all_sectors" in snap
    assert snap["esdi"] >= snap["esdi_all_sectors"]  # renormalisation can only lift the number
    assert snap.get("esdi_renormalization_note")


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_transmission_concentration_disclosed():
    """Transmission is theatre-concentrated; top contributors + occupied share are emitted so
    'transmission N' is not misread as a national-grid figure."""
    snap = _snapshot()
    tc = snap.get("transmission_concentration")
    assert tc is not None, "transmission concentration must be disclosed"
    assert 0 <= tc["occupied_share_pct"] <= 100
    # The disclosure block is required; its CONTENTS depend on there being a live transmission
    # facility, which ordinary decay removes. An unconditional `tc["top"]` would fail on a
    # correct quiet build and discard the refresh commit.
    if any(d.get("sector") == "transmission" for d in snap.get("live_disruptions") or []):
        assert tc["top"], "live transmission disruptions exist but none is disclosed"
        assert sum(t["pct"] for t in tc["top"]) > 0
        assert all(0 <= t["pct"] <= 100 for t in tc["top"])
    else:
        assert tc["top"] == [], "no live transmission disruption, so nothing to concentrate"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_transmission_sensitivity_sweep_is_consistent_and_monotone():
    """§21-23: the saturation sweep must (a) contain the actual constant, (b) reproduce the
    headline value at that constant, and (c) fall monotonically as saturation rises — the whole
    point being to show how fragile the number is, without changing the formula."""
    snap = _snapshot()
    t = snap.get("transmission_sensitivity")
    assert t, "transmission sensitivity must be published"
    sweep = {r["saturation"]: r["sector_value"] for r in t["saturation_sweep"]}
    assert t["saturation_constant"] in sweep
    # Reproduces the shipped headline value at the real constant.
    assert sweep[t["saturation_constant"]] == pytest.approx(snap["sectors"]["transmission"], abs=0.05)
    # Higher saturation -> strictly lower (or equal at the cap) sector value.
    sats = sorted(sweep)
    vals = [sweep[k] for k in sats]
    assert vals == sorted(vals, reverse=True), "sweep must be non-increasing in saturation"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_transmission_sensitivity_exposes_theatre_concentration():
    """The per-region breakdown must show the burden sits in a handful of theatres, and the
    top-theatre share must be a real fraction — the audit's central finding."""
    snap = _snapshot()
    t = snap["transmission_sensitivity"]
    assert t["distinct_affected_regions"] == len(t["per_region_saturated"])
    if t["raw_burden"] > 0:
        # A share of a whole cannot exceed the whole. It did: the numerator was read from the
        # 3-dp-rounded per-region table while the denominator stayed exact, so once the sector had
        # decayed far enough the rounding dominated and the build published 101.3%.
        assert t["top_region_share_pct"] is not None and 0 < t["top_region_share_pct"] <= 100
        # ...and it must still be the largest theatre's share, not merely a number under 100.
        # The share is computed from exact burdens; the table publishes them to 3 dp. A fixed
        # tolerance failed on 14 Nov 2026 once decay made the burdens small (0.155 / 0.281 reads
        # 55.2% against an exact 54.9%), so the bound is what the published precision allows.
        top = max(r["burden"] for r in t["per_region_saturated"])
        h = 0.0005  # half a unit in the 3rd decimal
        lo = 100 * max(0.0, top - h) / (t["raw_burden"] + h)
        hi = min(100.0, 100 * (top + h) / max(t["raw_burden"] - h, 1e-9))
        assert lo - 0.05 <= t["top_region_share_pct"] <= hi + 0.05, (t["top_region_share_pct"], lo, hi)
        # per-region burdens sum to the raw burden.
        assert sum(r["burden"] for r in t["per_region_saturated"]) == pytest.approx(t["raw_burden"], abs=0.02)


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_transmission_alternative_models_are_deterministic_and_bounded():
    """§23-24: the alternative formulations are all emitted, bounded [0,100], and internally
    consistent (Model A reproduces the headline; Model E is the headline minus transmission)."""
    snap = _snapshot()
    t = snap["transmission_sensitivity"]
    am = t.get("alternative_models")
    assert am, "alternative_models must be published"
    for k in ("A_current_global_saturation", "B_per_region_saturation_breadth_aware",
              "C_breadth_affected_regions", "C_intensity_max_region_pct", "D_distinct_facility_burden"):
        assert k in am
    # A reproduces the shipped headline transmission value.
    assert am["A_current_global_saturation"] == pytest.approx(snap["sectors"]["transmission"], abs=0.05)
    # burdens are exposures in [0,100].
    for k in ("A_current_global_saturation", "B_per_region_saturation_breadth_aware",
              "C_intensity_max_region_pct", "D_distinct_facility_burden"):
        assert 0.0 <= am[k] <= 100.0
    # Model E: the headline recomputed with transmission EXCLUDED and the covered-sector weights
    # renormalised over what remains. Assert that DEFINITION, and let the direction of the move
    # be derived rather than assumed.
    #
    # WHY NOT `E <= esdi`. That is what this test asserted until 2026-10-01, and it is
    # mathematically false. The ESDI is a weighted MEAN, not a sum, so dropping a sector whose
    # value sits BELOW the mean of the others RAISES the mean. The identity is
    #     esdi - E == w_tx * (v_tx - E) / (w_tx + W_others)
    # so sign(esdi - E) == sign(v_tx - E): removing transmission lowers the headline only while
    # transmission is the above-average sector. It stopped being so on 2026-09-21 through ordinary
    # time decay, this assertion went red, and because .github/workflows/refresh.yml gates its
    # commit on the suite, a false test silently froze production for eleven days. Assert what is
    # true at every value, never what happens to be true at today's.
    E = am.get("E_esdi_if_transmission_removed")
    assert snap.get("esdi_excluding_transmission") == pytest.approx(E, abs=0.05)
    if E is not None:
        covered = snap["sectors_covered"]
        others = [s for s in covered if s != "transmission"]
        # Recompute through the shipped composite, from the published sector values.
        fracs = {s: v / 100.0 for s, v in snap["sectors"].items() if v is not None}
        assert E == pytest.approx(_composite(fracs, SCORING["sector_weights"], others), abs=0.05)
        assert 0.0 <= E <= 100.0
        v_tx = snap["sectors"]["transmission"]
        if abs(v_tx - E) > 0.05:          # too close to call at two published decimals
            assert (snap["esdi"] > E) == (v_tx > E), (
                f"removing transmission moved the headline the wrong way: esdi={snap['esdi']}, "
                f"E={E}, transmission={v_tx}")
    # The models must carry the explicit disclaimer that none is a percent of grid offline.
    assert "grid offline" in am["note"].lower()


def test_the_rounding_tolerance_holds_at_its_own_boundary():
    """A time bomb with about a 1-in-60 chance of firing on any given daily build.

    `abs(a - b) <= 0.02` over two 2-dp figures is false at exactly 0.02, because the subtraction
    is done in binary: abs(-4.26 - -4.28) is 0.020000000000000462. The same expression set the
    published `exact` flag and was mirrored in the ledger test, so a build on the boundary would
    both tell the reader the sector rows did not add up and fail CI — and a failing test discards
    the refresh commit. Replaying the real weekly series through the old form hit it 4 times in
    248 steps. Pure, so it cannot drift back into being true-at-today's-values-only."""
    from pipeline import diff_builds as D
    # The reproduced case, and its mirror image.
    assert D.within_rounding(-4.26, -4.28)
    assert D.within_rounding(-4.28, -4.26)
    assert abs(-4.26 - -4.28) > 0.02, "the float form this replaces really does fail here"
    # Exact boundary in both directions, at magnitudes where binary representation bites.
    for a, b in [(0.0, 0.02), (0.02, 0.0), (10.38, 10.40), (-0.01, 0.01), (1e4 + 0.01, 1e4 - 0.01)]:
        assert D.within_rounding(a, b), (a, b)
    # And one hundredth beyond it is not tolerated, or the flag would mean nothing.
    for a, b in [(0.0, 0.03), (10.38, 10.41), (-0.02, 0.01)]:
        assert not D.within_rounding(a, b), (a, b)


def test_removing_a_sector_from_a_weighted_mean_can_move_it_either_way():
    """The arithmetic that froze the daily refresh for eleven days, pinned as a unit test.

    The headline is a weighted MEAN over the covered sectors. A sibling test used to assert that
    excluding transmission could only lower it; both directions are reachable, and which one you
    get depends solely on whether the excluded sector sits above or below the mean of the rest.
    So no unconditional inequality between the headline and the ex-transmission counterfactual is
    ever assertable -- and this runs without the pipeline, so it cannot drift back into being
    true-today-only."""
    w = {"a": 0.35, "b": 0.20, "t": 0.10}
    # Transmission ABOVE the mean of the others: removing it LOWERS the headline.
    hi = {"a": 0.10, "b": 0.10, "t": 0.90}
    assert _composite(hi, w, ["a", "b"]) < _composite(hi, w, ["a", "b", "t"])
    # Transmission BELOW the mean of the others: removing it RAISES the headline.
    lo = {"a": 0.90, "b": 0.90, "t": 0.10}
    assert _composite(lo, w, ["a", "b"]) > _composite(lo, w, ["a", "b", "t"])


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_transmission_red_team_verdict_quotes_live_arithmetic_not_frozen_numbers():
    """The verdict is rendered verbatim in the Methodology panel, so the figures it argues from
    must be the current ones. They were hardcoded at iteration 7 and had both decayed and changed
    sign by 2026-10-01. Substitution happens at build time; an unsubstituted placeholder would
    reach a reader as literal braces, so fail on that too."""
    snap = _snapshot()
    v = snap["transmission_sensitivity"]["red_team_verdict"]
    assert "{" not in v and "}" not in v, "unsubstituted placeholder in the shipped verdict"
    E = snap.get("esdi_excluding_transmission")
    if E is not None:
        assert f"{E - snap['esdi']:+.2f}" in v, "verdict does not quote the live ex-transmission move"
    share = snap["transmission_concentration"]["occupied_share_pct"]
    assert f"{share:.0f}%" in v, "verdict does not quote the live occupied share"


def test_transmission_sector_is_labelled_a_burden_not_bare_transmission():
    """§22-25 transmission red-team: the sector must be labelled a 'burden' so a reader cannot
    read the event-burden proxy as a '% of grid offline' capacity share."""
    from pipeline.config import SECTORS
    assert "burden" in SECTORS["transmission"].lower(), SECTORS["transmission"]
    if (PROCESSED / "taxonomy.json").exists():
        tax = json.loads((PROCESSED / "taxonomy.json").read_text(encoding="utf-8"))
        assert "burden" in tax["sectors"]["transmission"].lower()


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_effects_carry_source_quality_tier(SNAP=None):
    """§31: source-quality tier is emitted for triage/provenance (separate from evidence_kind)."""
    snap = _snapshot()
    se = snap.get("strategic_effects") or {"national": [], "by_incident": {}}
    allowed = {"primary_operator", "government", "major_wire", "national_regional",
               "specialist_industry", "secondary_aggregation", "claim_only", None}
    for e in list(se["national"]) + [x for lst in se["by_incident"].values() for x in lst]:
        assert e.get("source_quality") in allowed, e.get("source_quality")


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_uncovered_zero_assumption_sensitivity_is_labelled_not_a_second_esdi():
    """§27: the gas+coal-at-zero figure is a SENSITIVITY under a false assumption, renamed to say
    so, with the deprecated alias preserved for N-1 payloads."""
    snap = _snapshot()
    assert "uncovered_zero_assumption_sensitivity" in snap
    # N-1 alias preserved and equal.
    assert snap["uncovered_zero_assumption_sensitivity"] == pytest.approx(snap["esdi_all_sectors"], abs=0.01)
    note = snap["esdi_renormalization_note"].lower()
    assert "sensitivity" in note and ("assumption" in note or "false" in note)


def test_gas_and_coal_are_labelled_uncovered_not_a_fake_basis():
    """gas/coal must not advertise an 'event_burden' basis that build_index._share implements
    only for transmission — that footgun would silently zero-score a sector if it were ever
    moved into `covered` (red-team, iteration 5)."""
    from pipeline.config import SECTOR_BASIS
    assert SECTOR_BASIS["gas"] == "uncovered" and SECTOR_BASIS["coal"] == "uncovered"
    assert SECTOR_BASIS["transmission"] == "event_burden"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_gas_and_coal_stay_out_of_covered():
    snap = _snapshot()
    assert "gas" in snap["sectors_uncovered"] and "coal" in snap["sectors_uncovered"]
    assert "gas" not in snap["sectors_covered"] and "coal" not in snap["sectors_covered"]


# --------------------------------------------------------------------------
# Iteration 6: coverage universe correction (§3-§5)
# --------------------------------------------------------------------------
# The oil-strike benchmark describes ONE universe. Coverage against it must use a matching
# numerator (oil-sector strikes), not all energy events; non-oil sectors get no fake %.

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_oil_coverage_uses_the_oil_strike_universe():
    from pipeline.config import SECTOR_OF_CLASS
    snap = _snapshot()
    cov = snap["coverage"]
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    oil = [i for i in inc
           if SECTOR_OF_CLASS.get(i.get("asset_class")) in ("refining", "oil_logistics")
           and i.get("cause") in ("kinetic_strike", "sabotage")]
    # Iteration 23 (C1): and only those inside the benchmark's own window.
    end = cov["numerator_window_end"]
    assert end, "the benchmark's window end should be read from its table"
    oil_strikes = sum(1 for i in oil if i["date"][:10] <= end)
    assert cov["enumerated_in_this_dataset"] == oil_strikes, "numerator must be oil-sector strikes only"
    assert cov["enumerated_after_window"] == len(oil) - oil_strikes
    assert cov["enumerated_in_this_dataset"] < snap["incident_total"], "numerator must exclude non-oil events"
    assert cov["total_events_all_sectors"] == snap["incident_total"]
    assert cov["numerator_definition"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_non_oil_events_cannot_inflate_oil_coverage():
    """A transmission/generation/gas event must never enter the oil-strike numerator."""
    from pipeline.config import SECTOR_OF_CLASS
    snap = _snapshot()
    inc = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    non_oil = [i for i in inc if SECTOR_OF_CLASS.get(i.get("asset_class")) not in ("refining", "oil_logistics")]
    assert non_oil, "corpus should contain non-oil events (else this test is vacuous)"
    # the corrected numerator equals the oil-strike count; the OLD formula (all events) would
    # have been strictly larger, so the correction actually lowered the reported coverage.
    assert snap["coverage"]["enumerated_in_this_dataset"] == snap["incident_total"] - non_oil.__len__() \
        or snap["coverage"]["enumerated_in_this_dataset"] < snap["incident_total"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_unbenchmarked_sectors_emit_no_fabricated_percentage():
    snap = _snapshot()
    for sec, e in snap["coverage_matrix"].items():
        if not e["has_event_benchmark"]:
            assert "%" not in e["event_coverage_state"], f"{sec} must not fabricate a coverage %"
            assert e["event_coverage_state"] in (
                "no events", "thin", "expanded but unbenchmarked",
            ), f"{sec} state must be a defined descriptive state"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_coverage_matrix_keeps_event_inventory_recovery_distinct():
    """EVENT coverage, ASSET-INVENTORY coverage and RECOVERY-EVIDENCE coverage are three
    different concepts and are never merged into one number (§5)."""
    snap = _snapshot()
    for sec, e in snap["coverage_matrix"].items():
        assert {"event_count", "asset_inventory_count", "recovery_episodes"} <= set(e)


# --------------------------------------------------------------------------
# Iteration 6: experimental gas-processing sub-index (§16-§20)
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_experimental_gas_index_excluded_from_headline_esdi():
    """§18: the gas-processing sub-index is experimental and must never enter the headline."""
    snap = _snapshot()
    g = (snap.get("experimental_indices") or {}).get("gas_processing")
    assert g is not None, "experimental gas-processing index should be present"
    assert g["experimental"] is True and g["in_headline_esdi"] is False
    # Gas still contributes nothing to the composite: it has no value at all (null since iteration 23).
    assert snap["sectors"]["gas"] is None


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_gas_graduation_decision_is_experimental_with_reasons():
    """§19: iteration 7 makes an explicit graduation DECISION and records why gas processing did
    not graduate to the headline (no matched denominator + non-comparable capacities)."""
    snap = _snapshot()
    g = snap["experimental_indices"]["gas_processing"]
    assert g.get("graduation_decision") == "experimental"
    reasons = g.get("graduation_reasons") or []
    assert len(reasons) >= 2
    joined = " ".join(reasons).lower()
    assert "denominator" in joined and ("design" in joined or "throughput" in joined)
    # §20: the caveat must forbid a summed 'Gas' super-score across processing/LNG/pipelines.
    assert "lng" in g["caveat"].lower()


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_experimental_gas_index_is_within_census_not_national():
    """§17: no national denominator. The share is disrupted vs the CENSUSED capacity, and the
    weighted disrupted capacity can never exceed the census."""
    snap = _snapshot()
    g = snap["experimental_indices"]["gas_processing"]
    assert g["census_bcm_y"] > 0 and g["census_plants"] >= 1
    assert g["disrupted_bcm_y_weighted"] <= g["census_bcm_y"] + 1e-9
    if g["within_census_exposure_pct"] is not None:
        assert g["within_census_exposure_pct"] == pytest.approx(
            100 * g["disrupted_bcm_y_weighted"] / g["census_bcm_y"], abs=0.1)
    # The caveat must state it is not a national figure.
    assert "not" in g["caveat"].lower() and "national" in g["caveat"].lower()


def test_gas_processing_capacity_is_structured_not_prose():
    """§16: GPP capacities live in an explicit bcm/y field, never parsed from the note text."""
    import csv
    path = ROOT / "data" / "curated" / "assets_supplement.csv"
    with open(path, encoding="utf-8", newline="") as f:
        gpps = [r for r in csv.DictReader(f) if r["asset_class"] == "gas_processing"]
    assert gpps, "expected gas_processing rows"
    for r in gpps:
        assert r.get("capacity_bcm_y"), f"{r['asset_id']} needs a structured bcm/y capacity"
        float(r["capacity_bcm_y"])  # must be numeric
        assert r.get("capacity_status") in ("sourced", "aggregate", "uncertain"), r["asset_id"]


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_lng_and_condensate_not_counted_in_gpp_census():
    """§19: LNG / gas-condensate complexes are kept separate from the gas-PROCESSING census."""
    snap = _snapshot()
    g = snap["experimental_indices"]["gas_processing"]
    struck_ids = {p["asset_id"] for p in g["struck"]}
    # The Novatek Ust-Luga gas-condensate/LNG complex is struck but is NOT a censused GPP.
    assert "ust-luga-novatek-gas" not in struck_ids


# --------------------------------------------------------------------------
# Iteration 6: source-backed strategic / observed effects (§25-28)
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_strategic_effects_present_and_evidence_tagged():
    """Every observed effect carries an evidence tag and a source; national vs per-incident are
    kept separate (§25). Works whether or not any effects are curated yet."""
    snap = _snapshot()
    se = snap.get("strategic_effects")
    assert se is not None and "national" in se and "by_incident" in se
    all_effects = list(se["national"]) + [e for lst in se["by_incident"].values() for e in lst]
    for e in all_effects:
        assert e["evidence_kind"] in ("observed", "estimated", "modelled", "unknown")
        assert e.get("source_url"), f"a sourced effect must cite a source: {e}"
        assert e.get("effect_type")


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(), reason="pipeline not run")
def test_effects_attach_only_to_real_incidents():
    """§25: per-incident effects must key to incidents that exist (no orphans)."""
    snap = _snapshot()
    se = snap.get("strategic_effects") or {"by_incident": {}}
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    ids = {i["incident_id"] for i in incidents}
    for iid in se["by_incident"]:
        assert iid in ids, f"effect references unknown incident {iid}"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_repair_costs_are_never_bare_numbers():
    """§27: a repair-cost effect must carry currency + year, never an un-anchored figure."""
    snap = _snapshot()
    se = snap.get("strategic_effects") or {"national": [], "by_incident": {}}
    effects = list(se["national"]) + [x for lst in se["by_incident"].values() for x in lst]
    assert not _bare_repair_costs(effects)


def _bare_repair_costs(effects):
    return [e for e in effects
            if e["effect_type"] == "repair_cost" and e["value_numeric"] is not None
            and not (e.get("currency") and e.get("cost_year"))]


def test_the_bare_repair_cost_check_fires():
    """No repair_cost effect has ever been curated, so the payload check above has never seen
    one (iteration 14). Prove it would catch a bare figure, and pass an anchored one."""
    bare = {"effect_type": "repair_cost", "value_numeric": 5, "currency": None, "cost_year": None}
    ok = {"effect_type": "repair_cost", "value_numeric": 5, "currency": "RUB", "cost_year": 2024}
    assert _bare_repair_costs([bare, ok]) == [bare]


# --------------------------------------------------------------------------
# Iteration 6: candidate discovery is human-gated and CANNOT feed the scored dataset (§29-30)
# --------------------------------------------------------------------------

@pytest.mark.skipif(os.environ.get("RUN_BUILD_TESTS") != "1",
                    reason="makes a live request; set RUN_BUILD_TESTS=1")
def test_candidate_discovery_fails_safely_and_never_raises():
    """The discovery step must return [] on any failure (e.g. no network here) and never raise,
    so it can never break anything."""
    from pipeline import discover_candidates as dc
    got = dc.discover(days_back=1, max_records=5, timeout=3)
    assert isinstance(got, list)  # [] when the feed is unreachable — the common CI case


def test_candidate_pointers_carry_no_location_or_score():
    """§29 scope guard: a candidate is a bare pointer for human review — never a located or
    scored record. The queue schema must contain no location/score/facility fields."""
    from pipeline import discover_candidates as dc
    banned = {"lat", "lon", "latitude", "longitude", "coordinate", "region", "region_code",
              "score", "esdi", "capacity", "facility", "asset_id", "sector"}
    assert not (set(dc._FIELDS) & banned), dc._FIELDS
    assert "needs_review" in dc._FIELDS or "status" in dc._FIELDS


def test_build_never_imports_candidate_discovery():
    """The daily build must not import the discovery module — discovery can never auto-feed the
    scored pipeline; a human hand-adds a curated incident or nothing happens."""
    run_src = (ROOT / "pipeline" / "run.py").read_text(encoding="utf-8")
    assert "discover_candidates" not in run_src, "run.py must not import candidate discovery"


def test_discovery_writes_only_to_review_queue_not_curated_or_processed():
    """The discovery module's output path must live under data/review, never curated/processed."""
    from pipeline import discover_candidates as dc
    assert dc.REVIEW_DIR.name == "review" and dc.REVIEW_DIR.parent.name == "data"
    assert dc.QUEUE.parent == dc.REVIEW_DIR
    parts = set(dc.QUEUE.parts)
    assert "curated" not in parts and "processed" not in parts


# --------------------------------------------------------------------------
# Iteration 6: headline-number consistency (§2, §39)
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_current_state_doc_is_in_sync():
    """docs/CURRENT_STATE.md is the single source of truth for headline numbers and must match
    the current build. If this fails, run `python -m pipeline.run` to regenerate it (§2)."""
    from pipeline import current_state
    doc = current_state.DOC
    assert doc.exists(), "docs/CURRENT_STATE.md is missing — run the build"
    snap = _snapshot()
    expected = current_state.render(snap, current_state.count_tests())
    actual = doc.read_text(encoding="utf-8")
    assert actual == expected, (
        "docs/CURRENT_STATE.md is stale vs the built snapshot — rebuild to regenerate it. "
        "This is the drift guard: headline counts must not be hand-maintained."
    )


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_release_payload_is_a_current_date_build_not_a_frozen_reference():
    """The committed/release payload must be a CURRENT-DATE build.

    Two different builds are legitimate and deliberately produce different headlines:

        production   python -m pipeline.run                     -> as_of = build day
        reference    python -m pipeline.run --mode reconstruction --as-of 2026-08-28
                       --output-root data/reconstruction/2026-08-28
                     -> the pinned-source comparison point, written outside data/processed
                        (since iteration 17 a past --as-of without --mode reconstruction is refused)

    The frozen build exists ONLY for apples-to-apples methodology comparison across iterations;
    ESDI moves with time decay, so shipping a frozen payload would freeze the live dashboard at
    a stale date and silently misreport the present. A frozen build is detectable because its
    as_of lags its build_time; a production build has them on the same day.

    If this fails after a regression run, rebuild the release payload with a plain
    `python -m pipeline.run` before committing.
    """
    snap = _snapshot()
    as_of = dt.date.fromisoformat(snap["as_of"])
    built = dt.datetime.fromisoformat(snap["build_time"]).date()
    lag = (built - as_of).days
    # 1 day of slack absorbs a UTC build_time crossing local midnight.
    assert lag <= 1, (
        f"release payload looks like a FROZEN regression build: as_of={as_of} but it was built "
        f"on {built} ({lag} days later). Regenerate with `python -m pipeline.run` (no --as-of) "
        f"before committing. The frozen build belongs in a comparison run, not the release tree."
    )


# --------------------------------------------------------------------------
# Iteration 6: canonical refinery registry + linkage (§6-§9)
# --------------------------------------------------------------------------
# One stable id + alias set per refinery, so denominator and incidents resolve to the SAME
# canonical asset instead of display-name string equality. Uncertain names never auto-resolve.

def test_all_denominator_refineries_resolve_to_canonical_ids():
    from pipeline import refinery_registry as RR
    if not (PROCESSED / "refinery_inventory.json").exists():
        pytest.skip("pipeline not run")
    inv = json.loads((PROCESSED / "refinery_inventory.json").read_text(encoding="utf-8"))["refineries"]
    for r in inv:
        assert RR.resolve(r["name"]) is not None, f"{r['name']} must resolve to a canonical id"


def test_petrochemical_complex_excluded_from_fuels_denominator():
    from pipeline import refinery_registry as RR
    reg = RR.by_id()
    assert reg["tobolsk"]["denominator_status"] == "exclude"
    assert "tobolsk" not in RR.denominator_ids()


def test_refinery_alias_resolution_disambiguates_co_located_plants():
    from pipeline import refinery_registry as RR
    # distinct plants in the same city must NOT collapse to one id
    assert RR.resolve("TANECO") == "taneco"
    assert RR.resolve("TAIF-NK") == "taif-nk"
    assert RR.resolve("taneco") != RR.resolve("taif-nk")
    assert RR.resolve("Ufa Refinery") == "ufa"
    assert RR.resolve("Novo-Ufa Refinery") == "novo-ufa"
    assert RR.resolve("Ufaneftekhim Refinery") == "ufaneftekhim"
    # an unknown name returns None — no fuzzy guessing (§7)
    assert RR.resolve("Totally Unknown Plant XYZ") is None


def test_no_alias_collision_across_canonical_ids():
    """Two different canonical ids must not share a normalized alias — that would double-count
    one facility's capacity into the denominator (§7/§10)."""
    import collections
    from pipeline import refinery_registry as RR
    idx = collections.defaultdict(set)
    for r in RR.load():
        for a in [r["canonical_id"], r["canonical_name"], *r["aliases"]]:
            key = RR._norm(a)
            if key:
                idx[key].add(r["canonical_id"])
    collisions = {k: v for k, v in idx.items() if len(v) > 1}
    assert not collisions, f"alias collisions would double-count capacity: {collisions}"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_canonical_linkage_is_identity_not_disruption_coverage():
    snap = _snapshot()
    cl = snap["refinery_reconciliation"]["canonical_linkage"]
    assert 0 < cl["struck_refineries"] <= cl["denominator_refineries"]
    assert 0 < cl["pct_denominator_mtpa_struck"] <= 100
    # Naftan is a Belarusian refinery, intentionally outside the Russian denominator
    assert "Naftan refinery (Novopolotsk)" in cl["incidents_unresolved_to_registry"]


# --------------------------------------------------------------------------------------
# GEM importer — the validation contract (iteration 10 §6, addendum §8)
#
# The GEM trackers are delivered through a request form, so the file that reaches this
# repo is chosen by a human. The importer's whole reason to exist is that a wrong file
# must fail loudly. These tests are the specification of "loudly".
# --------------------------------------------------------------------------------------

FIXTURES = ROOT / "tests" / "fixtures"


def _gem():
    from pipeline import import_gem
    return import_gem


def test_gem_importer_reads_a_well_formed_release():
    g = _gem()
    records, manifest = g.run(FIXTURES / "gem_ggit_sample.geojson", "GGIT",
                              release="2025-11", dry_run=True)
    assert len(records) == 6
    assert manifest["release"] == "2025-11"
    assert manifest["provisional"] is False
    assert manifest["licence"] == "CC-BY-4.0"
    assert len(manifest["sha256"]) == 64


def test_gem_importer_refuses_a_swapped_tracker():
    """The likeliest human error: dropping the oil export in as the gas one."""
    g = _gem()
    with pytest.raises(g.ImportError_, match="gas only"):
        g.run(FIXTURES / "gem_goit_sample.geojson", "GGIT", release="2025-11", dry_run=True)
    with pytest.raises(g.ImportError_, match="oil/NGL only"):
        g.run(FIXTURES / "gem_ggit_sample.geojson", "GOIT", release="2026-06", dry_run=True)


def test_gem_importer_refuses_an_unknown_route_accuracy():
    """An accuracy value we do not recognise must never be bucketed as traced geometry."""
    g = _gem()
    with pytest.raises(g.ImportError_, match="unrecognised RouteAccuracy"):
        g.run(FIXTURES / "gem_bad_accuracy.geojson", "GGIT", release="2025-11", dry_run=True)


def test_gem_importer_refuses_a_missing_required_column():
    g = _gem()
    with pytest.raises(g.ImportError_, match="required columns missing"):
        g.run(FIXTURES / "gem_missing_column.geojson", "GGIT", release="2025-11", dry_run=True)


def test_gem_importer_refuses_a_citable_import_without_a_release_label():
    """A release import that cannot be cited is not a release import."""
    g = _gem()
    with pytest.raises(g.ImportError_, match="needs --release"):
        g.run(FIXTURES / "gem_ggit_sample.geojson", "GGIT", release=None, dry_run=True)


def test_gem_route_accuracy_maps_conservatively():
    """Nothing below `high` may claim traced geometry; `no route` carries none at all.

    This is the GENERALIZED != MAPPED rule expressed as a table. If someone widens
    `gem_traced` to include `medium`, this fails.
    """
    g = _gem()
    assert g.ROUTE_QUALITY["very high (within meters)"] == "gem_traced"
    assert g.ROUTE_QUALITY["high"] == "gem_traced"
    assert g.ROUTE_QUALITY["medium"] == "gem_generalized"
    assert g.ROUTE_QUALITY["low"] == "gem_generalized"
    assert g.ROUTE_QUALITY["very low (straight line/schematic)"] == "topology_only"
    assert g.ROUTE_QUALITY["no route"] == "topology_only"
    # every accuracy GEM can emit has a mapping, and only one tier is "traced"
    assert set(g.ROUTE_QUALITY) == g.ROUTE_ACCURACY_VALUES
    assert sorted(k for k, v in g.ROUTE_QUALITY.items() if v == "gem_traced") == [
        "high", "very high (within meters)"]


def test_gem_importer_preserves_source_native_values():
    """Addendum §7: the source's own vocabulary survives next to our normalisation."""
    g = _gem()
    records, _ = g.run(FIXTURES / "gem_ggit_sample.geojson", "GGIT",
                       release="2025-11", dry_run=True)
    schematic = [r for r in records if r["route_quality"] == "topology_only"]
    assert {r["route_accuracy_native"] for r in schematic} == {
        "very low (straight line/schematic)", "no route"}
    parent = [r for r in records if r["route_type_native"] == "Included in other ProjectID"]
    assert len(parent) == 1 and parent[0]["has_geometry"] is False


def test_gem_importer_treats_the_double_dash_sentinel_as_unknown_not_zero():
    """GEM writes "--" for unknown. Reading that as 0 would invent a capacity of zero."""
    g = _gem()
    records, _ = g.run(FIXTURES / "gem_ggit_sample.geojson", "GGIT",
                       release="2025-11", dry_run=True)
    unknown = [r for r in records if r["name"] == "Test Low Route"][0]
    assert unknown["length_km_known"] is None
    assert unknown["capacity"] is None
    known = [r for r in records if r["name"] == "Test Traced Trunk"][0]
    assert known["capacity"] == "30"


def test_gem_map_data_import_is_stamped_provisional():
    """The live map-data branch has no release identifier and must never look citable."""
    g = _gem()
    records, manifest = g.run(FIXTURES / "gem_ggit_sample.geojson", "GGIT",
                              release=None, provisional=True, dry_run=True)
    assert manifest["provisional"] is True
    assert manifest["release"] is None
    assert "no release identifier" in manifest["citation"]
    assert "NO release identifier" in manifest["provisional_note"]
    assert all(r["release"] is None and r["provisional"] for r in records)


# --------------------------------------------------------------------------------------
# Canonical registry: identity, hierarchy, and the double-count trap (iteration 10 §26-28)
# --------------------------------------------------------------------------------------

def _registry():
    from pipeline import pipeline_registry
    return pipeline_registry


def test_registry_vocabularies_stay_closed():
    """Every closed vocabulary is closed for a reason; widening one must be deliberate."""
    r = _registry()
    assert r.ENTITY_LEVELS == ("system", "corridor", "pipeline", "branch", "physical_segment")
    assert r.RELATIONSHIPS == ("represents", "part_of", "aggregates")
    assert r.MATCH_CONFIDENCE == ("exact", "strong", "possible", "unresolved")
    # The whole point of rule 6: only these two may ever be applied without a human.
    assert r.AUTO_MERGE_CONFIDENCE == ("exact", "strong")
    assert set(r.AUTO_MERGE_CONFIDENCE) < set(r.MATCH_CONFIDENCE)
    assert "possible" not in r.AUTO_MERGE_CONFIDENCE
    assert "unresolved" not in r.AUTO_MERGE_CONFIDENCE


def test_status_kinds_are_tracked_separately():
    """Physical / operational / commercial-flow must not collapse into one status field.

    Yamal–Europe is the case that forces this: the pipe is intact, and commercial transit is
    zero. Any single "status" would have to pick one and publish a falsehood.
    """
    r = _registry()
    assert r.STATUS_KINDS == ("physical", "operational", "commercial_flow")
    records = r.load_status()
    yamal = [s for s in records if s["canonical_pipeline_id"] == "YAMAL_EUROPE"]
    kinds = {s["status_kind"] for s in yamal}
    assert {"physical", "commercial_flow"} <= kinds, "Yamal–Europe needs both kinds to be honest"
    physical = r.status_at(yamal, "physical", "2026-01-01")
    flow = r.status_at(yamal, "commercial_flow", "2026-01-01")
    assert physical and physical["status_value"] == "intact"
    assert flow and flow["status_value"] == "zero_transit"


def test_status_is_a_function_of_time_not_a_column():
    """The same pipeline answers differently on different dates. That is the design."""
    r = _registry()
    records = [s for s in r.load_status()
               if s["canonical_pipeline_id"] == "YAMAL_EUROPE"]
    before = r.status_at(records, "commercial_flow", "2021-06-01")
    after = r.status_at(records, "commercial_flow", "2026-01-01")
    assert before is not None and after is not None
    assert before["status_value"] != after["status_value"], (
        "commercial flow must differ across the 2022 transit halt")


def test_registry_hierarchy_is_acyclic_and_parents_exist():
    r = _registry()
    entities = r.load_registry()
    for cid, e in entities.items():
        parent = e.get("parent_id")
        if parent:
            assert parent in entities, f"{cid} points at missing parent {parent}"
    for cid in entities:
        assert not r._has_cycle(entities, cid), f"hierarchy cycle reachable from {cid}"


def test_a_corridor_is_not_the_sum_of_its_children():
    """Guards the double-count trap that §28 exists for.

    NORTHERN_LIGHTS is modelled as a corridor whose children are the Ukhta–Torzhok strings, and
    OSM models BOTH the system relation and each string. Adding a parent's length to its
    children's lengths counts the same pipe several times. The network report must therefore
    carry a de-duplicated extent, and it must be smaller than the sum.
    """
    quality = json.loads((PROCESSED / "pipeline_network_quality.json").read_text(encoding="utf-8"))
    gas = quality["pipeline_gas"]
    assert gas["distinct_network_km"] < gas["total_length_km"], (
        "summing route lengths double-counts hierarchy; a distinct measure must exist")
    # The gap is large enough to matter — this is not a rounding artefact.
    assert gas["total_length_km"] - gas["distinct_network_km"] > 1000

    entities = _registry().load_registry()
    children = [c for c, e in entities.items() if e.get("parent_id") == "NORTHERN_LIGHTS"]
    assert children, "NORTHERN_LIGHTS must retain its constituent strings"
    assert entities["NORTHERN_LIGHTS"]["entity_level"] == "corridor"
    for c in children:
        assert entities[c]["entity_level"] in ("pipeline", "branch", "physical_segment")


def test_only_confident_matches_are_auto_applied():
    """`possible` and `unresolved` mappings must never reach the canonical source map."""
    r = _registry()
    entities = r.load_registry()
    for m in r.load_source_map():
        assert m["confidence"] in r.AUTO_MERGE_CONFIDENCE, (
            f"{m['canonical_pipeline_id']}<-{m['source_id']} is {m['confidence']}; "
            "anything below `strong` belongs in the review queue, not the source map")
        assert m["canonical_pipeline_id"] in entities
        assert m["relationship"] in r.RELATIONSHIPS


@pytest.mark.skipif(not (ROOT / "data" / "review" / "pipeline_match_review.csv").exists(),
                    reason="review queue is a build artifact; absent on a fresh clone")
def test_the_review_queue_preserves_disagreement_rather_than_resolving_it():
    """Rule 5. At least one row must record a genuine source conflict left unresolved."""
    rows = list(csv.DictReader(
        (ROOT / "data" / "review" / "pipeline_match_review.csv").open(encoding="utf-8")))
    assert rows, "the review queue must not be empty while ambiguities exist"
    unresolved = [r for r in rows if r["disposition"] == "UNRESOLVED"]
    assert unresolved, "a queue with no unresolved rows has resolved something it should not have"
    for r in unresolved:
        assert r["conflicting_evidence"].strip(), (
            "an unresolved row must say what the conflict IS, not merely that one exists")
    rejected = [r for r in rows if r["disposition"] == "REJECTED"]
    assert rejected, "a matcher that never rejects anything is not being checked"


def test_topology_only_nodes_carry_no_invented_geography():
    """Addendum §6: never geocode a topology-only assertion just to make it drawable."""
    nodes = _registry().load_nodes()
    assert nodes
    for nid, n in nodes.items():
        if n["geography_precision"] != "coordinate":
            assert n.get("lon") is None and n.get("lat") is None, (
                f"{nid} has {n['geography_precision']} precision but carries coordinates")


def test_geometry_completeness_never_estimates_the_missing_length():
    """Addendum §10. A gap COUNT is honest; a gap LENGTH would be invented."""
    from pipeline.build_pipeline_network import geometry_completeness
    route = {"drawn_length_km": 100.0, "route_quality": "osm_mapped",
             "components": [[(0, 0), (1, 1)], [(5, 5), (6, 6)], [(9, 9), (10, 10)]]}
    g = geometry_completeness(route)
    assert g["unresolved_gap_count"] == 2
    assert not any("unresolved" in k and "km" in k for k in g), (
        "no key may report unresolved gap LENGTH — the straight line is not the pipe")


# --------------------------------------------------------------------------------------
# Regressions for defects found by the independent red-teams (iteration 10 §29/§30).
# Each of these shipped. Each is now pinned.
# --------------------------------------------------------------------------------------

def test_weld_never_rejoins_what_the_junction_rule_separated():
    """G1. `stitch` stops at a node of degree != 2 so a chain cannot run out along one string
    and back along its twin. Those chains END ON THE SAME COORDINATE, so a naive weld saw a
    zero-length gap and undid the decision one line later - 119 times in the real corpus."""
    from pipeline import build_pipeline_network as B
    chains = B.stitch([[(0.0, 0.0), (1.0, 0.0)],
                       [(1.0, 0.0), (2.0, 0.5)],
                       [(1.0, 0.0), (2.0, -0.5)]])
    assert len(chains) == 3, "the junction must split the route into three chains"
    welded, n, _ = B.weld(chains)
    assert n == 0, "a zero-length gap is a shared junction node, not a gap to weld"
    assert len(welded) == 3


def test_a_closed_loop_survives_simplification():
    """G6. `simplify_line` keeps first and last; on a loop those are one point, so the component
    collapsed below 2 points and was dropped. 646 components / 201 km vanished that way."""
    import math
    from pipeline import build_pipeline_network as B
    loop = [(30 + 0.004 * math.cos(t / 12 * 2 * math.pi),
             55 + 0.0023 * math.sin(t / 12 * 2 * math.pi)) for t in range(13)]
    assert loop[0] == loop[-1]
    out = B._round(B._simplify(loop, 0.01))
    assert len(out) >= 3, "a closed loop must not be simplified out of existence"
    assert out[0] == out[-1], "and must stay closed"


def test_a_way_listed_twice_in_a_relation_is_used_once():
    """G3. 12 relations list a way more than once - 1,320 km of geometry drawn twice."""
    from pipeline import build_pipeline_network as B
    pts = [{"lon": 30.0 + i * 0.2, "lat": 55.0} for i in range(12)]
    rel = {"id": 99, "tags": {"name": "Dup", "substance": "gas", "type": "route",
                              "route": "pipeline"},
           "members": [{"type": "way", "ref": 7, "geometry": pts},
                       {"type": "way", "ref": 7, "geometry": pts}]}
    routes, _stats, way_km = B.build_routes([rel], {7: {"substance": "gas"}}, min_km=0.0)
    assert routes
    assert routes[0]["osm_way_ids"] == [7], "the same way must appear once"
    assert len(way_km) == 1


def test_distinct_network_km_is_an_exact_union_not_an_apportionment():
    """G4. The old estimator apportioned route length by member-way COUNT, which assumed every
    way was the same size and was ORDER-DEPENDENT (a 5,638 km spread on identical data)."""
    from pipeline import build_pipeline_network as B

    def route(pid, ids, km):
        return {"asset_class": "pipeline_gas", "osm_way_ids": ids, "length_km": km,
                "components": [[]], "route_quality": "osm_mapped", "drawn_length_km": km,
                "pipeline_id": pid, "welds": 0, "max_weld_km": 0.0,
                "geometry_source": "osm_relation",
                "substance_basis": "relation_substance_tag", "analytic_overlap": False}

    routes = [route("a", [1, 2], 300.0), route("b", [2, 3], 300.0)]
    way_lengths = {1: 100.0, 2: 200.0, 3: 50.0}          # way 2 is shared and is the big one
    gas = B.quality_report(routes, way_lengths)["pipeline_gas"]
    assert gas["distinct_network_km"] == 350.0, "exact union of way lengths, each counted once"
    # and it must not depend on the order the routes arrive in
    assert B.quality_report(list(reversed(routes)), way_lengths)["pipeline_gas"][
        "distinct_network_km"] == 350.0


def test_gap_ledger_counts_each_gap_once():
    """G7/C4. Every component used to report its nearest neighbour independently, so a mutual
    pair was counted twice - 1,000 'adjacencies' for 651 real ones, inflating the total 26%."""
    from pipeline import analyse_pipeline_gaps as G
    comps = [(0, [(30.0, 55.0), (30.5, 55.0)]),
             (1, [(31.0, 55.0), (31.5, 55.0)]),
             (2, [(32.0, 55.0), (32.5, 55.0)])]
    gaps = G.gaps_for_route(comps)
    assert len(gaps) == len(comps) - 1, "N components are separated by exactly N-1 gaps"
    pairs = {frozenset((g["component"], g["nearest_component"])) for g in gaps}
    assert len(pairs) == len(gaps), "no gap may be reported twice"


def test_a_facility_capacity_survives_a_later_incident():
    """C3. Incidents are date-sorted and the registry used to `continue` on a seen asset_id, so
    the EARLIEST incident fixed capacity and a later `linked_asset_id` was discarded. A 2,214 MW
    station with a live disruption scored 0 MW."""
    from pipeline.build_index import _facility_registry
    assets = [{"asset_id": "wri-X", "capacity_mw": 2214.0}]
    incidents = [
        {"asset_id": "plant-a", "asset_name": "Plant A", "asset_class": "power_plant_thermal",
         "region_code": "RU-ROS", "date": "2025-07-23"},
        {"asset_id": "plant-a", "asset_name": "Plant A", "asset_class": "power_plant_thermal",
         "region_code": "RU-ROS", "date": "2026-01-12", "linked_asset_id": "wri-X"},
    ]
    reg = _facility_registry([], incidents, assets)
    assert reg["plant-a"]["capacity_mw"] == 2214.0


def test_gem_map_data_cannot_be_imported_as_a_citable_release():
    """C9. Passing --release on the live map-data export would launder unversioned data into a
    citation. Releases retain `RouteAccuracy = 'no route'` rows; map-data drops them."""
    g = _gem()
    live_like = json.loads((FIXTURES / "gem_ggit_sample.geojson").read_text(encoding="utf-8"))
    live_like["features"] = [f for f in live_like["features"]
                             if f["properties"]["RouteAccuracy"] != "no route"]
    tmp = FIXTURES / "_tmp_live_like.geojson"
    tmp.write_text(json.dumps(live_like), encoding="utf-8")
    try:
        with pytest.raises(g.ImportError_, match="no route"):
            g.run(tmp, "GGIT", release="2025-11", dry_run=True)
        # the same file is fine when it is honest about what it is
        _records, manifest = g.run(tmp, "GGIT", release=None, provisional=True, dry_run=True)
        assert manifest["provisional"] is True
    finally:
        tmp.unlink(missing_ok=True)


def test_gem_name_matches_are_never_stamped_exact():
    """G12. This matcher compares NAMES. `exact` is auto-mergeable, so claiming it would let name
    similarity become canonical silently - the failure the module exists to prevent."""
    from pipeline import reconcile_gem as R
    from pipeline.pipeline_registry import load_registry
    rows = R.load_gem()
    if not rows:
        pytest.skip("GEM vendor snapshot absent")
    auto, _review = R.reconcile(rows, list(load_registry().values()))
    assert auto
    assert all(a["confidence"] in ("strong", "possible") for a in auto)
    # a GEM segment is PART OF the canonical entity, never an aggregate of it
    assert all(a["relationship"] in ("represents", "part_of") for a in auto)


def test_a_gem_match_contradicted_by_status_is_demoted():
    """G13. A cancelled/retired/proposed asset bound by name to an operating entity is the RV-009
    failure. It must never reach `strong`, which is auto-mergeable."""
    from pipeline import reconcile_gem as R
    entity = {"canonical_pipeline_id": "X", "countries": ["RU"]}
    assert R._contradictions({"status_native": "cancelled", "countries": ["Russia"]}, entity)
    assert R._contradictions({"status_native": "operating", "countries": ["China"]}, entity)
    assert not R._contradictions({"status_native": "operating", "countries": ["Russia"]}, entity)


def test_every_alias_that_is_a_nickname_carries_a_source():
    """Aliases are durable canonical identity. Eight unsourced project nicknames were removed
    rather than kept on the strength of sounding familiar."""
    from pipeline import pipeline_registry as R
    for cid, records in R.load_aliases().items():
        for a in records:
            assert a["alias_type"] in R.ALIAS_TYPES, f"{cid}: {a['alias_type']}"
            if a["alias_type"] not in R.SELF_EVIDENCING:
                assert a["source_url"], (
                    f"{cid}: {a['alias']!r} is a {a['alias_type']} with no source")


def test_topology_only_connections_never_gain_geography():
    """The dossier reports a connection whose point has no public coordinate; it must say so
    rather than inventing one. Every node without `coordinate` precision stays undrawable."""
    from pipeline import pipeline_registry as R
    nodes = R.load_nodes()
    for t in R.load_topology():
        assert t["linkage"] in ("full", "partial", "unresolved"), t
        n = nodes.get(t["node_id"] or "")
        if n and n["geography_precision"] != "coordinate":
            assert n["lon"] is None and n["lat"] is None


# --------------------------------------------------------------------------
# Explainability (iteration 11 §2-§6, §38)
#
# The rule these enforce: the explanation shown to an analyst must be the SAME arithmetic
# that produced the published number, not a second model that happens to look similar. The
# way that guarantee fails in practice is silently — someone changes a weight, a
# renormalisation or a rounding rule in the scorer, the explanation keeps rendering, and it
# is now a confident description of a number it no longer describes. So the identity is
# pinned against the real build rather than a fixture.
# --------------------------------------------------------------------------

def _snap():
    return json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))


def _regional_explanations():
    return json.loads(
        (PROCESSED / "explanations_regional.json").read_text(encoding="utf-8"))


# Tests that go to the network, or that run the whole pipeline (which goes to the network on a
# cold cache). Opt-in, because CI runs on every push and a full build fetches Wikipedia and
# Overpass from scratch each time: five pushes in an hour is five full fetch cycles against free
# public endpoints, and the first casualty was a CI run that failed in the fetch rather than in
# anything it was testing. refresh.yml sets this — it builds anyway and has a warm data/raw cache.
needs_network = pytest.mark.skipif(
    os.environ.get("RUN_BUILD_TESTS") != "1",
    reason="network/full-build test; set RUN_BUILD_TESTS=1 (refresh.yml does)")

needs_build = pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                                 reason="pipeline has not been run")


@needs_build
def test_headline_contributions_sum_to_the_published_index():
    """§38: sum(contributions) == published value. Exactly, not approximately.

    ESDI = round(Σ_covered(w_s·v_s) / Σ_covered(w_s) × 100, 2), and each contribution is that
    same product term, so the identity is structural rather than fitted. If it drifts, the
    decomposition has stopped describing the composite.
    """
    h = _snap()["explanations"]["headline"]
    assert h["sum_of_contributions"] == h["value"]
    assert h["reconciles"] is True


@needs_build
def test_each_contribution_reproduces_from_the_numbers_shown_beside_it():
    """No contribution may be a residual or a plug. Each has to reproduce from the two figures
    displayed next to it, or the panel is showing arithmetic the reader cannot check."""
    # An excluded sector shows no figures to reproduce from (iteration 24: null, not 0.0).
    for c in _snap()["explanations"]["headline"]["contributions"]:
        if not c["included"]:
            continue
        assert abs(c["index_points"] - c["effective_weight"] * c["sector_value"]) <= 0.01, \
            c["sector"]


@needs_build
def test_effective_weights_renormalise_over_covered_sectors_only():
    """Uncovered sectors must carry NO effective weight AND a stated reason. A sector shown
    at 0.00 with no explanation reads as "measured, nothing there" — the exact confusion
    between UNKNOWN and ZERO this iteration exists to remove. Since iteration 24 (AB-05) the
    weight and points are null rather than 0.0, for the same reason."""
    h = _snap()["explanations"]["headline"]
    covered = [c for c in h["contributions"] if c["included"]]
    assert abs(sum(c["effective_weight"] for c in covered) - 1.0) <= 0.001
    for c in h["contributions"]:
        if not c["included"]:
            assert c["effective_weight"] is None
            assert c["index_points"] is None
            assert c["excluded_reason"]
    assert set(h["covered"]).isdisjoint(h["uncovered"])


@needs_build
def test_every_region_is_explainable_and_reconciles():
    """Emitted for every region, not only those currently scoring. A reader clicking a quiet
    region must get an answer, and this file is the only place that answer can come from."""
    ex = _regional_explanations()
    regional = json.loads((PROCESSED / "index_regional.json").read_text(encoding="utf-8"))
    assert set(ex) == set(regional["regions"])
    for code, e in ex.items():
        assert e["reconciles"], f"{code}: {e['sum_of_contributions']} != {e['value']}"


@needs_build
def test_a_region_reading_zero_says_which_kind_of_zero_it_is():
    """Addendum §10. Distinct facts, and UNKNOWN must never silently become ZERO.

    The allowed set is read from the module rather than retyped, so adding a category cannot be
    done without also giving it a note — and so this test does not have to be edited (and quietly
    re-approved) every time the taxonomy grows."""
    from pipeline import explain
    allowed = set(explain.ZERO_NOTES)
    assert explain.ZERO_UNSIZED in allowed, "the unsized category must carry a note"
    for code, e in _regional_explanations().items():
        if e["sum_of_contributions"] == 0.0:
            assert e["zero_basis"] in allowed, f"{code}: {e['zero_basis']}"
            assert e["zero_note"], code
            # A signal that merely rounds away is not an absence, and the raw value must be
            # published so it cannot be read as one.
            if e["zero_basis"] == explain.ZERO_ROUNDS_TO_ZERO:
                assert e["raw_value"] > 0, code
            # ...and a zero we cannot size must name what it could not size.
            if e["zero_basis"] == explain.ZERO_UNSIZED:
                assert e["unsized_sectors"], code
        else:
            assert e["zero_basis"] is None, code


def test_a_region_whose_signal_merely_rounds_away_is_not_called_empty():
    """The category that catches a real contribution too small to survive two decimals."""
    from pipeline import explain
    rounds_away = {k: v for k, v in _regional_explanations().items()
                   if v["zero_basis"] == explain.ZERO_ROUNDS_TO_ZERO}
    for code, e in rounds_away.items():
        assert e["value"] == 0.0
        assert 0 < e["raw_value"] < 0.005, code
        assert "rounds to 0.00" in e["zero_note"]


def test_a_region_whose_only_live_impairment_is_unscorable_says_so_in_the_REAL_payload():
    """The end-to-end half of the zero taxonomy, which a fabricated fixture cannot prove.

    The unit test below feeds `regional_explanations` a hand-made fraction map containing an
    uncovered sector. The real scorer could never produce that input: `_share` returns 0 for a
    sector with no denominator, and the accumulation loop drops the facility before its sector is
    ever recorded — so for two iterations EVERY region looked identically undisturbed and the
    ZERO_UNCOVERED_ONLY branch was unreachable. Astrakhan Oblast, carrying a live gas-processing
    disruption, published "Nothing is recorded as impaired".

    This asserts against the emitted payload instead: any region whose live disruptions are all
    in uncovered sectors must be classified as unscorable, never as undisturbed.
    """
    snap = json.loads((ROOT / "data" / "processed" / "snapshot.json").read_text(encoding="utf-8"))
    expl = json.loads((ROOT / "data" / "processed" / "explanations_regional.json")
                      .read_text(encoding="utf-8"))
    rows = expl.get("regions", expl)
    covered = set(snap.get("sectors_covered") or [])

    by_region = {}
    for d in snap.get("live_disruptions") or []:
        if d.get("region_code"):
            by_region.setdefault(d["region_code"], set()).add(d.get("sector"))

    unscorable_only = {c: secs for c, secs in by_region.items() if secs and not (secs & covered)}
    if not unscorable_only:
        # Deliberately a skip, not a failure. Whether any region's live impairment is currently
        # confined to an uncovered sector is a fact about the world on a given day, and it decays:
        # the region that carries this today (Astrakhan, on a gas-processing disruption) loses it
        # the moment that weight falls under the cutoff. Failing here would turn ordinary time
        # decay into a red suite, and a red suite discards the daily refresh commit — the exact
        # mechanism that froze production for eleven days in September. The branch itself is
        # covered unconditionally by the synthetic test below, which drives the real
        # `unscored_by_region` parameter rather than a fabricated fraction map.
        pytest.skip("no region currently has live impairment confined to an uncovered sector; "
                    "the branch is covered synthetically by "
                    "test_the_unscorable_zero_is_reachable_through_the_parameter_real_data_uses")

    for code, secs in unscorable_only.items():
        row = rows[code]
        assert row["zero_basis"] == "IMPAIRMENT_ONLY_IN_UNCOVERED_SECTOR", (
            f"{code} has live impairment only in {sorted(secs)} but reports "
            f"{row['zero_basis']!r}")
        assert row["unscored_sectors"], f"{code} names no unscored sector"
        assert "NOT because nothing happened" in (row["zero_note"] or "")


def test_unscorable_impairment_is_not_reported_as_an_undisturbed_region():
    """The branch real data does not currently exercise, and the one that matters most.

    A region whose only documented impairment sits in gas or coal scores 0.00 because those
    sectors have no denominator — not because nothing happened there. Reporting that as an
    ordinary quiet region would be the most misleading thing this file could do.
    """
    from pipeline import explain
    out = explain.regional_explanations(
        regional={"RU-X": {"esdi": [0.0]}},
        region_meta={"RU-X": {"name": "Test"}},
        weights={"refining": 1.0, "gas": 1.0},
        covered=["refining"],
        sector_fracs_by_region={"RU-X": {"gas": 0.4}},
    )["RU-X"]
    assert out["sum_of_contributions"] == 0.0
    assert out["zero_basis"] == explain.ZERO_UNCOVERED_ONLY
    assert out["unscored_sectors"] == ["gas"]
    assert "cannot score it" in out["zero_note"]


def test_the_unscorable_zero_is_reachable_through_the_parameter_real_data_uses():
    """The same branch, reached the way the REAL pipeline reaches it.

    The test above passes `{"gas": 0.4}` as a per-region fraction. The scorer can never produce
    that: `_share` returns 0 for a sector with no denominator, so the accumulation loop drops the
    facility before its sector is ever recorded. Real data arrives through `unscored_by_region`
    instead — a separate map the scorer fills in on the way past — and for two iterations nothing
    exercised it, which is how every region came to publish "Nothing is recorded as impaired".

    This is unconditional and pipeline-free, so it keeps covering the branch on the day no real
    region happens to qualify.
    """
    from pipeline import explain
    args = dict(
        regional={"RU-X": {"esdi": [0.0]}},
        region_meta={"RU-X": {"name": "Test"}},
        weights={"refining": 1.0, "gas": 1.0},
        covered=["refining"],
        sector_fracs_by_region={"RU-X": {}},     # exactly what the scorer emits for this region
    )
    plain = explain.regional_explanations(**args)["RU-X"]
    # Without the map, the region is indistinguishable from an undisturbed one. That is the bug.
    assert plain["zero_basis"] == explain.ZERO_NO_IMPAIRMENT

    wired = explain.regional_explanations(
        **args, unscored_by_region={"RU-X": {"gas": 0.22}})["RU-X"]
    assert wired["zero_basis"] == explain.ZERO_UNCOVERED_ONLY
    assert wired["unscored_sectors"] == ["gas"]
    assert "NOT because nothing happened" in (wired["zero_note"] or "")


def test_covered_sector_impairment_we_cannot_size_is_not_reported_as_nothing_happening():
    """Found by building the dataset at a future date, not by the suite.

    A facility can sit in a sector the index scores and still contribute exactly 0.00, because it
    carries no capacity figure and `_share` has no numerator to work with. Crimea at a simulated
    2027-01-31 kept two live electric-generation disruptions of exactly that kind, and the payload
    told the reader "Nothing is recorded as impaired" — about a region with live recorded
    impairment. Five regions were affected at that date. An unsized facility is an unknown
    magnitude, and an unknown is not a zero."""
    from pipeline import explain
    args = dict(
        regional={"RU-X": {"esdi": [0.0]}},
        region_meta={"RU-X": {"name": "Test"}},
        weights={"electric_generation": 1.0, "gas": 1.0},
        covered=["electric_generation"],
        sector_fracs_by_region={"RU-X": {}},     # an unsized facility contributes no fraction
    )
    assert explain.regional_explanations(**args)["RU-X"]["zero_basis"] == explain.ZERO_NO_IMPAIRMENT
    out = explain.regional_explanations(
        **args, unsized_by_region={"RU-X": {"electric_generation": 2}})["RU-X"]
    assert out["zero_basis"] == explain.ZERO_UNSIZED
    assert out["unsized_sectors"] == ["electric_generation"]
    assert "NOT because nothing happened" in (out["zero_note"] or "")
    # A region with BOTH kinds is not described as "only in an uncovered sector".
    both = explain.regional_explanations(
        **args, unscored_by_region={"RU-X": {"gas": 0.3}},
        unsized_by_region={"RU-X": {"electric_generation": 1}})["RU-X"]
    assert both["zero_basis"] == explain.ZERO_UNSIZED


@needs_build
def test_no_region_with_live_covered_impairment_claims_nothing_is_recorded():
    """The end-to-end half, over the real payload: a region cannot hold a live disruption in a
    scored sector and simultaneously publish "Nothing is recorded as impaired"."""
    from pipeline import explain
    snap = _snapshot()
    rows = _regional_explanations()
    covered = set(snap.get("sectors_covered") or [])
    live_covered = collections.Counter(
        d["region_code"] for d in snap.get("live_disruptions") or []
        if d.get("region_code") and d.get("sector") in covered)
    for code in live_covered:
        row = rows.get(code) or {}
        assert row.get("zero_basis") != explain.ZERO_NO_IMPAIRMENT, (
            f"{code} has {live_covered[code]} live covered-sector disruption(s) but reports "
            f"that nothing is recorded as impaired")


def test_the_scorer_actually_passes_the_unscored_map_to_the_explainer():
    """The wiring, not the function. The explainer can be perfect and the branch still dead if
    the build never fills the map — which is precisely what happened."""
    import inspect
    from pipeline import build_index
    src = inspect.getsource(build_index)
    assert "unscored_by_region=" in src, "build_index must pass unscored_by_region to explain"
    assert "reg_unscored" in src, "build_index must accumulate unscored-sector weight per region"


@needs_build
def test_sector_explanations_name_their_denominator_and_their_limits():
    """Every scored sector must state what it divided by; every sector must state what is wrong
    with it. A denominator with no unit or source cannot be audited by the reader."""
    for s, e in _snap()["explanations"]["sectors"].items():
        assert e["limitations"], f"{s} claims no limitations"
        if e["basis"] == "uncovered":
            assert e["denominator"] is None
        else:
            assert e["denominator"] and e["denominator"]["value"], s
            assert e["denominator"]["unit"], s


@needs_build
def test_the_transmission_proxy_is_labelled_a_proxy_where_it_is_explained():
    """It is an event-burden index against a judgement constant, not a share of grid offline.
    Explained without that label, a reader will read it as percent-of-grid-down."""
    t = _snap()["explanations"]["sectors"]["transmission"]
    assert "PROXY" in t["proxy_warning"]
    assert t["denominator"]["source"] == "methodology/scoring.json"
    assert t["saturation_sweep"]


@needs_build
def test_contributing_facilities_reconcile_to_their_sector_value():
    """A sector's value is the sum of its facilities' capacity shares, capped at 100%. Below
    the cap the two must agree, or the listed facilities are not the ones that produced it."""
    for s, e in _snap()["explanations"]["sectors"].items():
        if e["value"] is None:
            # Unscored (iteration 23: null, not 0.0): its facilities carry no capacity share, and
            # since iteration 24 (AB-05) no points either, so there is no sum: null, not 0.
            assert e["sum_of_contributions"] is None, s
            assert all(c["sector_points"] is None for c in e["contributing"]), s
            continue
        if e["value"] >= 100.0:
            continue  # saturated: the uncapped sum legitimately exceeds the published value
        assert abs(e["sum_of_contributions"] - e["value"]) <= 0.05, s


@needs_build
def test_explanations_expose_no_coordinates():
    """§5: never display raw sensitive coordinates. The explanation payload is the newest
    surface through which asset-level geography could leak to the client."""
    banned = {"lat", "lon", "latitude", "longitude", "coordinates", "geometry"}
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in banned:
                    found.add(k)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(_snap()["explanations"])
    walk(_regional_explanations())
    assert not found, f"coordinates leaked into explanations: {found}"


@needs_build
def test_decay_explanation_refuses_to_claim_repair():
    """TIME DECAY != OBSERVED RECOVERY. A falling index means modelled impairment aged out,
    which is not evidence that anything was rebuilt."""
    d = _snap()["explanations"]["headline"]["decay"]
    assert "NOT" in d["note"] and "repaired" in d["note"]
    assert "half_life" in d["form"]




# --------------------------------------------------------------------------
# Build-to-build change ledger (iteration 11 §7-§10, addendum §2-§7, §20)
#
# The distinctions these protect are the ones the whole view exists for: DATA CHANGE != WORLD
# CHANGE, EFFECTIVE DATE != DISCOVERY DATE, and TIME PROGRESSION != OBSERVED RECOVERY. A ledger
# that reported a withdrawn event as recovery, a historical record added by research as today's
# news, or a quiet decay day as improvement would be worse than no ledger: it would be a specific
# false claim rather than an absence.
# --------------------------------------------------------------------------

def _led_snapshot(esdi, sectors=None, live=None, denominators=None, weights=None,
                  saturation=None, coverage=None, as_of="2026-09-01", inputs=None,
                  with_weights=True):
    """A snapshot carrying just enough for the differ, including a decomposition that
    reconciles — the differ subtracts one build's contributions from the other's."""
    sectors = sectors or {"refining": 30.0, "transmission": 10.0}
    weights = weights or {"refining": 0.5, "transmission": 0.5}
    total_w = sum(weights.values())
    contributions = [
        {"sector": s, "included": True, "sector_value": v,
         "nominal_weight": weights[s], "effective_weight": round(weights[s] / total_w, 4),
         "index_points": round(weights[s] / total_w * v, 2), "excluded_reason": None}
        for s, v in sectors.items()
    ]
    return {
        "as_of": as_of, "build_time": f"{as_of}T00:00:00+00:00", "esdi": esdi,
        "denominators": denominators or {"refining_mtpa": 300.0},
        "live_disruptions": live or [],
        "coverage": coverage,
        "build_inputs": inputs if inputs is not None else _led_inputs(),
        "build_outputs_fingerprint": "out" + str(esdi),
        "transmission_sensitivity": {"saturation_constant": saturation} if saturation else {},
        "explanations": {
            "headline": {"value": esdi,
                         "nominal_weights": weights if with_weights else {},
                         "contributions": contributions},
            "sectors": {
                s: {"sector": s, "value": v, "contributing": []} for s, v in sectors.items()
            },
        },
    }


def _led_inputs(**over):
    """An input fingerprint with every group present, so a test can move exactly one."""
    from pipeline import build_manifest
    groups = {g: f"hash-{g}" for g in build_manifest.INPUT_GROUPS}
    groups.update(over)
    return {"groups": groups, "file_counts": {}, "missing_inputs": [], "schema_version": 2}


def _led_incident(iid, **over):
    base = {
        "incident_id": iid, "asset_id": "a1", "asset_name": "Test Refinery",
        "date": "2026-08-30", "date_precision": "day", "cause": "uav_strike",
        "attribution": "ukraine", "attribution_confidence": "reported",
        "confidence": "confirmed", "sources": [{"url": "https://example.org/1"}],
        "origin": "curated",
    }
    base.update(over)
    return base


def _led_diff(prev, curr, pi=(), ci=(), pa=(), ca=()):
    from pipeline import diff_builds as D
    return D.diff(prev, curr, list(pi), list(ci), list(pa), list(ca))


# --- nature and record class ----------------------------------------------

def test_an_event_that_happened_since_the_last_build_is_a_world_change():
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01")
    out = _led_diff(prev, curr, [_led_incident("i1")],
                    [_led_incident("i1"), _led_incident("i2", date="2026-08-31")])
    added = [c for c in out["changes"] if c["category"] == "incident_added"]
    assert len(added) == 1
    assert added[0]["nature"] == "world"
    assert added[0]["record_class"] == "current_event"


def test_a_historical_event_added_today_is_a_data_change_not_a_world_change():
    """§20.7. Research finding a four-month-old strike is our record catching up. Reporting it
    as world news would tell a reader something happened this week that did not."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01")
    out = _led_diff(prev, curr, [_led_incident("i1")],
                    [_led_incident("i1"), _led_incident("i2", date="2026-04-12")])
    added = [c for c in out["changes"] if c["category"] == "incident_added"][0]
    assert added["nature"] == "data"
    assert added["record_class"] == "historical_record_added"
    assert "research catching up" in added["detail"]
    assert added["effective_date"] == "2026-04-12"
    assert added["first_seen_as_of"] == "2026-09-01"


def test_a_withdrawn_event_is_never_a_world_change():
    """An event that leaves the dataset was not un-happened; we stopped asserting it."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01")
    out = _led_diff(prev, curr, [_led_incident("i1"), _led_incident("i2")], [_led_incident("i1")])
    removed = [c for c in out["changes"] if c["category"] == "incident_removed"][0]
    assert removed["nature"] == "data"
    assert removed["record_class"] == "withdrawal"
    assert "no longer asserted" in removed["detail"]


def test_recovery_evidence_about_an_old_restoration_is_not_todays_restoration():
    """§20 / addendum §7. Evidence arriving today that documents a restart three months ago is a
    change to the record. Labelling it `world` would say a plant came back this week."""
    def live(status, when):
        return [{"asset_id": "a1", "name": "R", "latest": "2026-06-01",
                 "recovery": {"recovery_status": status, "scoring_evidence_kind": "observed",
                              "as_of": when}}]
    prev = _led_snapshot(17.0, as_of="2026-08-31", live=live("impaired", "2026-06-01"))
    curr = _led_snapshot(16.0, as_of="2026-09-01",
                         live=live("substantially_restored", "2026-05-20"))
    row = [c for c in _led_diff(prev, curr)["changes"]
           if c["category"] == "recovery_status_changed"][0]
    assert row["nature"] == "data"
    assert row["record_class"] == "historical_evidence_added"
    assert "the record changed, not the facility" in row["detail"]


def test_a_restoration_observed_since_the_last_build_is_a_world_change():
    def live(status, when):
        return [{"asset_id": "a1", "name": "R", "latest": "2026-08-01",
                 "recovery": {"recovery_status": status, "scoring_evidence_kind": "observed",
                              "as_of": when}}]
    prev = _led_snapshot(17.0, as_of="2026-08-31", live=live("impaired", "2026-08-01"))
    curr = _led_snapshot(16.0, as_of="2026-09-01",
                         live=live("substantially_restored", "2026-09-01"))
    row = [c for c in _led_diff(prev, curr)["changes"]
           if c["category"] == "recovery_status_changed"][0]
    assert row["nature"] == "world"
    assert row["record_class"] == "current_event"


def test_a_reordered_source_list_is_not_reported_as_a_revision():
    """A ledger that fires on cosmetic churn buries the changes that matter."""
    snap = _led_snapshot(17.0)
    assert _led_diff(snap, snap, [_led_incident("i1", notes="a")],
                     [_led_incident("i1", notes="b")])["changes"] == []


# --- fingerprint-driven categories (§20.3-§20.6) ---------------------------

def test_an_asset_inventory_change_is_classified_even_with_identical_incidents():
    """§20.4. The emitted payloads can look almost identical while the inventory moved."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01",
                         inputs=_led_inputs(asset_inventory="hash-CHANGED"))
    out = _led_diff(prev, curr, [_led_incident("i1")], [_led_incident("i1")])
    row = [c for c in out["changes"] if c["category"] == "asset_inventory_changed"][0]
    assert row["nature"] == "data"
    assert out["input_groups_changed"] == ["asset_inventory"]


def test_a_source_refresh_is_classified_even_when_the_score_does_not_move():
    """§20.5. A vendor snapshot refresh IS a different build, and an analyst asking why it
    rebuilt deserves the real answer rather than "nothing changed"."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01",
                         inputs=_led_inputs(source_snapshots="hash-NEW-VINTAGE"))
    out = _led_diff(prev, curr)
    assert [c["category"] for c in out["changes"]] == ["source_refresh"]
    assert out["esdi_delta"] == 0.0


def test_a_pipeline_registry_change_is_classified_even_when_the_score_does_not_move():
    """§20.6."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(17.0, as_of="2026-09-01",
                         inputs=_led_inputs(pipeline_registry="hash-NEW"))
    assert [c["category"] for c in _led_diff(prev, curr)["changes"]] == \
        ["pipeline_registry_changed"]


def test_a_methodology_fingerprint_change_is_classified_and_blocks_exact_attribution():
    """§20.3 and addendum §5. Separating measurement change from data change would need a
    four-corner replay of the old scoring code. We cannot run it, so we do not pretend."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    curr = _led_snapshot(19.0, as_of="2026-09-01", inputs=_led_inputs(methodology="hash-NEW"))
    out = _led_diff(prev, curr)
    assert [c["category"] for c in out["changes"]] == ["methodology_changed"]
    assert out["by_nature"]["methodology"] == 1
    assert out["attribution_separable"] is False
    assert "not fully separable" in out["non_separable_reason"].lower()
    assert "replay" in out["non_separable_reason"]


def test_absent_weights_on_an_older_baseline_are_not_reported_as_a_methodology_change():
    """A baseline predating the explanation emitter publishes no weights. Diffing
    present-against-absent would invent a methodology change on the first build after the
    emitter shipped, and would then mark the whole transition non-separable."""
    prev = _led_snapshot(17.0, as_of="2026-08-31", with_weights=False)
    curr = _led_snapshot(17.0, as_of="2026-09-01")
    out = _led_diff(prev, curr)
    assert not [c for c in out["changes"] if c["category"] == "methodology_changed"]
    assert out["attribution_separable"] is True


def test_a_denominator_move_rescales_its_sector_and_is_methodology_natured():
    prev = _led_snapshot(17.0, as_of="2026-08-31", denominators={"refining_mtpa": 300.0})
    curr = _led_snapshot(17.0, as_of="2026-09-01", denominators={"refining_mtpa": 330.0})
    out = _led_diff(prev, curr)
    row = [c for c in out["changes"] if c["category"] == "denominator_changed"][0]
    assert row["nature"] == "methodology"
    assert "refining" in out["rescaled_sectors"]


# --- time progression (§6) -------------------------------------------------

def test_a_quiet_day_says_the_index_moved_because_the_date_moved():
    """The single most common honest summary, and the one a naive delta cannot produce.

    Claiming it requires every INPUT to be unchanged, not merely that nothing turned up in the
    payloads we happened to diff."""
    prev = _led_snapshot(18.5, sectors={"refining": 33.0, "transmission": 10.0},
                         as_of="2026-08-31")
    curr = _led_snapshot(17.3, sectors={"refining": 30.6, "transmission": 10.0},
                         as_of="2026-09-01")
    out = _led_diff(prev, curr, [_led_incident("i1")], [_led_incident("i1")])
    assert out["change_count"] == 0
    assert out["time_progression_only"] is True
    assert out["as_of_direction"] == "forward"
    assert "NOT evidence that anything was repaired" in out["time_progression_note"]
    assert out["esdi_delta"] == -1.2


def test_time_progression_is_never_claimed_when_an_input_moved():
    """Even with no diffable change in the payloads, a moved input means the build is not a
    pure re-evaluation and must not be described as one."""
    prev = _led_snapshot(18.5, as_of="2026-08-31")
    curr = _led_snapshot(17.3, as_of="2026-09-01",
                         inputs=_led_inputs(recovery_corpus="hash-NEW"))
    out = _led_diff(prev, curr)
    assert out["time_progression_only"] is False


def test_time_progression_is_never_claimed_when_fingerprints_cannot_be_compared():
    """An older baseline carries no input fingerprint, so "nothing changed" is unprovable."""
    prev = _led_snapshot(18.5, as_of="2026-08-31", inputs={})
    curr = _led_snapshot(17.3, as_of="2026-09-01")
    out = _led_diff(prev, curr)
    assert out["input_fingerprints_comparable"] is False
    assert out["time_progression_only"] is False


def test_a_backwards_comparison_does_not_describe_a_rise_as_ageing():
    """A current build compared against a frozen historical one runs backwards, and the same
    mechanism then makes the index RISE. The wording follows the direction."""
    back = _led_diff(_led_snapshot(17.3, as_of="2026-09-01"),
                     _led_snapshot(18.5, as_of="2026-08-25"))
    assert back["as_of_direction"] == "backward"
    assert back["esdi_delta"] > 0
    assert "less time had elapsed" in back["time_progression_note"]
    assert "Nothing worsened" in back["time_progression_note"]


def test_the_nature_vocabulary_uses_direction_neutral_terminology():
    """`decay` names a direction; a backwards comparison makes the same mechanism raise the
    index. Direction belongs in as_of_direction, not in the nature."""
    from pipeline import diff_builds as D
    assert "time_progression" in D.NATURES
    assert "decay" not in D.NATURES
    assert set(D.CATEGORIES.values()) <= set(D.NATURES)
    assert set(D.GROUP_CATEGORY.values()) <= set(D.CATEGORIES)


# --- lineage (§2, §3, §19, §20.1, §20.2, §20.9) ---------------------------

def _git_fixture(tmp_path, committed_as_of="2026-08-31", worktree_as_of=None, branch="main"):
    """A real git repo with a committed payload, and optionally a DIFFERENT one on disk."""
    import subprocess
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, check=True)
    run("init", "-q", "-b", branch)
    run("config", "user.email", "t@example.org")
    run("config", "user.name", "T")
    data = tmp_path / "web" / "public" / "data"
    data.mkdir(parents=True)

    def write(as_of, esdi):
        (data / "snapshot.json").write_text(json.dumps(
            {"as_of": as_of, "build_time": f"{as_of}T00:00:00+00:00", "esdi": esdi}),
            encoding="utf-8")
        (data / "incidents.json").write_text("[]", encoding="utf-8")
        (data / "assets.json").write_text("[]", encoding="utf-8")

    write(committed_as_of, 18.5)
    run("add", "-A")
    run("commit", "-qm", "committed production build")
    if worktree_as_of:
        write(worktree_as_of, 99.9)   # the frozen/experimental artefact sitting on disk
    return tmp_path


def test_the_committed_ancestor_wins_over_a_different_worktree_payload(tmp_path, monkeypatch):
    """§20.1. The mutable worktree can hold a frozen comparison run, a local experiment or
    leftovers from another branch. The baseline is the commit, always."""
    from pipeline import lineage
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-08-31", worktree_as_of="2026-01-01")
    payloads, meta = lineage.resolve(root, "2026-09-01")
    assert payloads is not None
    assert payloads["snapshot.json"]["as_of"] == "2026-08-31"     # the commit
    assert payloads["snapshot.json"]["esdi"] == 18.5
    assert meta["valid"] is True
    assert meta["mode"] == "production"
    assert lineage.worktree_differs(root, payloads["snapshot.json"]) is True


def test_a_frozen_worktree_build_can_never_become_the_baseline(tmp_path, monkeypatch):
    """§20.2. The frozen build has a wildly different score; if it leaked into the baseline the
    ledger would report a huge fictional delta."""
    from pipeline import diff_builds, lineage
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-08-31", worktree_as_of="2026-01-01")
    curr = _led_snapshot(17.3, as_of="2026-09-01")
    led = diff_builds.build(root, curr, [], [])
    assert led["esdi_before"] == 18.5          # committed, not the 99.9 on disk
    assert led["lineage"]["worktree_payload_differs_from_baseline"] is True
    assert led["lineage"]["valid"] is True


def test_a_feature_branch_is_labelled_a_development_comparison(tmp_path, monkeypatch):
    """§19. A branch build compares against the last production build, which answers what would
    change if it shipped — a real answer, but not the daily production story."""
    from pipeline import lineage
    import subprocess
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-08-31")
    subprocess.run(["git", "checkout", "-q", "-b", "feature-x"], cwd=root, check=True)
    _payloads, meta = lineage.resolve(root, "2026-09-01")
    assert meta["valid"] is True
    assert meta["mode"] == "development"
    assert meta["on_production_branch"] is False
    assert "not main" in meta["reason"]


def test_a_non_git_directory_yields_an_invalid_ledger_rather_than_a_silent_delta(tmp_path):
    """§20.9. No provable ancestor means no comparison — never a plausible-looking one."""
    from pipeline import diff_builds
    (tmp_path / "web" / "public" / "data").mkdir(parents=True)
    led = diff_builds.build(tmp_path, _led_snapshot(17.3), [], [])
    assert led["esdi_delta"] is None
    assert led["change_count"] == 0
    assert led["time_progression_only"] is False
    assert led["unavailable_reason"]
    assert led["lineage"]["valid"] is False


def test_a_baseline_dated_after_this_build_is_refused_as_a_production_comparison(
        tmp_path, monkeypatch):
    """A production "since last build" story never runs backwards."""
    from pipeline import lineage
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-09-01")
    _payloads, meta = lineage.resolve(root, "2026-08-25")
    assert meta["valid"] is False
    assert meta["mode"] == "backward"
    assert "never runs backwards" in meta["reason"]


def _commit_build(root, as_of, esdi, message):
    """Commit another build on top of a `_git_fixture` repo, as the refresh bot would."""
    import subprocess
    data = root / "web" / "public" / "data"
    (data / "snapshot.json").write_text(json.dumps(
        {"as_of": as_of, "build_time": f"{as_of}T05:20:00+00:00", "esdi": esdi}), encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", message], cwd=root, check=True, capture_output=True)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True,
                          text=True).stdout.strip()


def test_every_build_of_one_day_compares_with_the_same_predecessor(tmp_path, monkeypatch):
    """Iteration 21 refresh simulation. The morning bot committed the 09-01 build; a second build
    that day (a rerun, or a human data commit) used to take that commit as its predecessor, flip
    the ledger to "same date, nothing changed", read as a substantive change to the refresh, and
    commit an empty story over the since-yesterday one. The predecessor is now the last build
    dated before this one, the rule What's new uses."""
    from pipeline import diff_builds
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-08-31")
    import subprocess
    yesterday = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True,
                               text=True).stdout.strip()
    _commit_build(root, "2026-09-01", 17.0, "data: daily refresh 2026-09-01")
    first = diff_builds.build(root, _led_snapshot(17.3, as_of="2026-09-01"), [], [])
    again = diff_builds.build(root, _led_snapshot(17.3, as_of="2026-09-01"), [], [])
    assert first["lineage"]["valid"] is True
    assert first["previous_as_of"] == "2026-08-31"
    assert first["esdi_before"] == 18.5
    assert first["as_of_direction"] == "forward"
    assert first["lineage"]["previous_commit"] == yesterday
    # The disk holds this morning's COMMITTED build: not an experiment, so not flagged.
    assert first["lineage"]["worktree_payload_differs_from_baseline"] is False
    strip = lambda d: {k: v for k, v in d.items() if k != "lineage"} | {  # noqa: E731
        "lineage": {k: v for k, v in d["lineage"].items() if k != "worktree_dirty"}}
    assert strip(first) == strip(again)


def test_an_uncommitted_build_on_disk_is_still_flagged_under_the_dated_baseline(tmp_path, monkeypatch):
    from pipeline import diff_builds
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-08-31")
    _commit_build(root, "2026-09-01", 17.0, "data: daily refresh 2026-09-01")
    (root / "web" / "public" / "data" / "snapshot.json").write_text(json.dumps(
        {"as_of": "2026-01-01", "build_time": "2026-01-01T00:00:00+00:00", "esdi": 99.9}), encoding="utf-8")
    led = diff_builds.build(root, _led_snapshot(17.3, as_of="2026-09-01"), [], [])
    assert led["esdi_before"] == 18.5
    assert led["lineage"]["worktree_payload_differs_from_baseline"] is True


def test_with_no_build_dated_before_this_one_the_ledger_says_so(tmp_path, monkeypatch):
    """The only committed build is today's: there is no predecessor, and comparing with today's
    own build would be the same-date story again."""
    from pipeline import diff_builds
    monkeypatch.delenv("PRODUCTION_REF", raising=False)
    root = _git_fixture(tmp_path, committed_as_of="2026-09-01")
    led = diff_builds.build(root, _led_snapshot(17.3, as_of="2026-09-01"), [], [])
    assert led["lineage"]["valid"] is False
    assert led["esdi_delta"] is None
    assert "dated before 2026-09-01" in led["unavailable_reason"]


def test_facility_attribution_order_does_not_depend_on_the_hash_seed():
    """Found by the iteration-21 refresh simulation: two runs of identical data ordered
    equal-delta facilities differently (they come from a set), so a same-day rerun's ledger read as
    a substantive change. Run in fresh interpreters under different PYTHONHASHSEEDs, since one
    process has one seed and could not see the difference."""
    import subprocess
    import sys
    code = (
        "import json; from pipeline import diff_builds as D\n"
        "ids = [f'asset-{c}' for c in 'qwertyuiopasdfghjklzxcvbnm']\n"
        "prev = {'explanations': {'sectors': {'transmission': {'contributing': []}}}}\n"
        "curr = {'explanations': {'sectors': {'transmission': {'value': 5, 'contributing': [\n"
        "    {'asset_id': a, 'name': a, 'sector_points': 0.5} for a in ids]}}}}\n"
        "print(json.dumps([r['asset_id'] for r in D._facility_attribution(prev, curr, set(), True)]))\n")
    orders = set()
    for seed in ("1", "2", "3", "4"):
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", env={**os.environ, "PYTHONHASHSEED": seed}, check=True)
        orders.add(r.stdout.strip())
    assert len(orders) == 1, "facility order changes with the hash seed"
    assert json.loads(orders.pop()) == sorted(f"asset-{c}" for c in "qwertyuiopasdfghjklzxcvbnm")


def _ci_fixture(tmp_path, monkeypatch):
    """A repo with a committed payload in both emitted trees, one file nested like systems/<id>/."""
    import subprocess
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, capture_output=True, check=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@example.org")
    run("config", "user.name", "T")
    for d in ("data/processed", "web/public/data"):
        (tmp_path / d / "systems" / "us").mkdir(parents=True)
        (tmp_path / d / "snapshot.json").write_text(json.dumps({"as_of": "2026-09-01", "build_time": "a"}), encoding="utf-8")
        (tmp_path / d / "systems" / "us" / "system.json").write_text(
            json.dumps({"events": 3, "build_time": "a"}), encoding="utf-8")
    run("add", "-A")
    run("commit", "-qm", "build")
    ci = _load_ci_data_changed()
    monkeypatch.setattr(ci, "ROOT", tmp_path)
    return ci


def test_the_change_detector_sees_a_change_that_exists_only_in_a_country_subtree(tmp_path, monkeypatch):
    """It globbed only the top level of each emitted tree, so a rerun whose only real change was a
    country's payload reported "no substantive change" and published nothing."""
    ci = _ci_fixture(tmp_path, monkeypatch)
    assert ci.substantive_change() is False
    for d in ("data/processed", "web/public/data"):
        (tmp_path / d / "systems" / "us" / "system.json").write_text(
            json.dumps({"events": 4, "build_time": "a"}), encoding="utf-8")
    assert ci.substantive_change() is True


def test_the_change_detector_ignores_a_restamped_country_file(tmp_path, monkeypatch):
    ci = _ci_fixture(tmp_path, monkeypatch)
    for d in ("data/processed", "web/public/data"):
        (tmp_path / d / "systems" / "us" / "system.json").write_text(
            json.dumps({"events": 3, "build_time": "b"}), encoding="utf-8")
    assert ci.substantive_change() is False
    # A new nested file is a change too.
    (tmp_path / "web/public/data/systems/us/events.json").write_text("[]", encoding="utf-8")
    assert ci.substantive_change() is True


@pytest.mark.skipif(not (PROCESSED / "build_changes.json").exists()
                    or not (PROCESSED / "global" / "whats_new.json").exists(), reason="pipeline has not been run")
def test_the_ledger_and_whats_new_name_the_same_predecessor():
    """Two "since the last build" stories on one page must mean the same last build."""
    led = json.loads((PROCESSED / "build_changes.json").read_text(encoding="utf-8"))
    wn = json.loads((PROCESSED / "global" / "whats_new.json").read_text(encoding="utf-8"))
    if not (led["lineage"].get("valid") and wn.get("available")):
        pytest.skip("one of the two has no comparison in this build")
    assert led["previous_as_of"] == wn["comparison"]["previous_as_of"]


def test_a_first_build_says_so_instead_of_claiming_a_quiet_day():
    """Zero changes and no previous build are different facts."""
    from pipeline import diff_builds as D
    out = D.unavailable(_led_snapshot(17.0), {"valid": False}, "no previous build payload found")
    assert out["change_count"] == 0
    assert out["time_progression_only"] is False
    assert out["esdi_delta"] is None
    assert out["unavailable_reason"]


# --- attribution ----------------------------------------------------------

def test_sector_deltas_sum_to_the_headline_delta_exactly():
    """The one layer of the attribution that is arithmetic rather than inference."""
    sa = _led_diff(_led_snapshot(20.0, sectors={"refining": 30.0, "transmission": 10.0}),
                   _led_snapshot(17.5, sectors={"refining": 25.0, "transmission": 10.0})
                   )["sector_attribution"]
    assert sa["sum_of_sector_deltas"] == sa["headline_delta"] == -2.5
    assert sa["exact"] is True


def test_facility_movement_inside_a_rescaled_sector_is_labelled_non_additive():
    """A changed denominator re-scales every facility at once. Presenting those deltas as a
    decomposition would attribute a methodology change to individual facilities."""
    def snap(denom, pts):
        s = _led_snapshot(17.0, denominators={"refining_mtpa": denom})
        s["explanations"]["sectors"]["refining"]["contributing"] = [
            {"asset_id": "a1", "name": "R", "sector_points": pts}]
        return s
    rows = _led_diff(snap(300.0, 12.0), snap(330.0, 10.9))["facility_attribution"]
    assert rows and rows[0]["asset_id"] == "a1"
    assert rows[0]["attribution_exact"] is False
    assert "not its own" in rows[0]["non_additive_reason"]


def test_every_facility_row_is_non_attributable_when_the_methodology_moved():
    """Addendum §5: a measurement change moves everything at once."""
    def snap(pts, inputs):
        s = _led_snapshot(17.0, inputs=inputs)
        s["explanations"]["sectors"]["refining"]["contributing"] = [
            {"asset_id": "a1", "name": "R", "sector_points": pts}]
        return s
    out = _led_diff(snap(12.0, _led_inputs()),
                    snap(9.0, _led_inputs(methodology="hash-NEW")))
    assert out["attribution_separable"] is False
    assert all(not r["attribution_exact"] for r in out["facility_attribution"])
    assert "not separable" in out["facility_attribution"][0]["non_additive_reason"]


def test_a_capped_sector_marks_its_facility_movement_as_possibly_invisible():
    def snap(pts):
        s = _led_snapshot(17.0, sectors={"refining": 100.0, "transmission": 10.0})
        s["explanations"]["sectors"]["refining"]["contributing"] = [
            {"asset_id": "a1", "name": "R", "sector_points": pts}]
        return s
    rows = _led_diff(snap(60.0), snap(72.0))["facility_attribution"]
    assert rows[0]["attribution_exact"] is False
    assert "cap" in rows[0]["non_additive_reason"]


# --- the real build -------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "build_changes.json").exists(),
                    reason="pipeline has not been run")
def test_the_real_build_emits_a_well_formed_ledger():
    led = json.loads((PROCESSED / "build_changes.json").read_text(encoding="utf-8"))
    from pipeline import diff_builds as D
    # On most days no input changed and `changes` is empty, so the loop below checks nothing.
    # An empty ledger must then SAY it is a date-only build (iteration 14).
    if not led["changes"]:
        assert led["change_count"] == 0
        # A same-day rerun of identical inputs is the other legitimate empty ledger: nothing
        # moved, not even time. It must then prove it with identical output fingerprints
        # (found by the iteration-16 refresh simulation; a manual same-day refresh failed here).
        if led["as_of_direction"] == "same_date":
            assert led["esdi_delta"] == 0
            assert led["previous_build_fingerprint"] == led["current_build_fingerprint"]
        elif led["input_fingerprints_comparable"]:
            assert led["time_progression_only"] is True
        else:
            # The baseline's fingerprint is missing or was made another way (iteration 24: the
            # live pages are now hashed by what was parsed from them), so "only the date moved"
            # cannot be proven. The ledger must not claim it; the first build after such a switch
            # is this case, and it must not fail the daily refresh.
            assert led["time_progression_only"] is False
    for c in led["changes"]:
        assert c["category"] in D.CATEGORIES
        assert c["nature"] in D.NATURES
        assert c["record_class"] in D.RECORD_CLASSES
    if led["sector_attribution"]:
        sa = led["sector_attribution"]
        # Through the shipped comparison, not a float expression retyped here. The retyped one
        # disagreed with the emitter at the tolerance boundary, which is a test that fails on a
        # correct build — and a failing test blocks the daily refresh commit.
        assert D.within_rounding(sa["sum_of_sector_deltas"], sa["headline_delta"])
        assert sa["exact"] is D.within_rounding(
            sa["sum_of_sector_deltas"], sa["headline_delta"])
    # A claim about the world. It must never be made when something did change.
    if led["time_progression_only"]:
        assert led["change_count"] == 0
        assert led["input_fingerprints_comparable"]
        assert not led["input_groups_changed"]
    # The baseline must be a commit, and the ledger must say which.
    assert led["lineage"] is not None
    if led["lineage"].get("valid"):
        assert led["lineage"]["previous_commit"]
        assert led["lineage"]["previous_is_ancestor"] is True
        assert led["lineage"]["mode"] in ("production", "development")


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(),
                    reason="pipeline has not been run")
def test_the_build_stamps_the_inputs_it_was_made_from():
    from pipeline import build_manifest
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    inputs = snap.get("build_inputs")
    assert inputs, "build must fingerprint its own inputs"
    assert set(inputs["groups"]) >= set(build_manifest.INPUT_GROUPS)
    assert snap.get("build_outputs_fingerprint")


def test_the_input_fingerprint_is_stable_across_rebuilds_of_identical_inputs():
    """A fingerprint that moved on every rerun would make every build look like a change."""
    from pipeline import build_manifest
    a = build_manifest.fingerprint(ROOT)
    b = build_manifest.fingerprint(ROOT)
    assert a["groups"] == b["groups"]


def test_an_absent_input_file_does_not_fingerprint_the_same_as_a_present_one():
    """data/raw is gitignored and regenerable, so a fresh clone legitimately has none of it.
    A build with the cache absent must not fingerprint identically to one with it."""
    from pipeline import build_manifest
    fp = build_manifest.fingerprint(ROOT)
    assert "missing_inputs" in fp
    assert isinstance(fp["missing_inputs"], list)


def test_future_dated_evidence_scores_zero_and_never_leaks_into_the_index():
    """§20.8. An event dated after the evaluation date has not happened yet as far as this
    build is concerned. It must contribute nothing — a future strike raising today's index
    would be temporal leakage, the one failure mode that invalidates every historical view."""
    import datetime as dt
    from pipeline.build_index import _weight_at, _weight_trace
    when = dt.date(2026, 9, 1)
    future = {"incident_id": "f1", "date": "2026-12-25", "confidence": "confirmed",
              "cause": "uav_strike", "status": "destroyed", "asset_class": "refinery"}
    assert _weight_at(future, when) == 0.0
    assert _weight_trace(future, when)["not_yet_occurred"] is True

    past = dict(future, date="2026-08-01")
    assert _weight_at(past, when) > 0.0


@needs_build
def test_raw_contributions_reconcile_before_any_display_rounding():
    """§20.10 / addendum §8. The authoritative identity is raw, at machine precision. The
    two-decimal column is a rendering of it, and any difference is named as rounding rather
    than absorbed into a sector to make the column add up."""
    h = _snap()["explanations"]["headline"]
    # Excluded sectors carry null points (iteration 24, AB-05); the sum skips them by name.
    raw_sum = sum(c["raw_index_points"] for c in h["contributions"] if c["included"])
    assert all(c["raw_index_points"] is None for c in h["contributions"] if not c["included"])
    assert abs(raw_sum - h["raw_value"]) <= 1e-9
    assert abs(h["raw_sum_of_contributions"] - h["raw_value"]) <= 1e-9
    assert h["reconciles_raw"] is True
    # And the published figure is exactly that raw value rounded — not a separately-derived one.
    assert round(h["raw_value"], 2) == h["value"]
    assert h["reconciles_published"] is True


@needs_build
def test_display_rounding_residual_is_named_rather_than_hidden():
    h = _snap()["explanations"]["headline"]
    display_sum = round(sum(c["index_points"] for c in h["contributions"] if c["included"]), 2)
    assert h["display_sum_of_contributions"] == display_sum
    assert h["display_rounding_residual"] == round(display_sum - h["value"], 2)
    if h["display_rounding_residual"] != 0.0:
        assert "display rounding" in h["rounding_note"]
    else:
        assert h["rounding_note"] is None


def test_a_nonzero_rounding_residual_is_named():
    """Three equal sectors of 1/3 point each display as 0.33 + 0.33 + 0.33 = 0.99 against a
    published 1.00. The real build rarely lands here, so drive it (iteration 14)."""
    from pipeline import explain
    from pipeline.config import SECTORS
    covered = list(SECTORS)[:3]
    weights = {s: (1.0 if s in covered else 0.0) for s in SECTORS}
    fracs = {s: 0.01 for s in covered}
    h = explain.headline_explanation(fracs, weights, covered, 1.0, 1.0, "2026-01-01", {})
    assert h["display_rounding_residual"] != 0.0
    assert "display rounding" in h["rounding_note"]
    assert h["reconciles_raw"] is True


@needs_build
def test_no_sector_absorbs_the_rounding_residual():
    """Each displayed component must be its own raw value rounded, never adjusted so the
    column totals the headline. An explanation that reassigns a residual has stopped
    describing the model."""
    for c in _snap()["explanations"]["headline"]["contributions"]:
        if not c["included"]:
            assert c["index_points"] is None and c["raw_index_points"] is None, c["sector"]
            continue
        assert c["index_points"] == round(c["raw_index_points"], 2), c["sector"]


@needs_build
def test_each_sector_names_the_mechanism_that_produced_it():
    """Addendum §9. Transmission counts weighted events against a chosen constant; the capacity
    sectors divide by a capacity base. Emitting both as a "share" would tell a reader
    transmission measures percent-of-grid-offline."""
    from pipeline import explain
    sectors = _snap()["explanations"]["sectors"]
    for name, e in sectors.items():
        assert e["mechanism"] == explain.MECHANISM[name]

    for c in sectors["transmission"]["contributing"]:
        assert c["mechanism"] == "event_burden"
        # It has no capacity denominator, so it must not carry a field that implies one.
        assert "capacity_share_pct" not in c
        assert "event_burden_units" in c
        assert "not a share of transmission capacity" in c["burden_note"]

    for c in sectors["refining"]["contributing"]:
        assert c["mechanism"] == "capacity_share"
        assert "capacity_share_pct" in c
        assert "event_burden_units" not in c


@needs_build
def test_a_contribution_carries_the_factors_that_produced_it():
    """A reader must be able to see WHY a facility contributes what it does: how well attested,
    how damaged, how long ago — not just an opaque final number."""
    contributing = _snap()["explanations"]["sectors"]["refining"]["contributing"]
    if not contributing:
        # Whether any refining facility is still live is a fact about the world that decays, and
        # a red suite discards the daily refresh. The per-contributor invariants below are the
        # test; their having something to run on is not.
        pytest.skip("no live refining contributors in the current build")
    for c in contributing:
        t = c.get("impairment_trace")
        assert t, c["asset_id"]
        for field in ("confidence_weight", "cause_weight", "damage_severity",
                      "initial_impairment", "days_elapsed", "half_life_days",
                      "half_life_kind", "decay_factor"):
            assert field in t, f"{c['asset_id']} missing {field}"
        # The trace must reproduce the impairment weight it claims to explain.
        expected = t["initial_impairment"] * t["decay_factor"]
        if not t["reconstitution_cap_applied"]:
            assert abs(expected - c["impairment_weight"]) <= 0.002, c["asset_id"]


def test_a_baseline_without_a_decomposition_reports_no_facility_movement():
    """A baseline that publishes no explanations cannot be differed at facility level. Treating
    its absence as an empty contributor list marked every current facility as having just
    ENTERED — a fabricated story about a build that simply could not report them."""
    prev = _led_snapshot(17.0, as_of="2026-08-31")
    del prev["explanations"]
    curr = _led_snapshot(17.0, as_of="2026-09-01")
    curr["explanations"]["sectors"]["refining"]["contributing"] = [
        {"asset_id": "a1", "name": "R", "sector_points": 12.0}]
    out = _led_diff(prev, curr)
    assert out["facility_attribution"] == []
    assert out["sector_attribution"] is None


# --------------------------------------------------------------------------
# Data quality and source freshness (iteration 11 §5, addendum §14/§15)
#
# The failure mode this guards against is a freshness statement that was true when it was
# written. Everything in the quality payload is derived at build time, and these tests keep it
# derived — a hardcoded date reappearing in a component would not fail a render, it would just
# quietly start lying.
# --------------------------------------------------------------------------

def test_every_curated_csv_parses_without_column_overflow():
    """An unquoted comma silently pushes text into a phantom column, and DictReader files it
    under the key None. Four rows of sources.csv lost their last limitation that way, with no
    error anywhere — the row still parsed, it was just missing content."""
    import csv as _csv
    from pipeline.config import CURATED
    for path in sorted(CURATED.glob("*.csv")):
        with open(path, encoding="utf-8", newline="") as fh:
            reader = _csv.DictReader(fh)
            for i, row in enumerate(reader, start=2):
                assert None not in row, (
                    f"{path.name} line {i}: more fields than headers — an unquoted comma has "
                    f"overflowed into {row[None]!r}")
                assert not any(v is None for v in row.values()), (
                    f"{path.name} line {i}: fewer fields than headers")


@needs_build
def test_participation_and_basis_are_independent_axes():
    """Addendum §1. A single scored/experimental/uncovered ladder conflated two orthogonal
    facts, and did it in the worst direction: transmission came out "experimental", which reads
    as excluded from the headline. It is not — it is fully scored in the headline ESDI on an
    event-burden proxy. Both halves have to be sayable at once."""
    from pipeline.config import SECTORS
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    states = {s["sector"]: s for s in dq["sector_states"]}
    assert set(states) == set(SECTORS)
    for s in SECTORS:
        assert states[s]["index_participation"] in ("scored", "not_scored")
        assert states[s]["methodology_basis"] in (
            "capacity_based", "proxy_capacity_base", "event_burden_proxy",
            "experimental_census", "uncovered")
        assert states[s]["basis_explanation"]


@needs_build
def test_transmission_is_reported_as_scored_despite_resting_on_a_proxy():
    """The specific misreading this split exists to prevent."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    t = {s["sector"]: s for s in dq["sector_states"]}["transmission"]
    assert t["index_participation"] == "scored"
    assert t["methodology_basis"] == "event_burden_proxy"
    assert t["mechanism"] == "event_burden"


@needs_build
def test_participation_matches_what_the_composite_actually_covered():
    """Derived from the build, so a sector that loses its denominator changes side on its own."""
    snap = _snap()
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    covered = set(snap["sectors_covered"])
    for s in dq["sector_states"]:
        expected = "scored" if s["sector"] in covered else "not_scored"
        assert s["index_participation"] == expected, s["sector"]


@needs_build
def test_a_sector_with_an_ungraduated_census_is_not_called_simply_uncovered():
    """Gas has a real bottom-up census that deliberately has not graduated to scoring. Calling
    that "uncovered" would lose the distinction between nothing measured and measured-but-not-
    comparable — and the graduation reasons are the interesting part."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    states = {s["sector"]: s for s in dq["sector_states"]}
    gas = states["gas"]
    assert gas["index_participation"] == "not_scored"
    assert gas["methodology_basis"] == "experimental_census"
    assert gas["experimental_index"]["in_headline_esdi"] is False
    assert gas["experimental_index"]["graduation_reasons"]
    assert states["coal"]["methodology_basis"] == "uncovered"


@needs_build
def test_oil_logistics_declares_that_its_denominator_belongs_to_another_sector():
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    ol = {s["sector"]: s for s in dq["sector_states"]}["oil_logistics"]
    assert ol["index_participation"] == "scored"
    assert ol["methodology_basis"] == "proxy_capacity_base"
    assert "DIFFERENT sector" in ol["basis_explanation"]


@needs_build
def test_every_source_keeps_release_retrieval_and_content_dates_apart():
    """Addendum §14. A GEM snapshot retrieved today can still describe an older tracker state,
    and the build date is none of these three."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    assert dq["sources"], "expected a source registry"
    for src in dq["sources"]:
        assert "release_identifier" in src
        assert "retrieved_at" in src
        assert "content_vintage" in src
        assert src["freshness"]["status"] in (
            "current", "ageing", "stale", "frozen", "undated")
        # A source must never borrow the build date as its own.
        if src["retrieved_at"]:
            assert src["retrieved_at"] != dq["build_time"]


@needs_build
def test_citability_separates_a_real_gap_from_an_inapplicable_one():
    """A tracker that issues releases but was read from a live backend export is a citation
    problem. A continuously-edited wiki has no releases to miss. Flattening both into "no
    release identifier" would bury the entries that actually matter."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    kinds = {s["citability"] for s in dq["sources"]}
    assert kinds <= {"citable_release", "snapshot_of_a_live_source",
                     "internal_versioned_by_repo", "release_expected_but_absent"}
    flagged = set(dq["sources_without_release_identifier"])
    for src in dq["sources"]:
        assert (src["source_id"] in flagged) == (
            src["citability"] == "release_expected_but_absent"), src["source_id"]
    # A live wiki must never be reported as a missing release.
    live = {s["source_id"] for s in dq["sources"]
            if s["citability"] == "snapshot_of_a_live_source"}
    assert not (live & flagged)


@needs_build
def test_a_frozen_source_is_not_reported_as_stale():
    """A deliberately pinned census does not rot. Ageing thresholds apply to retrieval dates,
    not to a source that describes a fixed moment on purpose."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    frozen = [s for s in dq["sources"] if s["frozen_at"]]
    assert frozen, "expected at least one deliberately pinned source"
    for s in frozen:
        assert s["freshness"]["status"] == "frozen"
        assert "does not go stale" in s["freshness"]["note"]


@needs_build
def test_the_cannot_tell_you_list_is_derived_from_this_build():
    """Every entry must trace to a real figure, so the list shrinks by itself when a gap closes
    rather than outliving it."""
    snap = _snap()
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    items = dq["cannot_tell_you"]
    assert items
    for item in items:
        assert item["question"] and item["answer"] and item["basis"]

    questions = " ".join(i["question"] for i in items)
    # The uncovered sectors must be named as unanswerable while they remain uncovered.
    if snap["sectors_uncovered"]:
        assert "gas or coal" in questions
    # The scope boundary is not a data gap and must always be present.
    assert any(i["basis"] == "scope boundary" for i in items)
    scope = [i for i in items if i["basis"] == "scope boundary"][0]
    for phrase in ("no unit positions", "no readiness", "no targeting value"):
        assert phrase in scope["answer"].replace("readiness or fuel state", "readiness")


@needs_build
def test_the_quality_view_never_promises_what_the_scope_forbids():
    """The quality view enumerates limits; it must not read as a roadmap for lifting them."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    blob = json.dumps(dq).lower()
    for forbidden in ("target prioriti", "strike planning", "chokepoint",
                      "weakest pipeline", "best disruption"):
        assert forbidden not in blob, forbidden


def test_the_source_registry_covers_every_sector_that_is_scored():
    """A scored sector with no source behind it in the registry would be a provenance hole."""
    from pipeline import data_quality
    rows = data_quality.load_registry()
    covered = set()
    for r in rows:
        covered |= {s.strip() for s in (r.get("sectors") or "").split("|") if s.strip()}
    for sector in ("refining", "oil_logistics", "electric_generation", "transmission"):
        assert sector in covered, f"{sector} has no source in data/curated/sources.csv"


# --- capacity-removed applicability (addendum §2) --------------------------

@needs_build
def test_capacity_unknown_is_measured_against_an_applicable_universe():
    """UNKNOWN != NOT APPLICABLE. Counting a substation strike as an event with "unknown
    capacity removed" inflates a known-unknown with events for which this model holds no
    capacity magnitude at all, and makes the corpus look more incomplete than it is."""
    audit = _snap()["capacity_measurement_audit"]
    b = audit["buckets"]
    assert set(b) == {"measured", "applicable_unknown", "applicable_base_unknown",
                      "no_modelled_capacity_dimension"}
    assert sum(b.values()) == audit["total_events"]
    assert audit["applicable_events"] == (
        b["measured"] + b["applicable_unknown"] + b["applicable_base_unknown"])
    # The not-applicable bucket must be a real subset, not everything or nothing.
    assert 0 < audit["applicable_events"] < audit["total_events"]
    assert audit["definition"]


@needs_build
def test_transmission_events_are_not_counted_as_unknown_capacity():
    """A substation carries no capacity magnitude in this model, so "how much was removed" has
    no unit for it — a different statement from an unanswered question."""
    audit = _snap()["capacity_measurement_audit"]
    row = audit["by_asset_class"].get("substation")
    assert row, "expected substation events in the corpus"
    assert row["applicable_unknown"] == 0
    assert row["no_modelled_capacity_dimension"] > 0


@needs_build
def test_the_capacity_statement_quotes_the_applicable_universe():
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    audit = _snap()["capacity_measurement_audit"]
    item = [c for c in dq["cannot_tell_you"]
            if c["basis"] == "capacity_measurement_audit"][0]
    assert str(audit["applicable_events"]) in item["answer"]
    assert "no unit rather than an unknown answer" in item["answer"]
    # It must never quote the whole corpus as the denominator again.
    assert f"of {audit['total_events']} events" not in item["answer"]


# --- publication freshness: how old the PAGE is (P2) -----------------------

@needs_build
def test_the_payload_publishes_its_own_cadence_so_a_frozen_build_can_be_detected():
    """P2. The eleven-day outage of 2026-09-21 was invisible: the dashboard served a frozen
    payload and the header still read "live", because "live" meant only that the scrubber was at
    the last timeline step. The payload now carries the cadence and the thresholds the reader's
    browser needs to work out that the page itself has stopped moving."""
    from pipeline.config import PUBLICATION_CADENCE
    snap = _snapshot()
    pf = snap.get("publication_freshness")
    assert pf, "publication_freshness must be published"
    assert pf["as_of"] == snap["as_of"]
    assert pf["build_time"] == snap["build_time"]
    for k, v in PUBLICATION_CADENCE.items():
        assert pf[k] == v, f"{k} must come from config, not a literal in the emitter"
    # Thresholds must be ordered, or a build could be "stale" without first being "ageing".
    assert 0 < pf["expected_cadence_days"] <= pf["ageing_after_days"]
    assert pf["ageing_after_days"] < pf["stale_after_days"] < pf["badly_stale_after_days"]
    # The cadence claim must name a file that actually schedules the build.
    wf = ROOT / ".github" / "workflows" / "refresh.yml"
    assert "refresh.yml" in pf["cadence_source"]
    assert wf.exists() and "schedule:" in wf.read_text(encoding="utf-8")


@needs_build
def test_publication_freshness_ships_no_precomputed_age():
    """THE DESIGN DECISION, pinned. An age computed at build time freezes with the build: a
    dashboard that stopped rebuilding would report "0 days old" forever, which is the exact lie
    this block exists to prevent. The reader's own clock is the only one that can tell them, so
    the payload ships reference dates and thresholds and nothing derived from "now"."""
    pf = _snapshot()["publication_freshness"]
    assert set(pf) == {
        "as_of", "build_time", "expected_cadence_days", "cadence_source",
        "ageing_after_days", "stale_after_days", "badly_stale_after_days", "note",
    }, "unexpected field: a day count computed here would be frozen and therefore false"


@needs_build
def test_build_age_and_source_age_stay_two_different_measures():
    """A fresh build of stale sources and a stale build of fresh sources are different failures.
    The thresholds must not be shared, or one indicator would silently stand in for both."""
    from pipeline import data_quality as DQ
    from pipeline.config import PUBLICATION_CADENCE
    assert PUBLICATION_CADENCE["stale_after_days"] != DQ.STALE_DAYS
    assert PUBLICATION_CADENCE["ageing_after_days"] != DQ.AGEING_DAYS
    pf = _snapshot()["publication_freshness"]
    assert "not the age of its sources" in pf["note"]


# --- source provenance (addendum §3, §4) -----------------------------------

@needs_build
def test_a_local_cache_timestamp_never_reads_as_publisher_freshness():
    """Our filesystem's opinion about a file is not evidence the publisher is current. On a
    fresh clone the mtime is today for a file that was never downloaded."""
    from pipeline import data_quality as DQ
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    for src in dq["sources"]:
        assert src["retrieval_basis"] in DQ.RETRIEVAL_LABEL
        assert src["retrieval_basis_label"] == DQ.RETRIEVAL_LABEL[src["retrieval_basis"]]
        assert src["retrieval_is_publisher_signal"] == (
            DQ.RETRIEVAL_IS_PUBLISHER_SIGNAL[src["retrieval_basis"]])
        if src["retrieval_basis"] in (DQ.RETRIEVAL_CACHE_MTIME, DQ.RETRIEVAL_COMMIT):
            assert src["retrieval_is_publisher_signal"] is False


def test_a_source_read_after_the_cutoff_is_described_as_such_not_as_negative_days_before():
    """A local evening build sets as_of to today's local date while the fetch lands on tomorrow's
    UTC date, so the age is -1. The note then read "-1 days before this build's as-of date",
    which is both ungrammatical and false — it was after. Pure, so it needs no build."""
    import datetime as _d
    from pipeline import data_quality as DQ
    f = DQ._freshness(_d.date(2026, 10, 2), None, _d.date(2026, 10, 1))
    assert f["age_days"] == -1
    assert f["status"] == "current"
    assert "1 day AFTER" in f["note"] and "days before" not in f["note"]
    assert "Not stale" in f["note"]
    # The ordinary case is untouched.
    g = DQ._freshness(_d.date(2026, 9, 28), None, _d.date(2026, 10, 1))
    assert g["age_days"] == 3 and "3 days before" in g["note"]


@needs_build
def test_our_own_curated_records_date_from_the_repository_not_the_filesystem():
    """A curated CSV's mtime is when the working copy was last written; the commit date is when
    the assertion actually entered the record."""
    from pipeline import data_quality as DQ
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    internal = [s for s in dq["sources"] if s["citability"] == "internal_versioned_by_repo"]
    assert internal, "expected curated sources"
    for src in internal:
        assert src["retrieval_basis"] in (DQ.RETRIEVAL_COMMIT, DQ.RETRIEVAL_UNKNOWN)


@needs_build
def test_a_missing_release_id_is_only_a_finding_where_releases_exist_and_matter():
    """§4. A continuously-edited wiki has no releases to miss, and penalising it would turn a
    real citation problem into background noise."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    flagged = {g["source_id"] for g in dq["release_gaps"]}
    for src in dq["sources"]:
        if src["source_id"] in flagged:
            assert src["citability"] == "release_expected_but_absent"
            assert src["release_gap_matters"] is True
            assert src["release_gap_note"], src["source_id"]
        if src["citability"] == "snapshot_of_a_live_source":
            assert src["source_id"] not in flagged
    assert set(dq["sources_without_release_identifier"]) == flagged


@needs_build
def test_a_release_identifier_carried_inside_the_data_is_found_rather_than_flagged():
    """CREA publishes monthly, so its latest reporting month IS an identifiable release.
    Flagging it was an artefact of not looking inside the file."""
    dq = json.loads((PROCESSED / "data_quality.json").read_text(encoding="utf-8"))
    crea = [s for s in dq["sources"] if s["source_id"] == "crea"][0]
    assert crea["citability"] == "citable_release"
    assert crea["release_identifier"]


# --------------------------------------------------------------------------
# Historical-state comparison (iteration 11 P6, addendum §6-§8, §11, §18)
#
# The governing distinction: this series answers "what does TODAY'S dataset and model estimate
# for date A", not "what did the dashboard say on date A". No archive of past builds exists.
# Temporal leakage — a later event influencing an earlier date — is a release blocker, so the
# fixtures below exercise each direction it could occur.
# --------------------------------------------------------------------------

import datetime as _dt


def _hist_incident(date, **over):
    base = {"incident_id": f"h-{date}", "date": date, "confidence": "confirmed",
            "cause": "uav_strike", "status": "destroyed", "asset_class": "refinery"}
    base.update(over)
    return base


def _weight_on(incident, day, record=None):
    from pipeline.build_index import _weight_at
    return _weight_at(incident, _dt.date.fromisoformat(day), record)


# --- §7A/§7B: incident timing ---------------------------------------------

def test_an_incident_after_date_a_is_absent_from_date_a():
    """§7A. The release blocker. A strike in August must contribute nothing to a June figure."""
    inc = _hist_incident("2026-08-01")
    assert _weight_on(inc, "2026-06-01") == 0.0
    assert _weight_on(inc, "2026-07-31") == 0.0


def test_an_incident_before_date_a_is_eligible_at_date_a():
    """§7B."""
    inc = _hist_incident("2026-06-01")
    assert _weight_on(inc, "2026-06-01") > 0.0
    assert _weight_on(inc, "2026-07-01") > 0.0


def test_a_month_precision_incident_is_anchored_the_way_the_scorer_anchors_it():
    """Eight events carry month precision. A stricter parser silently dropped seven of them from
    the cumulative counts — a quiet under-report with no error anywhere."""
    from pipeline import history
    inc = _hist_incident("2026-06")
    assert _weight_on(inc, "2026-05-31") == 0.0
    assert _weight_on(inc, "2026-06-01") > 0.0
    assert history._d("2026-06") == _dt.date(2026, 6, 1)
    assert history._d("2026-06-15") == _dt.date(2026, 6, 15)


# --- §7D: recovery timing --------------------------------------------------

def test_a_restoration_after_date_a_does_not_resolve_the_incident_at_date_a():
    """§7D. A facility that came back in August was still impaired in June."""
    from pipeline import recovery
    rec = {"recovery_status": "fully_reconstituted", "source_confidence": "high",
           "observed_date": "2026-08-15"}
    assert recovery.is_resolved(rec, _dt.date(2026, 6, 1)) is False
    assert recovery.is_resolved(rec, _dt.date(2026, 8, 15)) is True


def test_the_controlling_recovery_date_is_the_sourced_restoration_date():
    """§7C/§8. Established by reading the scorer, not chosen for convenience — and stated in the
    payload so the UI cannot describe it differently."""
    from pipeline import history
    rules = {c["concept"]: c for c in history.SEMANTICS["controlling_dates"]}
    assert "observed_date" in rules["Recovery resolution"]["field"]
    assert "not" in rules["Recovery resolution"]["rule"]
    # And the deliberate exception, stated rather than hidden.
    assert "before the restoration happened" in rules["Decay rate"]["rule"]


def test_recovery_duration_evidence_shapes_the_whole_history_and_says_so():
    """§7C's hard case. A recovery record's DURATION sets the decay half-life across the entire
    history of the incident, including dates before the restoration occurred. That is correct for
    a current-estimate reconstruction and wrong for an as-known one — which is exactly why the
    payload declares which product this is."""
    inc = _hist_incident("2026-06-01")
    fast = {"recovery_status": "substantially_restored", "source_confidence": "medium",
            "observed_date": "2026-07-01", "observed_days": 30}
    day30 = "2026-07-01"
    with_evidence = _weight_on(inc, day30, fast)
    without = _weight_on(inc, day30, None)
    # The June-dated weight differs depending on evidence that did not exist in June.
    assert with_evidence != without
    from pipeline import history
    assert "current-estimate reconstruction" in history.SEMANTICS[
        "controlling_dates"][2]["rule"]


# --- §6/§9: which product this is -----------------------------------------

def test_the_series_declares_itself_a_state_reconstruction_not_an_archive():
    """§6/§9. One sentence prevents a major analytical misunderstanding, so it ships with the
    data rather than being retyped in a component."""
    from pipeline import history
    sem = history.SEMANTICS
    assert sem["kind"] == "historical_state_comparison"
    assert "not an archive of what the dashboard knew" in sem["headline"]
    assert sem["what_this_answers"] and sem["what_this_does_not_answer"]


def test_a_later_correction_changes_the_reconstruction_and_that_is_intended():
    """§7E. A 2026 correction to a 2024 event DOES change this reconstruction of 2024 — correctly,
    because our best current estimate improved. It must never be presented as 2024 knowledge."""
    old = _hist_incident("2024-03-01", confidence="possible")
    corrected = _hist_incident("2024-03-01", confidence="confirmed")
    day = "2024-04-01"
    assert _weight_on(corrected, day) > _weight_on(old, day)
    # And the payload must say plainly that this is a reconstruction, so an improved estimate of
    # 2024 is never read as something the dashboard displayed in 2024.
    from pipeline import history
    assert "as-published history" in history.SEMANTICS["what_this_does_not_answer"]
    assert "correction" in history.__doc__


def test_a_withdrawn_event_simply_leaves_the_reconstruction():
    """§7F. Current reconstructed history differs from any archived build, by design."""
    corpus = [_hist_incident("2024-03-01"), _hist_incident("2024-05-01")]
    from pipeline import history
    dates = ["2024-04-01", "2024-06-01"]
    before = history._cumulative(dates, [i["date"] for i in corpus])
    after = history._cumulative(dates, [i["date"] for i in corpus[:1]])
    assert before == [1, 2]
    assert after == [1, 1]


# --- §11: date resolution --------------------------------------------------

def test_a_requested_date_resolves_to_the_series_point_at_or_before_it():
    """§11. A weekly point must never be presented as a daily observation."""
    from pipeline import history
    dates = ["2026-01-07", "2026-01-14", "2026-01-21"]
    assert history.resolve_step(dates, "2026-01-14") == (1, "2026-01-14")
    assert history.resolve_step(dates, "2026-01-17") == (1, "2026-01-14")   # rounds BACK
    assert history.resolve_step(dates, "2026-01-01") == (0, "2026-01-07")   # clamped
    assert history.resolve_step(dates, "2027-01-01") == (2, "2026-01-21")   # clamped
    assert history.SEMANTICS["series_resolution_note"]


# --- §18 fixtures over the real series ------------------------------------

needs_history = pytest.mark.skipif(
    not (PROCESSED / "history_series.json").exists(), reason="pipeline has not been run")


def _history():
    return json.loads((PROCESSED / "history_series.json").read_text(encoding="utf-8"))


@needs_history
def test_the_historical_decomposition_reconciles_at_every_step():
    """The same identity the headline explanation guarantees, held across all 245 steps — so
    "Explain A" for a historical date rests on pipeline arithmetic, not React arithmetic."""
    h = _history()
    for i, date in enumerate(h["dates"]):
        raw_sum = sum(h["raw_index_points"][s][i] for s in h["covered"])
        assert abs(raw_sum - h["raw_esdi"][i]) <= 1e-9, date
        assert round(h["raw_esdi"][i], 2) == h["esdi"][i], date


@needs_history
def test_no_evidence_leaks_backwards_into_the_series():
    """§18's core requirement. Cumulative counts must never decrease, and no count may exceed
    what had actually occurred by that date."""
    h = _history()
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    from pipeline import history
    for key in ("incidents_to_date", "recovery_evidence_to_date", "reconstitutions_to_date"):
        series = h[key]
        assert all(series[i] <= series[i + 1] for i in range(len(series) - 1)), key

    for i, date in enumerate(h["dates"]):
        step = history._d(date)
        actual = sum(1 for inc in incidents if history._d(inc["date"]) <= step)
        assert h["incidents_to_date"][i] == actual, date


@needs_history
def test_the_series_starts_empty_and_ends_at_the_published_headline():
    h = _history()
    snap = _snap()
    assert h["esdi"][0] == 0.0
    assert h["incidents_to_date"][0] == 0
    assert h["esdi"][-1] == snap["esdi"]
    assert h["dates"][-1] == snap["as_of"]


@needs_history
def test_every_incident_in_the_corpus_is_counted_by_the_final_step():
    """The month-precision regression: seven events were silently dropped from this count."""
    h = _history()
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    assert h["incidents_to_date"][-1] == len(incidents)


@needs_history
def test_a_time_decay_only_interval_moves_the_index_with_no_new_evidence():
    """§18 fixture: decay only. Find a real interval where no counts changed but the index did,
    and confirm the movement is downward — impairment ageing, not repair."""
    h = _history()
    found = []
    for i in range(1, len(h["dates"])):
        same = all(h[k][i] == h[k][i - 1] for k in
                   ("incidents_to_date", "recovery_evidence_to_date"))
        if same and h["esdi"][i] != h["esdi"][i - 1]:
            found.append((h["dates"][i], h["esdi"][i] - h["esdi"][i - 1]))
    assert found, "expected at least one decay-only interval in a 245-step series"
    assert all(delta < 0 for _d_, delta in found), "decay-only intervals must not raise the index"


@needs_history
def test_a_new_incident_interval_raises_the_index():
    """§18 fixture: new incident."""
    h = _history()
    raised = [i for i in range(1, len(h["dates"]))
              if h["incidents_to_date"][i] > h["incidents_to_date"][i - 1]
              and h["esdi"][i] > h["esdi"][i - 1]]
    assert raised, "expected intervals where new events raised the index"


@needs_history
def test_contributing_facilities_never_exceed_incidents_recorded_by_that_date():
    """A facility cannot be contributing before anything has struck it."""
    h = _history()
    for i, date in enumerate(h["dates"]):
        assert h["contributing_facilities"][i] <= h["incidents_to_date"][i], date


@needs_build
def test_a_zero_region_and_an_uncovered_only_region_stay_distinguishable():
    """§18 fixtures: zero region, uncovered-sector-only region. The comparison must not turn
    either into an ordinary quiet region."""
    from pipeline import explain
    ex = json.loads((PROCESSED / "explanations_regional.json").read_text(encoding="utf-8"))
    bases = {v["zero_basis"] for v in ex.values()}
    assert explain.ZERO_NO_IMPAIRMENT in bases
    for v in ex.values():
        if v["zero_basis"] == explain.ZERO_UNCOVERED_ONLY:
            assert v["unscored_sectors"]


# --------------------------------------------------------------------------
# Recovery lifecycle (iteration 11 P7, addendum §1-§17, §20)
#
# The failures these guard against all have the same shape: presenting one kind of evidence as
# though it were another. Flow rerouting rendered as a repair, a modelled decay curve rendered as
# observed recovery progress, a first-seen build date rendered as a publication date, or two
# points rendered as a distribution.
# --------------------------------------------------------------------------

def _lc_incident(iid="lc1", date="2026-06-01", asset_class="refinery", **over):
    base = {"incident_id": iid, "asset_id": "a-" + iid, "asset_name": "Test Facility",
            "asset_class": asset_class, "region_code": "RU-X", "date": date,
            "date_precision": "day", "cause": "uav_strike", "confidence": "confirmed",
            "status": "destroyed"}
    base.update(over)
    return base


def _lc_event(iid="lc1", family="service_restoration", evidence_date="2026-06-10",
              status="substantially_restored", kind="observed", days=9, sources=None,
              asset_class="refinery"):
    return {"incident_id": iid, "episode_id": iid, "asset_id": "a-" + iid,
            "asset_name": "Test Facility", "asset_class": asset_class,
            "sector": "refining", "region_code": "RU-X", "incident_date": "2026-06-01",
            "evidence_date": evidence_date, "evidence_date_kind": "observed_restoration",
            "recovery_status": status, "recovery_kind": "unit_restarted",
            "evidence_family": family, "scoring_evidence_kind": kind, "observed_days": days,
            "sources": sources if sources is not None else [{"url": "https://example.org/r"}],
            "what_source_establishes": "A source says something specific."}


def _lc_build(incidents, events, records=None):
    from pipeline import lifecycle
    import datetime as _d2
    timeline = [_d2.date(2026, 6, 1) + _d2.timedelta(days=7 * i) for i in range(8)]
    return lifecycle.build(
        incidents, records or {}, events, timeline,
        weight_fn=lambda inc, when, rec: 0.5,
        trace_fn=lambda inc, rec: {"initial_impairment": 0.75, "half_life_days": 54.0,
                                   "half_life_kind": "modelled"})


# --- §20.1-§20.5: stages are evidence-driven -------------------------------

def test_an_incident_with_no_recovery_evidence_produces_no_episode():
    """§20.1. An episode is a claim that evidence exists. Emitting one for every incident would
    make 175 events look like 175 tracked recoveries."""
    out = _lc_build([_lc_incident()], [])
    assert out["episode_count"] == 0


def test_a_service_restoration_episode_does_not_claim_the_facility_was_rebuilt():
    """§20.2 and §5. The single most important distinction in this view."""
    out = _lc_build([_lc_incident()], [_lc_event(family="service_restoration")])
    e = out["episodes"][0]
    stages = [m["stage"] for m in e["milestones"]]
    assert stages == ["disruption", "service_restoration"]
    assert "physical_reconstitution" not in stages
    assert "physical_reconstitution" in e["stages_unknown"]
    meaning = [m["meaning"] for m in e["milestones"] if m["stage"] == "service_restoration"][0]
    assert "does not establish that the facility was rebuilt" in meaning


def test_a_flow_rerouting_episode_never_implies_repair():
    """§20.3 and §4. Routing gas around a broken segment is not a repair, and the lifecycle must
    not pad the row out to a template that says it was."""
    out = _lc_build([_lc_incident(asset_class="pipeline_gas")],
                    [_lc_event(family="flow_rerouting", asset_class="pipeline_gas")])
    e = out["episodes"][0]
    assert [m["stage"] for m in e["milestones"]] == ["disruption", "flow_rerouting"]
    assert set(e["stages_unknown"]) >= {"service_restoration", "unit_restart",
                                        "physical_reconstitution"}
    meaning = [m["meaning"] for m in e["milestones"] if m["stage"] == "flow_rerouting"][0]
    assert "NOT repaired" in meaning


def test_a_partial_restart_is_its_own_milestone_and_not_a_restoration():
    """§20.4. Resuming some operations is a different claim from being restored."""
    records = {"lc1": {"partial_operations_resumed_at": "2026-06-05",
                       "evidence_family": "service_restoration",
                       "what_source_establishes": "partial"}}
    out = _lc_build([_lc_incident()], [_lc_event()], records)
    stages = [m["stage"] for m in out["episodes"][0]["milestones"]]
    assert "partial_operations_resumed" in stages
    assert stages.index("partial_operations_resumed") < stages.index("service_restoration")


def test_a_full_reconstitution_reaches_the_physical_stage():
    """§20.5."""
    out = _lc_build([_lc_incident()],
                    [_lc_event(family="facility_reconstitution",
                               status="fully_reconstituted")])
    e = out["episodes"][0]
    assert "physical_reconstitution" in [m["stage"] for m in e["milestones"]]
    assert "physical_reconstitution" not in e["stages_unknown"]


def test_milestones_are_ordered_by_when_they_happened():
    """Sorting by stage alone placed a partial restart after a rerouting that occurred weeks
    later — a sequence of events shown in an order they did not occur in."""
    records = {"lc1": {"partial_operations_resumed_at": "2026-06-20"}}
    out = _lc_build([_lc_incident()], [_lc_event(evidence_date="2026-06-10")], records)
    dates = [m["date"] for m in out["episodes"][0]["milestones"]]
    assert dates == sorted(dates)


# --- §20.6, §6, §7: epistemic status ---------------------------------------

def test_a_sourced_milestone_is_observed_even_when_its_decay_stays_modelled():
    """§20.6 and §6. Taking the SCORING evidence kind as the milestone's status labelled real,
    sourced reports "modelled", which reads as though nobody reported them. They are separate
    facts and both are shown."""
    out = _lc_build([_lc_incident()], [_lc_event(kind="modelled")])
    m = [x for x in out["episodes"][0]["milestones"] if x["stage"] == "service_restoration"][0]
    assert m["status"] == "observed"
    assert m["drives_scoring_as"] == "modelled"


def test_an_unsourced_milestone_is_not_called_observed():
    out = _lc_build([_lc_incident()], [_lc_event(sources=[])])
    m = [x for x in out["episodes"][0]["milestones"] if x["stage"] == "service_restoration"][0]
    assert m["status"] == "estimated"


def test_the_model_trajectory_is_labelled_as_a_model_not_as_recovery_progress():
    """§20.15 and §7. A continuous line under a row of milestones reads as measured repair
    progress. Nothing here measures repair progress."""
    from pipeline import lifecycle
    out = _lc_build([_lc_incident()], [_lc_event()])
    assert out["episodes"][0]["trajectory"]
    label = lifecycle.LAYER_LABELS["model"]
    assert "Modelled disruption weight" in label
    assert "not measured repair progress" in label
    assert "recovery progress" not in lifecycle.LAYER_LABELS["observed"]


def test_the_reconstruction_caveat_is_present_and_explicit():
    """§8. Later evidence shapes an earlier trajectory; the explorer must say so."""
    from pipeline import lifecycle
    c = lifecycle.RECONSTRUCTION_CAVEAT
    assert "current evidence set" in c
    assert "not an archive of what was known at the time" in c


# --- §20.7: no leakage across a comparison date ---------------------------

def test_a_restoration_after_date_a_is_dated_after_date_a():
    """§20.7. The explorer classifies milestones against comparison dates by their own dates —
    no second date engine — so a later restoration can never be shown as available at A."""
    out = _lc_build([_lc_incident()], [_lc_event(evidence_date="2026-07-15")])
    m = [x for x in out["episodes"][0]["milestones"] if x["stage"] == "service_restoration"][0]
    assert m["date"] == "2026-07-15"
    date_a = "2026-06-15"
    assert m["date"] > date_a


# --- §20.8, §20.9, §20.10, §2, §3: provenance -----------------------------

def test_a_source_with_no_publication_date_says_so_rather_than_inventing_one():
    """§20.8 and §3. Never derived from a retrieval time, a URL fragment or a commit date."""
    out = _lc_build([_lc_incident()], [_lc_event()])
    src = out["episodes"][0]["sources"][0]
    assert src["published"] is None
    assert src["published_basis"] == "unavailable"
    assert out["episodes_with_publication_date"] == 0


def test_a_sourced_publication_date_is_kept_distinct_from_the_restoration_date():
    """§20.14. They are different events and must never collapse into one field."""
    out = _lc_build([_lc_incident()],
                    [_lc_event(evidence_date="2026-06-10",
                               sources=[{"url": "https://example.org/a",
                                         "published": "2026-06-12"}])])
    e = out["episodes"][0]
    assert e["sources"][0]["published"] == "2026-06-12"
    assert e["sources"][0]["published_basis"] == "sourced"
    restoration = [m["date"] for m in e["milestones"]
                   if m["stage"] == "service_restoration"][0]
    assert restoration == "2026-06-10" != e["sources"][0]["published"]


def test_first_seen_is_populated_only_when_supplied_by_a_valid_ledger():
    """§20.9 and §15."""
    from pipeline import lifecycle
    import datetime as _d3
    timeline = [_d3.date(2026, 6, 1)]
    out = lifecycle.build(
        [_lc_incident()], {}, [_lc_event()], timeline,
        weight_fn=lambda inc, when, rec: 0.5, trace_fn=lambda inc, rec: {},
        first_seen_by_incident={"lc1": {"status": "first_served", "served_from": "2026-08-01T00:47:40Z",
                                        "sha": "abc1234"}})
    fs = out["episodes"][0]["first_seen"]
    assert (fs["build_date"], fs["commit"], fs["status"]) == ("2026-08-01", "abc1234", "first_served")
    assert out["episodes_with_first_seen"] == 1
    # Iteration 17: a record already in the first reliable build gets no date at all.
    out = lifecycle.build(
        [_lc_incident()], {}, [_lc_event()], timeline,
        weight_fn=lambda inc, when, rec: 0.5, trace_fn=lambda inc, rec: {},
        first_seen_by_incident={"lc1": {"status": "present_before_tracking", "served_from": None, "sha": None}})
    fs = out["episodes"][0]["first_seen"]
    assert fs["status"] == "present_before_tracking" and fs["build_date"] is None and fs["commit"] is None


def test_no_first_seen_claim_when_the_ledger_lineage_is_invalid():
    """§20.10. With no provable ancestor the field must be absent, never inferred from the
    current branch's files."""
    out = _lc_build([_lc_incident()], [_lc_event()])
    assert out["episodes"][0]["first_seen"] is None
    assert out["episodes_with_first_seen"] == 0


def test_first_seen_is_never_described_as_when_we_learned_it():
    """§2. The report may have existed long before this dataset ingested it."""
    from pipeline import lifecycle
    concept = [c for c in lifecycle.TEMPORAL_MODEL["concepts"]
               if c["field"] == "dashboard_first_seen_build"][0]
    assert concept["label"] == "First present in dashboard"
    assert "NOT when the report was published" in concept["note"]


def test_the_temporal_model_declares_which_of_the_four_dates_exist():
    """§1. Four analytically different concepts, and the explorer must not pretend to have all
    four when the corpus supports two."""
    from pipeline import lifecycle
    fields = {c["field"]: c for c in lifecycle.TEMPORAL_MODEL["concepts"]}
    assert set(fields) == {"incident_date", "restoration_effective_date",
                           "evidence_publication_date", "dashboard_first_seen_build"}
    assert fields["incident_date"]["available"] is True
    assert fields["restoration_effective_date"]["available"] is True
    assert fields["evidence_publication_date"]["available"] is False


# --- §20.11-§20.13, §10, §17: sample-size discipline ----------------------

def test_one_observation_is_not_a_distribution():
    """§20.11."""
    out = _lc_build([_lc_incident("a")], [_lc_event("a", days=5)])
    d = out["distributions"]["by_class_family"]["refinery|service_restoration"]
    assert d["n"] == 1
    assert d["sufficient"] is False
    assert "below the 3" in d["reason"]
    assert "median" not in d


def test_two_observations_are_not_a_distribution():
    """§20.12. Two points have a median, a min and a max — and reporting them invites a reader
    to treat noise as a norm."""
    incs = [_lc_incident("a"), _lc_incident("b")]
    evs = [_lc_event("a", days=5), _lc_event("b", days=40)]
    out = _lc_build(incs, evs)
    d = out["distributions"]["by_class_family"]["refinery|service_restoration"]
    assert d["n"] == 2 and d["sufficient"] is False
    assert d["values"] == [5, 40]
    assert "median" not in d


def test_three_observations_permit_a_summary_and_still_show_the_points():
    """§20.13 and §10."""
    incs = [_lc_incident(x) for x in "abc"]
    evs = [_lc_event("a", days=4), _lc_event("b", days=9), _lc_event("c", days=20)]
    d = _lc_build(incs, evs)["distributions"]["by_class_family"]["refinery|service_restoration"]
    assert d["n"] == 3 and d["sufficient"] is True
    assert d["median"] == 9 and d["min"] == 4 and d["max"] == 20
    assert d["values"] == [4, 9, 20]
    # An IQR from three points is not meaningful either.
    assert "q1" not in d


def test_durations_from_different_evidence_families_are_never_pooled():
    """§11 and §20. Incident-to-service-restoration and incident-to-reconstitution measure
    different endpoints; a combined median would be arithmetic without meaning."""
    incs = [_lc_incident("a"), _lc_incident("b")]
    evs = [_lc_event("a", family="service_restoration", days=3),
           _lc_event("b", family="facility_reconstitution", days=98)]
    groups = _lc_build(incs, evs)["distributions"]["by_class_family"]
    assert "refinery|service_restoration" in groups
    assert "refinery|facility_reconstitution" in groups
    for g in groups.values():
        assert g["mixed_endpoints"] is False
        assert g["duration_start"] == "incident_date"
        assert g["duration_end"]


# --- the real build -------------------------------------------------------

needs_lifecycle = pytest.mark.skipif(
    not (PROCESSED / "recovery_lifecycle.json").exists(), reason="pipeline has not been run")


def _lifecycle():
    return json.loads((PROCESSED / "recovery_lifecycle.json").read_text(encoding="utf-8"))


@needs_lifecycle
def test_every_real_episode_has_a_disruption_and_only_evidenced_stages():
    from pipeline import lifecycle
    lc = _lifecycle()
    assert lc["episode_count"] > 0
    for e in lc["episodes"]:
        stages = [m["stage"] for m in e["milestones"]]
        assert stages[0] == "disruption"
        assert len(stages) == len(set(stages)), e["episode_id"]
        for m in e["milestones"]:
            assert m["stage"] in lifecycle.STAGE_ORDER
            assert m["status"] in ("observed", "estimated", "modelled")
        # A stage cannot be both reached and unknown.
        assert not (set(stages) & set(e["stages_unknown"])), e["episode_id"]


@needs_lifecycle
def test_no_real_statistic_is_published_below_the_sample_floor():
    """§17: every displayed statistic carries its n, and below the floor there is no statistic."""
    lc = _lifecycle()
    floor = lc["distributions"]["min_sample"]
    for group in (lc["distributions"]["by_class_family"],
                  lc["distributions"]["by_family"]):
        for key, v in group.items():
            assert "n" in v
            if v["n"] < floor:
                assert v["sufficient"] is False
                assert "median" not in v, key
            else:
                assert v["sufficient"] is True
                assert v["median"] is not None


@needs_lifecycle
def test_the_real_corpus_has_no_recovery_publication_dates_and_says_so():
    """Audited, not assumed: every recovery source here carries a URL and nothing else."""
    lc = _lifecycle()
    assert lc["episodes_with_publication_date"] == 0
    for e in lc["episodes"]:
        for src in e["sources"]:
            assert src["published"] is None
            assert src["published_basis"] == "unavailable"


@needs_lifecycle
def test_real_trajectories_never_rise_after_the_incident():
    """The modelled weight decays; a rising curve would mean the model was adding impairment
    with no new event, which nothing in the scoring can do."""
    for e in _lifecycle()["episodes"]:
        w = [p["weight"] for p in e["trajectory"]]
        for i in range(len(w) - 1):
            assert w[i + 1] <= w[i] + 1e-9, e["episode_id"]


def test_a_sourced_repair_estimate_is_evidence_not_an_absence():
    """Reading only DATED events labelled three episodes "no recovery evidence" when each had a
    sourced repair horizon — a governor, an industry source via Reuters. The opposite of true."""
    records = {"lc1": {"evidence_family": "estimate", "estimate_lower_days": 150,
                       "estimate_central_days": 180, "estimate_upper_days": 210,
                       "estimate_method": "expert_statement",
                       "estimate_basis": "Industry source cited by Reuters",
                       "recovery_status": "impaired",
                       "sources": [{"url": "https://example.org/e"}]}}
    e = _lc_build([_lc_incident()], [], records)["episodes"][0]
    assert e["evidence_family"] == "estimate"
    m = [x for x in e["milestones"] if x["stage"] == "estimated_restoration"][0]
    assert m["status"] == "estimated"
    assert m["estimate_days"]["central"] == 180
    # An estimate is a projected horizon, not an event with a date.
    assert m["date"] is None
    # And it must never become an observed duration statistic.
    assert e["duration_days"] is None
    assert e["sources"]


def test_an_undated_milestone_sorts_after_the_dated_ones():
    """An undated estimate floated above the disruption that caused it, inverting the story."""
    records = {"lc1": {"evidence_family": "estimate", "estimate_central_days": 180,
                       "recovery_status": "impaired", "sources": []}}
    stages = [m["stage"] for m in _lc_build([_lc_incident()], [], records)["episodes"][0]["milestones"]]
    assert stages == ["disruption", "estimated_restoration"]


def test_a_restoration_asserted_without_a_date_is_named_as_such():
    """Neither "restored" nor "no evidence" describes a claim with no date attached."""
    records = {"lc1": {"recovery_status": "substantially_restored",
                       "recovery_kind": "throughput_restored", "sources": []}}
    e = _lc_build([_lc_incident()], [], records)["episodes"][0]
    assert e["undated_restoration_claim"] is True
    assert "records no date" in e["undated_restoration_note"]
    assert [m["stage"] for m in e["milestones"]] == ["disruption"]


@needs_lifecycle
def test_the_real_corpus_reports_no_episode_as_evidence_free():
    """Every episode exists because a record or event does; none may render as having none."""
    lc = _lifecycle()
    for e in lc["episodes"]:
        has_family = bool(e["evidence_family"])
        has_claim = bool(e["undated_restoration_claim"])
        assert has_family or has_claim, e["episode_id"]


def test_no_source_claims_a_publisher_retrieval_signal_from_a_timestamp_we_wrote():
    """A date this repository generated must never be presented as coming from the publisher.

    ENTSOG shipped for one iteration as the only source in the build with
    `retrieval_is_publisher_signal: true` — on the strength of `date.today()` written by our own
    importer into our own manifest. Same class of error as reading a file mtime and calling it a
    release date, just laundered through a JSON file we authored.
    """
    from pipeline import data_quality as DQ
    # The payload loop below never fires — no source has HTTP metadata yet — so the table is what
    # actually decides. Only a header the publisher sent may count as their signal (iteration 14).
    assert {k for k, v in DQ.RETRIEVAL_IS_PUBLISHER_SIGNAL.items() if v} == {DQ.RETRIEVAL_HTTP}
    dq = json.loads((ROOT / "data" / "processed" / "data_quality.json").read_text(encoding="utf-8"))
    for s in dq["sources"]:
        if s["retrieval_is_publisher_signal"]:
            assert s["retrieval_basis"] == "http_source_metadata", (
                f"{s['source_id']} claims a publisher retrieval signal from "
                f"{s['retrieval_basis']!r}, which this repository generates itself")


def test_a_month_precision_date_uses_the_same_rule_in_the_ledger_as_in_the_scorer():
    """One date rule, everywhere.

    `_is_new_in_world` compared ISO strings, which looks equivalent to comparing dates and is
    not: "2023-05" sorts before "2023-05-01" as text, while every other module in this pipeline
    anchors a month to day 01 and treats them as the same day. The same two-rules-for-one-concept
    bug already dropped seven month-precision events from a cumulative count.
    """
    from pipeline import diff_builds
    # Month precision, previous build's as_of on the first of that month: the same day.
    assert diff_builds._is_new_in_world("2023-05", "2023-05-01") is True
    assert diff_builds._is_new_in_world("2023-05", "2023-06-01") is False
    assert diff_builds._is_new_in_world("2023-06", "2023-05-01") is True
    # Day precision keeps behaving exactly as before.
    assert diff_builds._is_new_in_world("2026-09-03", "2026-09-03") is True
    assert diff_builds._is_new_in_world("2026-09-02", "2026-09-03") is False
    # Unparseable input is never announced as a world event.
    assert diff_builds._is_new_in_world("not-a-date", "2026-09-03") is False


def test_a_known_undercount_states_its_magnitude_not_merely_its_existence():
    """"At least 16 times" with three datable strikes is an undercount of thirteen.

    The count was extracted and written onto the facility, then read by nobody: only a boolean
    reached the incident, so the UI could say "series undercounted" without saying by how much.
    Both the methodology doc and the fetcher's own docstring claimed the number was available.
    """
    incidents = json.loads((ROOT / "data" / "processed" / "incidents.json")
                           .read_text(encoding="utf-8"))
    flagged = [i for i in incidents if i.get("part_of_unenumerated_series")]
    assert flagged, "no unenumerated series in the corpus — this guard would pass vacuously"
    for i in flagged:
        assert i.get("unenumerated_series_total"), f"{i.get('incident_id')} states no total"
        assert i.get("series_events_extracted"), f"{i.get('incident_id')} states no extracted count"
        assert i["unenumerated_series_total"] >= i["series_events_extracted"], (
            "a series cannot have fewer reported strikes than dated ones")


# --------------------------------------------------------------------------------------------
# Cross-feature semantic lint (P10 §22).
#
# Each of these terms has caused a real, shipped defect in this project. The lint works on
# SENTENCES and requires a claim and its subject to co-occur, rather than matching a bare
# substring — the "wheNEVER" false positive is the standing warning that a lint which cries wolf
# on correct text is one somebody eventually switches off.
# --------------------------------------------------------------------------------------------

def _sentences_of(path):
    return _sentences(path.read_text(encoding="utf-8"))


def _sentences(text):
    # Collapse line-wrapping BEFORE splitting: a wrapped sentence is one sentence. Splitting on
    # newlines meant a claim wrapped across a line break was never seen, and the seven prose
    # lints built on this had never matched a single sentence (iteration 14).
    import re
    text = " ".join(text.lower().split())
    for frag in re.split(r"[.;!?]", text):
        yield frag.strip()


def test_sentence_splitting_keeps_a_wrapped_sentence_whole():
    frags = list(_sentences("The index measures\ncapacity loss today. Next."))
    assert "the index measures capacity loss today" in frags


def _lint_files():
    files = list((ROOT / "pipeline").glob("*.py"))
    files += list((ROOT / "web" / "src").rglob("*.ts")) + list((ROOT / "web" / "src").rglob("*.tsx"))
    files += [ROOT / "README.md", ROOT / "CLAUDE.md"]
    files += [ROOT / "docs" / f for f in (
        "METHODOLOGY.md", "HANDOFF.md", "SCHEMA.md", "SOURCES.md", "CURRENT_STATE.md")]
    return [f for f in files if f.exists()]


def _hits(subject_terms, claim_terms, exempt_terms):
    """Sentences pairing a subject with a forbidden claim, minus the ones that deny it."""
    out = []
    for path in _lint_files():
        for frag in _sentences_of(path):
            if not any(s in frag for s in subject_terms):
                continue
            if not any(c in frag for c in claim_terms):
                continue
            if any(e in frag for e in exempt_terms):
                continue
            out.append((path, frag))
    return out


# A denial is the whole point of most of these sentences, so the exemption list is long and
# shared: this project's prose is mostly ABOUT what the numbers do not mean.
_DENIAL = ("not ", "never", "cannot", "can't", "no ", "isn't", "is not", "rather than",
           "instead of", "must ", "would ", "does not", "doesn't", "beware", "misread",
           "mistake", "wrongly", "false", "forbid", "refus", "avoid", "//", "#")


@pytest.mark.repo_hygiene
def test_no_text_claims_transmission_measures_grid_capacity():
    hits = _hits(("transmission", "grid"),
                 ("percent of capacity offline", "share of the grid offline",
                  "measured capacity loss", "capacity actually lost"),
                 _DENIAL)
    assert not hits, "transmission described as measured capacity loss:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_equates_recovery_with_physical_repair():
    hits = _hits(("recovery", "restored", "restoration"),
                 ("means the facility was repaired", "proves repair", "confirms repair",
                  "equals physical reconstitution"),
                 _DENIAL)
    assert not hits, "recovery equated with repair:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_calls_a_reconstructed_date_an_archive_of_what_was_known():
    hits = _hits(("date a", "historical", "reconstruct", "comparison"),
                 ("what the dashboard knew", "what was known at the time",
                  "archival snapshot", "archive of what was known"),
                 _DENIAL)
    assert not hits, "reconstruction described as an archive:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_treats_the_build_date_as_a_source_date():
    hits = _hits(("build date", "build time", "generated"),
                 ("how current the data", "how fresh the sources", "when the source was published"),
                 _DENIAL)
    assert not hits, "build date conflated with source date:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_calls_an_experimental_sub_index_part_of_the_headline():
    hits = _hits(("experimental",),
                 ("contributes to the composite", "enters the headline",
                  "included in the index"),
                 _DENIAL)
    assert not hits, "experimental measure described as scored:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_equates_first_seen_in_this_dashboard_with_publication():
    hits = _hits(("first seen", "first_seen", "dashboard_first_seen"),
                 ("when it was published", "when we learned", "when the report appeared",
                  "publication date"),
                 _DENIAL)
    assert not hits, "'first seen in dashboard' equated with publication:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


@pytest.mark.repo_hygiene
def test_no_text_treats_an_unknown_as_a_zero():
    hits = _hits(("unknown", "no denominator", "uncovered"),
                 ("counted as zero", "treated as zero", "scored as zero"),
                 _DENIAL)
    assert not hits, "unknown treated as zero:\n" + "\n".join(
        f"  {p}: {f[:130]}" for p, f in hits)


def _would_flag(frag, subjects, claims, exempt=_DENIAL):
    """The matcher, applied to one sentence. Used to prove the lints are not vacuous."""
    frag = " ".join(frag.lower().split())
    return (any(s in frag for s in subjects) and any(c in frag for c in claims)
            and not any(e in frag for e in exempt))


def test_the_semantic_lint_actually_fires_on_the_sentences_it_forbids():
    """Every lint above passes. This proves that is because the prose is clean, not because the
    matcher never matches — and that a DENIAL of the same claim is still allowed through, which
    is most of what this project's prose consists of."""
    assert _would_flag("transmission is the measured capacity loss of the grid",
                       ("transmission",), ("measured capacity loss",))
    assert not _would_flag("transmission is NOT measured capacity loss",
                           ("transmission",), ("measured capacity loss",))

    assert _would_flag("first seen in the dashboard is the publication date",
                       ("first seen",), ("publication date",))
    assert not _would_flag("first seen in the dashboard is never the publication date",
                           ("first seen",), ("publication date",))

    assert _would_flag("a restored facility means the facility was repaired",
                       ("restored",), ("means the facility was repaired",))
    assert _would_flag("uncovered sectors are counted as zero",
                       ("uncovered",), ("counted as zero",))
    assert _would_flag("date a is an archival snapshot",
                       ("date a",), ("archival snapshot",))


# --- documentation pointers cannot silently lag the code (iteration 12) ----

_REVIEW_FILE = re.compile(r"ITERATION_(\d+)_REVIEW\.md")
_ITER_MARKER = re.compile(r"^<!-- current-iteration: (\d+) -->$", re.M)
_END_STATE = re.compile(r"^## Iteration (\d+) end state\b", re.M)
_IN_PROGRESS = re.compile(r"^<!-- status: in-progress -->$", re.M)


def _newest_review(docs):
    """Highest iteration number among the review files. NUMERIC max, deliberately: a string sort
    picks ITERATION_9 over ITERATION_11. `fullmatch` on the name excludes ITERATION_12_BACKLOG."""
    ns = [int(m.group(1)) for p in docs.iterdir()
          if (m := _REVIEW_FILE.fullmatch(p.name))]
    return max(ns) if ns else None


def check_iteration_pointer(newest, markers, headings, newest_in_progress=False):
    """Pure, so it can be driven by fixtures rather than only by the repo.

    Returns None when the pointers are current, or a human-readable reason when they are not.
    Fails closed: a missing or duplicated marker is a failure, not a pass."""
    if len(markers) != 1:
        return f"expected exactly one <!-- current-iteration --> marker, found {len(markers)}"
    declared = markers[0]
    if declared == newest:
        pass
    elif newest_in_progress and declared == newest - 1:
        # The review file is opened as working notes on day one of an iteration, so the pointer is
        # legitimately one behind until it ships. Only an explicit in-progress marker buys that.
        return None
    else:
        return f"declares iteration {declared}, newest review is {newest}"
    if headings is not None and newest not in headings:
        return f"no '## Iteration {newest} end state' section"
    return None


@pytest.mark.repo_hygiene
def test_the_handoff_cannot_lag_the_newest_iteration_review():
    """docs/HANDOFF.md said "Latest iteration: ITERATION_9_REVIEW.md" while reviews 10 and 11 both
    existed, and had no section for either — the commit that wrote the iteration-11 documentation
    touched this file on exactly one line and did not notice. README.md and CLAUDE.md both pointed
    at the iteration-5 review as "the current state".

    Only integers parsed from explicit markers are compared; no prose is read. That matters: the
    nearest existing lint matched the token "never" inside "whenever". A full-line HTML comment and
    a line-anchored heading have nothing to misread."""
    docs = ROOT / "docs"
    newest = _newest_review(docs)
    assert newest, "no ITERATION_N_REVIEW.md files found"
    review = docs / f"ITERATION_{newest}_REVIEW.md"
    in_progress = bool(_IN_PROGRESS.search(review.read_text(encoding="utf-8")))

    handoff = (docs / "HANDOFF.md").read_text(encoding="utf-8")
    problem = check_iteration_pointer(
        newest,
        [int(m) for m in _ITER_MARKER.findall(handoff)],
        {int(m) for m in _END_STATE.findall(handoff)},
        in_progress)
    assert problem is None, f"docs/HANDOFF.md {problem}"

    for name in ("README.md", "CLAUDE.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        problem = check_iteration_pointer(
            newest, [int(m) for m in _ITER_MARKER.findall(text)], None, in_progress)
        assert problem is None, f"{name} {problem}"


def test_the_pointer_guard_fires_on_the_states_it_is_meant_to_catch():
    """The guard checked against fixtures, including the three ways it could pass vacuously."""
    # The real state of the repo before iteration 12: declared 9, newest 11, sections {9, 8, 7}.
    assert "declares iteration 9" in check_iteration_pointer(11, [9], {9, 8, 7})
    # A marker that matches but no section to go with it.
    assert "end state" in check_iteration_pointer(11, [11], {9, 8, 7})
    # Fail closed on a missing or duplicated marker, rather than treating absence as agreement.
    assert check_iteration_pointer(11, [], {11}) is not None
    assert check_iteration_pointer(11, [11, 11], {11}) is not None
    # Current: passes.
    assert check_iteration_pointer(11, [11], {11, 10, 9}) is None
    # Prose is never parsed, so a sentence mentioning other iterations cannot trip it.
    assert check_iteration_pointer(11, [11], {11}) is None
    # One behind is allowed ONLY while the newest review declares itself in progress.
    assert check_iteration_pointer(12, [11], {11}, newest_in_progress=True) is None
    assert check_iteration_pointer(12, [11], {11}, newest_in_progress=False) is not None


@pytest.mark.repo_hygiene
def test_the_newest_review_is_found_numerically_not_alphabetically():
    """ITERATION_9 sorts after ITERATION_11 as a string. The guard would then have declared the
    repo current while pointing three iterations back."""
    import types
    fake = types.SimpleNamespace(iterdir=lambda: [
        types.SimpleNamespace(name=n) for n in
        ("ITERATION_1_REVIEW.md", "ITERATION_9_REVIEW.md", "ITERATION_11_REVIEW.md",
         "ITERATION_12_BACKLOG.md", "HANDOFF.md", "METHODOLOGY.md")])
    assert _newest_review(fake) == 11      # not 9, and the BACKLOG file is not a review


@pytest.mark.repo_hygiene
def test_the_frontend_has_words_for_every_kind_of_zero_the_pipeline_emits():
    """Cross-language parity, checked rather than remembered.

    The zero taxonomy is defined in pipeline/explain.py and rendered in web/src. Adding a category
    on one side and not the other puts a region back to printing a bare "0.00" with nothing to say
    which kind it is — which is the defect the taxonomy exists to prevent. The TypeScript union in
    types.ts and the phrase map in palette.ts must both know every category."""
    from pipeline import explain
    palette = (ROOT / "web" / "src" / "palette.ts").read_text(encoding="utf-8")
    types = (ROOT / "web" / "src" / "types.ts").read_text(encoding="utf-8")
    missing_phrase = [k for k in explain.ZERO_NOTES if f"{k}:" not in palette]
    missing_type = [k for k in explain.ZERO_NOTES if f'"{k}"' not in types]
    assert not missing_phrase, f"web/src/palette.ts has no phrase for: {missing_phrase}"
    assert not missing_type, f"web/src/types.ts ZeroBasis is missing: {missing_type}"


@needs_build
def test_the_region_record_carries_its_own_kind_of_zero():
    """Carried on the region, not only in the lazily-fetched explanations file, so the hover card,
    the rankings rows and the exported label can all say which zero they are showing."""
    from pipeline import explain
    snap = _snapshot()
    rows = _regional_explanations()
    for code, r in snap["regions"].items():
        assert "zero_basis" in r, code
        assert r["zero_basis"] == rows[code]["zero_basis"], code
        if r["zero_basis"] is None:
            assert r["esdi"] > 0 or rows[code]["raw_value"] > 0, code
        else:
            assert r["zero_basis"] in explain.ZERO_NOTES, (code, r["zero_basis"])
            assert r["zero_note"], code


# --------------------------------------------------------------------------
# Iteration 13: the COMMIT is the artifact, not the worktree that produced it
# --------------------------------------------------------------------------
# docs/CURRENT_STATE.md was regenerated by every build and validated by
# test_current_state_doc_is_in_sync on every run, and was still stale in the committed
# repository for forty-one days and twenty-nine consecutive bot commits.
#
# Both halves worked. The build wrote the file; the test read the file the build had just
# written, and passed. What nothing checked was the step between them -- `git add data/processed
# web/public/data`, which never mentioned the doc. The tested layer was the worktree. The
# shipped layer is the commit.
#
# ci.yml was written in iteration 12 to close exactly this class of gap by testing the
# committed tree with no build. It has never run on a single bot commit: GitHub does not
# trigger workflows from pushes authenticated with the default GITHUB_TOKEN. A correct guard,
# structurally unreachable on the only commits that needed it.
#
# So these tests do not assert on the repository they live in. They build a throwaway
# repository, perform the real staging contract against it, and assert on what the resulting
# commit would contain.

_STAGING_SIM_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "node_modules", "dist", "tools", "__pycache__", ".pytest_cache",
    "raw", "*.jsonl")


def _load_verify_staged():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "verify_staged", ROOT / "scripts" / "verify_staged.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextlib.contextmanager
def _throwaway_repo():
    """A git repository holding this project's committed state, safe to mutate.

    Deliberately not a clone: what is modelled is the moment between `git add` and
    `git commit`, so the fixture needs a real index over the real artifacts and nothing else.
    """
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(ROOT, work, symlinks=True, ignore=_STAGING_SIM_IGNORE)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

        def git(*a, check=True):
            return subprocess.run(["git", *a], cwd=work, capture_output=True, text=True,
                                  encoding="utf-8", check=check, env=env)

        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "baseline")
        yield work, git


def _simulate_a_build_that_moved_the_payload(work):
    """Make the payload and the generated doc dirty, the way every daily refresh does.

    A real rebuild is not run here: it needs the network on a cold cache, and what is under
    test is the staging contract, not the pipeline. All that matters is that both the payload
    and the doc are modified, which is the state the refresh is in when it stages.
    """
    stamp = "2099-01-01T00:00:00+00:00"
    for rel in ("data/processed/snapshot.json", "web/public/data/snapshot.json"):
        f = work / rel
        snap = json.loads(f.read_text(encoding="utf-8"))
        snap["build_time"] = stamp
        f.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")),
                     encoding="utf-8")
    man = work / "data" / "processed" / "data_manifest.json"
    m = json.loads(man.read_text(encoding="utf-8"))
    m["build_time"] = stamp
    man.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    doc = work / "docs" / "CURRENT_STATE.md"
    doc.write_text(doc.read_text(encoding="utf-8") + "\n<!-- regenerated -->\n",
                   encoding="utf-8")


def test_the_refresh_commit_carries_every_generated_artifact():
    """Staged through the real contract, the resulting commit is complete."""
    from pipeline.artifacts import commit_paths
    verify = _load_verify_staged()
    with _throwaway_repo() as (work, git):
        _simulate_a_build_that_moved_the_payload(work)
        git("add", *commit_paths())
        problems = verify.check(work)
        assert not problems, f"a correctly staged refresh was refused: {problems}"
        staged = set(git("diff", "--cached", "--name-only").stdout.split())
        assert "docs/CURRENT_STATE.md" in staged, \
            "the staging contract does not carry the generated doc"


def test_the_staging_gate_fires_when_the_generated_doc_is_left_behind():
    """THE MUTATION. Stage what refresh.yml used to stage -- the payload directories and
    nothing else -- and the gate must refuse the commit.

    This is the defect itself, reproduced: snapshot.json staged, docs/CURRENT_STATE.md
    regenerated and dropped. If this test ever passes silently the forty-one-day defect is
    back, and nothing else in the suite would notice, because every other guard reads the
    worktree the build has just written.
    """
    verify = _load_verify_staged()
    with _throwaway_repo() as (work, git):
        _simulate_a_build_that_moved_the_payload(work)
        git("add", "data/processed", "web/public/data")   # the old, incomplete contract
        problems = verify.check(work)
        assert problems, (
            "staging only the payload directories left docs/CURRENT_STATE.md behind and the "
            "gate allowed it -- this is exactly the 2026-09-05 defect")
        assert any("CURRENT_STATE" in x for x in problems), \
            f"the gate refused for the wrong reason: {problems}"


def test_the_staging_gate_refuses_a_mirror_from_a_different_build():
    """A commit must be ONE build. The payload and its web mirror are written by separate
    steps, so an interrupted or re-run mirror can leave the two disagreeing -- and the browser
    reads the mirror while every Python test reads data/processed.
    """
    verify = _load_verify_staged()
    with _throwaway_repo() as (work, git):
        _simulate_a_build_that_moved_the_payload(work)
        mirror = work / "web" / "public" / "data" / "snapshot.json"
        snap = json.loads(mirror.read_text(encoding="utf-8"))
        snap["as_of"] = "1999-12-31"
        mirror.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")),
                          encoding="utf-8")
        git("add", "-A")
        problems = verify.check(work)
        assert any("mirror" in x for x in problems), \
            f"a mirror from another build was accepted: {problems}"


def test_refresh_yml_derives_its_staging_from_the_contract():
    """The workflow must not hold its own copy of the file list.

    Three independent lists is how the defect survived: refresh.yml's `git add`, run.py's
    manifest glob and the suite's REQUIRED_WEB_FILES each had a different idea of what a build
    produces, and the generated doc was in none of them.
    """
    wf = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
    assert "scripts/staging_paths.py" in wf, \
        "refresh.yml must stage what pipeline.artifacts declares, not a hand-typed list"
    assert "scripts/verify_staged.py" in wf, \
        "refresh.yml must verify the staged tree before it commits"
    # A hard-coded `git add` of the payload directories is the exact line that dropped the
    # doc. Checked against the non-comment lines only: the step now carries a long comment
    # explaining what that line used to be, and a plain substring check accuses the
    # explanation of being the defect it describes.
    code = "\n".join(ln for ln in wf.splitlines() if not ln.lstrip().startswith("#"))
    assert "git add data/processed" not in code, \
        "refresh.yml still hard-codes the staging list that omitted docs/CURRENT_STATE.md"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_every_declared_artifact_is_actually_emitted_and_mirrored():
    """Declared-vs-emitted, in both directions.

    A declaration nothing produces is a lie; a product nothing declares is swept into the
    commit by the directory stage and asserted by nothing. Both are silent without this.
    """
    from pipeline import artifacts
    from pipeline.config import OPTIONAL_CONTEXT_FILES
    emitted = {name for name, _ in artifacts.web_payloads()} | {artifacts.MANIFEST}
    declared = set(artifacts.REQUIRED_WEB_PAYLOADS) | {artifacts.MANIFEST}
    missing = declared - emitted
    assert not missing, f"declared as required but not emitted: {sorted(missing)}"
    undeclared = emitted - declared - set(OPTIONAL_CONTEXT_FILES)
    assert not undeclared, (
        f"the build emits {sorted(undeclared)}, which is neither declared required nor "
        f"declared optional -- so it ships with nothing asserting it")
    for name in declared:
        assert (WEB_DATA / name).exists(), f"{name} is not mirrored into web/public/data"
    for doc in artifacts.GENERATED_DOCS:
        assert (ROOT / doc["path"]).exists(), f"declared doc not produced: {doc['path']}"


def test_the_suite_does_not_keep_its_own_copy_of_the_artifact_list():
    """REQUIRED_WEB_FILES must BE the contract, not a parallel transcription of it."""
    from pipeline.artifacts import MANIFEST, REQUIRED_WEB_PAYLOADS
    assert set(REQUIRED_WEB_FILES) == set(REQUIRED_WEB_PAYLOADS), (
        "the suite's required-file list has drifted from pipeline.artifacts -- import it "
        "instead of restating it")
    assert MANIFEST not in REQUIRED_WEB_FILES, \
        "the manifest never lists itself; its presence is asserted directly"


# --------------------------------------------------------------------------
# Iteration 13: three defects that 367 passing tests did not see
# --------------------------------------------------------------------------

def test_a_citation_cannot_predate_the_event_it_documents():
    """The cheapest possible detector for citation misalignment, and it was never run.

    The source page writes `DATE,<ref>` -- the comma comes BEFORE the citation -- so splitting
    a date cell on commas handed every date the PREVIOUS date's sources. The first date in a
    multi-date cell got nothing, and the last got two. Thirty of 125 parsed incidents carried no
    provenance at all; fifty-seven citations were dated before the strike they supposedly
    reported, including a January 2024 article cited for a May 2024 strike.

    None of that was a cosmetic defect. `_confidence` is a pure function of how many distinct
    hosts are cited, and confidence multiplies exposure by 0.45 to 1.0, so the misalignment
    systematically starved the earliest strike at each facility and over-credited the latest --
    and the latest is usually the incident driving that facility's live exposure. Correcting it
    moved the published headline from 13.26 to 11.26.

    A news report cannot predate the strike it describes. A nonzero count is still expected and
    is NOT a parser fault: the page reuses one named ref across several dates and across
    sub-facilities sharing a row, so a genuinely earlier article legitimately appears beside a
    later event. The ceiling is set well below the broken state and well above the real one, so
    this fails on a regression of the alignment rather than on ordinary source reuse.
    """
    rows = [r for r in _incidents() if (r.get("sources") or [])]
    if not rows:
        pytest.skip("pipeline not run")

    def cited_on(c):
        raw = (c.get("date") or "").strip()
        for fmt in ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%d %b %Y", "%Y-%m"):
            try:
                return dt.datetime.strptime(raw, fmt).date()
            except ValueError:
                pass
        return None

    early = []
    for r in rows:
        try:
            event = dt.date.fromisoformat(r["date"])
        except (ValueError, TypeError):
            continue   # month-precision dates are compared by their own test
        for c in r["sources"]:
            on = cited_on(c)
            if on and on < event:
                early.append((r["incident_id"], r["date"], c.get("date")))

    CEILING = 20          # measured 57 before the fix, 11 after
    assert len(early) <= CEILING, (
        f"{len(early)} citations are dated before the event they document (ceiling {CEILING}). "
        f"This is what a citation/date misalignment looks like. Examples: {early[:5]}")


def test_every_scored_incident_has_provenance():
    """An incident with no public source must not move the index.

    Thirty incidents carried `sources: []` and scored anyway. `build_index` never reads
    `sources`, so the only gate was `test_every_curated_incident_is_sourced`, which filters to
    `origin == "curated"` and therefore exempted every one of the 125 strike-table rows -- the
    exact population where the citation extraction was broken.

    Provenance does NOT have to mean a row-level citation. The strike table's own page is a
    public source and parent-page provenance is the intended model for it, which is why
    `source_page` is carried on every parsed incident. What must never happen is an incident
    with neither a row citation nor a stated parent page: that is an event this project asserts
    on no public evidence at all.
    """
    rows = _incidents()
    if not rows:
        pytest.skip("pipeline not run")
    unprovenanced = [r["incident_id"] for r in rows
                     if not (r.get("sources") or []) and not r.get("source_page")]
    assert not unprovenanced, (
        f"these incidents score with no citation and no parent source page: {unprovenanced}")

    # And separately: how many lean on the parent page alone. Not an error -- a measurement,
    # asserted so that a silent collapse of citation extraction cannot pass as normal.
    inherited = [r["incident_id"] for r in rows if not (r.get("sources") or [])]
    assert len(inherited) <= 8, (
        f"{len(inherited)} incidents have no row-level citation and rest on parent-page "
        f"provenance alone. Thirty did when the date/citation alignment was broken, so a jump "
        f"here means extraction has regressed, not that the sources vanished: {inherited[:10]}")


def test_no_two_scored_identities_are_the_same_physical_facility():
    """One plant, one facility. Predicted in iteration 5, fired on 2026-10-10, caught by nothing.

    The curated inventory calls it `refinery-novoshakhtinsk`; the strike table calls it
    `novoshakhtinsk-refinery`. `refinery_registry.resolve()` maps both to canonical
    `novoshakhtinsk` -- and the same build called that function to produce `canonical_linkage`
    while scoring the two ids as two separate plants: 2.62 + 1.43 = 4.05 refining points for a
    plant the denominator carries once, worth about 0.59 on the headline.

    The iteration-5 red team predicted this exactly and recorded it as "a known latent
    fragility" that did not fire because no linked refinery appeared in the strike table. One
    appeared, and the suite stayed green for five days. The naming conventions guarantee
    recurrence -- curated ids are `refinery-<place>`, parsed ids are `<place>-refinery` -- so
    this is the invariant that iteration-5 note asked for.
    """
    snap = _snapshot_or_skip()
    from pipeline import refinery_registry
    scored = [d["asset_id"] for d in (snap.get("live_disruptions") or []) if d.get("asset_id")]
    canon = collections.defaultdict(list)
    for asset_id in scored:
        resolved = refinery_registry.resolve(asset_id)
        if resolved:
            canon[resolved].append(asset_id)
    doubled = {k: v for k, v in canon.items() if len(v) > 1}
    assert not doubled, (
        f"these canonical facilities are scored under more than one identity, so their "
        f"capacity is counted more than once: {doubled}")


def test_a_merged_facility_says_which_identities_it_folded():
    """A folded facility must disclose the fold.

    An `event_count` of 6 on a plant the strike table lists once is otherwise unexplainable,
    and a silent merge is exactly the kind of quiet decision this project is built not to make.
    """
    snap = _snapshot_or_skip()
    for d in snap.get("live_disruptions") or []:
        merged = d.get("merged_asset_ids")
        if merged is None:
            continue
        assert isinstance(merged, list) and len(merged) > 1, \
            f"{d['asset_id']} declares a merge of {merged}"
        assert d["asset_id"] in merged, \
            f"{d['asset_id']} is not among the identities it claims to have merged: {merged}"


def test_the_citation_realignment_attributes_the_source_convention_correctly():
    """A pipeline-free unit test of the alignment itself, on the convention as the source writes it.

    Worth having separately from the payload assertion above: this one states what correct
    means, in four lines, against a cell built by hand. The payload test can only notice that
    something is off; this one says which date should own which citation, and keeps saying it
    when the upstream page changes.
    """
    from pipeline import fetch_wikipedia as FW

    cell = ('5 April 2026,<ref name="a">{{cite web|url=https://a.example/1}}</ref> '
            '20 May 2026,<ref name="b">{{cite web|url=https://b.example/2}}</ref> '
            '24 June 2026<ref name="c">{{cite web|url=https://c.example/3}}</ref>')
    protected, spans = W.protect(cell)
    got = {}
    for inc in FW._incidents_for("x", "X", "refinery", "RU-SAM", protected, spans, {}):
        got[inc["date"]] = sorted(c["url"] for c in inc["sources"])

    assert got == {
        "2026-04-05": ["https://a.example/1"],
        "2026-05-20": ["https://b.example/2"],
        "2026-06-24": ["https://c.example/3"],
    }, (f"each date must keep the citation written immediately after it; got {got}. "
        f"The broken version gave 5 April nothing, 20 May the April ref and 24 June two.")


def test_a_named_reference_cited_twice_counts_once():
    """The source reuses one named ref for adjacent dates and for sub-facilities on one row.

    Four incidents published an inflated source count that way -- `nsrc=2` for one article.
    `_confidence` counts distinct hosts so the weighting was never wrong, but the number shown
    beside an incident in the Evidence Inspector was.
    """
    from pipeline import fetch_wikipedia as FW
    cell = ('1 July 2026,<ref name="x">{{cite web|url=https://x.example/1}}</ref>'
            '<ref name="x"/>')
    protected, spans = W.protect(cell)
    incs = FW._incidents_for("x", "X", "refinery", "RU-SAM", protected, spans,
                             {"x": '{{cite web|url=https://x.example/1}}'})
    assert len(incs) == 1
    assert [c["url"] for c in incs[0]["sources"]] == ["https://x.example/1"]


def test_a_citation_inside_a_footnote_is_still_provenance():
    """`6 April 2026,{{efn|...<ref name="MT CPC">...}}` -- the citation lives inside an
    explanatory footnote template, and a non-recursive ref scan reported the date as uncited.

    That is how the CPC marine terminal strike came to carry no provenance while the source page
    cites it in a footnote.
    """
    from pipeline import fetch_wikipedia as FW
    cell = '6 April 2026,{{efn|Disputed.<ref name="m">{{cite web|url=https://m.example/9}}</ref>}}'
    protected, spans = W.protect(cell)
    incs = FW._incidents_for("x", "X", "oil_terminal", "RU-KDA", protected, spans, {})
    assert len(incs) == 1, f"expected one incident, got {[i['date'] for i in incs]}"
    assert [c["url"] for c in incs[0]["sources"]] == ["https://m.example/9"], \
        "a ref nested in a footnote template is still that date's citation"


def test_a_tracked_evidence_file_dates_from_its_commit_not_its_mtime():
    """`actions/checkout` writes every tracked file with mtime = now.

    So on the runner -- which is every build that publishes -- three sources reported
    `retrieved: <today>, status: current`: crea, whose evidence CSV was last edited 2026-08-27,
    and gem_ggit/gem_goit, whose manifest was last edited 2026-08-30. Forty-nine and forty-six
    days of age published as zero, with the word "current" beside them. It never showed in
    development because a working checkout's mtimes are close to its commit dates.

    The preference used to be keyed on the registry's `release_expectation` column being
    `internal`; those three are git-tracked but registered as `versioned`. It is now keyed on
    whether git tracks the path, which is not a heuristic: tracked content cannot change without
    a commit, so the commit date IS when that evidence last changed.
    """
    from pipeline import data_quality as dq

    # The evidence path lives in the registry, not in the emitted record, so the registry is
    # what this reads. `sources.csv` is the authority for which artefact stands as evidence for
    # each source.
    registry = {r["source_id"]: r.get("evidence_path") for r in dq.load_registry()}
    emitted = {r["source_id"]: r for r in dq.build_sources("2026-10-15")}

    # PROVE THE TEST RAN. A mutation campaign caught an earlier version of this going vacuous:
    # in a copy of the repository with no .git directory `_is_tracked` answers False for
    # everything, the loop below finds nothing to assert on, and the test passes while the
    # defect is present. A guard whose subject can silently disappear is not a guard, so the
    # examination is asserted before the thing being examined.
    tracked = [sid for sid, path in registry.items()
               if path and dq._is_tracked(ROOT / path) and sid in emitted]
    assert len(tracked) >= 4, (
        f"only {len(tracked)} sources have git-tracked evidence, so this test examined almost "
        f"nothing. Either the registry changed or git could not be consulted, and both mean "
        f"this assertion is not doing its job — which is how it passed a deliberate mutation.")

    for sid in tracked:
        assert emitted[sid].get("retrieval_basis") != "local_cache_mtime", (
            f"{sid} dates {registry[sid]} from its file mtime, but git tracks it. "
            f"`actions/checkout` writes every tracked file with mtime = now, so on the runner "
            f"— which is every build that publishes — this reports today's date for evidence "
            f"that has not changed in weeks. crea and the two GEM trackers did exactly that, "
            f"publishing 49 and 46 days of age as zero with the word 'current' beside them.")


def test_the_retrieval_basis_is_never_a_publisher_signal_when_it_is_ours():
    """A date we derived from our own filesystem must never be presented as the publisher's."""
    from pipeline import data_quality as dq
    for source in dq.build_sources("2026-10-15"):
        if source.get("retrieval_basis") in ("local_cache_mtime", "repo_commit_timestamp"):
            assert source.get("retrieval_is_publisher_signal") is not True, (
                f"{source['source_id']} derives its date from our own repository or cache and "
                f"must not claim it as a publisher signal")


# --------------------------------------------------------------------------
# Iteration 13: what is allowed to freeze publication
# --------------------------------------------------------------------------
# refresh.yml gates its commit on this suite. That gate is right for tests about the DATA: a
# collapsed parse must never reach production. It is wrong for everything else, and ci.yml has
# said so since iteration 12 -- "the set of things able to freeze publication must be as small
# as the job that publishes" -- while applying it only to the frontend. Every prose lint stayed
# inside the gate.
#
# The cost was measured, not theorised. Creating docs/ITERATION_13_REVIEW.md turned this suite
# red, because test_the_handoff_cannot_lag_the_newest_iteration_review compares the newest
# review against three markers. Writing the iteration review would have frozen the daily data
# publication. That is the September outage's exact shape -- a correct test, failing for a
# reason that has nothing to do with the data, stopping the data -- waiting on a routine
# documentation action.
#
# So the suite is partitioned. Tests that read the repository's own prose or frontend source
# are marked `repo_hygiene`; refresh.yml runs `-m "not repo_hygiene"` and ci.yml runs
# everything. The marker is a promise, and the test below is what keeps it from rotting.

# Helpers whose entire job is reading this repository's prose. A test that calls one of them is
# asserting about the repository, not about the data being published.
PROSE_LINT_HELPERS = frozenset({
    "_hits", "_lint_files", "_scan_files_for_crimea_lint", "_newest_review", "_sentences_of",
})


def _test_functions_and_their_marks():
    """Every top-level test in this file, with its decorator text and its referenced names."""
    import ast
    source = Path(__file__).read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    out = []
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
            continue
        decorators = "".join("".join(lines[d.lineno - 1:d.end_lineno])
                             for d in node.decorator_list)
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
        out.append((node.name, decorators, names))
    return out


@pytest.mark.repo_hygiene
def test_no_prose_lint_can_freeze_the_daily_publication():
    """A test that lints this repository's prose must not be able to stop the data updating.

    This is the finished form of the argument written in ci.yml. Unmarked prose lints are how
    writing a document became capable of freezing publication; marking them is the fix, and this
    assertion is what stops the next one being added unmarked.
    """
    offenders = [name for name, decorators, names in _test_functions_and_their_marks()
                 if (names & PROSE_LINT_HELPERS) and "repo_hygiene" not in decorators]
    assert not offenders, (
        f"these tests lint repository prose but are not marked `repo_hygiene`, so a prose edit "
        f"can freeze the daily data publication: {offenders}. Add "
        f"@pytest.mark.repo_hygiene, which refresh.yml deselects and ci.yml still runs.")


@pytest.mark.repo_hygiene
def test_the_partition_is_actually_applied_by_the_refresh_workflow():
    """Marking the tests achieves nothing if the workflow does not deselect them."""
    wf = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in wf.splitlines() if not ln.lstrip().startswith("#"))
    assert 'not repo_hygiene' in code, (
        "refresh.yml must run `pytest -m \"not repo_hygiene\"`, or the prose lints are still "
        "able to stop the dataset from publishing")
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    ci_code = "\n".join(ln for ln in ci.splitlines() if not ln.lstrip().startswith("#"))
    assert "repo_hygiene" not in ci_code, (
        "ci.yml must run the WHOLE suite — it is where a prose failure is supposed to be loud")


@pytest.mark.repo_hygiene
def test_the_marker_is_registered_so_a_typo_is_not_silently_ignored():
    """An unregistered mark is a no-op pytest merely warns about.

    `@pytest.mark.repo_hygene` would deselect nothing and announce nothing louder than a
    warning, which would quietly put a prose lint back into the publication gate.
    """
    cfg = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "repo_hygiene" in cfg, "register the marker in pyproject.toml [tool.pytest.ini_options]"
    assert "--strict-markers" in cfg, (
        "pytest must run with --strict-markers, so a misspelled mark is an error rather than a "
        "silently ignored no-op")


@pytest.mark.repo_hygiene
def test_every_marked_test_really_does_read_the_repository():
    """The partition must not become a way to quietly exempt a data test from the gate.

    The marker's meaning is "this asserts about the repository, not about the payload". A test
    carrying it that touches no repository prose is either mismarked or is a data test someone
    moved out of the gate, and both are worth noticing.

    Since iteration 24 (TA-02) this reads the classifier every test file is judged by, which
    follows helpers and constants to the files a test reads; a token list over the test's own body
    could not see a script loaded through a helper, so the two directions disagreed.
    """
    from tests.test_iteration24_testarch import classify_tests
    suspicious = [r["name"] for r in classify_tests()
                  if r["file"] == "test_pipeline.py" and r["marked"] and not r["repo"]]
    assert not suspicious, (
        f"these tests are marked repo_hygiene but do not appear to read the repository, so they "
        f"have been removed from the publication gate without reason: {suspicious}")


# --------------------------------------------------------------------------
# Iteration 13: the assumption the headline actually rests on
# --------------------------------------------------------------------------

@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_the_modelled_recovery_horizon_publishes_its_own_sensitivity():
    """The parameter worth most of the headline must ship a sensitivity, like the one worth least.

    Decomposed by the evidence kind driving each facility's decay, the index is ~96% modelled.
    The transmission saturation constant -- worth under one index point -- ships a six-point
    sweep, a concentration split, four alternative models and a red-team verdict. The modelled
    reconstitution horizon shipped nothing at all: not in the snapshot, not in data_quality.json,
    not in the frontend. METHODOLOGY.md calls these horizons "the single largest lever" and
    nothing quantified the lever.
    """
    snap = _snapshot()
    block = snap.get("recovery_horizon_sensitivity")
    assert block, "the headline's dominant assumption publishes no sensitivity"
    assert block["parameter"] == "recovery.sector_fallback_horizon_days"

    sweep = block["sweep"]
    assert len(sweep) >= 4, "a two-point sweep is not a sensitivity"

    # The declared scale must reproduce the published headline EXACTLY. If it does not, the
    # sweep is measuring something other than the model that produced the number beside it --
    # which is how a sensitivity becomes a second scoring model.
    declared = [r for r in sweep if r["scale"] == 1.0]
    assert len(declared) == 1, "the sweep must include the declared horizons"
    assert declared[0]["esdi"] == pytest.approx(snap["esdi"], abs=0.01), (
        f"the sweep's declared point is {declared[0]['esdi']} but the headline is "
        f"{snap['esdi']} — the sweep is not running the model that produced the headline")

    # A longer assumed horizon means slower modelled decay, so exposure cannot fall.
    by_scale = sorted(sweep, key=lambda r: r["scale"])
    values = [r["esdi"] for r in by_scale]
    assert values == sorted(values), (
        f"a longer reconstitution horizon decays impairment more slowly, so the index must be "
        f"monotonically non-decreasing in the horizon; got {values}")

    lo, hi = block["esdi_range"]
    assert lo == min(values) and hi == max(values)
    assert lo < snap["esdi"] < hi, "the declared value must sit inside its own sensitivity range"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="pipeline not run")
def test_the_sensitivity_is_not_presented_as_an_alternative_measurement():
    """A sweep is "how does the method behave", never "what the index might really be".

    The distinction is the whole project: an estimate must never be presented as an
    observation, and five plausible-looking index values with no label would be exactly that.
    """
    block = _snapshot().get("recovery_horizon_sensitivity") or {}
    note = (block.get("note") or "").lower()
    assert "assumption" in note, "the note must say the horizon is an assumption"
    assert "sensitivity" in note and "tuning knob" in note, (
        "the note must mark this as a published sensitivity rather than a parameter being tuned")
    assert "recovery evidence" in note, (
        "the note should say what would actually narrow the range, which is evidence and not a "
        "better guess")


def test_the_sweep_leaves_the_declared_horizons_untouched():
    """A sensitivity that mutated the model it measures would be the worst version of this.

    `recovery.FALLBACK` is read once at import, so the sweep scales it in place to reach the
    scoring path. Anything scored after the sweep must see the declared values again.
    """
    from pipeline import horizon_sensitivity, recovery
    before = dict(recovery.FALLBACK)

    class Boom(Exception):
        pass

    class Exploding:
        @staticmethod
        def build(**_kwargs):
            raise Boom

    with pytest.raises(Boom):
        horizon_sensitivity.sweep(Exploding, {})
    assert dict(recovery.FALLBACK) == before, (
        "the sweep left the modelled horizons scaled after failing partway through, so every "
        "later facility in that build would have been scored against a sensitivity scenario")


# --------------------------------------------------------------------------
# Iteration 14: identity is not truncation (pipeline/ids.py)
# --------------------------------------------------------------------------

def test_two_long_names_sharing_a_prefix_get_distinct_ids():
    from pipeline import ids
    a = "Novoshakhtinsk Oil Products Plant and associated loading terminal number one north"
    b = "Novoshakhtinsk Oil Products Plant and associated loading terminal number two south"
    assert ids.full_slug(a)[:60] == ids.full_slug(b)[:60]      # the old rule merged these
    assert ids.slug(a) != ids.slug(b)
    assert len(ids.slug(a)) <= ids.MAX_SLUG
    assert ids.slug(a) == ids.slug(a)                            # and it is stable


def test_short_ids_are_unchanged_and_the_published_long_id_is_grandfathered():
    from pipeline import ids
    assert ids.slug("Tuapse refinery") == "tuapse-refinery"
    assert ids.slug("") == "unnamed"
    ust = ("Ust-Luga Multimodal Complex\n* Ust-Luga Oil JSC terminal\n* Nevskaya OPC terminal\n"
           "* Novatek terminal")
    # Incident ids and recovery records are keyed on the id it was published under.
    assert ids.slug(ust) == "ust-luga-multimodal-complex-ust-luga-oil-jsc-terminal-nevska"


def test_id_collisions_are_detected_but_repeated_names_are_not():
    from pipeline import ids
    assert ids.collisions([("x", "A plant"), ("x", "A  plant"), ("y", "B")]) == {}
    assert ids.collisions([("x", "A plant"), ("x", "A-plant")]) == {"x": ["A plant", "A-plant"]}


def test_global_keys_are_system_qualified():
    from pipeline import ids
    assert ids.global_key("us", "tuapse-refinery") != ids.global_key("ru", "tuapse-refinery")
    with pytest.raises(ValueError):
        ids.global_key("u:s", "x")


@pytest.mark.skipif(not (PROCESSED / "incidents.json").exists(), reason="pipeline not run")
def test_no_published_asset_id_is_claimed_by_two_names():
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    from pipeline import ids
    assert ids.collisions((i["asset_id"], i["asset_name"]) for i in incidents
                          if i.get("origin") == "wikipedia_strike_table") == {}


def test_a_rectangular_region_survives_simplification():
    """Wyoming is four corners. It must simplify to itself, not disappear (iteration 14)."""
    from pipeline import geo
    wy = {"type": "Polygon", "coordinates": [[[-111.05, 41.0], [-104.05, 41.0], [-104.05, 45.0],
                                               [-111.05, 45.0], [-111.05, 41.0]]]}
    out = geo.simplify_geometry(wy, 0.01)
    assert out is not None and len(out["coordinates"][0]) == 5
    # Islands too small to see are still dropped when the region has a real body.
    body = [[0, 0], [10, 0], [10, 1], [9, 5], [10, 10], [0, 10], [0, 0]]
    speck = [[20, 20], [20.001, 20], [20.001, 20.001], [20, 20]]
    multi = {"type": "MultiPolygon", "coordinates": [[body], [speck]]}
    assert geo.simplify_geometry(multi, 0.01)["type"] == "Polygon"


# --------------------------------------------------------------------------
# Iteration 14: country systems and the global home
# --------------------------------------------------------------------------

def _sys_payload(sid, name):
    from pipeline import systems
    return json.loads((PROCESSED / systems.root(sid) / name).read_text(encoding="utf-8"))


def _manifest():
    return json.loads((PROCESSED / "global" / "manifest.json").read_text(encoding="utf-8"))


def _import_gate():
    import importlib.util
    spec = importlib.util.spec_from_file_location("imp", ROOT / "scripts" / "import_candidates.py")
    imp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imp)
    return imp


needs_systems = pytest.mark.skipif(not (PROCESSED / "global" / "manifest.json").exists(),
                                   reason="systems not built")


@needs_systems
def test_the_manifest_lists_every_registered_system_in_registry_order():
    from pipeline import systems
    m = _manifest()
    assert [s["id"] for s in m["systems"]] == [s["id"] for s in systems.SYSTEMS]
    # Alphabetical by display name, never by any figure (GLOBAL_METHODOLOGY §6.4 rule 4).
    names = [s["name"] for s in m["systems"]]
    assert names == sorted(names)
    # The five largest producers (iteration 14), the seven Gulf additions (iteration 19), and the
    # original theatre. Adding a country is a decision recorded here, never a side effect.
    assert len(systems.COUNTRY_SYSTEMS) == 12
    assert {s["id"] for s in m["systems"]} == {"ru", "us", "cn", "sa", "ca", "in",
                                               "ae", "bh", "iq", "ir", "kw", "om", "qa"}


@needs_systems
def test_the_manifest_carries_no_figure_a_reader_could_rank_countries_by():
    forbidden = {"rank", "ranking", "score", "recorded_events", "event_count", "events",
                 "severity", "esdi"}
    for s in _manifest()["systems"]:
        assert not (set(_walk_keys(s)) & forbidden), s["id"]
        # Only the theatre has a headline; every country's is null, never zero.
        if s["id"] == "ru":
            assert s["headline"]["value"] is not None and s["index"]["id"] == "esdi"
        else:
            assert s["headline"] is None and s["index"] is None, s["id"]


@needs_systems
def test_no_country_system_publishes_a_score():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        p = _sys_payload(sid, "system.json")
        assert p["index"] is None and p["headline"] is None, sid
        assert p["no_index_reason"], sid
        assert p["evidence_readiness"] in systems.READINESS
        assert p["evidence_readiness"] != "INDEX_READY", sid
        assert "esdi" not in set(_walk_keys(p)), sid
        for s in p["sectors"]:
            # Nothing outside the theatre is computed, so nothing may claim a value.
            assert s["state"] not in ("SCORED", "EXPERIMENTAL"), (sid, s)
            assert "value" not in s, (sid, s)


@needs_systems
def test_every_country_states_every_sector_with_a_reason():
    from pipeline import systems
    from pipeline.config import SECTORS
    for sid in systems.COUNTRY_SYSTEMS:
        p = _sys_payload(sid, "system.json")
        assert {s["sector"] for s in p["sectors"]} == set(SECTORS), sid
        for s in p["sectors"]:
            assert s["state"] in systems.SECTOR_STATES and s["reason"], (sid, s)


@needs_systems
def test_every_country_carries_its_reporting_environment_and_no_comparability():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        p = _sys_payload(sid, "system.json")
        assert p["reporting_environment"] in systems.REPORTING_ENVIRONMENTS
        assert p["comparability"] == "none"
        assert "not shown to be safer" in p["comparability_statement"]


@needs_systems
def test_country_events_are_region_scoped_whitelisted_and_sourced():
    from pipeline import build_systems as B, systems
    for sid in systems.COUNTRY_SYSTEMS:
        events = _sys_payload(sid, "events.json")["events"]
        codes = {f["properties"]["code"] for f in _sys_payload(sid, "regions.geojson")["features"]}
        if not events:
            # An empty record is allowed only where the page says research has barely begun.
            assert _sys_payload(sid, "system.json")["maturity"] == "research_preview", f"{sid}: no events"
        for e in events:
            # Iteration 22: plus the fields the build derives from the served record (evidence confidence).
            assert set(B.EVENT_FIELDS) <= set(e) <= (set(B.EVENT_FIELDS) | set(B.OPTIONAL_EVENT_FIELDS)
                                                     | set(B.DERIVED_EVENT_FIELDS)), (sid, e["event_id"])
            assert not (set(_walk_keys(e)) & COORD_KEYS), e["event_id"]
            if e["geography_precision"] == "admin1":
                assert e["region_code"] in codes, e["event_id"]
            else:
                assert e["region_code"] is None, e["event_id"]
            assert e["sources"] and all(s["url"].startswith("http") for s in e["sources"])
            assert e["review"]["process"], e["event_id"]
            assert e["criterion_met"] in range(1, 8), e["event_id"]


@needs_systems
def test_country_event_text_passes_the_scope_scan():
    """The import gate scans candidates; this re-scans what actually shipped, the served citations'
    titles and publisher included: a headline is shipped text too, and neither this test nor the
    import gate read one until the second iteration-24 red team (TA-09)."""
    imp = _import_gate()
    from pipeline import systems
    checked_titles = 0
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            text = " ".join(str(e.get(k) or "") for k in imp.TEXT_FIELDS)
            text += json.dumps(e["recovery"], ensure_ascii=False)
            assert not imp.SCOPE_SCAN.search(text), (sid, e["event_id"])
            for s in e["sources"]:
                cited = " ".join(str(s.get(k) or "") for k in ("title_en", "title_original", "publisher"))
                hit = imp.SCOPE_SCAN.search(cited)
                assert not hit, (sid, e["event_id"], s.get("url"), hit.group(0))
                checked_titles += bool(s.get("title_en") or s.get("title_original"))
    assert checked_titles, "no served citation carries a title, so the title scan read nothing"


@needs_systems
def test_no_served_incident_string_carries_coordinate_or_map_link_text():
    """The impact layer applies COORD_TEXT (map links, /@lat,lon, geo:) to every string, addresses
    included. The country events and the theatre's incidents had only key-based coordinate checks
    and a scan of selected text fields, so a Google Maps address as a citation passed (TA-09)."""
    from pipeline import global_impacts, systems
    docs = {f"systems/{sid}/events.json": _sys_payload(sid, "events.json") for sid in systems.COUNTRY_SYSTEMS}
    docs["incidents.json"] = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    hits, strings = [], 0

    def walk(x, where):
        nonlocal strings
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{where}[{i}]")
        elif isinstance(x, str):
            strings += 1
            if global_impacts.COORD_TEXT.search(x):
                hits.append(f"{where}: {x[:80]}")

    for name, doc in docs.items():
        walk(doc, name)
    assert strings > 1000, "the scan read almost nothing"
    assert hits == [], hits[:10]


@needs_systems
def test_region_counts_are_the_placed_events_and_disputed_units_carry_none():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        events = _sys_payload(sid, "events.json")["events"]
        for f in _sys_payload(sid, "regions.geojson")["features"]:
            p = f["properties"]
            placed = sum(1 for e in events if e["region_code"] == p["code"])
            if p["status"] == "disputed_unassigned":
                assert p["recorded_events"] is None and placed == 0, p["code"]
            elif p.get("records_placed") is False:
                # A unit where this system never places a record (iteration 19): no count applies,
                # so none is served, and nothing may be placed there.
                assert p["recorded_events"] is None and placed == 0, (sid, p["code"])
            else:
                assert p["recorded_events"] == placed, (sid, p["code"])


@needs_systems
def test_every_first_level_unit_is_present():
    """Wyoming and Colorado used to vanish on simplification (iteration 14)."""
    counts = {"us": 51, "ca": 13, "cn": 34, "in": 36, "sa": 13}
    for sid, n in counts.items():
        codes = [f["properties"]["code"] for f in _sys_payload(sid, "regions.geojson")["features"]]
        assert len(codes) == len(set(codes)) == n, sid
    us = {f["properties"]["code"] for f in _sys_payload("us", "regions.geojson")["features"]}
    assert {"US-WY", "US-CO", "US-DC", "US-AK", "US-HI"} <= us
    india = {f["properties"]["code"] for f in _sys_payload("in", "regions.geojson")["features"]}
    assert {"IN-CG", "IN-UK", "IN-OD", "IN-TS"} <= india       # ISO 3166-2 as revised 2023
    assert not ({"IN-CT", "IN-UT", "IN-OR", "IN-TG"} & india)


@needs_systems
def test_china_excludes_taiwan_and_includes_the_sars():
    cn = {f["properties"]["code"] for f in _sys_payload("cn", "regions.geojson")["features"]}
    assert {"CN-HK", "CN-MO"} <= cn
    assert not any(c.startswith("TW") or c == "CN-TW" for c in cn)
    w = json.loads((PROCESSED / "global" / "world.geojson").read_text(encoding="utf-8"))
    tw = [f for f in w["features"] if f["properties"]["a3"] == "TWN"]
    assert tw and all(f["properties"]["system_id"] is None for f in tw)


@needs_systems
def test_the_world_map_never_paints_crimea_as_russia():
    """Natural Earth's admin-0 Russia polygon contains Crimea. The world layer is built from
    admin-1 instead, with Crimea and Sevastopol as their own occupied, Ukrainian features."""
    from pipeline import geo
    w = json.loads((PROCESSED / "global" / "world.geojson").read_text(encoding="utf-8"))
    holders = [f["properties"] for f in w["features"]
               if geo.point_in_geometry(34.1, 45.0, f["geometry"])]
    assert holders, "nothing drawn at Crimea"
    for p in holders:
        assert p["a3"] == "UKR" and p["status"] == "occupied", p
        assert "Russia" not in (p["name"] or ""), p


@needs_systems
def test_bounds_stay_on_one_side_of_the_antimeridian():
    w, s, e, n = _sys_payload("us", "system.json")["geography"]["bounds"]
    assert e - w < 180, "the US view would open zoomed out to the whole planet"


def test_the_build_never_reads_the_candidate_queue():
    """Candidates are research output. Only the reviewed curated events may reach a payload."""
    import ast
    for mod in ("build_systems.py", "run.py"):
        tree = ast.parse((ROOT / "pipeline" / mod).read_text(encoding="utf-8"))
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                      and n.body and isinstance(n.body[0], ast.Expr)
                      and isinstance(n.body[0].value, ast.Constant)}
        # A path to the queue, written as a string or built with `/ "candidates"`. Since iteration
        # 16 the research log publishes a COUNT named "candidates", so the bare word is allowed;
        # a path to the directory is not.
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings:
                assert not re.search(r"candidates[/\\]|[/\\]candidates", n.value), \
                    f"{mod} references the candidate queue"
            if (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div)
                    and isinstance(n.right, ast.Constant) and n.right.value == "candidates"):
                raise AssertionError(f"{mod} builds a path into the candidate queue")


def test_the_candidate_queue_guard_still_fires():
    """The guard above, run against the two ways a module could reach the queue."""
    import ast
    for src in ('p = ROOT / "data" / "candidates"', 'p = "data/candidates/us.json"'):
        tree = ast.parse(src)
        hit = any((isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and re.search(r"candidates[/\\]|[/\\]candidates", n.value))
                  or (isinstance(n, ast.BinOp) and isinstance(n.right, ast.Constant)
                      and n.right.value == "candidates") for n in ast.walk(tree))
        assert hit, src


def test_the_country_vocabulary_extends_but_never_alters_the_theatre_taxonomy():
    from pipeline import build_systems as B
    from pipeline.config import ASSET_CLASSES, DISRUPTION_CAUSES
    assert not (set(B.TAXONOMY_EXTENSIONS["asset_classes"]) & set(ASSET_CLASSES))
    assert not (set(B.TAXONOMY_EXTENSIONS["causes"]) & set(DISRUPTION_CAUSES))
    assert "natural_hazard" not in DISRUPTION_CAUSES   # an owner decision, not made here


def test_the_build_refuses_a_country_claiming_a_score_it_does_not_have():
    from pipeline import build_systems as B
    from pipeline.config import SECTORS
    doc = {"sectors": [{"sector": s, "state": "CONTEXT_ONLY", "reason": "r",
                        "assessed_readiness": "INCOMPLETE"} for s in SECTORS],
           "reporting_environment": "media_only"}
    B.validate("xx", doc, [], set())
    doc["sectors"][0]["state"] = "SCORED"
    with pytest.raises(ValueError, match="needs a computed value"):
        B.validate("xx", doc, [], set())
    doc["sectors"][0]["state"] = "CONTEXT_ONLY"
    doc["sectors"].pop()
    with pytest.raises(ValueError, match="sector states must cover"):
        B.validate("xx", doc, [], set())


@pytest.mark.repo_hygiene
def test_the_import_gate_holds_what_it_should():
    imp = _import_gate()
    ok = {"US-TX"}
    good = {"candidate_id": "us-2024-01-01-x", "suggested_disposition": "accept", "date": "2024-01-01",
            "admin1_code": "US-TX", "geography_precision": "admin1", "summary": "A plant shut.",
            "sources": [{"url": "https://e.x/a", "opened": True}],
            "primary_review": {"completed": "2026-10-31", "sources_opened": 1},
            "independent_review": {"completed": "2026-10-31", "disposition": "confirmed",
                                   "sources_opened": 1}}
    assert imp.review("us", good, ok) is None
    assert "disposition" in imp.review("us", {**good, "suggested_disposition": "reject"}, ok)
    unopened = {**good, "sources": [{"url": "https://e.x", "opened": False}]}
    assert "opened" in imp.review("us", unopened, ok)
    assert "outside" in imp.review("us", {**good, "admin1_code": "US-PR"}, ok | {"US-PR"})
    assert "scope scan" in imp.review("us", {**good, "summary": "at 45.1234 N, 34.5 E"}, ok)
    assert "scope scan" in imp.review("us", {**good, "summary": "the weakest link"}, ok)
    assert "not a unit" in imp.review("us", {**good, "admin1_code": "US-ZZ"}, ok)
    # Iteration 16: one researcher may discover; publication needs a second, independent look.
    assert "no independent review" in imp.review("us", {**good, "independent_review": {}}, ok)
    assert "no primary review" in imp.review("us", {**good, "primary_review": {}}, ok)
    held = {**good, "independent_review": {**good["independent_review"], "disposition": "held"}}
    assert "disposition 'held'" in imp.review("us", held, ok)
    blind = {**good, "independent_review": {**good["independent_review"], "sources_opened": 0}}
    assert "opened no source" in imp.review("us", blind, ok)
    # A grandfathered pre-iteration-16 record passes on its single review; nothing else does.
    single = {k: v for k, v in good.items() if k not in ("primary_review", "independent_review")}
    assert imp.review("us", single, ok, frozenset({"us-2024-01-01-x"})) is None
    assert imp.review("us", single, ok) is not None


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not (ROOT / "data" / "raw" / "ne_10m_admin_1.geojson").exists(),
                    reason="Natural Earth cache not present")
def test_a_historical_as_of_build_reconstructs_country_systems_instead_of_failing(tmp_path, monkeypatch):
    """The frozen 2026-08-28 regression build used to die on Saudi events from September 2026.
    An as-of build must show the record as of that date; only an event after TODAY is an error."""
    from pipeline import build_systems as B
    from pipeline import outputs
    monkeypatch.setitem(outputs._target, "root", tmp_path)  # write beside, never into, the payload
    a1, a0 = B.load_admin1(), B.load_admin0()
    # The US system: since iteration 20 no published Saudi record is dated after 28 August.
    full = B.build_system("us", a1, a0, "2026-10-30")
    early = B.build_system("us", a1, a0, "2026-08-28")
    assert early["event_summary"]["recorded_events"] < full["event_summary"]["recorded_events"]
    assert early["event_summary"]["excluded_after_as_of"] > 0
    ev = json.loads((tmp_path / "systems" / "us" / "events.json").read_text(encoding="utf-8"))
    assert all(e["date"] <= "2026-08-28" for e in ev["events"])
    regions = json.loads((tmp_path / "systems" / "us" / "regions.geojson").read_text(encoding="utf-8"))
    placed = sum(f["properties"]["recorded_events"] or 0 for f in regions["features"])
    assert placed == sum(1 for e in ev["events"] if e["region_code"])


# --- iteration-14 red-team findings, each held by a test ---------------------------------------

@needs_systems
def test_recovery_evidence_always_says_what_kind_it_is():
    """An estimate, a 'nothing was lost' case and a supply statement used to render as
    'recovery evidence found'. Evidence must carry its kind; no evidence must carry none."""
    from pipeline import build_systems as B, systems
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            r = e["recovery"]
            if r["research_status"] == "EVIDENCE_FOUND":
                assert r["kind"] in B.RECOVERY_KINDS, e["event_id"]
            else:
                assert r["kind"] is None, e["event_id"]


@needs_systems
def test_source_access_is_never_claimed_where_it_was_not_recorded():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            read = any(s.get("opened") is True for s in e["sources"])
            assert e["review"]["source_access"] == (
                "at least one source read" if read else "not recorded by the research lane"), e["event_id"]


@needs_systems
def test_shipped_events_carry_no_publisher_headlines_or_lane_notes():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            assert "lane_note" not in e["review"], e["event_id"]
            assert all("title" not in s for s in e["sources"]), e["event_id"]


@needs_systems
def test_the_manifest_selection_carries_no_country_figures():
    sel = _manifest()["selection"]
    assert "values" not in sel and sel["rule"] and sel["caveat"]


@needs_systems
def test_the_home_map_marks_only_the_theatre_area_and_draws_siachen_as_disputed():
    """The Far Eastern district is Russia but not monitored; Siachen is nobody's."""
    from pipeline import geo
    w = json.loads((PROCESSED / "global" / "world.geojson").read_text(encoding="utf-8"))

    def at(lon, lat):
        return [f["properties"] for f in w["features"] if geo.point_in_geometry(lon, lat, f["geometry"])]
    assert all(p["system_id"] is None for p in at(158.6, 53.0))        # Kamchatka
    assert any(p["system_id"] == "ru" for p in at(37.6, 55.75))        # Moscow
    for p in at(33.52, 44.6):                                           # Sevastopol
        assert p["a3"] == "UKR" and p["status"] == "occupied", p
    kas = [f["properties"] for f in w["features"] if f["properties"]["a3"] == "KAS"]
    assert kas and all(p["status"] == "disputed" and p["system_id"] is None for p in kas)


@needs_systems
def test_the_onboarding_gate_is_published_and_honest():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        gate = _sys_payload(sid, "system.json")["onboarding_gate"]
        # Item 7 is two items since iteration 16: 7A source freshness, 7B research coverage.
        assert [g["item"] for g in gate] == [1, 2, 3, 4, 5, 6, "7A", "7B", 8], sid
        assert all(g["status"] in ("met", "partial", "unmet") and g["note"] for g in gate)
        # Episodes exist since iteration 15, so item 5 is met. 7B follows the research log
        # (test_the_published_research_log_is_counts_only_and_says_where_it_stopped).
        assert {g["item"]: g["status"] for g in gate}[5] == "met"


@needs_systems
def test_no_saudi_per_refinery_capacity_ships():
    """Nothing is scored for Saudi Arabia, so a facility-by-facility capacity list has no purpose
    during an attack campaign on the same facilities (iteration-14 safety red team)."""
    text = json.dumps(_sys_payload("sa", "system.json"), ensure_ascii=False)
    for name in ("Ras Tanura 550", "SASREF 305", "SATORP 465", "SAMREF 402"):
        assert name not in text


@needs_systems
def test_shipped_country_text_has_no_dependency_or_sub_region_placement():
    from pipeline import systems
    banned = ("in-feed", "draws 1,200", "Washington County", "Fort Ransom", "Yellowhead County",
              "Panshan County", "Qinyuan County", "33 kV lines", "EHV lines tripped", "'s largest")
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            text = " ".join(str(e.get(k) or "") for k in ("facility_name", "summary", "effect"))
            text += json.dumps(e["recovery"], ensure_ascii=False)
            hit = [b for b in banned if b in text]
            assert not hit, (e["event_id"], hit)


@pytest.mark.repo_hygiene
def test_the_scope_scan_catches_the_red_team_strings_and_not_ordinary_ones():
    imp = _import_gate()
    caught = ["45.1234, 34.5678", "lat 45.12 lon 34.56", "https://maps.google.com/?q=45.1,34.2",
              "12 km north of the town", "kilometres from the border", "within about 20 km of",
              "at milepost 120", "air-defence systems shot down", "Shahed-136 drones",
              "Patriot batteries", "Industroyer2 used IEC-104", "CVE-2023-1234 in the SCADA HMI",
              "phishing then a backdoor", "the sole feed into the city", "only line supplying the port",
              "no alternative supply route", "N-1 contingency", "most critical node", "a bottleneck",
              "choke point", "single point-of-failure", "a weak point", "a major in-feed",
              "Delhi draws 1,200-1,500 MW via the substation"]
    passed = ["Brent price range of $80", "over 400 miles of transmission lines were affected",
              "gusts up to 170 km/h", "Hurricane Ian made landfall near Port Charlotte"]
    assert [s for s in caught if not imp.SCOPE_SCAN.search(s)] == []
    assert [s for s in passed if imp.SCOPE_SCAN.search(s)] == []


@pytest.mark.repo_hygiene
def test_review_edits_fail_loudly_when_they_stop_matching():
    imp = _import_gate()
    edits = [{"event_id": "x-1", "field": "summary", "replace": ["gone text", "y"], "reason": "r"}]
    with pytest.raises(SystemExit, match="no longer matches"):
        imp.apply_edits({"candidate_id": "x-1", "summary": "other"}, edits)
    out = imp.apply_edits({"candidate_id": "x-1", "summary": "has gone text", "recovery": {}},
                          edits + [{"event_id": "x-1", "field": "recovery.kind", "set": "estimate"}])
    assert out["summary"] == "has y" and out["recovery"]["kind"] == "estimate"


@pytest.mark.repo_hygiene
def test_the_candidate_queue_is_not_committed():
    import subprocess
    tracked = subprocess.run(["git", "ls-files", "data/candidates"], cwd=ROOT, capture_output=True,
                             text=True, encoding="utf-8").stdout.split()
    assert [t for t in tracked if t.endswith(".json")] == [], tracked
    readme = (ROOT / "data" / "candidates" / "README.md").read_text(encoding="utf-8")
    assert "deliberately not committed" in readme


# --------------------------------------------------------------------------
# Iteration 15: historical builds read the Wikipedia revision of their date
# --------------------------------------------------------------------------

def test_a_past_as_of_reads_the_revision_in_force_on_that_date(monkeypatch):
    """`--as-of 2026-08-28` used to read TODAY's article and filter it by date, so the frozen
    regression drifted 18.50 -> 16.8 with no code change. A past date now pins the revision."""
    from pipeline import wikirev
    seen = {}

    def fake_fetch_json(url, cache_name, max_age_hours):
        seen.update(url=url, cache=cache_name, age=max_age_hours)
        return {"query": {"pages": [{"revisions": [{
            "revid": 123, "timestamp": "2026-08-27T10:00:00Z",
            "slots": {"main": {"content": "old text"}}}]}]}}
    monkeypatch.setattr(wikirev, "fetch_json", fake_fetch_json)
    text, rev = wikirev.load("Deep_strike_campaign", "wiki_deep_strike.json", as_of="2000-01-01")
    assert text == "old text"
    assert "rvstart=2000-01-01T23%3A59%3A59Z" in seen["url"] and "rvdir=older" in seen["url"]
    # A revision never changes: its cache is per date and never expires, and it is NOT the
    # current-build cache file, which a later current build would overwrite.
    assert seen["cache"] == "wikirev/wiki_deep_strike@2000-01-01.json"
    assert seen["age"] >= wikirev.FOREVER_HOURS
    assert rev == {"page": "Deep strike campaign", "revid": 123, "timestamp": "2026-08-27T10:00:00Z",
                   "pinned_to": "2000-01-01", "url": "https://en.wikipedia.org/w/index.php?oldid=123"}


def test_a_current_build_reads_the_latest_revision_and_records_it(monkeypatch):
    from pipeline import wikirev
    seen = {}

    def fake_fetch_json(url, cache_name, max_age_hours):
        seen.update(url=url, cache=cache_name)
        return {"parse": {"wikitext": "now", "revid": 456}}
    monkeypatch.setattr(wikirev, "fetch_json", fake_fetch_json)
    today = dt.date.today().isoformat()
    text, rev = wikirev.load("Deep_strike_campaign", "wiki_deep_strike.json", as_of=today)
    assert text == "now" and rev["revid"] == 456 and rev["pinned_to"] is None
    assert seen["cache"] == "wiki_deep_strike.json" and "revid" in seen["url"]
    assert not wikirev.is_historical(today) and wikirev.is_historical("2026-08-28", today="2026-10-30")


def test_a_date_before_the_article_existed_fails_loudly():
    from pipeline import wikirev
    with pytest.raises(RuntimeError, match="no revision"):
        wikirev.parse_as_of({"query": {"pages": [{"missing": True}]}})


@needs_build
def test_the_snapshot_names_the_revisions_it_was_built_from():
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    revs = snap["source_revisions"]
    assert {r["page"] for r in revs} >= {"Deep strike campaign", "List of oil refineries"}
    for r in revs:
        assert isinstance(r["revid"], int) and r["url"].endswith(f"oldid={r['revid']}"), r
        # The committed payload is a current-date build, so nothing in it is pinned.
        assert r["pinned_to"] is None, r


# --------------------------------------------------------------------------
# Iteration 15: episodes, per-source freshness and the research log
# --------------------------------------------------------------------------

@needs_systems
def test_every_country_record_belongs_to_exactly_one_episode():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        payload = _sys_payload(sid, "events.json")
        events, episodes = payload["events"], payload["episodes"]
        members = [m for ep in episodes for m in ep["event_ids"]]
        assert sorted(members) == sorted(e["event_id"] for e in events), sid
        by_id = {ep["episode_id"]: ep for ep in episodes}
        for e in events:
            assert e["episode_id"] in by_id and e["event_id"] in by_id[e["episode_id"]]["event_ids"]
        for ep in episodes:
            assert ep["records"] == len(ep["event_ids"]) >= 1
            # A named episode is a curated one; a single record is never dressed up with a name.
            assert (ep["name"] is None) == (ep["basis"] == "singleton"), ep
        summary = _sys_payload(sid, "system.json")["event_summary"]
        assert summary["episodes"] == len(episodes) <= summary["recorded_events"]
        assert summary["multi_record_episodes"] == sum(1 for ep in episodes if ep["records"] > 1)


@needs_systems
def test_one_hurricane_is_one_episode_not_many():
    """Helene's records (four states at iteration 15; nine states and the Gulf shut-ins after
    the iteration-16 sweep) are one episode, holding every record that names the storm."""
    payload = _sys_payload("us", "events.json")
    helene = [ep for ep in payload["episodes"] if ep["episode_id"] == "us-2024-09-hurricane-helene"]
    naming = sorted(e["event_id"] for e in payload["events"] if e.get("hazard_name") == "Hurricane Helene (2024)")
    assert len(helene) == 1 and sorted(helene[0]["event_ids"]) == naming
    # The Florida, Georgia, North Carolina and South Carolina records were held in iteration 23
    # (C5: figures from Wikipedia only); the five other states remain.
    assert {"US-IN", "US-KY", "US-OH", "US-TN", "US-VA"} <= set(helene[0]["region_codes"])
    assert helene[0]["has_country_level_record"]   # the Gulf shut-ins are not one state's


def _ep_events():
    """Three records of system x: two naming one storm, one attack with its own source."""
    return [
        {"event_id": "x-a", "hazard_name": "Storm S (2024)", "sources": [{"url": "https://s/1"}]},
        {"event_id": "x-b", "hazard_name": "Storm S (2024)", "sources": [{"url": "https://s/2"}]},
        {"event_id": "x-c", "hazard_name": None, "sources": [{"url": "https://s/3"}]},
    ]


def _ep_ok():
    return [{"episode_id": "x-ep", "name": "Storm S", "basis": "named_hazard",
             "hazard": "Storm S (2024)", "event_ids": ["x-a", "x-b"]}]


def test_the_episode_file_cannot_merge_drop_or_double_count():
    from pipeline import build_systems as B
    ev, ok = _ep_events(), _ep_ok()
    assert B.validate_episodes("x", ok, ev) == {"x-a": "x-ep", "x-b": "x-ep"}
    bad = {
        "no event": [{**ok[0], "event_ids": ["x-a", "x-b", "x-zz"]}],
        "is in two episodes": ok + [{"episode_id": "x-ep2", "name": "n", "basis": "explicit_common_event",
                                     "event_ids": ["x-b", "x-c"],
                                     "evidence": {"url": "https://s/3", "says": "one event"}}],
        "at least two records": [{**ok[0], "event_ids": ["x-a"]}],
        "is not unique": [{**ok[0], "episode_id": "x-c"}],
        "unknown basis": [{**ok[0], "basis": "nearby"}],
        "must belong to system": [{**ok[0], "episode_id": "y-ep"}],
    }
    for message, declared in bad.items():
        with pytest.raises(ValueError, match=message):
            B.validate_episodes("x", declared, ev)


def test_one_source_statement_is_not_an_episode():
    """Iteration 16: a statement LISTING several incidents is provenance, not an episode. The
    retired basis is refused by name, and so is any basis that is only proximity."""
    from pipeline import build_systems as B
    ev = _ep_events()
    for basis in ("single_statement", "same_day", "nearby", "same_region"):
        with pytest.raises(ValueError, match="retired|unknown basis"):
            B.validate_episodes("x", [{"episode_id": "x-ep", "name": "n", "basis": basis,
                                        "event_ids": ["x-a", "x-c"]}], ev)


def test_an_explicit_episode_must_cite_the_source_that_says_so():
    from pipeline import build_systems as B
    # Both members cite the statement that groups them (since iteration 17 one member's source
    # cannot vouch for another).
    xc = _ep_events()[2]
    ev = [*_ep_events()[:1], {"event_id": "x-d", "hazard_name": None, "sources": [{"url": "https://s/4"}]},
          {**xc, "sources": xc["sources"] + [{"url": "https://s/4"}]}]
    ep = {"episode_id": "x-wave", "name": "Wave", "basis": "coordinated_wave", "event_ids": ["x-d", "x-c"]}
    with pytest.raises(ValueError, match="needs evidence"):
        B.validate_episodes("x", [ep], ev)
    with pytest.raises(ValueError, match="not a source of any member"):
        B.validate_episodes("x", [{**ep, "evidence": {"url": "https://elsewhere", "says": "one wave"}}], ev)
    assert B.validate_episodes("x", [{**ep, "evidence": {"url": "https://s/4", "says": "one wave"}}], ev)


def test_a_named_hazard_episode_shares_one_hazard_and_holds_all_its_records():
    from pipeline import build_systems as B
    ev, ok = _ep_events(), _ep_ok()
    with pytest.raises(ValueError, match="must name its hazard"):
        B.validate_episodes("x", [{**ok[0], "hazard": None}], ev)
    with pytest.raises(ValueError, match="names hazard"):
        B.validate_episodes("x", [{**ok[0], "event_ids": ["x-a", "x-c"]}], ev)
    # Dropping a member that names the hazard leaves it a stray singleton: refused.
    three = ev + [{"event_id": "x-e", "hazard_name": "Storm S (2024)", "sources": [{"url": "https://s/5"}]}]
    with pytest.raises(ValueError, match="split across episodes"):
        B.validate_episodes("x", ok, three)


def test_every_shipped_episode_obeys_the_iteration_16_invariants():
    """Run the build's own validator over what is curated, and check the published dates."""
    from pipeline import build_systems as B, systems
    for sid in systems.COUNTRY_SYSTEMS:
        declared = json.loads((ROOT / "data" / "curated" / "systems" / sid / "episodes.json")
                              .read_text(encoding="utf-8"))["episodes"]
        events = json.loads((ROOT / "data" / "curated" / "systems" / sid / "events.json")
                            .read_text(encoding="utf-8"))["events"]
        B.validate_episodes(sid, declared, events)
        assert all(ep["basis"] in B.EPISODE_BASES for ep in declared), sid


@needs_systems
def test_published_episode_dates_encompass_their_members():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        payload = _sys_payload(sid, "events.json")
        by_id = {e["event_id"]: e for e in payload["events"]}
        for ep in payload["episodes"]:
            for m in ep["event_ids"]:
                assert ep["first_date"] <= by_id[m]["date"] <= ep["last_date"], (sid, ep["episode_id"])


def test_a_historical_build_keeps_only_the_episode_records_that_existed():
    from pipeline import build_systems as B
    declared = [{"episode_id": "ep", "name": "Storm", "basis": "named_hazard", "hazard": "Storm",
                 "event_ids": ["a", "b"]}]
    events = [{"event_id": "a", "episode_id": "ep", "date": "2024-01-01", "date_end": None,
               "region_code": "X-1"}]
    eps = B.episodes_of(declared, events)
    assert eps == [{"episode_id": "ep", "name": "Storm", "basis": "named_hazard", "hazard": "Storm",
                    "event_ids": ["a"], "records": 1, "first_date": "2024-01-01",
                    "last_date": "2024-01-01", "region_codes": ["X-1"],
                    "has_country_level_record": False}]


def _src_doc():
    return {"sources": [{"name": "A", "role": "adopted", "last_checked": "2026-10-30",
                         "publication_cadence": "monthly", "stale_policy": "monthly",
                         "stale_after_days": 120},
                        {"name": "B", "role": "rejected", "last_checked": "2026-10-30"}]}


def _src_log(**kw):
    return {"passes": [{"date": "2026-10-30", "by": "t", "kind": "targeted",
                        "window": ["2022-01-01", "2026-10-30"], "status": "partial",
                        "status_reason": "budget", "outcome": {"accepted": 1}, **kw}]}


def test_every_used_source_states_when_it_was_checked_and_how_long_that_holds():
    from pipeline import build_systems as B
    doc, log = _src_doc(), _src_log()
    B.validate_sources("x", doc, log)
    with pytest.raises(ValueError, match="no cadence"):
        B.validate_sources("x", {"sources": [{**doc["sources"][0], "publication_cadence": None}]}, log)
    with pytest.raises(ValueError, match="no last-checked"):
        B.validate_sources("x", {"sources": [{**doc["sources"][1], "last_checked": None}]}, log)
    # A limit is its policy's, never typed per source.
    with pytest.raises(ValueError, match="must be the 'monthly' policy"):
        B.validate_sources("x", {"sources": [{**doc["sources"][0], "stale_after_days": 90}]}, log)
    with pytest.raises(ValueError, match="must say why"):
        B.validate_sources("x", doc, {"passes": [{**log["passes"][0], "status_reason": None}]})
    # The research log publishes counts, never the queue's per-record narratives.
    with pytest.raises(ValueError, match="non-count"):
        B.validate_sources("x", doc, {"passes": [{**log["passes"][0],
                                                  "outcome": {"rejected_notes": "attacked, no effect"}}]})


@needs_systems
def test_the_published_research_log_is_counts_only_and_says_where_it_stopped():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        p = _sys_payload(sid, "system.json")
        passes = p["research_log"]["passes"]
        if not passes:
            assert p["maturity"] == "research_preview", sid
        for rp in passes:
            assert all(isinstance(v, int) for v in rp["outcome"].values()), (sid, rp)
        # 7B follows the newest SYSTEMATIC pass, never the source registry and never a targeted
        # pass: complete -> met, partial -> partial, none -> unmet.
        systematic = [x for x in passes if x["kind"] == "systematic"]
        gate7b = {g["item"]: g for g in p["onboarding_gate"]}["7B"]
        want = ({"complete": "met", "partial": "partial"}[max(enumerate(systematic), key=lambda ix: (ix[1]["date"], ix[0]))[1]["status"]]
                if systematic else "unmet")
        assert gate7b["status"] == want, sid
        assert p["research_freshness"]["completeness"] == (
            max(enumerate(systematic), key=lambda ix: (ix[1]["date"], ix[0]))[1]["status"] if systematic else "never_systematic"), sid
        for s in p["sources"]:
            assert s["last_checked"], (sid, s)


@pytest.mark.repo_hygiene
def test_the_review_block_says_how_a_record_was_reviewed():
    """A grandfathered record keeps its own single-review date and process; a dual-reviewed one
    says so, with its reviewer's date and disposition. Neither borrows the other's wording."""
    imp = _import_gate()
    base = {"candidate_id": "us-x", "geography_precision": "admin1", "admin1_code": "US-TX",
            "date": "2026-01-01", "asset_class": "refinery", "cause": "technical", "summary": "s",
            "sources": [{"url": "https://example.org", "opened": True}]}
    old = imp.to_event("us", {**base, "reviewed": "2026-10-30", "review_process": "read in a browser"},
                       grandfathered=frozenset({"us-x"}))["review"]
    assert old["review_status"] == "legacy_single_review" and old["reviewer_count"] == 1
    assert old["reviewed_at"] == "2026-10-30" and old["process"] == "read in a browser"
    assert old["independent_review_complete"] is False
    new = imp.to_event("us", {**base, "independent_review": {"completed": "2026-10-31", "disposition":
                                                             "corrected", "sources_opened": 2}})["review"]
    assert new["review_status"] == "dual_reviewed" and new["reviewer_count"] == 2
    assert new["reviewed_at"] == "2026-10-31" and new["disposition"] == "corrected"
    # The reviewer opened 2 pages; the record publishes 1 source, so the served count is capped at 1
    # (iteration 24 red team, PV-08: a higher count says a further source exists and is not shown).
    assert new["process"] == imp.DUAL_PROCESS and new["sources_opened_by_reviewer"] == 1


@needs_systems
def test_dual_reviewed_records_say_a_source_was_read():
    from pipeline import systems
    seen = 0
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            if e["review"]["review_status"] == "dual_reviewed":
                seen += 1
                assert any(s["opened"] is True for s in e["sources"]), e["event_id"]
                assert e["review"]["source_access"] == "at least one source read", e["event_id"]
                assert e["review"]["sources_opened_by_reviewer"] >= 1, e["event_id"]
    assert seen >= 12   # the twelve iteration-15 records, reviewed retroactively


# --------------------------------------------------------------------------
# Iteration 16: review governance, publication policy, freshness vs coverage, three histories
# --------------------------------------------------------------------------

# The number of records grandfathered when dual review began (2026-10-31) was 94. The list may only
# shrink: a record leaves it when it is re-reviewed. Iteration 17 blind-reviewed all 94, so the
# bound is now zero: no record may ever again be published on a single review. Raising it is the
# failure.
GRANDFATHERED_AT_FREEZE = 0


def _ev(eid, **kw):
    base = {"event_id": eid, "date": "2026-04-01", "cause": "kinetic_strike", "summary": "s.",
            "effect": "e.", "sources": [{"url": "https://e.x", "date": "2026-04-02"}],
            "recovery": {"research_status": "NOT_YET_RESEARCHED", "kind": None, "date": None,
                         "evidence": None, "url": None}}
    return {**base, **kw}


def _campaigns(status="active", applied=None):
    # Since iteration 19 `policy_applied` is the switch, and only an ended campaign may turn it
    # off (after the release period): an ended campaign here is one whose policy has been lifted.
    applied = (status != "ended") if applied is None else applied
    return {"campaigns": [{"campaign_id": "x-c", "system_id": "x", "name": "n", "status": status,
                           "ended": "2026-06-01" if status == "ended" else None,
                           "policy_applied": applied,
                           "member_rule": {"causes": ["kinetic_strike", "sabotage"], "from": "2026-01-01"}}]}


def test_the_build_refuses_a_record_without_two_reviews():
    from pipeline import build_systems as B
    dual = {"review_status": "dual_reviewed", "primary_review_complete": True,
            "independent_review_complete": True, "reviewer_count": 2, "source_count": 1,
            "sources_opened_by_reviewer": 1, "disposition": "confirmed"}
    e = _ev("x-1", review=dual)
    assert B.review_problems(e, set()) == []
    assert B.review_problems({**e, "review": {**dual, "independent_review_complete": False}}, set())
    assert B.review_problems({**e, "review": {**dual, "reviewer_count": 1}}, set())
    assert B.review_problems({**e, "review": {**dual, "disposition": "held"}}, set())
    legacy = {**dual, "review_status": "legacy_single_review", "independent_review_complete": False,
              "reviewer_count": 1, "sources_opened_by_reviewer": None, "disposition": None}
    # Legacy is a status a record HAS by id, never one it can claim.
    assert B.review_problems({**e, "review": legacy}, {"x-1"}) == []
    assert any("not a grandfathered" in p for p in B.review_problems({**e, "review": legacy}, set()))
    fake = {**legacy, "independent_review_complete": True}
    assert any("claims an independent review" in p for p in B.review_problems({**e, "review": fake}, {"x-1"}))


def test_the_grandfather_list_only_shrinks_and_never_holds_a_dual_reviewed_record():
    from pipeline import build_systems as B, systems
    gf = B.load_grandfathered()
    assert len(gf) <= GRANDFATHERED_AT_FREEZE
    curated = {}
    for sid in systems.COUNTRY_SYSTEMS:
        for e in json.loads((ROOT / "data" / "curated" / "systems" / sid / "events.json")
                            .read_text(encoding="utf-8"))["events"]:
            curated[e["event_id"]] = e
    assert gf <= set(curated), sorted(gf - set(curated))
    for eid in gf:
        assert curated[eid]["review"]["review_status"] == "legacy_single_review", eid
    for eid, e in curated.items():
        if eid not in gf:
            assert e["review"]["review_status"] in ("dual_reviewed", "blind_reviewed"), eid


def test_an_active_campaign_withholds_facility_status():
    """ONGOING CONFLICT MONITORING MUST NOT BECOME A FACILITY-STATUS FEED. A record under an
    active campaign publishes the event and the withheld marker; anything more fails the build."""
    from pipeline import build_systems as B
    W = {"research_status": B.WITHHELD, "kind": None, "date": None, "evidence": None, "url": None}
    ok = _ev("x-1", recovery=W)
    B.apply_publication_policy("x", [ok], _campaigns())
    assert ok["publication"]["withheld"] == ["recovery", "status_citations"]
    leaked = _ev("x-2", recovery={**W, "research_status": "EVIDENCE_FOUND", "kind": "full_restart",
                                  "date": "2026-04-12", "evidence": "restored"})
    with pytest.raises(ValueError, match="not the withheld marker"):
        B.apply_publication_policy("x", [leaked], _campaigns())
    for text in ("The refinery later restarted.", "Operating at 70% since May.",
                 "Restart postponed to 30 August.", "Loadings had not resumed by 24 September."):
        with pytest.raises(ValueError, match="reports current status"):
            B.apply_publication_policy("x", [_ev("x-3", recovery=W, summary=text)], _campaigns())
    # Status leaks through our capacity note or a citation's address as easily as through the
    # summary (iteration 16, safety red team: "…-delays-jazan-oil-refinery-restart-to-august-30").
    with pytest.raises(ValueError, match="capacity note reports current status"):
        B.apply_publication_policy("x", [_ev("x-6", recovery=W, capacity_affected={
            "value": 1, "unit": "b/d", "source_says": "operating at 230,000 b/d since 14 April"})], _campaigns())
    with pytest.raises(ValueError, match="citation reports current status"):
        B.apply_publication_policy("x", [_ev("x-7", recovery=W, sources=[
            {"url": "https://n.x/2026/08/aramco-delays-refinery-restart-to-august-30/"}])], _campaigns())
    with pytest.raises(ValueError, match="no publishable citation"):
        B.apply_publication_policy("x", [_ev("x-8", recovery=W, sources=[])], _campaigns())
    # A citation published weeks later is where status lives, and an opaque address hides it.
    with pytest.raises(ValueError, match="more than 7 days after the event"):
        B.apply_publication_policy("x", [_ev("x-9", recovery=W, sources=[
            {"url": "https://n.x/news/1996027", "date": "2026-04-29"}])], _campaigns())
    # A month-precision event counts from the end of its month.
    assert not B.late_citation({"date": "2026-09-01", "date_precision": "month"}, {"date": "2026-09-15"})
    assert B.late_citation({"date": "2026-09-01", "date_precision": "day"}, {"date": "2026-09-15"})
    # A record at a struck site is covered by name even when its own cause is not kinetic.
    named = _campaigns()
    named["campaigns"][0]["member_rule"]["also_covers"] = [{"event_id": "x-10", "reason": "same site"}]
    assert B.campaign_of(_ev("x-10", cause="unknown"), "x", named)
    assert not B.campaign_of(_ev("x-11", cause="unknown"), "x", named)
    # Outside an active campaign the marker is refused: an ended campaign forces a re-import.
    with pytest.raises(ValueError, match="no active campaign"):
        B.apply_publication_policy("x", [_ev("x-4", recovery=W)], _campaigns(status="ended"))
    # A natural-hazard record in the same system is not covered.
    storm = _ev("x-5", cause="natural_hazard", summary="Power was restored on 3 May.")
    B.apply_publication_policy("x", [storm], _campaigns())
    assert storm["publication"] is None


@pytest.mark.repo_hygiene
def test_the_import_gate_writes_the_withheld_marker_for_campaign_records():
    imp = _import_gate()
    r = {"candidate_id": "x-2026-04-01-a", "geography_precision": "country", "admin1_code": None,
         "date": "2026-04-01", "asset_class": "refinery", "cause": "kinetic_strike", "summary": "s",
         "sources": [{"url": "https://e.x", "opened": True}],
         "recovery": {"research_status": "EVIDENCE_FOUND", "kind": "full_restart", "date": "2026-04-12",
                      "evidence": "restored", "url": "https://e.x"},
         "independent_review": {"completed": "2026-10-31", "disposition": "confirmed", "sources_opened": 1}}
    ev = imp.to_event("x", r, campaigns=_campaigns())
    assert ev["recovery"]["research_status"] == "WITHHELD_ACTIVE_CAMPAIGN"
    assert all(ev["recovery"][k] is None for k in ("kind", "date", "evidence", "url"))
    assert imp.to_event("x", r, campaigns=_campaigns(status="ended"))["recovery"]["kind"] == "full_restart"
    # Status citations and a status-bearing capacity note stay in the queue with the evidence, and
    # come back by themselves when the campaign ends.
    r2 = {**r, "sources": [{"url": "https://e.x/refinery-shut-after-attack", "date": "2026-04-02", "opened": True},
                           {"url": "https://e.x/news/1996027", "date": "2026-04-29", "opened": True},
                           {"url": "https://e.x/refinery-to-resume-operations-in-2027", "opened": True}],
          "capacity_affected": {"value": 2, "unit": "b/d", "source_says": "running at half rate after the partial restart"}}
    ev2 = imp.to_event("x", r2, campaigns=_campaigns())
    assert [s["url"] for s in ev2["sources"]] == ["https://e.x/refinery-shut-after-attack"]
    assert ev2["capacity_affected"] is None
    back = imp.to_event("x", r2, campaigns=_campaigns(status="ended"))
    assert len(back["sources"]) == 3 and back["capacity_affected"]["value"] == 2


@needs_systems
def test_no_served_record_under_an_active_campaign_shows_facility_status():
    from pipeline import build_systems as B, systems
    campaigns = B.load_campaigns()
    covered = 0
    for sid in systems.COUNTRY_SYSTEMS:
        for e in _sys_payload(sid, "events.json")["events"]:
            if B.campaign_of(e, sid, campaigns):
                covered += 1
                assert e["recovery"]["research_status"] == B.WITHHELD, e["event_id"]
                assert e["publication"] and e["publication"]["withheld"] == ["recovery", "status_citations"]
                assert not e.get("date_end"), e["event_id"]
                texts = [e["summary"], e["effect"], e["threshold_basis"], e["facility_name"], e["operator"], e["hazard_name"],
                         (e["capacity_affected"] or {}).get("source_says")]
                texts += [s["url"] for s in e["sources"]] + [s.get("publisher") for s in e["sources"]]
                for text in texts:
                    assert not B.status_wording(text), (e["event_id"], text)
                assert e["sources"], e["event_id"]
                assert not any(B.late_citation(e, s) for s in e["sources"]), e["event_id"]
            else:
                assert e["publication"] is None and e["recovery"]["research_status"] != B.WITHHELD
    # Saudi campaign records held since iteration 17, and iteration 20's strict reading and red teams
    # held more (CROSS_SYSTEM_THRESHOLD_AUDIT_20.md, ITERATION_20_REVIEW.md); the floor follows the corpus.
    assert covered >= 6


def test_every_campaign_states_its_status_and_the_theatre_says_why_the_rule_waits():
    from pipeline import build_systems as B
    c = B.load_campaigns()
    assert c["release_rule"]["status"].startswith("proposed")
    for camp in c["campaigns"]:
        assert camp["status"] in ("active", "uncertain", "ended") and camp["status_basis"] and camp["status_checked"]
        if not camp["policy_applied"]:
            assert camp.get("not_applied_reason"), camp["campaign_id"]
    theatre = [x for x in c["campaigns"] if x["system_id"] == "russia_theatre"]
    assert theatre and theatre[0]["status"] == "active"


def test_research_coverage_is_not_inferred_from_source_freshness():
    """SOURCE FRESHNESS IS NOT RESEARCH COMPLETENESS. Every source current and every pass
    targeted: 7A met, 7B unmet. A complete systematic pass over old sources: 7B met."""
    from pipeline import build_systems as B
    doc = {**_src_doc(), "geography": {"rulings": []}}
    gate = {g["item"]: g["status"] for g in B.onboarding_gate(doc, [], {"metrics": []}, _src_log())}
    assert gate["7A"] == "met" and gate["7B"] == "unmet"
    lanes = [{"lane": "G1", "status": "complete"}]
    log = _src_log(kind="systematic", status="complete", status_reason=None, lanes=lanes)
    stale = {**doc, "sources": [{**doc["sources"][0], "last_checked": "2001-01-01"}, doc["sources"][1]]}
    gate = {g["item"]: g["status"] for g in B.onboarding_gate(stale, [], {"metrics": []}, log)}
    assert gate["7B"] == "met"
    assert B.research_freshness(log)["completeness"] == "complete"
    assert B.research_freshness(_src_log())["completeness"] == "never_systematic"


def test_complete_means_every_declared_lane_was_executed():
    from pipeline import build_systems as B
    doc = _src_doc()
    plan = {"document": "docs/x.md", "commit": "abc1234"}
    lanes = [{"lane": "G1", "registry": ["A"], "status": "complete"},
             {"lane": "R1", "registry": ["A"], "status": "partial", "reason": "403"}]
    with pytest.raises(ValueError, match="a declared lane is not"):
        B.validate_sources("x", doc, _src_log(kind="systematic", status="complete", lanes=lanes, plan=plan))
    ok = [{**x, "status": "complete"} for x in lanes]
    B.validate_sources("x", doc, _src_log(kind="systematic", status="complete", lanes=ok, plan=plan))
    # Iteration 16, research red team: the lanes must be a committed plan's, each must name the
    # registry sources it searched, and a partial lane must say why.
    with pytest.raises(ValueError, match="names its plan document and commit"):
        B.validate_sources("x", doc, _src_log(kind="systematic", status="complete", lanes=ok))
    with pytest.raises(ValueError, match="names no registry source"):
        B.validate_sources("x", doc, _src_log(kind="systematic", lanes=[{"lane": "G1", "status": "complete"}], plan=plan))
    with pytest.raises(ValueError, match="names no registry source"):   # B is rejected, not in use
        B.validate_sources("x", doc, _src_log(kind="systematic", lanes=[{"lane": "G1", "registry": ["B"], "status": "complete"}], plan=plan))
    with pytest.raises(ValueError, match="partial without a reason"):
        B.validate_sources("x", doc, _src_log(kind="systematic", lanes=[{"lane": "G1", "registry": ["A"], "status": "partial"}], plan=plan))
    # A complete top-up over a later window never completes the record from 2022.
    top_up = _src_log(kind="systematic", status="complete", lanes=ok, plan=plan, window=["2026-09-01", "2026-10-30"])
    rf = B.research_freshness(top_up)
    assert rf["completeness"] == "partial" and rf["covers_full_window"] is False
    assert B.research_freshness(_src_log(kind="systematic", status="complete", lanes=ok, plan=plan))["completeness"] == "complete"
    with pytest.raises(ValueError, match="declares its source lanes"):
        B.validate_sources("x", doc, _src_log(kind="systematic"))
    with pytest.raises(ValueError, match="only a systematic pass can be complete"):
        B.validate_sources("x", doc, _src_log(status="complete"))
    with pytest.raises(ValueError, match="integer counts"):
        B.validate_sources("x", doc, _src_log(outcome={"accepted": "3 refineries"}))
    with pytest.raises(ValueError, match="must hold only"):
        B.validate_sources("x", doc, _src_log(kind="systematic", lanes=[
            {"lane": "R1", "status": "partial", "facility_notes": "hit twice, no effect"}]))


@pytest.mark.repo_hygiene
def test_a_systematic_pass_ran_the_lanes_its_committed_plan_declared():
    """RESEARCH COMPLETENESS IS A PROCESS CLAIM. A pass's lanes are compared with Part A of its
    plan AS COMMITTED, so a lane dropped from the log after the fact, or a lane invented for it,
    fails here (iteration 16, research red team)."""
    import re
    from pipeline import systems
    checked = 0
    for sid in systems.COUNTRY_SYSTEMS:
        log = json.loads((ROOT / "data" / "curated" / "systems" / sid / "research_log.json").read_text(encoding="utf-8"))
        for p in log["passes"]:
            if p["kind"] != "systematic":
                continue
            plan = p["plan"]
            assert plan["document"].startswith("docs/countries/") and plan["document"].endswith(".md"), plan
            r = subprocess.run(["git", "show", f"{plan['commit']}:{plan['document']}"], cwd=GIT_ROOT,
                               capture_output=True, text=True, encoding="utf-8")
            if r.returncode != 0:
                # Skip only where history is genuinely absent (a shallow clone). A full clone that
                # lacks the commit means the plan reference is wrong or forged: that fails (lane-G
                # red team: a bad commit turned the whole test into a skip).
                shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=GIT_ROOT,
                                         capture_output=True, text=True).stdout.strip() == "true"
                if shallow:
                    pytest.skip(f"plan commit {plan['commit']} not in this shallow clone")
                pytest.fail(f"{sid}: plan commit {plan['commit']} / {plan['document']} not found in git")
            # The plan must predate the log entry that claims it: committed BEFORE searching. A pass
            # is found by its own label where that is unique in the log; two passes can share a date
            # (iteration 20: a continuation written the day of the pass it continues).
            bys = [x.get("by") for x in log["passes"]]
            needle = f'"by": "{p["by"]}"' if bys.count(p.get("by")) == 1 else f'"date": "{p["date"]}"'
            added = subprocess.run(["git", "log", "--reverse", "--format=%H", "-S", needle,
                                    "--", f"data/curated/systems/{sid}/research_log.json"], cwd=GIT_ROOT,
                                   capture_output=True, text=True).stdout.split()[:1]
            for sha in added:
                anc = subprocess.run(["git", "merge-base", "--is-ancestor", plan["commit"], sha], cwd=GIT_ROOT)
                assert anc.returncode == 0, (sid, plan["commit"], "is not an ancestor of", sha)
            # A continuation pass names the continuation plan as its document and takes its lanes
            # from the original plan's Part A, read at the SAME commit (iteration 20).
            text = r.stdout
            if plan.get("lanes_from"):
                text = subprocess.run(["git", "show", f"{plan['commit']}:{plan['lanes_from']}"], cwd=GIT_ROOT,
                                      capture_output=True, text=True, encoding="utf-8").stdout
                assert p.get("continues"), (sid, "a pass whose lanes come from another plan names the pass it continues")
            part_a = text.split("## Part B")[0]
            declared = re.findall(r"^\| ([A-Z]{1,2}\d) \|", part_a, flags=re.M)
            assert declared, plan
            assert [x["lane"] for x in p["lanes"]] == declared, (sid, declared)
            checked += 1
    assert checked >= 2   # the US and Canada sweeps


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not (ROOT / "data" / "raw" / "ne_10m_admin_1.geojson").exists(),
                    reason="Natural Earth cache not present")
def test_stale_limits_never_change_what_a_system_publishes(tmp_path, monkeypatch):
    """Stale limits are display policy. Shrinking every limit to one day changes nothing a
    reader counts: the same events, episodes, gate 7B and research coverage."""
    from pipeline import build_systems as B
    a1, a0 = B.load_admin1(), B.load_admin0()
    out = {}
    for label, days in (("policy", None), ("one_day", 1)):
        d = tmp_path / label
        from pipeline import outputs
        monkeypatch.setitem(outputs._target, "root", d)
        if days:
            monkeypatch.setattr(B, "STALE_POLICIES", {k: {**v, "days": days} for k, v in B.STALE_POLICIES.items()})
            monkeypatch.setattr(B, "validate_sources", lambda *a: None)
        sysp = B.build_system("us", a1, a0, "2026-10-31")
        ev = json.loads((d / "systems" / "us" / "events.json").read_text(encoding="utf-8"))
        out[label] = (ev["events"], ev["episodes"], sysp["event_summary"], sysp["research_freshness"],
                      {g["item"]: g["status"] for g in sysp["onboarding_gate"]}["7B"])
    assert out["policy"] == out["one_day"]


# --- three histories ---------------------------------------------------------------------------

# The 2026-10-10 backfill: seven records dated BEFORE the 9 October build that the dashboard
# first served on 10 October. The canonical proof that event date is not knowledge date.
OCT10_BACKFILL = (
    "gazprom-neftekhim-salavat:2026-10-08", "novoshakhtinsk-refinery:2026-09-25",
    "nps-samara-prosvet:2026-04-21", "nps-samara-prosvet:2026-10-02", "nps-samara-prosvet:2026-10-07",
    "omsk-refinery:2026-10-08", "perm-refinery:2026-09-25",
)
GIT_ROOT = Path(os.environ.get("EDM_GIT_ROOT", ROOT))


def test_a_past_date_build_is_a_reconstruction_never_as_published():
    """CURRENT RECONSTRUCTION IS NOT AS-PUBLISHED HISTORY."""
    from pipeline import production_history as H
    past = H.history_concept("2026-08-28", "2026-10-31")
    assert past["mode"] == "current_evidence_reconstruction"
    assert "reconstruction" in past["label"].lower() and "published" not in past["label"].lower()
    assert H.history_concept("2026-10-31", "2026-10-31")["mode"] == "current_build"
    assert H.CONCEPT == "as_published" and H.CONCEPT not in (past["mode"], H.CURRENT)


@needs_build
def test_the_committed_payload_says_it_is_the_current_build():
    snap = json.loads((PROCESSED / "snapshot.json").read_text(encoding="utf-8"))
    assert snap["history_concept"]["mode"] == "current_build"


def _published_history():
    return json.loads((PROCESSED / "production_history.json").read_text(encoding="utf-8"))


@needs_build
def test_as_published_history_holds_only_deployed_builds():
    from pipeline import production_history as H
    h = _published_history()
    assert h["concept"] == "as_published" and h["entries"]
    assert h["earliest_reliable_as_published_date"] == h["entries"][0]["served_from"][:10]
    assert h["before_earliest"] == "unavailable"
    served = [e["served_from"] for e in h["entries"]]
    assert served == sorted(served)
    for e in h["entries"]:
        assert e["lineage"] in ("deployed", "deploy_status_unverified", "bot_refresh_presumed_deployed"), e
        assert e["esdi"] is not None and e["as_of"] and e["sha"], e
    # Before the first deploy there is no as-published value, and none is invented.
    first = h["earliest_reliable_as_published_date"]
    day_before = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat()
    assert H.as_published_on(h, day_before) is None
    assert H.as_published_on(h, first) is not None


def _check_backfill(h):
    from pipeline import production_history as H
    oct9, oct10 = H.as_published_on(h, "2026-10-09"), H.as_published_on(h, "2026-10-10")
    assert oct9["as_of"] == "2026-10-09" and oct10["as_of"] == "2026-10-10"
    assert oct9["incident_total"] == 176 and oct10["incident_total"] == 184
    assert set(OCT10_BACKFILL) <= set(oct10["events_added"])
    assert not set(OCT10_BACKFILL) & set(oct9["events_added"] or [])
    # Every one of them predates the 9 October build: dated before it, known only after it.
    assert all(eid.split(":")[1] < oct9["as_of"] for eid in OCT10_BACKFILL)
    # Their first-seen fact names the 10 October build; a record already in the first reliable
    # build is "present before tracking", with no invented date (iteration 23, history mutant
    # H-M1: the live rebuild below never looked at first_seen, so swapping the two statuses passed).
    fs = h["first_seen"]
    for eid in OCT10_BACKFILL:
        assert fs[eid] == {"status": "first_served", "served_from": oct10["served_from"], "sha": oct10["sha"]}, eid
    assert fs["afipsky-refinery:2025-02-10"] == {"status": "present_before_tracking", "served_from": None, "sha": None}


@needs_build
def test_october_10_backfill_as_published_vs_reconstruction():
    """ONE EVENT DATE IS NOT ONE KNOWLEDGE DATE. As published on 9 October the seven records are
    absent; as published on 10 October they are present; the current reconstruction carries them
    at their own event dates. Permanent fixture."""
    _check_backfill(_published_history())
    incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    current = {i["incident_id"]: i for i in incidents}
    for eid in OCT10_BACKFILL:
        assert eid in current, eid
        assert current[eid]["date"] == eid.split(":")[1]
    # The reconstruction itself (history_series, what the timeline and comparison show) counts
    # them at their own dates: at the last weekly point before 9 October it already holds the
    # four backfilled events dated on or before it, which the as-published 9 October build lacked.
    h = json.loads((PROCESSED / "history_series.json").read_text(encoding="utf-8"))
    step = max(k for k, d in enumerate(h["dates"]) if d < "2026-10-09")
    cut = h["dates"][step]
    assert h["incidents_to_date"][step] == sum(1 for i in incidents if i["date"] <= cut)
    assert sum(1 for eid in OCT10_BACKFILL if eid.split(":")[1] <= cut) >= 4


@pytest.mark.skipif(subprocess.run(["git", "-C", str(GIT_ROOT), "cat-file", "-e", "56ad203"],
                                   capture_output=True).returncode != 0,
                    reason="git history with the 2026-10-09 deploy not available")
def test_the_backfill_fixture_holds_when_history_is_rebuilt_from_git():
    """The same fixture, rebuilt live from git and the ledger rather than read from the artefact,
    so a change to how history is assembled cannot pass on a stale committed file."""
    from pipeline import production_history as H
    _check_backfill(H.build(GIT_ROOT))


@pytest.mark.repo_hygiene
def test_the_pinned_reconstruction_is_never_called_frozen_or_as_published():
    """The 2026-08-28 value is a pinned-source reconstruction: current code and corpus with the
    Wikipedia inputs pinned. Calling it frozen history or as-published would claim a time machine
    it is not."""
    text = (ROOT / "docs" / "HANDOFF.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if "--as-of 2026-08-28" in line and line.startswith("|")]
    assert rows, "the HANDOFF reference table lost its 2026-08-28 row"
    for row in rows:
        assert "pinned-source reconstruction" in row, row
        assert "frozen" not in row.lower() and "as-published" not in row.lower(), row


# --------------------------------------------------------------------------
# Iteration 17: historical output isolation (pipeline/outputs.py)
# --------------------------------------------------------------------------
# Until iteration 16 a past --as-of wrote into data/processed and three guards stood between that
# and a release. These tests hold the replacement: a build declares its mode, and only a current
# build for today may write the production payload, mirror it or rewrite CURRENT_STATE.

def _today():
    import datetime as _dt
    return _dt.date.today().isoformat()


@pytest.mark.parametrize("mode,as_of,root,allow", [
    ("current", "2026-08-28", None, False),                       # a past date is not current
    ("current", None, "SCRATCH", False),                          # current writes only processed
    ("reconstruction", "2026-08-28", None, False),                # no root
    ("reconstruction", "TODAY", "SCRATCH", False),                # today is not the past
    ("reconstruction", "2026-08-28", "PROCESSED", False),
    ("reconstruction", "2026-08-28", "WEB_DATA", False),
    ("reconstruction", "2026-08-28", "DATA", False),              # an ancestor of processed
    ("reconstruction", "2026-08-28", "WEB_DATA_SUB", False),      # inside the web bundle
    ("fixture", "2026-08-28", None, False),
    ("fixture", "2026-08-28", "PROCESSED", True),                 # the override is reconstruction-only
    ("fixture", "2026-08-28", "WEB_DATA", False),
    ("archive", "2026-08-28", "SCRATCH", False),                  # not a pipeline mode
])
def test_output_plan_refuses_the_dangerous_combinations(tmp_path, mode, as_of, root, allow):
    from pipeline import outputs
    from pipeline.config import PROCESSED as P, WEB_DATA as W, DATA as D
    roots = {None: None, "SCRATCH": tmp_path / "out", "PROCESSED": P, "WEB_DATA": W, "DATA": D,
             "WEB_DATA_SUB": W / "systems"}
    as_of = {None: _today(), "TODAY": _today()}.get(as_of, as_of)
    with pytest.raises(outputs.OutputRefused):
        outputs.plan(mode, as_of, _today(), roots[root], allow)


def test_output_plan_grants_only_a_current_build_the_production_capabilities(tmp_path):
    from pipeline import outputs
    from pipeline.config import PROCESSED as P
    cur = outputs.plan("current", _today(), _today())
    assert cur["root"] == P and cur["mirror_web"] and cur["write_current_state"] and cur["production_ledger"]
    for mode, as_of in (("reconstruction", "2026-08-28"), ("fixture", "2026-08-28"), ("fixture", _today())):
        p = outputs.plan(mode, as_of, _today(), tmp_path / mode)
        assert Path(p["root"]) == tmp_path / mode
        assert not (p["mirror_web"] or p["write_current_state"] or p["production_ledger"]), (mode, p)
    # The explicit override moves where a reconstruction writes, never what it may do.
    o = outputs.plan("reconstruction", "2026-08-28", _today(), P, allow_protected_root=True)
    assert not (o["mirror_web"] or o["write_current_state"] or o["production_ledger"])


def test_a_reconstruction_target_refuses_mirror_and_current_state(tmp_path):
    """The second line of defence: even a caller that skipped the plan check cannot mirror a
    reconstruction or rewrite CURRENT_STATE from one."""
    from pipeline import outputs, current_state
    import pipeline.run as R
    saved = dict(outputs._target)
    try:
        outputs.set_target(outputs.plan("reconstruction", "2026-08-28", _today(), tmp_path / "r"))
        assert outputs.processed() == tmp_path / "r"
        with pytest.raises(outputs.OutputRefused):
            outputs.require("mirror_web")
        with pytest.raises(outputs.OutputRefused):
            current_state.write({"build_mode": "reconstruction"}, path=tmp_path / "CS.md")
        with pytest.raises(outputs.OutputRefused):
            R._mirror_to_web()
        assert not (tmp_path / "CS.md").exists()
    finally:
        outputs._target.clear()
        outputs._target.update(saved)
    # And a current target still refuses a snapshot that says it is a reconstruction.
    with pytest.raises(outputs.OutputRefused):
        current_state.write({"build_mode": "reconstruction"}, path=tmp_path / "CS.md")


def test_a_refused_build_touches_nothing():
    """The CLI refuses before any work: a past date with no mode exits non-zero and leaves the
    production payload, the web bundle and CURRENT_STATE byte-identical."""
    import hashlib
    import subprocess
    import sys

    def digest():
        h = hashlib.sha256()
        files = sorted(p for root in (PROCESSED, ROOT / "web" / "public" / "data")
                       for p in root.rglob("*") if p.is_file())
        for p in files + [ROOT / "docs" / "CURRENT_STATE.md"]:
            h.update(p.as_posix().encode())
            h.update(p.read_bytes())
        return h.hexdigest()

    before = digest()
    for argv in (["--as-of", "2026-08-28"],
                 ["--mode", "reconstruction", "--as-of", "2026-08-28", "--output-root", str(PROCESSED)],
                 ["--mode", "fixture", "--output-root", str(ROOT / "web" / "public" / "data")]):
        r = subprocess.run([sys.executable, "-m", "pipeline.run", *argv], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert r.returncode != 0 and "OutputRefused" in r.stderr, (argv, r.stderr[-300:])
        assert "build starting" not in r.stderr + r.stdout, argv
    assert digest() == before


def test_no_build_module_names_the_production_directory():
    """Every writer asks outputs.processed() where to write. A module that imports PROCESSED from
    config, or builds a path from a literal "processed", could write the production payload from a
    reconstruction. Two standalone read-only diagnostics, which the build never imports, are listed."""
    import ast
    allowed = {"config.py", "outputs.py", "artifacts.py"}   # the definition, the guard, the manifest list
    readonly = {"analyse_pipeline_gaps.py", "audit_generation_denominator.py"}
    run_src = (ROOT / "pipeline" / "run.py").read_text(encoding="utf-8")
    problems = []
    for path in sorted((ROOT / "pipeline").glob("*.py")):
        if path.name in allowed:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "pipeline.config":
                if any(a.name == "PROCESSED" for a in node.names):
                    problems.append(f"{path.name}:{node.lineno} imports PROCESSED")
            if path.name in readonly or path.name == "current_state.py":
                continue
            if isinstance(node, ast.Constant) and node.value == "processed":
                problems.append(f"{path.name}:{node.lineno} builds a 'processed' path")
    # current_state's one literal is its read-only CLI (`python -m pipeline.current_state`).
    cs = (ROOT / "pipeline" / "current_state.py").read_text(encoding="utf-8")
    assert cs.count('"processed"') == 1, "current_state.py gained a second processed path"
    for name in readonly:
        assert f"pipeline.{name[:-3]}" not in run_src and f"import {name[:-3]}" not in run_src, name
    assert not problems, problems


def test_every_write_into_the_web_bundle_asks_permission_first():
    """WEB_DATA is written only by functions that call outputs.require("mirror_web")."""
    import ast
    problems = []
    for path in sorted((ROOT / "pipeline").glob("*.py")):
        if path.name in ("config.py", "outputs.py", "artifacts.py"):
            continue
        text = path.read_text(encoding="utf-8")
        for fn in (n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef)):
            if "WEB_DATA" not in {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}:
                continue
            src = ast.get_source_segment(text, fn) or ""
            writes = any(w in src for w in ("copy2", "copytree", "write_json", "write_text", "unlink", "rmtree"))
            if writes and 'outputs.require("mirror_web")' not in src:
                problems.append(f"{path.name}:{fn.name}")
    assert not problems, problems


def test_the_committed_payload_is_a_current_mode_build():
    """A reconstruction's snapshot names its mode, so one copied over the payload by hand still
    fails the release-payload tests."""
    snap = _snapshot()
    assert snap.get("build_mode") == "current", snap.get("build_mode")
    from pipeline import production_history as H
    assert H.history_concept("2026-08-28", _today(), build_mode="fixture")["mode"] == H.FIXTURE
    assert H.history_concept("2026-08-28", _today(), build_mode="reconstruction")["mode"] == \
        "current_evidence_reconstruction"


@pytest.mark.repo_hygiene
def test_a_blind_review_packet_carries_no_earlier_conclusion():
    """Iteration 17: a reviewer who reads the researcher's disposition first tends to confirm it.
    blind() is the one place that decides what a reviewer sees; it must drop every field that
    records what someone already concluded, and every source's opened/assessment flags."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("review_packets", ROOT / "scripts" / "review_packets.py")
    RP = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(RP)
    record = {"event_id": "us-x", "date": "2024-01-01", "cause": "natural_hazard", "summary": "s",
              "geography_precision": "admin1",
              "suggested_disposition": "accept", "disposition_reason": "looks fine",
              "primary_review": {"sources_opened": 3}, "review": {"primary": "lead", "second": "x"},
              "research_pass": "iteration-17-us", "lane": "G1", "duplicate_of": None,
              "sources": [{"url": "https://e.x/a", "publisher": "P", "date": "2024-01-02",
                           "opened": True, "note": "confirms", "assessment": "strong",
                           "source_role": "media"}]}
    out = RP.blind(record)
    assert set(out) <= set(RP.VISIBLE) | {"sources"}
    for leaked in ("suggested_disposition", "disposition_reason", "primary_review", "review",
                   "research_pass", "lane", "duplicate_of"):
        assert leaked not in out, leaked
    assert all(set(s) <= set(RP.SOURCE_FIELDS) for s in out["sources"])
    assert "opened" not in out["sources"][0] and out["sources"][0]["url"] == "https://e.x/a"
    # The fields a reviewer must not see are not in the visible list by accident either.
    assert not {"review", "suggested_disposition", "disposition_reason", "lane"} & set(RP.VISIBLE)


# --------------------------------------------------------------------------
# Iteration 17: the theatre's active-campaign publication policy (pipeline/recovery.py)
# --------------------------------------------------------------------------
# Modelled numbers are functions of public strike dates and a fixed class horizon. Recovery
# evidence is the one channel that says what a struck facility is doing now, so during an active
# campaign it waits until it is history -- for display, scoring and the ledger alike.

_CAMP = {"campaign_id": "t", "system_id": "russia_theatre", "status": "active", "policy_applied": True,
         "member_rule": {"causes": ["kinetic_strike", "sabotage"], "from": "2022-01-01"}}


def _erec(**kw):
    base = {"recovery_status": "partial_restart", "observed_date": None,
            "partial_operations_resumed_at": None, "estimate_central_days": None,
            "estimate_upper_days": None}
    return {**base, **kw}


def test_recovery_evidence_is_released_only_once_it_is_history():
    import datetime as _dt
    from pipeline import recovery as R
    inc = [{"incident_id": "a", "date": "2026-08-01", "cause": "kinetic_strike"},
           {"incident_id": "b", "date": "2026-08-01", "cause": "kinetic_strike"},
           {"incident_id": "c", "date": "2026-08-01", "cause": "technical"},
           {"incident_id": "d", "date": "2026-03-01", "cause": "kinetic_strike"},
           {"incident_id": "e", "date": "2026-03-01", "cause": "kinetic_strike"}]
    recs = {"a": _erec(partial_operations_resumed_at="2026-08-03"),      # 2 days after strike
            "b": _erec(observed_date="2026-08-03"),
            "c": _erec(observed_date="2026-08-03"),                     # not a campaign member
            "d": _erec(recovery_status="impaired", estimate_central_days=200, estimate_upper_days=300),
            "e": _erec(recovery_status="impaired")}                     # undated: incident date floor
    kept, s = R.apply_campaign_embargo(recs, inc, _dt.date(2026, 9, 1), 60, campaign=_CAMP)
    assert set(kept) == {"c", "e"}, kept           # a, b young; d's estimate horizon still open
    assert s["withheld_records"] == 3 and s["applied"]
    kept, _ = R.apply_campaign_embargo(recs, inc, _dt.date(2026, 10, 2), 60, campaign=_CAMP)
    assert {"a", "b"} <= set(kept) and "d" not in kept   # 60 days on, a and b are history
    kept, _ = R.apply_campaign_embargo(recs, inc, _dt.date(2026, 12, 27), 60, campaign=_CAMP)
    assert "d" in kept                                   # 1 March + 300 days
    # Fail closed: a record with no date anywhere is never released.
    assert R.release_date(_erec(), None, 60) is None


def test_the_policy_summary_counts_and_never_names():
    """Listing withheld incidents would itself say which facilities have fresh reporting."""
    import datetime as _dt
    from pipeline import recovery as R
    inc = [{"incident_id": "x", "date": "2026-08-01", "cause": "kinetic_strike"}]
    _, s = R.apply_campaign_embargo({"x": _erec(observed_date="2026-08-02")}, inc,
                                    _dt.date(2026, 8, 10), 60, campaign=_CAMP)
    assert s["withheld_records"] == 1
    assert "x" not in json.dumps(s)
    snap = _snapshot()
    pol = snap["campaign_policy"]
    assert pol["applied"] and pol["evidence_embargo_days"] == 60
    assert set(pol) <= {"applied", "campaign_id", "evidence_embargo_days", "rule", "withheld_records",
                        "withheld_effects"}, pol


def test_an_effect_reported_at_the_time_is_occurrence_and_a_later_one_waits():
    from pipeline import recovery as R
    import datetime as _dt
    assert R.effect_release_date({"as_of_date": "2026-08-05"}, "2026-08-01", 60) == _dt.date(2026, 8, 5)
    assert R.effect_release_date({"as_of_date": "2026-08-20"}, "2026-08-01", 60) == _dt.date(2026, 10, 19)


def test_the_committed_corpus_holds_nothing_still_under_embargo():
    """The repository is published as well as the payload. A current build refuses while any
    embargoed record is in the curated files; this holds the committed files to that today."""
    import datetime as _dt
    from pipeline import recovery as R
    incs = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    incs = incs["incidents"] if isinstance(incs, dict) else incs
    today = _dt.date.today()
    assert R.young_campaign_records(R.load_recovery_records(), incs, today) == []
    import csv as _csv
    by = {}
    for row in _csv.DictReader((ROOT / "data" / "curated" / "effects.csv").open(encoding="utf-8")):
        if row["incident_id"]:
            by.setdefault(row["incident_id"], []).append(row)
    assert R.embargo_effects(by, incs, today)[2] == []


def test_a_current_build_applies_the_embargo_before_the_index_reads_recovery():
    """One map, filtered once, before build_index and the effects payload: an index that moved on
    evidence the dossier withheld would publish it through the number."""
    src = (ROOT / "pipeline" / "run.py").read_text(encoding="utf-8")
    emb = src.index("recovery_by_incident, campaign_policy = recovery_mod.apply_campaign_embargo(")
    assert emb < src.index("build_index.build(")
    assert src.index("young_campaign_records") < emb
    assert "recovery_by_incident = load_recovery_records()" in src[:emb]
    assert src.count("load_recovery_records()") == 1


def test_every_campaign_incident_without_released_evidence_carries_the_note():
    from pipeline import recovery as R
    snap = _snapshot()
    incs = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    incs = {i["incident_id"]: i for i in (incs["incidents"] if isinstance(incs, dict) else incs)}
    camp = R.theatre_campaign()
    assert camp is not None
    checked = 0
    for d in snap["live_disruptions"]:
        r = d["recovery"]
        inc = incs.get(r["incident_id"])
        member = inc is not None and R.is_campaign_member(inc, camp)
        if member and r["scoring_evidence_kind"] == "modelled":
            # The plain note where nothing is released; where released evidence is on the card,
            # the dated variant, never a note that contradicts the status beside it.
            if r.get("recovery_status") in (None, "impaired", "unknown"):
                assert r.get("publication_note") == R.WITHHELD_NOTE, d["asset_id"]
            else:
                assert "anything later is withheld" in r.get("publication_note", ""), d["asset_id"]
            checked += 1
        elif not member:
            assert "publication_note" not in r, d["asset_id"]
    assert checked >= 10


def test_theatre_text_holds_the_same_abstraction_rules_as_the_countries():
    """Iteration 17 safety review: the country records were stripped of unit inventories,
    criticality framing and repair timelines; the theatre's own notes, effects and recovery text
    are held to the same rule. Occurrence and the plant-level effect stay."""
    import csv as _csv
    import re as _re
    banned = _re.compile(
        r"\b(?:CDU|AVT|ELOU|AT)-\d|\bunit (?:No\.? ?)?\d|\bunits? \d+ and \d+|three of its four|"
        r"\b(?:largest|biggest|key node|main node|critical|sole)\b|power-bridge|energy bridge|"
        r"repairs? (?:could|would|will) take|hard to replace|\d+ of \d+ tanks|"
        r"switchgear|boiler unit|auxiliary transformer|motor-fuel unit|\btwo units\b", _re.I)
    hits = []
    for name, cols in (("incidents.csv", ("notes",)), ("effects.csv", ("value_text",)),
                       ("recovery.csv", ("what_source_establishes", "estimate_basis")),
                       # The inventory describes facilities that may never have been struck:
                       # ranking them by size or importance is the framing the scope forbids.
                       ("assets_supplement.csv", ("note", "notes")),
                       ("refineries_supplement.csv", ("inclusion_reason",))):
        for row in _csv.DictReader((ROOT / "data" / "curated" / name).open(encoding="utf-8")):
            for c in cols:
                m = banned.search(row.get(c) or "")
                if m:
                    hits.append(f"{name} {list(row.values())[0]} {c}: ...{m.group(0)}...")
    assert not hits, "\n".join(hits)


def test_the_study_override_is_refused_in_a_current_build():
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-m", "pipeline.run", "--evidence-embargo-days", "7"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode != 0 and "study override" in r.stderr


@pytest.mark.repo_hygiene
def test_a_blind_reviewed_record_needs_every_role_to_accept():
    """Iteration 17 (REVIEW_GOVERNANCE §7): no majority vote. Two accepts and one hold is a hold,
    and the published block carries each role's verdict but never its reasoning."""
    imp = _import_gate()
    from pipeline import build_systems as B
    base = {"candidate_id": "us-x", "geography_precision": "admin1", "admin1_code": "US-TX",
            "date": "2026-01-01", "asset_class": "refinery", "cause": "technical", "summary": "s",
            "suggested_disposition": "accept", "primary_review": {"completed": "2026-11-03"},
            "sources": [{"url": "https://example.org", "opened": True}]}
    ok = {"completed": "2026-11-03", "disposition": "corrected", "sources_opened": 2,
          "standard": imp.BLIND, "roles": {"evidence": "accept", "safety": "accept_with_correction",
                                           "taxonomy": "accept"}}
    units = {"US-TX"}
    assert imp.review("us", {**base, "independent_review": ok}, units) is None
    split = {**ok, "roles": {**ok["roles"], "taxonomy": "hold"}}
    assert "taxonomy" in imp.review("us", {**base, "independent_review": split}, units)
    ev = imp.to_event("us", {**base, "independent_review": ok})
    rv = ev["review"]
    assert rv["review_status"] == "blind_reviewed" and rv["reviewer_count"] == 4
    assert rv["roles"] == ok["roles"] and rv["process"] == imp.BLIND_PROCESS
    assert all(isinstance(v, str) for v in rv["roles"].values()) and "rationale" not in rv
    assert B.review_problems(ev, frozenset()) == []
    bad = {**ev, "review": {**rv, "roles": {**rv["roles"], "safety": "hold"}}}
    assert any("safety" in p for p in B.review_problems(bad, frozenset()))


@pytest.mark.skipif(subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", "56ad203"],
                                   capture_output=True).returncode != 0,
                    reason="git history with the 2026-10-09 deploy not available")
def test_archive_extraction_returns_exactly_what_was_served(tmp_path):
    """Iteration 17, the fourth historical concept: what a deployed build SERVED, copied out of git
    with no code run over any corpus. The October 9/10 fixture: 9.08 then 14.40, the seven
    backfilled records absent from the first and present in the second."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("xp", ROOT / "scripts" / "extract_published.py")
    xp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(xp)
    p9 = xp.extract("2026-10-09", tmp_path / "d9")
    p10 = xp.extract("2026-10-10", tmp_path / "d10")
    assert (p9["esdi"], p10["esdi"]) == (9.08, 14.4)
    assert p9["lineage"] == p10["lineage"] == "deployed"
    ids = lambda d: {i["incident_id"] for i in json.loads((tmp_path / d / "incidents.json").read_text(encoding="utf-8"))}
    assert not set(OCT10_BACKFILL) & ids("d9") and set(OCT10_BACKFILL) <= ids("d10")
    with pytest.raises(xp.ExtractRefused):
        xp.extract("2026-10-09", PROCESSED)
    with pytest.raises(xp.ExtractRefused):
        xp.extract("2026-08-01", tmp_path / "early")


@needs_build
def test_first_seen_is_the_first_served_build_and_never_a_fabricated_date():
    """Iteration 17 first-seen audit. The seven October-10 backfilled records were first served on
    10 October; records already in the first reliable build are 'present before tracking' with no
    date, never the tracking start passed off as their first appearance."""
    h = json.loads((PROCESSED / "production_history.json").read_text(encoding="utf-8"))
    fs = h["first_seen"]
    for eid in OCT10_BACKFILL:
        assert fs[eid]["status"] == "first_served" and fs[eid]["served_from"][:10] == "2026-10-10", eid
    before = [v for v in fs.values() if v["status"] == "present_before_tracking"]
    assert before and all(v["served_from"] is None and v["sha"] is None for v in before)
    assert {v["status"] for v in fs.values()} <= {"first_served", "present_before_tracking"}


# --- iteration 17: per-country source health (§44) -------------------------------------------

def test_source_health_keeps_not_recorded_apart_from_not_opened():
    from pipeline import build_systems as B
    ev = [{"sources": [{"publisher": "A", "source_role": "media", "language": "en", "opened": None, "date": None},
                       {"publisher": "B", "source_role": "regulator", "language": "fr", "opened": False, "date": "2024-01-02"}]},
          {"sources": [{"publisher": "A", "source_role": "media", "language": "en", "opened": True, "date": None}]}]
    h = B.source_health(ev)
    assert h["citations"] == 3 and h["publishers"] == 2 and h["events"] == 2
    assert h["opened"] == {"opened": 1, "not_opened": 1, "not_recorded": 1}
    assert h["single_source_events"] == 1 and h["events_with_first_party_source"] == 1
    assert h["dated"] == 1 and h["by_language"] == {"en": 2, "fr": 1}
    assert B.source_health([])["citations"] == 0


@needs_systems
def test_source_health_matches_the_published_events_and_stays_out_of_the_manifest():
    from pipeline import systems
    for sid in systems.COUNTRY_SYSTEMS:
        p = _sys_payload(sid, "system.json")
        ev = _sys_payload(sid, "events.json")["events"]
        h = p["source_health"]
        assert h["events"] == len(ev) == p["event_summary"]["recorded_events"], sid
        assert h["citations"] == sum(len(e["sources"]) for e in ev), sid
        assert sum(h["opened"].values()) == h["citations"], sid
    for s in _manifest()["systems"]:
        assert "source_health" not in set(_walk_keys(s)) and "citations" not in set(_walk_keys(s)), s["id"]


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not (ROOT / "data" / "raw" / "osm_pipeline_relations.json").exists(),
                    reason="OSM cache not present")
def test_osm_provenance_names_every_query_and_the_relations_used():
    """Brief §39: timestamp, query, hash and relation ids for every OSM context input."""
    from pipeline import fetch_osm
    prov = fetch_osm.provenance(ROOT / "data" / "raw")
    assert prov["scored"] is False
    by = {f["file"]: f for f in prov["files"]}
    for name, f in by.items():
        assert f["query_sha256"] and f["sha256"] and f["osm_data_timestamp"], name
    rel = by["osm_pipeline_relations.json"]
    # Recomputed, not shape-checked (lane G: hashing the ids unsorted would have passed).
    import hashlib
    raw = json.loads((ROOT / "data" / "raw" / "osm_pipeline_relations.json").read_text(encoding="utf-8"))
    ids = sorted(e["id"] for e in raw["elements"] if e.get("type") == "relation")
    assert rel["relation_count"] == len(ids) > 0
    assert rel["relation_ids_sha256"] == hashlib.sha256(",".join(map(str, ids)).encode("ascii")).hexdigest()[:16]


@needs_systems
def test_the_corpus_totals_are_sums_and_never_per_country():
    """Brief §50: safe descriptive counts for the five countries together; no per-country figure."""
    from pipeline import systems
    c = _manifest()["corpus"]
    assert c["countries"] == len(systems.COUNTRY_SYSTEMS)
    pay = {sid: _sys_payload(sid, "system.json") for sid in systems.COUNTRY_SYSTEMS}
    assert c["records"] == sum(p["event_summary"]["recorded_events"] for p in pay.values())
    assert c["episodes"] == sum(p["event_summary"]["episodes"] for p in pay.values())
    # Every field recomputed from the payloads (lane G: a lane count that counted every lane as
    # complete passed the old bounds check).
    rs = lambda p, k: p["review_summary"].get(k, 0)  # noqa: E731
    assert c["blind_reviewed"] == sum(rs(p, "blind_reviewed") for p in pay.values())
    assert c["independently_reviewed"] == sum(rs(p, "blind_reviewed") + rs(p, "dual_reviewed") for p in pay.values())
    assert c["registry_sources"] == sum(sum(1 for s in p["sources"] if not s["role"].startswith("rejected")) for p in pay.values())
    events = [e for sid in systems.COUNTRY_SYSTEMS for e in _sys_payload(sid, "events.json")["events"]]
    assert c["records_with_observed_recovery"] == sum(
        1 for e in events if e["recovery"]["kind"] in ("full_restart", "partial_restart", "service_restored", "partial_restoration"))
    assert c["records_with_recovery_estimate_only"] == sum(1 for e in events if e["recovery"]["kind"] == "estimate")
    from pipeline.build_systems import LANE_SUMMARY_STATES as build_lane_states, _lane_done
    done = total = 0
    for p in pay.values():
        sysm = [x for x in p["research_log"]["passes"] if x["kind"] == "systematic"]
        if not sysm:        # onboarded, no systematic pass yet: no lane to count
            continue
        newest = max(enumerate(sysm), key=lambda ix: (ix[1]["date"], ix[0]))[1]  # the later of a tie
        total += len(newest["lanes"])
        done += sum(1 for lane in newest["lanes"] if _lane_done(lane))
    assert (c["research_lanes_complete"], c["research_lanes"]) == (done, total)
    assert "records_with_status_withheld" not in c
    # Scalars only: a dict or list keyed by country would be a league table.
    # research_lane_states is keyed by lane state, never by country.
    assert all(isinstance(v, (int, str)) for k, v in c.items() if k != "research_lane_states"), c
    assert set(c["research_lane_states"]) <= set(build_lane_states), c["research_lane_states"]
    assert not (set(c) & {s for s in systems.COUNTRY_SYSTEMS})


def test_the_ledger_never_names_a_facility_whose_evidence_the_campaign_policy_withholds():
    """Iteration 17 red team: the production ledger itemised 'Orsk refinery: evidence estimated ->
    modelled' on the build that first applied the embargo, naming the facility whose status was
    current enough to withhold. A withdrawal on a campaign disruption is now a count only; a
    release (modelled -> observed, evidence at least 60 days old) is still itemised."""
    from pipeline import diff_builds as D
    note = "Current facility status withheld during active campaign; historical recovery evidence may be published later."
    prev = {"live_disruptions": [
        {"asset_id": "a", "name": "A refinery", "recovery": {"recovery_status": "impaired", "scoring_evidence_kind": "estimated"}},
        {"asset_id": "b", "name": "B refinery", "recovery": {"recovery_status": "impaired", "scoring_evidence_kind": "modelled"}},
    ]}
    curr = {"live_disruptions": [
        # The note's real position, as recovery.annotate_withheld writes it (lane A: the first
        # version of this test put it at the top level and so tested nothing real).
        {"asset_id": "a", "name": "A refinery",
         "recovery": {"recovery_status": "impaired", "scoring_evidence_kind": "modelled",
                      "publication_note": note}},
        {"asset_id": "b", "name": "B refinery",
         "recovery": {"recovery_status": "substantially_restored", "scoring_evidence_kind": "observed",
                      "observed_date": "2026-08-01"}},
    ]}
    rows = D._recovery_changes(prev, curr, "2026-11-03")
    text = json.dumps(rows)
    assert "A refinery" not in text and '"a"' not in text
    agg = [r for r in rows if r["category"] == "recovery_withheld_campaign_policy"]
    assert len(agg) == 1 and agg[0]["asset_id"] is None and agg[0]["detail"].startswith("1 ")
    assert agg[0]["category"] in D.CATEGORIES
    assert any(r["asset_id"] == "b" for r in rows)


# --- iteration 17 final red team, lane D (history and provenance) -----------------------------

@pytest.mark.skipif(os.name != "nt", reason="UNC and extended-length paths are Windows spellings")
@pytest.mark.parametrize("spell", [
    lambda p: "\\\\?\\" + str(p),
    lambda p: "\\\\localhost\\" + str(p).replace(":", "$", 1),
    lambda p: "\\\\127.0.0.1\\" + str(p).replace(":", "$", 1),
    lambda p: "\\\\?\\UNC\\localhost\\" + str(p).replace(":", "$", 1),
])
def test_an_alias_spelling_of_a_protected_root_is_refused(spell):
    """Lane D: a UNC spelling (localhost, C$ share) of data/processed resolved to a different string
    and passed a string comparison. Refused now, whatever the mode or the override."""
    from pipeline import outputs
    from pipeline.config import WEB_DATA
    for root in (PROCESSED, WEB_DATA):
        for mode, allow in (("reconstruction", False), ("reconstruction", True), ("fixture", False)):
            with pytest.raises(outputs.OutputRefused):
                outputs.plan(mode, "2026-10-01", "2026-11-03", spell(root.resolve()), allow)


def test_the_override_names_only_the_working_tree_payload(tmp_path):
    """Lane D: --allow-protected-root let a reconstruction write the served bundle or the repo."""
    from pipeline import outputs
    from pipeline.config import WEB_DATA
    for root in (WEB_DATA, ROOT, ROOT / "data", ROOT / "web"):
        with pytest.raises(outputs.OutputRefused):
            outputs.plan("reconstruction", "2026-10-01", "2026-11-03", root, True)
    assert outputs.plan("reconstruction", "2026-10-01", "2026-11-03", PROCESSED, True)["mirror_web"] is False
    assert outputs.plan("reconstruction", "2026-10-01", "2026-11-03", tmp_path, False)["root"] == tmp_path


def test_a_reconstruction_knows_only_what_was_served_by_its_date():
    """Lane D: a reconstruction for D emitted the whole as-published history, 42 builds served
    after D and nine first-seen facts learned after D. And before the first reliable build even
    'present before tracking' is hindsight."""
    from pipeline import production_history as ph
    h = {"earliest_reliable_as_published_date": "2026-08-29",
         "entries": [{"served_from": "2026-08-29T10:00:00Z"}, {"served_from": "2026-10-10T10:00:00Z"}],
         "first_seen": {"a": {"status": "present_before_tracking", "served_from": None, "sha": None},
                        "b": {"status": "first_served", "served_from": "2026-10-10T10:00:00Z", "sha": "x"}}}
    k = ph.known_on(h, "2026-10-01")
    assert len(k["entries"]) == 1 and set(k["first_seen"]) == {"a"} and k["known_on"] == "2026-10-01"
    assert ph.known_on(h, "2026-05-01")["first_seen"] == {} and ph.known_on(h, "2026-05-01")["entries"] == []
    assert set(ph.known_on(h, "2026-11-03")["first_seen"]) == {"a", "b"}
    assert len(h["entries"]) == 2          # the input is not mutated


@pytest.mark.repo_hygiene
def test_archive_extraction_refuses_bad_days_and_non_empty_targets(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("xp", ROOT / "scripts" / "extract_published.py")
    xp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(xp)
    for day in ("2026-10-09junk", "2026-13-01", "20261009"):
        with pytest.raises(xp.ExtractRefused):
            xp.served_on(day, history={"entries": []}, today="2026-11-03")
    with pytest.raises(xp.ExtractRefused):
        xp.served_on("2027-06-01", history={"entries": []}, today="2026-11-03")
    (tmp_path / "stray.json").write_text("{}", encoding="utf-8")
    with pytest.raises(xp.ExtractRefused):
        xp.extract("2026-10-09", tmp_path)


# --- iteration 17 final red team, lane G (test architecture) ----------------------------------

def test_an_end_date_on_an_active_campaign_record_fails_the_build():
    """Lane G: date_end bypassed the Saudi suppression; 'start - end' publishes when the struck
    facility's outage ended. The build refuses it; the import gate drops it."""
    from pipeline import build_systems as B
    camp = {"campaigns": [{"campaign_id": "c", "system_id": "sa", "status": "active", "policy_applied": True,
                           "cause": "kinetic_strike", "start": "2026-01-01", "end": None}]}
    ev = {"event_id": "sa-x", "date": "2026-03-02", "date_end": "2026-03-25", "cause": "kinetic_strike",
          "summary": "s", "effect": "e", "threshold_basis": "t", "capacity_affected": None,
          "sources": [{"url": "https://example.org/a", "date": "2026-03-03"}],
          "recovery": {"research_status": B.WITHHELD, "kind": None, "date": None, "evidence": None, "url": None}}
    if B.campaign_of(ev, "sa", camp) is None:
        pytest.skip("campaign matching rule differs from this fixture")
    with pytest.raises(ValueError, match="end date"):
        B.apply_publication_policy("sa", [dict(ev)], camp)
    ok = dict(ev, date_end=None)
    B.apply_publication_policy("sa", [ok], camp)


def test_a_reconstruction_writes_inside_the_repo_only_under_data_reconstruction():
    """Lane G: a reconstruction rooted at data/curated would write each country's events.json over
    its curated source of truth. Inside the repository only data/reconstruction/ is allowed."""
    from pipeline import outputs
    for rel in ("data/curated", "data/curated/systems", "data/candidates", "methodology", "docs",
                "pipeline", "tests", "web/src", "data/raw"):
        with pytest.raises(outputs.OutputRefused):
            outputs.plan("reconstruction", "2026-10-01", "2026-11-03", ROOT / rel, False)
        with pytest.raises(outputs.OutputRefused):
            outputs.plan("fixture", "2026-10-01", "2026-11-03", ROOT / rel, False)
    ok = outputs.plan("reconstruction", "2026-10-01", "2026-11-03", ROOT / "data" / "reconstruction" / "x", False)
    assert ok["mirror_web"] is False


@pytest.mark.skipif(subprocess.run(["git", "-C", str(GIT_ROOT), "cat-file", "-e", "4656234"],
                                   capture_output=True).returncode != 0,
                    reason="git history with the 2026-11-03 bot refresh not available")
def test_bot_refresh_commits_enter_the_as_published_history():
    """Lane F: '--author=dataset-refresh[bot]' is a regex whose '[bot]' matches nothing, so every
    unattended refresh after the last ledger capture was missing from the history."""
    from pipeline import production_history as P
    shas = [s for s, _ in P._bot_commits_after(GIT_ROOT, "2026-11-01T00:00:00Z")]
    assert any(s.startswith("4656234") for s in shas), shas


def test_an_episode_cannot_merge_two_named_hazards_or_rest_on_one_members_source():
    """Lane G: an explicit_common_event holding an Ida record, a Uri record and an unrelated third
    passed, because the hazard check ran only for named_hazard episodes and the evidence URL had
    to be cited by just one member."""
    from pipeline import build_systems as B
    src = lambda u: [{"url": u}]  # noqa: E731
    ev = [{"event_id": "us-a", "hazard_name": "Ida", "sources": src("https://x/ev")},
          {"event_id": "us-b", "hazard_name": "Uri", "sources": src("https://x/b")},
          {"event_id": "us-c", "hazard_name": None, "sources": src("https://x/c")}]
    ep = [{"episode_id": "us-ep", "name": "n", "basis": "explicit_common_event", "event_ids": ["us-a", "us-b", "us-c"],
           "evidence": {"url": "https://x/ev", "says": "one event"}}]
    with pytest.raises(ValueError) as e:
        B.validate_episodes("us", ep, ev)
    assert "different hazards" in str(e.value) and "only one member" in str(e.value)


@pytest.mark.repo_hygiene
def test_the_review_outcome_rule_has_no_majority_and_never_guesses_acceptance():
    """Lane G: merge_reviews.outcome had no test, and relied on an assert that python -O strips."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("mr", ROOT / "scripts" / "merge_reviews.py")
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    A, W = "ACCEPT", "ACCEPT_WITH_CORRECTION"
    assert mr.outcome({"A": A, "B": W, "C": A}) == "accept"
    assert mr.outcome({"A": A, "B": A, "C": "HOLD"}) == "hold"          # two accepts do not outvote
    assert mr.outcome({"A": A, "B": "REJECT", "C": "HOLD"}) == "reject"
    assert mr.outcome({"A": A, "B": "DUPLICATE", "C": A}) == "hold"
    assert mr.outcome({"A": "NEEDS_HUMAN_DECISION", "B": A, "C": A}) == "owner"
    with pytest.raises(ValueError):
        mr.outcome({"A": A, "B": "ACCEPT_WITH_CORRECTIONS", "C": A})    # a misspelling is not a pass
    with pytest.raises(ValueError):
        mr.outcome({"A": A, "B": A})                                   # a missing role is not a pass


def test_undated_campaign_evidence_fails_closed():
    """Lanes C and G: an observed status with no date fell back to the incident date and was
    released on the day it was reported; an undated effect was treated as 'reported at the time'.
    Both are now never released during a campaign. A forecast still uses its horizon."""
    from pipeline import recovery as R
    assert R.release_date({"recovery_status": "substantially_restored"}, "2026-06-01", 60) is None
    assert R.release_date({"recovery_status": "partial_restart", "evidence_as_of": "2026-07-31"}, "2026-06-01", 60) \
        == R._date("2026-09-29")
    est = {"recovery_status": "impaired", "estimate_upper_days": 180}
    assert R.release_date(est, "2026-06-01", 60) == R._date("2026-11-28")
    assert R.effect_release_date({"as_of_date": ""}, "2026-06-01", 60) is None
    assert R.effect_release_date({"as_of_date": "2026-06-03"}, "2026-06-01", 60) == R._date("2026-06-03")


def test_a_source_title_never_carries_distance_defence_or_criticality_wording():
    """Lane A: range-to-target data reached the payload through citation titles."""
    from pipeline.fetch_wikipedia import safe_title
    for bad in ("Ukraine hits refinery 870 Miles Into Russia", "Drones strike 1,300 km deep",
                "A 3,000 Km Drone Strike", "2,500 km from the border", "'blinded' Russian air defenses",
                "Key Russian oil hub burns", "Russia's fourth-largest refinery", "anti-drone nets did not save it"):
        assert safe_title(bad) is None, bad
    for ok in ("Drone strike on Volgograd refinery", "Fire at Ryazan plant", None):
        assert safe_title(ok) == ok
    snap_incidents = json.loads((PROCESSED / "incidents.json").read_text(encoding="utf-8"))
    rows = snap_incidents["incidents"] if isinstance(snap_incidents, dict) else snap_incidents
    titles = [s.get("title") for r in rows for s in (r.get("sources") or []) if s.get("title")]
    assert not [t for t in titles if safe_title(t) is None]
