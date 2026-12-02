"""Compute the Energy System Disruption Exposure Index over time.

Read methodology/scoring.json alongside this file -- every weight, half-life and
sector definition lives there, not here. This module is the arithmetic only.

The measure, stated precisely, is: what share of the tracked installed base sits at
facilities disrupted recently enough to still be plausibly impaired, weighted by
evidence strength, cause, and time since the event.

It is not measured capacity loss. Open reporting rarely says how much throughput a
strike removed, and nothing here fills that gap with an estimate. Where a source does
quantify the loss the figure rides along on the incident and is displayed, but it is
not what drives the score, so quantified and unquantified events are treated
consistently rather than the unquantified ones silently scoring zero.

Per facility the strongest single live contribution wins rather than the sum of its
incidents: a refinery hit four times in a month is heavily disrupted, but it cannot be
more than 100% disrupted, and summing would let repeat strikes on one site outweigh
the rest of the sector.
"""

import collections
import datetime as dt

from pipeline import recovery, refinery_registry
from pipeline.config import METHODOLOGY_DIR, SECTOR_OF_CLASS, SECTORS, WINDOW_START
from pipeline.util import read_json

SCORING = read_json(METHODOLOGY_DIR / "scoring.json")

# Categories the brief asks for that this MVP cannot derive from available open data.
# They are emitted as null with a reason rather than filled with a plausible-looking
# number, so the UI can show the gap instead of hiding it.
NOT_MODELLED = {
    "industrial_impact": "No open regional industrial-consumption data ingested.",
    "civilian_electricity_reliability": "No outage-duration or customer-minutes-lost data source.",
    "military_industrial": "Out of scope: would require mapping defence production to energy supply.",
    "cross_region_dependencies": "Requires grid topology and inter-regional flow data not yet ingested.",
}


# A regional effect that is null is not a zero: it was not measured, for one of these reasons.
EFFECTS_NULL_REASONS = {
    "generation_margin": "No installed-generation figure for the region in the census, so there "
                         "is nothing to divide by; or the disrupted plants here carry no capacity "
                         "figure, so there is nothing to measure (the region's unsized_sectors "
                         "says which).",
    "fuel_production": "The disrupted refineries here carry no capacity figure, so there is "
                       "nothing to measure against the refining base. Not measured, not zero.",
    "heating_season_exposure": "Outside the heating season the question does not apply; inside "
                               "it, null where the region has no installed-generation figure or "
                               "where no disrupted thermal plant here carries a capacity figure.",
    "recurrence": "No facility here has a recorded disruption, so there is nothing to divide by.",
}


def _dates(start, end, step_days):
    out = []
    d = dt.date.fromisoformat(start)
    end = dt.date.fromisoformat(end)
    while d <= end:
        out.append(d)
        d += dt.timedelta(days=step_days)
    if out[-1] != end:
        out.append(end)
    return out


def _incident_date(incident):
    """Month-precision dates are anchored to the first of the month.

    The precision is preserved on the record, so the UI can show it as a month; this
    is only so the decay arithmetic has a day to work from.
    """
    raw = incident["date"]
    return dt.date.fromisoformat(raw if len(raw) == 10 else raw + "-01")


def _weight_at(incident, when, record=None):
    """Decayed contribution of ONE incident at a point in time, in [0, 1].

    Three orthogonal concepts (iteration 7 state model), so they can never contradict silently:
      A. DAMAGE severity — recovery.damage_severity(incident.status), the initial hit severity.
         Applied ALWAYS, independent of recovery.
      B/C. RECOVERY — the record sets the decay half-life (observed/estimated timing overrides
         the modelled sector fallback; a partial restart / low-confidence estimate does not) and,
         for a credible FULL reconstitution, caps the contribution at the residual.

    Because damage severity is applied independently, adding a recovery record is MONOTONIC: it
    can only speed the decay or cap the tail, never strip the damage multiplier. A partial restart
    therefore scores exactly like no record, and a full reconstitution scores <= a partial. The
    one sanctioned exception (per methodology): an OBSERVED restoration whose duration EXCEEDS the
    modelled sector fallback decays slightly slower than the assumption — evidence the impairment
    lasted longer than assumed — so the monotonic "stronger evidence never raises the score"
    invariant is scoped to horizon <= fallback (as the property tests encode). The iteration-6
    status-coupling bug (attaching a partial-restart record removed the damping) is now
    structurally impossible.
    """
    return _weight_trace(incident, when, record)["weight"]


def _weight_trace(incident, when, record=None):
    """The same computation as `_weight_at`, with every factor kept.

    The Evidence Inspector has to show a reader WHY a facility contributes what it does, and
    the only safe way to do that is to return the actual factors this function multiplied —
    not a second function that reproduces them. `_weight_at` is a one-line wrapper over this,
    so the trace cannot drift from the score.
    """
    when_date = when
    occurred = _incident_date(incident)
    if occurred > when_date:
        return {"weight": 0.0, "not_yet_occurred": True}

    conf = SCORING["confidence_weights"].get(incident.get("confidence") or "possible", 0.45)
    cause = SCORING["cause_weights"].get(incident.get("cause") or "unknown", 0.7)
    severity = recovery.damage_severity(incident.get("status"))
    # A: initial damage severity, orthogonal to recovery and always applied.
    base = conf * cause * severity

    half_life, kind = recovery.effective_half_life(incident.get("asset_class"), record)
    days = (when_date - occurred).days
    decay = 0.5 ** (days / half_life)
    value = base * decay

    capped = recovery.is_resolved(record, when_date)
    if capped:   # C: credible full reconstitution caps the tail
        value = min(value, base * recovery.RESIDUAL)

    cutoff = SCORING["cutoff"]["min_contribution"]
    below_cutoff = value < cutoff
    return {
        "weight": 0.0 if below_cutoff else value,
        "confidence_weight": conf,
        "cause_weight": cause,
        "damage_severity": severity,
        "initial_impairment": base,
        "half_life_days": half_life,
        "half_life_kind": kind,
        "days_elapsed": days,
        "decay_factor": decay,
        "reconstitution_cap_applied": capped,
        "residual_cap": base * recovery.RESIDUAL if capped else None,
        "below_cutoff": below_cutoff,
        "cutoff": cutoff,
    }


def _incident_record(incident, recovery_by_incident):
    """The recovery record for a specific incident, if any."""
    return recovery_by_incident.get(incident.get("incident_id"))


def _facility_weight(incs, when, recovery_by_incident):
    """Strongest single live incident contribution for a facility, and which incident.

    Per-incident recovery is the point of iteration 2: a facility hit four times has
    four independent trajectories, and the current impairment is the strongest one still
    live -- not a single facility-level state smeared across all of them.
    """
    best_w, best_inc = 0.0, None
    for i in incs:
        w = _weight_at(i, when, _incident_record(i, recovery_by_incident))
        if w > best_w:
            best_w, best_inc = w, i
    return best_w, best_inc


def build(incidents, facilities, assets, refinery_total_mtpa, region_meta, as_of,
          recovery_by_incident=None, transmission_lines_by_region=None, region_context=None, first_seen=None):
    """Return (national_series, regional_series, snapshot)."""
    recovery_by_incident = recovery_by_incident or {}
    region_context = region_context or {}
    step = SCORING["timeline"]["step_days"]
    timeline = _dates(WINDOW_START, as_of, step)

    facility_info = _facility_registry(facilities, incidents, assets)
    denominators = _denominators(assets, refinery_total_mtpa, region_meta,
                                 transmission_lines_by_region)

    # Regions flagged esdi_included=False are fenced out of the national composite (their
    # events still get their own regional exposure). NOTE: this set is currently EMPTY —
    # occupied Crimea is intentionally esdi_included=True (an iteration-4 analytic choice, see
    # config.py + docs/METHODOLOGY.md), so Crimea DOES feed the national ESDI through the
    # sectors where it has a compatible denominator (transmission, oil logistics). It is a
    # large share of the transmission signal — see transmission_concentration.occupied_share_pct
    # and transmission_sensitivity. The mechanism is retained for any future excluded region;
    # the other occupied Ukrainian oblasts are simply not tracked at all rather than excluded.
    esdi_excluded = {code for code, m in region_meta.items() if not m.get("esdi_included", True)}

    # One physical facility, one key. See facility_identity: two ids for Novoshakhtinsk were
    # scoring as two plants while the same build's reconciliation called them one.
    identity, merged_identities = facility_identity(
        {inc["asset_id"] for inc in incidents} | set(facility_info),
        inventoried={a["asset_id"] for a in assets})
    facility_info = merge_facility_info(facility_info, identity)
    incidents_by_facility = collections.defaultdict(list)
    for inc in incidents:
        incidents_by_facility[identity[inc["asset_id"]]].append(inc)

    sector_weights = SCORING["sector_weights"]
    covered = [s for s in SECTORS if denominators["national"].get(s, 0) > 0]

    national = {"dates": [d.isoformat() for d in timeline], "esdi": [], "esdi_all_sectors": [],
                "sectors": {s: [] for s in SECTORS}}
    regional = {
        code: {"esdi": [], "sectors": {s: [] for s in SECTORS}} for code in region_meta
    }

    final_nat_fracs, final_reg_fracs = {}, {}
    # Every step's unrounded fractions, for the two-date comparison series (P6). Kept from the
    # same loop that scores, so the comparison can never become a second scoring model.
    timeline_fracs, contributor_counts = [], []
    final_reg_unscored = {}
    for when in timeline:
        nat_sector = collections.defaultdict(float)
        reg_sector = collections.defaultdict(lambda: collections.defaultdict(float))
        # Live impairment in sectors with NO capacity denominator, kept entirely apart from the
        # scoring accumulators above. It must never reach the composite — but a region whose only
        # disruption sits here is NOT a region where nothing is wrong, and the regional
        # explanation cannot tell those apart unless somebody records the difference.
        reg_unscored = collections.defaultdict(lambda: collections.defaultdict(float))

        contributing_now = []
        for asset_id, incs in incidents_by_facility.items():
            info = facility_info.get(asset_id)
            if not info or not info["sector"]:
                continue
            weight, _driver = _facility_weight(incs, when, recovery_by_incident)
            if weight <= 0:
                continue
            if info["sector"] not in covered and info["region_code"]:
                # Recorded, not scored: `_share` returns 0 for an uncovered sector, so this
                # facility is about to be dropped from every scoring path below.
                reg_unscored[info["region_code"]][info["sector"]] += weight
            share = _share(info, denominators)
            if share <= 0:
                continue
            contributing_now.append(asset_id)
            region_code = info["region_code"]
            # Only regions flagged esdi_included=False are held out of the monitored-area
            # aggregate (they still get their own regional exposure). That set is currently
            # EMPTY: occupied Crimea is intentionally esdi_included=True, so it DOES contribute
            # to the monitored-area headline where it has a denominator (transmission, oil
            # logistics) — it is ~half the transmission signal. Not a fence around occupied
            # territory; see the note where esdi_excluded is defined.
            if region_code not in esdi_excluded:
                nat_sector[info["sector"]] += share * weight
            if region_code:
                reg_sector[region_code][info["sector"]] += share * weight

        # An uncovered sector has no denominator, so it has no value: null, never 0.0, which
        # would read "measured, nothing disrupted" (iteration 23, F8).
        for s in SECTORS:
            national["sectors"][s].append(round(min(1.0, nat_sector[s]) * 100, 2) if s in covered else None)
        national["esdi"].append(_composite(nat_sector, sector_weights, covered))
        national["esdi_all_sectors"].append(_composite_all(nat_sector, sector_weights))

        for code in region_meta:
            rs = reg_sector.get(code, {})
            for s in SECTORS:
                regional[code]["sectors"][s].append(
                    round(min(1.0, rs.get(s, 0.0)) * 100, 2) if s in covered else None)
            regional[code]["esdi"].append(_composite(rs, sector_weights, covered))

        # Keep the last step's UNROUNDED fractions: the explanation decomposition must reconcile
        # to the published composite exactly, and rounded percentages cannot do that.
        timeline_fracs.append(dict(nat_sector))
        contributor_counts.append(sorted(contributing_now))
        final_nat_fracs = dict(nat_sector)
        final_reg_fracs = {c: dict(v) for c, v in reg_sector.items()}
        final_reg_unscored = {c: dict(v) for c, v in reg_unscored.items()}

    # Bottom-up gas-processing census for the EXPERIMENTAL sub-index (§18). Only assets that
    # carry an explicit bcm/y figure (structured, never parsed from prose) are counted.
    gpp_census = [
        {"asset_id": a["asset_id"], "name": a.get("name"), "bcm_y": a["capacity_bcm_y"],
         "basis": a.get("capacity_basis"), "status": a.get("capacity_status"),
         "region_code": a.get("region_code")}
        for a in assets
        if a.get("asset_class") == "gas_processing" and a.get("capacity_bcm_y")
    ]

    snapshot = _snapshot(
        incidents, incidents_by_facility, facility_info, denominators,
        region_meta, national, regional, timeline, as_of, covered, recovery_by_incident,
        region_context, gpp_census=gpp_census,
    )

    # Where "capacity removed" is a meaningful question at all (addendum §2). Emitted so the
    # quality view can state a known-unknown against a defensible universe instead of against
    # every event in the corpus.
    snapshot["capacity_measurement_audit"] = capacity_measurement_audit(incidents, facility_info)

    # --- explanations (iteration 11) --------------------------------------------------------
    # Built AFTER the snapshot so sector explanations can quote the sensitivities and
    # denominator bases the snapshot already publishes, and from the same unrounded fractions
    # the composite used. Regional decomposition is returned separately: it is per-region and
    # would roughly double snapshot.json for something only opened on demand.
    from pipeline import explain

    # The trace for whatever incident is currently driving each facility, computed with the
    # same function that produced the score.
    def _trace_for(asset_id, driving_incident_id):
        for i in incidents_by_facility.get(asset_id, []):
            if i.get("incident_id") == driving_incident_id:
                return _weight_trace(i, timeline[-1],
                                     _incident_record(i, recovery_by_incident))
        return None

    snapshot["explanations"] = {
        "headline": explain.headline_explanation(
            final_nat_fracs, sector_weights, covered, snapshot["esdi"],
            _composite_raw(final_nat_fracs, sector_weights, covered), as_of,
            {
                "zero_assumption": snapshot.get("uncovered_zero_assumption_sensitivity"),
                "all_sectors": snapshot.get("esdi_all_sectors"),
                "excluding_transmission": snapshot.get("esdi_excluding_transmission"),
                "renormalisation_note": snapshot.get("esdi_renormalization_note"),
            }),
        "sectors": explain.sector_explanations(
            final_nat_fracs, denominators, snapshot, snapshot["live_disruptions"],
            facility_info, _share, SATURATION_EVENTS, _trace_for),
    }
    # Live impairment in a COVERED sector that still contributes nothing, because the facility
    # carries no capacity figure and `_share` therefore returns 0. Without this the region is
    # indistinguishable from an undisturbed one — see _classify_zero for the case that exposed it.
    # _snapshot already split each region's live facilities into sized and unsized, from the full
    # live list; this reads that rather than recounting from the 80-row payload copy.
    reg_unsized = {code: {s: 1 for s in r.get("unsized_sectors") or []}
                   for code, r in snapshot["regions"].items()}
    # The covered sectors the snapshot serves as null for a region (nothing in them sized), so the
    # regional decomposition says the same thing instead of a contradicting 0.0.
    reg_unmeasured = {code: [s for s in covered
                             if s in (r.get("unsized_sectors") or []) and r["sectors"].get(s) is None]
                      for code, r in snapshot["regions"].items()}

    regional_explanations = explain.regional_explanations(
        regional, region_meta, sector_weights, covered, final_reg_fracs,
        lambda fr: _composite_raw(fr, sector_weights, covered),
        unscored_by_region=final_reg_unscored,
        unsized_by_region=reg_unsized,
        unmeasured_by_region=reg_unmeasured)

    # Which kind of zero, carried on the region record itself.
    #
    # It already lived in explanations_regional.json, which is lazily fetched and read only by
    # the Evidence Inspector — so every other surface that prints a region's 0.00 (the map hover
    # card, the rankings rows, the exported selection label) had no way to say whether it meant
    # "nothing recorded", "too small to show" or "we cannot measure this". Three different facts
    # rendered identically. Two short strings per region is a cheap price for being able to tell
    # them apart everywhere.
    for _code, _ex in regional_explanations.items():
        if _code in snapshot["regions"]:
            snapshot["regions"][_code]["zero_basis"] = _ex.get("zero_basis")
            snapshot["regions"][_code]["zero_note"] = _ex.get("zero_note")

    # Recovery lifecycle episodes (P7). The trajectory is sampled with the SAME weight function
    # that scores, so the curve a reader sees is the curve the index used — not a second model
    # of recovery drawn beside the real one.
    from pipeline import lifecycle
    lifecycle_payload = lifecycle.build(
        incidents, recovery_by_incident, snapshot.get("recovery_events") or [], timeline,
        lambda inc, when, rec: _weight_at(inc, when, rec),
        lambda inc, rec: _weight_trace(inc, timeline[-1], rec),
        first_seen_by_incident=first_seen)

    # The historical series the two-date comparison consumes (P6). Built from the values this
    # loop already produced — the workspace reads it and computes no scores of its own.
    from pipeline import history
    history_series = history.build(
        national["dates"], timeline_fracs, contributor_counts, sector_weights, covered,
        national, incidents, snapshot.get("recovery_events") or [],
        names={aid: (info or {}).get("name") for aid, info in facility_info.items()})
    return (national, regional, snapshot, regional_explanations, history_series,
            lifecycle_payload)


# Which capacity magnitude, if any, this model holds for each sector. A sector absent from this
# map has no capacity dimension here at all, so "how much capacity was removed" has no unit to be
# answered in — a different statement from "we do not know the answer".
SECTOR_CAPACITY_FIELD = {
    "refining": "capacity_mtpa",
    "oil_logistics": "capacity_mtpa",
    "electric_generation": "capacity_mw",
    "gas": "capacity_bcm_y",
}


def impairment_in_the_denominator_but_not_the_numerator(snapshot, refineries, refining_total):
    """Live impairment at facilities the DENOMINATOR counts but the numerator cannot size.

    THE ASYMMETRY THIS DISCLOSES. Moscow and Volgograd are both members of the refining
    denominator, at 12.15 and 12.41 MTPA out of 273.8. Both are live. Both contribute exactly
    ZERO to the refining numerator, because the capacity figure the scoring path uses comes from
    the source strike table's own capacity column and their rows have an empty cell -- `_share`
    returns 0.0 when the capacity is None. So the plant is inside the base being divided by and
    outside the thing being divided -- which is an unknown quantity being scored as if it were
    zero, the one thing this index must never do, inside the one calculation this project
    exists to keep honest.

    The magnitude was never stated anywhere. `capacity_measurement_audit` counts the EVENTS in
    this condition and the regional zero taxonomy names the regions, but nothing said what it is
    worth -- about 3.4 refining points and 1.4 on the headline, roughly an eighth of the index.

    WHY THIS DISCLOSES RATHER THAN FIXES. Sizing them needs a capacity figure, and the only one
    available is the curated registry that already sets the denominator. Using it would put the
    numerator and denominator on the same basis for these two plants while nineteen of the other
    twenty-three stay on the source table's basis -- the two disagree by +5.7% in total and by
    2.3x for TANECO alone. Which basis the index uses is a methodology decision, not a bug fix,
    so it is written up in docs/REFINERY_CAPACITY_BASIS.md and NOT deployed. What ships today is
    the number, stated.
    """
    by_canon = {r["canonical_id"]: r for r in refineries}
    sized = {c["asset_id"] for c in
             ((snapshot.get("explanations") or {}).get("sectors") or {})
             .get("refining", {}).get("contributing", [])
             if c.get("capacity_value") is not None}
    rows = []
    for d in snapshot.get("live_disruptions") or []:
        if d.get("sector") != "refining" or d["asset_id"] in sized:
            continue
        canon = refinery_registry.resolve(d["asset_id"])
        entry = by_canon.get(canon) if canon else None
        if not entry or entry.get("denominator_status") == "exclude":
            continue                     # not in the denominator either, so no asymmetry
        cap = entry.get("capacity_mtpa")
        if not cap or not refining_total:
            continue
        weight = d.get("disruption_weight") or 0.0
        rows.append({
            "asset_id": d["asset_id"],
            "name": d.get("name"),
            "region_code": d.get("region_code"),
            "impairment_weight": weight,
            "denominator_capacity_mtpa": cap,
            "denominator_share_pct": round(100 * cap / refining_total, 4),
            "sector_points_not_counted": round(100 * (cap / refining_total) * weight, 4),
        })
    if not rows:
        return None
    rows.sort(key=lambda r: -r["sector_points_not_counted"])
    points = sum(r["sector_points_not_counted"] for r in rows)
    weights = SCORING["sector_weights"]
    covered = snapshot.get("sectors_covered") or list(weights)
    share = weights.get("refining", 0.0) / (sum(weights[x] for x in covered) or 1.0)
    return {
        "sector": "refining",
        "facilities": rows,
        "sector_points_not_counted": round(points, 2),
        "approx_headline_points_not_counted": round(points * share, 2),
        "headline_if_counted": round(snapshot["esdi"] + points * share, 2),
        "note": (
            "These facilities are in the refining DENOMINATOR and are live, but the capacity "
            "figure the numerator uses comes from the source strike table and their rows carry "
            "no capacity cell. They therefore contribute exactly zero: counted in the base, "
            "absent from the measure. Disclosed rather than fixed, because sizing them would "
            "put the numerator and denominator on one basis for these plants while most others "
            "stay on the source table's -- the two bases differ by about 6% overall. See "
            "docs/REFINERY_CAPACITY_BASIS.md. The published index is NOT adjusted."),
    }


def capacity_measurement_audit(incidents, facility_info):
    """Split the corpus by whether capacity-removed is answerable, not merely unanswered.

    UNKNOWN is not NOT-APPLICABLE. Counting a substation strike as an event with "unknown
    capacity removed" inflates a known-unknown with events for which the metric has no unit in
    this model, and makes the dataset look more incomplete than it is. The honest denominator is
    the set of events on facilities that carry a modelled capacity magnitude.
    """
    buckets = {"measured": 0, "applicable_unknown": 0, "applicable_base_unknown": 0,
               "no_modelled_capacity_dimension": 0}
    by_class = {}
    for inc in incidents:
        info = facility_info.get(inc.get("asset_id")) or {}
        sector = info.get("sector")
        field = SECTOR_CAPACITY_FIELD.get(sector)
        measured = any(inc.get(k) is not None for k in
                       ("capacity_affected_mw", "capacity_affected_mtpa",
                        "capacity_affected_pct"))
        if measured:
            bucket = "measured"
        elif not field:
            bucket = "no_modelled_capacity_dimension"
        elif info.get(field) is not None:
            bucket = "applicable_unknown"
        else:
            bucket = "applicable_base_unknown"
        buckets[bucket] += 1
        cls = inc.get("asset_class") or "unknown"
        by_class.setdefault(cls, dict.fromkeys(buckets, 0))
        by_class[cls][bucket] += 1

    applicable = (buckets["measured"] + buckets["applicable_unknown"]
                  + buckets["applicable_base_unknown"])
    return {
        "total_events": len(incidents),
        "buckets": buckets,
        "by_asset_class": by_class,
        "applicable_events": applicable,
        "measured_of_applicable": buckets["measured"],
        "definition": (
            "Capacity removed is treated as answerable where the struck facility carries a "
            "capacity magnitude this model holds (MTPA for refining and oil logistics, MW for "
            "generation, bcm/y for gas processing). Transmission and coal carry no capacity "
            "magnitude here, so for those the question has no unit rather than an unknown "
            "answer."),
    }


def _composite_raw(sector_values, weights, covered):
    """The composite BEFORE display rounding.

    Kept separate because the explanation's authoritative identity is
    `sum(raw contributions) == raw composite` at machine precision. Reconciling against the
    published two-decimal figure instead would build a tolerance into the contract and hide
    real drift inside it.
    """
    total_w = sum(weights[s] for s in covered)
    if not total_w:
        return 0.0
    acc = sum(weights[s] * min(1.0, sector_values.get(s, 0.0)) for s in covered)
    return acc / total_w * 100


def _composite(sector_values, weights, covered):
    """Weighted mean across sectors that have a usable denominator, as published.

    Sectors without one are excluded and the weights renormalised, rather than
    counted as zero -- an absent measurement is not evidence of no disruption.
    """
    return round(_composite_raw(sector_values, weights, covered), 2)


def _composite_all(sector_values, weights):
    """The composite if EVERY sector were counted, including the uncovered ones (gas, coal)
    treated as present-at-zero -- i.e. the headline WITHOUT the covered-sector renormalisation.
    The gap between this and the headline `esdi` is the uplift that excluding gas and coal
    adds, and is disclosed alongside the headline (red-team, iteration 5) so a reader can see
    that the number rests on renormalising two sectors away -- one of which (gas) is not
    unmeasured but has documented strikes we deliberately do not score."""
    total_w = sum(weights[s] for s in SECTORS)
    if not total_w:
        return 0.0
    acc = sum(weights[s] * min(1.0, sector_values.get(s, 0.0)) for s in SECTORS)
    return round(acc / total_w * 100, 2)


def facility_identity(asset_ids, inventoried=()):
    """asset_id -> ONE key per physical facility, collapsing ids the registry calls the same.

    WHY. The methodology counts a facility's STRONGEST live contribution and no more: a plant
    struck five times is one disrupted plant, not five. `_facility_weight` implements that
    faithfully — per asset_id. The scoring loop keyed facilities on the raw asset_id string,
    and a single plant can arrive under two of those.

    Novoshakhtinsk did. The curated inventory calls it `refinery-novoshakhtinsk`; the Wikipedia
    strike table calls it `novoshakhtinsk-refinery`, and `refinery_registry.resolve()` maps BOTH
    to canonical `novoshakhtinsk` — the same function this build already calls, in the same run,
    to produce `canonical_linkage`. So the build asserted they were one facility in its
    reconciliation report and scored them as two in its index: 2.62 + 1.43 = 4.05 refining
    points, 7.9% of a national base that carries the plant once at 3.1%.

    This was predicted as iteration-5 red-team finding #6 and recorded as "a known latent
    fragility" that did not fire because no linked refinery appeared in the strike table. One
    appeared on 2026-10-10 and it began firing, worth roughly 0.6 ESDI points, with the suite
    green throughout. The naming conventions make recurrence near-certain: curated ids are
    `refinery-<place>` and parsed ids are `<place>-refinery`, so `refinery-orsk` and
    `refinery-mari-el` are one upstream edit away from the same split.

    Only the refinery registry is consulted, because it is the one canonical identity table the
    project actually sources (`data/curated/refineries_canonical.csv`). Nothing is merged on
    name similarity: an id the registry does not recognise keys to itself.
    """
    collapsed = {}
    for asset_id in sorted(asset_ids):
        canon = refinery_registry.resolve(asset_id)
        collapsed.setdefault(canon or asset_id, []).append(asset_id)

    # The key must be a REAL asset_id, not an internal canonical token: it is emitted as
    # `asset_id` in live_disruptions and in the sector explanations, and the frontend resolves
    # it. Among the ids for one plant, prefer the one the asset inventory knows -- that is the
    # identity carrying the link to the inventoried facility and the curated capacity -- and
    # otherwise take the first in sorted order, so the choice is deterministic across builds.
    out, merged = {}, {}
    for members in collapsed.values():
        known = [a for a in members if a in inventoried] if inventoried else []
        key = (known or members)[0]
        for asset_id in members:
            out[asset_id] = key
        if len(members) > 1:
            merged[key] = list(members)
    return out, merged


def merge_facility_info(facility_info, identity):
    """Collapse the per-asset_id facility records onto one record per physical facility.

    Capacity is a property of the facility, so the merged record takes the first non-null value
    per field with the SOURCE-TABLE record preferred. That keeps the numerator basis exactly as
    it was — this change removes a double count, it does not revalue anything. (Whether the
    numerator should be drawn from the strike table at all is a separate and open question: see
    docs/REFINERY_CAPACITY_BASIS.md, where the two bases disagree for twenty of twenty-four
    scored plants.)
    """
    FIELDS = ("name", "asset_class", "sector", "region_code", "capacity_mtpa", "capacity_mw",
              "capacity_bcm_y", "voltage_kv", "linked_asset_id", "_from_source_table")
    by_key = {}
    members = {}
    for asset_id, info in facility_info.items():
        key = identity.get(asset_id, asset_id)
        members.setdefault(key, []).append(asset_id)
        if key not in by_key:
            by_key[key] = dict(info)
            continue
        prev = by_key[key]
        incoming_is_source = info.get("_from_source_table")
        a, b = (info, prev) if incoming_is_source and not prev.get("_from_source_table") else (prev, info)
        by_key[key] = {f: (a.get(f) if a.get(f) is not None else b.get(f)) for f in FIELDS}
    for key, ids in members.items():
        if len(ids) > 1:
            by_key[key]["merged_asset_ids"] = sorted(ids)
    # Alias the merged record under every member asset_id as well. The scoring loop keys on the
    # canonical key, but a dozen downstream surfaces — live_disruptions, the explanations, the
    # recovery views — look a facility up by the asset_id on an incident. Aliasing means each of
    # them reads the facility's merged truth rather than one half of a split identity, without a
    # dozen call sites having to learn about canonicalisation.
    for asset_id, key in identity.items():
        if key in by_key:
            by_key[asset_id] = by_key[key]
    return by_key


def _facility_registry(facilities, incidents, assets):
    """asset_id -> capacity, region and sector, for everything an incident can hit."""
    by_asset = {a["asset_id"]: a for a in assets}
    reg = {}
    for f in facilities:
        cls = f.get("asset_class")
        reg[f["asset_id"]] = {
            "_from_source_table": True,
            "name": f.get("name"),
            "asset_class": cls,
            "sector": SECTOR_OF_CLASS.get(cls),
            "region_code": f.get("region_code"),
            "capacity_mtpa": f.get("capacity_mtpa"),
            "capacity_mw": f.get("capacity_mw"),
            "capacity_bcm_y": f.get("capacity_bcm_y"),
        }
    # Curated incidents may name a facility that no source table lists.
    #
    # CAPACITY IS A PROPERTY OF THE FACILITY, NOT OF ONE INCIDENT. This loop used to `continue`
    # on an asset_id it had already seen, so the EARLIEST incident fixed the capacity and every
    # later one was discarded — including a later `linked_asset_id`. Novocherkasskaya GRES was
    # struck twice; the first record carried no link, the second linked it to a 2,214 MW
    # inventoried plant, and the second was thrown away. The station scored a live disruption
    # worth 0 MW. Fields are now folded across every incident for the facility, first non-null
    # wins per field, so a later link can fill a gap but cannot overwrite a known value.
    for inc in incidents:
        cls = inc.get("asset_class")
        # A curated incident may name an inventoried asset via linked_asset_id. When
        # it does, the facility's FULL capacity becomes the exposure base -- the same
        # treatment refineries get, since the index measures capacity exposed to
        # disruption rather than capacity proven lost.
        if inc["asset_id"] in reg and reg[inc["asset_id"]].get("_from_source_table"):
            continue                     # a source-table facility is authoritative; do not fold
        linked = by_asset.get(inc.get("linked_asset_id") or "")
        self_asset = by_asset.get(inc["asset_id"])  # incident hitting an inventoried asset directly
        prev = reg.get(inc["asset_id"], {})
        candidate = {
            "name": inc.get("asset_name"),
            "asset_class": cls,
            "sector": SECTOR_OF_CLASS.get(cls),
            "region_code": inc.get("region_code"),
            "capacity_mtpa": inc.get("capacity_affected_mtpa") or (linked or {}).get("capacity_mtpa"),
            "capacity_mw": inc.get("capacity_affected_mw") or (linked or {}).get("capacity_mw"),
            # bcm/y is carried for the experimental gas-processing index only (never MTPA/MW,
            # so the headline denominators are untouched); a GPP incident resolves to its own
            # inventoried supplement asset for the capacity figure.
            "capacity_bcm_y": (linked or {}).get("capacity_bcm_y") or (self_asset or {}).get("capacity_bcm_y"),
            "voltage_kv": inc.get("voltage_kv") or (linked or {}).get("voltage_kv"),
            "linked_asset_id": inc.get("linked_asset_id"),
        }
        # First non-null per field, earlier incidents winning ties — so this is order-stable and
        # a later record can only ADD information, never revise it away.
        reg[inc["asset_id"]] = {k: (prev.get(k) if prev.get(k) is not None else v)
                                for k, v in candidate.items()}
    return reg


SATURATION_EVENTS = SCORING["transmission"]["saturation_events"]


def _denominators(assets, refinery_total_mtpa, region_meta, transmission_lines_by_region=None):
    """National and per-region bases each sector's exposure is measured against."""
    transmission_lines_by_region = transmission_lines_by_region or {}
    nat = {s: 0.0 for s in SECTORS}
    per_region = {code: {s: 0.0 for s in SECTORS} for code in region_meta}
    # Any region flagged esdi_included=False is kept out of the national denominator. This set
    # is currently EMPTY: occupied Crimea is intentionally included (esdi_included=True), so it
    # DOES contribute where it has a denominator (transmission, oil logistics). Not a fence
    # around occupied territory — see the note in build().
    esdi_excluded = {code for code, m in region_meta.items() if not m.get("esdi_included", True)}

    nat["refining"] = refinery_total_mtpa

    # Electric GENERATION: installed MW from power plants (a capacity share).
    for a in assets:
        if SECTOR_OF_CLASS.get(a["asset_class"]) != "electric_generation":
            continue
        if a["region_code"] in esdi_excluded:
            continue
        mw = a.get("capacity_mw") or 0
        nat["electric_generation"] += mw
        if a["region_code"] in per_region:
            per_region[a["region_code"]]["electric_generation"] += mw

    # Transmission network CONTEXT (not a hard denominator): tracked substation and
    # HV-line counts per region. Shown alongside the event-burden exposure.
    tx_context = {code: {"substations": 0, "lines": 0} for code in region_meta}
    for a in assets:
        if a["asset_class"] == "substation" and a["region_code"] in tx_context:
            tx_context[a["region_code"]]["substations"] += 1
    for code, n in transmission_lines_by_region.items():
        if code in tx_context:
            tx_context[code]["lines"] += n

    # oil_logistics has no published national throughput base; measure it against the
    # refining base, which is the volume the logistics chain exists to move. Flagged
    # as a proxy in the emitted metadata.
    nat["oil_logistics"] = refinery_total_mtpa

    # Transmission's "denominator" is the saturation constant (event-burden basis).
    nat["transmission"] = SATURATION_EVENTS

    return {"national": nat, "regional": per_region, "tx_context": tx_context}


def _concentration_note(facilities, regions, occupied_share_pct):
    """The transmission concentration warning, from this build's own figures. It names no
    facility: what matters to a reader is that a handful of sites carry the sector, not which."""
    return (
        f"Transmission is an event-burden measure against a saturation constant "
        f"({SATURATION_EVENTS:g}), so it is dominated by the freshest strikes in a thin sector: "
        f"{facilities} {'facility' if facilities == 1 else 'facilities'} in {regions} "
        f"{'region' if regions == 1 else 'regions'} carry it, {occupied_share_pct:g}% of it in "
        "occupied territory. Read it as theatre-concentrated, not as a national-grid measure."
    )


def _share(info, denominators):
    """Per-facility contribution to its sector's exposure.

    Capacity sectors return the facility's fraction of the national capacity base.
    Transmission (event_burden) returns a saturation-scaled unit: each disrupted
    transmission facility is one weighted event out of `saturation_events`, so the
    summed burden saturates at exposure 100 -- never a capacity-offline claim.
    """
    sector = info["sector"]
    if sector in ("refining", "oil_logistics"):
        nat = denominators["national"].get(sector, 0)
        cap = info.get("capacity_mtpa")
        return (cap / nat) if (nat and cap) else 0.0
    if sector == "electric_generation":
        nat = denominators["national"].get(sector, 0)
        cap = info.get("capacity_mw")
        return (cap / nat) if (nat and cap) else 0.0
    if sector == "transmission":
        return _voltage_weight(info) / SATURATION_EVENTS
    return 0.0


def _voltage_weight(info):
    """Weight a transmission facility by voltage class where known; default 1.0."""
    vw = SCORING["transmission"]["voltage_weight"]
    kv = info.get("voltage_kv")
    if kv:
        for band in ("750", "500", "330", "220", "110"):
            if kv >= int(band):
                return vw[band]
    return vw["default"]


# Sectors for which a defensible per-region capacity base exists. Refining and oil
# logistics have no reliable regional denominator (the national refinery inventory is not
# regionalised), so they are excluded from regional intensity and reported as missing.
_INTENSITY_SECTORS = ("electric_generation", "transmission")


def _regional_intensity(code, r_live, facility_info, installed_mw, tx_burden):
    """Disruption relative to the REGION's own tracked base, per sector.

    Returns per-sector intensity (or None where no regional denominator exists), the
    covered/missing sector lists, and a composite renormalised over covered sectors only.
    Unknown is never zero: a sector the region is disrupted in but cannot measure appears
    in `missing_sectors`, not as a low score.
    """
    finfo = lambda x: facility_info[x["asset_id"]]
    per_sector = {}

    # Generation: disrupted installed MW / the region's own installed MW.
    #
    # Only plants with a capacity figure can be summed. A struck plant with none used to be added
    # as 0 MW, so Kostroma, Belgorod and Oryol read an intensity of 0.0 with nothing missing: a
    # measured zero for a region whose one disruption could not be measured (iteration 24, AB-02).
    # It is now named in `unsized_sectors`, and when no sized plant is left the sector has no
    # value at all, which puts it in `missing_sectors` below.
    gen_live = [x for x in r_live if finfo(x).get("sector") == "electric_generation"]
    gen_sized = [x for x in gen_live if finfo(x).get("capacity_mw")]
    gen_disrupted = sum(finfo(x)["capacity_mw"] * x["disruption_weight"] for x in gen_sized)
    # Named only where the region HAS a base: with none (Crimea) the sector is missing for want of
    # a denominator, the reason a reader needs first, and the caveat says that instead.
    unsized = ["electric_generation"] if installed_mw and len(gen_sized) < len(gen_live) else []
    if not installed_mw or (gen_live and not gen_sized):
        per_sector["electric_generation"] = None
    else:
        per_sector["electric_generation"] = _pct(gen_disrupted, installed_mw)

    # Transmission: event-burden against the saturation constant (regional == national
    # basis for this event measure).
    tx_live = any(finfo(x).get("sector") == "transmission" for x in r_live)
    per_sector["transmission"] = (
        round(min(100.0, 100.0 * tx_burden / SATURATION_EVENTS), 2) if tx_live else None
    )

    # Sectors the region is actually disrupted in, so we can flag the ones we cannot score.
    disrupted_sectors = {finfo(x).get("sector") for x in r_live}
    # Missing = disrupted here but not scored here, for either reason: no regional denominator
    # for the sector at all (refining), or none for this region (Crimea's generation, which has
    # struck plants and no census capacity). The second used to fall in neither list.
    missing = sorted(
        s for s in SECTORS
        if s in disrupted_sectors and per_sector.get(s) is None
    )

    sector_weights = SCORING["sector_weights"]
    covered = [s for s in _INTENSITY_SECTORS if per_sector.get(s) is not None]
    if covered:
        total_w = sum(sector_weights.get(s, 0) for s in covered)
        composite = round(
            sum(sector_weights.get(s, 0) * per_sector[s] for s in covered) / total_w, 2
        ) if total_w else None
    else:
        composite = None

    return {
        "composite": composite,
        "sectors": per_sector,
        "covered_sectors": covered,
        "missing_sectors": missing,
        # The region has a base for the sector, but a facility disrupted here has no capacity
        # figure. A sector can be both covered (some plants sized, so its value is a lower bound)
        # and listed here; when nothing is sized it is also in `missing_sectors`. Either way the
        # reason is the numerator, not the base.
        "unsized_sectors": unsized,
    }


def _incident_recovery_state(incident, record, today):
    """Recovery/reconstitution state for ONE incident, evidence-tagged.

    Every duration says whether it drives scoring as observed, estimated or modelled, so
    nothing here can present a guess as a report. A partial restart and a low-confidence
    estimate are shown but marked as not driving the decay.
    """
    asset_class = incident.get("asset_class")
    horizon, kind, closes = recovery.assess(asset_class, record)
    resolved = recovery.is_resolved(record, today)
    age = None if resolved else recovery.impairment_age_days(incident["date"], record, today)
    status = (record or {}).get("recovery_status") or ("impaired" if not resolved else "fully_reconstituted")

    state = {
        "incident_id": incident.get("incident_id"),
        "recovery_status": status,
        # Granular §13 vocabulary describing WHAT the source proves (e.g. flow_rerouted vs
        # station_rebuilt). Distinct from recovery_status, which is the scoring bucket.
        "recovery_kind": None,
        "evidence_family": None,   # §15: service_restoration | unit_restart | facility_reconstitution | ...
        "source_quality": None,    # §31
        "scoring_evidence_kind": kind,  # observed | estimated | modelled — drives the decay
        "reconstitution_horizon_days": round(horizon),
        "resolved": resolved,
        "impairment_age_days": age,
        "observed_days": None,
        "observed_date": None,
        "partial_operations_resumed_at": None,
        "partial_or_full": None,
        "estimate_days": None,
        "estimate_used_for_scoring": kind == "estimated",
        "what_source_establishes": None,
        "source_confidence": None,
        "recovery_sources": [],
    }
    if record:
        state["recovery_kind"] = record.get("recovery_kind")
        state["evidence_family"] = record.get("evidence_family")
        state["source_quality"] = record.get("source_quality")
        state["observed_days"] = record.get("observed_days")
        state["observed_date"] = record.get("observed_date")
        state["partial_operations_resumed_at"] = record.get("partial_operations_resumed_at")
        state["partial_or_full"] = record.get("partial_or_full")
        state["what_source_establishes"] = record.get("what_source_establishes")
        state["source_confidence"] = record.get("source_confidence")
        state["recovery_sources"] = record.get("sources", [])
        if record.get("estimate_central_days") is not None:
            state["estimate_days"] = {
                "lower": record.get("estimate_lower_days"),
                "central": record.get("estimate_central_days"),
                "upper": record.get("estimate_upper_days"),
                "basis": record.get("estimate_basis"),
                "method": record.get("estimate_method"),
                "confidence": record.get("source_confidence"),
                "used_for_scoring": kind == "estimated",
            }
    return state


def _gas_processing_index(gpp_census, live, today):
    """EXPERIMENTAL gas-processing exposure (§18). A WITHIN-CENSUS share — the weighted
    disrupted GPP capacity over the total CENSUSED capacity — and nothing more.

    It is deliberately NOT part of the headline ESDI and carries no national denominator: the
    census is a non-exhaustive, bottom-up sample of publicly-sourced GPP capacities (bcm/y raw
    gas). Russia processes far more gas than the census holds, so this ratio OVERSTATES national
    exposure and is gated out of the composite pending an independent red-team (§18, §35).
    """
    if not gpp_census:
        return None
    census_total = sum(g["bcm_y"] for g in gpp_census)
    live_by_id = {x["asset_id"]: x for x in live}
    disrupted, struck = 0.0, []
    for g in gpp_census:
        x = live_by_id.get(g["asset_id"])
        w = x["disruption_weight"] if x else 0.0
        if w > 0:
            disrupted += g["bcm_y"] * w
            struck.append({"asset_id": g["asset_id"], "name": g["name"],
                           "bcm_y": g["bcm_y"], "disruption_weight": round(w, 3)})
    uncertain = sum(g["bcm_y"] for g in gpp_census if g.get("status") == "uncertain")
    aggregate = sum(g["bcm_y"] for g in gpp_census if g.get("status") == "aggregate")
    return {
        "experimental": True,
        "in_headline_esdi": False,
        # §19 decision (iteration 7): stays EXPERIMENTAL. A defensible headline sub-sector needs
        # (a) a matched external denominator and (b) internally comparable capacities; neither
        # holds — see graduation_reasons.
        "graduation_decision": "experimental",
        "graduation_reasons": [
            "No matched external denominator exists: the only public total (Gazprom Pererabotka "
            "~110 bcm/y) is operator-scope and spans other federal districts incl. out-of-AOI "
            "Amur, so a ratio against it is invalid; no all-Russia or AOI-matched capacity total "
            "was found.",
            "Capacities are not internally comparable: the census mixes DESIGN nameplate "
            "(Orenburg 45, Astrakhan 12 — actual throughput markedly lower, Astrakhan ~5.4) with "
            "actual-throughput figures for others, so the total is not like-for-like.",
            "Non-exhaustive by construction: Russia's Amur GPP (~42 bcm/y) is "
            "correctly out of the AOI; condensate-stabilisation plants (Surgut, Novy Urengoy, "
            "Purovsky) are a different function and excluded.",
        ],
        "census_plants": len(gpp_census),
        "census_bcm_y": round(census_total, 2),
        "struck_plants": len(struck),
        "disrupted_bcm_y_weighted": round(disrupted, 2),
        "within_census_exposure_pct": round(100 * disrupted / census_total, 1) if census_total else None,
        "uncertain_bcm_y": round(uncertain, 2),
        "aggregate_bcm_y": round(aggregate, 2),
        "struck": sorted(struck, key=lambda s: -s["bcm_y"]),
        "caveat": (
            "Within-census share of a non-exhaustive, bottom-up sample of publicly-sourced GPP "
            "capacities (bcm/y raw gas) — NOT a national denominator, and NOT like-for-like (it "
            "mixes design nameplate with actual throughput). This is a sample, not a percentage of "
            "national gas-processing exposure. Experimental: kept out of the headline ESDI, and "
            "NOT summed with LNG (MTPA) or gas-transmission (bcm/y pipeline) into any 'Gas' super-"
            "score — those are different functions and units."
        ),
    }


def _transmission_sensitivity(live, facility_info, esdi_excluded):
    """Transmission-audit alternatives (§21-23). The headline transmission value is an
    event-burden against an arbitrary saturation constant, dominated by 1-2 theatres. Rather
    than tune the formula (which would look like engineering Crimea's effect away), we EXPOSE
    how the number moves under other reasonable formulations and let the reader judge.
    """
    finfo = lambda x: facility_info.get(x["asset_id"], {})
    tx = [x for x in live if finfo(x).get("sector") == "transmission"]
    # Mirror the headline: only esdi-included regions feed the national composite.
    nat_tx = [x for x in tx if finfo(x).get("region_code") not in esdi_excluded]
    vw = lambda x: _voltage_weight(finfo(x))
    # Use the full-precision weight so Model A reproduces the headline transmission value EXACTLY
    # (the rounded disruption_weight would drift it by ~0.02).
    wt = lambda x: x.get("_w_exact", x["disruption_weight"])
    raw_burden = sum(vw(x) * wt(x) for x in nat_tx)

    # (1) Saturation sensitivity: the headline value at other reasonable constants.
    sweep = [{"saturation": k, "sector_value": round(min(1.0, raw_burden / k) * 100, 2)}
             for k in (4, 6, 8, 10, 12, 16)]

    # (2) Breadth: how many DISTINCT regions/facilities carry the burden — and each theatre's
    # own saturated value, so a single dominant theatre is visible, not hidden in the sum.
    by_region = collections.defaultdict(float)
    for x in nat_tx:
        by_region[finfo(x).get("region_code")] += vw(x) * wt(x)
    per_region = sorted(
        ({"region_code": r, "burden": round(b, 3),
          "saturated_value": round(min(1.0, b / SATURATION_EVENTS) * 100, 2)}
         for r, b in by_region.items()),
        key=lambda d: -d["burden"])
    # The numerator must be the UNROUNDED burden. Taking it from per_region, where it has already
    # been rounded to 3 dp, divides a rounded-up value by an exact one: as the sector decays the
    # burdens shrink until the rounding dominates and the published share exceeds 100% (0.0059
    # presents as 0.006 and prints 101.7% of itself). A share of a whole cannot exceed the whole,
    # so a reader seeing 101.3% learns only that the figure is not to be trusted.
    top_raw = max(by_region.values(), default=0.0)
    top_share = round(min(100.0, 100 * top_raw / raw_burden), 1) if raw_burden and by_region else None

    # (3) Alternative formulations (§23), computed on the same frozen data so a reader (and the
    # red-team) can compare them against the current Model A rather than take it on faith.
    SAT = SATURATION_EVENTS
    model_a = min(1.0, raw_burden / SAT) * 100.0            # A: current global-saturation burden
    prod = 1.0                                              # B: per-region saturation, breadth-aware
    for b in by_region.values():                           #    (probabilistic-OR: each region capped
        prod *= (1 - min(1.0, b / SAT))                    #    at its own saturation, so one theatre
    model_b = 100.0 * (1 - prod) if by_region else 0.0     #    cannot consume the whole proxy)
    intensity_max = max((min(1.0, b / SAT) * 100 for b in by_region.values()), default=0.0)  # C
    model_d = min(1.0, len(nat_tx) / SAT) * 100.0          # D: distinct impaired facilities (a node
    #                                                        hit repeatedly counts once — repeat
    #                                                        strike != repeat capacity)
    alternative_models = {
        "A_current_global_saturation": round(model_a, 2),
        "B_per_region_saturation_breadth_aware": round(model_b, 2),
        "C_breadth_affected_regions": len(by_region),
        "C_intensity_max_region_pct": round(intensity_max, 2),
        "D_distinct_facility_burden": round(model_d, 2),
        "note": (
            "A (current): voltage-weighted facility event-burden / global saturation. B: per-"
            "region saturation combined breadth-aware, so one theatre cannot consume the proxy. "
            "C: breadth (regions) and intensity (worst region) reported SEPARATELY, never one "
            "scalar. D: count of distinct currently-impaired facilities (repeat strikes on a node "
            "count once). E (remove from headline): see esdi_excluding_transmission on the "
            "snapshot. None claims a percent of grid offline."
        ),
    }

    return {
        "saturation_constant": SATURATION_EVENTS,
        "raw_burden": round(raw_burden, 3),
        "saturation_sweep": sweep,
        "distinct_affected_regions": len(by_region),
        "distinct_facilities": len(nat_tx),
        "top_region_share_pct": top_share,
        "per_region_saturated": per_region,
        "alternative_models": alternative_models,
        "note": (
            "Transmission is an event-burden against a saturation constant, not a national-grid "
            "capacity measure. It is dominated by 1-2 theatres and the headline value roughly "
            f"halves/doubles as the saturation constant moves between {sweep[-1]['saturation']} "
            f"and {sweep[0]['saturation']}. Published as a sensitivity, not a tuning knob."
        ),
        "red_team_verdict": (
            "Kept in the headline as 'Transmission disruption burden' after an internal review "
            "(iteration 7). Model A is the least-bad scalar: it is the only formulation that jointly "
            "honours recency, evidence confidence, damage severity and voltage class, is "
            "structurally immune to repeat-strike double-counting (a node's strongest live "
            "trajectory wins, never the sum), and decays on the same evidence-driven horizons as "
            "every sector: the modelled substation and line horizons unless a recovery report "
            "shortens them. Alternatives were measured "
            "and rejected as a headline: B's breadth-awareness is dormant at current magnitudes; D "
            "(distinct-facility count) is the single most misleading number; C (breadth+intensity) "
            "is kept only as a supporting display; E (remove entirely) moves the headline by only "
            "{EX_TX_MOVE} while discarding real sourced signal and is the option most exposed to "
            "the appearance of tuning occupied Crimea ({OCCUPIED_SHARE} of the burden) away. The "
            "honest fix is LABELLING not surgery: it is a disruption BURDEN of a handful of "
            "theatres, never a percent of grid offline, and the ex-transmission counterfactual "
            "(esdi_excluding_transmission) is published so the {EX_TX_MOVE} it would move the "
            "headline is one click away. Its two real wounds — an arbitrary "
            "saturation constant (~4x swing) and single-theatre concentration — are disclosed via "
            "the sweep, the concentration split and these alternatives."
        ),
    }


def _snapshot(incidents, by_facility, facility_info, denominators, region_meta,
              national, regional, timeline, as_of, covered, recovery_by_incident,
              region_context=None, gpp_census=None):
    region_context = region_context or {}
    today = dt.date.fromisoformat(as_of)
    heating = today.month in SCORING["heating_season_months"]

    live = []
    for asset_id, incs in by_facility.items():
        w, driver = _facility_weight(incs, today, recovery_by_incident)
        if w > 0:
            info = facility_info.get(asset_id, {})
            driver_rec = _incident_record(driver, recovery_by_incident) if driver else None
            entry = {
                "asset_id": asset_id,
                "name": info.get("name"),
                "asset_class": info.get("asset_class"),
                "sector": info.get("sector"),
                "region_code": info.get("region_code"),
                "disruption_weight": round(w, 3),
                # Full-precision weight, used where a recomputation must match the headline
                # exactly (transmission sensitivity Model A); not serialised — dropped below.
                "_w_exact": w,
                "event_count": len(incs),
                "latest": max(i["date"] for i in incs),
                # Disclosed, not silent. When two source identities turn out to be one plant
                # the reader is told which ids were folded, because an event_count of 6 on a
                # facility the strike table lists once is otherwise unexplainable.
                "merged_asset_ids": info.get("merged_asset_ids"),
                "driving_incident_id": driver.get("incident_id") if driver else None,
                "recovery": _incident_recovery_state(driver, driver_rec, today),
            }
            live.append(entry)
    live.sort(key=lambda x: -x["disruption_weight"])

    # Transmission-concentration disclosure (red-team, iteration 5). Transmission is an
    # event-burden measure against a small saturation constant, so it is dominated by the
    # freshest strikes in a thinly-populated sector. Surface where the burden actually sits so
    # "transmission N" is not misread as "N% of Russia's grid". The note is built from the data:
    # a sentence naming particular facilities went stale and read as their current status
    # (iteration 23, IA-16).
    tx = []
    for x in live:
        if x["sector"] != "transmission":
            continue
        contrib = _share(facility_info.get(x["asset_id"], {}), denominators) * x["disruption_weight"]
        if contrib > 0:
            tx.append((contrib, x["name"] or x["asset_id"], x["region_code"]))
    tx.sort(reverse=True)
    tx_total = sum(c for c, _, _ in tx) or 1.0
    occupied = {code for code, m in region_meta.items() if m.get("analytic_scope", "aoi") != "aoi"}
    transmission_concentration = {
        "top": [{"name": n, "region_code": rc, "pct": round(c / tx_total * 100, 1)}
                for c, n, rc in tx[:5]],
        "occupied_share_pct": round(sum(c for c, _, rc in tx if rc in occupied) / tx_total * 100, 1),
    }
    transmission_concentration["note"] = _concentration_note(
        len(tx), len({rc for _, _, rc in tx}), transmission_concentration["occupied_share_pct"])
    tx_esdi_excluded = {code for code, m in region_meta.items() if not m.get("esdi_included", True)}
    transmission_sensitivity = _transmission_sensitivity(live, facility_info, tx_esdi_excluded)
    # Model E (§23): the headline recomputed WITHOUT transmission — the counterfactual the
    # "remove transmission from the ESDI" option would produce, disclosed so the choice is visible.
    _sw = SCORING["sector_weights"]
    _nat_final = {s: (national["sectors"][s][-1] or 0.0) / 100.0 for s in SECTORS}
    _covered_no_tx = [s for s in covered if s != "transmission"]
    esdi_excluding_transmission = _composite(_nat_final, _sw, _covered_no_tx) if _covered_no_tx else None
    transmission_sensitivity["alternative_models"]["E_esdi_if_transmission_removed"] = esdi_excluding_transmission
    # The iteration-7 red-team verdict used to hand-quote the figures it argued from (+0.39 of
    # movement, ~45% occupied share). Both decay: by 2026-10-01 the move had become +0.09 and had
    # changed SIGN, so a shipped, UI-rendered verdict was arguing from a number that no longer
    # existed. The judgement is frozen history; its arithmetic is substituted at build time.
    _esdi_now = national["esdi"][-1]
    _move = ("+0.00" if esdi_excluding_transmission is None
             else f"{esdi_excluding_transmission - _esdi_now:+.2f}")
    transmission_sensitivity["red_team_verdict"] = (
        transmission_sensitivity["red_team_verdict"]
        .replace("{EX_TX_MOVE}", _move)
        .replace("{OCCUPIED_SHARE}", f"{transmission_concentration['occupied_share_pct']:.0f}%"))
    for _x in live:                       # internal full-precision weight — not part of the payload
        _x.pop("_w_exact", None)

    quantified = sum(
        1 for i in incidents
        if i.get("capacity_affected_mw") or i.get("capacity_affected_mtpa")
    )

    regions_out = {}
    for code, meta in region_meta.items():
        r_inc = [i for i in incidents if i.get("region_code") == code]
        struck = {i["asset_id"] for i in r_inc}
        r_live = [x for x in live if x["region_code"] == code]

        finfo = lambda x: facility_info[x["asset_id"]]
        disrupted_gen_mw = sum(
            (finfo(x).get("capacity_mw") or 0) * x["disruption_weight"]
            for x in r_live if finfo(x).get("sector") == "electric_generation"
        )
        installed_mw = denominators["regional"][code]["electric_generation"]
        disrupted_mtpa = sum(
            (finfo(x).get("capacity_mtpa") or 0) * x["disruption_weight"]
            for x in r_live if finfo(x).get("sector") == "refining"
        )
        thermal_disrupted = sum(
            (finfo(x).get("capacity_mw") or 0) * x["disruption_weight"]
            for x in r_live if finfo(x).get("asset_class") == "power_plant_thermal"
        )
        tx_burden = sum(
            _voltage_weight(finfo(x)) * x["disruption_weight"]
            for x in r_live if finfo(x).get("sector") == "transmission"
        )
        tx_ctx = denominators["tx_context"].get(code, {"substations": 0, "lines": 0})
        unresolved = [x for x in r_live if not x["recovery"]["resolved"]]

        # Live facilities in a SCORED sector, split by whether the index can size them. `_share`
        # is 0 exactly when the scorer drops a facility for want of a capacity figure. Read from
        # the full live list, not the 80-row payload copy, so a long tail cannot hide one.
        sized_n, unsized_n = collections.Counter(), collections.Counter()
        for x in r_live:
            sec = finfo(x).get("sector")
            if sec in covered:
                (sized_n if _share(finfo(x), denominators) > 0 else unsized_n)[sec] += 1
        # A scored sector whose every live facility here is unsized has no value in this region:
        # its 0.0 was "nothing to measure against", not "measured, nothing wrong" (AB-04). The
        # series behind it is untouched; only the as-of figure a reader is shown changes.
        region_sectors = {}
        for s in SECTORS:
            v = regional[code]["sectors"][s][-1]
            region_sectors[s] = None if (unsized_n[s] and not sized_n[s]) else v

        # Active-burden decomposition (transparent columns, not a composite): the oldest
        # open impairment, the median open age, and the summed remaining reconstitution
        # time (modelled/estimated horizon minus elapsed) across unresolved facilities.
        open_ages = [x["recovery"]["impairment_age_days"] for x in unresolved
                     if x["recovery"]["impairment_age_days"] is not None]
        backlog_days = sum(
            max(0, (x["recovery"]["reconstitution_horizon_days"] or 0)
                - (x["recovery"]["impairment_age_days"] or 0))
            for x in unresolved
        )
        # The clamp above turns "past its assumed repair time and still counted" into 0 days, the
        # same figure as "nothing outstanding". Count those facilities so the 0 can say which it
        # is (iteration 24, AB-10). The backlog itself is unchanged.
        past_horizon = sum(
            1 for x in unresolved
            if x["recovery"]["reconstitution_horizon_days"] is not None
            and x["recovery"]["impairment_age_days"] is not None
            and x["recovery"]["impairment_age_days"] >= x["recovery"]["reconstitution_horizon_days"]
        )
        affected_sectors = sorted({facility_info[x["asset_id"]].get("sector")
                                   for x in unresolved if facility_info[x["asset_id"]].get("sector")})

        # A disrupted plant or refinery with no capacity figure was summed as 0 MW / 0 MTPA, so
        # the effect read as a measured 0.0. Where nothing disrupted here can be sized, the
        # effect is null, with its reason in effects_null_reasons (iteration 24, AB-04).
        gen_unmeasured = bool(unsized_n["electric_generation"] and not sized_n["electric_generation"])
        ref_unmeasured = bool(unsized_n["refining"] and not sized_n["refining"])
        thermal_live = [x for x in r_live if finfo(x).get("asset_class") == "power_plant_thermal"]
        thermal_unmeasured = bool(thermal_live) and not any(finfo(x).get("capacity_mw") for x in thermal_live)
        effects = {
            "generation_margin": None if gen_unmeasured else _pct(disrupted_gen_mw, installed_mw),
            "fuel_production": (None if ref_unmeasured
                                else _pct(disrupted_mtpa, denominators["national"]["refining"])),
            "logistics": round(
                sum(x["disruption_weight"] for x in r_live
                    if finfo(x).get("sector") == "oil_logistics"), 2
            ),
            # Transmission is event-burden, not capacity: show the weighted burden and
            # the tracked network context, never a "% offline".
            "transmission_burden": round(tx_burden, 2),
            "heating_season_exposure": (None if thermal_unmeasured
                                        else _heating_exposure(thermal_disrupted, installed_mw, heating)),
            "repair_burden": len(unresolved),
            # Events per struck facility has no value where nothing was struck: null, not 0.00
            # (iteration 24, AB-11).
            "recurrence": round(len(r_inc) / len(struck), 2) if struck else None,
        }
        effects.update({k: None for k in NOT_MODELLED})

        # Regional Disruption INTENSITY: disrupted vs the REGION's own tracked base, not
        # the national base (which the ESDI "contribution" uses). Only sectors with a
        # genuine regional denominator are scored; refining/oil-logistics have no reliable
        # per-region capacity base, so they are excluded and reported as missing rather
        # than treated as zero. A region disrupted in an unmeasurable sector shows that
        # gap instead of a falsely low intensity.
        intensity = _regional_intensity(
            code, r_live, facility_info, installed_mw, tx_burden,
        )

        regions_out[code] = {
            "code": code,
            "name": meta["name"],
            "district": meta["district"],
            "country": meta["country"],
            "esdi_included": meta.get("esdi_included", True),
            "analytic_scope": meta.get("analytic_scope", "aoi"),
            "sovereignty": meta.get("sovereignty"),
            "de_facto_control": meta.get("de_facto_control"),
            "status_note": meta.get("status_note"),
            "esdi": regional[code]["esdi"][-1],
            "sectors": region_sectors,
            # Scored sectors with live disruption here at a facility carrying no capacity figure.
            # A sector listed here is null above when nothing in it is sized, and a lower bound
            # when something is.
            "unsized_sectors": sorted(unsized_n),
            "incident_count": len(r_inc),
            "struck_facility_count": len(struck),
            "live_disruption_count": len(r_live),
            "unresolved_count": len(unresolved),
            # Nothing unresolved has no oldest age: null, as the median already was (AB-11).
            "oldest_unresolved_days": max(open_ages) if open_ages else None,
            "median_unresolved_age_days": _median(open_ages),
            "reconstitution_backlog_days": round(backlog_days),
            "past_modelled_horizon_count": past_horizon,
            "affected_sectors": affected_sectors,
            # 0 MW means the generation census holds no plant here, not that the region has no
            # generation: Crimea carries struck plants the census does not list. No capacity
            # figure is null, never 0 (iteration 23, F8).
            "installed_mw": round(installed_mw) if installed_mw else None,
            "tracked_substations": tx_ctx["substations"],
            "tracked_transmission_lines": tx_ctx["lines"],
            "regional_intensity": intensity,
            # Structural context only: population POTENTIALLY exposed, never population
            # actually affected. A civilian effect is only ever a sourced incident.
            "population_millions": (region_context.get(code) or {}).get("population_millions"),
            "effects": effects,
        }

    return {
        "as_of": as_of,
        "esdi": national["esdi"][-1],
        # §27: a SENSITIVITY under the explicitly-false assumption that the uncovered gas & coal
        # sectors are zero — NOT a second valid ESDI. Named to make the assumption unmissable.
        # `esdi_all_sectors` is kept as a deprecated alias for N-1 payload compatibility.
        "uncovered_zero_assumption_sensitivity": national["esdi_all_sectors"][-1],
        "esdi_all_sectors": national["esdi_all_sectors"][-1],  # DEPRECATED alias (§27); use the field above
        # Model E (§23): the headline if transmission were removed from the composite entirely.
        "esdi_excluding_transmission": esdi_excluding_transmission,
        "esdi_renormalization_note": (
            "The headline ESDI renormalises the covered sectors (their weights sum to less than 1 "
            "because gas and coal are uncovered). The 'uncovered-zero-assumption sensitivity' is "
            "the same figure computed under the explicitly FALSE assumption that gas and coal are "
            "zero; the gap is the uplift that excluding them adds. It is a sensitivity, not a "
            "measured ESDI — unknown stays unknown. Gas carries documented strikes that are not "
            "scored, for want of a defensible denominator."
        ),
        "sectors": {s: national["sectors"][s][-1] for s in SECTORS},
        "sectors_covered": covered,
        "sectors_uncovered": [s for s in SECTORS if s not in covered],
        "transmission_concentration": transmission_concentration,
        "transmission_sensitivity": transmission_sensitivity,
        "heating_season": heating,
        "denominators": {
            "refining_mtpa": round(denominators["national"]["refining"], 1),
            "electric_generation_mw": round(denominators["national"]["electric_generation"]),
            "transmission_saturation_events": SATURATION_EVENTS,
        },
        # A denominator without its census date is a number a reader will assume is current.
        # WRI's Russian rows stop at commissioning year 2018 and it has no retirement field, so
        # this one is neither current nor correctable from the sources in this repo. Stating that
        # is a LABEL, not a score change: see docs/GENERATION_DENOMINATOR_AUDIT.md, which measures
        # the headline's exposure to the error at +/-0.005 ESDI — below published precision.
        "denominator_basis": {
            "electric_generation_mw": {
                "source": "WRI Global Power Plant Database v1.3.0",
                "census_vintage": "2018 (newest Russian commissioning year; no retirement field)",
                "source_frozen": "2022-01-26",
                "known_bias": "over-counts post-2018 retirements, under-counts post-2018 additions",
                "audit": "docs/GENERATION_DENOMINATOR_AUDIT.md",
            },
            "refining_mtpa": {
                "source": "curated refinery registry (data/curated/refineries_canonical.csv)",
                "census_vintage": "maintained per incident; its completeness is stated under refining denominator completeness",
            },
        },
        "incident_total": len(incidents),
        "incidents_with_quantified_capacity": quantified,
        "assessed_degradation": _assessed_degradation(incidents, live, facility_info, today),
        "recovery_stats": _recovery_stats(live, incidents, recovery_by_incident, facility_info),
        "coverage_detail": _coverage_detail(incidents, recovery_by_incident),
        # Experimental, non-headline measures (§18). Kept in a separate namespace so nothing can
        # mistake them for the composite. Gas processing is the first: a within-census share.
        "experimental_indices": {
            "gas_processing": _gas_processing_index(gpp_census, live, today),
        },
        "live_disruptions": live[:80],
        # COMPLETE recovery-evidence log, independent of live_disruptions (iteration 8 defect
        # fix). live_disruptions holds only facilities whose disruption weight is still > 0 and
        # is capped at 80, so a FULLY-RECOVERED facility drops out of it entirely — which made
        # it unusable as a source for "what restoration evidence arrived recently". This array
        # is derived from the same recovery_by_incident map that recovery_stats already counts,
        # so it is presentation/data-access only and changes no score.
        "recovery_events": _recovery_events(incidents, recovery_by_incident, facility_info),
        "regions": regions_out,
        "not_modelled": NOT_MODELLED,
        # Why a regional effect can be null. Said once here rather than on 80 regions.
        "effects_null_reasons": EFFECTS_NULL_REASONS,
    }


# The statuses whose observed_date is a RESTORATION date. A partial restart's observed_date is
# the restart, which is already emitted as its own partial_restart row.
RESTORED_STATUSES = ("substantially_restored", "fully_reconstituted")


def _recovery_events(incidents, recovery_by_incident, facility_info):
    """Every dated restoration observation in the corpus, one row per (episode, evidence date).

    Exists so a client can ask "what recovery evidence landed in this window?" without going
    through live_disruptions, which is a CURRENT-IMPAIRMENT view: it excludes facilities whose
    weight has decayed to zero and is truncated, and therefore systematically hides exactly the
    fully-restored episodes such a question is about.

    Deduplicated by (episode, date-kind) on the same principle recovery_stats uses: rows are not
    sample size, distinct episodes are. Emits both kinds of dated evidence and says which is
    which, so a partial restart is never silently counted as a full restoration.
    """
    inc_by_id = {i["incident_id"]: i for i in incidents}
    seen = set()
    events = []
    for incident_id, rec in sorted(recovery_by_incident.items()):
        inc = inc_by_id.get(incident_id)
        if inc is None:
            continue  # orphaned record (episode merged/removed) — same rule as recovery_stats
        episode = inc.get("episode_id") or incident_id
        asset_id = inc.get("asset_id")
        info = facility_info.get(asset_id, {})
        _h, kind, _c = recovery.assess(inc.get("asset_class"), rec)
        status = rec.get("recovery_status")
        family = rec.get("evidence_family") or recovery.evidence_family(status, rec.get("recovery_kind"))
        # A record can carry a full-restoration date and/or a partial-restart date; both are
        # dated restoration evidence, and each is emitted once per episode. The restoration row
        # needs a RESTORED status as well as a date: a partial-restart record also fills
        # observed_date (with its restart date), and emitting it as "restoration observed" showed
        # one restart twice, once as a restoration (iteration 24 red team, M-02).
        restored = status in RESTORED_STATUSES
        for date_kind, date_value in (
            ("observed_restoration", rec.get("observed_date") if restored else None),
            ("partial_restart", rec.get("partial_operations_resumed_at")),
        ):
            if not date_value:
                continue
            key = (episode, date_kind)
            if key in seen:
                continue
            seen.add(key)
            events.append({
                "incident_id": incident_id,
                "episode_id": episode,
                "asset_id": asset_id,
                "asset_name": inc.get("asset_name") or info.get("name"),
                "asset_class": inc.get("asset_class"),
                "sector": SECTOR_OF_CLASS.get(inc.get("asset_class")),
                "region_code": inc.get("region_code") or info.get("region_code"),
                "incident_date": inc.get("date"),
                # The date the evidence attaches to — what a trailing-window query filters on.
                "evidence_date": date_value,
                "evidence_date_kind": date_kind,
                "recovery_status": status,
                "recovery_kind": rec.get("recovery_kind"),
                "evidence_family": family,
                "scoring_evidence_kind": kind,
                "observed_days": rec.get("observed_days"),
                # Whether THIS row is one of recovery_stats.observed_restoration_episodes — i.e.
                # it contributes an observed DURATION to the medians. A record can carry a real
                # restoration date while its duration is modelled or absent: that is still
                # restoration evidence, but it is not a median sample. Keeping the two counts
                # separate stops "evidence arrived" from being read as "duration measured".
                "counts_toward_observed_episodes": bool(
                    date_kind == "observed_restoration"
                    and kind == "observed"
                    and rec.get("observed_days")
                ),
                "what_source_establishes": rec.get("what_source_establishes"),
                "source_quality": rec.get("source_quality"),
                "sources": rec.get("sources", []),
            })
    events.sort(key=lambda e: (e["evidence_date"], e["episode_id"], e["evidence_date_kind"]))
    return events


def _assessed_degradation(incidents, live, facility_info, today):
    """Concept 2: degradation actually quantified by sources, kept separate from exposure.

    Exposure counts capacity sitting at disrupted sites; assessed degradation counts
    only capacity a source explicitly said was lost. Today that is almost nothing, and
    saying so plainly is the point.
    """
    quantified = [
        i for i in incidents
        if i.get("capacity_affected_mw") or i.get("capacity_affected_mtpa") or i.get("capacity_affected_pct")
    ]
    return {
        "quantified_incident_count": len(quantified),
        "total_incident_count": len(incidents),
        "quantified_mw": round(sum(i.get("capacity_affected_mw") or 0 for i in quantified), 1),
        "quantified_mtpa": round(sum(i.get("capacity_affected_mtpa") or 0 for i in quantified), 2),
        "note": (
            "Assessed degradation counts only capacity a source explicitly quantified. "
            "It is deliberately distinct from exposure, which counts capacity at disrupted "
            "sites regardless of measured loss."
        ),
    }


def _median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    mid = n // 2
    return vals[mid] if n % 2 else round((vals[mid - 1] + vals[mid]) / 2, 1)


# A median observed restoration is shown only with at least this many DISTINCT recovery
# EPISODES (not records). Iteration 3 raised this to 5 and made it episode-based, so a
# multi-day strike counted once and the median is never "median-of-few".
MIN_MEDIAN_EPISODES = 5
# A per-CLASS median needs fewer episodes than the pooled one, because episodes within one
# infrastructure class are commensurable (§12). The pooled cross-class median is kept only as
# labelled "mixed-infrastructure evidence", never a generic repair time.
MIN_SECTOR_MEDIAN_EPISODES = 3


def _recovery_stats(live, incidents, recovery_by_incident, facility_info):
    """Concept 3: incident-level reconstitution statistics, counted by DISTINCT EPISODE.

    Row count is not sample size: a multi-day strike, or the same episode recorded
    twice, must not inflate n. Observed durations are collected per unique episode_id, so
    the median rests on independent disruption/recovery sequences.
    """
    unresolved = [x for x in live if not x["recovery"]["resolved"]]
    resolved = [x for x in live if x["recovery"]["resolved"]]

    inc_by_id = {i["incident_id"]: i for i in incidents}

    # Deduplicate recovery evidence by episode before counting anything.
    records = 0
    observed_by_episode = {}   # episode_id -> observed days (first seen)
    partial_episodes, full_episodes, estimate_episodes = set(), set(), set()
    substantial_episodes = set()
    obs_by_sector = collections.defaultdict(dict)  # sector -> {episode: days}
    obs_family_by_sector = collections.defaultdict(dict)  # sector -> {episode: evidence family}
    partial_by_sector = collections.defaultdict(set)  # sector -> {episode} (partial restarts)
    by_family = collections.defaultdict(set)  # §15: evidence_family -> {episode}
    for incident_id, rec in recovery_by_incident.items():
        inc = inc_by_id.get(incident_id)
        if inc is None:
            continue  # orphaned record (episode merged/removed) — ignored, not counted
        records += 1
        episode = inc.get("episode_id") or incident_id
        _h, kind, _c = recovery.assess(inc.get("asset_class"), rec)
        status = rec.get("recovery_status")
        sector = SECTOR_OF_CLASS.get(inc.get("asset_class"))
        fam = rec.get("evidence_family") or recovery.evidence_family(status, rec.get("recovery_kind"))
        by_family[fam].add(episode)
        if status == "partial_restart":
            partial_episodes.add(episode)
            if sector:
                partial_by_sector[sector].add(episode)
        # Two different claims, counted apart (iteration 24 red team, M-01). Only a source that
        # says the facility was fully reconstituted is a full reconstitution; a substantial
        # restoration is a weaker claim, and folding it in labelled 10 episodes "full
        # reconstitutions" where the evidence has 2.
        if status == "fully_reconstituted":
            full_episodes.add(episode)
        elif status == "substantially_restored":
            substantial_episodes.add(episode)
        if rec.get("estimate_central_days"):
            estimate_episodes.add(episode)
        if kind == "observed" and rec.get("observed_days") and episode not in observed_by_episode:
            observed_by_episode[episode] = rec["observed_days"]
            if sector:
                obs_by_sector[sector][episode] = rec["observed_days"]
                obs_family_by_sector[sector][episode] = fam

    observed_durations = list(observed_by_episode.values())
    ages = [x["recovery"]["impairment_age_days"] for x in unresolved if x["recovery"]["impairment_age_days"] is not None]
    by_kind = collections.Counter(x["recovery"]["scoring_evidence_kind"] for x in live)

    by_sector = {}
    for sector in SECTORS:
        sect_live = [x for x in live if x.get("sector") == sector]
        if not sect_live and sector not in obs_by_sector:
            continue
        sect_obs = sorted(int(d) for d in obs_by_sector.get(sector, {}).values())
        # The same episodes by evidence family (iteration 24 red team, RE-05). A class median
        # pooled a physical reconstitution (Tuapse, 98 d) with three unit restarts and served
        # "Refining 47d median" as the class's repair time, while the lifecycle says these
        # endpoints are never pooled. A class median is now served only when every observed
        # episode in the class is one family; otherwise only per-family medians, each at the gate.
        fams = collections.defaultdict(list)
        for ep, days in obs_by_sector.get(sector, {}).items():
            fams[obs_family_by_sector[sector][ep]].append(int(days))
        by_family_values = {f: sorted(v) for f, v in sorted(fams.items())}
        mixed = len(by_family_values) > 1
        by_sector[sector] = {
            "disrupted_facilities": len(sect_live),
            "unresolved": sum(1 for x in sect_live if not x["recovery"]["resolved"]),
            "observed_restoration_episodes": len(sect_obs),
            "observed_restoration_values": sect_obs,
            "observed_restoration_by_family": by_family_values,
            "mixed_evidence_families": mixed,
            # Partial restarts are recovery EVIDENCE for the class but not a full-restoration
            # duration — so a class can have partial evidence while showing no observed median.
            "partial_restart_episodes": len(partial_by_sector.get(sector, set())),
            # Per-class median (§12): needs episodes WITHIN the class, all of ONE evidence family;
            # below the gate the UI shows the individual durations, which is honest for a small sample.
            "median_observed_restoration_days":
                _median(sect_obs) if len(sect_obs) >= MIN_SECTOR_MEDIAN_EPISODES and not mixed else None,
            "median_evidence_family":
                next(iter(by_family_values)) if len(sect_obs) >= MIN_SECTOR_MEDIAN_EPISODES and not mixed else None,
            # Each family that clears the gate on its own, so a mixed class still shows what it can.
            "median_by_family": {f: _median(v) for f, v in by_family_values.items()
                                 if len(v) >= MIN_SECTOR_MEDIAN_EPISODES},
        }

    n_episodes = len(observed_durations)
    median_meaningful = n_episodes >= MIN_MEDIAN_EPISODES
    # §12: sectors/classes that clear the per-class gate get their OWN median; these are the
    # only medians a reader should treat as a repair time for that kind of infrastructure.
    sector_medians = {
        sec: m["median_observed_restoration_days"]
        for sec, m in by_sector.items()
        if m["median_observed_restoration_days"] is not None
    }
    # Every (class, evidence family) median that clears the gate, mixed classes included (RE-05).
    sector_family_medians = {sec: m["median_by_family"] for sec, m in by_sector.items() if m["median_by_family"]}
    return {
        # A MODEL count: facilities whose modelled exposure is still above the scoring cutoff and
        # that no usable full-reconstitution report has closed. Not "no restoration report": some
        # carry a partial-restart or restoration report that did not close the disruption (counted
        # next), and a struck facility whose modelled exposure has decayed away is not counted
        # whether or not anyone reported it restored (iteration 23, ESDI-03).
        "unresolved_count": len(unresolved),
        "unresolved_with_recovery_report": sum(
            1 for x in unresolved if x["recovery"]["recovery_status"] not in ("impaired", "unknown")),
        "resolved_count": len(resolved),
        "min_median_episodes": MIN_MEDIAN_EPISODES,
        "min_sector_median_episodes": MIN_SECTOR_MEDIAN_EPISODES,
        # The POOLED median mixes infrastructure classes (a refinery CDU and a substation are
        # not the same repair problem), so it is emitted but explicitly labelled mixed and is
        # never the headline (§11). Prefer sector_medians below where they exist.
        "median_observed_restoration_days": _median(observed_durations) if median_meaningful else None,
        "median_meaningful": median_meaningful,
        "median_is_mixed_infrastructure": True,
        "observed_restoration_episodes": n_episodes,
        "observed_restoration_values": sorted(int(d) for d in observed_durations),
        # §15: episodes by EVIDENCE FAMILY, so the UI never merges a service re-energisation with
        # a physical rebuild. facility_reconstitution is the only family that means the damaged
        # equipment itself returned.
        "evidence_family_counts": {f: len(eps) for f, eps in sorted(by_family.items())},
        # Per-class medians that individually clear MIN_SECTOR_MEDIAN_EPISODES (may be empty), for
        # classes whose observed episodes are all one evidence family; see sector_family_medians.
        "sector_medians": sector_medians,
        "sector_family_medians": sector_family_medians,
        "median_impairment_age_days": _median(ages) if len(ages) >= MIN_MEDIAN_EPISODES else None,
        "impairment_age_sample": len(ages),
        "partial_restart_episodes": len(partial_episodes),
        # Episodes a source reports FULLY reconstituted. Nothing weaker is counted here.
        "full_reconstitution_episodes": len(full_episodes),
        # Episodes reported substantially restored and not also fully reconstituted: a
        # restoration, but not a full reconstitution, so never added to the count above.
        "substantially_restored_episodes": len(substantial_episodes - full_episodes),
        "estimate_episodes": len(estimate_episodes),
        "recovery_record_count": records,
        "evidence_kind_counts": dict(by_kind),
        # Facilities whose decay is modelled although a source reported something about their
        # recovery: a partial restart (display only, by rule) or a restoration with no date.
        # "Modelled" means no observed restoration or sourced estimate DRIVES the decay, not that
        # no source said anything (iteration 24 red team, RE-08).
        "modelled_with_unscored_recovery_report": sum(
            1 for x in live if x["recovery"]["scoring_evidence_kind"] == "modelled"
            and x["recovery"]["recovery_status"] not in ("impaired", "unknown", None)),
        "by_sector": by_sector,
        "note": (
            "Recovery is tracked per incident and counted by DISTINCT EPISODE: a multi-day "
            f"strike counts once. National observed-restoration evidence is n={n_episodes}. A "
            f"per-CLASS median appears only where a class has >= {MIN_SECTOR_MEDIAN_EPISODES} "
            "independent observed episodes of one evidence family; a class whose episodes mix "
            "families shows a median per family instead. The pooled cross-class figure is MIXED-"
            "INFRASTRUCTURE evidence, not a generic repair time, and is never the headline. "
            "'modelled' scoring means no observed restoration or sourced estimate drives the decay "
            "(a partial-restart or undated restoration report may still be shown); a partial "
            "restart (including flow rerouted around a still-damaged node) is recorded but "
            "never treated as full reconstitution."
        ),
    }


def _coverage_detail(incidents, recovery_by_incident=None):
    """Concept 4: transparent, categorical coverage — never a fabricated confidence interval.

    Splits observed event counts by year, sector, region and cause so a reader can see
    where the record is thin. A low count is explicitly ambiguous between low disruption
    and low reporting; that ambiguity is stated, not resolved with false precision.
    """
    recovery_by_incident = recovery_by_incident or {}

    def bucket(key):
        c = collections.Counter()
        for i in incidents:
            c[key(i)] += 1
        return dict(sorted(c.items()))

    # Evidence-availability matrix: how many events in each sector carry recovery and
    # cost evidence, so the reader can see where sourcing is thin along each dimension.
    evidence_matrix = {}
    for i in incidents:
        sector = SECTOR_OF_CLASS.get(i.get("asset_class"), "other")
        row = evidence_matrix.setdefault(sector, {"events": 0, "recovery": 0, "cost": 0})
        row["events"] += 1
        if i.get("incident_id") in recovery_by_incident:
            row["recovery"] += 1
        if i.get("repair_cost_reported_usd_m") or i.get("repair_cost_estimate_low_usd_m"):
            row["cost"] += 1

    return {
        "by_year": bucket(lambda i: i["date"][:4]),
        "by_sector": bucket(lambda i: SECTOR_OF_CLASS.get(i.get("asset_class"), "other")),
        "by_cause": bucket(lambda i: i.get("cause") or "unknown"),
        "by_district": bucket(lambda i: i.get("_district") or "unknown"),
        "evidence_matrix": evidence_matrix,
        "note": (
            "Counts of enumerated events only. A low count may mean genuinely low "
            "disruption OR thin open-source reporting for that bucket; this dataset "
            "cannot always distinguish the two, and does not pretend to."
        ),
    }


def _heating_exposure(thermal_disrupted_mw, installed_mw, heating):
    """Thermal generation exposure while the heating season is on. Out of season the question
    does not apply, so the value is None with its reason in snapshot.effects_null_reasons; it
    used to be 0.0, a measured zero for something nobody measured (iteration 23, F8)."""
    return _pct(thermal_disrupted_mw, installed_mw) if heating else None


def _pct(part, whole):
    """A percentage, or None when there is no denominator. 0.0 would claim a measured zero for a
    region with no capacity figure at all (Crimea's generation, iteration 23, F8)."""
    return round(part / whole * 100, 2) if whole else None
