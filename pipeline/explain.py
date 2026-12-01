"""Machine-generated decomposition of every headline number (iteration 11 §2-§6).

WHY THIS LIVES IN THE PIPELINE AND NOT IN REACT. The dashboard asks a reader to trust a composite
built from weights, renormalisation, capacity shares, a saturation proxy, damage multipliers and
time decay. If the frontend re-derived any of that in order to explain it, there would be two
scoring models: the real one and the one shown to the analyst. They would drift, and the
explanation would eventually be a confident lie about a number it no longer describes.

So the decomposition is computed HERE, beside the arithmetic it explains, from the same inputs —
and, for the per-incident factors, by the same function that produced the score.

RAW IS AUTHORITATIVE; DISPLAY IS DERIVED. The contract this file guarantees is

    sum(c["raw_index_points"]) == raw composite        (machine precision)
    round(raw composite, 2)    == published ESDI

Both are exact. The two-decimal figures beside them are a rendering of that arithmetic, and six
independent roundings can leave the displayed components summing a hundredth away from the
displayed total. That residual is published as `display_rounding_residual` and named as rounding.
It is never absorbed into a sector to make the column add up — an explanation that quietly
reassigns a residual has stopped describing the model.

MECHANISMS DIFFER BY SECTOR. Refining, oil logistics and generation divide a facility's capacity
by a national capacity base. Transmission does not: it counts weighted facility-events against a
chosen saturation constant. Emitting both as "share" would tell a reader transmission measures
percent-of-grid-offline, which it does not. Each contribution therefore names its own mechanism
and carries only the fields that mechanism actually has.
"""

from pipeline.config import METHODOLOGY_DIR, SECTORS
from pipeline.util import read_json

# What kind of number each sector is, as methodology/scoring.json declares it. Read from there
# rather than restated here, so the published basis cannot drift from the declared one.
SECTOR_BASIS = {k: v for k, v in read_json(METHODOLOGY_DIR / "scoring.json")["sector_basis"].items()
                if not k.startswith("_")}

# How each sector turns a disrupted facility into sector points. Not cosmetic: the Inspector
# renders different fields per mechanism, and conflating them is the specific misreading the
# transmission proxy has always been vulnerable to.
MECHANISM = {
    "refining": "capacity_share",
    "oil_logistics": "capacity_share",
    "electric_generation": "capacity_share",
    "transmission": "event_burden",
    "gas": "unscored",
    "coal": "unscored",
}

# The ways a published 0.00 can arise. They are different facts and the UI must be able to say
# which one applies; collapsing them is how UNKNOWN silently becomes ZERO.
ZERO_NO_IMPAIRMENT = "NO_RECORDED_IMPAIRMENT"
ZERO_UNCOVERED_ONLY = "IMPAIRMENT_ONLY_IN_UNCOVERED_SECTOR"
ZERO_UNSIZED = "COVERED_IMPAIRMENT_WITH_NO_CAPACITY_FIGURE"
ZERO_ROUNDS_TO_ZERO = "COVERED_SECTOR_SIGNAL_ROUNDS_TO_ZERO"
ZERO_NOT_APPLICABLE = "NOT_APPLICABLE"

ZERO_NOTES = {
    ZERO_NO_IMPAIRMENT:
        "No facility here is contributing to the index on this date. That is not a positive "
        "finding that nothing is wrong, and it is not the same as nothing ever having happened: "
        "an event decays below the scoring cutoff without being repaired, so a region with "
        "recorded history can read 0.00 while its damage stands. Absence of a report is also "
        "not absence of damage.",
    ZERO_UNCOVERED_ONLY:
        "Disruption reported here falls only in sectors with no capacity denominator, which "
        "are excluded from the composite. This reads 0.00 because the index cannot score it, "
        "NOT because nothing happened.",
    ZERO_UNSIZED:
        "Disruption is reported here in a sector the index DOES score, but the affected "
        "facilities carry no capacity figure, so there is nothing to measure them against and "
        "they contribute 0.00. That is a gap in the inventory, NOT because nothing happened.",
    ZERO_ROUNDS_TO_ZERO:
        "There is a real but very small contribution here that rounds to 0.00 at two decimal "
        "places. The raw value is published alongside so it is not mistaken for absence.",
    ZERO_NOT_APPLICABLE:
        "The composite is not defined here: no sector has a usable denominator.",
}


def _r(x, n=2):
    return round(x + 0.0, n)


def _classify_zero(raw_total, unscored_sectors, has_covered_denominator, unsized_sectors=()):
    """Which kind of zero a 0.00 is. Returns None when the figure is not actually zero."""
    if _r(raw_total) != 0.0:
        return None
    if not has_covered_denominator:
        return ZERO_NOT_APPLICABLE
    # A real signal too small to survive two-decimal display is not an absence, and saying so
    # is the difference between "nothing here" and "something here, below the resolution shown".
    if raw_total > 0:
        return ZERO_ROUNDS_TO_ZERO
    # Checked BEFORE the uncovered case, because a region with covered-sector impairment is not
    # one whose impairment is "only in an uncovered sector".
    #
    # This branch exists because of a case found by building the dataset at a future date:
    # Crimea kept two live electric-generation disruptions whose facilities are not in the asset
    # inventory, so `_share` returned 0 for both, the region's raw total was exactly 0.0, and the
    # payload told a reader "Nothing is recorded as impaired" about a region with live recorded
    # impairment. An unsized facility is an UNKNOWN magnitude, and an unknown is not a zero.
    if unsized_sectors:
        return ZERO_UNSIZED
    if unscored_sectors:
        return ZERO_UNCOVERED_ONLY
    return ZERO_NO_IMPAIRMENT


def _renormalisation_note(covered):
    """Which sectors are out, and what the ones that are in actually measure. The old note said
    every included sector has a capacity denominator; transmission has none and is scored as an
    event-burden count, so the headline is not one capacity share (iteration 23, ESDI-07)."""
    out = [s for s in SECTORS if s not in covered]
    burden = [s for s in covered if MECHANISM.get(s) == "event_burden"]
    note = (f"{', '.join(out) if out else 'No sector'} {'has' if len(out) == 1 else 'have'} no basis "
            "for a value and are EXCLUDED, with the remaining weights renormalised, rather than "
            "counted as zero. An absent measurement is not evidence of no disruption.")
    if burden:
        note += (f" {', '.join(burden).capitalize()} has no capacity denominator either: it is "
                 "included as a count of disrupted facilities against a saturation point, so its "
                 "part of the headline is an event-burden figure, not a capacity share.")
    return note


def headline_explanation(sector_fracs, weights, covered, esdi, raw_esdi, as_of, sensitivities):
    """Decompose the national composite into per-sector index points.

    `sector_fracs` are the UNROUNDED fractions the composite was actually built from, not the
    rounded percentages published in `snapshot.sectors`. Using the published ones would inject
    rounding error into an identity that is supposed to be exact at machine precision.
    """
    total_w = sum(weights[s] for s in covered)
    contributions = []
    raw_total = 0.0
    display_total = 0.0
    for s in SECTORS:
        included = s in covered
        if not included:
            # An excluded sector has no value, no effective weight and adds no points: null,
            # never 0.0. A row of zeros read as "measured, contributes nothing", which is the
            # unknown-as-zero confusion the exclusion exists to avoid (iteration 24, AB-05).
            # Nothing is added to the totals below, because the composite never saw it.
            contributions.append({
                "sector": s,
                "mechanism": MECHANISM[s],
                "included": False,
                "sector_value": None,
                "raw_sector_value": None,
                "nominal_weight": weights[s],
                "effective_weight": None,
                "raw_effective_weight": None,
                "index_points": None,
                "raw_index_points": None,
                "excluded_reason": "no capacity denominator; weight redistributed across covered sectors",
            })
            continue
        v = min(1.0, sector_fracs.get(s, 0.0))
        eff = (weights[s] / total_w) if total_w else 0.0
        raw_pts = eff * v * 100
        raw_total += raw_pts
        display_pts = _r(raw_pts)
        display_total += display_pts
        contributions.append({
            "sector": s,
            "mechanism": MECHANISM[s],
            "included": True,
            "sector_value": _r(v * 100),
            "raw_sector_value": v * 100,
            "nominal_weight": weights[s],
            "effective_weight": _r(eff, 4),
            "raw_effective_weight": eff,
            # The whole point: what this sector adds to the headline, in the headline's own units.
            "index_points": display_pts,
            "raw_index_points": raw_pts,
            "excluded_reason": None,
        })

    residual = _r(display_total - _r(raw_total))
    return {
        "value": esdi,
        "raw_value": raw_esdi,
        "as_of": as_of,
        "covered": list(covered),
        "uncovered": [s for s in SECTORS if s not in covered],
        "nominal_weights": {s: weights[s] for s in SECTORS},
        "effective_weights": {c["sector"]: c["effective_weight"] for c in contributions},
        "contributions": contributions,
        "sum_of_contributions": _r(raw_total),
        "raw_sum_of_contributions": raw_total,
        # What the visible two-decimal column actually adds up to — a different number from the
        # rounded total whenever the individual roundings do not cancel.
        "display_sum_of_contributions": _r(display_total),
        "display_rounding_residual": residual,
        "rounding_note": (
            None if residual == 0.0 else
            f"The two-decimal components above sum to {_r(display_total)}, a difference of "
            f"{residual} from the published {esdi}. That difference is display rounding, not a "
            "missing contribution: the underlying values reconcile exactly."
        ),
        # The authoritative identities. Both are exact; neither carries a tolerance.
        "reconciles_raw": abs(raw_total - raw_esdi) <= 1e-9,
        "reconciles_published": _r(raw_esdi) == esdi,
        # Older field name, kept meaning the same thing: the raw identity holds.
        "reconciles": abs(raw_total - raw_esdi) <= 1e-9,
        "renormalisation_note": _renormalisation_note(covered),
        "decay": {
            "form": "contribution x 0.5 ^ (days_elapsed / half_life_days)",
            "half_life_source": (
                "recovery evidence where it exists (observed beats estimated), otherwise a "
                "modelled per-asset-class fallback"
            ),
            "note": (
                "A falling ESDI means modelled impairment decayed with time. That is NOT by "
                "itself evidence that anything was repaired."
            ),
        },
        "sensitivities": sensitivities,
    }


def _contribution_trace(x, info, share, sector, trace):
    """One facility's line in a sector, with the factors that produced it.

    `trace` is the dict `_weight_trace` returned for the incident currently driving this
    facility — the same call that produced the score, not a reconstruction of it.
    """
    mech = MECHANISM.get(sector, "unscored")
    rec = x.get("recovery") or {}
    # Two ways a live facility adds nothing, neither of them a measured zero (iteration 24,
    # AB-01/AB-05). An unscored sector has no capacity base at all. A capacity-share facility
    # with no capacity figure has no numerator: `share` is 0 exactly when the scorer dropped it.
    # Both serve null points with the reason, never 0.00 points at a 0.00% share.
    unscored = mech == "unscored"
    unsized = mech == "capacity_share" and share <= 0
    raw_pts = None if (unscored or unsized) else share * x["disruption_weight"] * 100
    out = {
        "asset_id": x["asset_id"],
        "name": x.get("name"),
        "asset_class": x.get("asset_class"),
        "region_code": x.get("region_code"),
        "driving_incident_id": x.get("driving_incident_id"),
        "mechanism": mech,
        # The impairment multiplier: how damaged, how well attested, how long ago.
        "impairment_weight": _r(x["disruption_weight"], 4),
        # This facility's own addition to the sector value, in sector percentage points.
        "sector_points": None if raw_pts is None else _r(raw_pts, 4),
        "raw_sector_points": raw_pts,
        "recovery_status": rec.get("recovery_status"),
        "evidence_kind": rec.get("scoring_evidence_kind"),
        "evidence_family": rec.get("evidence_family"),
    }

    if mech == "capacity_share":
        out["capacity_share_pct"] = None if unsized else _r(share * 100, 4)
        out["capacity_basis"] = ("capacity_mtpa" if sector in ("refining", "oil_logistics")
                                 else "capacity_mw")
        out["capacity_value"] = info.get(out["capacity_basis"])
        out["unsized"] = unsized
        if unsized:
            out["unsized_reason"] = (
                "No capacity figure for this facility, so there is nothing to measure it against "
                "the sector's capacity base and it adds nothing to the index. Not measured, not zero.")
    elif mech == "unscored":
        out["unscored_reason"] = (
            "Recorded, not scored: this sector has no capacity base, so the facility adds nothing "
            "to the index. Excluded is not zero.")
    elif mech == "event_burden":
        # NOT a capacity share, and deliberately not named like one. This facility is one
        # voltage-weighted event counted against a chosen saturation constant.
        out["event_burden_units"] = _r(share * 100, 4)
        out["voltage_kv"] = info.get("voltage_kv")
        out["burden_note"] = (
            "One voltage-weighted facility-event against the saturation constant. This is not a "
            "share of transmission capacity and implies nothing about how much grid is offline."
        )

    if trace:
        out["impairment_trace"] = {
            "confidence_weight": _r(trace["confidence_weight"], 4),
            "cause_weight": _r(trace["cause_weight"], 4),
            "damage_severity": _r(trace["damage_severity"], 4),
            "initial_impairment": _r(trace["initial_impairment"], 4),
            "days_elapsed": trace["days_elapsed"],
            "half_life_days": trace["half_life_days"],
            "half_life_kind": trace["half_life_kind"],
            "decay_factor": _r(trace["decay_factor"], 4),
            "reconstitution_cap_applied": trace["reconstitution_cap_applied"],
            "form": "confidence x cause x damage_severity x 0.5^(days/half_life)",
        }
    return out


def sector_explanations(sector_fracs, denominators, snapshot, live, facility_info,
                        share_fn, saturation_events, trace_fn=None):
    """Per sector: what the denominator is, what is contributing now, and what is wrong with it."""
    basis = SECTOR_BASIS
    dbasis = snapshot.get("denominator_basis") or {}
    out = {}
    for s in SECTORS:
        contributing = []
        for x in live:
            info = facility_info.get(x["asset_id"]) or {}
            if info.get("sector") != s:
                continue
            trace = trace_fn(x["asset_id"], x.get("driving_incident_id")) if trace_fn else None
            contributing.append(
                _contribution_trace(x, info, share_fn(info, denominators), s, trace))
        # Measured facilities first, largest first; the unmeasured ones (null points) after them.
        contributing.sort(key=lambda c: (c["sector_points"] is None,
                                         -c["sector_points"] if c["sector_points"] is not None else 0))

        raw_value = min(1.0, sector_fracs.get(s, 0.0)) * 100
        scored = MECHANISM[s] != "unscored"
        # The sum identity is over the facilities the index measured. An unsized or unscored
        # facility carries null points and is skipped by name, not counted as 0.0.
        measured = [c["raw_sector_points"] for c in contributing if c["raw_sector_points"] is not None]
        raw_sum = sum(measured) if scored else None
        unsized_count = sum(1 for c in contributing if c.get("unsized"))
        entry = {
            "sector": s,
            "basis": basis[s],
            "mechanism": MECHANISM[s],
            # An unscored sector has no value, not a value of zero (iteration 23, F8).
            "value": _r(raw_value) if scored else None,
            "raw_value": raw_value if scored else None,
            "contributing": contributing,
            "contributing_count": len(contributing),
            # Live facilities in this sector that carry no capacity figure: counted, never sized.
            "unsized_count": unsized_count,
            "sum_of_contributions": _r(raw_sum) if raw_sum is not None else None,
            "raw_sum_of_contributions": raw_sum,
            "limitations": [],
            "denominator": None,
        }
        # A sector reading 0.00 while facilities are live is a rounding artefact, not an absence.
        # An unscored sector has no value, so there is no zero to explain: the classifier was
        # written for a composite, and on a single sector without a denominator it said "no
        # sector has a usable denominator" beside four that do (iteration 24, AB-06).
        entry["zero_basis"] = _classify_zero(raw_value, [], scored) if scored else None
        entry["zero_note"] = ZERO_NOTES.get(entry["zero_basis"]) if entry["zero_basis"] else None
        if not scored:
            n = len(contributing)
            entry["unscored_note"] = (
                "This sector has no capacity base, so it is not scored. "
                f"{n} {'facility carries' if n == 1 else 'facilities carry'} live recorded "
                "disruption here that the index does not count. Excluded is not zero.")

        if s in ("refining", "oil_logistics"):
            rb = dbasis.get("refining_mtpa") or {}
            entry["denominator"] = {
                "value": _r(denominators["national"].get(s, 0), 1),
                "unit": "MTPA",
                "source": rb.get("source"),
                "vintage": rb.get("census_vintage"),
            }
            rr = snapshot.get("refinery_reconciliation") or {}
            if s == "refining":
                entry["denominator"]["facility_count"] = rr.get("denominator_refineries")
                entry["denominator"]["completeness_pct"] = rr.get("denominator_coverage_pct")
                entry["limitations"].append(
                    "The capacity base is Russia-only, while the monitored area also includes "
                    "Belarus and Crimea.")
            else:
                entry["limitations"].append(
                    "Oil logistics has NO published throughput denominator. It borrows the "
                    "refining capacity base as a proxy, so this value is a share of refining "
                    "capacity, not of terminal throughput.")
        elif s == "electric_generation":
            gb = dbasis.get("electric_generation_mw") or {}
            entry["denominator"] = {
                "value": denominators["national"].get(s, 0),
                "unit": "MW",
                "source": gb.get("source"),
                "vintage": gb.get("census_vintage"),
                "known_bias": gb.get("known_bias"),
            }
            entry["limitations"].append(
                "Fleet census vintage " + str(gb.get("census_vintage")) + ", with no retirement "
                "field: it over-counts post-census retirements and misses post-census additions. "
                "See docs/GENERATION_DENOMINATOR_AUDIT.md.")
        elif s == "transmission":
            ts = snapshot.get("transmission_sensitivity") or {}
            entry["proxy_warning"] = "EVENT-BURDEN PROXY - NOT PERCENT OF GRID OFFLINE"
            entry["denominator"] = {
                "value": saturation_events,
                "unit": "weighted concurrent facility-events (saturation constant)",
                "source": "methodology/scoring.json",
                "vintage": None,
            }
            entry["raw_burden"] = ts.get("raw_burden")
            entry["saturation_sweep"] = ts.get("saturation_sweep")
            entry["concentration"] = snapshot.get("transmission_concentration")
            entry["ex_transmission_composite"] = snapshot.get("esdi_excluding_transmission")
            entry["limitations"].append(
                "This is a disruption-burden proxy, not a percentage of the grid offline. There "
                "is no physical-capacity denominator behind it.")
            entry["limitations"].append(
                "The saturation constant is a judgement, not a measurement: the published sweep "
                "moves this sector roughly fourfold across plausible values.")
            entry["limitations"].append(
                "Geographically concentrated - read the concentration split before treating this "
                "as a national signal.")
        else:
            entry["limitations"].append(
                "No capacity denominator exists for this sector, so it is excluded from the "
                "composite and its weight redistributed. Any events recorded in this sector are "
                "NOT scored. Excluded is not the same as zero.")
        out[s] = entry
    return out


def regional_explanations(regional, region_meta, weights, covered, sector_fracs_by_region,
                          raw_composite_fn=None, unscored_by_region=None,
                          unsized_by_region=None, unmeasured_by_region=None):
    """Per-region decomposition, same identities as the headline.

    An entry is emitted for EVERY region, not only the ones currently scoring above zero. The
    Inspector has to be able to answer "why is this region at 0.00?" when a reader clicks a quiet
    region, and a missing key would make the UI answer that question by saying nothing.

    `unmeasured_by_region` names, per region, the covered sectors whose every live facility there
    carries no capacity figure: the sectors the snapshot serves as null for that region. Their
    rows here are null too, with the reason. They used to read sector_value 0.0 and index_points
    0.0 beside the same record's unsized_sectors, so the published file said both "not measured"
    and "measured, 0.0" for Moscow refining (iteration 24). The totals are unchanged: such a
    sector added exactly nothing to the composite, and still adds nothing to the sums.
    """
    total_w = sum(weights[s] for s in covered)
    uncovered = [s for s in SECTORS if s not in covered]
    out = {}
    for code in region_meta:
        fr = sector_fracs_by_region.get(code) or {}
        unmeasured = set((unmeasured_by_region or {}).get(code) or [])
        contributions = []
        raw_total = 0.0
        display_total = 0.0
        for s in covered:
            v = min(1.0, fr.get(s, 0.0))
            eff = (weights[s] / total_w) if total_w else 0.0
            if s in unmeasured and v == 0:
                contributions.append({
                    "sector": s,
                    "mechanism": MECHANISM[s],
                    "sector_value": None,
                    "raw_sector_value": None,
                    "effective_weight": _r(eff, 4),
                    "index_points": None,
                    "raw_index_points": None,
                    "unmeasured_reason": (
                        "Disruption is recorded in this sector here, but every facility involved "
                        "carries no capacity figure, so there is nothing to measure against the "
                        "sector's capacity base. Not measured, not zero."),
                })
                continue
            raw_pts = eff * v * 100
            raw_total += raw_pts
            display_total += _r(raw_pts)
            contributions.append({
                "sector": s,
                "mechanism": MECHANISM[s],
                "sector_value": _r(v * 100),
                "raw_sector_value": v * 100,
                "effective_weight": _r(eff, 4),
                "index_points": _r(raw_pts),
                "raw_index_points": raw_pts,
            })
        published = regional[code]["esdi"][-1] if code in regional else 0.0
        raw_published = raw_composite_fn(fr) if raw_composite_fn else raw_total

        # Impairment the composite saw nothing of, because the sector has no denominator.
        #
        # This CANNOT be read off `fr`: a facility in an uncovered sector contributes a share of
        # zero, so the scoring loop drops it before it ever reaches the per-region fractions, and
        # every region looked identically undisturbed. It comes instead from a map the scorer
        # fills in on the way past, which is the only place the difference is still visible.
        ur = (unscored_by_region or {}).get(code) or {}
        unscored = [s for s in uncovered if ur.get(s, 0.0) > 0 or fr.get(s, 0.0) > 0]
        # Impairment in a COVERED sector that the index still cannot size, because the facility
        # carries no capacity figure. Same shape of gap as `unscored`, different cause, and the
        # distinction matters: one sector has no denominator, this facility has no numerator.
        us = (unsized_by_region or {}).get(code) or {}
        unsized = [s for s in covered if us.get(s, 0) > 0]
        zero_basis = _classify_zero(raw_total, unscored, bool(total_w), unsized)

        out[code] = {
            "code": code,
            "name": (region_meta.get(code) or {}).get("name"),
            "value": published,
            "raw_value": raw_published,
            "contributions": contributions,
            "sum_of_contributions": _r(raw_total),
            "raw_sum_of_contributions": raw_total,
            "display_sum_of_contributions": _r(display_total),
            "display_rounding_residual": _r(display_total - _r(raw_total)),
            "reconciles_raw": abs(raw_total - raw_published) <= 1e-9,
            "reconciles": abs(raw_total - raw_published) <= 1e-9,
            "zero_basis": zero_basis,
            "unscored_sectors": unscored,
            "unsized_sectors": unsized,
            "zero_note": ZERO_NOTES.get(zero_basis) if zero_basis else None,
        }
    return out
