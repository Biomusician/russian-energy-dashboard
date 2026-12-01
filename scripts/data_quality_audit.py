"""Internal data-quality audit of the published corpora: a work queue, never a score.

usage:
    .venv\\Scripts\\python.exe scripts\\data_quality_audit.py            summary + reports/data_quality.json
    .venv\\Scripts\\python.exe scripts\\data_quality_audit.py --json     the report on stdout

Reads only committed, published data: data/curated/ (theatre incidents and recovery, country
systems, impact layer, link-health files, research logs). It never opens data/candidates/, so it
cannot carry queue prose, reviewer reasoning or candidate ids into its output (a test holds it to
that). Every dimension is reported on its own, per corpus. There is deliberately no total, no
percentage-of-perfect and no ranking: a "74/100 data quality" would hide which kind of gap it is,
and counts are not comparable across corpora or countries (CLAUDE.md).

Deterministic: the reference date is the payload's own `as_of`, never the wall clock, so the same
data gives the same bytes. Lists of record ids are sorted; they are published ids only.

WHAT THE THREE CORPORA CAN SAY. The theatre's incidents.csv carries URLs and source types per
incident but no per-citation date, role, language or opened flag, so those dimensions are
"not recorded" there, never zero. Country-system citations carry date, role, language and opened.
Impact citations also carry titles, medium, supports and origin metadata.
"""

import argparse
import csv
import glob
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import evidence_confidence as eci  # noqa: E402
from pipeline.build_systems import event_origins, registered_domain  # noqa: E402

CURATED = ROOT / "data" / "curated"
OUT = ROOT / "reports" / "data_quality.json"
SCHEMA_VERSION = 1
# A figure in prose that no structured field carries: a review target, not an error.
FIGURE_IN_PROSE = re.compile(r"\b\d[\d,.]*\s*(?:MW|GW|megawatts?|customers|households|homes|people|"
                             r"premises|subscribers|accounts|bpd|b/d|barrels|Mt|tonnes|%|per ?cent)\b", re.I)
DISCOVERY_TYPES = {"encyclopaedia", "encyclopedia", "aggregator"}


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def as_of():
    snap = load(ROOT / "web" / "public" / "data" / "snapshot.json")
    return snap["as_of"]


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def link_states():
    """URL -> state, and the check date per file, from the committed link-health records."""
    states, checked = {}, {}
    for name, rel in (("country_systems", "systems/source_link_health.json"),
                      ("impact_layer", "global_impacts/link_health.json"),
                      ("theatre", "theatre_link_health.json")):
        path = CURATED / rel
        if path.exists():
            d = load(path)
            states.update(d.get("link_states") or {})
            checked[name] = d.get("checked")
    return states, checked


def link_dimension(urls, states):
    out = {}
    for u in urls:
        s = states.get(u, "unchecked")
        out[s] = out.get(s, 0) + 1
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------
# Theatre
# --------------------------------------------------------------------------

def audit_theatre(states, ref):
    # The published theatre events (strike table + curated incidents, as the build merged them).
    # data/processed is a build artifact, but it is exactly what readers are served.
    incidents = load(ROOT / "data" / "processed" / "incidents.json")
    with open(CURATED / "recovery.csv", encoding="utf-8", newline="") as fh:
        recovery = list(csv.DictReader(fh))
    rec_keys = {r["incident_id"] for r in recovery}
    urls, single_origin, discovery_only, discovery_any, prose_figure, bare = [], [], [], [], [], []
    for inc in incidents:
        srcs = inc.get("sources") or []
        iurls = [s["url"] for s in srcs if s.get("url")]
        # The record's own list (SR-02): a per-address type is served only when the counts match.
        types = inc.get("source_types") or [s.get("source_type") or "" for s in srcs]
        urls += iurls
        origins = {registered_domain(s["url"]) for s in srcs
                   if s.get("url") and s.get("source_type") not in DISCOVERY_TYPES and "wikipedia" not in s["url"]}
        if len(origins) <= 1:
            single_origin.append(inc["incident_id"])
        if types and all(t in DISCOVERY_TYPES for t in types):
            discovery_only.append(inc["incident_id"])
        elif any(t in DISCOVERY_TYPES for t in types):
            discovery_any.append(inc["incident_id"])
        # A citation to a site's home page establishes nothing about the event (memo M4).
        if any(re.fullmatch(r"https?://[^/]+/?", u) for u in iurls):
            bare.append(inc["incident_id"])
        if FIGURE_IN_PROSE.search(inc.get("notes") or "") and not (inc.get("capacity_affected_mw") or inc.get("capacity_affected_mtpa")):
            prose_figure.append(inc["incident_id"])
    kinds = {}
    for r in recovery:
        kinds[r["recovery_kind"] or "unrecorded"] = kinds.get(r["recovery_kind"] or "unrecorded", 0) + 1
    return {
        "records": len(incidents),
        "citations": len(urls),
        "per_citation_metadata": "not recorded: theatre citations carry URL and source type only (no date, role, language or opened flag)",
        "records_citing_a_bare_home_page": {"count": len(bare), "ids": sorted(bare)},
        "records_at_most_one_origin_domain": {"count": len(single_origin), "basis": "registered domains of non-discovery citations; a domain proxy, not a reviewed origin count"},
        "records_only_discovery_aids": sorted(discovery_only),
        "records_with_some_discovery_aid": len(discovery_any),
        "records_with_capacity_figure": sum(1 for i in incidents if i.get("capacity_affected_mw") or i.get("capacity_affected_mtpa")),
        "records_with_figure_in_notes_only": {"count": len(prose_figure), "ids": sorted(prose_figure)},
        # recovery.csv keys a row by asset and disruption date ("<asset_id>:<date>"), not by incident id.
        "recovery": {"incidents_with_recovery_row": sum(1 for i in incidents if f"{i['asset_id']}:{i['date']}" in rec_keys),
                     "recovery_rows": len(recovery),
                     "recovery_rows_by_kind": dict(sorted(kinds.items()))},
        "link_states": link_dimension(urls, states),
    }


# --------------------------------------------------------------------------
# Country systems
# --------------------------------------------------------------------------

def audit_country_systems(states):
    per = {}
    for path in sorted(glob.glob(str(CURATED / "systems" / "*" / "events.json"))):
        sid = Path(path).parent.name
        d = load(path)
        events = d["events"] if isinstance(d, dict) else d
        cites = [s for e in events for s in e["sources"]]
        recov = {}
        for e in events:
            st = (e.get("recovery") or {}).get("research_status") or "unrecorded"
            recov[st] = recov.get(st, 0) + 1
        per[sid] = {
            "records": len(events),
            "citations": len(cites),
            "citations_without_date": sum(1 for s in cites if not s.get("date")),
            "citations_without_role": sum(1 for s in cites if not s.get("source_role")),
            "citations_opened": {str(k): sum(1 for s in cites if s.get("opened") is k) for k in (True, False, None)},
            "citations_by_role": dict(sorted(_count(s.get("source_role") or "unrecorded" for s in cites).items())),
            "citations_by_language": dict(sorted(_count(s.get("language") or "unrecorded" for s in cites).items())),
            "records_at_most_one_origin": {"count": sum(1 for e in events if len(event_origins(e)) <= 1),
                                           "basis": "build_systems.event_origins: wire or registered domain; unmarked relays stay invisible, so this can undercount"},
            "records_citing_a_discovery_aid": sum(1 for e in events if any(eci.is_discovery_aid(s) for s in e["sources"])),
            "records_with_figure_in_prose_no_structured_figure": sorted(
                e["event_id"] for e in events
                if FIGURE_IN_PROSE.search((e.get("effect") or "") + " " + (e.get("summary") or "")) and not e.get("capacity_affected")),
            "recovery_research_status": dict(sorted(recov.items())),
            "link_states": link_dimension([s["url"] for s in cites if s.get("url")], states),
        }
    return per


# --------------------------------------------------------------------------
# Impact layer
# --------------------------------------------------------------------------

def audit_impacts(states):
    records = load(CURATED / "global_impacts" / "events.json")["records"]
    cites = [s for r in records for s in r["sources"]]
    non_en = [s for s in cites if (s.get("language") or "en") != "en"]
    single = sorted(r["impact_id"] for r in records
                    if eci.served_origin_count(r["sources"], r.get("attribution")) <= 1)
    attributed = [r for r in records if (r.get("attribution") or {}).get("status") not in (None, "NOT_APPLICABLE", "UNKNOWN")]
    return {
        "records_by_kind": dict(sorted(_count(r["record_kind"] for r in records).items())),
        "countries_represented": len({a for r in records for a in (r["country_a3"] if isinstance(r["country_a3"], list) else [r["country_a3"]])}),
        "citations": len(cites),
        "citations_without_date": sum(1 for s in cites if not s.get("date")),
        "citations_opened": {str(k): sum(1 for s in cites if s.get("opened") is k) for k in (True, False, None)},
        "citations_by_role": dict(sorted(_count(s.get("source_role") or "unrecorded" for s in cites).items())),
        "citations_by_medium": dict(sorted(_count(s.get("medium") or "unrecorded" for s in cites).items())),
        "social_tiers": dict(sorted(_count(((s.get("social") or {}).get("account_tier") or "not recorded") for s in cites if s.get("medium") == "social").items())),
        "non_english_citations": len(non_en),
        "non_english_without_original_title": sum(1 for s in non_en if not s.get("title_original")),
        "non_english_without_english_title": sum(1 for s in non_en if not s.get("title_en")),
        "citations_with_origin_metadata": sum(1 for s in cites if s.get("origin")),
        "citations_that_are_discovery_aids": sum(1 for s in cites if eci.is_discovery_aid(s)),
        "records_single_origin": {"count": len(single), "ids": single,
                                  "basis": "evidence_confidence.served_origin_count (lead-added, self-claims and discovery aids excluded)"},
        "records_by_effect_specificity": dict(sorted(_count(r.get("effect_specificity") or "unrecorded" for r in records).items())),
        "records_with_attribution": len(attributed),
        "records_with_disputed_attribution": sum(1 for r in records if (r.get("attribution") or {}).get("status") == "DISPUTED" or r.get("dispute")),
        "records_with_ai_involvement": sum(1 for r in records if (r.get("ai_involvement") or {}).get("status") not in (None, "NONE_REPORTED")),
        "link_states": link_dimension([s["url"] for s in cites if s.get("url")], states),
    }


def _count(values):
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


# --------------------------------------------------------------------------
# Research coverage and holds (from research logs: counts the logs publish, never the queue)
# --------------------------------------------------------------------------

def audit_research():
    out = {}
    for path in sorted(glob.glob(str(CURATED / "systems" / "*" / "research_log.json"))):
        name = Path(path).parent.name
        log = load(path)
        passes = log.get("passes") or []
        lanes = [ln for p in passes for ln in (p.get("lanes") or [])]
        last = passes[-1] if passes else {}
        out[name] = {
            "passes": len(passes),
            "last_pass": last.get("date"),
            "last_pass_status": last.get("status"),
            "lanes_recorded": len(lanes),
            # Lanes since iteration 18 carry `execution` and `source_window`; older ones `status`.
            "lane_execution": dict(sorted(_count(ln.get("execution") or ln.get("status") or "unrecorded" for ln in lanes).items())),
            "lane_source_window": dict(sorted(_count(ln.get("source_window") or "not recorded" for ln in lanes).items())),
            "lanes_stopped_by": dict(sorted(_count(ln["stopped_by"] for ln in lanes if ln.get("stopped_by")).items())),
            "held_in_last_pass": (last.get("outcome") or {}).get("held"),
        }
    g = load(CURATED / "global_impacts" / "research_log.json")
    families = g.get("source_families") or []
    out["global_impacts"] = {
        "latest_research_date": g.get("latest_research_date"),
        "status": g.get("status"),
        "source_families": len(families),
        "family_status": dict(sorted(_count(f.get("status") or "unrecorded" for f in families).items())),
        "lead_holds": len(g.get("lead_holds") or []),
    }
    return out


def build(ref=None):
    ref = ref or as_of()
    states, checked = link_states()
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": ref,
        "note": "A work queue of separate dimensions. No score, no total, no ranking; counts are not comparable across corpora or countries.",
        "link_checks": {name: {"checked": c, "age_days": days_between(c, ref) if c else None} for name, c in sorted(checked.items())},
        "theatre": audit_theatre(states, ref),
        "country_systems": audit_country_systems(states),
        "impact_layer": audit_impacts(states),
        "research_logs": audit_research(),
    }


def summary(report, out=print):
    t, imp = report["theatre"], report["impact_layer"]
    out(f"data-quality audit as of {report['as_of']} (work queue; no score)")
    for name, lc in report["link_checks"].items():
        out(f"  link check {name}: {lc['checked']} ({lc['age_days']} days old)")
    out(f"theatre: {t['records']} records, {t['citations']} citations; {t['records_at_most_one_origin_domain']['count']} at most one origin domain; "
        f"{len(t['records_only_discovery_aids'])} only discovery aids; {t['records_with_capacity_figure']} with a capacity figure; "
        f"links {t['link_states']}")
    for sid, c in report["country_systems"].items():
        out(f"{sid}: {c['records']} records, {c['citations']} citations; undated {c['citations_without_date']}; "
            f"one origin {c['records_at_most_one_origin']['count']}; discovery aid {c['records_citing_a_discovery_aid']}; "
            f"recovery {c['recovery_research_status']}; links {c['link_states']}")
    out(f"impact layer: {imp['records_by_kind']}; {imp['countries_represented']} countries; {imp['citations']} citations; "
        f"undated {imp['citations_without_date']}; single origin {imp['records_single_origin']['count']}; "
        f"non-English without original title {imp['non_english_without_original_title']}; links {imp['link_states']}")
    for name, r in report["research_logs"].items():
        if name == "global_impacts":
            out(f"research impact layer: latest {r['latest_research_date']}; families {r['family_status']}; lead holds {r['lead_holds']}")
            continue
        out(f"research {name}: last pass {r['last_pass']} ({r['last_pass_status']}); lanes {r['lane_execution']}; "
            f"stopped by {r['lanes_stopped_by']}; held in last pass {r['held_in_last_pass']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Internal data-quality audit (work queue, never a score).")
    parser.add_argument("--json", action="store_true", help="print the report as JSON instead of writing it")
    parser.add_argument("--out", default=str(OUT), help="where to write the report")
    args = parser.parse_args(argv)
    report = build()
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.json:
        sys.stdout.write(text)
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    summary(report)
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    # The console here is cp1252; served text is not.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
