"""Source-claim audit: where the metadata suggests a citation may not support what its record says.

usage:
    .venv\\Scripts\\python.exe scripts\\source_claim_audit.py           summary + reports/source_claim_audit.json
    .venv\\Scripts\\python.exe scripts\\source_claim_audit.py --json    the report on stdout

Directive §11. It cannot read an article, so it never says a citation is wrong. It reasons over
what the corpora already record -- citation dates against event dates, page-stated publication
dates from the link check, which claims each impact citation declares it supports, whether a
citation was opened, whether its link still loads -- and lists REVIEW TARGETS: one record, one
citation (or the record as a whole), one check, why it matters, and a priority that says only how
much of the record would rest on that citation if the doubt were right:

    high    the record's occurrence, its figure or its attribution rests only on it
    medium  a claim rests on it, but not one of those three, or something else also supports it
    low     a doubt worth a look; other evidence on the record covers the claim

Reads published data only: the theatre's served incidents (data/processed/incidents.json), the
country systems' and the impact layer's curated records, the theatre's curated recovery records
(data/curated/recovery.csv: does any recorded date show a page that could state the restart date a
record serves? iteration 24 red team, PV-02), and the three committed link-health files.
Targets are kept only for ids the served payload carries. It never opens data/candidates/ (a test
holds it to that), so no queue id, held record or reviewer note can reach the output.

What it deliberately is not: a score, a total, or an ordering of records or countries. Targets are
listed by corpus and record id; the summary counts them per check and corpus, never per country,
because a count of targets says how a corpus was researched as much as what is wrong with it.

Deterministic: the reference date is web/public/data/snapshot.json's `as_of`; nothing reads the
clock, so the same data gives the same bytes.
"""

import argparse
import glob
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import evidence_confidence as eci  # noqa: E402
from pipeline.build_systems import effect_specificity  # noqa: E402
from pipeline.dates import parse_dates  # noqa: E402

CURATED = ROOT / "data" / "curated"
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "reports" / "source_claim_audit.json"
SCHEMA_VERSION = 1

CORPORA = ("theatre", "country_systems", "impact_layer", "theatre_recovery")
LINK_FILES = {"theatre": CURATED / "theatre_link_health.json",
              "country_systems": CURATED / "systems" / "source_link_health.json",
              "impact_layer": CURATED / "global_impacts" / "link_health.json",
              # Recovery citations are theatre citations: one link check covers both.
              "theatre_recovery": CURATED / "theatre_link_health.json"}
RECOVERY = CURATED / "recovery.csv"
# The statuses whose observed date can shorten a scoring horizon (methodology/scoring.json's
# horizon-override states); a partial restart's date is shown only.
RESTORED_STATUSES = ("substantially_restored", "fully_reconstituted")
PAGE_DATES = CURATED / "systems" / "source_link_health.json"

# The contemporaneous window is Evidence Confidence's own (methodology/evidence_confidence.json), so
# "late" here means exactly what it means there: outside the window, and not a later formal account.
LATE_AFTER_DAYS = eci.METHOD["contemporaneous_days"]
# A page's own date and a recorded date a day or two apart is a time zone or an edit, not a doubt.
PAGE_DATE_TOLERANCE_DAYS = 2
# A link in one of these states no longer shows a reader what the record says it does. Blocked is
# not gone (the site refused an automated visitor), so it lowers the priority by one step.
GONE_STATES = ("dead", "deleted")
REFUSED_STATES = ("blocked",)

PRIORITIES = ("high", "medium", "low")
# Why each check matters, in one sentence each. Also the stable list of check ids.
CHECKS = {
    "citation_dated_before_event": "A citation published before the event began cannot report it: the date, the "
                                   "event or the citation is probably wrong.",
    "citation_dated_long_after_event": "A citation published well after the event, and not a later formal account, "
                                       "may describe a different occurrence, a summary or a later state.",
    "page_date_disagrees": "The page's own publication date disagrees with the date recorded for the citation, so "
                           "the date checks above may rest on the wrong date.",
    "attribution_unsupported": "The record states an attribution but no citation declares it supports one.",
    "attribution_ref_does_not_support": "A citation the attribution names as its source does not declare that it "
                                        "supports attribution.",
    "ai_involvement_unsupported": "The record states AI involvement but no citation declares it supports one.",
    "quantified_effect_unsupported": "The record carries a quantified effect but no citation declares it supports "
                                     "the effect.",
    "only_discovery_aid_support": "A claim rests only on an encyclopedia or aggregator, which is a way to find "
                                  "sources, never one itself.",
    "figure_not_in_citations": "A figure in the effect text appears in no citation's recorded claim or title.",
    "only_support_not_opened": "Every citation supporting this claim is recorded as not opened, so no one has read "
                               "a page that states it.",
    "only_support_link_gone": "Every citation supporting this claim was dead, deleted or refused at the last link "
                              "check, so a reader cannot see a page that states it.",
    # Iteration 24 red team, PV-02: two restart dates were served from pages dated before the restart
    # that report only the halt, and nothing could notice, because no recovery citation records a date.
    "recovery_date_not_stated": "A recovery record serves a restart or restoration date, but neither a citation "
                                "recorded as dated on or after it nor the record's own evidence date shows a page "
                                "that could state it.",
    "recovery_citation_dated_before_restart": "A recovery citation is recorded as dated before the restart or "
                                              "restoration date the record serves, so it cannot be the page that "
                                              "states that date.",
}
RECOVERY_CHECKS = ("recovery_date_not_stated", "recovery_citation_dated_before_restart")
# Which checks can run on which corpus, and why not where they cannot (absence is not zero).
NOT_APPLICABLE = {
    "theatre": {
        "attribution_unsupported": "theatre citations carry no claim-level supports",
        "attribution_ref_does_not_support": "theatre citations carry no claim-level supports",
        "ai_involvement_unsupported": "theatre records carry no AI-involvement field",
        "quantified_effect_unsupported": "theatre citations carry no claim-level supports",
        "figure_not_in_citations": "theatre citations carry no recorded claim text",
        "only_support_not_opened": "theatre citations do not record whether they were opened",
    },
    "country_systems": {
        "attribution_unsupported": "country citations carry no claim-level supports",
        "attribution_ref_does_not_support": "country citations carry no claim-level supports",
        "ai_involvement_unsupported": "country records carry no AI-involvement field",
        "quantified_effect_unsupported": "every country citation supports the event and its effect by rule",
        "figure_not_in_citations": "country citations carry no recorded claim text",
    },
    "impact_layer": {},
    "theatre_recovery": {
        "citation_dated_before_event": "a recovery record is checked against its restart date, not the event's",
        "citation_dated_long_after_event": "a recovery citation reports later status by nature",
        "page_date_disagrees": "the theatre link checker records no page dates",
        "attribution_unsupported": "recovery records carry no attribution",
        "attribution_ref_does_not_support": "recovery records carry no attribution",
        "ai_involvement_unsupported": "recovery records carry no AI-involvement field",
        "quantified_effect_unsupported": "recovery citations carry no claim-level supports",
        "only_discovery_aid_support": "recovery citations carry no claim-level supports",
        "figure_not_in_citations": "recovery citations carry no recorded claim text",
        "only_support_not_opened": "recovery citations do not record whether they were opened",
        "only_support_link_gone": "recovery citations carry no claim-level supports",
    },
}
for _corpus in ("theatre", "country_systems", "impact_layer"):
    for _check in RECOVERY_CHECKS:
        NOT_APPLICABLE[_corpus][_check] = "only a theatre recovery record serves a restart or restoration date"
NO_ATTRIBUTION = (None, "NOT_APPLICABLE", "UNKNOWN")

# Numbers in prose. A figure is a number that is not part of a date, a time or a code: years, days
# beside a month name, clock times and hyphenated identifiers ("EM-3582-MS") are dropped from the
# effect text before comparing. What is left is what a reader would take as a quantity.
NUMBER = re.compile(r"(?<![\w.,\-])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?:\s*(million|billion|thousand|bn)\b)?", re.I)
MONTH_NAMES = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE_DAY = re.compile(rf"\b\d{{1,2}}(?:\s*(?:-|–|to|and)\s*\d{{1,2}})?\s+{MONTH_NAMES}\b|\b{MONTH_NAMES}\s+\d{{1,2}}\b", re.I)
YEAR = re.compile(r"(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d)")
CLOCK = re.compile(r"\b\d{1,2}[:.]\d{2}\s*(?:[ap]\.?m\.?\b)?|\b\d{1,2}\s*[ap]\.?m\.?(?![a-z])", re.I)
SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "bn": 1e9}
WORD_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
WORD_NUMBERS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                     "ninety": 90, "hundred": 100, "half": 50})


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def as_of():
    return load(ROOT / "web" / "public" / "data" / "snapshot.json")["as_of"]


# --------------------------------------------------------------------------
# Loading: published records as (corpus, system, record) and the ids the payload serves
# --------------------------------------------------------------------------

def load_corpora():
    """{corpus: [(system_or_None, record_id, record)]} in file order."""
    theatre = [(None, i["incident_id"], i) for i in load(PROCESSED / "incidents.json")]
    country = []
    for path in sorted(glob.glob(str(CURATED / "systems" / "*" / "events.json"))):
        sid = Path(path).parent.name
        country += [(sid, e["event_id"], e) for e in load(path)["events"]]
    impacts = [(None, r["impact_id"], r) for r in load(CURATED / "global_impacts" / "events.json")["records"]]
    return {"theatre": theatre, "country_systems": country, "impact_layer": impacts,
            "theatre_recovery": recovery_rows([r for _, _, r in theatre])}


def recovery_rows(theatre_records, path=RECOVERY):
    """The theatre's recovery records as (None, incident_id, record). A recovery citation records an
    address and nothing else, so its date is the one the theatre's own incident citations record for
    the same address, where one does; otherwise none. Never a date read out of the address."""
    import csv
    known = {}
    for r in theatre_records:
        for s in r.get("sources") or []:
            if s.get("url") and cite_iso(s.get("date")):
                known.setdefault(s["url"], cite_iso(s.get("date")))
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for row in rows:
        urls = [u for u in (row.get("source_urls") or "").split("|") if u]
        out.append((None, row["incident_id"], {
            "incident_id": row["incident_id"],
            "recovery_status": (row.get("recovery_status") or "").strip(),
            "observed_date": (row.get("observed_date") or "").strip() or None,
            "partial_operations_resumed_at": (row.get("partial_operations_resumed_at") or "").strip() or None,
            "evidence_as_of": (row.get("evidence_as_of") or "").strip() or None,
            "sources": [{"url": u, "date": known.get(u)} for u in urls],
        }))
    return out


def served_ids():
    """Every record id the built payload serves. A curated record the build left out (dated after
    the as-of, say) is not published, so it gets no target."""
    ids = {i["incident_id"] for i in load(PROCESSED / "incidents.json")}
    for path in glob.glob(str(PROCESSED / "systems" / "*" / "events.json")):
        doc = load(path)
        ids |= {e["event_id"] for e in (doc["events"] if isinstance(doc, dict) else doc)}
    impacts = load(PROCESSED / "global" / "impacts.json")
    ids |= {r["impact_id"] for key in ("records", "attempts") for r in impacts.get(key) or []}
    return ids


def link_health():
    """{corpus: {url: state}} from each corpus's own committed file, or None where no check is
    recorded; and {corpus: checked date}."""
    states, checked = {}, {}
    for corpus, path in LINK_FILES.items():
        if path.exists():
            doc = load(path)
            states[corpus] = doc.get("link_states") or {}
            checked[corpus] = doc.get("checked")
        else:
            states[corpus], checked[corpus] = None, None
    return states, checked


def page_stated_dates():
    return (load(PAGE_DATES).get("page_stated_dates") or {}) if PAGE_DATES.exists() else {}


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

def cite_iso(text):
    """A citation date as ISO (day, month or year precision). The theatre's strike-table citations
    write "2 June 2026"; the pipeline's own parser reads that. Anything else unreadable is None."""
    if not text:
        return None
    text = str(text).strip()
    if re.fullmatch(r"\d{4}(-\d{2}){0,2}", text):
        return text
    found = parse_dates(text)
    return found[0][0] if found else None


def window(record):
    """The event's (start, end) as dates, end inclusive of the whole period of its precision."""
    start = record.get("date_start") or record.get("date")
    return eci._date(start), eci._date(record.get("date_end") or start, end=True)


def is_before(cited, start):
    # The citation's whole period ends before the day before the event: a month-precision citation
    # in the event's own month is not before it. One day of slack is Evidence Confidence's own.
    end = eci._date(cited, end=True)
    return bool(end and start and end < start - timedelta(days=1))


def is_late(cited, stop):
    begin = eci._date(cited)
    return bool(begin and stop and begin > stop + timedelta(days=LATE_AFTER_DAYS))


# --------------------------------------------------------------------------
# Claims: which citations support what
# --------------------------------------------------------------------------

def asserted_claims(record):
    """The claims the record makes that a citation must back. Every record asserts occurrence and
    an effect; attribution and AI involvement only where a status says something."""
    claims = ["occurrence", "effect"]
    # The theatre's `attribution` is a plain label with no sources of its own; only a structured
    # attribution (the impact layer's) asserts something a citation must back.
    attribution, ai = record.get("attribution"), record.get("ai_involvement")
    if isinstance(attribution, dict) and attribution.get("status") not in NO_ATTRIBUTION:
        claims.append("attribution")
    if isinstance(ai, dict) and ai.get("status") not in (None, "NONE_REPORTED"):
        claims.append("ai_involvement")
    return claims


def supporters(sources, claim):
    """Indexes of the citations that support `claim`. Country and theatre citations predate
    claim-level supports: Evidence Confidence's rule reads them as supporting occurrence and effect."""
    return [i for i, s in enumerate(sources) if eci._supports(s, claim)]


def quantified(corpus, record):
    if corpus == "country_systems":
        return effect_specificity(record) == "quantified"
    if corpus == "impact_layer":
        return record.get("effect_specificity") == "quantified"
    return bool(record.get("capacity_affected_mw") or record.get("capacity_affected_mtpa"))


def claim_priority(claim, is_quantified):
    """How much of the record rests on a claim: occurrence, attribution, AI involvement and a
    quantified effect are what a reader takes away; a described effect is less."""
    if claim in ("occurrence", "attribution", "ai_involvement"):
        return "high"
    return "high" if is_quantified else "medium"


def lower(priority):
    return PRIORITIES[min(PRIORITIES.index(priority) + 1, len(PRIORITIES) - 1)]


# --------------------------------------------------------------------------
# Figures (impact layer: its citations carry a derived claim)
# --------------------------------------------------------------------------

def _value(token, scale):
    v = float(token.replace(",", ""))
    return v * SCALE[scale.lower()] if scale else v


def effect_figures(text):
    """[(as written, {values})] for the figures in an effect text, dates, times and years removed.
    A scaled figure carries both readings: "220 million cubic metres" is stated by a claim that
    says "220 mcm" as much as by one that says "220,000,000"."""
    text = CLOCK.sub(" ", text or "")
    text = DATE_DAY.sub(" ", text)
    text = YEAR.sub(" ", text)
    out = []
    for m in NUMBER.finditer(text):
        values = {round(_value(m.group(1), None), 6), round(_value(m.group(1), m.group(2)), 6)}
        out.append((m.group(0).strip(), values))
    return out


def text_values(text):
    """Every number a citation's recorded text states, unscaled and scaled, and number words."""
    values = set()
    for m in NUMBER.finditer(text or ""):
        values.add(round(_value(m.group(1), None), 6))
        if m.group(2):
            values.add(round(_value(m.group(1), m.group(2)), 6))
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if w in WORD_NUMBERS:
            values.add(float(WORD_NUMBERS[w]))
    return values


def citation_text(source):
    return " ".join(str(source.get(k) or "") for k in ("derived_claim", "title_en", "title_original", "title"))


# --------------------------------------------------------------------------
# The checks
# --------------------------------------------------------------------------

def target(corpus, system, rid, index, source, check, claim, priority, detail):
    return {"corpus": corpus, "system": system, "record_id": rid, "citation_index": index,
            "citation_ref": (source or {}).get("ref"), "check": check, "claim": claim,
            "priority": priority, "why": CHECKS[check], "detail": detail}


def date_targets(corpus, system, rid, record, page_dates):
    out = []
    sources = record.get("sources") or []
    start, stop = window(record)
    if not start:
        return out
    occurrence = [i for i in supporters(sources, "occurrence") if not eci.is_discovery_aid(sources[i])]
    contemporaneous = [i for i, s in enumerate(sources)
                       if cite_iso(s.get("date")) and not is_before(cite_iso(s.get("date")), start)
                       and not is_late(cite_iso(s.get("date")), stop)]
    for i, s in enumerate(sources):
        cited = cite_iso(s.get("date"))
        if not cited:
            continue
        sole = occurrence == [i]
        if is_before(cited, start):
            out.append(target(corpus, system, rid, i, s, "citation_dated_before_event", "occurrence",
                              "high" if sole else "medium",
                              f"citation dated {cited}; event begins {start.isoformat()}"))
        elif is_late(cited, stop) and not eci._later_formal_account({**s, "date": cited}, start.isoformat(), stop.isoformat()):
            # Late and alone is the record resting on a retrospective; late beside a report from the
            # time is ordinary follow-up coverage, worth a glance only.
            priority = "low" if contemporaneous else ("high" if sole else "medium")
            out.append(target(corpus, system, rid, i, s, "citation_dated_long_after_event", "occurrence", priority,
                              f"citation dated {cited}; event window ends {stop.isoformat()}; "
                              f"more than {LATE_AFTER_DAYS} days later and not a formal account"))
        page = page_dates.get(s.get("url"))
        if page and cite_iso(page):
            pd, rd = eci._date(page), eci._date(cited)
            if pd and rd and abs((pd - rd).days) > PAGE_DATE_TOLERANCE_DAYS:
                # Worst when the page's own date would put it before the event; next when it moves
                # the citation across the contemporaneous window.
                if is_before(page, start) and not is_before(cited, start):
                    priority = "high" if sole else "medium"
                elif is_late(page, stop) != is_late(cited, stop):
                    priority = "medium"
                else:
                    priority = "low"
                out.append(target(corpus, system, rid, i, s, "page_date_disagrees", None, priority,
                                  f"recorded {cited}; the page states {page}"))
    return out


def claim_targets(corpus, system, rid, record, states):
    out = []
    sources = record.get("sources") or []
    is_q = quantified(corpus, record)
    claims = asserted_claims(record)
    na = NOT_APPLICABLE[corpus]
    for claim in claims:
        sup = supporters(sources, claim)
        prio = claim_priority(claim, is_q)
        # A claim with no supporting citation at all (record-level).
        if not sup:
            check = {"attribution": "attribution_unsupported", "ai_involvement": "ai_involvement_unsupported",
                     "effect": "quantified_effect_unsupported" if is_q else None}.get(claim)
            if check and check not in na:
                out.append(target(corpus, system, rid, None, None, check, claim, "high",
                                  f"no citation lists {claim} among what it supports"))
            continue
        # Every supporter is a discovery aid.
        if all(eci.is_discovery_aid(sources[i]) for i in sup):
            for i in sup:
                out.append(target(corpus, system, rid, i, sources[i], "only_discovery_aid_support", claim, prio,
                                  f"the only support of {claim} is a discovery aid"))
        # Every supporter unopened.
        if "only_support_not_opened" not in na and all(sources[i].get("opened") is False for i in sup):
            for i in sup:
                out.append(target(corpus, system, rid, i, sources[i], "only_support_not_opened", claim, prio,
                                  f"{len(sup)} supporting citation(s), none opened"))
        # Every supporter gone or refused at the last check. A citation never checked is unknown,
        # never gone, so one unchecked supporter is enough to stay quiet.
        corpus_states = states.get(corpus)
        if corpus_states is not None:
            got = [corpus_states.get(sources[i].get("url")) for i in sup]
            if all(g in GONE_STATES + REFUSED_STATES for g in got):
                for i, g in zip(sup, got):
                    p = prio if all(x in GONE_STATES for x in got) else lower(prio)
                    out.append(target(corpus, system, rid, i, sources[i], "only_support_link_gone", claim, p,
                                      f"link state at the last check: {g}"))
    # An attribution's named source that does not declare attribution support.
    if "attribution" in claims and "attribution_ref_does_not_support" not in na:
        refs = set((record.get("attribution") or {}).get("source_refs") or [])
        for i, s in enumerate(sources):
            if s.get("ref") in refs and not eci._supports(s, "attribution"):
                out.append(target(corpus, system, rid, i, s, "attribution_ref_does_not_support", "attribution",
                                  "medium" if supporters(sources, "attribution") else "high",
                                  "named in attribution.source_refs; its supports do not include attribution"))
    # A figure in the effect text no citation's recorded text states.
    if "figure_not_in_citations" not in na:
        stated = set()
        for i in supporters(sources, "effect") or range(len(sources)):
            stated |= text_values(citation_text(sources[i]))
        missing = [w for w, values in effect_figures(record.get("effect")) if not values & stated]
        if missing:
            out.append(target(corpus, system, rid, None, None, "figure_not_in_citations", "effect",
                              "high" if is_q else "medium",
                              "figures not in any supporting citation's recorded claim or title: " + ", ".join(missing)))
    return out


def recovery_targets(rid, record, page_dates):
    """A recovery record's served dates against what its citations are recorded as dated (PV-02).
    It reports and never refuses: the build does not read this tool."""
    out = []
    corpus = "theatre_recovery"
    sources = record.get("sources") or []
    served = []
    # The restoration date is served only for a restored status (build_index, M-02); a partial
    # restart's date is shown but drives no horizon, so it weighs less.
    if record.get("observed_date") and record.get("recovery_status") in RESTORED_STATUSES:
        served.append(("restoration_date", record["observed_date"], "high"))
    if record.get("partial_operations_resumed_at"):
        served.append(("partial_restart_date", record["partial_operations_resumed_at"], "medium"))
    for claim, day, priority in served:
        when = eci._date(day)
        if not when:
            continue
        dated = [(i, s, cite_iso(page_dates.get(s.get("url")) or s.get("date"))) for i, s in enumerate(sources)]
        dated = [(i, s, d) for i, s, d in dated if d]
        after = [d for _i, _s, d in dated if eci._date(d, end=True) and eci._date(d, end=True) >= when]
        as_of = eci._date(record.get("evidence_as_of"), end=True)
        if not after and not (as_of and as_of >= when):
            undated = len(sources) - len(dated)
            out.append(target(corpus, None, rid, None, None, "recovery_date_not_stated", claim, priority,
                              f"serves {claim.replace('_', ' ')} {day}; no citation is recorded as dated on or "
                              f"after it and no evidence date is recorded"
                              + (f"; {undated} of {len(sources)} citation(s) carry no recorded date" if undated else "")))
        for i, s, d in dated:
            if is_before(d, when):
                out.append(target(corpus, None, rid, i, s, "recovery_citation_dated_before_restart", claim,
                                  priority if len(sources) == 1 else lower(priority),
                                  f"citation dated {d}; the record serves {claim.replace('_', ' ')} {day}"))
    return out


def record_targets(corpus, system, rid, record, states, page_dates):
    if corpus == "theatre_recovery":
        return recovery_targets(rid, record, page_dates)
    return date_targets(corpus, system, rid, record, page_dates) + claim_targets(corpus, system, rid, record, states)


# --------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------

def unavailable(corpus, rows, states, page_dates):
    """Checks that could run on this corpus in principle but have no input data in this run.
    Listing them as zero would read as "checked, nothing found" (independent review of this tool,
    iteration 24): the theatre and impact link checkers publish no page-stated dates, and a corpus
    with no link-health file has no link states to read."""
    urls = {s.get("url") for _, _, r in rows for s in r.get("sources") or []}
    out = {}
    if not urls & set(page_dates or {}):
        out["page_date_disagrees"] = "no page-stated dates are recorded for this corpus's citations"
    if states.get(corpus) is None:
        out["only_support_link_gone"] = "no link-health file for this corpus"
    return out


def coverage(corpus, rows, states, checked, ref, not_applicable=None):
    cites = [s for _, _, r in rows for s in r.get("sources") or []]
    return {
        "records": len(rows),
        "citations": len(cites),
        # A citation without a readable date cannot be date-checked: "not checked", never "fine".
        "citations_without_readable_date": sum(1 for s in cites if not cite_iso(s.get("date"))),
        "link_check": ({"checked": checked[corpus], "age_days": (eci._date(ref) - eci._date(checked[corpus])).days}
                       if checked.get(corpus) else "not recorded: no link-health file for this corpus"),
        "citations_link_unchecked": (sum(1 for s in cites if s.get("url") not in states[corpus])
                                     if states.get(corpus) is not None else len(cites)),
        "checks_not_applicable": dict(sorted((not_applicable or NOT_APPLICABLE[corpus]).items())),
    }


def build(ref=None, corpora=None, published=None, states=None, checked=None, page_dates=None):
    """The report. Every input can be passed in, so a test can run the checks on synthetic records
    without touching the repository's files."""
    ref = ref or as_of()
    corpora = load_corpora() if corpora is None else corpora
    published = served_ids() if published is None else published
    if states is None:
        states, checked = link_health()
    checked = checked or {c: None for c in CORPORA}
    page_dates = page_stated_dates() if page_dates is None else page_dates
    targets, not_served, cover, na = [], {}, {}, {}
    for corpus in CORPORA:
        rows = corpora.get(corpus) or []
        na[corpus] = {**NOT_APPLICABLE[corpus], **unavailable(corpus, rows, states, page_dates)}
        cover[corpus] = coverage(corpus, rows, states, checked, ref, na[corpus])
        not_served[corpus] = sum(1 for _, rid, _ in rows if rid not in published)
        for system, rid, record in rows:
            if rid in published:
                targets += record_targets(corpus, system, rid, record, states, page_dates)
    targets.sort(key=lambda t: (CORPORA.index(t["corpus"]), t["system"] or "", t["record_id"],
                                -1 if t["citation_index"] is None else t["citation_index"],
                                list(CHECKS).index(t["check"]), t["claim"] or ""))
    summary = {c: {k: {p: 0 for p in PRIORITIES} for k in CHECKS if k not in na[c]} for c in CORPORA}
    for t in targets:
        summary[t["corpus"]][t["check"]][t["priority"]] += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": ref,
        "note": ("Review targets, not findings: the metadata suggests a citation may not support what its record "
                 "says. No sum across checks, no figure of merit, no ordering of records or countries; priority says only how "
                 "much of one record would rest on the citation."),
        "parameters": {"late_after_days": LATE_AFTER_DAYS, "page_date_tolerance_days": PAGE_DATE_TOLERANCE_DAYS,
                       "gone_states": list(GONE_STATES), "refused_states": list(REFUSED_STATES)},
        "priorities": {"high": "the record's occurrence, figure or attribution rests only on it",
                       "medium": "a claim rests on it, but not one of those, or other support exists",
                       "low": "other evidence on the record covers the claim"},
        "checks": CHECKS,
        "coverage": cover,
        "records_not_served": not_served,
        "summary": summary,
        "targets": targets,
    }


def print_summary(report, out=print):
    out(f"source-claim audit as of {report['as_of']} (review targets only)")
    for corpus in CORPORA:
        cov = report["coverage"][corpus]
        lc = cov["link_check"]
        lc_text = f"link check {lc['checked']} ({lc['age_days']} days old)" if isinstance(lc, dict) else "no link check recorded"
        out(f"{corpus}: {cov['records']} records, {cov['citations']} citations; "
            f"{cov['citations_without_readable_date']} without a readable date; {lc_text}")
        for check, counts in report["summary"][corpus].items():
            if sum(counts.values()):
                out(f"  {check:36s} high {counts['high']:4d}  medium {counts['medium']:4d}  low {counts['low']:4d}")
        if not any(sum(c.values()) for c in report["summary"][corpus].values()):
            out("  no targets")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Source-claim audit: review targets, never a verdict.")
    parser.add_argument("--json", action="store_true", help="print the report as JSON instead of writing it")
    parser.add_argument("--out", default=str(OUT), help="where to write the report")
    args = parser.parse_args(argv)
    report = build()
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.json:
        sys.stdout.write(text)
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print_summary(report)
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    # The console here is cp1252; served text is not.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
