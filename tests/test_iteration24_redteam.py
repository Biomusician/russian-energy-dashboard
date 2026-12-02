"""Iteration 24 red team: What's New and the build ledger (pipeline/whats_new.py,
pipeline/diff_builds.py, pipeline/build_manifest.py).

Each test fails on the code before its fix:

1. UX-RT-02 / SAFE-24-01 / M-03: a reworded explanation of the placement rule (Iran and Iraq) was
   served as "The rule for where records are placed changed."
2. DF-03 / M-08: a citation's role or date corrected on an unchanged address was never reported on
   a country record, and a replaced theatre citation was served as "1 new source(s)".
3. M-04: corrections to an impact record were not reported at all, and an evidence category moved
   by a correction alone was filed as "evidence strengthened" (more or better evidence found).
4. M-09: no scoring code was fingerprinted, so a code-only change to the index was served as "No
   input to this build changed ... the same methodology".

Fix round (an independent review of the first fix): a theatre citation corrected on an unchanged
address, and a country citation's publisher, language or title corrected, were still unreported; a
moved code fingerprint was shown as "The measurement changed" although the group hashes the
explanation text too; and the served-panel test accepted a panel without the new category forever.
"""
import copy
import json
import shutil
from pathlib import Path

from pipeline import build_manifest, diff_builds, whats_new as W
from tests import test_whats_new as T

ROOT = Path(__file__).resolve().parent.parent


def _derive(prev, curr, ledger=None):
    return W.derive(prev, curr, ledger or T.QUIET, T.CMP)


# --- 1. a reworded placement reason is wording, not a rule change ---------------------------------------

def _placement(sid, reason, kinetic="country", **kw):
    return T._system(sid, geography={"precision_policy": {"kinetic": kinetic, "reason": reason}}, **kw)


def test_a_reworded_placement_reason_is_wording_not_a_rule_change():
    prev = T._state(ir=(_placement("ir", "Strikes are reported now."), []))
    curr = T._bump(prev)
    curr["systems"]["ir"]["system"]["geography"]["precision_policy"]["reason"] = "Strikes are being reported now."
    ch = T._changes(_derive(prev, curr), "ir")
    assert [c["category"] for c in ch] == ["build_only"]
    assert ch[0]["notes"] == [W.PLACEMENT_REWORDED]
    assert "rule for where records are placed changed" not in json.dumps(ch)


def test_a_reworded_placement_reason_beside_a_link_check_is_still_not_a_rule_change():
    """Iraq: the link re-check kept the generic "wording changed" line from appearing, so the
    reworded reason was the methodology line or nothing."""
    prev = T._state(iq=(_placement("iq", "a"), []))
    curr = T._bump(prev)
    s = curr["systems"]["iq"]["system"]
    s["geography"]["precision_policy"]["reason"] = "b"
    s["citation_quality"] = {"link_check_date": "2026-11-12"}
    ch = T._changes(_derive(prev, curr), "iq")
    assert [c["category"] for c in ch] == ["link_health", "build_only"]
    assert T._cat(ch, "methodology") is None


def test_a_changed_placement_rule_is_still_a_rule_change_whatever_its_reason_says():
    prev = T._state(ir=(_placement("ir", "a"), []))
    curr = T._bump(prev)
    curr["systems"]["ir"]["system"]["geography"]["precision_policy"] = {"kinetic": "admin1", "reason": "a"}
    ch = T._changes(_derive(prev, curr), "ir")
    assert T._cat(ch, "methodology")["notes"] == ["The rule for where records are placed changed."]
    assert T._cat(ch, "build_only") is None


# --- 2. sources: a corrected role or date, and a replaced address ---------------------------------------

def _src(url, date="2022-05-21", role="media"):
    return {"url": url, "date": date, "source_role": role, "publisher": "P"}


def test_a_source_role_or_date_corrected_on_the_same_address_is_a_sources_correction():
    for field, value in (("source_role", "official"), ("date", "2022-05-22")):
        prev = T._state(ca=(T._system("ca"), [T._event("ca-a", "2022-05-21", sources=[_src("https://x.org/a")])]))
        curr = T._bump(prev)
        curr["systems"]["ca"]["events"]["events"][0]["sources"][0][field] = value
        (item,) = T._cat(T._changes(_derive(prev, curr), "ca"), "data_correction")["items"]
        assert item["fields"] == ["sources"], field


def test_a_publisher_or_title_corrected_on_the_same_address_is_a_sources_correction():
    """Fix round: (url, date, source_role) still missed a corrected publisher, language or title,
    which the served country citations carry too."""
    for field, value in (("publisher", "Corrected Publisher Ltd"), ("language", "zz-corrected"),
                         ("title_en", "A corrected title")):
        prev = T._state(ca=(T._system("ca"), [T._event("ca-a", "2022-05-21", sources=[_src("https://x.org/a")])]))
        curr = T._bump(prev)
        curr["systems"]["ca"]["events"]["events"][0]["sources"][0][field] = value
        (item,) = T._cat(T._changes(_derive(prev, curr), "ca"), "data_correction")["items"]
        assert item["fields"] == ["sources"], field
        # Labels only: the corrected value is never repeated.
        assert value not in json.dumps(_derive(prev, curr)), field


def test_a_source_opened_by_a_reviewer_is_not_a_sources_correction():
    """Whether a reviewer opened a citation is a fact about the review, not about what the record
    cites; the order of the citations is not a correction either."""
    two = [_src("https://x.org/a"), _src("https://x.org/b")]
    prev = T._state(ca=(T._system("ca"), [T._event("ca-a", "2022-05-21", sources=copy.deepcopy(two))]))
    curr = T._bump(prev)
    srcs = curr["systems"]["ca"]["events"]["events"][0]["sources"]
    srcs.reverse()
    srcs[0]["opened"] = True
    assert T._cat(T._changes(_derive(prev, curr), "ca"), "data_correction") is None


def test_a_link_check_alone_is_not_a_sources_correction():
    prev = T._state(ca=(T._system("ca"), [T._event("ca-a", "2022-05-21", sources=[_src("https://x.org/a")])]))
    curr = T._bump(prev)
    curr["systems"]["ca"]["events"]["events"][0]["sources"][0]["link_check"] = "reachable"
    assert T._cat(T._changes(_derive(prev, curr), "ca"), "data_correction") is None


def _incident(urls):
    return {"incident_id": "i-urengoy", "asset_id": "a1", "asset_name": "Urengoy pipeline", "date": "2022-12-20",
            "date_precision": "day", "cause": "explosion", "confidence": "confirmed",
            "sources": [{"url": u} for u in urls]}


def _ledger(before, after):
    return diff_builds.diff(T._snap("2026-11-11", 7.0), T._snap("2026-11-12", 7.0),
                            [_incident(before)], [_incident(after)], [], [])


def test_a_replaced_theatre_citation_is_a_replacement_not_a_new_source():
    led = _ledger(["https://home.example/"], ["https://home.example/news/urengoy-article"])
    (row,) = led["changes"]
    assert row["category"] == "source_replaced" and row["nature"] == "data"
    assert row["removed_urls"] == ["https://home.example/"]
    assert "new source" not in row["detail"]
    rows = W.theatre_changes(led)
    assert rows == [{"category": "data_correction", "notes": [W.THEATRE_NOTE["source_replaced"]]}]
    assert "added" not in json.dumps(rows)


def test_an_added_and_a_removed_theatre_citation_keep_their_own_names():
    added = _ledger(["https://a.example/1"], ["https://a.example/1", "https://a.example/2"])
    assert [c["category"] for c in added["changes"]] == ["source_added"]
    removed = _ledger(["https://a.example/1", "https://a.example/2"], ["https://a.example/1"])
    assert [c["category"] for c in removed["changes"]] == ["source_removed"]
    assert W.theatre_changes(removed)[0]["notes"] == [W.THEATRE_NOTE["source_removed"]]
    assert _ledger(["https://a.example/1"], ["https://a.example/1"])["changes"] == []


def _cited(url, date, publisher, title="Pipeline explosion"):
    return {"url": url, "date": date, "publisher": publisher, "title": title, "source_type": "news_agency"}


def test_a_theatre_citation_corrected_on_the_same_address_is_a_record_row():
    """Fix round: the theatre compared addresses only, so a citation's date and publisher corrected
    on an unchanged address left only the incident-file row, and What's New then said "No published
    event record changed", which was false: incidents.json serves both."""
    before, after = _incident([]), _incident([])
    before["sources"] = [_cited("https://x/a", "2022-12-21", "AP")]
    after["sources"] = [_cited("https://x/a", "2022-12-20", "Reuters")]
    prev, curr = T._snap("2026-11-11", 7.0), T._snap("2026-11-12", 7.0)
    curr["build_inputs"]["groups"]["incident_corpus"] = "moved"
    led = diff_builds.diff(prev, curr, [before], [after], [], [])
    assert sorted(c["category"] for c in led["changes"]) == ["incident_corpus_changed", "source_revised"]
    (row,) = [c for c in led["changes"] if c["category"] == "source_revised"]
    assert row["nature"] == "data" and row["record_class"] == "correction" and row["id"] == "i-urengoy"
    assert row["fields"] == ["date", "publisher"] and row["urls"] == ["https://x/a"]
    rows = W.theatre_changes(led)
    assert rows == [{"category": "data_correction", "notes": [W.THEATRE_NOTE["source_revised"]]}]
    assert "No published event record changed." not in json.dumps(rows)


def test_reordered_or_link_checked_theatre_citations_are_no_row_and_a_kept_address_still_reports_beside_a_swap():
    a, b = _cited("https://x/a", "2022-12-21", "AP"), _cited("https://x/b", "2022-12-21", "TASS")
    before, after = _incident([]), _incident([])
    before["sources"] = [a, b]
    after["sources"] = [dict(b, link_check="reachable"), a]
    assert diff_builds.diff(T._snap("2026-11-11", 7.0), T._snap("2026-11-12", 7.0),
                            [before], [after], [], [])["changes"] == []
    # One address swapped and the kept one's title corrected: both are said.
    after["sources"] = [dict(a, title="Corrected"), _cited("https://x/c", "2022-12-22", "AFP")]
    led = diff_builds.diff(T._snap("2026-11-11", 7.0), T._snap("2026-11-12", 7.0), [before], [after], [], [])
    assert [c["category"] for c in led["changes"]] == ["source_replaced", "source_revised"]
    assert led["changes"][1]["fields"] == ["title"]


# --- 3. impact-layer corrections ---------------------------------------------------------------------------

def _rec(iid="imp-a", category="MODERATE", **kw):
    r = {"impact_id": iid, "date": "2024-01-01", "date_precision": "day", "country_a3": "USA",
         "country_name": "United States of America", "sector": "electricity", "record_kind": "disruption",
         "first_published": "2026-11-12", "publication_policy": "standard",
         "summary": "A storm cut power.", "effect": "About 10,000 customers lost power.",
         "civilian_service_impact": [{"service": "electricity", "affected": {"value": 10000}}],
         "evidence_confidence": {"category": category, "score": 60}, "origin_count": 2,
         "attribution": {"status": "NOT_APPLICABLE", "actor": None, "statement": None},
         "ai_involvement": {"status": "NONE_REPORTED", "statement": None},
         "sources": [{"ref": "s1", "url": "https://news.example/a", "date": "2024-01-02",
                      "source_role": "media", "opened": True, "link_check": "reachable"}]}
    r.update(kw)
    return r


def _layer(*records):
    state = T._state(us=(T._system("us"), []))
    state["impacts"] = {"records": list(records)}
    state["regional_context"] = None
    return state


def _impact(prev, curr):
    return _derive(prev, T._bump(curr))["impact_layer"]


def test_a_corrected_impact_record_is_reported_by_field_label():
    for field, value, label in (("summary", "A storm cut power to a region.", "wording"),
                                ("effect", "About 12,000 customers lost power.", "effect"),
                                ("civilian_service_impact", [{"service": "electricity", "affected": {"value": 12000}}],
                                 "civilian service impact"),
                                ("attribution", {"status": "NOT_APPLICABLE", "actor": None, "statement": "x"},
                                 "attribution details")):
        layer = _impact(_layer(_rec()), _layer(_rec(**{field: value})))
        assert [c["category"] for c in layer] == ["impact_record_corrected"], field
        (item,) = layer[0]["items"]
        assert item["fields"] == [label] and "from" not in item, field
        # Labels only: never the corrected text.
        assert json.dumps(value)[1:-1] not in json.dumps(layer), field


def test_a_revision_date_alone_is_a_correction_with_no_label():
    layer = _impact(_layer(_rec()), _layer(_rec(last_revised="2026-11-12")))
    assert [c["category"] for c in layer] == ["impact_record_corrected"]
    assert "fields" not in layer[0]["items"][0]


def test_a_link_check_alone_is_not_an_impact_correction():
    curr = _rec()
    curr["sources"][0]["link_check"] = "blocked"
    assert _impact(_layer(_rec()), _layer(curr)) == []


def test_a_category_moved_by_a_correction_is_recalculated_not_evidence_strengthened():
    """M-04: no address added or removed, only the origin grouping corrected (served as a moved
    origin_count). "Evidence strengthened" says more or better evidence was found; none was."""
    layer = _impact(_layer(_rec(category="MODERATE", origin_count=1)),
                    _layer(_rec(category="HIGH", origin_count=2, last_revised="2026-11-12")))
    assert [c["category"] for c in layer] == ["impact_record_corrected"]
    (item,) = layer[0]["items"]
    assert (item["from"], item["to"], item["recalculated"]) == ("MODERATE", "HIGH", True)
    assert item["fields"] == ["source grouping"]


def test_a_category_moved_by_a_new_source_is_still_evidence_strengthened():
    more = _rec(category="HIGH")
    more["sources"] = more["sources"] + [{"ref": "s2", "url": "https://agency.example/b", "opened": True}]
    layer = _impact(_layer(_rec(category="MODERATE")), _layer(more))
    assert [c["category"] for c in layer] == ["evidence_strengthened"]
    # The added source is what the strengthened row says; it is not repeated as a correction.
    assert "impact_record_corrected" not in json.dumps(layer)


def test_an_attribution_update_is_not_repeated_as_a_correction():
    after = _rec(attribution={"status": "ATTRIBUTED", "actor": "Group X", "statement": "y"}, last_revised="2026-11-12")
    layer = _impact(_layer(_rec()), _layer(after))
    assert [c["category"] for c in layer] == ["attribution_updated"]


def test_a_country_abstracted_record_is_corrected_with_no_label_and_nothing_it_does_not_publish():
    before = _rec("imp-2026-01-14-ukr-electricity-attack-f219c3", publication_policy="country_abstracted",
                  cause_family="kinetic")
    after = copy.deepcopy(before)
    after.update(effect="Thousands of homes without heat.", origin_count=3, last_revised="2026-11-12")
    after["evidence_confidence"] = {"category": "HIGH", "score": 90}
    layer = _impact(_layer(before), _layer(after))
    (item,) = layer[0]["items"]
    assert layer[0]["category"] == "impact_record_corrected"
    assert "fields" not in item
    assert set(item) <= {"impact_id", "date", "date_precision", "country", "sector", "key", "from", "to",
                         "recalculated"}
    assert "Thousands" not in json.dumps(layer)


# --- 4. the scoring code is a build input ---------------------------------------------------------------

def test_the_scoring_code_group_follows_build_index_and_its_imports():
    mods = build_manifest.scoring_modules(ROOT)
    assert {"pipeline/build_index.py", "pipeline/recovery.py", "pipeline/refinery_registry.py",
            "pipeline/config.py", "pipeline/explain.py", "pipeline/history.py",
            "pipeline/lifecycle.py"} <= set(mods)
    fp = build_manifest.fingerprint(ROOT)
    assert fp["groups"]["scoring_code"] and fp["file_counts"]["scoring_code"] == len(mods)
    assert fp["basis"]["scoring_code"] == build_manifest.CODE_BASIS


def _code_copy(tmp_path):
    for rel in build_manifest.scoring_modules(ROOT):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    return tmp_path


def _edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_a_code_change_moves_the_fingerprint_and_a_comment_or_docstring_edit_does_not(tmp_path):
    root = _code_copy(tmp_path)
    base = build_manifest.fingerprint(root)["groups"]["scoring_code"]
    rec = root / "pipeline" / "recovery.py"
    _edit(rec, '"""', '"""A docstring edit. ')
    _edit(rec, "\nimport ", "\n# a comment\nimport ")
    assert build_manifest.fingerprint(root)["groups"]["scoring_code"] == base
    _edit(rec, "\nimport ", "\nSOMETHING_NEW = 2\nimport ")
    assert build_manifest.fingerprint(root)["groups"]["scoring_code"] != base


def _snap(as_of, esdi, code):
    s = T._snap(as_of, esdi)
    s["build_inputs"]["groups"]["scoring_code"] = code
    s["build_inputs"]["basis"] = {"scoring_code": build_manifest.CODE_BASIS}
    return s


def test_a_code_only_change_is_a_methodology_change_never_time_decay():
    led = diff_builds.diff(_snap("2026-11-11", 7.0, "a"), _snap("2026-11-12", 6.9, "b"), [], [], [], [])
    assert [c["category"] for c in led["changes"]] == ["scoring_code_changed"]
    assert led["changes"][0]["nature"] == "methodology"
    assert led["time_progression_only"] is False and led["time_progression_note"] is None
    assert led["attribution_separable"] is False
    assert led["non_separable_reason"].startswith("The code that computes the index changed")
    rows = W.theatre_changes(led)
    assert [c["category"] for c in rows] == ["methodology"]
    assert rows[0]["notes"] == [W.THEATRE_NOTE["scoring_code_changed"]]
    # And an unchanged code fingerprint leaves the quiet day what it was.
    quiet = diff_builds.diff(_snap("2026-11-11", 7.0, "a"), _snap("2026-11-12", 6.9, "a"), [], [], [], [])
    assert quiet["time_progression_only"] is True
    assert [c["category"] for c in W.theatre_changes(quiet)] == ["decay_only"]


def test_a_moved_code_fingerprint_never_claims_the_measurement_changed():
    """Fix round: the group hashes explain.py's wording, util.py and config.py too, so its move
    says the code changed. The ledger row, the non-separable reason and the panel's category
    meaning must not say the measurement did, and no sector is claimed re-scaled."""
    assert "pipeline/explain.py" in build_manifest.scoring_modules(ROOT)
    led = diff_builds.diff(_snap("2026-11-11", 7.0, "a"), _snap("2026-11-12", 7.0, "b"), [], [], [], [])
    (row,) = led["changes"]
    assert "not established" in row["detail"] and row["rescales_sector"] is False
    assert "not established" in led["non_separable_reason"]
    meaning = {c[0]: c[2] for c in W.CATEGORIES}["methodology"]
    assert "code that computes" in meaning and "does not establish that the measurement changed" in meaning
    # A real methodology move still says the methodology changed, and still re-scales.
    m = diff_builds.diff(T._snap("2026-11-11", 7.0), dict(T._snap("2026-11-12", 7.0), build_inputs={
        "groups": {**T._snap("x", 0)["build_inputs"]["groups"], "methodology": "moved"}}), [], [], [], [])
    assert m["non_separable_reason"].startswith("The methodology changed")
    assert [c["rescales_sector"] for c in m["changes"]] == [True]


def test_a_served_panel_built_by_this_code_must_carry_every_category():
    """Fix round: the served-panel test accepted a panel without impact_record_corrected forever.
    The allowance now holds only for a payload built before the change (no scoring_code group)."""
    old = {"build_inputs": {"groups": {"incident_corpus": "x"}}}
    new = {"build_inputs": {"groups": {"incident_corpus": "x", "scoring_code": "y"}}}
    assert T.expected_category_ids(new) == list(W.CATEGORY_IDS)
    assert "impact_record_corrected" not in T.expected_category_ids(old)
    assert T.expected_category_ids(old) == [i for i in W.CATEGORY_IDS if i != "impact_record_corrected"]


def test_the_first_build_with_a_code_fingerprint_reports_no_methodology_change():
    """The baseline fingerprinted no code. Its absence says nothing about the code, so the first
    build after this change is not comparable, never a methodology change."""
    old = T._snap("2026-11-11", 7.0)
    old["build_inputs"]["basis"] = {"incident_corpus": build_manifest.EXTRACTED_BASIS}
    new = _snap("2026-11-12", 6.9, "a")
    new["build_inputs"]["basis"]["incident_corpus"] = build_manifest.EXTRACTED_BASIS
    led = diff_builds.diff(old, new, [], [], [], [])
    assert led["changes"] == [] and led["input_fingerprints_comparable"] is False
    # Not a methodology change, and not separable either: fingerprints that cannot be compared
    # prove nothing about the code. This line pinned `attribution_separable is True`, which was the
    # defect (iteration 24 red team, PV-03): the ledger failed open and served "separable".
    assert led["attribution_separable"] is False and led["time_progression_only"] is False
    assert led["non_separable_reason"].startswith("The two builds' input fingerprints cannot be compared")
    assert "The methodology changed" not in led["non_separable_reason"]
    rows = W.theatre_changes(led)
    assert [c["category"] for c in rows] == ["build_only"]
    assert "cannot be compared" in rows[0]["notes"][0]
    # The rule holds for any group one side lacks, whatever the bases say.
    a, b = {"groups": {"x": "1"}}, {"groups": {"x": "1", "y": "2"}}
    assert build_manifest.compare(a, b) == ([], False)
