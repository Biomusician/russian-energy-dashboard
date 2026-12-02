"""Build the country systems and the global manifest (iteration 14).

For every system in `systems.COUNTRY_SYSTEMS` this reads the curated sources under
`data/curated/systems/<id>/` and emits `data/processed/systems/<id>/`:

  system.json      what the system is, what its evidence supports, and why it has no score
  events.json      reviewed, publicly reported major disruptions, admin-1 precision at most,
                   and the episodes they group into (one hazard or one statement = one episode)
  regions.geojson  the first-level units the events are aggregated to

and, once for all systems, `data/processed/global/manifest.json` and `global/world.geojson`.

WHAT IT DELIBERATELY DOES NOT DO.
- It computes no index, no sector value and no decay. Every sector's published state is at
  most CONTEXT_ONLY until a recovery model for that country is approved
  (GLOBAL_METHODOLOGY.md §2, §8.3). A country with no score shows no score: never a zero.
- It reads no candidate file. `data/candidates/` is a research queue; only the reviewed events
  in `data/curated/systems/<id>/events.json` (written by `scripts/import_candidates.py`) reach a
  payload. The same human-gated rule that has kept discovery out of the Russia build since
  iteration 6.
- It emits no coordinate for any event, and no field that orders systems by any figure.
"""

import datetime as dt
import functools
import re
import unicodedata
from urllib.parse import unquote

from pipeline import evidence_confidence, geo, global_context, gulf_context, systems
from pipeline.config import ASSET_CLASSES, CURATED, DISRUPTION_CAUSES, RAW, SECTORS
from pipeline import outputs
from pipeline.util import fetch, log, read_json, write_json

SYSTEMS_CURATED = CURATED / "systems"
ADMIN1_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
              "geojson/ne_10m_admin_1_states_provinces.geojson")
ADMIN0_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
              "geojson/ne_50m_admin_0_countries.geojson")

# ISO 3166-2 changed four Indian codes in November 2023; Natural Earth (last released 2022)
# still carries the old ones. The events use the current codes, so the geometry is moved to them.
ISO_CODE_FIXES = {"IN-CT": "IN-CG", "IN-UT": "IN-UK", "IN-OR": "IN-OD", "IN-TG": "IN-TS"}
# Iran. Natural Earth carries the ISO 3166-2:IR numbering from before the November 2020 revision,
# in which all but two codes mean a different province today ("IR-07" was Tehran and is now Fars),
# and it gives Alborz its parent Tehran's code. A code a researcher takes from any current source
# would land on the wrong province with no error, so the units are moved to today's codes by name
# (docs/countries/IR_SOURCE_AUDIT.md, geography; checked against an independent listing).
NAME_CODE_FIXES = {("IRN", name): code for name, code in {
    "Markazi": "IR-00", "Gilan": "IR-01", "Mazandaran": "IR-02", "East Azarbaijan": "IR-03",
    "West Azarbaijan": "IR-04", "Kermanshah": "IR-05", "Khuzestan": "IR-06", "Fars": "IR-07",
    "Kerman": "IR-08", "Razavi Khorasan": "IR-09", "Esfahan": "IR-10", "Sistan and Baluchestan": "IR-11",
    "Kordestan": "IR-12", "Hamadan": "IR-13", "Chahar Mahall and Bakhtiari": "IR-14", "Lorestan": "IR-15",
    "Ilam": "IR-16", "Kohgiluyeh and Buyer Ahmad": "IR-17", "Bushehr": "IR-18", "Zanjan": "IR-19",
    "Semnan": "IR-20", "Yazd": "IR-21", "Hormozgan": "IR-22", "Tehran": "IR-23", "Ardebil": "IR-24",
    "Qom": "IR-25", "Qazvin": "IR-26", "Golestan": "IR-27", "North Khorasan": "IR-28",
    "South Khorasan": "IR-29", "Alborz": "IR-30",
}.items()}
# A system whose every unit must be renamed: a unit the table misses is an error, not a fallback
# to the old code, which would be another province's.
NAME_CODE_COMPLETE = {"IRN": 31}

# Special administrative regions that Natural Earth files as their own admin-0 units. They are
# part of the China system as single units. Their admin-1 districts are not used.
SAR_UNITS = {"cn": {"HKG": ("CN-HK", "Hong Kong"), "MAC": ("CN-MO", "Macau")}}

# Simplification tolerance in degrees. Canada's Arctic coastline is enormous at 0.01; 0.02 halves
# it with no visible loss at country zoom (measured in GLOBAL_GEOGRAPHY.md).
REGION_TOLERANCE = {"ca": 0.02}
DEFAULT_TOLERANCE = 0.01
WORLD_TOLERANCE = 0.15

# Vocabulary the country systems need and the Russia theatre does not. Kept OUT of the Russia
# taxonomy on purpose: adding a cause there changes what its filters and cause weights mean,
# which is an owner decision (GLOBAL_METHODOLOGY §8.5).
TAXONOMY_EXTENSIONS = {
    "asset_classes": {
        "system_wide": "System-wide (grid area or supply system)",
        "upstream_production": "Upstream production",
    },
    "causes": {
        "natural_hazard": "Natural hazard (weather, wildfire, flood, earthquake)",
        "labour": "Labour action",
    },
}

# The only fields an emitted event may carry. Anything else a lane wrote stays in the queue.
EVENT_FIELDS = (
    "event_id", "date", "date_precision", "date_end", "region_code", "region_name",
    "geography_precision", "regions_affected", "facility_name", "facility_name_local", "operator",
    "asset_class", "cause", "summary", "effect", "inclusion_basis", "criterion_met",
    "threshold_basis", "capacity_affected", "sources", "recovery", "review", "episode_id",
    "hazard_name", "publication",
)
# Fields the build computes from the served record and never reads from a curated file (iteration
# 22). A value a lane typed under one of these names is not copied: `_event` reads EVENT_FIELDS only.
DERIVED_EVENT_FIELDS = ("evidence_confidence",)
# Iteration 20. A capacity figure carries its uncertainty, so nothing downstream can read a lower
# bound, an approximate figure or one unit of a larger event as an exact total. Nothing sums these
# figures and nothing should until the methodology says how.
CAPACITY_FIELDS = ("value", "value_min", "value_max", "qualifier", "measure", "unit", "source_says")
CAPACITY_QUALIFIERS = ("exact", "about", "at_least", "at_most", "range", "component_only", "disputed")
# What the figure is a figure OF. A refinery's nameplate is not the amount lost when it burned.
CAPACITY_MEASURES = ("affected", "facility_size", "other")
_AT_LEAST = re.compile(r"\b(more than|over(?=\s+\d)|at least|upwards of|exceed\w*|in excess of|plus de|au moins)\b"
                       r"|أكثر من|اكثر من|ما لا يقل عن|بیش از|超过", re.I)
_AT_MOST = re.compile(r"\b(as many as|up to|at most|no more than|jusqu'à)\b", re.I)
_ABOUT = re.compile(r"\b(about|approximately|approx\.?|around|nearly|almost|roughly|estimated|"
                    r"près de|environ|quelque)\b|~|ما يقارب|حوالي|نحو|قرابة|في حدود|约|近", re.I)
_RANGE = re.compile(r"\bbetween\b|ما بين|بين .+ و|\d[\d,. ]*\s*(?:-|–|to|à|إلى)\s*\d", re.I)


def capacity_qualifier(source_says):
    """The qualifier the source's own words carry. A suggestion for a record that has none; a
    reviewer's explicit qualifier always wins, and an unrecognised wording reads as exact only
    because the source stated a bare number."""
    text = source_says or ""
    if _RANGE.search(text):
        return "range"
    if _AT_LEAST.search(text):
        return "at_least"
    if _AT_MOST.search(text):
        return "at_most"
    if _ABOUT.search(text):
        return "about"
    return "exact"


def normalize_capacity(cap):
    """A capacity block in the iteration-20 shape. An older block ({value, unit, source_says}) gets
    a qualifier from its wording; a bound is never left standing as a point value."""
    if not cap:
        return None
    out = {k: cap.get(k) for k in CAPACITY_FIELDS}
    q = out["qualifier"] or capacity_qualifier(out["source_says"])
    out["qualifier"] = q
    out["measure"] = out["measure"] or "affected"
    v = out["value"]
    if q == "at_least":
        out["value_min"] = out["value_min"] if out["value_min"] is not None else v
        out["value"] = None
    elif q == "at_most":
        out["value_max"] = out["value_max"] if out["value_max"] is not None else v
        out["value"] = None
    elif q in ("range", "disputed"):
        out["value"] = None
    return out


# The date string carries its own precision, so no reader can take the first of a month for a
# reported day (iteration 20). A month written "2026-04-01" printed as "1 Apr" in one view.
DATE_SHAPES = {"day": r"\d{4}-\d{2}-\d{2}", "month": r"\d{4}-\d{2}", "year": r"\d{4}"}


MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def reader_date(iso):
    """A day as the pages print it ("11 Nov 2026"), for a date inside a generated sentence. ISO stays
    in the data fields; a sentence a reader sees uses one style (iteration 20, §74)."""
    if not iso:
        return "undated"
    d = iso if isinstance(iso, dt.date) else dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {MONTH_ABBR[d.month - 1]} {d.year}"


def canonical_date(date, precision):
    """The canonical spelling of a date at its precision: the compatibility path for queue
    records written before iteration 20 ("2026-04-01" with precision month becomes "2026-04")."""
    if not date:
        return date
    return {"month": date[:7], "year": date[:4]}.get(precision, date)


def date_problems(eid, e):
    out = []
    shape = DATE_SHAPES.get(e.get("date_precision"))
    if shape is None:
        return [f"{eid}: unknown date precision {e.get('date_precision')!r}"]
    if not re.fullmatch(shape, e.get("date") or ""):
        out.append(f"{eid}: a {e['date_precision']}-precision date must be written {shape.replace(chr(92) + 'd', 'n')}")
    else:
        try:
            dt.date.fromisoformat({"month": e["date"] + "-01", "year": e["date"] + "-01-01"}.get(e["date_precision"], e["date"]))
        except ValueError:
            out.append(f"{eid}: {e['date']!r} is not a calendar date")
    end = e.get("date_end")
    if end:
        if not re.fullmatch(DATE_SHAPES["day"], end):
            out.append(f"{eid}: an end date is a day, YYYY-MM-DD")
        elif end < e.get("date", ""):
            out.append(f"{eid}: the end date precedes the start")
    return out


def capacity_problems(eid, cap):
    """Why a capacity block cannot ship, as a list. Each qualifier has exactly one shape."""
    if cap is None:
        return []
    out = []
    if set(cap) != set(CAPACITY_FIELDS):
        return [f"{eid}: capacity_affected must carry exactly {CAPACITY_FIELDS}"]
    q, v, lo, hi = cap["qualifier"], cap["value"], cap["value_min"], cap["value_max"]
    if q not in CAPACITY_QUALIFIERS:
        out.append(f"{eid}: unknown capacity qualifier {q!r}")
    if cap["measure"] not in CAPACITY_MEASURES:
        out.append(f"{eid}: unknown capacity measure {cap['measure']!r}")
    for x in (v, lo, hi):
        if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0):
            out.append(f"{eid}: a capacity figure must be a non-negative number")
    if not cap.get("unit") or not cap.get("source_says"):
        out.append(f"{eid}: a capacity figure needs its unit and the source's words")
    shape = {
        "exact": v is not None and lo is None and hi is None,
        "about": v is not None and lo is None and hi is None,
        "component_only": v is not None and lo is None and hi is None,
        "at_least": v is None and lo is not None and hi is None,
        "at_most": v is None and lo is None and hi is not None,
        "range": v is None and lo is not None and hi is not None and lo < hi,
        # Sources that disagree are not resolved by picking one: no point value, no span.
        "disputed": v is None and lo is None and hi is None,
    }
    if q in shape and not shape[q]:
        out.append(f"{eid}: capacity qualifier {q!r} does not match its value fields")
    return out


# No `title`: headlines are the publishers' words, not ours, and the page shows the publisher.
SOURCE_FIELDS = ("url", "publisher", "date", "language", "source_role", "opened")
# Iteration 19. A non-English source keeps its title in its own script with an English gloss, and a
# date converted from another calendar keeps what the source wrote. Emitted only where present.
OPTIONAL_SOURCE_FIELDS = ("title_original", "title_en")
OPTIONAL_EVENT_FIELDS = ("source_date_text", "date_calendar", "conversion_basis")
DATE_CALENDARS = ("gregorian", "solar_hijri", "hijri")
# What the campaign classification of a system may be (conflict_campaigns.json, system_states).
CAMPAIGN_STATES = ("ACTIVE_KINETIC_CAMPAIGN", "RECENT_ENDED_CAMPAIGN", "NO_ACTIVE_CAMPAIGN", "UNCERTAIN")
RESTRICTING_STATES = ("ACTIVE_KINETIC_CAMPAIGN", "RECENT_ENDED_CAMPAIGN", "UNCERTAIN")
MATURITY = ("monitored", "research_preview")
# Id of a kinetic record where policy puts such records at country level: date, class, a counter or
# hash. It names no facility, because an id travels into feeds, ledgers and review files.
OPAQUE_ID = r"{cc}-\d{{4}}-\d{{2}}(-\d{{2}})?-[a-z-]+-attack-[0-9a-z]{{1,6}}"
# The token the import writes: six hex digits of a keyed hash (safety red team, iteration 21). A
# counter ("-attack-2") says a sibling candidate of the same date and class exists, held or not,
# and an unkeyed hash of a queue id that names the plant can be matched by guessing names.
OPAQUE_TOKEN = r"[0-9a-f]{6}"
RECOVERY_FIELDS = ("research_status", "kind", "date", "evidence", "url")
# WITHHELD_ACTIVE_CAMPAIGN is a PUBLICATION state, not a research result: the record belongs to a
# kinetic campaign that is still active, so its facility-specific recovery status is not published
# (docs/CURRENT_EVENT_PUBLICATION_POLICY.md). It is never "no evidence" and never "not researched".
WITHHELD = "WITHHELD_ACTIVE_CAMPAIGN"
RECOVERY_STATUSES = ("EVIDENCE_FOUND", "RESEARCHED_NO_PUBLIC_EVIDENCE", "NOT_YET_RESEARCHED", WITHHELD)
# What KIND of recovery evidence was found. Required whenever the status is EVIDENCE_FOUND: the
# iteration-14 red team found an estimate, a "nothing was lost" case and a supply-continuity
# statement all rendered as "recovery evidence found". Service restored is not a facility
# rebuilt; an estimate is not an observation; partial is not full.
RECOVERY_KINDS = ("full_restart", "partial_restart", "service_restored", "partial_restoration",
                  "estimate", "supply_unaffected_statement", "no_supply_lost")
# The kinds that report a facility or service actually coming back (fully or partly).
OBSERVED_RECOVERY_KINDS = ("full_restart", "partial_restart", "service_restored", "partial_restoration")
# What a lane may say a sector COULD reach. Published beside, never as, the sector state.
ASSESSMENTS = ("READY", "EXPERIMENTAL", "INCOMPLETE", "UNSUITABLE", "INSUFFICIENT_EVIDENCE",
               "NOT_APPLICABLE", "NOT_YET_RESEARCHED")

RESEARCH_STATUSES = ("complete", "partial")
# Iteration 16 splits research into two kinds. A TARGETED pass chases named gaps and leads; a
# SYSTEMATIC pass declares its source lanes and window before searching and executes every lane.
# Only a systematic pass can make research coverage complete (onboarding gate item 7B).
RESEARCH_KINDS = ("systematic", "targeted")
RESEARCH_OUTCOME_KEYS = ("candidates", "records", "accepted", "insufficient_evidence", "rejected",
                         "duplicate", "out_of_scope", "held")
RESEARCH_LANE_KEYS = ("lane", "source_family", "registry", "status", "reason", "covered_through")
# Iteration 18: two independent dimensions replace the binary lane status (GLOBAL_METHODOLOGY,
# "Research coverage vocabulary"). EXECUTION is what the analyst did; SOURCE WINDOW is what the
# publisher has made available. "The publisher has not released 2026" and "we ran 2 of 90 searches"
# were both "partial", and read the same. Earlier passes keep the status they were logged with:
# re-describing them would be moving the goalposts.
EXECUTION_STATES = ("not_started", "partial", "declared_search_complete", "enumerated_complete")
SOURCE_WINDOW_STATES = ("current_through_end_date", "publisher_not_yet_released", "inaccessible",
                        "no_census_exists", "rolling_archive_gap", "unknown")
UNIVERSE_KINDS = ("census", "report_archive", "declared_query_set")
RESEARCH_LANE_KEYS_V2 = ("lane", "source_family", "registry", "universe_kind", "execution", "source_window",
                         "covered_through", "languages_required", "languages_executed", "queries_declared",
                         "queries_run", "items_enumerated", "items_in_universe", "limitation", "finding",
                         "carried_forward", "stopped_by")
# The window every country system covers. A systematic pass that starts later is a top-up: it can
# never make the whole record "complete" (iteration 16, research red team).
COVERAGE_START = "2022-01-01"

# SOURCE STALE LIMITS ARE DISPLAY POLICY, NOT METHODOLOGY (iteration 16). They decide when the
# page tells a reader to re-check a source before relying on it. They never decide whether an
# event is accepted, never enter a number, and never touch a historical reconstruction; a test
# holds that. Each source names a class; its limit is the class's, never typed per source, so a
# limit cannot drift away from its stated rationale.
STALE_POLICIES = {
    "monthly": {"days": 120, "rationale": "three monthly releases missed, plus a month of publication lag"},
    "quarterly": {"days": 180, "rationale": "two quarterly releases missed"},
    "semiannual": {"days": 400, "rationale": "two half-yearly releases missed, plus about a month of lag"},
    "annual": {"days": 400, "rationale": "one annual release missed, plus about a month of lag"},
    "event_driven": {"days": 180, "rationale": "no release cycle; the registry entry (access, licence, "
                                               "address) is re-checked at least twice a year"},
}
# How often a SYSTEMATIC research pass should be repeated before research coverage reads as due.
# Also display policy; like the stale limits it never changes an accepted event.
RESEARCH_CADENCE_DAYS = 365


def _in_use(source):
    return not source["role"].startswith("rejected")


def validate_sources(system_id, doc, research_log):
    """Every source a country relies on says when it was last checked, how often it publishes and
    which stale policy applies; every research pass says what it covered and whether it finished.

    Source freshness and research completeness are validated separately and never derived from
    one another: a fresh registry says nothing about whether the event search was systematic."""
    problems = []
    for s in doc["sources"]:
        if not s.get("last_checked"):
            problems.append(f"source {s['name']!r} has no last-checked date")
        if not _in_use(s):
            continue
        pol = s.get("stale_policy")
        if not s.get("publication_cadence") or pol not in STALE_POLICIES:
            problems.append(f"source {s['name']!r} is used but states no cadence or stale policy")
        elif s.get("stale_after_days") != STALE_POLICIES[pol]["days"]:
            problems.append(f"source {s['name']!r}: stale_after_days must be the {pol!r} policy's "
                            f"{STALE_POLICIES[pol]['days']}, not {s.get('stale_after_days')!r}")
    for p in research_log["passes"]:
        tag = f"research pass {p.get('date')} ({p.get('by')})"
        if p.get("status") not in RESEARCH_STATUSES:
            problems.append(f"{tag}: status must be one of {RESEARCH_STATUSES}")
        if p.get("kind") not in RESEARCH_KINDS:
            problems.append(f"{tag}: kind must be one of {RESEARCH_KINDS}")
        if p.get("status") == "partial" and not p.get("status_reason"):
            problems.append(f"{tag}: a partial pass must say why")
        if not (p.get("window") and len(p["window"]) == 2 and p["window"][0] <= p["window"][1]):
            problems.append(f"{tag}: window must be [start, end]")
        # Counts only. A narrative field here would publish what the queue keeps private.
        outcome = p.get("outcome", {})
        extra = set(outcome) - set(RESEARCH_OUTCOME_KEYS)
        if extra:
            problems.append(f"{tag}: outcome carries non-count fields {sorted(extra)}")
        if any(not isinstance(v, int) or isinstance(v, bool) for v in outcome.values()):
            problems.append(f"{tag}: outcome values must be integer counts")
        if "under_review" in p and not isinstance(p["under_review"], bool):
            problems.append(f"{tag}: under_review is true or false")
        lanes = p.get("lanes") or []
        for lane in lanes:
            if "execution" in lane:
                problems.extend(f"{tag}: {x}" for x in lane_problems(lane, p.get("window")))
            elif set(lane) - set(RESEARCH_LANE_KEYS) or lane.get("status") not in RESEARCH_STATUSES:
                problems.append(f"{tag}: lane {lane.get('lane')!r} must hold only "
                                f"{RESEARCH_LANE_KEYS} with a status in {RESEARCH_STATUSES}")
        if p.get("kind") == "systematic":
            if not lanes:
                problems.append(f"{tag}: a systematic pass declares its source lanes")
            # The lanes are those of a plan committed BEFORE searching; the plan is named so a
            # test can compare the two (tests/test_pipeline.py, the plan-commit test).
            plan = p.get("plan") or {}
            if not (plan.get("document") and plan.get("commit")):
                problems.append(f"{tag}: a systematic pass names its plan document and commit")
            registry = {x["name"] for x in doc["sources"] if _in_use(x)}
            for lane in lanes:
                if "status" in lane and lane.get("status") == "partial" and not lane.get("reason"):
                    problems.append(f"{tag}: lane {lane.get('lane')!r} is partial without a reason")
                # The lane completion contract (iteration 17): a lane says how far its universe was
                # searched. Complete means searched to the end of the pass window; a source that
                # has not yet published the tail of the window leaves the lane partial.
                ct = lane.get("covered_through")
                if ct is not None and (not isinstance(ct, str) or (p.get("window") and ct > p["window"][1])):
                    problems.append(f"{tag}: lane {lane.get('lane')!r} covered_through {ct!r} is not a date "
                                    "within the pass window")
                ends_early = ct is not None and p.get("window") and ct < p["window"][1]
                if lane.get("status") == "complete" and ends_early:
                    problems.append(f"{tag}: lane {lane.get('lane')!r} is complete but covered only "
                                    f"through {ct}")
                # A lane searched sources the registry must list, or source freshness would be
                # stated for a different set of sources than the search used.
                names = lane.get("registry") or []
                if not names or set(names) - registry:
                    problems.append(f"{tag}: lane {lane.get('lane')!r} names no registry source, or "
                                    f"one not in use: {sorted(set(names) - registry)}")
            # Complete is a process claim: every declared lane executed. One skipped lane and the
            # pass is partial, however quiet the other lanes were.
            if p.get("status") == "complete" and not all(_lane_done(lane) for lane in lanes):
                problems.append(f"{tag}: complete, but a declared lane is not")
        elif p.get("status") == "complete":
            problems.append(f"{tag}: only a systematic pass can be complete")
    if problems:
        raise ValueError(f"system {system_id} sources: " + "; ".join(problems))


def lane_problems(lane, window):
    """The two-dimension lane contract (iteration 18). Each rule stops a lane reading as more
    finished than it is: a query set is never a census, a blocked source is never searched, an
    English-only run of a bilingual lane is never declared complete."""
    name = lane.get("lane")
    out = []
    if set(lane) - set(RESEARCH_LANE_KEYS_V2):
        out.append(f"lane {name!r} carries unexpected fields {sorted(set(lane) - set(RESEARCH_LANE_KEYS_V2))}")
    ex, win, kind = lane.get("execution"), lane.get("source_window"), lane.get("universe_kind")
    if ex not in EXECUTION_STATES:
        out.append(f"lane {name!r}: execution {ex!r} is not one of {EXECUTION_STATES}")
    if win not in SOURCE_WINDOW_STATES:
        out.append(f"lane {name!r}: source_window {win!r} is not one of {SOURCE_WINDOW_STATES}")
    if kind not in UNIVERSE_KINDS:
        out.append(f"lane {name!r}: universe_kind {kind!r} is not one of {UNIVERSE_KINDS}")
    required, executed = set(lane.get("languages_required") or []), set(lane.get("languages_executed") or [])
    if not required:
        out.append(f"lane {name!r} names no required language")
    ran_all_languages = required <= executed
    ct, end = lane.get("covered_through"), (window or [None, None])[1]
    if ex == "enumerated_complete":
        if kind == "declared_query_set":
            out.append(f"lane {name!r}: a declared query set can never be enumerated_complete")
        if win not in ("current_through_end_date", "publisher_not_yet_released"):
            out.append(f"lane {name!r}: enumerated_complete with source_window {win!r}")
        if not ran_all_languages:
            out.append(f"lane {name!r}: enumerated_complete without its required languages")
    if ex == "declared_search_complete":
        if kind != "declared_query_set":
            out.append(f"lane {name!r}: only a declared query set can be declared_search_complete")
        if win != "no_census_exists":
            out.append(f"lane {name!r}: a declared query set has no census, so its window is no_census_exists")
        if not ran_all_languages:
            out.append(f"lane {name!r}: declared_search_complete without its required languages")
        qd, qr = lane.get("queries_declared"), lane.get("queries_run")
        if not (isinstance(qd, int) and qd > 0 and isinstance(qr, int) and qr >= qd):
            out.append(f"lane {name!r}: declared_search_complete needs every declared query run ({qr} of {qd})")
    if lane.get("stopped_by") not in (None, "search_limit"):
        out.append(f"lane {name!r}: stopped_by {lane.get('stopped_by')!r} is not a known reason")
    if lane.get("stopped_by") and ex in ("enumerated_complete", "declared_search_complete"):
        out.append(f"lane {name!r}: stopped early, so it cannot be complete")
    if win == "inaccessible" and ex in ("enumerated_complete", "declared_search_complete"):
        out.append(f"lane {name!r}: a source that refused access was not searched")
    if ex == "not_started" and (lane.get("queries_run") or lane.get("items_enumerated")):
        out.append(f"lane {name!r}: not_started but records work done")
    if ex in ("not_started", "partial") or win != "current_through_end_date":
        if not lane.get("limitation"):
            out.append(f"lane {name!r} states no limitation")
    if ct is not None and end and ct > end:
        out.append(f"lane {name!r}: covered_through {ct} is after the window end")
    if win == "current_through_end_date" and ex == "enumerated_complete" and ct != end:
        out.append(f"lane {name!r}: current through the end date but covered_through is {ct}")
    if win == "publisher_not_yet_released" and (ct is None or (end and ct >= end)):
        out.append(f"lane {name!r}: publisher_not_yet_released needs a covered_through before the window end")
    return out


def _lane_done(lane):
    """Every declared lane executed as far as the public evidence permits. Blocked or unknown
    sources do not qualify, whatever the analyst did."""
    if "execution" in lane:
        return (lane["execution"] in ("enumerated_complete", "declared_search_complete")
                and lane["source_window"] not in ("inaccessible", "unknown"))
    return lane.get("status") == "complete"


# The state a reader is told, computed from the two dimensions, never stored or typed. Order
# matters: a blocked source reads as blocked however much of the rest was done.
def lane_summary_state(lane):
    if "execution" not in lane:
        return "legacy"
    ex, win = lane["execution"], lane["source_window"]
    # A lane nobody started, or whose source refused, is not "stopped by the search limit" however
    # the allowance stood: seven Gulf lanes read that way (release methodology red team).
    if ex == "not_started":
        return "blocked_by_source" if win == "inaccessible" else "not_started"
    if win == "inaccessible":
        return "blocked_by_source"
    # Our own search allowance ran out: not the publisher's doing, and the queries can still be run.
    if lane.get("stopped_by") == "search_limit":
        return "stopped_by_search_limit"
    if ex == "enumerated_complete":
        return "current_through_latest_release" if win == "publisher_not_yet_released" else "universe_searched"
    if ex == "declared_search_complete":
        return "declared_query_set_run"
    return "partially_searched"


LANE_SUMMARY_STATES = ("stopped_by_search_limit", "universe_searched", "current_through_latest_release", "declared_query_set_run",
                       "partially_searched", "blocked_by_source", "not_started", "legacy")


# The outcome counts a campaign page may serve (iteration 20, §42): none. How many candidates were
# looked at, held or rejected beside one published attack record is a hint of the campaign's scale,
# and the published count is the page's own record list. Since the safety red team of iteration 20
# the committed log of such a system carries no counts either: they are in the local
# data/candidates/research_outcomes.json, and the public log has `under_review` only.
PUBLIC_OUTCOME_UNDER_CAMPAIGN = ()


# Prose that tells a reader of a held or candidate record. Under the campaign rule the served log
# says only whether review continues (`under_review`); a stated gap such as "one 2024 outage ... is
# held" is a count and a description of a held record all the same (safety red team, iteration 21).
HELD_WORDING = re.compile(r"\b(held|holds?|withheld|candidates?|on hold)\b", re.I)
_PASS_PROSE = ("scope", "status_reason")
_LANE_PROSE = ("finding", "reason", "limitation", "status", "source_family")


def held_wording_problems(doc, research_log):
    """Held-record wording in a campaign system's stated gaps and served research prose."""
    texts = [("research gap", g) for g in doc.get("research_gaps") or []]
    for p in research_log.get("passes", []):
        texts += [(f"pass {p.get('date')} {k}", p.get(k)) for k in _PASS_PROSE]
        for lane in p.get("lanes") or []:
            texts += [(f"pass {p.get('date')} lane {lane.get('lane')} {k}", lane.get(k)) for k in _LANE_PROSE]
    return [f"{where} speaks of held or candidate records under the campaign rule ({m.group(0)!r})"
            for where, t in texts if isinstance(t, str) for m in [HELD_WORDING.search(t)] if m]


def public_research_log(research_log, restricted):
    """The research log as served. Unchanged outside the campaign policy; under it, each pass's
    outcome keeps only the published count, and `under_review` says whether anything else is
    still held, without saying how much."""
    if not restricted:
        return research_log
    out = {**research_log, "passes": []}
    for p in research_log.get("passes", []):
        o = p.get("outcome") or {}
        under = p["under_review"] if "under_review" in p else bool(o.get("held") or o.get("insufficient_evidence"))
        q = {**p, "outcome": {k: o[k] for k in PUBLIC_OUTCOME_UNDER_CAMPAIGN if k in o}, "under_review": under}
        out["passes"].append(q)
    return out


def research_freshness(research_log, kind="systematic"):
    """When the event search was last done SYSTEMATICALLY, over what window, and when it is due.

    Derived from the research log only, never from the source registry: sources being current
    does not mean the search was. `next_due` is a date; whether it has passed is computed on the
    reader's clock, like every other age on these pages."""
    systematic = [p for p in research_log.get("passes", []) if p.get("kind") == kind]
    # Two passes can share a date (iteration 20: a continuation written the day of the pass it
    # continues); the later in the log is the newer. max() alone returned the first of a tie.
    last = max(enumerate(systematic), key=lambda ip: (ip[1]["date"], ip[0]))[1] if systematic else None
    due = None
    completeness = "never_systematic"
    lanes = []
    summary = {}
    if last:
        due = (dt.date.fromisoformat(last["date"]) + dt.timedelta(days=RESEARCH_CADENCE_DAYS)).isoformat()
        lanes = last.get("lanes") or []
        # A complete top-up over a later window does not complete the record from 2022.
        covers = last["window"][0] <= COVERAGE_START
        completeness = "complete" if last["status"] == "complete" and covers else "partial"
        summary = {}
        for lane in lanes:
            s = lane_summary_state(lane)
            summary[s] = summary.get(s, 0) + 1
        # A partial pass does not reset the clock: its unfinished lanes are owed now (analytics
        # red team: every country read "next due" a year out with 0 of N lanes complete).
        if completeness != "complete":
            due = last["date"]
    return {
        "last_systematic_pass": last["date"] if last else None,
        "coverage_window": last["window"] if last else None,
        "covers_full_window": bool(last) and last["window"][0] <= COVERAGE_START,
        "lanes_declared": len(lanes),
        "lanes_complete": sum(1 for x in lanes if _lane_done(x)),
        # Not a percentage, on purpose: a lane waiting on a publisher and a lane that ran 2 of 90
        # searches must not add up to one number.
        "lane_states": summary,
        "first_systematic_pass": min((p["date"] for p in systematic), default=None),
        "completeness": completeness,
        "research_cadence_days": RESEARCH_CADENCE_DAYS,
        "next_due": due,
        "note": ("Research coverage describes the event search, not the sources: a country's sources "
                 "can all be current while its search is unfinished, and a finished search can rest "
                 "on a source whose own data is old. A fully executed search procedure is not "
                 "complete knowledge: it means the declared sources were searched, not that nothing "
                 "else happened."),
    }


# Why two records may share an episode (iteration 15, tightened in iteration 16). One hurricane
# yields an outage record per state plus shut-ins and port closures; counting records would make
# hazard-prone regions look several times more disrupted than they were. But a grouping is itself
# a claim, so every basis is EXPLICIT: something a source says, never something inferred from
# being close in time or place.
EPISODE_BASES = {
    "named_hazard": "The records name the same storm, flood, heat wave or other hazard.",
    "explicit_common_event": "A source explicitly says these records belong to one common event.",
    "coordinated_wave": "A source explicitly identifies these records as one coordinated attack or wave.",
    "explicit_continuation": "A later record reports the same operational disruption continuing.",
}
SINGLETON = "singleton"
SINGLETON_TEXT = "No other record is tied to this one by a named hazard or an explicit common event."
# Retired in iteration 16. A source that LISTS several incidents in one statement is provenance,
# not evidence that they are one event: the Saudi energy ministry's April 2026 statement listed
# attacks it also said were separate. Named so the build can say why it refuses them.
RETIRED_EPISODE_BASES = {
    "single_statement": "one statement listing several records is not evidence they are one episode",
    "continuing_shortfall": "renamed explicit_continuation",
    "single_record": f"renamed {SINGLETON}",
}
# A shared basis other than a named hazard must point at the source that says so.
EVIDENCED_BASES = ("explicit_common_event", "coordinated_wave", "explicit_continuation")

# Causes whose records fall under an active campaign's publication rule.
KINETIC_CAUSES = ("kinetic_strike", "sabotage")
# Wording that reports a facility's CURRENT operating state. Not allowed in the summary or effect
# of a record under an active campaign: it would publish there what the withheld recovery block
# does not (docs/CURRENT_EVENT_PUBLICATION_POLICY.md §4).
STATUS_WORDING = re.compile(
    r"restart|resum|reopen|back (online|in service)|returned to|recover(ed|y)|restor|"
    r"still (shut|offline|halted|closed|down)|remain(s|ed)? (shut|offline|halted|closed)|"
    r"operating at|running at|operat(ing|ion) at \d|postpon|planned restart|"
    r"not (yet )?resumed|had not resumed|knock-on|cancel|expected|extended|repair|re started|"
    # Arabic: restart, resumption, repair, return to service. The English-only check let Arabic
    # addresses through unread (iteration 18, Saudi safety audit).
    r"استئناف|استأنف|[إا]عادة (ال)?تشغيل|[إا]صلاح|عودة (ال)?إنتاج|عاد إلى العمل|"
    r"عودة|[إا]عادة|استعاد|تستعيد|يستعيد|عاود|تعاود|يعاود|عادت|يعود|تعود|ترميم|مازال متوقف|ما زال متوقف|لا يزال متوقف|"
    # Kurdish (Sorani): resumption, repair, return to work.
    r"دەستپێکردنەوە|دەستیپێکردەوە|چاککردنەوە|چاککرایەوە|گەڕانەوە|گەڕایەوە|"
    # Persian (iteration 19): restart, resumption, back on the grid, repair, reconstruction, still
    # stopped. Either yeh is accepted, and the half-space in a compound may be a space or absent,
    # because agencies and their addresses write all three.
    r"راه[\u200c ]?انداز[یي] مجدد|از ?سرگ[یي]ر[یي]|از سر گرفته|بازگشت به مدار|به مدار بازگشت|"
    r"در مدار قرار گرفت|تعم[یي]ر|ترم[یي]م|بازساز[یي]|باز[یي]اب[یي]|همچنان متوقف|"
    # Russian, Ukrainian and Belarusian, as written, as `fold` writes them, and transliterated in a
    # slug (iteration 24, ML-05): restored, resumed, renewed, repair. Not the renewable-energy words
    # that share the stem ("відновлювана", "поновлювана", "возобновляемая", "vidnovliuvana"). The
    # Ukrainian past tense in every gender and number, "відновив", "відновила", "відновило",
    # "відновили", is how news says power came back, and the infinitive "відновити" too.
    r"в[иі]дновл(?!юван)|в[иі]днови[влт]|восстан[ао]вл|восстановил|возобнов(?!ля[ея]м)|"
    r"поновл(?!юван)|понови[влт]|"
    r"ремонт|адно[ўу]л|адна[ўу]л|аднав[иі]л|"
    r"vidnovl(?![iy]uvan)|vidnovy[lvt]|ponovl(?![iy]uvan)|ponovy[lvt]|vosstanovl|vozobnovl(?![iy]aem)|remont",
    re.I)


# A production decision, a sanction, planned maintenance and an unexplained fall in a statistic
# are not physical disruptions (iteration 19). These patterns catch the record that says only
# that; a record that also names a physical cause (a fire during maintenance) is left to review.
POLICY_NOT_EVENT = re.compile(
    r"\bOPEC\+?\b[^.]{0,80}\b(cut|cuts|quota|quotas|curb|curbs|reduction|agreement)\b|"
    r"\bvoluntary (output |production |supply )?(cut|cuts|reduction)\b|"
    r"\b(planned|scheduled|routine|annual|periodic) (maintenance|turnaround|overhaul|shutdown|outage)\b|"
    r"\bturnaround\b|\bsanction(s|ed)?\b|\bembargo\b", re.I)
UNEXPLAINED_DECLINE = re.compile(
    r"\b(output|production|exports?|throughput|generation|supply)\b[^.]{0,60}\b(fell|fall|declin\w*|dropp?\w*|lower|down)\b|"
    r"\b(fell|declin\w*|dropp?\w*)\b[^.]{0,60}\b(output|production|exports?|throughput|generation)\b", re.I)
PHYSICAL_CAUSE = re.compile(
    r"\b(fire|blaze|explosion|blast|leak|rupture|spill|strike|struck|attack\w*|drone|missile|rocket|sabotage|"
    r"storm|cyclone|hurricane|flood\w*|earthquake|heat ?wave|sandstorm|lightning|collapse\w*|trip(ped)?|"
    r"fault|failure|malfunction|blackout|outage|shortfall|shortage|accident|damage\w*|emergency)\b", re.I)
# Nuclear: national generation totals and the national mix only. Nothing about a site, a unit, the
# fuel cycle or enrichment, in any record or profile (iteration 19; the brief does not relax this).
NUCLEAR_DETAIL = re.compile(
    r"enrich\w*|centrifuge\w*|fuel cycle|uranium|\breactor\w*|nuclear (site|plant|facility|complex|station|"
    r"power (plant|station)|unit)s?\b|\b(barakah|natanz|fordow|arak|isfahan nuclear|bushehr nuclear)\b", re.I)
NUCLEAR_METRICS = ("nuclear_generation",)
# Shipping, straits and routes are outside this product altogether (iteration 19). A record or a
# citation address that carries the wording is not published in a system onboarded under this rule.
ROUTE_WORDING = re.compile(
    r"hormuz|\bstrait\b|\btankers?\b|choke ?point|shipping (lane|route)s?|\bbypass\w*|export route|"
    r"\bvessels?\b|\bais\b|\bhormoz\b|هرمز|تنگه|مضيق|ناقلة|ناقلات|نفتکش|ناقله|نفت ?كش|ناو", re.I)


# Size and importance wording, in the three languages the Gulf sources use. Our own text never
# carries it, and a publisher's headline that does is not shown (iteration 19).
LOADED_WORDING = re.compile(
    r"\b(largest|biggest|key|main|major|critical|vital|strategic|sole|only|hub|backbone|lifeline|heart of|"
    r"most important|world'?s (largest|biggest))\b|"
    r"أكبر|الأكبر|اكبر|الرئيسي|الرئيسية|الأهم|أهم|الحيوي|الحيوية|الاستراتيجي|الاستراتيجية|"
    r"بزرگ[\u200c ]?ترین|مهم[\u200c ]?ترین|اصلی[\u200c ]?ترین|راهبردی|حیاتی", re.I)


# How an attack was carried out. Never in our text, and for a record published without its place
# not in a citation's address either: the policy publishes that an attack happened, not its method.
METHOD_WORDING = re.compile(
    r"\b(drones?|uavs?|missiles?|rockets?|shahed|projectiles?|katyusha|ballistic|cruise|loitering|shelling|"
    r"bomb(ing|ed|s)?|intercept\w*|mortars?|ieds?|artillery|air ?strikes?)\b|"
    r"مسي[ّ]?رة|مسيرات|مسي[ّ]?رتين|صاروخ|صواريخ|درون|پهپاد|موشک|راکت|"
    # Russian, Ukrainian and Belarusian, as written and as `fold` writes them (і as и): the method
    # check was blind to the theatre countries' own languages (iteration 24, ML-05). Only words that
    # are a method wherever they stand; "удар" (strike) and "вибух" (explosion) are also a heat stroke
    # and a gas explosion, so they sit with the abstracted records' own list (ABSTRACTED_ADDRESS_METHOD).
    r"\b(?:ракет\w*|дрон\w*|бпла|безп[иі]лот\w*|беспилот\w*|шахед\w*|обстр[иіе]л\w*|абстрэл\w*|"
    r"артилер\w*|артиллер\w*|м[иі]номет\w*|бал[иі]стичн\w*|перехоп\w*|перехват\w*)|"
    # The same words as `fold` writes them (heh for teh marbuta, Arabic kaf and yeh), and more.
    r"مسيره|مسيرتين|موشك|راكت|قصف|قذيفه|هاون|كاتيوشا|عبوه ناسفه|بمباران|حمله هوايي", re.I)

# Letter variants that spell one word: Persian yeh and keheh, alef maqsura, teh marbuta, hamza seats.
# Since iteration 24 (ML-03) the same as the site search's fold (web/src/global/searchNormalize.ts):
# the zero-width non-joiner is removed, not made a space, so "هه‌ولێر" is one word, and the Kurdish
# and Urdu letter forms reach the Arabic letter a reader without that keyboard types. Cyrillic:
# Ukrainian and Belarusian і, є and ґ read as и, е and г, so "Мінськ" and "Минск" share a stem
# (ё, ї, й and ў already lose their marks to NFKD in `fold`).
_FOLD = str.maketrans({"ی": "ي", "ى": "ي", "ک": "ك", "ة": "ه", "ۀ": "ه", "ؤ": "و", "ئ": "ي",
                       "ٱ": "ا", "\u0640": "", "\u200c": "", "\u200d": "",
                       "ە": "ه", "ھ": "ه", "ہ": "ه", "ێ": "ي", "ۆ": "و", "ڕ": "ر", "ڵ": "ل",
                       "і": "и", "І": "и", "є": "е", "Є": "е", "ґ": "г", "Ґ": "г"})


def fold(text):
    """Text as the address checks compare it (iteration 20, geography red team): percent-escapes
    decoded until stable, camelCase split, diacritics and harakat removed, hamza seats and Persian
    letter forms folded, lower case. Applied to place names and addresses alike, so "Muḩarraq",
    "muharraq", "إربيل" and "اربيل" are one word."""
    s = text or ""
    for _ in range(3):
        u = unquote(s)
        if u == s:
            break
        s = u
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFKC", s).translate(_FOLD).lower()


def address_words(url):
    """A citation address as words: folded, separators opened up."""
    return re.sub(r"[-_/+.,=&?#:]", " ", fold(url))


def method_in_address(url):
    path = address_words(re.sub(r"^https?://[^/]+", "", url or ""))
    return bool(METHOD_WORDING.search(path))


# --- place names in any script (iteration 24, multilingual red team ML-01..ML-07) ----------------
#
# The impact layer's region checks read text against the names of a country's first-level units.
# They matched whole folded words only, so a name was missed in Cyrillic case forms ("у Харківській
# області"), with an attached Arabic preposition ("بالبصرة"), or in a script written without spaces
# ("广东省停电"). One matcher, here, for every caller: `place_phrases` turns names into the phrases
# to look for, and `places_in` finds them in a text.

# An Arabic word can carry the article and a one-letter preposition or conjunction in front:
# "بالبصرة" is "in Basra". A word is also read without them. The country import keeps the same rule
# in scripts/import_candidates.py (a test holds the two equal).
ARABIC_PREFIXES = ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ب", "ل", "ف")


def word_forms(w):
    out = {w}
    if not w.isascii():
        for pre in ARABIC_PREFIXES:
            if w.startswith(pre) and len(w) - len(pre) >= 3:
                out.add(w[len(pre):])
    return out


# Natural Earth's name fields that the gate seeds from (docs/GLOBAL_GEOGRAPHY.md §5.3). `name_alt`
# and `name_local` hold several names separated by "|".
NE_NAME_FIELDS = ("name", "name_en", "name_alt", "name_local", "name_ru", "name_uk", "name_be",
                  "name_ar", "name_fa", "name_zh", "name_zht")
# A country system's other names are curated (unit_aliases, gate_aliases); from Natural Earth it
# takes the native-script fields only. `name_alt` also carries what is not the unit's name: Iran's
# Bushehr lists "Persian Gulf", which would refuse every Iranian record that names the sea.
NE_NATIVE_FIELDS = ("name_local", "name_ru", "name_uk", "name_be", "name_ar", "name_fa", "name_zh", "name_zht")
# Natural Earth's admin-0 name fields: a country's own name in each language, never a unit's.
NE_COUNTRY_FIELDS = ("NAME", "NAME_LONG", "NAME_EN", "NAME_AR", "NAME_FA", "NAME_RU", "NAME_UK", "NAME_ZH", "NAME_ZHT")


def ne_names(props, fields=NE_NAME_FIELDS):
    """Every name one Natural Earth feature gives in `fields`."""
    out = []
    for k in fields:
        v = props.get(k)
        if isinstance(v, str):
            out += [x.strip() for x in v.split("|") if x.strip()]
    return out


def native_unit_names(system_id, admin1):
    """A country system's unit names in Natural Earth's native-script fields: the Persian name of an
    Iraqi governorate, the Arabic of a Saudi region, the Chinese of a province."""
    a3s = set(systems.system(system_id)["admin0_a3"]) - set(SAR_UNITS.get(system_id, {}))
    return sorted({n for f in admin1["features"] if f["properties"].get("adm0_a3") in a3s
                   for n in ne_names(f["properties"], NE_NATIVE_FIELDS)})


def country_names(a3s, admin0):
    """The countries' own names in every language Natural Earth gives: spared by the region check, so
    a unit called after its country ("محافظة العاصمة في الكويت") does not refuse every record that
    names the country."""
    return sorted({n for f in admin0["features"] if f["properties"].get("ADM0_A3") in set(a3s)
                   for n in ne_names(f["properties"], NE_COUNTRY_FIELDS)})


PLACE_ARTICLES = ("al", "ad", "an", "ar", "as", "ash", "at", "az", "el")
# Arabic-script words that are common words before they are names (iteration 24, ML-04 review): a
# compass point or "central" ("الشرقية", "الوسطى", "شمال"), "borders", "city", "capital", and
# "رياض" ("gardens", which is also Riyadh without its article). Once a kind word or an article is
# dropped, a unit name can be nothing but these, and then "أوروبا الشرقية" (Eastern Europe), "رياض
# الأطفال" (kindergartens) and "على الحدود الشمالية" (on the northern border) read as Saudi regions.
# A name made only of them is read with its kind word ("المنطقة الشرقية", "منطقة الحدود الشمالية").
_COMPASS = ("شرق", "غرب", "شمال", "جنوب", "وسط")
NOT_A_PLACE_ALONE = frozenset([fold(a + w) for a in ("", "ال") for w in (
    *_COMPASS, *(c + "ي" for c in _COMPASS), *(c + "ية" for c in _COMPASS), "وسطى",
    "مركزي", "مركزية", "حدود", "مدينة", "عاصمة")]
    # "الرياض" stays Riyadh; Persian "borders" ("مرزهای شمالی", Saudi Arabia's Northern Borders).
    + [fold(w) for w in ("رياض", "مرز", "مرزهای", "مرزها")])
# The compass adjectives that name a region by themselves (Saudi Arabia's and Oman's Sharqiyah, Oman's
# Wusta) still do so straight after "in", where nothing precedes them that they could describe; and
# Persian, which writes Riyadh without the article, names it after "in", "to" or "from" (the Arabic
# "في رياض الأطفال" is not read).
PLACE_AFTER_IN = {fold("ال" + w): ("في ", "ب") for w in (*(c + "ية" for c in _COMPASS), "وسطى")}
PLACE_AFTER_IN[fold("رياض")] = ("در ", "به ", "از ")
# Words that say what kind of unit a name is, not which one. Dropped from either end of a name, so
# "Харківська область" is also read as "Харківська" and "محافظة البصرة" as "البصرة". Not the English
# "region", "province", "governorate" or "city": "Capital Governorate" without its kind word is
# "capital", which is not a place.
UNIT_KIND_WORDS = frozenset(fold(w) for w in (
    "oblast", "voblasts", "voblasc", "krai", "kray", "okrug", "autonomous", "republic", "of",
    "область", "обл", "вобласць", "край", "республика", "республіка", "рэспубліка", "автономна",
    "автономная", "автономный", "округ", "провинция", "провінція", "город", "місто", "горад",
    "محافظة", "منطقة", "المنطقة", "استان", "منطقه", "ولاية", "إقليم", "أوبلاست", "إمارة", "جمهورية"))
# Administrative suffixes in Chinese and Japanese names, which are written without spaces: "广东省"
# is also "广东" (docs/GLOBAL_GEOGRAPHY.md §5.3).
CJK_SUFFIXES = ("特别行政区", "特別行政區", "自治共和国", "自治区", "自治區", "壮族", "壯族", "回族",
                "维吾尔", "維吾爾", "省", "市", "州", "县", "縣", "都", "府", "道")
# A transliterated Russian or Ukrainian region adjective before its kind word ("Homel'skaja
# voblasc'", "Belgorodskaya Oblast"): the place is the part before the ending.
_LATIN_ADJ = re.compile(r"s?k(?:aya|aja|aia|a|yy|yi|iy|ij|ii)$")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿]")
_APOSTROPHES = re.compile(r"['’ʼ`ʻ]")


def _name_words(text):
    return re.findall(r"[^\W\d_]+", fold(str(text)))


def _cores(words):
    """A name's words, and the same without its kind words at either end."""
    out = [words]
    w = list(words)
    while w and w[0] in UNIT_KIND_WORDS:
        w = w[1:]
    stripped = False
    while w and w[-1] in UNIT_KIND_WORDS:
        w, stripped = w[:-1], True
    if w and w != words:
        out.append(w)
        m = _LATIN_ADJ.search(w[-1]) if stripped and w[-1].isascii() else None
        if m and m.start() >= 4:
            out.append(w[:-1] + [w[-1][:m.start()]])
    return out


def _cjk_forms(p):
    out = {p}
    changed = True
    while changed:
        changed = False
        for q in list(out):
            for suf in CJK_SUFFIXES:
                if q.endswith(suf) and len(q) - len(suf) >= 2 and q[:-len(suf)] not in out:
                    out.add(q[:-len(suf)])
                    changed = True
    return out


def place_phrases(names, exclude=()):
    """Unit names as the folded phrases `places_in` looks for: as written, without an apostrophe
    ("Khar'kov" is also "Kharkov"), without their kind word, and without a leading article ("Al-Basrah"
    is also "Basrah", "البصرة" also "بصره", as a Persian source writes it). `exclude` holds the
    country's own names: a governorate that shares its country's name must not refuse every sentence
    that names the country."""
    skip = set()
    for x in exclude:
        for core in _cores(_name_words(x)):
            skip.add(" ".join(core))
    out = set()
    for n in names:
        raw = str(n)
        for form in {raw, _APOSTROPHES.sub("", raw), raw.replace("‌", " ")}:
            for core in _cores(_name_words(form)):
                seqs = [core]
                if core and core[0] in PLACE_ARTICLES:
                    seqs.append(core[1:])
                if core and not core[0].isascii() and core[0].startswith("ال") and len(core[0]) >= 5:
                    seqs.append([core[0][2:]] + core[1:])
                for seq in seqs:
                    p = " ".join(seq)
                    if all(x in NOT_A_PLACE_ALONE for x in seq):
                        # "الشرقية" is "eastern" and "رياض" is "gardens": a name made only of such
                        # words is read with its kind word ("المنطقة الشرقية"), and an adjective name
                        # also straight after "in" ("في الشرقية", "بالشرقية"), where it stands alone.
                        out |= {pre + p for pre in PLACE_AFTER_IN.get(p, ())}
                        continue
                    for q in (_cjk_forms(p) if _CJK.search(p) else {p}):
                        # Three letters for a Latin phrase (a shorter one is a common word), but a
                        # native-script unit name can be two ("قم", Qom; "广东"): below three it was
                        # never checked (iteration 24, SAFE-24-02).
                        if (len(q) >= 3 or (len(q) == 2 and not q.isascii())) and q not in skip:
                            out.add(q)
    return sorted(out)


# Cyrillic names are read by stem (ML-01): "Харківська" is the stem "харків" plus an adjective ending,
# and the text may say "у Харківській області", "Харкові" or "Харківщина". A word matches a stem when
# what follows it is a case ending, an adjective ending, or the Ukrainian region suffix "-щина"; never
# any longer rest, so "крим" does not match "кримінальний".
# Russian "-ская" and "-ьская", Ukrainian "-ська" and "-цька" (folded: й is и).
_CYR_ADJ = re.compile(r"(?:ь?сь?|ь)?к(?:ая|ии|ое|ои|а|е|и)$")
_CYR_NOUN_REST = re.compile(r"(?:а|я|у|ю|е|и|ы|о|ь|ом|ем|ои|еи|ам|ям|ах|ях|ами|ями|ою|ею|ов|ев|ье|ья|ью|ьи|ьем)?")
# Russian, Ukrainian and Belarusian adjective endings, folded (й is и): Belarusian adds "-ай",
# "-ага", "-аму" ("у Магілёўскай вобласці").
_ADJ_ENDINGS = r"(?:ая|ии|ое|ои|ого|ому|ом|им|ими|их|ыи|ых|ою|ую|аи|ага|аму|а|е|и|у|о|ы)?"
_CYR_ADJ_REST = re.compile(r"(?:(?:ь?сь?|ь)?к|щин)" + _ADJ_ENDINGS)
_CYR_ADJ_END = re.compile(_ADJ_ENDINGS)
_CYR_VOWELS = "аяоеиыуюэ"
# "по московскому времени", "за київським часом": a time zone, not a place.
_TIME_WORDS = frozenset(fold(w) for w in ("времени", "время", "часу", "часом", "часа", "час", "часам"))


@functools.lru_cache(maxsize=None)
def _cyrillic_stems(q):
    m = _CYR_ADJ.search(q) if len(q) >= 6 else None
    if m:
        s = q[:m.start()]
        # A stem too short to stand alone keeps its "-ск": "Омская" is "омск", the city Омск and its
        # case forms, not "ом" (which every Cyrillic stem rule below three letters drops).
        if len(s) < 3:
            s = q[:m.start() + m.group(0).index("к") + 1]
    elif len(q) >= 5 and q[-1] in "аяоеиыуюь":
        s = q[:-1]
    else:
        s = q
    out = {s}
    # Ukrainian і in a closed last syllable is о or е in every other form: Харків, Харкова, Харкові;
    # Київ, Києва; Тернопіль, Тернополя. Read only for those endings: "Крим" is not "крем".
    if len(s) >= 4 and s[-2:] in ("ив", "ил"):
        out |= {s[:-2] + v + s[-1] for v in "ое"}
    # Belarusian ў after a vowel is в in every other form: Магілёў, у Магілёве, Магілёва (`fold` writes
    # ў as у). Read only after a vowel, where Russian and Ukrainian names do not end in у.
    t = s if m else q
    if len(t) >= 5 and t[-1] == "у" and t[-2] in _CYR_VOWELS:
        out.add(t[:-1] + "в")
    return tuple(sorted(x for x in out if len(x) >= 3))


def _stem_match(q, w):
    for s in _cyrillic_stems(q):
        if w.startswith(s):
            rest = w[len(s):]
            if _CYR_ADJ_REST.fullmatch(rest):
                return True
            # A stem that already ends in its "-ск" (Омск, Томск, Иркутск) takes the adjective's
            # endings straight on: "омского", "омскую".
            if s[-1] == "к" and len(s) >= 4 and _CYR_ADJ_END.fullmatch(rest):
                return True
            # A stem of three letters takes only an adjective ending: "сум" (Sumy) is not "сума".
            if len(s) >= 4 and (_CYR_NOUN_REST.fullmatch(rest)
                                or (rest[:1] == s[-1] and _CYR_NOUN_REST.fullmatch(rest[1:]))):
                return True
    return False


def _word_match(q, w):
    return q == w or q in word_forms(w) or bool(_CYRILLIC.search(q) and _CYRILLIC.search(w) and _stem_match(q, w))


def places_in(text, phrases):
    """The phrases of `phrases` (from `place_phrases`) that `text` names, sorted. A word is read as
    written and without an attached Arabic prefix; a Cyrillic name by its stem; a Chinese or Japanese
    name anywhere inside a run of text, since those scripts put no space between words."""
    words = _name_words(text)
    if not words:
        return []
    at = {}
    for i, w in enumerate(words):
        for f in word_forms(w):
            at.setdefault(f, []).append(i)
    cyrillic = [i for i, w in enumerate(words) if _CYRILLIC.search(w)]
    cjk = [w for w in words if _CJK.search(w)]
    found = []
    for p in phrases:
        if _CJK.search(p):
            if any(p.replace(" ", "") in w for w in cjk):
                found.append(p)
            continue
        q = p.split(" ")
        starts = list(at.get(q[0], ()))
        if cyrillic and _CYRILLIC.search(q[0]):
            starts += [i for i in cyrillic if _stem_match(q[0], words[i])
                       and not (i + 1 < len(words) and words[i + 1] in _TIME_WORDS and words[i] != q[0])]
        if any(i + len(q) <= len(words) and all(_word_match(x, words[i + j]) for j, x in enumerate(q) if j)
               for i in starts):
            found.append(p)
    return sorted(found)


# An encyclopedia is a discovery aid (evidence_confidence.is_discovery_aid): it may point a reviewer
# to a source but is never the source of a published figure or claim. Three records still said
# "(Wikipedia)" beside a figure after the Wikipedia-only records were held (iteration 23, AN-05).
ENCYCLOPEDIA_WORDS = re.compile(r"\b(wikipedia|encyclop(a)?edia)\b", re.I)


def encyclopedia_attribution_problems(events):
    """Any record whose own text names an encyclopedia as where something was reported."""
    return [f"{e['event_id']}: {field} names an encyclopedia as a source ({m.group(0)!r}); cite the primary source "
            "or drop the claim"
            for e in events for field in ("summary", "effect", "threshold_basis")
            for m in [ENCYCLOPEDIA_WORDS.search(str(e.get(field) or ""))] if m]


def route_problems(events):
    out = []
    for e in events:
        text = " ".join(str(e.get(k) or "") for k in ("summary", "effect", "threshold_basis", "hazard_name"))
        text += " " + str((e.get("capacity_affected") or {}).get("source_says") or "")
        if ROUTE_WORDING.search(text):
            out.append(f"{e['event_id']}: shipping, strait or route wording in the record")
        for s in e.get("sources", []):
            words = address_words(s.get("url") or "")
            if ROUTE_WORDING.search(words + " " + str(s.get("title_original") or "") + " " + str(s.get("title_en") or "")):
                out.append(f"{e['event_id']}: a citation's address or title carries shipping or route wording")
    return out


def not_a_physical_event(e):
    """Why this record describes no physical disruption, or None. Text rules for the record whose
    cause nobody identified; a named physical cause always wins."""
    text = " ".join(str(e.get(k) or "") for k in ("summary", "effect", "threshold_basis"))
    if e.get("cause") not in ("unknown", "technical") or PHYSICAL_CAUSE.search(text):
        return None
    if POLICY_NOT_EVENT.search(text):
        return "a production decision, sanction or planned maintenance is not a physical disruption"
    if e.get("cause") == "unknown" and UNEXPLAINED_DECLINE.search(text):
        return "a decline with no stated physical cause is context, never an incident"
    return None


def nuclear_problems(profile, events):
    """Anything nuclear beyond a national generation total or a share of the national mix."""
    out = []
    for m in (profile or {}).get("metrics", []):
        name = str(m.get("metric") or "")
        if "nuclear" in name.lower() and name not in NUCLEAR_METRICS:
            out.append(f"profile row {name}: only a national nuclear generation total is allowed")
        for k in ("metric", "basis", "note", "unit"):
            if NUCLEAR_DETAIL.search(str(m.get(k) or "")):
                out.append(f"profile row {name}: nuclear site, unit or fuel-cycle detail in {k}")
    for s in (profile or {}).get("significance", []) or []:
        if NUCLEAR_DETAIL.search(s):
            out.append("profile significance: nuclear site, unit or fuel-cycle detail")
    for e in events:
        text = " ".join(str(e.get(k) or "") for k in ("summary", "effect", "threshold_basis", "facility_name", "hazard_name"))
        if NUCLEAR_DETAIL.search(text):
            out.append(f"{e['event_id']}: a record at or about a nuclear site is not published")
    return out


def status_wording(text):
    """The match in `text`, reading an address's slug as words and decoding percent-escapes, so
    "back-online" and an encoded Arabic path are read like the prose they are."""
    return STATUS_WORDING.search(unquote(text or "").replace("-", " ").replace("_", " "))


# Exact UI wording (GLOBAL_METHODOLOGY §6.4), carried in the payload so every surface says the
# same thing and a test can hold it.
COMPARABILITY_STATEMENT = (
    "Each country is measured on its own terms. Event counts reflect what is publicly reported "
    "under that country's reporting rules, not how often disruption happens. A country with "
    "fewer recorded events is not shown to be safer, more resilient or less disrupted. Figures "
    "are not comparable across countries and are never ranked."
)


# Roles whose author is the body that ran, regulated or measured the system, as against a
# publisher reporting on it. Used only to describe a country's citations (iteration 17, source
# health); it never decides whether an event is included. Read from the evidence-confidence method's
# "direct" tier, so the source-health figure and the confidence component call the same roles
# first-party (iteration 23, F3: this list once kept "dataset" and lacked "cert", "law_enforcement"
# and "court_record").
FIRST_PARTY_ROLES = tuple(role for role, tier in evidence_confidence.METHOD["role_tier"].items() if tier == "direct")


def _first_party(source):
    # Wikipedia is curated as a "dataset" in some records, but it is an aggregator of other
    # publishers, not the body that ran or measured the system (analytics red team).
    return (source["source_role"] in FIRST_PARTY_ROLES
            and "wikipedia" not in (source.get("publisher") or "").lower()
            and "wikipedia.org" not in (source.get("url") or "").lower())


# Wire services a republisher names in its publisher field: the wire is the origin, not the outlet.
WIRE_ORIGINS = (("reuters", "Reuters"), ("bloomberg", "Bloomberg"), ("associated press", "Associated Press"),
                ("canadian press", "The Canadian Press"), ("xinhua", "Xinhua"), ("pti", "PTI"), ("ians", "IANS"),
                ("afp", "AFP"), ("spa", "Saudi Press Agency"), ("kuna", "KUNA"), ("wam", "WAM"), ("qna", "QNA"),
                ("irna", "IRNA"), ("wire copy", "an unnamed wire"))
# A wire's short name is also the start of other names: "IANS Research" is an advisory firm, not the
# Indian wire, and "spa" is an ordinary word (iteration 23, ECI-14). A key of this many letters or
# fewer counts only where it ends the name: nothing follows it but a word that says the copy is the
# wire's ("AFP via Dawn", "AP copy", "with AFP and Reuters"). In a publisher field it must also be
# written in capitals, as every agency's short name is cited.
WIRE_SHORT_NAME = 5
WIRE_FOLLOWERS = ("via", "and", "with", "copy", "contributed", "published", "news", "wire")


def wire_key_in(key, text, exact_case=True):
    """Whether the wire key `key` (lower case, as in WIRE_ORIGINS) names its wire in `text`.

    A long name or a name of several words matches as whole words anywhere. A short name matches
    only where no other word continues it, and, with `exact_case`, only in capitals. An explicit
    origin a lane typed (`exact_case=False`) is meant to name an origin, so its case is not read."""
    words = re.sub(r"[^A-Za-z]+", " ", str(text or "")).split()
    lower = [w.lower() for w in words]
    parts = key.split()
    if len(parts) > 1 or len(key) > WIRE_SHORT_NAME:
        return any(lower[i:i + len(parts)] == parts for i in range(len(lower) - len(parts) + 1))
    for i, w in enumerate(lower):
        if w != key or (exact_case and words[i] != key.upper()):
            continue
        if i + 1 == len(lower) or lower[i + 1] in WIRE_FOLLOWERS:
            return True
    return False
# Discovery aids, never an origin: an encyclopedia and a content aggregator restate others' reporting.
DISCOVERY_ONLY_DOMAINS = ("wikipedia.org", "indexbox.io")
_SECOND_LEVEL = {"co", "com", "gov", "org", "net", "ac", "edu", "nic"}


def registered_domain(url):
    host = (url or "").split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
    labels = [x for x in host.split(".") if x and x != "www"]
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def source_origin(source):
    """The originating statement a citation carries, as far as the record shows it: a wire service
    the publisher field names, else the registered domain the citation sits on (three releases of
    one utility are one origin). None for a discovery aid. Republication the record does not name
    stays invisible, so a count built on this can overstate independence: two outlets relaying one
    statement count twice unless a reviewer has marked the relay."""
    domain = registered_domain(source.get("url"))
    if domain in DISCOVERY_ONLY_DOMAINS or "wikipedia" in (source.get("publisher") or "").lower():
        return None
    for key, name in WIRE_ORIGINS:
        if wire_key_in(key, source.get("publisher")):
            return "wire:" + name
    return domain or (source.get("publisher") or "").lower()


def event_origins(event):
    return {o for o in (source_origin(s) for s in event["sources"]) if o}


def source_health(events):
    """Describe the citations behind a country's published events, inside that country only.

    Counts, not judgements: how many citations, from how many publishers, in which roles and
    languages, how many carry their own date, and whether the research lane recorded opening
    them. "Not recorded" is kept apart from "not opened": most lanes before iteration 16 never
    said. Nothing here is comparable across countries, and no count enters a number.
    """
    cites = [s for e in events for s in e["sources"]]
    roles, langs = {}, {}
    for s in cites:
        roles[s["source_role"]] = roles.get(s["source_role"], 0) + 1
        langs[s["language"]] = langs.get(s["language"], 0) + 1
    return {
        "events": len(events),
        "citations": len(cites),
        "publishers": len({s["publisher"] for s in cites}),
        "by_role": dict(sorted(roles.items())),
        "by_language": dict(sorted(langs.items())),
        "opened": {"opened": sum(1 for s in cites if s.get("opened") is True),
                   "not_opened": sum(1 for s in cites if s.get("opened") is False),
                   "not_recorded": sum(1 for s in cites if s.get("opened") is None)},
        "dated": sum(1 for s in cites if s.get("date")),
        "single_source_events": sum(1 for e in events if len(e["sources"]) == 1),
        # Corroboration is counted in originating statements, not URLs (iteration 20, energy-analyst
        # red team): two situation reports from one agency, or a wire story and its republication,
        # are one origin; Wikipedia and content aggregators are discovery aids and count for none.
        "single_origin_events": sum(1 for e in events if len(event_origins(e)) == 1),
        "discovery_only_events": sum(1 for e in events if not event_origins(e)),
        # Iteration 23 (F3): this sentence said the count "can undercount independence but not
        # overstate it", the opposite of what an unseen relay does. Two outlets carrying one
        # statement count twice here unless the record names the wire.
        "origin_rule": ("An origin is a wire service the citation names, else the website it sits on. "
                        "Wikipedia and content aggregators are discovery aids and count as no origin. "
                        "Republication a record does not name cannot be seen, so this count can overstate "
                        "independence: two outlets relaying one statement count as two. The evidence-"
                        "confidence count on each record also joins sources by publisher name, organisation "
                        "and filed form, so it can be lower than this one."),
        "events_with_first_party_source": sum(
            1 for e in events if any(_first_party(s) for s in e["sources"])),
        "first_party_roles": list(FIRST_PARTY_ROLES),
        "first_party_excludes": "Wikipedia, whatever role a record gives it",
        "note": ("Describes the citations of the published events in this country. Not opened and "
                 "not recorded are different: a researcher who did not record whether a "
                 "source was opened is not evidence that it was not. Nothing here is comparable across "
                 "countries and nothing here enters a number."),
    }


# Normalised source roles for reporting-environment transparency (iteration 18). A role a lane
# wrote maps to one family; an unmapped role stays visible as "other" rather than being guessed.
SOURCE_FAMILY_OF_ROLE = {"government": "government_news", "official": "government_news", "regulator": "regulator",
                         "operator": "company_operator", "dataset": "structured_dataset",
                         "industry": "specialist_media",
                         # An encyclopedia or content aggregator restates others: a discovery aid,
                         # not specialist reporting (iteration 24, SR-08 review).
                         "aggregator": "discovery_aid",
                         "statistics": "national_statistics", "system_operator": "system_operator"}
SOURCE_FAMILY_LABEL = {"national_statistics": "National statistics", "regulator": "Regulator",
                       "system_operator": "System operator", "company_operator": "Company or operator",
                       "government_news": "Government or government news", "structured_dataset": "Structured dataset",
                       "international_media": "International media", "national_media": "National media",
                       "specialist_media": "Specialist media",
                       "discovery_aid": "Encyclopedia or aggregator (a way to find sources, not one)", "other": "Other"}
INTERNATIONAL_PUBLISHERS = ("reuters", "bloomberg", "associated press", "ap news", "afp", "bbc", "financial times",
                            "al jazeera", "wall street journal", "new york times", "guardian", "cnn")


def _source_family(s):
    role = s.get("source_role")
    if role == "media":
        pub = (s.get("publisher") or "").lower()
        return "international_media" if any(p in pub for p in INTERNATIONAL_PUBLISHERS) else "national_media"
    return SOURCE_FAMILY_OF_ROLE.get(role, "other")


def source_families(doc, events):
    """Which families of source appear behind this country's events. A set, not a score."""
    present = sorted({_source_family(s) for e in events for s in e["sources"]})
    return {"present": present, "labels": {k: SOURCE_FAMILY_LABEL[k] for k in present},
            "note": "Which kinds of source the published events cite. Shows the reporting environment; it is not a quality score."}


def citation_quality(system_id, events):
    """How the citations behind one country's events stand. Inside a country only: never summed,
    never set beside another's, and deliberately not reduced to one number. A dated publication
    is the date the record's researcher or the page itself states; it is never inferred from an
    address or a retrieval date."""
    cites = [s for e in events for s in e["sources"]]
    languages, precision = {}, {}
    for s in cites:
        lang = s.get("language") or "not recorded"
        languages[lang] = languages.get(lang, 0) + 1
    for e in events:
        precision[e["date_precision"]] = precision.get(e["date_precision"], 0) + 1
    health = read_json(LINK_HEALTH) if LINK_HEALTH.exists() else {}
    return {
        "citations": len(cites),
        "with_publication_date": sum(1 for s in cites if s.get("date")),
        "languages": dict(sorted(languages.items())),
        "event_date_precision": dict(sorted(precision.items())),
        "link_check": (health.get("by_system") or {}).get(system_id),
        "link_check_date": health.get("checked") if system_id in (health.get("by_system") or {}) else None,
        "link_check_note": (health.get("note") if system_id in (health.get("by_system") or {})
                            else "The citations of this system have not been link-checked."),
    }


def recovery_coverage(events):
    """Four separate answers, and the withheld state apart from them (iteration 18). No modelled
    fallback exists: an event with no report says so, and never ages out as recovered."""
    out = {"observed": 0, "estimate": 0, "other_statement": 0, "researched_no_public_evidence": 0,
           "not_researched": 0, "withheld_active_campaign": 0}
    by_class = {}
    for e in events:
        r = e["recovery"]
        if r["research_status"] == WITHHELD:
            k = "withheld_active_campaign"
        elif r["research_status"] == "NOT_YET_RESEARCHED":
            k = "not_researched"
        elif r["research_status"] == "RESEARCHED_NO_PUBLIC_EVIDENCE":
            k = "researched_no_public_evidence"
        elif r["kind"] in OBSERVED_RECOVERY_KINDS:
            k = "observed"
        elif r["kind"] == "estimate":
            k = "estimate"
        else:
            k = "other_statement"
        out[k] += 1
        if k == "not_researched":
            by_class[e["asset_class"]] = by_class.get(e["asset_class"], 0) + 1
    # Aggregated research priorities only: named facilities never appear in a queue on the site.
    out["unresearched_by_class"] = dict(sorted(by_class.items()))
    out["policy"] = ("Observed recovery, or a sourced estimate labelled as an estimate. Nothing is modelled, and an "
                     "event never ages out as recovered.")
    return out


def load_admin1():
    fetch(ADMIN1_URL, "ne_10m_admin_1.geojson", max_age_hours=24 * 30)
    return read_json(RAW / "ne_10m_admin_1.geojson")


def load_admin0():
    fetch(ADMIN0_URL, "ne_50m_admin_0.geojson", max_age_hours=24 * 30)
    return read_json(RAW / "ne_50m_admin_0.geojson")


def _code(props):
    c = props.get("iso_3166_2") or ""
    fixed = NAME_CODE_FIXES.get((props.get("adm0_a3"), props.get("name")))
    return fixed or ISO_CODE_FIXES.get(c, c)


def units(system_id, admin1, admin0):
    """[(code, name, geometry)] for a country system's first-level units.

    Membership is by the unit's admin-0 code in Natural Earth's DEFAULT edition, which draws the
    line of actual control. Its country-viewpoint editions each move several borders and no two
    agree, so none of them is used (GLOBAL_GEOGRAPHY.md).
    """
    a3s = set(systems.system(system_id)["admin0_a3"])
    sars = SAR_UNITS.get(system_id, {})
    out = []
    for f in admin1["features"]:
        p = f["properties"]
        if p.get("adm0_a3") in a3s and p.get("adm0_a3") not in sars:
            out.append((_code(p), p.get("name") or _code(p), f["geometry"]))
    for f in admin0["features"]:
        a3 = f["properties"].get("ADM0_A3")
        if a3 in sars:
            code, name = sars[a3]
            out.append((code, name, f["geometry"]))
    for a3, n in NAME_CODE_COMPLETE.items():
        if a3 in a3s:
            mapped = {c for (a, _), c in NAME_CODE_FIXES.items() if a == a3}
            got = [u[0] for u in out]
            if sorted(got) != sorted(mapped) or len(got) != n:
                raise ValueError(f"system {system_id}: units {sorted(set(got) ^ mapped)} are not covered "
                                 "by the name-to-code table; a renamed or new unit must be added to it")
    return sorted(out, key=lambda u: u[0])


def shown_units(doc, us):
    """`us` with each unit under the name this system shows for it. Natural Earth's file carries a
    former name for one governorate and unusual spellings for several; the code never changes."""
    names = (doc.get("geography") or {}).get("display_names") or {}
    stray = sorted(set(names) - {u[0] for u in us})
    if stray:
        raise ValueError(f"display_names for units that do not exist: {stray}")
    return [(code, names.get(code, name), g) for code, name, g in us]


def unit_name_rows(doc, us):
    """[(code, name)] for every name a unit goes by: Natural Earth's, the one shown, and listed
    spelling variants. The import gate reads citation addresses against all of them: "Dubay" and
    "Al-Basrah" alone would let an address that says Dubai or Basra through."""
    geo_doc = doc.get("geography") or {}
    rows = [(code, name) for code, name, _ in us]
    rows += [(code, name) for code, name in (geo_doc.get("display_names") or {}).items()]
    rows += [(code, alias) for code, aliases in (geo_doc.get("unit_aliases") or {}).items() for alias in aliases]
    # Places inside a unit that are not the unit or its capital (towns, ports, energy sites): the gate
    # reads them, the served file never carries them (served_geography).
    rows += [(code, alias) for code, aliases in (geo_doc.get("gate_aliases") or {}).items() for alias in aliases]
    return rows


def system_place_phrases(system_id, doc, admin1, admin0):
    """Every name a country system's first-level units go by, as `places_in` phrases: the rows the
    country import reads (`unit_name_rows`), Natural Earth's native-script names of the same units
    (iteration 24, ML-03: the Persian name of an Iraqi governorate, the Arabic of a Saudi region) and
    the system's region words. The country's own names, in every language, are spared."""
    rows = unit_name_rows(doc, units(system_id, admin1, admin0))
    words = [name for _, name in rows] + native_unit_names(system_id, admin1)
    words += ((doc.get("geography") or {}).get("precision_policy") or {}).get("region_words") or []
    s = systems.system(system_id)
    own = (s["name"],) + tuple(s.get("aliases") or ()) + tuple(country_names(s["admin0_a3"], admin0))
    return place_phrases(words, exclude=own)


# Curated geography keys the import gate reads and no served file carries (release closure round 3, NS-2).
GATE_ONLY_GEOGRAPHY = ("gate_aliases", "gate_aliases_note")


def served_geography(geo_doc, system_id):
    """The curated geography block as served: without the gate-only names.

    Research broadly, publish narrowly. A campaign-restricted system's served aliases fed the site
    search, which turned an export terminal's or a refinery site's name into its first-level region
    (round-2 finding S-4). The gate still needs those names to read citation addresses, so they live
    in `gate_aliases`, which is stripped here; the build refuses a served alias that is also listed
    as gate-only, so a name cannot sit in both lists and leak through the served one."""
    gate = {fold(a) for aliases in (geo_doc.get("gate_aliases") or {}).values() for a in aliases}
    both = sorted(a for aliases in (geo_doc.get("unit_aliases") or {}).values() for a in aliases if fold(a) in gate)
    if both:
        raise ValueError(f"{system_id}: served unit_aliases also listed as gate-only: {both}")
    return {k: v for k, v in geo_doc.items() if k not in GATE_ONLY_GEOGRAPHY}


def _bounds(geoms):
    """[w, s, e, n] over several geometries, kept on one side of the antimeridian.

    The Aleutians cross 180°, so a plain min/max gives the US a bounding box spanning the whole
    globe and the map would open zoomed out to the planet. When the span exceeds 180° the
    eastern-hemisphere longitudes are shifted by -360 so the box is contiguous.
    """
    lons, lats = [], []
    for g in geoms:
        for poly in geo._polygons(g):
            for x, y in poly[0]:
                lons.append(x)
                lats.append(y)
    if max(lons) - min(lons) > 180:
        lons = [x - 360 if x > 0 else x for x in lons]
    return [round(min(lons), 2), round(min(lats), 2), round(max(lons), 2), round(max(lats), 2)]


def _region_status(code, rulings):
    for r in rulings:
        if r["code"] == code:
            return r["status"], r["note"]
    return "normal", None


# Who the "independent" reviewers were (REVIEW_GOVERNANCE.md §4). Said wherever the served review
# says independent, because a reader takes "three independent reviewers" to mean three people
# (iteration 23, F4/C12). The curated text keeps its wording; the build adds this sentence.
REVIEWER_DISCLOSURE = ("Every reviewer was a separate session of the same AI model as the researcher, given the "
                       "record but not the researcher's reasoning: independent in context, not in model.")


def _disclosed_review(review):
    """The review block as served: a review that claims independence says who the reviewers were."""
    if not isinstance(review, dict) or review.get("review_status") not in ("blind_reviewed", "dual_reviewed"):
        return review
    process = str(review.get("process") or "").strip()
    if REVIEWER_DISCLOSURE in process:
        return review
    return {**review, "process": f"{process} {REVIEWER_DISCLOSURE}".strip()}


def _opened_within_sources(review, n_sources):
    """A served reviewer-opened count never exceeds the published sources: a higher figure says a
    further source exists and is not shown (iteration 24 red team, PV-08). The import now caps it
    on every path; records imported before that carry the higher count, so the build caps what it
    serves too. Only the served copy changes; the curated record is left as the reviewer reported."""
    if not isinstance(review, dict):
        return review
    opened = review.get("sources_opened_by_reviewer")
    if isinstance(opened, int) and not isinstance(opened, bool) and opened > n_sources:
        return {**review, "sources_opened_by_reviewer": n_sources}
    return review


def _event(raw, unit_names):
    ev = {k: raw.get(k) for k in EVENT_FIELDS}
    ev["review"] = _opened_within_sources(_disclosed_review(ev["review"]), len(raw.get("sources") or []))
    ev.update({k: raw[k] for k in OPTIONAL_EVENT_FIELDS if raw.get(k)})
    ev["sources"] = [{**{k: s.get(k) for k in SOURCE_FIELDS},
                      **{k: s[k] for k in OPTIONAL_SOURCE_FIELDS if s.get(k)}} for s in raw["sources"]]
    ev["recovery"] = {k: (raw.get("recovery") or {}).get(k) for k in RECOVERY_FIELDS}
    ev["region_name"] = unit_names.get(ev["region_code"]) if ev["region_code"] else None
    return ev


# DUAL REVIEW (iteration 16, docs/REVIEW_GOVERNANCE.md). One researcher may find a record; a
# record reaches the canonical public corpus only after a second, independent reviewer has opened
# the evidence. Records published before the rule existed are grandfathered BY ID in a frozen list
# that can only shrink; a new record cannot be added to it, so "legacy" is not a way round review.
REVIEW_STATUSES = ("blind_reviewed", "dual_reviewed", "legacy_single_review")
# Iteration 17: three blind roles, every one of which must have accepted (REVIEW_GOVERNANCE §7).
BLIND_ROLES = ("evidence", "safety", "taxonomy")
BLIND_PASS = ("accept", "accept_with_correction")
REVIEW_DISPOSITIONS = ("confirmed", "corrected")
GRANDFATHERED = SYSTEMS_CURATED / "review_grandfathered.json"
CAMPAIGNS = SYSTEMS_CURATED / "conflict_campaigns.json"


def load_grandfathered():
    return set(read_json(GRANDFATHERED)["event_ids"])


def review_problems(e, grandfathered):
    """Why this record's review block cannot be published, or [] if it can."""
    eid, r = e["event_id"], e.get("review") or {}
    status = r.get("review_status")
    if status not in REVIEW_STATUSES:
        return [f"{eid}: review status {status!r} is not one of {REVIEW_STATUSES}"]
    out = []
    if not r.get("primary_review_complete"):
        out.append(f"{eid}: primary review not complete")
    if r.get("source_count") != len(e["sources"]):
        out.append(f"{eid}: review source_count {r.get('source_count')!r} != {len(e['sources'])} sources")
    if status == "legacy_single_review":
        if eid not in grandfathered:
            out.append(f"{eid}: single-reviewed, and not a grandfathered pre-iteration-16 record")
        if r.get("independent_review_complete") or r.get("reviewer_count") != 1:
            out.append(f"{eid}: a legacy record claims an independent review it did not have")
    else:
        if not r.get("independent_review_complete"):
            out.append(f"{eid}: no independent review")
        if (r.get("reviewer_count") or 0) < (4 if status == "blind_reviewed" else 2):
            out.append(f"{eid}: {status} needs {'a researcher and three blind reviewers' if status == 'blind_reviewed' else 'two reviewers'}")
        if status == "blind_reviewed":
            roles = r.get("roles") or {}
            failed = [k for k in BLIND_ROLES if roles.get(k) not in BLIND_PASS]
            if failed:
                out.append(f"{eid}: blind review role(s) {failed} did not accept")
        if (r.get("sources_opened_by_reviewer") or 0) < 1:
            out.append(f"{eid}: the independent reviewer opened no source")
        if r.get("disposition") not in REVIEW_DISPOSITIONS:
            out.append(f"{eid}: review disposition {r.get('disposition')!r} is not one of {REVIEW_DISPOSITIONS}")
    return out


LINK_HEALTH = SYSTEMS_CURATED / "source_link_health.json"
LINK_STATES = ("reachable", "redirected", "blocked", "dead", "error")


def attach_link_states(events, states):
    """Each citation's state at the last automated link check, where one was recorded (iteration
    21), so a record can say which of its pages still load. Display only: a failed link says
    nothing about the record, never decides inclusion and never enters a count. A citation never
    checked carries no field, which the page reads as "not link-checked", never as reachable."""
    for e in events:
        for s in e["sources"]:
            if states.get(s["url"]) in LINK_STATES:
                s["link_check"] = states[s["url"]]


def effect_specificity(event):
    """`quantified` when the record carries a figure for what was affected, else `described`.

    A facility's size is not a figure for the effect: a refinery's nameplate is not the amount lost
    when it burned (the rule CAPACITY_MEASURES already states), so `facility_size` stays
    `described`. A disputed figure carries no value and stays `described` too. Never `vague`: a
    country record is admitted only with a reported effect."""
    cap = event.get("capacity_affected") or {}
    has_figure = any(cap.get(k) is not None for k in ("value", "value_min", "value_max"))
    return "quantified" if has_figure and cap.get("measure") != "facility_size" else "described"


def attach_evidence_confidence(events):
    """Evidence Confidence v2 on each published record (iteration 22, GLOBAL_IMPACT_METHODOLOGY §8).

    Computed from the SERVED record and nothing else: its published citations, its dates,
    whether it carries a figure, and its published review block (whether a reviewer opened its
    sources). It is therefore a restatement of what the record already shows, which is why a
    campaign-covered record may carry it: it can say nothing its public fields do not (a test
    recomputes it from events.json alone). Display only: it decides no inclusion, enters no count
    the page compares, and never reaches the theatre's index.

    A country record's reviewers did not check which citations relay which, so its origin count is
    a count of publishers and no country record is High. A record cited only through an
    encyclopedia carries `category: null` and the reason: not assessed, never Preliminary."""
    for e in events:
        e["evidence_confidence"] = evidence_confidence.assess(
            e["sources"], e["date"], e.get("date_end"), effect_specificity(e), review=e.get("review"))


def evidence_confidence_summary(events):
    """How this country's published records fall across the evidence categories. Inside the
    country only, like source_health: it describes the citations found here, it is not comparable
    across countries, and the manifest carries none of it."""
    by = {c: 0 for c in evidence_confidence.CATEGORIES}
    not_assessed = 0
    for e in events:
        category = e["evidence_confidence"]["category"]
        if category is None:
            not_assessed += 1
        else:
            by[category] += 1
    return {
        "by_category": by,
        # Apart from the categories: a record with only a discovery aid attached has not been
        # assessed, which is a fact about the research, not about the evidence.
        "not_assessed": not_assessed,
        "not_assessed_reason": evidence_confidence.METHOD["not_assessed"]["discovery_aid_only"],
        "method_version": evidence_confidence.METHOD["version"],
        "status": evidence_confidence.calibration_status(),
        "statement": evidence_confidence.METHOD["statement"],
        "note": ("Counts this country's published records by what their cited sources support. It "
                 "reflects how and when this country was researched and how it is reported, as well "
                 "as what happened, and is not comparable across countries. Nothing here enters a number."),
    }


def link_health_problems(health, all_events):
    """The committed link-health file may speak only of citations the build publishes.

    Safety red team, iteration 21. The check script reads the curated records when it runs and the
    file is committed as it was then. A record withdrawn or held afterwards (under the campaign
    rule, "which and how many are not shown") would leave its citation's address in `link_states`,
    `page_stated_dates` or `final_addresses`, and one more citation in its country's count: a
    reader setting the file beside the served records could name the record the panel hides, and
    for an older system the address names the facility. `all_events` is {sid: (name, events, _)}."""
    published, per_system = set(), {}
    for sid, (_, events, _eps) in all_events.items():
        urls = set()
        for e in events:
            urls |= {s["url"] for s in e.get("sources") or [] if s.get("url")}
            if (e.get("recovery") or {}).get("url"):
                urls.add(e["recovery"]["url"])
        per_system[sid] = urls
        published |= urls
    out = []
    for key in ("link_states", "page_stated_dates"):
        for url in sorted(set(health.get(key) or {}) - published):
            out.append(f"source_link_health {key}: {url} is not a citation of any published record")
    # A record may cite either end of a redirect: the import judges an opaque address by where it lands.
    for short, final in sorted((health.get("final_addresses") or {}).items()):
        if short not in published and final not in published:
            out.append(f"source_link_health final_addresses: {short} is a redirect no published record cites at either end")
    for url, state in (health.get("link_states") or {}).items():
        if state not in LINK_STATES:
            out.append(f"source_link_health link_states: {url} has state {state!r}, not a bare state")
    for sid, counts in (health.get("by_system") or {}).items():
        if sid not in per_system:
            out.append(f"source_link_health by_system: {sid} is not a country system")
        elif sum(counts.values()) > len(per_system[sid]):
            out.append(f"source_link_health by_system: {sid} counts {sum(counts.values())} checked citations "
                       f"but publishes {len(per_system[sid])}: a withdrawn or held record's citation is counted")
    return out


def load_campaigns():
    return read_json(CAMPAIGNS)


def campaign_of(e, system_id, campaigns):
    """The ACTIVE campaign whose publication rule covers this record, or None.

    A record is covered by cause and date, or by name in `member_rule.also_covers`: a record at a
    struck site whose own cause is not kinetic still reports that site's status (iteration 16,
    safety red team: the Juaymah LPG halt traced a struck facility's outage for seven months)."""
    for c in campaigns.get("campaigns", []):
        rule = c.get("member_rule") or {}
        # `policy_applied` is the switch, not `status`: an uncertain or recently ended campaign
        # still withholds, and `campaign_problems` refuses to let the switch be turned off early.
        if c["system_id"] != system_id or not c.get("policy_applied"):
            continue
        named = {x["event_id"] for x in rule.get("also_covers", [])}
        if e["event_id"] in named or (e["cause"] in rule.get("causes", KINETIC_CAUSES)
                                      and e["date"] >= rule.get("from", "")):
            return c
    return None


# A campaign's basis says that attacks are reported and whether an end is. It is printed on the
# country page, so it may say nothing a record may not: no month or day, no tally or frequency, no
# class of facility, no part of the country, no method. The first Gulf bases gave a region, a
# class and a date three days old for a system whose attack records are the country's (release
# safety and geography red teams, iteration 19).
CAMPAIGN_TEXT = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\b(?! 2025\b)|"
    r"\b20\d\d-\d\d-\d\d\b(?<!2025-06-24)|"
    r"\b(two|three|four|five|six|seven|\d+) (attacks?|strikes?|sites?|facilit\w+)\b|"
    r"\b(repeatedly|once more|again|none since|most recent|latest|target)\b|"
    r"\b(refiner\w*|fields?|gasfield|storage|terminals?|pipelines?|plants?|lng|depots?|ports?|gas facilit\w+|oil facilit\w+)\b|"
    r"\b(north|south|east|west|central)\w*\b|\b(region|governorate|province|emirate)s?\b", re.I)
# Current status in a campaign sentence (iteration 20, §46): a basis justifies the publication
# policy; it never says what state an attacked facility is in.
CAMPAIGN_STATUS = re.compile(
    r"\b(restart\w*|restor\w*|repair\w*|resum\w*|back online|offline|shut ?down|operating|output|throughput|"
    r"capacity|production)\b", re.I)


def campaign_text_problems(campaigns, unit_words=None):
    """Sentences of the campaign file that say more than "attacks are reported". `unit_words` maps
    a system to the phrases of its first-level unit names (`system_place_phrases`), where the caller
    has them; the build passes the system it is building."""
    out = []

    def check(where, sid, text):
        if not text:
            return
        m = CAMPAIGN_TEXT.search(text) or METHOD_WORDING.search(text) or CAMPAIGN_STATUS.search(text)
        if m:
            out.append(f"{where}: {m.group(0)!r} is more than a campaign basis may say")
        # Folded and read as phrases, the impact layer's matcher (iteration 24, ML-06): a set of
        # lower-cased words of four letters or more never met "Dhi Qar", "Qom" or "في البصرة".
        named = places_in(text, (unit_words or {}).get(sid) or [])
        if named:
            out.append(f"{where}: names a first-level unit ({named[0]})")

    for c in campaigns.get("campaigns", []):
        sid = c.get("system_id")
        # Every country system, not only the Gulf group (iteration 20, §46). The theatre publishes
        # occurrence by region under its own embargo and is not read here.
        if sid not in systems.COUNTRY_SYSTEMS:
            continue
        cid = c.get("campaign_id")
        check(f"{cid} name", sid, c.get("name"))
        check(f"{cid} status_basis", sid, c.get("status_basis"))
        check(f"{cid} notes", sid, c.get("notes"))
        rule = c.get("member_rule") or {}
        check(f"{cid} from_basis", sid, rule.get("from_basis"))
        for extra in rule.get("also_covers") or []:
            check(f"{cid} also_covers", sid, extra.get("reason"))
        for s in c.get("status_sources") or []:
            if not isinstance(s, dict) or set(s) - {"publisher", "published"}:
                out.append(f"{cid}: a status source is a publisher and a date, never an address")
    for sid, s in (campaigns.get("system_states") or {}).items():
        check(f"system state {sid} basis", sid, s.get("basis"))
        check(f"system state {sid} limitation", sid, s.get("limitation"))
        check(f"system state {sid} notes", sid, s.get("notes"))
    return out


def campaign_problems(campaigns, today=None):
    """Why the campaign file cannot be trusted to withhold what it should. Fail closed: an active or
    uncertain campaign always applies the policy, an ended one keeps applying it until the release
    period has passed, and a system classified as restricted has a campaign that covers it."""
    today = today or dt.date.today()
    wait = (campaigns.get("release_rule") or {}).get("release_after_end_days", 30)
    out = []
    for c in campaigns.get("campaigns", []):
        cid = c.get("campaign_id")
        if c.get("status") not in ("active", "uncertain", "ended"):
            out.append(f"{cid}: status {c.get('status')!r}")
        if c.get("status") in ("active", "uncertain") and not c.get("policy_applied"):
            out.append(f"{cid}: {c.get('status')} but the publication policy is not applied")
        if c.get("status") == "ended" and not c.get("policy_applied"):
            ended = c.get("ended")
            if not ended or (today - dt.date.fromisoformat(ended)).days < wait:
                out.append(f"{cid}: policy lifted before {wait} days after its recorded end")
        if c.get("status") == "ended" and not c.get("ended"):
            out.append(f"{cid}: ended with no end date")
    states = campaigns.get("system_states") or {}
    for sid, s in states.items():
        if s.get("state") not in CAMPAIGN_STATES:
            out.append(f"system state {sid}: {s.get('state')!r} is not one of {CAMPAIGN_STATES}")
        if not (s.get("checked") and s.get("basis")):
            out.append(f"system state {sid}: needs a dated basis")
        covered = any(c["system_id"] == sid and c.get("policy_applied") for c in campaigns.get("campaigns", []))
        if s.get("state") in RESTRICTING_STATES and not covered:
            out.append(f"system state {sid}: {s.get('state')} with no campaign applying the policy")
    for sid in systems.GROUPS["gulf_littoral"]["members"]:
        if sid not in states:
            out.append(f"system {sid}: no campaign classification; a Gulf system must state one")
    return out + campaign_text_problems(campaigns)


def precision_problems(system_id, doc, events):
    """Admin-1 is a maximum, never an entitlement (iteration 19). Where a system's policy puts
    kinetic and sabotage events at country level, such a record carries no region, no facility, no
    operator and an opaque id: in a small state a governorate plus a class already names the plant."""
    policy = (doc.get("geography") or {}).get("precision_policy") or {}
    out = []
    if policy.get("kinetic") not in (None, "admin1", "country"):
        out.append(f"precision policy kinetic {policy.get('kinetic')!r}")
    if policy.get("other") not in (None, "admin1", "country"):
        out.append(f"precision policy other {policy.get('other')!r}")
    if policy.get("other") == "country" and policy.get("kinetic") != "country":
        out.append("a system that places no ordinary event in a region cannot place an attack in one")
    if policy and not policy.get("reason"):
        out.append("a precision policy states its reason")
    barred = set(policy.get("no_event_units") or [])
    single = policy.get("single_site_classes") or {}
    for cls, why in single.items():
        if cls not in set(ASSET_CLASSES) | set(TAXONOMY_EXTENSIONS["asset_classes"]):
            out.append(f"single-site class {cls!r} is not an asset class")
        if not (why or {}).get("basis"):
            out.append(f"single-site class {cls!r} states no basis")
    # A declared episode has a name and an id written by hand, which pass no text rule: "Drone wave
    # on the X refinery" would be built and shown beside records that withhold all three words.
    # Until episode naming for such records has rules of its own, each is its own episode
    # (test-architecture red team, iteration 19).
    if policy.get("kinetic") == "country":
        for e in events:
            if e.get("cause") in KINETIC_CAUSES and e.get("episode_id") not in (None, e.get("event_id")):
                out.append(f"{e.get('event_id')}: an attack record published for the country is its own episode; "
                           "a declared episode's name and id are not gated")
    for e in events:
        eid = e["event_id"]
        if e.get("region_code") in barred or barred & set(e.get("regions_affected") or []):
            out.append(f"{eid}: placed in a unit that is drawn but never used for events")
        if e.get("cause") in KINETIC_CAUSES and e.get("asset_class") in single:
            # Country plus class is the site (iteration 20, §44).
            out.append(f"{eid}: an attack record of a class the country has one site of names that site")
        if policy.get("kinetic") == "country" and e["cause"] in KINETIC_CAUSES:
            if e["geography_precision"] != "country" or e.get("region_code") or e.get("regions_affected"):
                out.append(f"{eid}: a kinetic record here is published at country level only")
            for k in ("facility_name", "facility_name_local", "operator"):
                if e.get(k):
                    out.append(f"{eid}: {k} on a kinetic record under a country-level policy")
            if not re.fullmatch(OPAQUE_ID.format(cc=system_id), eid) or not eid.startswith(
                    f"{system_id}-{e.get('date')}-{e.get('asset_class', '').replace('_', '-')}-attack-"):
                out.append(f"{eid}: a kinetic record under a country-level policy needs an opaque id")
            elif not re.fullmatch(OPAQUE_TOKEN, eid.rsplit("-attack-", 1)[1]):
                out.append(f"{eid}: an opaque id's token is the import's keyed hash, never a lane's own "
                           "numbering, which counts the candidates beside the record")
            for s in e.get("sources", []):
                if method_in_address(s.get("url")):
                    out.append(f"{eid}: a citation address states how the attack was carried out")
                if s.get("title_original") or s.get("title_en"):
                    out.append(f"{eid}: a headline on a record published without its place")
            text = " ".join(str(e.get(k) or "") for k in ("summary", "effect", "threshold_basis"))
            if METHOD_WORDING.search(text):
                out.append(f"{eid}: the record's text states how the attack was carried out")
        if policy.get("other") == "country" and (e["geography_precision"] != "country" or e.get("region_code")
                                                 or e.get("regions_affected")):
            # The drawn units are not the current ones, or the state is too small for a region to
            # be an abstraction: every record is the country's.
            out.append(f"{eid}: every record in this system is published at country level")
        cal = e.get("date_calendar")
        if cal and cal not in DATE_CALENDARS:
            out.append(f"{eid}: unknown calendar {cal!r}")
        if cal and cal != "gregorian" and not (e.get("source_date_text") and e.get("conversion_basis")):
            out.append(f"{eid}: a converted date must keep the source's text and the conversion basis")
    if doc.get("maturity", "monitored") not in MATURITY:
        out.append(f"maturity {doc.get('maturity')!r}")
    return out


# A citation published long after a covered event is where restart and operating status live, and
# an opaque address ("/news/1996027") cannot be read for it. Such citations stay in the queue with
# the other status evidence while the campaign is active.
LATE_CITATION_DAYS = 7


def late_citation(e, source):
    """True if `source` was published more than LATE_CITATION_DAYS after the event (after the end
    of the month for a month-precision date). An undated source counts as late."""
    if not source.get("date"):
        return True
    # A month-precision date is written "2025-05": fromisoformat refused it, so the first covered
    # month-precision record would have stopped the import (found by review, iteration 19).
    start = dt.date.fromisoformat((e["date"] + "-01-01")[:10] if len(e["date"]) < 10 else e["date"][:10])
    if e.get("date_precision") == "month":
        start = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return (dt.date.fromisoformat(source["date"][:10]) - start).days > LATE_CITATION_DAYS


def apply_publication_policy(system_id, events, campaigns):
    """Mark, and check, every record covered by an active campaign's publication rule.

    The curated record must ALREADY carry the withheld marker: the import gate writes it, so the
    evidence stays in the local queue and never reaches the public repository. The build refuses a
    covered record that still holds recovery evidence or current-status wording, and refuses the
    withheld marker on a record no active campaign covers, so a campaign recorded as ended forces a
    re-import rather than leaving status hidden by accident."""
    problems = []
    for e in events:
        c = campaign_of(e, system_id, campaigns)
        rec = e["recovery"]
        if c is None:
            e["publication"] = None
            if rec["research_status"] == WITHHELD:
                problems.append(f"{e['event_id']}: recovery withheld but no active campaign covers it")
            continue
        e["publication"] = {
            "rule": "active_campaign_current_status_withheld",
            "campaign_id": c["campaign_id"],
            "withheld": ["recovery", "status_citations"],
            # Plain reason first (UX red team, iteration 16); the policy document is named in
            # `rule` and in the sources panel, not as a file path in the reader's way.
            "note": ("Attacks on this country's energy facilities are still being reported. Saying "
                     "whether a struck facility is back in operation could help time another "
                     "attack, so the event is published but the facility's restart, recovery and "
                     "operating status are not, nor are reports of them, until the campaign has "
                     "ended."),
        }
        if rec["research_status"] != WITHHELD or any(rec[k] for k in ("kind", "date", "evidence", "url")):
            problems.append(f"{e['event_id']}: under active campaign {c['campaign_id']} but its "
                            "recovery block is not the withheld marker")
        if e.get("date_end"):
            problems.append(f"{e['event_id']}: under active campaign {c['campaign_id']} but carries "
                            "an end date, which says when the facility's outage ended")
        texts = [("summary", e.get("summary")), ("effect", e.get("effect")),
                 ("threshold basis", e.get("threshold_basis")),
                 ("capacity note", (e.get("capacity_affected") or {}).get("source_says")),
                 ("facility name", e.get("facility_name")), ("operator", e.get("operator")),
                 ("hazard name", e.get("hazard_name"))]
        texts += [("citation", s.get("url")) for s in e["sources"]]
        texts += [("publisher", s.get("publisher")) for s in e["sources"]]
        for src in e["sources"]:
            if late_citation(e, src):
                problems.append(f"{e['event_id']}: citation dated {src.get('date')} is more than "
                                f"{LATE_CITATION_DAYS} days after the event under an active campaign")
        for field, text in texts:
            m = status_wording(text)
            if m:
                problems.append(f"{e['event_id']}: {field} reports current status ({m.group(0)!r}) "
                                "under an active campaign")
        if not e["sources"]:
            problems.append(f"{e['event_id']}: under active campaign {c['campaign_id']} with no "
                            "publishable citation")
        # The import strips these; the build checks, so a gate change cannot publish a headline
        # announcing a restart (test-architecture red team, iteration 20).
        if any(s.get("title_original") or s.get("title_en") for s in e["sources"]):
            problems.append(f"{e['event_id']}: a headline on a record under an active campaign")
        rv = e.get("review") or {}
        if rv.get("source_count") is not None and rv["source_count"] != len(e["sources"]):
            problems.append(f"{e['event_id']}: review source count {rv['source_count']} is not the "
                            f"{len(e['sources'])} citations published, which says more exist")
    if problems:
        raise ValueError(f"system {system_id} publication policy: " + "; ".join(problems))


def validate(system_id, doc, events, unit_codes, grandfathered=None):
    """Refuse a system whose curated sources break the rules the UI depends on.

    A build failure here is deliberate: a country shown with an unstated sector, an event in a
    region the map cannot draw, or a vocabulary term with no label would render as a blank or a
    plausible-looking guess, which is the one outcome this project exists to avoid.
    """
    problems = []
    seen = {s["sector"] for s in doc["sectors"]}
    if seen != set(SECTORS):
        problems.append(f"sector states must cover exactly {sorted(SECTORS)}; got {sorted(seen)}")
    for s in doc["sectors"]:
        if s["state"] not in systems.SECTOR_STATES:
            problems.append(f"unknown sector state {s['state']!r}")
        if s["state"] in ("SCORED", "EXPERIMENTAL"):
            # Nothing outside the theatre is computed this iteration. A state claiming a value
            # with no value behind it would be a promise the payload cannot keep.
            problems.append(f"{s['sector']}: {s['state']} needs a computed value; none exists")
        if not s.get("reason"):
            problems.append(f"{s['sector']}: a state with no reason")
        if s.get("assessed_readiness") not in ASSESSMENTS:
            problems.append(f"{s['sector']}: unknown assessment {s.get('assessed_readiness')!r}")
    if doc["reporting_environment"] not in systems.REPORTING_ENVIRONMENTS:
        problems.append(f"unknown reporting environment {doc['reporting_environment']!r}")
    classes = set(ASSET_CLASSES) | set(TAXONOMY_EXTENSIONS["asset_classes"])
    causes = set(DISRUPTION_CAUSES) | set(TAXONOMY_EXTENSIONS["causes"])
    ids_seen = set()
    for e in events:
        eid = e["event_id"]
        if eid in ids_seen:
            problems.append(f"duplicate event id {eid}")
        ids_seen.add(eid)
        if e["asset_class"] not in classes:
            problems.append(f"{eid}: unknown asset class {e['asset_class']!r}")
        if e["cause"] not in causes:
            problems.append(f"{eid}: unknown cause {e['cause']!r}")
        if e["geography_precision"] == "admin1" and e["region_code"] not in unit_codes:
            problems.append(f"{eid}: region {e['region_code']!r} is not a unit of this system")
        if e["geography_precision"] != "admin1" and e["region_code"]:
            problems.append(f"{eid}: a country-level event must not carry a region code")
        if not e["sources"] or not all(s.get("url") for s in e["sources"]):
            problems.append(f"{eid}: every event needs at least one source, each with a URL")
        rs, kind = e["recovery"]["research_status"], e["recovery"]["kind"]
        if rs not in RECOVERY_STATUSES:
            problems.append(f"{eid}: recovery research status must be one of {RECOVERY_STATUSES}")
        if rs == "EVIDENCE_FOUND" and kind not in RECOVERY_KINDS:
            problems.append(f"{eid}: evidence found but its kind {kind!r} is not one of {RECOVERY_KINDS}")
        if rs != "EVIDENCE_FOUND" and kind is not None:
            problems.append(f"{eid}: a recovery kind without evidence")
        problems += capacity_problems(eid, e.get("capacity_affected"))
        problems += date_problems(eid, e)
        if not e.get("review"):
            problems.append(f"{eid}: not reviewed")
        else:
            problems += review_problems(e, grandfathered if grandfathered is not None else load_grandfathered())
    if problems:
        raise ValueError(f"system {system_id}: " + "; ".join(problems))


def validate_episodes(system_id, declared, events):
    """Refuse an episode file that would silently merge, drop or double-count records, or group
    them on anything weaker than an explicit statement (iteration 16 invariants):

      * every record belongs to exactly one episode (a record no episode names is a singleton);
      * no record is in two episodes, and every episode stays inside this system;
      * a declared basis is one of the explicit bases, never a retired one or proximity;
      * a named-hazard episode names its hazard, and every member names the same hazard;
      * two records naming the same hazard are in the same episode (so dropping a member fails);
      * an explicit-common-event, wave or continuation episode cites the source that says so,
        and that source is one its members already cite.
    """
    by_id = {e["event_id"]: e for e in events}
    problems, seen_eps, owner = [], set(), {}
    for ep in declared:
        eid = ep["episode_id"]
        if eid in seen_eps or eid in by_id:
            # An undeclared record is its own episode under its own id, so an episode id equal
            # to an event id would merge two different things under one key.
            problems.append(f"episode id {eid!r} is not unique")
        seen_eps.add(eid)
        if not eid.startswith(f"{system_id}-"):
            problems.append(f"{eid}: an episode id must belong to system {system_id!r}")
        basis = ep.get("basis")
        if basis in RETIRED_EPISODE_BASES:
            problems.append(f"{eid}: basis {basis!r} is retired ({RETIRED_EPISODE_BASES[basis]})")
        elif basis not in EPISODE_BASES:
            problems.append(f"{eid}: unknown basis {basis!r}")
        if not ep.get("name"):
            problems.append(f"{eid}: an episode needs a name")
        if len(ep["event_ids"]) < 2:
            problems.append(f"{eid}: a declared episode groups at least two records")
        for m in ep["event_ids"]:
            if m not in by_id:
                problems.append(f"{eid}: no event {m!r} in system {system_id}")
            elif m in owner:
                problems.append(f"{m} is in two episodes ({owner[m]}, {eid})")
            owner[m] = eid
        members = [by_id[m] for m in ep["event_ids"] if m in by_id]
        if basis == "named_hazard":
            hazard = ep.get("hazard")
            if not hazard:
                problems.append(f"{eid}: a named-hazard episode must name its hazard")
            for m in members:
                if m.get("hazard_name") != hazard:
                    problems.append(f"{eid}: member {m['event_id']} names hazard "
                                    f"{m.get('hazard_name')!r}, not {hazard!r}")
        elif basis in EVIDENCED_BASES:
            ev = ep.get("evidence") or {}
            cited = {s["url"] for m in members for s in m["sources"]}
            if not (ev.get("url") and ev.get("says")):
                problems.append(f"{eid}: basis {basis!r} needs evidence {{url, says}} from a source")
            elif ev["url"] not in cited:
                problems.append(f"{eid}: its evidence URL is not a source of any member")
            elif basis != "explicit_continuation" and sum(
                    1 for m in members if any(s["url"] == ev["url"] for s in m["sources"])) < 2:
                # One member's source cannot vouch for the others (test-architecture red team). A
                # continuation is the exception: the later record's own source says what it
                # continues.
                problems.append(f"{eid}: its evidence URL is cited by only one member")
        # Two different named hazards are two events, whatever basis is claimed.
        hazards = {m.get("hazard_name") for m in members if m.get("hazard_name")}
        if len(hazards) > 1:
            problems.append(f"{eid}: members name different hazards {sorted(hazards)}")
    # Same hazard, same episode. Without this, a hurricane's records could be split across a
    # declared episode and a stray singleton and counted twice.
    by_hazard = {}
    for e in events:
        if e.get("hazard_name"):
            by_hazard.setdefault(e["hazard_name"], set()).add(owner.get(e["event_id"], e["event_id"]))
    for hazard, eps in sorted(by_hazard.items()):
        if len(eps) > 1:
            problems.append(f"records naming {hazard!r} are split across episodes {sorted(eps)}")
    if problems:
        raise ValueError(f"system {system_id} episodes: " + "; ".join(problems))
    return owner


def episodes_of(declared, events):
    """One entry per episode among `events`, in date order. A record no episode declares is an
    episode of one, under its own id: every record has an episode, and the count of episodes is
    never smaller than the evidence allows."""
    by_id = {ep["episode_id"]: ep for ep in declared}
    groups = {}
    for e in events:
        groups.setdefault(e["episode_id"], []).append(e)
    out = []
    for eid, members in groups.items():
        ep = by_id.get(eid)
        regions = sorted({e["region_code"] for e in members if e["region_code"]})
        out.append({
            "episode_id": eid,
            "name": ep["name"] if ep else None,
            "basis": ep["basis"] if ep else SINGLETON,
            "hazard": ep.get("hazard") if ep else None,
            "event_ids": [e["event_id"] for e in members],
            "records": len(members),
            "first_date": min(e["date"] for e in members),
            "last_date": max((e.get("date_end") or e["date"]) for e in members),
            "region_codes": regions,
            # A record with no region code is country-level; the episode says so rather than
            # implying its regions are the whole footprint.
            "has_country_level_record": any(not e["region_code"] for e in members),
        })
        # Episode dates are derived from their members, so they always encompass them; asserted
        # anyway because a later change that let an episode carry its own dates would break it.
        assert all(out[-1]["first_date"] <= e["date"] <= out[-1]["last_date"] for e in members)
    out.sort(key=lambda x: (x["first_date"], x["episode_id"]))
    return out


def onboarding_gate(doc, events, profile, research_log=None):
    """The eight-point gate of GLOBAL_METHODOLOGY §7.2, evaluated rather than asserted.

    The five countries are shown before every item is met, so the payload says which are not:
    a research preview that hides its own gaps would be the overclaim this project exists to
    avoid. Items the code cannot check are stated with the reason they are partial.
    """
    metrics = profile.get("metrics", [])
    # Item 7 was one gate meaning two things until iteration 16. It is now two independent items:
    # 7A asks whether every source states its freshness; 7B asks whether the event SEARCH was
    # systematic and finished. Neither is derived from the other: a registry checked yesterday
    # says nothing about whether the search covered the window.
    in_use = [s for s in doc["sources"] if _in_use(s)]
    unstated = [s["name"] for s in in_use
                if not (s.get("last_checked") and s.get("publication_cadence") and s.get("stale_policy"))]
    rf = research_freshness(research_log or {})
    no_basis = [m["metric"] for m in metrics if not m.get("basis")]
    rulings_needed = any(r["status"] != "note" for r in doc["geography"].get("rulings", []))

    def item(n, label, status, note):
        return {"item": n, "label": label, "status": status, "note": note}

    return [
        item(1, "Scope statement and disputed-territory ruling", "met",
             "Geography and rulings stated; no aggregate exists, so whether disputed areas count "
             "in one is not yet a live question." if rulings_needed else "Geography stated; no "
             "disputed units."),
        item(2, "Source registry with licence, cadence and reporting environment", "met",
             "Every source in use states its licence and publication cadence; the reporting "
             "environment is set. The event record itself is curated by hand, and its research "
             "passes are logged with the window each covered."),
        item(3, "Every sector has an explicit state", "met", "Enforced by the build."),
        item(4, "Context statistics carry source, vintage and basis",
             "met" if not no_basis else "partial",
             "All context metrics state a basis." if not no_basis else
             f"{len(no_basis)} of {len(metrics)} context metrics state no basis."),
        item(5, "Threshold declared; every event carries its basis, criterion and episode",
             "met", "Threshold, inclusion basis, criterion and episode on every event. Episodes "
                    "are curated by hand under a stated rule, and counts are given in both "
                    "records and episodes."),
        item(6, "Safety tests extended to the country", "met",
             "The served-data gates recurse into every country payload."),
        item("7A", "Source freshness: last check, cadence and stale policy per source",
             "unmet" if not in_use else "met" if not unstated else "partial",
             "No source is in use, so nothing can be fresh." if not in_use else
             "Every source in use states when it was last checked, how often it publishes and which "
             "stale policy applies. Met means the metadata is stated, not that every source is "
             "within its limit: the page marks any source past its limit on the reader's clock."
             if not unstated else f"{len(unstated)} source(s) in use state no freshness metadata."),
        item("7B", "Systematic research coverage",
             {"complete": "met", "partial": "partial"}.get(rf["completeness"], "unmet"),
             {"complete": f"The newest systematic pass ({reader_date(rf['last_systematic_pass'])}) executed every "
                          "declared source group over its window.",
              "partial": f"The newest systematic pass ({reader_date(rf['last_systematic_pass'])}) did not execute "
                         "every declared source group; see the research log for which and why."
              }.get(rf["completeness"],
                    "No systematic pass yet: the record comes from targeted searches only, so "
                    "events that no search looked for are missing.")),
        item(8, "Comparability fields and structural rules", "met",
             "comparability 'none', reporting environment on every count, fixed alphabetical "
             "order, no shared scale."),
    ]


def _readiness(doc):
    """Country-level readiness, derived from sector states rather than declared."""
    states = {s["state"] for s in doc["sectors"]}
    if "SCORED" in states:
        return "INDEX_READY"
    if "EXPERIMENTAL" in states:
        return "EXPERIMENTAL"
    if "CONTEXT_ONLY" in states:
        return "CONTEXT_ONLY"
    return "INSUFFICIENT_EVIDENCE"


def guard_profile_years(profile, year):
    """Under the campaign policy a country's own profile shows national figures up to the common
    comparison year only, as the world map does (D-26): a total from a later year can stand for one
    site's current output where a class is one site. A figure is withheld, never changed, and the
    page says how many were (iteration 20, safety red team)."""
    kept = [m for m in profile.get("metrics", []) if not (isinstance(m.get("year"), int) and m["year"] > year)]
    dropped = len(profile.get("metrics", [])) - len(kept)
    if not dropped:
        return profile
    note = (f" {dropped} figure{'s' if dropped > 1 else ''} newer than {year} "
            f"{'are' if dropped > 1 else 'is'} withheld while the campaign policy applies.")
    return {**profile, "metrics": kept, "as_of_note": (profile.get("as_of_note") or "") + note}


def attack_record_detail(events):
    """What this system's served attack and sabotage records carry, read from the records, never
    from the precision policy: a policy that allows a region is not a page that shows one (the rule
    `precision_statement` follows). Flags only, never a count. None when no such record is served.

    Iteration 23 (XL-08): Compare said Saudi Arabia places nothing finer than one region, beside a
    Saudi page whose attack records name the facility under the owner's current decision (option B).
    Compare reads this to say so."""
    hits = [e for e in events if e.get("cause") in KINETIC_CAUSES]
    if not hits:
        return None
    return {"region": any(bool(e.get("region_code")) for e in hits),
            "facility": any(bool(e.get("facility_name")) for e in hits),
            "campaign_covered": any(bool(e.get("publication")) for e in hits)}


def campaign_unit_problems(system_id, campaigns, unit_phrases):
    """The campaign file's sentences about this system that name one of its units (iteration 24,
    ML-06). The build passed no unit names to campaign_text_problems, so it never read them."""
    return [p for p in campaign_text_problems(campaigns, {system_id: unit_phrases}) if "names a first-level unit" in p]


def record_problems(system_id, doc, events, profile, campaigns, research_log):
    """Every text and placement rule a system's records must pass before publication. One function
    the build calls, so a test can run the same list without the map data (iteration 23)."""
    problems = precision_problems(system_id, doc, events) + campaign_problems(campaigns)
    problems += encyclopedia_attribution_problems(events)
    # Text rules new in iteration 19 apply to systems that state a precision policy, i.e. those
    # onboarded under them. Earlier systems' records were reviewed under the rules of their day.
    if (doc.get("geography") or {}).get("precision_policy"):
        problems += nuclear_problems(profile, events) + route_problems(events)
        problems += [f"{e['event_id']}: {why}" for e in events for why in [not_a_physical_event(e)] if why]
    if ((campaigns.get("system_states") or {}).get(system_id) or {}).get("state") in RESTRICTING_STATES:
        problems += held_wording_problems(doc, research_log)
    return problems


def build_system(system_id, admin1, admin0, as_of):
    src = SYSTEMS_CURATED / system_id
    doc = read_json(src / "system.json")
    profile = read_json(src / "profile.json")
    raw_events = read_json(src / "events.json")["events"]
    declared = read_json(src / "episodes.json")["episodes"] if (src / "episodes.json").exists() else []
    research_log = read_json(src / "research_log.json")
    validate_sources(system_id, doc, research_log)
    campaigns = load_campaigns()
    reg = systems.system(system_id)
    if ((campaigns.get("system_states") or {}).get(system_id) or {}).get("state") in RESTRICTING_STATES:
        profile = guard_profile_years(profile, campaigns["profile_year_cap"]["year"])

    us = shown_units(doc, units(system_id, admin1, admin0))
    unit_codes = {u[0] for u in us}
    unit_names = {u[0]: u[1] for u in us}
    if doc["geography"]["units_expected"] != len(us):
        raise ValueError(f"system {system_id}: expected {doc['geography']['units_expected']} "
                         f"first-level units, Natural Earth gave {len(us)}")
    events = sorted((_event(r, unit_names) for r in raw_events),
                    key=lambda e: (e["date"], e["event_id"]))
    episode_of = validate_episodes(system_id, declared, events)
    for e in events:
        e["episode_id"] = episode_of.get(e["event_id"], e["event_id"])
    validate(system_id, doc, events, unit_codes)
    problems = record_problems(system_id, doc, events, profile, campaigns, research_log)
    # The campaign file names none of this system's units (iteration 24, ML-06): read here, where the
    # map data is loaded; record_problems runs without it.
    problems += campaign_unit_problems(system_id, campaigns, system_place_phrases(system_id, doc, admin1, admin0))
    if problems:
        raise ValueError(f"system {system_id}: " + "; ".join(problems))
    apply_publication_policy(system_id, events, campaigns)
    attach_link_states(events, (read_json(LINK_HEALTH) if LINK_HEALTH.exists() else {}).get("link_states") or {})
    # An event dated after TODAY is a curation error and fails the build. An event dated after
    # the build's --as-of is not: a historical rebuild (the frozen 2026-08-28 regression) must
    # reconstruct the record as of that date, the way the theatre does, rather than refuse to
    # run because the corpus has grown since (iteration 14 found the refusal).
    today = dt.date.today().isoformat()
    future = [e["event_id"] for e in events if e["date"] > max(as_of, today)]
    if future:
        raise ValueError(f"system {system_id}: events dated in the future: {future}")
    later = sum(1 for e in events if e["date"] > as_of)
    events = [e for e in events if e["date"] <= as_of]
    # Last, on the record exactly as it will be served (after the publication policy and the
    # as-of filter): nothing the reader cannot see enters it.
    attach_evidence_confidence(events)
    # Computed after the as-of filter, so a historical build's episodes hold only the records
    # that existed by then.
    episodes = episodes_of(declared, events)

    counts = {}
    for e in events:
        if e["geography_precision"] == "admin1":
            counts[e["region_code"]] = counts.get(e["region_code"], 0) + 1

    tol = REGION_TOLERANCE.get(system_id, DEFAULT_TOLERANCE)
    policy = doc["geography"].get("precision_policy") or {}
    never = set(policy.get("no_event_units") or [])
    features, kept = [], []
    for code, name, g in us:
        s = geo.simplify_geometry(g, tol)
        if s is None:
            raise ValueError(f"system {system_id}: unit {code} vanished on simplification")
        status, note = _region_status(code, doc["geography"].get("rulings", []))
        kept.append(s)
        # Whether a record can be placed in this unit at all. Where the system records everything
        # for the country, or the unit is drawn for reference only, a zero would read as "looked
        # and found nothing" (release methodology and geography red teams, iteration 19).
        placed = not (status == "disputed_unassigned" or code in never or policy.get("other") == "country")
        features.append({
            "type": "Feature",
            "properties": {"code": code, "name": name, "status": status, "note": note,
                           "records_placed": placed,
                           # No count where none can apply: an absence there is "not applicable",
                           # not "nothing happened".
                           "recorded_events": counts.get(code, 0) if placed else None},
            "geometry": geo.round_coords(s, 3),
        })

    used_classes = sorted({e["asset_class"] for e in events})
    used_causes = sorted({e["cause"] for e in events})
    labels = {**ASSET_CLASSES, **TAXONOMY_EXTENSIONS["asset_classes"]}
    cause_labels = {**DISRUPTION_CAUSES, **TAXONOMY_EXTENSIONS["causes"]}
    recovery_counts = {k: sum(1 for e in events if e["recovery"]["research_status"] == k)
                       for k in RECOVERY_STATUSES}
    kind_counts = {k: sum(1 for e in events if e["recovery"]["kind"] == k) for k in RECOVERY_KINDS}
    reviewed = max((e["review"]["reviewed_at"] for e in events), default=None)
    review_counts = {k: sum(1 for e in events if e["review"]["review_status"] == k) for k in REVIEW_STATUSES}

    payload = {
        "system_id": system_id,
        "name": reg["name"],
        "kind": reg["kind"],
        "as_of": as_of,
        "aliases": list(reg.get("aliases", ())),
        "regional_groups": list(systems.groups_of(system_id)),
        # How far along this system's research is. A preview says so on every surface.
        "maturity": doc.get("maturity", "monitored"),
        "campaign_state": (campaigns.get("system_states") or {}).get(system_id),
        "evidence_readiness": _readiness(doc),
        # No composite exists for any country system. null, never 0: zero would claim
        # "measured, nothing wrong".
        "index": None,
        "headline": None,
        # Said once, for a reader (iteration 20, §69-70). The technical version is in the
        # methodology documents, not on the page.
        "no_index_reason": (
            "Only the Russia-theatre system has a disruption index. Its weights and recovery "
            "assumptions were designed for that theatre and are not transferred to other countries, "
            "so this page shows reported disruptions and national energy context instead. No index "
            "is not a zero."),
        "sectors": [{**s, "label": SECTORS[s["sector"]]} for s in doc["sectors"]],
        "reporting_environment": doc["reporting_environment"],
        "reporting_environment_text": systems.REPORTING_ENVIRONMENTS[doc["reporting_environment"]],
        "reporting_note": doc["reporting_note"],
        "comparability": "none",
        "comparability_statement": COMPARABILITY_STATEMENT,
        "geography": {**served_geography(doc["geography"], system_id), "source": "Natural Earth 1:10m admin-1 (default edition)",
                      "bounds": _bounds(kept),
                      # Where the map opens. Defaults to the full extent; a curated override
                      # exists for the US, whose full extent (the Aleutians to Florida) leaves
                      # the lower 48 a small corner of the frame. Nothing outside it is hidden.
                      "view_bounds": doc["geography"].get("view_bounds") or _bounds(kept)},
        "attack_records": attack_record_detail(events),
        "event_summary": {
            "recorded_events": len(events),
            "episodes": len(episodes),
            "multi_record_episodes": sum(1 for x in episodes if x["records"] > 1),
            "placed_in_a_region": sum(1 for e in events if e["geography_precision"] == "admin1"),
            "country_level": sum(1 for e in events if e["geography_precision"] != "admin1"),
            "recovery_research": recovery_counts,
            "recovery_kinds": kind_counts,
            "excluded_after_as_of": later,
            "first_date": events[0]["date"] if events else None,
            "last_date": events[-1]["date"] if events else None,
            "note": "Counts what was reported and found, not what occurred.",
        },
        "inclusion_threshold": read_json(SYSTEMS_CURATED / "inclusion_threshold.json"),
        "episode_bases": {**EPISODE_BASES, SINGLETON: SINGLETON_TEXT},
        # Who looked at the record before it was published (iteration 16). Counts, not names.
        "review_summary": {
            **review_counts,
            "note": ("Blind reviewed (since iteration 17): three independent reviewers, none of "
                     "whom saw the researcher's reasoning or each other, checked the evidence, the "
                     "safety of the wording and the classification; all three accepted it. Dual "
                     "reviewed: a researcher found the record and a second, independent reviewer "
                     "opened its sources. Legacy: published before independent review was required, "
                     "checked by one reviewer against the threshold and the scope scan; these are "
                     "grandfathered by id and leave the list as they are re-reviewed. " + REVIEWER_DISCLOSURE),
        },
        "publication_policy": {
            "withheld_records": sum(1 for e in events if e.get("publication")),
            "campaigns": [{k: c.get(k) for k in ("campaign_id", "name", "status", "status_checked",
                                                  "status_basis", "policy_applied")}
                          for c in campaigns.get("campaigns", []) if c["system_id"] == system_id],
            "release_rule": campaigns.get("release_rule"),
        },
        "taxonomy": {"asset_classes": {k: labels[k] for k in used_classes},
                     "causes": {k: cause_labels[k] for k in used_causes}},
        "profile": profile,
        "sources": doc["sources"],
        "source_health": source_health(events),
        "evidence_confidence_summary": evidence_confidence_summary(events),
        "research_gaps": doc["research_gaps"],
        # The build runs daily; the event record does not. Separate dates, so "as of" never
        # implies the corpus was re-checked today (iteration-14 red team).
        "record_reviewed": reviewed,
        "review_freshness_days": doc.get("review_freshness_days", 120),
        "research_log": public_research_log(research_log, ((campaigns.get("system_states") or {}).get(system_id) or {}).get("state") in RESTRICTING_STATES),
        "research_freshness": research_freshness(research_log),
        "recovery_coverage": recovery_coverage(events),
        "source_families": source_families(doc, events),
        "citation_quality": citation_quality(system_id, events),
        "stale_policies": STALE_POLICIES,
        "onboarding_gate": onboarding_gate(doc, events, profile, research_log),
        "audit_docs": doc["audit_docs"],
    }
    out = outputs.processed() / systems.root(system_id)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "system.json", payload)
    write_json(out / "events.json", {"system_id": system_id, "as_of": as_of, "events": events,
                                     "episodes": episodes})
    write_json(out / "regions.geojson", {"type": "FeatureCollection", "features": features})
    log(f"system {system_id}: {len(events)} events, {len(features)} units, "
        f"readiness {payload['evidence_readiness']}")
    return payload


def _iso_a2(props):
    """The country's ISO 3166-1 alpha-2 code, which every ISO 3166-2 region code starts with.
    Natural Earth writes -99 where ISO_A2 is unassigned for its unit (France, Norway, Kosovo) and
    gives the working code in ISO_A2_EH; None where it has neither (a disputed unit)."""
    for key in ("ISO_A2", "ISO_A2_EH"):
        v = str(props.get(key) or "")
        if len(v) == 2 and v.isalpha():
            return v.upper()
    return None


def world_name(props):
    """The country name the world layer carries. Natural Earth's NAME is a map label and abbreviates
    to fit ("Bosnia and Herz.", "Dem. Rep. Congo", "S. Sudan"); a hover card, a list or a search result
    spells it out, from NAME_LONG. NAME_LONG is not preferred wholesale: "Russian Federation" and
    "Republic of Korea" are not the site's names, so only an abbreviated label is replaced.

    The one place this rule lives (iteration 24, UX-16). Every name the site shows for a country is
    read from this layer: the impact layer's, and the national-context table's, which used to apply a
    copy of the rule to admin-0 itself."""
    name = props.get("NAME")
    if "." in (name or "") and props.get("NAME_LONG"):
        return props["NAME_LONG"]
    return name


def build_world(admin1, admin0):
    """A light admin-0 world for the global home.

    Russia is drawn from its admin-1 units, not from Natural Earth's admin-0 polygon, because
    that polygon contains Crimea. Crimea and Sevastopol are emitted as their own features with
    sovereignty Ukraine and status occupied — the same rule the theatre map follows. Painting
    the Russian admin-0 polygon would quietly label Crimea Russian on the first screen a reader
    sees.
    """
    owner = {a3: s["id"] for s in systems.SYSTEMS for a3 in s["admin0_a3"]}
    # Only the theatre's own regions are "monitored": the Far Eastern district is drawn as Russia
    # but is not in the area of interest, and the home map must not claim otherwise.
    theatre_names = {r["natural_earth_name"] for r in read_json(outputs.processed() / "regions.json")
                     if r.get("country") == "RU"}
    # Natural Earth's own disputed units at admin-0 (Siachen) are drawn as disputed, never as
    # anyone's.
    disputed_a3 = {"KAS"}
    feats = []
    for f in admin0["features"]:
        p = f["properties"]
        a3 = p.get("ADM0_A3")
        if a3 == "RUS":
            continue
        # A monitored country keeps its sizeable detached parts: at this tolerance a governorate
        # larger than a neighbouring state simplified to a triangle and vanished from the
        # overview map (geography red team, iteration 19).
        g = geo.simplify_geometry(f["geometry"], WORLD_TOLERANCE,
                                  keep_min_extent=0.3 if a3 in owner else None)
        if g is None:
            continue   # specks below a dashboard pixel at world zoom
        feats.append({"type": "Feature",
                      "properties": {"a3": a3, "name": world_name(p), "a2": _iso_a2(p),
                                     "system_id": None if a3 in disputed_a3 else owner.get(a3),
                                     "status": "disputed" if a3 in disputed_a3 else "normal"},
                      "geometry": geo.round_coords(g, 2)})
    for f in admin1["features"]:
        p = f["properties"]
        if p.get("adm0_a3") != "RUS":
            continue
        crimea = p.get("iso_3166_2") in ("UA-43", "UA-40")
        g = geo.simplify_geometry(f["geometry"], WORLD_TOLERANCE)
        if g is None:
            continue
        feats.append({"type": "Feature",
                      "properties": {
                          "a3": "UKR" if crimea else "RUS",
                          "a2": "UA" if crimea else "RU",
                          "name": p.get("name") if crimea else "Russia",
                          "system_id": "ru" if (crimea or p.get("name") in theatre_names) else None,
                          "status": "occupied" if crimea else "normal",
                          "note": ("Internationally recognised as Ukraine; occupied by Russia. "
                                   "Monitored as a separate unit within the theatre.")
                          if crimea else (None if p.get("name") in theatre_names else
                                          "Part of Russia outside the monitored area. National figures cover the whole country.")},
                      "geometry": geo.round_coords(g, 2)})
    return {"type": "FeatureCollection", "features": feats}


def corpus_totals(country_payloads):
    """Descriptive totals across every country system together (brief §50).

    One number per measure for the five countries summed, never one per country: a per-country
    list here would be a ranking. Lanes are counted from each country's newest systematic pass.
    """
    lanes_done = lanes_all = 0
    states = {}
    for p in country_payloads.values():
        passes = [x for x in p["research_log"]["passes"] if x["kind"] == "systematic"]
        if passes:
            newest = max(enumerate(passes), key=lambda ix: (ix[1]["date"], ix[0]))[1]
            lanes_all += len(newest.get("lanes") or [])
            lanes_done += sum(1 for l in newest.get("lanes") or [] if _lane_done(l))
            for l in newest.get("lanes") or []:
                s = lane_summary_state(l)
                states[s] = states.get(s, 0) + 1
    tot = lambda f: sum(f(p) for p in country_payloads.values())  # noqa: E731
    return {
        "countries": len(country_payloads),
        "records": tot(lambda p: p["event_summary"]["recorded_events"]),
        "episodes": tot(lambda p: p["event_summary"]["episodes"]),
        "independently_reviewed": tot(lambda p: p["review_summary"].get("blind_reviewed", 0)
                                      + p["review_summary"].get("dual_reviewed", 0)),
        "blind_reviewed": tot(lambda p: p["review_summary"].get("blind_reviewed", 0)),
        "registry_sources": tot(lambda p: sum(1 for s in p["sources"] if _in_use(s))),
        # Observed reports only: an estimate or a "no supply lost" statement is not a report that a
        # facility came back (analytics red team). No withheld-status total: every such record is
        # one country's, so the total would be that country's figure.
        "records_with_observed_recovery": tot(lambda p: sum(
            n for k, n in p["event_summary"]["recovery_kinds"].items() if k in OBSERVED_RECOVERY_KINDS)),
        "records_with_recovery_estimate_only": tot(lambda p: p["event_summary"]["recovery_kinds"].get("estimate", 0)),
        "records_reported_fully_back": tot(lambda p: sum(
            p["event_summary"]["recovery_kinds"].get(k, 0) for k in COMPLETED_RECOVERY_KINDS)),
        "research_lanes_complete": lanes_done,
        "research_lane_states": dict(sorted(states.items())),
        "research_lanes": lanes_all,
        "note": ("Totals for the country systems together. Counts what was reported, found and "
                 "reviewed, not what occurred; reporting environments differ, so no share of these "
                 "totals belongs to any one country in a comparable way. The theatre is not included."),
    }


def _theatre_status_delay(theatre_snapshot):
    """Days a recovery report must age before the theatre uses it, or None without the policy."""
    policy = theatre_snapshot.get("campaign_policy") or {}
    return policy.get("evidence_embargo_days") if policy.get("applied") else None


# What the theatre's headline measures, as the home card says it. The ribbon's words (HEADLINE_SCALE
# in web/src/briefing.ts, METHODOLOGY §1) with a capital and the "not measured loss" the ribbon
# prints after them; a test holds the two together. It used to call the index purely a capacity
# share and leave out the transmission event-count part (iteration 24 red team, AN-08).
THEATRE_HEADLINE_MEANING = ("Mostly capacity shares at recently disrupted sites, plus a transmission event count, "
                            "weighted by evidence, cause and elapsed time; not measured loss.")


def build_manifest(country_payloads, theatre_snapshot, build_time):
    entries = []
    for s in systems.SYSTEMS:
        if s["id"] == systems.THEATRE:
            entries.append({
                "id": s["id"], "name": s["name"], "kind": s["kind"], "root": systems.root(s["id"]),
                "evidence_readiness": "INDEX_READY",
                "index": {"id": "esdi", "name": "Monitored-Area ESDI"},
                "headline": {"value": theatre_snapshot["esdi"], "as_of": theatre_snapshot["as_of"],
                             "label": "Monitored-Area ESDI",
                             "meaning": THEATRE_HEADLINE_MEANING},
                "reporting_environment": "conflict_restricted",
                "as_of": theatre_snapshot["as_of"],
                # The home page states the theatre's status-delay rule without loading the 280 kB
                # snapshot. A rule parameter, never a count; null when no campaign policy applies.
                "status_delay_days": _theatre_status_delay(theatre_snapshot),
                "files": ["snapshot.json"],
            })
            continue
        p = country_payloads[s["id"]]
        entries.append({
            "id": s["id"], "name": s["name"], "kind": s["kind"], "root": systems.root(s["id"]),
            "aliases": p["aliases"], "regional_groups": p["regional_groups"], "maturity": p["maturity"],
            # Whether recovery status is being withheld here, as a flag. Never a count.
            "campaign_restricted": p["publication_policy"]["withheld_records"] > 0
                                   or (p["campaign_state"] or {}).get("state") in RESTRICTING_STATES,
            "evidence_readiness": p["evidence_readiness"], "index": None, "headline": None,
            "reporting_environment": p["reporting_environment"],
            "as_of": p["as_of"],
            # Iteration 21: the home card says when the record was last reviewed, or that there is
            # no qualifying record yet (None). A date, never a count: nothing here can be ranked.
            "record_reviewed": p["record_reviewed"],
            # Iteration 23 (AN-10): the registry's country codes for this system, so a page can read
            # the manifest's impact-presence list without downloading the impact corpus.
            "admin0_a3": list(s["admin0_a3"]),
            "bounds": p["geography"]["bounds"],
            "files": ["system.json", "events.json", "regions.geojson"],
        })
    return {
        "schema_version": 1,
        "build_time": build_time,
        # Rule, source and caveat only. The production values stay in the registry and the
        # selection document: a descending list of country figures in the manifest is a ranking.
        "selection": {**{k: v for k, v in systems.SELECTION.items() if k != "values"},
                      "regional_rule": systems.GULF_SELECTION["rule"]},
        # Members in the registry's alphabetical order. A group is navigation, never a score.
        "groups": {g: {"label": d["label"], "kind": d["kind"], "note": d["note"],
                       "slug": d.get("slug"), "context": d.get("context"),
                       "regional_context": d.get("regional_context"),
                       "members": [s["id"] for s in systems.SYSTEMS if s["id"] in d["members"]]}
                   for g, d in systems.GROUPS.items()},
        "comparability_statement": COMPARABILITY_STATEMENT,
        "reporting_environments": systems.REPORTING_ENVIRONMENTS,
        # Fixed, alphabetical order from the registry. Never sorted by any figure.
        "order": "alphabetical by name; never by any figure",
        "corpus": corpus_totals(country_payloads),
        "systems": entries,
    }


# --- the two cross-system artifacts of iteration 18 ------------------------------------------------

RECENT_EPISODES = 40
RECOVERY_MEDIAN_MIN_N = 5     # a prominent summary needs at least this many cases
RECOVERY_RANGE_MIN_N = 3      # below this, cases are listed and no statistic is computed


def _days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def _names(names):
    """Names, alphabetical, as one phrase: "A", "A and B", "A, B and C"."""
    names = sorted(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def precision_statement(names_by_system, aggregating=False, events_by_system=None):
    """Where these systems place a record, read from each system's own precision policy, and what
    their served attack records actually carry, read from the records themselves.

    "First-level region at most" alone was true and misleading beside systems that place an attack
    record for the country only (iteration 19) while Saudi Arabia keeps first-level region for
    attack records under the iteration-20 owner decision (option B). The sentence says which is
    which, by name and never by a count of systems, and changes when a policy changes. In an
    aggregating list (`aggregating`) a campaign-covered record is the country's whatever its own
    system records (`recent_evidence`), and the sentence says that too.

    Release closure round 3 (NS-3): the round-2 sentence opened with "never finer than first-level
    region" and then said some pages publish "facility detail", and it named Canada, China, India
    and the United States as publishing attack records although none serves one. A policy that
    allows something is not a page that shows it: whether a system "publishes attack records", and
    with what detail, is read from its served events (`events_by_system`, sid -> events), never
    from the policy alone."""
    events_by_system = events_by_system or {}

    def policy_of(sid):
        # A system that states no policy places every record by first-level region at most, the
        # rule gulf_context.py also reads ("attack_records_placed").
        path = SYSTEMS_CURATED / sid / "system.json"
        return ((read_json(path).get("geography") or {}).get("precision_policy") or {}) if path.exists() else {}
    policy = {sid: policy_of(sid) for sid in names_by_system}
    name = names_by_system.get
    every = [name(s) for s, p in policy.items() if p.get("other") == "country"]
    attacks = [name(s) for s, p in policy.items() if p.get("kinetic") == "country" and p.get("other") != "country"]
    regional = [s for s, p in policy.items() if p.get("kinetic") != "country"]
    out = ["Each country's own policy sets where its records are placed."]
    if attacks:
        out.append(f"A kinetic-attack or physical-sabotage record is placed for the country only in {_names(attacks)}; "
                   "their other records are placed by first-level region at most.")
    if every:
        out.append(f"{_names(every)} places every record for the country only.")
    # Regional-policy systems, split by what their served records do. Grouped by the exact detail
    # served, so two systems are named together only when the same words are true of both.
    publishing, silent = {}, []
    for sid in regional:
        hits = [e for e in events_by_system.get(sid) or [] if e.get("cause") in KINETIC_CAUSES]
        if not hits:
            silent.append(name(sid))
            continue
        detail = [w for w, present in (("first-level region", any(e.get("region_code") for e in hits)),
                                       ("facility detail", any(e.get("facility_name") for e in hits))) if present]
        # "Under the project's current decision" only where the records are campaign-covered: the
        # iteration-20 decision (option B) is about publishing those, not about attack records at large.
        covered = any(e.get("publication") for e in hits)
        publishing.setdefault((tuple(detail), covered), []).append(name(sid))
    for (detail, covered), names in sorted(publishing.items(), key=lambda kv: sorted(kv[1])):
        with_ = f" with {' and '.join(detail)}" if detail else " for the country only"
        under = " under the project's current decision" if covered else ""
        own = "the country's own page publishes" if len(names) == 1 else "each country's own page publishes"
        out.append(f"In {_names(names)}, {own} attack records{with_}{under}.")
    if silent:
        verb = "serves" if len(silent) == 1 else "serve"
        # "Kinetic-attack or physical-sabotage" (UX-03 review): these systems may serve a cyber
        # record, which is not what this sentence counts.
        out.append(f"{_names(silent)} {verb} no kinetic-attack or physical-sabotage record; records there are placed by "
                   "first-level region at most.")
    if aggregating:
        out.append("In this list, a record covered by the campaign policy is shown for the country only, whatever "
                   "its own system records.")
    return " ".join(out)


def recent_evidence(all_events, scope="The country systems.", regional=False, restricted=frozenset()):
    """The most recent qualifying episodes across the given country systems, newest first.

    A chronological list and nothing else: no severity sort, no impact order, no count per
    country. An active campaign's record names its class and date only, and carries no effect
    text at all, so this cannot become a running tally of what an attack campaign achieved. The
    theatre is not included: its record has its own page and embargo.

    Iteration 20 (Saudi harmonisation, option B). Every list that sets records side by side is an
    aggregating surface. In it a campaign-covered record is the country's ("National") whatever its
    own system records, and its row key replaces an id that may name the facility. Records of a
    system under the campaign policy (`restricted`) carry no effect text here, so a run of them
    cannot be read as a series of megawatts lost (D-25); the country page gives the effect.
    """
    labels = {**ASSET_CLASSES, **TAXONOMY_EXTENSIONS["asset_classes"]}
    causes = {**DISRUPTION_CAUSES, **TAXONOMY_EXTENSIONS["causes"]}
    items = []
    for sid, (name, events, episodes) in all_events.items():
        by_id = {e["event_id"]: e for e in events}
        for ep in episodes:
            members = [by_id[x] for x in ep["event_ids"] if x in by_id]
            if not members:
                continue
            first = members[0]
            # A regional list puts several countries' records in one date order. In it a
            # campaign-covered record is the country's, whatever its own system records: one
            # system's finer placement must not be what the list is read for.
            rows = [{"date": m["date"], "date_precision": m["date_precision"],
                     "region": "National" if m.get("publication")
                     else m.get("region_name") or ("Multiple regions" if m["regions_affected"] else "National"),
                     "effect": None if m.get("publication") or sid in restricted else m.get("effect"),
                     "effect_on_country_page": sid in restricted and not m.get("publication"),
                     "withheld": bool(m.get("publication"))} for m in members]
            covered = any(m.get("publication") for m in members)
            items.append({
                "system_id": sid, "country": name, "episode_id": ep["episode_id"], "covered": covered,
                "episode_name": ep["name"] if ep["records"] > 1 and not covered else None, "basis": ep["basis"],
                "records": ep["records"], "first_date": ep["first_date"], "last_date": ep["last_date"],
                "date_precision": first["date_precision"],
                "classes": sorted({labels.get(m["asset_class"], m["asset_class"]) for m in members}),
                "causes": sorted({causes.get(m["cause"], m["cause"]) for m in members}),
                "members": rows[:8], "more_members": max(0, len(rows) - 8),
            })
    items.sort(key=lambda x: (x["last_date"], x["system_id"], x["episode_id"]), reverse=True)
    items = items[:RECENT_EPISODES]
    for n, item in enumerate(items):
        # Older systems' ids name the facility and the effect ("...-refinery-shutdown"). The
        # regional payload says it has no facility information, so its rows carry a row key only;
        # since iteration 20 so does any campaign-covered row in any list.
        if regional or item.pop("covered"):
            item["episode_id"] = f"{item['system_id']}-row-{n + 1:02d}"
        item.pop("covered", None)
    return {
        "order": "newest first; never by size or severity",
        # Never a count of systems typed here: it said "five" for a list of twelve (iteration 19).
        "scope": f"{scope} Qualifying records only, grouped by episode. {precision_statement({sid: v[0] for sid, v in all_events.items()}, aggregating=True, events_by_system={sid: v[1] for sid, v in all_events.items()})}",
        "note": ("What was publicly reported, found and reviewed: counts here are not rates of disruption and "
                 "are not comparable between countries. Events can date back to 2022, but systematic research "
                 "for these systems began in 2026, so older records were found later, not monitored as they happened."),
        "episodes": items,
    }


COMPLETED_RECOVERY_KINDS = ("full_restart", "service_restored")
REPORT_DATE_ONLY = re.compile(r"report date|article date|announcement date|publication date", re.I)


def recovery_by_class(all_events):
    """Days to a report of completed recovery, by class and kind, across at least two countries.

    Completed kinds only: a partial report's date is when someone wrote down that restoration was
    under way, so a duration from it says nothing about how long recovery took. Dates that are only
    the date of a report are left out for the same reason. A class seen in one country is not
    emitted, because a row drawn from one country identifies that country, and a recovery figure by
    country is the comparison the data cannot support (iteration 18, analytic red team)."""
    cases, systems_in = {}, {}
    labels = {**ASSET_CLASSES, **TAXONOMY_EXTENSIONS["asset_classes"]}
    for sid, (_, events, _) in all_events.items():
        for e in events:
            r = e["recovery"]
            if r["research_status"] != "EVIDENCE_FOUND" or r["kind"] not in COMPLETED_RECOVERY_KINDS or not r["date"]:
                continue
            if e["date_precision"] != "day" or REPORT_DATE_ONLY.search(r.get("evidence") or ""):
                continue
            d = _days(e["date"], r["date"])
            if d >= 0:
                key = (e["asset_class"], r["kind"])
                cases.setdefault(key, []).append(d)
                systems_in.setdefault(key, set()).add(sid)
    out = []
    withheld = 0
    for (cls, kind), days in sorted(cases.items()):
        if len(systems_in[(cls, kind)]) < 2:
            withheld += 1
            continue
        days = sorted(days)
        row = {"class": cls, "class_label": labels.get(cls, cls), "kind": kind, "n": len(days)}
        if len(days) < RECOVERY_RANGE_MIN_N:
            row["cases_days"] = days
        else:
            row["range_days"] = [days[0], days[-1]]
            if len(days) >= RECOVERY_MEDIAN_MIN_N:
                mid = len(days) // 2
                row["median_days"] = days[mid] if len(days) % 2 else (days[mid - 1] + days[mid]) / 2
        out.append(row)
    return {"rows": out, "single_country_groups_not_shown": withheld,
            "note": ("Days from the event to a dated report that recovery was complete. Partial restorations and dates that "
                     "are only the date of a report are left out, as is any group seen in just one country. Fewer than three "
                     "cases are listed, three or four give a range, five or more a median. These describe what was reported "
                     "and are not a forecast or a country comparison.")}


def data_quality(country_payloads, all_events, context):
    """Research process and data vintage across the systems, in fixed alphabetical order.

    Research-process status may sit side by side; disruption counts may not. So this file holds
    lane states and source dates and no event, record or episode count per country.
    """
    rows = []
    for sid in systems.COUNTRY_SYSTEMS:
        p = country_payloads[sid]
        passes = [x for x in p["research_log"]["passes"] if x["kind"] == "systematic"]
        newest = max(enumerate(passes), key=lambda ix: (ix[1]["date"], ix[0]))[1] if passes else None
        lanes = []
        for l in (newest or {}).get("lanes") or []:
            lanes.append({k: l.get(k) for k in ("lane", "source_family", "execution", "source_window", "covered_through",
                                                "languages_required", "languages_executed", "limitation")}
                         | {"state": lane_summary_state(l)})
        used = [s for s in p["sources"] if _in_use(s)]
        rows.append({
            "system_id": sid, "name": p["name"],
            "reporting_environment": p["reporting_environment"],
            "last_systematic_pass": newest["date"] if newest else None,
            "first_systematic_pass": p["research_freshness"]["first_systematic_pass"],
            "lane_states": p["research_freshness"]["lane_states"],
            "lanes": lanes,
            "source_families": p["source_families"]["labels"],
            "sources_checked": [{"name": s["name"], "last_checked": s.get("last_checked"),
                                 "stale_after_days": s.get("stale_after_days")} for s in used],
        })
    return {
        "note": ("Process and vintage only. No disruption count, score or rank appears here, because reporting "
                 "environments differ too much for those to be compared between countries."),
        "context_vintage": {"source": context["source"]["name"], "url": context["source"]["url"],
                            "release": context["source"]["release"], "retrieved": context["source"]["retrieved"],
                            "comparison_year": context["comparison_year"], "update_cadence": context["source"]["update_cadence"],
                            "countries": len(context["countries"]),
                            "note": "National energy statistics. Separate from how recently each country's incident record was researched."},
        "systems": rows,
        "recovery_by_class": recovery_by_class(all_events),
    }


def build(theatre_snapshot):
    as_of = theatre_snapshot["as_of"]
    admin1, admin0 = load_admin1(), load_admin0()
    payloads = {sid: build_system(sid, admin1, admin0, as_of) for sid in systems.COUNTRY_SYSTEMS}
    (outputs.processed() / "global").mkdir(parents=True, exist_ok=True)
    world = build_world(admin1, admin0)
    write_json(outputs.processed() / "global" / "world.geojson", world)
    states = load_campaigns().get("system_states") or {}
    restricted = frozenset(sid for sid in systems.COUNTRY_SYSTEMS if (states.get(sid) or {}).get("state") in RESTRICTING_STATES)
    context = global_context.build(world, restricted=restricted)
    all_events = {}
    for sid in systems.COUNTRY_SYSTEMS:
        ev = read_json(outputs.processed() / systems.root(sid) / "events.json")
        all_events[sid] = (payloads[sid]["name"], ev["events"], ev["episodes"])
    if LINK_HEALTH.exists():
        # Judged against the curated records, the ones the import let through: a historical rebuild
        # leaves out records dated after its as-of, which are still published today.
        curated = {sid: (None, read_json(SYSTEMS_CURATED / sid / "events.json")["events"], None)
                   for sid in systems.COUNTRY_SYSTEMS}
        problems = link_health_problems(read_json(LINK_HEALTH), curated)
        if problems:
            raise ValueError("; ".join(problems))
    restricted = frozenset(sid for sid, p in payloads.items() if (p["campaign_state"] or {}).get("state") in RESTRICTING_STATES)
    write_json(outputs.processed() / "global" / "recent_evidence.json", recent_evidence(all_events, restricted=restricted))
    write_json(outputs.processed() / "global" / "data_quality.json", data_quality(payloads, all_events, context))
    gulf = gulf_context.build(context, payloads)
    members = set(systems.GROUPS[gulf_context.GROUP]["members"])
    # The group's own recent list: the cross-system one holds the newest 40 of every system, which
    # can leave a region with none.
    gulf["recent"] = recent_evidence({k: v for k, v in all_events.items() if k in members},
                                     scope="The Gulf country systems.", regional=True, restricted=restricted)
    write_json(outputs.processed() / gulf_context.OUTPUT, gulf)
    build_time = theatre_snapshot.get("build_time") or dt.datetime.now(dt.timezone.utc).isoformat()
    write_json(outputs.processed() / "global" / "manifest.json",
               build_manifest(payloads, theatre_snapshot, build_time), indent=2)
    return payloads


def write_impact_presence(presence):
    """Add the impact layer's presence list to the manifest (iteration 23). Written after the impact
    layer is built, because it is read from the served impact payload; the home page needs it to say
    "impact records available" without downloading that payload. Codes only, never a count."""
    path = outputs.processed() / "global" / "manifest.json"
    manifest = read_json(path)
    manifest["impact_presence"] = presence
    write_json(path, manifest, indent=2)
