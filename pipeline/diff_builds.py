"""Build-to-build change ledger (iteration 11 §7-§10, addendum §2-§7).

THE PROBLEM THIS SOLVES. The index moves between builds for reasons that are not alike, and the
dashboard has until now shown only the movement. A reader watching ESDI fall from 18.5 to 17.3
cannot tell whether refineries were repaired, whether a source was corrected, whether an event
was withdrawn, or whether nothing at all happened in the world and modelled impairment simply
aged. Those are four different facts and only one of them is news.

FOUR NATURES:

    world             something happened in the world and was reported
    data              the record changed, the world did not — a correction, a withdrawal, a
                      historical event or a historical restoration added by later research
    time_progression  no input changed; only the evaluation date moved
    methodology       we changed how we measure

`time_progression` rather than `decay` on purpose. Decay names a direction, and a comparison run
backwards — a current build against an earlier-dated one — makes the same mechanism raise the
index. Direction lives in `as_of_direction`, which the production path requires to be forward.

EFFECTIVE DATE IS NOT DISCOVERY DATE (addendum §7). A strike that happened yesterday and was
reported today is world news. The same strike from four months ago, added today because research
found it, is a change to the record — the world did not change, our account of it did. The cut is
principled rather than a tuned constant: an event dated at or after the PREVIOUS build's as_of
happened since we last looked; anything earlier predates our last look and we simply did not have
it. The same rule applies to recovery evidence, so "evidence arrived this build" is never
rendered as "restored this build".

WHERE THE BASELINE COMES FROM. `pipeline/lineage.py` — an immutable commit, never the mutable
worktree. See that module for why.

HOW THE INDEX DELTA IS ATTRIBUTED, AND WHERE THAT STOPS BEING EXACT. Both builds emit a
decomposition that reconciles to their published index exactly, so the per-sector index-point
deltas sum to the headline delta exactly. That much is arithmetic, not inference.

Below the sector it is not exact, and the ledger says so rather than presenting a tidy
attribution it cannot support: a capped sector absorbs facility changes, a changed denominator
re-scales every facility at once, and a methodology change moves everything simultaneously.

METHODOLOGY CHANGES ARE NOT DECOMPOSABLE HERE (addendum §5). Separating a methodology change from
a data change would need a four-corner replay — old data under old methodology, new data under
old methodology, and so on — which requires executing the previous build's scoring code
deterministically. This pipeline cannot do that. So when the methodology fingerprint moves, the
ledger sets `attribution_separable = false` and says the movement is not separable, rather than
manufacturing an exact split it has no basis for.
"""

import datetime as dt
import json

from pipeline import build_manifest

# The categories the ledger can report, and the nature each defaults to. Keeping them in one
# closed list means a new kind of change is a deliberate addition rather than an unlabelled row
# appearing in the UI. Some categories are re-natured per row (see EFFECTIVE DATE above).
CATEGORIES = {
    "incident_added": "world",
    "incident_removed": "data",
    "incident_revised": "data",
    "source_added": "data",
    # An address swapped for another on the same record, and an address dropped (iteration 24).
    "source_replaced": "data",
    "source_removed": "data",
    # A cited address kept, with its date, publisher or title corrected (iteration 24 fix round).
    "source_revised": "data",
    "recovery_evidence_added": "world",
    # Evidence an active-campaign policy no longer shows (iteration 17). One aggregate row, never
    # per facility: naming the facility would say whose status is current enough to withhold.
    "recovery_withheld_campaign_policy": "methodology",
    "recovery_status_changed": "world",
    "asset_added": "data",
    "asset_capacity_revised": "data",
    "denominator_changed": "methodology",
    "methodology_changed": "methodology",
    # The code the index is computed by moved (iteration 24, M-09): possibly a methodology change
    # that no scoring.json edit shows, possibly only the explanation text. It is natured
    # `methodology` because only that keeps the movement from being called time decay or data, and
    # readers are shown it under its own heading, which says the measurement change is unknown.
    "scoring_code_changed": "methodology",
    "coverage_changed": "data",
    # Fingerprint-derived: these catch changes the emitted payloads cannot reveal on their own.
    "asset_inventory_changed": "data",
    "denominator_inputs_changed": "methodology",
    "source_refresh": "data",
    "pipeline_registry_changed": "data",
    "recovery_corpus_changed": "data",
    "incident_corpus_changed": "data",
}

NATURES = ("world", "data", "time_progression", "methodology")

# How a row relates to the world's timeline versus the record's.
RECORD_CLASSES = (
    "current_event",              # happened since the last build
    "historical_record_added",    # predates the last build; research found it
    "historical_evidence_added",  # evidence arriving now about an older restoration
    "correction",                 # what we assert changed
    "withdrawal",                 # we stopped asserting it
    "input_change",               # an input fingerprint moved
)

# Fingerprint group -> the category its movement is reported as.
GROUP_CATEGORY = {
    "incident_corpus": "incident_corpus_changed",
    "recovery_corpus": "recovery_corpus_changed",
    "asset_inventory": "asset_inventory_changed",
    "denominator_inputs": "denominator_inputs_changed",
    "methodology": "methodology_changed",
    "pipeline_registry": "pipeline_registry_changed",
    "source_snapshots": "source_refresh",
    "scoring_code": "scoring_code_changed",
}

# Groups whose movement changes the measurement itself, so no exact attribution survives it.
MEASUREMENT_GROUPS = ("methodology", "scoring_code")

# Ledger rows that cannot move the index on their own (iteration 24 red team, AN-01). A citation's
# address, date, publisher or title is not read by the scorer: build_index reads an event's
# `confidence`, and a change to it is its own `incident_revised` row. An index that moved beside
# only these rows moved for another reason, usually time decay, and the ledger must not leave the
# reader to infer that the corrections moved it.
INDEX_INERT_CATEGORIES = ("source_added", "source_replaced", "source_removed", "source_revised")
# An edited input file adds nothing beside the published rows it explains (whats_new.EXPLAINED_BY):
# a corpus fingerprint moved by a citation correction is that correction arriving.
_EXPLAINED_INPUT_ROWS = ("incident_corpus_changed",)


def changes_enter_index(changes):
    """False when there are changes and none of them can move the index; True when one can; None
    when there are none. Pure, so What's New and the build ledger read one rule."""
    if not changes:
        return None
    cats = {c["category"] for c in changes}
    inert = set(INDEX_INERT_CATEGORIES)
    explained = bool(cats & inert)
    return not all(c in inert or (explained and c in _EXPLAINED_INPUT_ROWS) for c in cats)


# Said wherever the index moved beside changes that cannot move it (What's New, the ribbon's chip
# title, the Inspector), so they cannot drift apart.
INERT_CHANGES_NOTE = ("None of these changes enters the index. The index also moved; this comparison does not "
                      "separate how much of that movement is time decay.")

# The previous build fingerprinted its inputs differently (or not at all), so whether the scoring
# code, the method or any input changed cannot be established. Separability is then unknown, and
# unknown is never served as "separable" (iteration 24 red team, PV-03).
NOT_COMPARABLE_REASON = (
    "The two builds' input fingerprints cannot be compared (one build lacks a group the other has, or "
    "they were made differently), so whether the methodology, the code that computes the index or "
    "any input changed between them is not established. ")

# What a moved fingerprint group says, where "the X inputs changed" would say more than is known.
# The incident group is hashed by what the build parsed from its live pages (build_manifest), so
# its row means the curated incident file or the parsed tables changed: not merely that a page
# was re-read. Neither row is itself a changed published record; any such change has its own row.
GROUP_DETAIL = {
    "incident_corpus": ("the curated incident file, or what the build parsed from its source tables, "
                        "changed between these builds"),
    "recovery_corpus": "the curated recovery or effect files changed between these builds",
    # The group hashes every module build_index imports, explain.py's wording included, so a move
    # says the code changed, never that the measurement did (iteration 24 fix round).
    "scoring_code": ("the code that computes the index, or the code beside it that explains it, changed "
                     "between these builds (comments and docstrings aside); whether any published number "
                     "moved because of it is not established"),
}


def _r(x, n=2):
    return round(x + 0.0, n)


# Rounding can leave a hundredth between the sector rows and the headline. Anything larger means
# the rows are not the whole story and the reader should be told rather than shown a clean sum.
EXACT_TOLERANCE_HUNDREDTHS = 2


def within_rounding(a, b):
    """True when two already-2-dp figures differ by no more than the rounding tolerance.

    Compared in integer hundredths on purpose. `abs(a - b) <= 0.02` is wrong on binary floats:
    abs(-4.26 - -4.28) is 0.020000000000000462, so a residual of exactly the tolerance fails. That
    expression set the published `exact` flag AND was mirrored in the test, so one build in about
    sixty would both publish a FALSE "not exact" to the reader and go red in CI — and a red test
    blocks the daily refresh commit, which is how production froze for eleven days in September.
    """
    return abs(round(a * 100) - round(b * 100)) <= EXACT_TOLERANCE_HUNDREDTHS


def _by_id(rows, key):
    return {r[key]: r for r in rows if r.get(key)}


# Fields whose change is a substantive revision of what we assert about an event. Deliberately
# not every field: a re-ordered source list or a regenerated note is not a revision, and a ledger
# that reported those would bury the real ones.
INCIDENT_TRACKED = (
    "date", "date_start", "date_end", "date_precision", "cause", "attribution",
    "attribution_confidence", "confidence", "status", "asset_id", "region_code",
    "capacity_affected_mw", "capacity_affected_mtpa", "capacity_affected_pct",
    "conflicting_reports",
)


def _as_day(raw):
    """Month precision anchors to day 01, exactly as the scorer does."""
    return dt.date.fromisoformat(raw if len(raw) == 10 else raw + "-01")


def _is_new_in_world(effective_date, previous_as_of):
    """Did this happen since we last looked?

    No tuned window: the previous build's as_of IS the last moment we had a view of the world.
    Anything dated at or after it is new; anything earlier is a gap in the record we have just
    filled. When we cannot tell, the answer is no — claiming a world event needs positive
    evidence, and the failure mode of guessing wrong is announcing something that did not happen.
    """
    if not effective_date or not previous_as_of:
        return False
    # ONE date rule, the same one the scorer uses. String comparison looked equivalent and is
    # not: a month-precision "2023-05" sorts BEFORE "2023-05-01" as text, while every other
    # module anchors it TO "2023-05-01" and calls them equal. The same "two rules for one
    # concept" bug already cost this project seven silently dropped events elsewhere.
    try:
        return _as_day(effective_date) >= _as_day(previous_as_of)
    except ValueError:
        return False


def _incident_changes(prev, curr, previous_as_of):
    out = []
    p = _by_id(prev, "incident_id")
    c = _by_id(curr, "incident_id")

    for iid in sorted(set(c) - set(p)):
        i = c[iid]
        date = i.get("date")
        current = _is_new_in_world(date, previous_as_of)
        out.append({
            "category": "incident_added",
            "nature": "world" if current else "data",
            "record_class": "current_event" if current else "historical_record_added",
            "id": iid,
            "asset_id": i.get("asset_id"),
            "label": f"{i.get('asset_name') or i.get('asset_id')} — {i.get('cause')}",
            "effective_date": date,
            "first_seen_as_of": None,   # filled in by diff(), which knows the build's own as_of
            "date": date,
            "detail": (
                f"new event dated {date}, confidence {i.get('confidence')}" if current else
                f"event dated {date} added to the record now; it predates the previous build "
                f"({previous_as_of}), so this is research catching up, not a new occurrence"),
            "sources": len(i.get("sources") or []),
        })

    for iid in sorted(set(p) - set(c)):
        i = p[iid]
        out.append({
            "category": "incident_removed",
            "nature": "data",
            "record_class": "withdrawal",
            "id": iid,
            "asset_id": i.get("asset_id"),
            "label": f"{i.get('asset_name') or i.get('asset_id')} — {i.get('cause')}",
            "effective_date": i.get("date"),
            "date": i.get("date"),
            # A withdrawal is a statement about the record, never about the world. An event that
            # leaves the dataset was not un-happened; we stopped asserting it.
            "detail": "event no longer asserted by the dataset",
            "sources": len(i.get("sources") or []),
        })

    for iid in sorted(set(p) & set(c)):
        a, b = p[iid], c[iid]
        fields = [f for f in INCIDENT_TRACKED if a.get(f) != b.get(f)]
        if fields:
            out.append({
                "category": "incident_revised",
                "nature": "data",
                "record_class": "correction",
                "id": iid,
                "asset_id": b.get("asset_id"),
                "label": f"{b.get('asset_name') or b.get('asset_id')} — {b.get('cause')}",
                "effective_date": b.get("date"),
                "date": b.get("date"),
                "detail": "; ".join(f"{f}: {a.get(f)!r} -> {b.get(f)!r}" for f in fields),
                "fields": fields,
            })
        for row in _source_changes(a, b):
            out.append({
                **row,
                "nature": "data",
                "record_class": "correction",
                "id": iid,
                "asset_id": b.get("asset_id"),
                "label": f"{b.get('asset_name') or b.get('asset_id')}",
                "effective_date": b.get("date"),
                "date": b.get("date"),
            })
    return out


def _source_details(record):
    """Each cited address with what the record says about it (date, publisher, title, type), in a
    form that ignores the order of the list. A link check is about the address, not the record."""
    out = {}
    for s in record.get("sources") or []:
        if isinstance(s, dict) and s.get("url"):
            body = {k: v for k, v in s.items() if k not in ("url", "link_check")}
            out.setdefault(s["url"], []).append(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str))
    return {u: sorted(v) for u, v in out.items()}


def _source_changes(a, b):
    """How one record's citations moved: addresses added, removed or replaced, and the details of
    an address that stayed (its date, publisher or title) corrected.

    An address removed and another added on the same record is a replacement, not new evidence
    (iteration 24, DF-03): Urengoy's home-page citation swapped for the article it meant was served
    as "1 new source(s)". A removal alone used to be silent, and so did a citation whose date,
    publisher or title was corrected on the same address: the incident fingerprint then moved with
    no record row beside it, and What's New said "No published event record changed"."""
    old, new = _source_details(a), _source_details(b)
    added = [u for u in new if u not in old]
    removed = [u for u in old if u not in new]
    out = []
    if added and removed:
        out.append({"category": "source_replaced",
                    "detail": (f"{len(removed)} source address(es) replaced by {len(added)}: "
                               + ", ".join(added[:3])),
                    "urls": added, "removed_urls": removed})
    elif added:
        out.append({"category": "source_added",
                    "detail": f"{len(added)} new source(s): " + ", ".join(added[:3]),
                    "urls": added})
    elif removed:
        out.append({"category": "source_removed",
                    "detail": f"{len(removed)} source(s) no longer cited: " + ", ".join(removed[:3]),
                    "removed_urls": removed})
    revised = [u for u in new if u in old and new[u] != old[u]]
    if revised:
        # Which details moved, by name only (never the values): "date", "publisher", "title".
        fields = set()
        for u in revised:
            before = [json.loads(x) for x in old[u]]
            after = [json.loads(x) for x in new[u]]
            for key in {k for s in before + after for k in s}:
                if sorted(str(s.get(key)) for s in before) != sorted(str(s.get(key)) for s in after):
                    fields.add(key)
        fields = sorted(fields)
        out.append({"category": "source_revised",
                    "detail": (f"details of {len(revised)} cited source(s) corrected"
                               + (f" ({', '.join(fields)})" if fields else "") + ": " + ", ".join(revised[:3])),
                    "urls": revised, "fields": fields})
    return out


def _recovery_changes(prev_snap, curr_snap, previous_as_of):
    """Recovery movement, read from the live-disruption records rather than from the index.

    A status moving to `substantially_restored` because someone observed a restart TODAY is a
    world change. The same status arriving today on evidence about a restart three months ago is
    a change to the record. Labelling the second as world would tell a reader a plant came back
    this week when it came back in the spring.
    """
    out = []
    p = {d["asset_id"]: d for d in (prev_snap.get("live_disruptions") or [])}
    c = {d["asset_id"]: d for d in (curr_snap.get("live_disruptions") or [])}
    withheld = 0
    for aid in sorted(set(p) & set(c)):
        pr = (p[aid].get("recovery") or {})
        cr = (c[aid].get("recovery") or {})
        # A campaign disruption whose evidence the policy now holds back, but the previous build
        # showed: report it only as a count. The previous build's evidence is history already
        # published; the CHANGE is what would single the facility out.
        # The build puts the note on the disruption's recovery block (recovery.annotate_withheld).
        if (cr.get("publication_note") and pr.get("scoring_evidence_kind") not in (None, "modelled")
                and cr.get("scoring_evidence_kind") in (None, "modelled")):
            withheld += 1
            continue
        effective = cr.get("as_of") or cr.get("observed_date") or c[aid].get("latest")
        current = _is_new_in_world(effective, previous_as_of)
        base = {
            "id": aid,
            "asset_id": aid,
            "label": c[aid].get("name") or aid,
            "effective_date": effective,
            "date": effective,
            "nature": "world" if current else "data",
            "record_class": "current_event" if current else "historical_evidence_added",
        }
        if pr.get("recovery_status") != cr.get("recovery_status"):
            out.append({**base,
                        "category": "recovery_status_changed",
                        "detail": (
                            f"{pr.get('recovery_status')} -> {cr.get('recovery_status')}"
                            f" ({cr.get('scoring_evidence_kind') or 'evidence kind unstated'})"
                            + ("" if current else
                               f"; the evidence describes {effective}, before the previous build "
                               f"({previous_as_of}) — the record changed, not the facility"))})
        elif pr.get("scoring_evidence_kind") != cr.get("scoring_evidence_kind"):
            # Same status, better evidence for it. Worth reporting: an estimate becoming an
            # observation changes how much a reader should trust the same number.
            out.append({**base,
                        "category": "recovery_evidence_added",
                        "record_class": "historical_evidence_added" if not current
                        else "current_event",
                        "detail": f"evidence {pr.get('scoring_evidence_kind')} -> "
                                  f"{cr.get('scoring_evidence_kind')}"})
    if withheld:
        out.append({"category": "recovery_withheld_campaign_policy", "nature": "methodology",
                    "record_class": "correction", "id": "campaign-policy:withheld",
                    "asset_id": None, "label": "active-campaign publication policy",
                    "date": None, "effective_date": None,
                    "detail": (f"{withheld} facility recovery record(s) shown in the previous build "
                               "are no longer shown while the campaign is active; which ones is "
                               "not published (METHODOLOGY §12)")})
    return out


def _asset_changes(prev, curr):
    out = []
    p = _by_id(prev, "asset_id")
    c = _by_id(curr, "asset_id")
    for aid in sorted(set(c) - set(p)):
        a = c[aid]
        out.append({
            "category": "asset_added", "nature": "data", "record_class": "correction",
            "id": aid, "asset_id": aid, "label": a.get("name") or aid,
            "date": None, "effective_date": None,
            "detail": f"{a.get('asset_class')} added to the inventory",
        })
    for aid in sorted(set(p) & set(c)):
        a, b = p[aid], c[aid]
        moved = [f for f in ("capacity_mw", "capacity_mtpa", "capacity_bcm_y")
                 if a.get(f) != b.get(f)]
        if moved:
            out.append({
                "category": "asset_capacity_revised", "nature": "data",
                "record_class": "correction", "id": aid, "asset_id": aid,
                "label": b.get("name") or aid, "date": None, "effective_date": None,
                "detail": "; ".join(f"{f}: {a.get(f)} -> {b.get(f)}" for f in moved),
            })
    return out


def _denominator_changes(prev_snap, curr_snap):
    out = []
    pd = prev_snap.get("denominators") or {}
    cd = curr_snap.get("denominators") or {}
    for k in sorted(set(pd) | set(cd)):
        if pd.get(k) != cd.get(k):
            out.append({
                "category": "denominator_changed", "nature": "methodology",
                "record_class": "input_change", "id": k, "asset_id": None, "label": k,
                "date": None, "effective_date": None,
                "detail": f"{pd.get(k)} -> {cd.get(k)}",
                # A denominator move re-scales every facility in that sector simultaneously.
                # Nothing below the sector can be attributed to a single facility afterwards.
                "rescales_sector": True,
            })
    return out


def _coverage_changes(prev_snap, curr_snap):
    pc = prev_snap.get("coverage") or {}
    cc = curr_snap.get("coverage") or {}
    if not pc or not cc:
        return []
    fields = ("enumerated_in_this_dataset", "reported_total_strikes", "total_events_all_sectors")
    moved = [f for f in fields if pc.get(f) != cc.get(f)]
    if not moved:
        return []
    return [{
        "category": "coverage_changed", "nature": "data", "record_class": "correction",
        "id": "coverage", "asset_id": None, "label": "Benchmark coverage",
        "date": None, "effective_date": None,
        "detail": "; ".join(f"{f}: {pc.get(f)} -> {cc.get(f)}" for f in moved),
    }]


def _methodology_changes(prev_snap, curr_snap):
    """Weights and the saturation constant, read from what each build published about itself."""
    out = []
    pw = (prev_snap.get("explanations") or {}).get("headline", {}).get("nominal_weights") or {}
    cw = (curr_snap.get("explanations") or {}).get("headline", {}).get("nominal_weights") or {}
    # Both sides must actually publish their weights. A baseline that predates the explanation
    # emitter has none, and diffing present-against-absent would report every sector weight as
    # changed on the first build after the emitter shipped — a methodology change that never
    # happened, which would then mark the whole transition non-separable.
    comparable_weights = bool(pw) and bool(cw)
    for s in sorted(set(pw) | set(cw)) if comparable_weights else ():
        if pw.get(s) != cw.get(s):
            out.append({
                "category": "methodology_changed", "nature": "methodology",
                "record_class": "input_change", "id": f"weight:{s}", "asset_id": None,
                "label": f"{s} weight", "date": None, "effective_date": None,
                "detail": f"{pw.get(s)} -> {cw.get(s)}", "rescales_sector": True,
            })
    ps = (prev_snap.get("transmission_sensitivity") or {}).get("saturation_constant")
    cs = (curr_snap.get("transmission_sensitivity") or {}).get("saturation_constant")
    if ps != cs and (ps is not None or cs is not None):
        out.append({
            "category": "methodology_changed", "nature": "methodology",
            "record_class": "input_change", "id": "transmission_saturation", "asset_id": None,
            "label": "Transmission saturation constant", "date": None, "effective_date": None,
            "detail": f"{ps} -> {cs}", "rescales_sector": True,
        })
    return out


def _fingerprint_changes(prev_snap, curr_snap):
    """Input-group movement the emitted payloads cannot reveal on their own.

    A vendor snapshot can be refreshed, or the pipeline registry edited, without moving a single
    published number. Reporting nothing in that case would be wrong: the build IS different, and
    an analyst asking "why did this rebuild" deserves the real answer.
    """
    changed, comparable = build_manifest.compare(
        prev_snap.get("build_inputs"), curr_snap.get("build_inputs"))
    if not comparable:
        return [], False, changed
    out = []
    for group in changed:
        if group == "schema_version":
            continue
        category = GROUP_CATEGORY.get(group)
        if not category:
            continue
        out.append({
            "category": category,
            "nature": CATEGORIES[category],
            "record_class": "input_change",
            "id": f"inputs:{group}",
            "asset_id": None,
            "label": group.replace("_", " "),
            "date": None,
            "effective_date": None,
            "detail": GROUP_DETAIL.get(group, f"the {group.replace('_', ' ')} inputs changed between these builds"),
            # Not for scoring_code: a moved code fingerprint does not establish that any sector was
            # re-scaled (it moves on an edit to the explanation text as well).
            "rescales_sector": group in ("methodology", "denominator_inputs"),
        })
    return out, True, changed


def _r_or_none(x):
    return None if x is None else _r(x)


def _headline_points(contribution):
    """What one sector added to the headline, for the delta arithmetic.

    An excluded sector adds nothing to the composite. Since iteration 24 its contribution row
    says so with null points (it used to say 0.0), and a build with no row for the sector says
    the same. Both are an exact 0.0 in the ARITHMETIC, by name, so a build published before the
    change and one after it differ by nothing here: the representation changed, the index did
    not (AB-05). The display fields keep the null.
    """
    if not contribution or not contribution.get("included", True):
        return 0.0
    pts = contribution.get("index_points")
    if pts is None:
        raise ValueError(f"included sector {contribution.get('sector')} carries no index points")
    return pts


def _facility_points(facility):
    """A facility's sector points for the delta arithmetic, or 0.0 where it adds nothing.

    A facility the index cannot measure (no capacity figure, or an unscored sector) carries null
    points since iteration 24 (it used to carry 0.0). It added nothing to the sector either way,
    so in the arithmetic it is 0.0, explicitly; a facility absent from a build is the same.
    """
    if not facility:
        return 0.0
    pts = facility.get("sector_points")
    return 0.0 if pts is None else pts


def _sector_attribution(prev_snap, curr_snap, rescaled_sectors):
    """Per-sector index-point deltas, which sum to the headline delta exactly.

    This is the only layer of the attribution that is arithmetic rather than inference, and it is
    exact because both builds' decompositions reconcile to their own published index.
    """
    pe = (prev_snap.get("explanations") or {}).get("headline")
    ce = (curr_snap.get("explanations") or {}).get("headline")
    if not pe or not ce:
        return None

    pc = {c["sector"]: c for c in pe["contributions"]}
    cc = {c["sector"]: c for c in ce["contributions"]}
    rows = []
    # Ties broken by sector name: set order varies between runs, and a reordered ledger read as a
    # substantive change to the refresh's change detector (operations red team).
    for s in sorted(set(pc) | set(cc), key=lambda x: (-abs(
            _headline_points(cc.get(x)) - _headline_points(pc.get(x))), x)):
        before = _headline_points(pc.get(s))
        after = _headline_points(cc.get(s))
        if before == 0.0 and after == 0.0:
            continue
        rows.append({
            "sector": s,
            "index_points_before": _r(before),
            "index_points_after": _r(after),
            "delta": _r(after - before),
            "sector_value_before": _r_or_none((pc.get(s) or {}).get("sector_value")),
            "sector_value_after": _r_or_none((cc.get(s) or {}).get("sector_value")),
            "weight_changed": (pc.get(s, {}).get("effective_weight")
                               != cc.get(s, {}).get("effective_weight")),
            "rescaled": s in rescaled_sectors,
        })

    total = _r(sum(r["delta"] for r in rows))
    headline = _r(ce["value"] - pe["value"])
    return {
        "rows": rows,
        "sum_of_sector_deltas": total,
        "headline_delta": headline,
        "exact": within_rounding(total, headline),
    }


def _facility_attribution(prev_snap, curr_snap, rescaled_sectors, separable, comparable=True):
    """Where inside each sector the movement sits — an account, not a decomposition.

    Facility deltas do not have to sum to the sector delta: a capped sector absorbs them, a
    changed denominator re-scales them all, and a weight change moves the sector without any
    facility moving at all. Each row therefore carries whether its own sector's arithmetic was
    exact, and a methodology change makes every row non-attributable at once.
    """
    ps = (prev_snap.get("explanations") or {}).get("sectors") or {}
    cs = (curr_snap.get("explanations") or {}).get("sectors") or {}
    # A baseline that publishes no decomposition cannot be differed at facility level. Treating
    # its absence as an empty contributor list would mark every facility in the current build as
    # having just ENTERED — a fabricated story about a build that simply could not report them.
    if not ps or not cs:
        return []
    rows = []
    for sector in sorted(set(ps) | set(cs)):
        pf = {f["asset_id"]: f for f in (ps.get(sector, {}).get("contributing") or [])}
        cf = {f["asset_id"]: f for f in (cs.get(sector, {}).get("contributing") or [])}
        capped = (cs.get(sector, {}).get("value") or 0) >= 100.0
        for aid in set(pf) | set(cf):
            before = _facility_points(pf.get(aid))
            after = _facility_points(cf.get(aid))
            if abs(after - before) < 0.005:
                continue
            src = cf.get(aid) or pf.get(aid)
            reason = (
                "the two builds' input fingerprints cannot be compared, so whether the measurement "
                "changed is not established; data and methodology effects are not separable"
                if not separable and not comparable else
                "the measurement itself changed between these builds; data and methodology "
                "effects are not separable" if not separable else
                "sector denominator or weight changed; this facility's movement is not its own"
                if sector in rescaled_sectors else
                "sector is at its 100% cap; facility movement may not reach the index"
                if capped else None)
            rows.append({
                "sector": sector,
                "asset_id": aid,
                "name": src.get("name"),
                # Shown as null where the facility was in that build but could not be measured
                # (no capacity figure), so a plant gaining one reads "not measured -> 0.5", not
                # "0.000 -> 0.5". The delta above is the index arithmetic either way.
                "sector_points_before": (None if aid in pf and pf[aid].get("sector_points") is None
                                         else _r(before, 3)),
                "sector_points_after": (None if aid in cf and cf[aid].get("sector_points") is None
                                        else _r(after, 3)),
                "delta": _r(after - before, 3),
                "entered": aid not in pf,
                "left": aid not in cf,
                "attribution_exact": reason is None,
                "non_additive_reason": reason,
            })
    # asset_id breaks ties: the rows come from a set, whose order changes with Python's per-process
    # hash seed, so two runs of identical data emitted equal-delta facilities in different orders
    # and a same-day rerun read as a substantive change (iteration 21 refresh simulation).
    rows.sort(key=lambda r: (-abs(r["delta"]), r["sector"], r["asset_id"]))
    return rows


def diff(prev_snap, curr_snap, prev_incidents, curr_incidents, prev_assets, curr_assets,
         lineage=None):
    """Compare two builds. Pure: takes parsed payloads, returns the ledger."""
    previous_as_of = prev_snap.get("as_of")
    current_as_of = curr_snap.get("as_of")

    changes = []
    changes += _incident_changes(prev_incidents, curr_incidents, previous_as_of)
    changes += _recovery_changes(prev_snap, curr_snap, previous_as_of)
    changes += _asset_changes(prev_assets, curr_assets)
    denominator = _denominator_changes(prev_snap, curr_snap)
    methodology = _methodology_changes(prev_snap, curr_snap)
    changes += denominator + methodology
    changes += _coverage_changes(prev_snap, curr_snap)
    fingerprint_rows, fingerprints_comparable, changed_groups = _fingerprint_changes(
        prev_snap, curr_snap)
    changes += fingerprint_rows

    for c in changes:
        assert c["category"] in CATEGORIES, c["category"]
        assert c["nature"] in NATURES, c["nature"]
        assert c.get("record_class") in RECORD_CLASSES, c.get("record_class")
        # setdefault would leave the explicit None that _incident_changes wrote.
        if c.get("first_seen_as_of") is None:
            c["first_seen_as_of"] = current_as_of

    # Sectors whose internal arithmetic was re-scaled by something above the facility level.
    rescaled = set()
    for c in denominator:
        for s in ("refining", "oil_logistics", "electric_generation", "transmission"):
            if c["id"].startswith(s):
                rescaled.add(s)
    for c in methodology:
        if c["id"].startswith("weight:"):
            rescaled.add(c["id"].split(":", 1)[1])
        if c["id"] == "transmission_saturation":
            rescaled.add("transmission")

    # A methodology change makes the whole transition non-separable (addendum §5): telling data
    # effects from measurement effects would need a replay of the old scoring code, which this
    # pipeline cannot execute. Saying so beats a decomposition with no basis.
    methodology_moved = bool(methodology) or any(g in changed_groups for g in MEASUREMENT_GROUPS)
    # Fingerprints that cannot be compared prove nothing either way: a change to the scoring code
    # is then possible and unshown, so the transition is not separable (PV-03). This used to fail
    # open: with no comparable group, no measurement group could be seen to move, and "separable"
    # was served beside a build whose index code had in fact changed.
    separable = not methodology_moved and fingerprints_comparable
    if separable:
        non_separable_reason = None
    else:
        if bool(methodology) or "methodology" in changed_groups:
            why = "The methodology changed between these builds. "
        elif not methodology_moved:
            why = NOT_COMPARABLE_REASON
        else:
            why = ("The code that computes the index changed between these builds, or only the code that "
                   "explains it: which, and whether the measurement itself changed, is not established. ")
        non_separable_reason = (
            why + "Separating what moved because the "
            "world changed from what moved because the measurement changed would require "
            "replaying the previous build's scoring code against both datasets, which this "
            "pipeline cannot do. Score movement is therefore NOT fully separable from data "
            "changes, and no exact attribution is offered.")

    by_nature = {n: sum(1 for c in changes if c["nature"] == n) for n in NATURES}
    by_category = {}
    by_record_class = {}
    for c in changes:
        by_category[c["category"]] = by_category.get(c["category"], 0) + 1
        by_record_class[c["record_class"]] = by_record_class.get(c["record_class"], 0) + 1

    prev_esdi = prev_snap.get("esdi")
    curr_esdi = curr_snap.get("esdi")
    delta = None if prev_esdi is None or curr_esdi is None else _r(curr_esdi - prev_esdi)

    direction = ("forward" if previous_as_of and current_as_of and current_as_of > previous_as_of
                 else "backward" if previous_as_of and current_as_of
                 and current_as_of < previous_as_of else "same_date")

    # The quiet-day case, and the whole reason this file exists. Claiming it requires every input
    # to be unchanged — not merely that nothing was found in the payloads we happened to diff.
    # Without comparable fingerprints we cannot prove that, so we do not assert it.
    inputs_unchanged = fingerprints_comparable and not changed_groups
    time_progression_only = (
        not changes and inputs_unchanged and direction != "same_date"
        and delta is not None and delta != 0)

    return {
        "previous_build": prev_snap.get("build_time"),
        "previous_as_of": previous_as_of,
        "current_build": curr_snap.get("build_time"),
        "current_as_of": current_as_of,
        "previous_build_fingerprint": (prev_snap.get("build_outputs_fingerprint")),
        "current_build_fingerprint": (curr_snap.get("build_outputs_fingerprint")),
        "previous_inputs": prev_snap.get("build_inputs"),
        "current_inputs": curr_snap.get("build_inputs"),
        "input_groups_changed": changed_groups,
        "input_fingerprints_comparable": fingerprints_comparable,
        "lineage": lineage,
        "esdi_before": prev_esdi,
        "esdi_after": curr_esdi,
        "esdi_delta": delta,
        "as_of_direction": direction,
        "time_progression_only": time_progression_only,
        "time_progression_note": (
            None if not time_progression_only else
            "No input to this build changed: the same events, the same recovery evidence, the "
            "same denominators, the same methodology. Only the evaluation date moved, so the "
            "index moved because modelled impairment ages. This is NOT evidence that anything "
            "was repaired." if direction == "forward" else
            "No input to this build changed. This build is evaluated at an EARLIER date than the "
            "one it is compared against, so the index is higher simply because less time had "
            "elapsed. Nothing worsened."),
        "change_count": len(changes),
        "by_nature": by_nature,
        "by_category": by_category,
        "by_record_class": by_record_class,
        "changes": changes,
        # Whether any change row can move the index (AN-01). False beside a moved index means the
        # movement came from elsewhere, and every surface says so with INERT_CHANGES_NOTE.
        "changes_enter_index": changes_enter_index(changes),
        "inert_changes_note": (
            INERT_CHANGES_NOTE if changes_enter_index(changes) is False and delta not in (None, 0, 0.0)
            else None),
        "attribution_separable": separable,
        "non_separable_reason": non_separable_reason,
        "sector_attribution": _sector_attribution(prev_snap, curr_snap, rescaled),
        "facility_attribution": _facility_attribution(
            prev_snap, curr_snap, rescaled, separable,
            comparable=fingerprints_comparable or methodology_moved),
        "rescaled_sectors": sorted(rescaled),
        "attribution_note": (
            "Per-sector index-point deltas sum to the headline delta exactly — that is "
            "arithmetic. Facility-level figures are an account of where the movement sits, not "
            "a decomposition: a capped sector, a changed denominator or a changed weight all "
            "move the index without any single facility being responsible."
        ),
    }


def unavailable(curr_snap, lineage, reason):
    """No provable baseline. Emitting zeros here would claim a quiet build that never happened."""
    return {
        "previous_build": None, "previous_as_of": None,
        "current_build": curr_snap.get("build_time"), "current_as_of": curr_snap.get("as_of"),
        "previous_build_fingerprint": None,
        "current_build_fingerprint": curr_snap.get("build_outputs_fingerprint"),
        "previous_inputs": None, "current_inputs": curr_snap.get("build_inputs"),
        "input_groups_changed": [], "input_fingerprints_comparable": False,
        "lineage": lineage,
        "esdi_before": None, "esdi_after": curr_snap.get("esdi"), "esdi_delta": None,
        "as_of_direction": None,
        "time_progression_only": False, "time_progression_note": None,
        "change_count": 0, "by_nature": {n: 0 for n in NATURES}, "by_category": {},
        "by_record_class": {},
        "changes": [], "changes_enter_index": None, "inert_changes_note": None,
        "attribution_separable": False, "non_separable_reason": None,
        "sector_attribution": None, "facility_attribution": [], "rescaled_sectors": [],
        "unavailable_reason": reason,
        "attribution_note": None,
    }


def build(root, curr_snap, curr_incidents, curr_assets):
    """Produce the ledger for this build against the previous COMMITTED production build.

    Never reads the worktree payload as a baseline — see pipeline/lineage.py.
    """
    from pipeline import lineage as lin

    # The predecessor is the last build dated BEFORE this one, the rule What's new already uses.
    # Comparing with the tip instead made every second build of a day (a rerun, or a human
    # data commit after the bot) re-baseline onto that morning's build: the ledger flipped to
    # "same date, nothing changed", which the refresh's change detector counted as a substantive
    # difference, so the rerun committed and replaced the useful since-yesterday story with an
    # empty one (iteration 21 refresh simulation). Every build of one day now gets one answer.
    as_of = curr_snap.get("as_of")
    dated_sha, dated = lin.previous_dated_build(root, as_of)
    payloads, meta = lin.resolve(root, as_of, baseline_sha=dated_sha)
    if not dated_sha and meta.get("valid"):
        # The tip resolved, but no build dated before this one exists to compare with.
        return unavailable(curr_snap, {**meta, "valid": False, "mode": "invalid", "reason": dated["reason"]},
                           dated["reason"])
    if payloads:
        meta["worktree_payload_differs_from_baseline"] = lin.worktree_differs(
            root, payloads.get("snapshot.json"))
    if not meta.get("valid"):
        return unavailable(curr_snap, meta,
                           meta.get("reason") or "no valid production ancestor")
    return diff(
        payloads["snapshot.json"], curr_snap,
        payloads["incidents.json"], curr_incidents,
        payloads["assets.json"], curr_assets,
        lineage=meta,
    )


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default
