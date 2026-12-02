"""scripts/source_claim_audit.py: review targets where a citation may not support its record.

repo_hygiene: it audits the repository's corpora for the lead; the daily refresh never waits on it.

Every check is shown able to fire on a synthetic record, and shown quiet on a clean one, because a
check that can never fire passes every run while auditing nothing.
"""

import builtins
import importlib.util
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.repo_hygiene

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("source_claim_audit", ROOT / "scripts" / "source_claim_audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

NO_LINKS = {"theatre": None, "country_systems": None, "impact_layer": None}


# --- synthetic records ------------------------------------------------------------------------------

def src(ref="s1", url="https://news.example/2024/03/power-lost-in-the-city", date="2024-03-10", role="media",
        supports=("occurrence", "effect"), opened=True, claim="Reports that power was lost."):
    return {"ref": ref, "url": url, "publisher": "News Example", "date": date, "language": "en",
            "source_role": role, "medium": "web", "social": None, "supports": list(supports),
            "opened": opened, "derived_claim": claim}


def imp(iid="imp-2024-03-10-synthetic", sources=None, effect="Power was lost in the city.",
        specificity="described", attribution="NOT_APPLICABLE", refs=(), ai="NONE_REPORTED"):
    return {"impact_id": iid, "date": "2024-03-10", "date_end": None, "date_precision": "day",
            "effect": effect, "effect_specificity": specificity,
            "attribution": {"status": attribution, "source_refs": list(refs)},
            "ai_involvement": {"status": ai, "source_refs": []},
            "sources": sources if sources is not None else [src()]}


def rec(iid="synthetic-refinery:2026-06-09", status="substantially_restored", observed="2026-08-21",
        partial=None, evidence_as_of=None, dates=(None,)):
    """A theatre recovery record as the audit loads it: one citation per date in `dates`."""
    return {"incident_id": iid, "recovery_status": status, "observed_date": observed,
            "partial_operations_resumed_at": partial, "evidence_as_of": evidence_as_of,
            "sources": [{"url": f"https://news.example/r{i}", "date": d} for i, d in enumerate(dates)]}


def run(impacts=(), theatre=(), country=(), states=None, page_dates=None, published=None, recovery=()):
    corpora = {"theatre": [(None, r["incident_id"], r) for r in theatre],
               "country_systems": [("zz", r["event_id"], r) for r in country],
               "impact_layer": [(None, r["impact_id"], r) for r in impacts],
               "theatre_recovery": [(None, r["incident_id"], r) for r in recovery]}
    ids = {rid for rows in corpora.values() for _, rid, _ in rows} if published is None else published
    return audit.build(ref="2026-11-30", corpora=corpora, published=ids,
                       states={**NO_LINKS, **(states or {})}, page_dates=page_dates or {})


def checks(report, **match):
    return [t for t in report["targets"] if all(t[k] == v for k, v in match.items())]


def fired(report):
    return {t["check"] for t in report["targets"]}


# --- each check fires, and only where it should -----------------------------------------------------

def test_a_clean_record_is_not_a_target():
    report = run(impacts=[imp()])
    assert report["targets"] == []


def test_a_citation_dated_before_the_event():
    report = run(impacts=[imp(sources=[src(date="2024-03-01")])])
    (t,) = checks(report, check="citation_dated_before_event")
    assert t["citation_index"] == 0 and t["citation_ref"] == "s1" and t["priority"] == "high"
    # A month-precision citation in the event's own month is not before it.
    assert not checks(run(impacts=[imp(sources=[src(date="2024-03")])]), check="citation_dated_before_event")


def test_a_citation_dated_long_after_the_event_unless_a_later_formal_account():
    late = run(impacts=[imp(sources=[src(date="2024-09-01")])])
    (t,) = checks(late, check="citation_dated_long_after_event")
    assert t["priority"] == "high"   # the only support of occurrence is a retrospective
    formal = run(impacts=[imp(sources=[src(date="2024-09-01", role="regulator")])])
    assert not checks(formal, check="citation_dated_long_after_event")
    # Beside a report from the time it is ordinary follow-up: still listed, but low.
    both = run(impacts=[imp(sources=[src(), src(ref="s2", url="https://other.example/a/b/c-d-e", date="2024-09-01")])])
    (t,) = checks(both, check="citation_dated_long_after_event")
    assert t["priority"] == "low" and t["citation_index"] == 1


def test_a_page_stated_date_that_disagrees_with_the_recorded_date():
    url = src()["url"]
    report = run(impacts=[imp()], page_dates={url: "2024-01-05"})
    (t,) = checks(report, check="page_date_disagrees")
    assert t["priority"] == "high"   # the page's own date puts it before the event
    assert not checks(run(impacts=[imp()], page_dates={url: "2024-03-11"}), check="page_date_disagrees")


def test_an_attribution_no_citation_supports():
    report = run(impacts=[imp(attribution="CLAIMED")])
    (t,) = checks(report, check="attribution_unsupported")
    assert t["citation_index"] is None and t["priority"] == "high"
    for quiet in ("NOT_APPLICABLE", "UNKNOWN"):
        assert not checks(run(impacts=[imp(attribution=quiet)]), check="attribution_unsupported")


def test_an_attribution_source_ref_that_does_not_support_attribution():
    sources = [src(), src(ref="s2", url="https://agency.example/statement/2024/03/12/x", supports=("attribution",))]
    report = run(impacts=[imp(sources=sources, attribution="ASSESSED", refs=("s1",))])
    (t,) = checks(report, check="attribution_ref_does_not_support")
    assert t["citation_ref"] == "s1" and t["priority"] == "medium"
    assert not checks(report, check="attribution_unsupported")


def test_ai_involvement_no_citation_supports():
    report = run(impacts=[imp(ai="CLAIMED")])
    (t,) = checks(report, check="ai_involvement_unsupported")
    assert t["claim"] == "ai_involvement" and t["priority"] == "high"


def test_a_quantified_effect_no_citation_supports():
    report = run(impacts=[imp(specificity="quantified", sources=[src(supports=("occurrence",))])])
    (t,) = checks(report, check="quantified_effect_unsupported")
    assert t["priority"] == "high"
    # A described effect with no effect support is not this check.
    assert not checks(run(impacts=[imp(sources=[src(supports=("occurrence",))])]), check="quantified_effect_unsupported")


def test_effect_resting_only_on_a_discovery_aid():
    wiki = src(ref="s2", url="https://en.wikipedia.org/wiki/Synthetic_blackout", supports=("effect",))
    report = run(impacts=[imp(sources=[src(supports=("occurrence",)), wiki])])
    (t,) = checks(report, check="only_discovery_aid_support")
    assert t["claim"] == "effect" and t["citation_index"] == 1
    # A theatre record cited only through an encyclopedia: occurrence rests on it.
    theatre = {"incident_id": "synthetic-refinery:2024-03-10", "date": "2024-03-10", "date_start": "2024-03-10",
               "date_end": None, "sources": [{"url": "https://en.wikipedia.org/wiki/Synthetic", "title": None,
                                              "publisher": None, "source_type": "encyclopaedia"}]}
    tr = run(theatre=[theatre])
    assert checks(tr, check="only_discovery_aid_support", claim="occurrence", priority="high")


def test_a_figure_in_the_effect_text_no_citation_states():
    report = run(impacts=[imp(effect="About 12,000 customers lost power for 3 hours.")])
    (t,) = checks(report, check="figure_not_in_citations")
    assert "12,000" in t["detail"] and "3" in t["detail"] and t["priority"] == "medium"
    stated = src(claim="Reports about 12,000 customers without power for three hours.")
    assert not checks(run(impacts=[imp(effect="About 12,000 customers lost power for 3 hours.", sources=[stated])]),
                      check="figure_not_in_citations")
    # Dates, years and clock times are not figures; a scaled figure matches either reading.
    dated = imp(effect="On 4 March 2024 at 09:30 supply failed; 220 million cubic metres a day were lost.",
                specificity="quantified", sources=[src(claim="Deliveries fell by 220 mcm a day.")])
    assert not checks(run(impacts=[dated]), check="figure_not_in_citations")


def test_a_claim_whose_every_support_was_not_opened():
    report = run(impacts=[imp(sources=[src(opened=False)])])
    got = checks(report, check="only_support_not_opened")
    assert {t["claim"] for t in got} == {"occurrence", "effect"}
    assert checks(report, check="only_support_not_opened", claim="occurrence")[0]["priority"] == "high"
    two = [src(opened=False), src(ref="s2", url="https://other.example/x/y/z-z-z")]
    assert not checks(run(impacts=[imp(sources=two)]), check="only_support_not_opened")


def test_a_claim_whose_every_support_is_a_dead_or_refused_link():
    url = src()["url"]
    dead = run(impacts=[imp()], states={"impact_layer": {url: "dead"}})
    assert checks(dead, check="only_support_link_gone", claim="occurrence")[0]["priority"] == "high"
    refused = run(impacts=[imp()], states={"impact_layer": {url: "blocked"}})
    assert checks(refused, check="only_support_link_gone", claim="occurrence")[0]["priority"] == "medium"
    # Never checked is unknown, not gone; reachable is fine.
    assert not checks(run(impacts=[imp()], states={"impact_layer": {}}), check="only_support_link_gone")
    assert not checks(run(impacts=[imp()], states={"impact_layer": {url: "reachable"}}), check="only_support_link_gone")


def test_the_theatres_written_dates_are_read():
    theatre = {"incident_id": "synthetic-depot:2024-01-18", "date": "2024-01-18", "date_start": "2024-01-18",
               "date_end": None, "sources": [{"url": "https://news.example/drones-hit-a-synthetic-depot",
                                              "title": "t", "publisher": "p", "date": "25 June 2024"}]}
    report = run(theatre=[theatre])
    assert checks(report, check="citation_dated_long_after_event", corpus="theatre", priority="high")
    assert audit.cite_iso("2 June 2026") == "2026-06-02" and audit.cite_iso("2026-06") == "2026-06"


def test_a_recovery_date_no_recorded_citation_could_state_is_a_target():
    """Iteration 24 red team, PV-02. Kuibyshev serves a restart on 21 Aug 2026 from two pages dated
    10 June that report only the halt; recovery.csv was never read, so nothing could notice."""
    report = run(recovery=[rec()])
    (t,) = checks(report, check="recovery_date_not_stated")
    assert t["corpus"] == "theatre_recovery" and t["claim"] == "restoration_date" and t["priority"] == "high"
    assert "2026-08-21" in t["detail"] and "carry no recorded date" in t["detail"]
    # A citation dated before the restart cannot be the page that states it.
    report = run(recovery=[rec(dates=("2026-06-10",))])
    assert checks(report, check="recovery_citation_dated_before_restart", priority="high")
    assert checks(report, check="recovery_date_not_stated")
    # A partial restart's date is shown, never scored: the same doubt weighs less.
    report = run(recovery=[rec(status="partial_restart", observed=None, partial="2026-07-05")])
    (t,) = checks(report, check="recovery_date_not_stated")
    assert t["claim"] == "partial_restart_date" and t["priority"] == "medium"


def test_a_recovery_date_a_recorded_source_or_evidence_date_covers_is_not_a_target():
    for clean in (rec(dates=("2026-08-22",)), rec(evidence_as_of="2026-08-21"),
                  rec(status="partial_restart", observed="2026-08-21")):   # the restored date is not served
        assert run(recovery=[clean])["targets"] == [], clean


def test_the_real_recovery_records_are_read_and_only_reported():
    """The audit reads data/curated/recovery.csv, lists its targets as review targets, and the build
    never reads this tool: it reports, it never refuses."""
    report = audit.build()
    rows = audit.recovery_rows([])
    assert report["coverage"]["theatre_recovery"]["records"] == len(rows) > 0
    found = {t["record_id"] for t in report["targets"] if t["corpus"] == "theatre_recovery"}
    assert found <= {rid for _, rid, _ in rows}
    for path in (ROOT / "pipeline").glob("*.py"):
        assert "source_claim_audit" not in path.read_text(encoding="utf-8"), path


def test_a_country_record_is_checked_with_its_own_rules():
    event = {"event_id": "zz-2024-03-10-synthetic", "date": "2024-03-10", "date_end": None, "effect": "x",
             "sources": [{"url": "https://news.example/a/b-c-d", "publisher": "p", "date": "2025-01-01",
                          "language": "en", "source_role": "media", "opened": True}]}
    report = run(country=[event])
    (t,) = checks(report, check="citation_dated_long_after_event")
    assert t["corpus"] == "country_systems" and t["system"] == "zz"
    # Country citations carry no claim-level supports: those checks are stated as not applicable.
    assert "attribution_unsupported" in report["coverage"]["country_systems"]["checks_not_applicable"]
    assert "attribution_unsupported" not in report["summary"]["country_systems"]


def test_every_check_is_shown_able_to_fire():
    """The union of the scenarios above, in one place, so a new check without a firing test fails."""
    url = src()["url"]
    wiki = src(ref="s2", url="https://en.wikipedia.org/wiki/Synthetic_blackout", supports=("effect",))
    scenarios = [
        run(impacts=[imp(sources=[src(date="2024-03-01")])]),
        run(impacts=[imp(sources=[src(date="2024-09-01")])]),
        run(impacts=[imp()], page_dates={url: "2024-01-05"}),
        run(impacts=[imp(attribution="CLAIMED")]),
        run(impacts=[imp(sources=[src(), src(ref="s2", url="https://a.example/x/y/z", supports=("attribution",))],
                         attribution="ASSESSED", refs=("s1",))]),
        run(impacts=[imp(ai="CLAIMED")]),
        run(impacts=[imp(specificity="quantified", sources=[src(supports=("occurrence",))])]),
        run(impacts=[imp(sources=[src(supports=("occurrence",)), wiki])]),
        run(impacts=[imp(effect="About 12,000 customers lost power.")]),
        run(impacts=[imp(sources=[src(opened=False)])]),
        run(impacts=[imp()], states={"impact_layer": {url: "dead"}}),
        run(recovery=[rec()]),
        run(recovery=[rec(dates=("2026-06-10",))]),
    ]
    assert set().union(*(fired(r) for r in scenarios)) == set(audit.CHECKS)


def test_a_record_the_payload_does_not_serve_gets_no_target():
    report = run(impacts=[imp(ai="CLAIMED")], published=set())
    assert report["targets"] == [] and report["records_not_served"]["impact_layer"] == 1


def test_the_schema_is_stable():
    report = run(impacts=[imp(ai="CLAIMED")])
    assert set(report) == {"schema_version", "as_of", "note", "parameters", "priorities", "checks", "coverage",
                           "records_not_served", "summary", "targets"}
    assert set(report["targets"][0]) == {"corpus", "system", "record_id", "citation_index", "citation_ref", "check",
                                         "claim", "priority", "why", "detail"}
    for corpus, by_check in report["summary"].items():
        # Static not-applicable checks plus those with no input data in this run (listed with a reason).
        assert set(by_check) == set(audit.CHECKS) - set(report["coverage"][corpus]["checks_not_applicable"])
        assert set(audit.NOT_APPLICABLE[corpus]) <= set(report["coverage"][corpus]["checks_not_applicable"])
        assert all(set(c) == set(audit.PRIORITIES) for c in by_check.values())


# --- the real corpora -------------------------------------------------------------------------------

def test_the_same_data_gives_the_same_report():
    a = json.dumps(audit.build(), ensure_ascii=False)
    b = json.dumps(audit.build(), ensure_ascii=False)
    assert a == b


def test_the_reference_date_is_the_payloads_not_the_clock():
    snap = json.loads((ROOT / "web" / "public" / "data" / "snapshot.json").read_text(encoding="utf-8"))
    assert audit.build()["as_of"] == snap["as_of"]


def test_it_never_opens_the_candidate_queue(monkeypatch):
    opened = []
    real_open = builtins.open

    def spy(path, *a, **kw):
        opened.append(str(path))
        return real_open(path, *a, **kw)

    monkeypatch.setattr(builtins, "open", spy)
    audit.build()
    assert opened, "the spy saw nothing; the test would pass vacuously"
    assert not [p for p in opened if "candidates" in p.replace("\\", "/").split("/")]


def _served_ids():
    ids = {i["incident_id"] for i in json.loads((ROOT / "data" / "processed" / "incidents.json").read_text(encoding="utf-8"))}
    for p in (ROOT / "data" / "processed" / "systems").glob("*/events.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        ids |= {e["event_id"] for e in (d["events"] if isinstance(d, dict) else d)}
    impacts = json.loads((ROOT / "data" / "processed" / "global" / "impacts.json").read_text(encoding="utf-8"))
    ids |= {r["impact_id"] for k in ("records", "attempts") for r in impacts[k]}
    return ids


def test_every_id_in_the_report_is_a_published_id():
    report = audit.build()
    found = {t["record_id"] for t in report["targets"]}
    assert found, "no targets on the real corpora; the test would pass vacuously"
    assert found <= _served_ids(), sorted(found - _served_ids())[:5]


def test_there_is_no_score_total_or_ranking():
    for report in (audit.build(), run(impacts=[imp(ai="CLAIMED")])):
        text = json.dumps(report).lower()
        hits = re.findall(r"\b(scores?|scored|scoring|ranks?|ranked|ranking|grades?|overall|quality_index|total)\b", text)
        assert not hits, hits
    # The order is by corpus and record id, never by priority.
    targets = audit.build()["targets"]
    keys = [(audit.CORPORA.index(t["corpus"]), t["system"] or "", t["record_id"]) for t in targets]
    assert keys == sorted(keys)


def test_a_check_without_input_data_is_listed_not_available_never_zero():
    """Independent review, iteration 24: page_date_disagrees showed 0/0/0 for the theatre and the
    impact layer, whose link checkers record no page dates: 'checked, nothing found' for 715 URLs
    nobody compared. Every check shown as applicable must have input data in that corpus."""
    sca = audit
    report = sca.build()
    page_dates = sca.page_stated_dates()
    states, _ = sca.link_health()
    corpora = sca.load_corpora()
    for corpus in sca.CORPORA:
        shown = set(report["summary"][corpus])
        urls = {s.get("url") for _, _, r in corpora.get(corpus) or [] for s in r.get("sources") or []}
        if "page_date_disagrees" in shown:
            assert urls & set(page_dates), corpus
        else:
            assert "page_date_disagrees" in report["coverage"][corpus]["checks_not_applicable"], corpus
        if "only_support_link_gone" in shown:
            assert states.get(corpus) is not None, corpus
