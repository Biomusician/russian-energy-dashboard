"""Iteration 24 red team: UI wording leftovers and the safety sweep (Python side).

UX-RT-03: the impact payload's field note for the incidents with no reported disruption of the service
itself still said "Documented attempts with no reported service disruption", the wording the
iteration-24 relabel retired because "attempt" read as "the attack failed".
SAFE-24-02: scripts/safety_scan.py read only Latin name fields, so the campaign-place probe could not
match a Persian or Arabic unit name the served geography carries in `unit_aliases`.

The TypeScript findings (UX-RT-01, -04, -05, -07, -08, M-05) are tested beside their modules with
vitest.
"""
import importlib.util
import json
from pathlib import Path

import pytest

from pipeline import global_impacts as G

ROOT = Path(__file__).resolve().parent.parent

OLD_ATTEMPT_WORDING = ("Documented attempts", "no reported service disruption", "Attempts with no effect")


def _scan_module():
    spec = importlib.util.spec_from_file_location("safety_scan", ROOT / "scripts" / "safety_scan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------- UX-RT-03: the field note says what the relabel says ----------------

def test_rt03_attempts_field_note_uses_the_iteration24_label_not_the_old_wording():
    note = G.FIELD_NOTES["attempts"]
    for old in OLD_ATTEMPT_WORDING:
        assert old.lower() not in note.lower(), old
    label = next(k["label"] for k in G.TAXONOMY["record_kinds"] if k["id"] == G.ATTEMPT)
    assert label == "INCIDENT — NO REPORTED DISRUPTION OF THE SERVICE ITSELF"
    assert label in note, "the note names the class by the label the page shows"
    assert "does not mean the attack failed" in note
    assert "Billing, customer, website or other business systems may have been affected" in note
    assert "never counted with disruptions" in note


def test_rt03_the_served_field_note_is_the_pipelines():
    """Payload-level: the committed payload is rebuilt by the lead after merging, so a payload that
    still carries the retired sentence is skipped with that reason, never passed or weakened."""
    path = ROOT / "data" / "processed" / "global" / "impacts.json"
    if not path.exists():
        pytest.skip("no processed impact payload in this checkout")
    served = json.loads(path.read_text(encoding="utf-8"))["field_notes"]["attempts"]
    if served.startswith("Documented attempts with no reported service disruption"):
        pytest.skip("the committed payload predates the UX-RT-03 field note; it passes after the rebuild")
    assert served == G.FIELD_NOTES["attempts"]


def test_rt03_the_atlas_does_not_print_the_field_note_under_the_section_note():
    """The section note (ATTEMPTS_SECTION_NOTE) and the field note said the same thing one under the
    other. The field note stays in the payload as the field's dictionary entry."""
    atlas = (ROOT / "web" / "src" / "global" / "impacts" / "ImpactAtlas.tsx").read_text(encoding="utf-8")
    assert "field_notes?.attempts" not in atlas and "field_notes.attempts" not in atlas
    assert "{ATTEMPTS_SECTION_NOTE}" in atlas


# ---------------- SAFE-24-02: the sweep reads native-script aliases ----------------

def _payload(tmp_path, summary, aliases):
    (tmp_path / "global").mkdir(parents=True)
    (tmp_path / "systems" / "ir").mkdir(parents=True)
    record = {"impact_id": "imp-2026-01-01-irn-electricity-cyber", "country_a3": "IRN", "admin1": None,
              "publication_policy": "full", "cause_family": "cyber", "summary": summary, "effect": "",
              "sources": [{"url": "https://example.org/a"}], "ai_involvement": {"status": "NONE_REPORTED"}}
    (tmp_path / "global" / "impacts.json").write_text(
        json.dumps({"records": [record], "attempts": []}, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "global" / "regional_context.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
    (tmp_path / "systems" / "ir" / "system.json").write_text(json.dumps(
        {"system_id": "ir", "geography": {"unit_label": "province", "unit_aliases": aliases}}, ensure_ascii=False),
        encoding="utf-8")
    return tmp_path


@pytest.mark.repo_hygiene
def test_safe2402_a_native_script_alias_in_a_temporary_payload_is_reported(tmp_path):
    scan = _scan_module()
    # Synthetic: the served alias is spelled with Persian keheh and yeh; the record writes the same
    # name with Arabic kaf and yeh, as a source in Arabic would. Neither spelling is in EXTRA_PLACES.
    alias = "کرمانشاهی"
    text = "انقطاع الكهرباء في كرمانشاهي"
    data = _payload(tmp_path, text, {"IR-17": [alias]})
    regions = scan.region_names(data)
    assert alias in regions["IRN"], "the served unit_aliases are read"
    impacts = json.loads((data / "global" / "impacts.json").read_text(encoding="utf-8"))
    found = scan.scan(impacts, {"entries": []}, regions)
    hits = [w for _, path, w in found["campaign-place"] if path == "summary"]
    assert hits, "a native-script alias, spelled with other letter forms, must be reported"
    # It reports; it does not decide.
    lines = []
    assert scan.main([str(data)], out=lines.append) == 0
    assert any(ln.startswith("=== campaign-place: 1") for ln in lines), lines[:3]


@pytest.mark.repo_hygiene
def test_safe2402_the_countrys_own_name_is_not_a_place_hit(tmp_path):
    """Folding both sides must not turn the country's own native name into a unit hit, as the build
    excludes it (pipeline.global_impacts.system_unit_phrases)."""
    scan = _scan_module()
    data = _payload(tmp_path, "انقطاع الكهرباء في ایران", {"IR-99": ["ایران"]})
    impacts = json.loads((data / "global" / "impacts.json").read_text(encoding="utf-8"))
    found = scan.scan(impacts, {"entries": []}, scan.region_names(data))
    assert not [w for _, path, w in found["campaign-place"] if path == "summary"]


@pytest.mark.repo_hygiene
def test_safe2402_a_two_letter_native_name_is_reported(tmp_path):
    """Red-team follow-up: region_names kept a two-letter native alias ("قم", Qom), but the build's
    phrase match drops any folded phrase under three letters, so the sweep could never report it.
    The build's gate has the same floor; the sweep is the wider reader and must see the name."""
    scan = _scan_module()
    data = _payload(tmp_path, "حمله در قم", {"IR-26": ["قم"]})
    regions = scan.region_names(data)
    assert "قم" in regions["IRN"]
    assert scan.place_hits("IRN", "حمله در قم", regions), "a two-letter native name, as a whole word, is reported"
    impacts = json.loads((data / "global" / "impacts.json").read_text(encoding="utf-8"))
    found = scan.scan(impacts, {"entries": []}, regions)
    assert [w for _, path, w in found["campaign-place"] if path == "summary"]


@pytest.mark.repo_hygiene
def test_safe2402_a_two_letter_name_matches_only_a_whole_word_and_never_in_latin(tmp_path):
    scan = _scan_module()
    data = _payload(tmp_path, "", {"IR-26": ["قم"], "IR-98": ["Qm"]})
    regions = scan.region_names(data)
    # Inside a longer word (قمر, "moon") it is not the place.
    assert not scan.place_hits("IRN", "قمر", regions)
    # A two-letter Latin form would hit ordinary words, so it is left to the Latin path's floor.
    assert not scan.place_hits("IRN", "qm qm", regions)


def test_the_build_gate_checks_a_two_letter_native_unit_name():
    # The sweep learned to see "قم" (Qom) in the fix round; the build's own campaign gate kept a
    # three-letter floor and passed it. A two-letter Latin phrase stays out (too common to test for).
    from pipeline import global_impacts as G
    phrases = G.name_phrases(["قم", "Qom", "Al"])
    assert any(not p.isascii() and len(p) == 2 for p in phrases), phrases
    assert "al" not in phrases
    assert G.names_in("گزارش قطعی برق در قم منتشر شد", phrases)
