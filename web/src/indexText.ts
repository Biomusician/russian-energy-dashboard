import { fmtDate, fmtNum } from "./data";
import { localDayOf } from "./freshness";

/** Reader text for the theatre's index values (iteration 21 methodology red team). Pure, so the
 *  rules that keep a small value from reading as a zero are tested without a browser. */

/** An index or sector value at the headline's one decimal, except that a value above zero but
 *  below 0.05 reads "<0.1", not "0.0". "0.0" would claim "measured, nothing disrupted" for a
 *  region or sector that has a live contribution (electric generation at 0.03, a region at 0.01).
 *  An exact zero stays "0.0": that one was measured. Null stays a dash: never computed. */
export function fmtIndex(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (v > 0 && v < 0.05) return "<0.1";
  return fmtNum(v, 1);
}

/** Why an unscored sector's events are not in the headline, without claiming events that do not
 *  exist. The Russia corpus has gas events and no coal events; the old sentence said both had
 *  "documented events". `eventCount` is the build's own per-sector count (coverage matrix);
 *  undefined when the build did not publish one, and then nothing is claimed either way. */
export function excludedSectorEventsText(eventCount: number | null | undefined): string {
  if (eventCount == null) return "Any events recorded in this sector are not scored.";
  if (eventCount === 0) {
    return "No event in this sector is recorded. The sector is not measured, so that is not evidence that none occurred.";
  }
  return `${eventCount} recorded ${eventCount === 1 ? "event" : "events"} in this sector ${eventCount === 1 ? "is" : "are"} not scored.`;
}

/** The ribbon's "since last build" baseline is the build immediately before this one, which can
 *  share this build's data date. "What's new" on the home page compares with the last build dated
 *  before this one, so the two can show different movements on the same day (±0.00 here, 6.8 to
 *  6.7 there). The tooltip names this baseline so an analyst can tell which is which. */
export function buildDeltaTitle(previousBuild: string | null | undefined): string {
  const day = localDayOf(previousBuild);
  return `What changed since the previous build${day ? ` (built ${fmtDate(day)})` : ""}. ` +
    "The home page's What's new compares with the last build dated before this one, so its movement can differ.";
}

/** How much of today's headline rests on events after the coverage benchmark's window (iteration 24
 *  red team, AN-03). The ribbon showed one coverage ratio, for strikes up to the benchmark's end,
 *  beside a headline that rests about 95% on later events, where recording is not benchmarked, and
 *  gave no newest event date: a fall-off in recording could not be told from a real decline. Both
 *  figures are served by the build; this only words them, for the ribbon, Help and Methodology. */
export function unbenchmarkedLabel(h: { share: number; window_end: string }, newest: string | null | undefined): string {
  return `of today's index rests on events after ${fmtDate(h.window_end)}, the benchmark's end, where `
    + `recording is not benchmarked${newest ? `; newest recorded event ${fmtDate(newest)}` : ""}.`;
}

/** The ribbon's short form, under the figure; the full sentence is its tooltip. It names the
 *  window's end date: a phone hides the coverage ratio's own line, which is the only other place
 *  the first screen gives that date (AN-03 fix round). */
export function unbenchmarkedShort(windowEnd: string, newest: string | null | undefined): string {
  return `of today's index rests on events after ${fmtDate(windowEnd)}, where recording is not benchmarked`
    + `${newest ? `; newest event ${fmtDate(newest)}` : ""}.`;
}

export function unbenchmarkedTitle(h: {
  share: number; window_end: string; index_points_after: number; index_points_within: number;
  index_points_unmatched: number;
}, newest: string | null | undefined): string {
  const total = h.index_points_after + h.index_points_within + h.index_points_unmatched;
  return `${Math.round(h.share * 100)}% of today's index (${fmtNum(h.index_points_after, 2)} of `
    + `${fmtNum(total, 2)} points) comes from facilities whose driving event is dated after `
    + `${fmtDate(h.window_end)}. The oil-strike coverage ratio covers strikes up to that date only; after it, `
    + "how much of what happened is recorded is not measured, so a fall in recording and a real decline look alike."
    + (newest ? ` The newest recorded event is dated ${fmtDate(newest)}.` : "");
}

/** The words after the ribbon's "since last build" movement. When the index moved and none of the
 *  changes can move it (citation corrections only), "47 changes" beside "−0.1" read as the
 *  corrections having moved it (iteration 24 red team, AN-01). The chip then says they do not
 *  enter the index and that the movement is not separated from time decay, as What's New does. */
type DeltaLedger = {
  time_progression_only: boolean; change_count: number; esdi_delta: number | null;
  changes_enter_index?: boolean | null;
};

/** The count part of the chip: what it said before AN-01. */
export function buildDeltaCount(bc: DeltaLedger): string {
  if (bc.time_progression_only) return "date moved only";
  const n = bc.change_count;
  return n === 0 ? "no changes" : `${n} change${n === 1 ? "" : "s"}`;
}

/** The qualifier the chip adds when the index moved and no change can move it, or "". Shown at
 *  every width: hidden on a phone, the chip read "−0.1 since last build · 47 changes" again, the
 *  exact text AN-01 flagged (fix round). */
export function buildDeltaQualifier(bc: DeltaLedger): string {
  const moved = bc.esdi_delta != null && bc.esdi_delta !== 0;
  return !bc.time_progression_only && bc.change_count > 0 && moved && bc.changes_enter_index === false
    ? ", none entering the index; movement not separated from time decay" : "";
}

export function buildDeltaLabel(bc: DeltaLedger): string {
  return buildDeltaCount(bc) + buildDeltaQualifier(bc);
}

/** The theatre row of "What's new", all at the headline's one decimal. The headline is published to
 *  one decimal because the modelled decay does not support a second ("Why this number?" says so);
 *  printing the levels as "6.80 to 6.69" contradicted that. The movement used to keep two decimals
 *  beside one-decimal levels ("5.1 to 5.0 (−0.08)", UX-01), so the sentence did not add up on its
 *  own terms. It is now the difference of the two printed levels, and a movement too small to
 *  change the printed level says so in words rather than being rounded away to "±0.0". */
export function indexMoveText(label: string, before: number, after: number, separable: boolean,
  fingerprintsComparable = true): string {
  const d = +(after - before).toFixed(2);
  if (d === 0) return `${label} unchanged at ${fmtNum(after, 1)}.`;
  // Read back from the printed text, so the movement is exactly the difference a reader sees.
  const shown = +(printedLevel(after) - printedLevel(before)).toFixed(1);
  const base = shown === 0
    ? `${label} ${fmtNum(after, 1)}, ${d > 0 ? "up" : "down"} by less than 0.1 (below the one decimal the index is published to).`
    : `${label} ${fmtNum(before, 1)} to ${fmtNum(after, 1)} (${shown > 0 ? "+" : "−"}${Math.abs(shown).toFixed(1)}).`;
  // Not separable since iteration 24 also when only the code that computes the index changed (M-09),
  // so the sentence names both rather than asserting the method itself changed. "The method
  // changed" stays the sentence's own words: tests on both sides read it.
  // Not separable because the two builds cannot be compared (iteration 24 red team, PV-03): saying
  // "the method changed" there would claim a change nobody established.
  if (!separable && !fingerprintsComparable) {
    return `${base} The two builds' input fingerprints cannot be compared, so whether the method or the code that computes it changed is not known, and the movement cannot be split between data, method and time decay.`;
  }
  return separable ? base : `${base} The method changed too, or the code that computes it did, so the movement cannot be split between data and method.`;
}

/** The headline value as a reader sees it printed, back as a number. */
function printedLevel(v: number): number {
  return Number(fmtNum(v, 1).replace(/,/g, ""));
}

/** An index movement between two values, at the headline's one decimal (iteration 24 red team,
 *  UX-RT-06). The ribbon's "since last build" chip, the dossier's 90-day change and the comparison
 *  views printed "−0.08" and "−2.52" beside a headline the Inspector says is published to one
 *  decimal "because the modelled decay does not support a second". The movement is the difference
 *  of the two levels as printed, the rule `indexMoveText` uses for What's New, so the ribbon and
 *  What's New say the same thing for the same pair of builds. A movement too small to change the
 *  printed level is said in words ("down <0.1"), never rounded away to "±0.0", and only an exact
 *  zero reads "±0.0". Null either side is a dash: no comparison was made. */
export function fmtIndexMove(before: number | null | undefined, after: number | null | undefined): string {
  if (before == null || after == null || Number.isNaN(before) || Number.isNaN(after)) return "—";
  const d = +(after - before).toFixed(2);
  if (d === 0) return "±0.0";
  const shown = +(printedLevel(after) - printedLevel(before)).toFixed(1);
  if (shown === 0) return `${d > 0 ? "up" : "down"} <0.1`;
  return `${shown > 0 ? "+" : "−"}${Math.abs(shown).toFixed(1)}`;
}

/** Said where an index series has no value at a step. The ribbon's words for the same absence. */
export const NO_INDEX_VALUE = "no index value exists for this date";

/** One step of an index series, or null where the series has none: a null step, a step past its
 *  end, or no series at all (iteration 24, AB-14). Every regional read used `?? 0`, so a missing
 *  value sorted, ranked, coloured and printed as a measured zero: the pattern iteration 14 removed
 *  from the ribbon. A measured 0 stays 0. */
export function indexAt(series: readonly (number | null | undefined)[] | null | undefined, step: number): number | null {
  const v = series?.[step];
  return v == null || Number.isNaN(v) ? null : v;
}

/** A region's change between two steps of its own ESDI series: the signed `value` the map's change
 *  surface paints, and the two levels it was taken between. The map's hover prints the movement
 *  from those levels with `fmtIndexMove`, so it says what the dossier, the comparison tray and the
 *  Comparison view say for the same region and window. Rounding the bare delta instead was a
 *  second rule: Leningrad 2.16 to 0.33 printed −1.8 on the map and −1.9 in the dossier (fix-round
 *  review of UX-RT-06). There is deliberately no formatter for a bare movement. With no value at
 *  either step, or no series at all, there is no movement: `value` is null and the map draws the
 *  region as having no value (AB-14; it used to read the missing level as 0). */
export function regionMove(series: readonly (number | null)[] | undefined, fromStep: number, toStep: number):
  { value: number | null; before: number | null; after: number | null } {
  const before = indexAt(series, fromStep);
  const after = indexAt(series, toStep);
  return { value: before == null || after == null ? null : after - before, before, after };
}

/** What the theatre map paints for one region, and the two levels behind a change. `value` is
 *  null where the region has no value on the surface shown (a null or missing step, or a change
 *  with no level at one end); the map then draws its no-value fill, not the ramp's lowest colour,
 *  and the hover prints a dash. A recorded-event count is always a number. Lifted out of
 *  MapPanel's effect so it can be tested without a map (AB-14). */
export function regionSurfaceValue(series: readonly (number | null)[] | undefined, o: {
  metric: string;
  step: number;
  /** The window's comparison step on a 30/90-day change surface; 0 deltaDays means none. */
  refStep: number;
  deltaDays: number;
  comparison: { stepA: number; stepB: number; mode: "A" | "B" | "delta" } | null | undefined;
  incidents: number;
}): { value: number | null; before: number | null; after: number | null } {
  const none = { before: null, after: null };
  if (o.comparison?.mode === "delta") return regionMove(series, o.comparison.stepA, o.comparison.stepB);
  if (o.comparison) {
    // The level at the date, whatever the Choropleth choice: see `mapSurface`.
    const cmpStep = o.comparison.mode === "A" ? o.comparison.stepA : o.comparison.stepB;
    return { value: indexAt(series, cmpStep), ...none };
  }
  if (o.deltaDays) return regionMove(series, o.refStep, o.step);
  if (o.metric === "esdi") return { value: indexAt(series, o.step), ...none };
  return { value: o.incidents, ...none };
}

/** What the theatre map is drawing: an index level, a change in the index, or a recorded-event
 *  count, and the name the legend and the hover give it. One answer for the fill's colour scale,
 *  the legend, the hover label and the hover value, so they cannot disagree.
 *
 *  A two-date comparison sets the surface, whatever the Choropleth choice: its own control says
 *  "Map shows Date A / Date B / Δ (B − A)". Before this (iteration 24, next to AB-14) the colour
 *  scale and the legend still followed the Choropleth choice: with "Change in ESDI · 30 days"
 *  chosen, Date A painted each region's LEVEL on the diverging change scale under "Change in ESDI
 *  … Actual span compared: 31 days", and the hover printed the change formatter on a level, a dash
 *  for every region. With "Recorded events" chosen, Date A drew the event count to the scrubber's
 *  date under "Disruption exposure · Date A". */
export type MapSurfaceKind = "level" | "change" | "events";
export function mapSurface(metric: string, comparison: { mode: "A" | "B" | "delta" } | null | undefined):
  { kind: MapSurfaceKind; label: string } {
  if (comparison?.mode === "delta") return { kind: "change", label: "Change in modelled exposure · B − A" };
  if (comparison) return { kind: "level", label: `Disruption exposure · Date ${comparison.mode}` };
  if (metric === "esdi_delta_30d") return { kind: "change", label: "Change in ESDI · 30 days" };
  if (metric === "esdi_delta_90d") return { kind: "change", label: "Change in ESDI · 90 days" };
  if (metric === "incidents") return { kind: "events", label: "Recorded events" };
  return { kind: "level", label: "Disruption exposure" };
}

/** The hover's value for one region on the surface `kind` names. A change is printed from its two
 *  levels (`fmtIndexMove`), a level at the headline's one decimal, a count as it is; a missing
 *  value is a dash on every surface. */
export function surfaceValueText(kind: MapSurfaceKind, v: { value: number | null; before: number | null; after: number | null }): string {
  if (kind === "change") return fmtIndexMove(v.before, v.after);
  if (kind === "level") return fmtIndex(v.value);
  return v.value == null ? "—" : String(v.value);
}

/** One part of a decomposition (a sector's value or its index points) at the two decimals a
 *  decomposition uses so its parts visibly add up, except that a real, positive part too small to
 *  show reads "<0.01", not "0.00" (iteration 24 red team, AB-13). Electric generation is in the
 *  headline with 0.004 points; the served, rounded 0.0 printed "0.00", which reads as "included,
 *  contributes nothing". `positive` says the unrounded value is above zero, for a caller that has
 *  it (raw_index_points) or can tell (a sector value above zero at a weight above zero). The
 *  number itself is never changed: "<0.01" is how it is printed, not a new value. */
export function fmtPart(v: number | null | undefined, positive = false): string {
  if (v == null || Number.isNaN(v)) return "—";
  if ((positive || v > 0) && Math.abs(v) < 0.005) return "<0.01";
  return fmtNum(v, 2);
}

/** The served recovery-horizon sweep, in one sentence for the places the headline is explained
 *  (iteration 23, ESDI-02). Read from `snapshot.recovery_horizon_sensitivity`, never computed
 *  here. Null when the build serves no sweep, so nothing is claimed.
 *
 *  Iteration 24 (UX-10): "a modelled recovery horizon (150 days for a refinery)" read as "a
 *  refinery recovers in 150 days", or as the half-life, while the decay the index applies is a
 *  half-life derived from that horizon. The sentence now names the half-life, and says the horizon
 *  is the point where only the residual is left. Both figures are served; with an older build that
 *  serves no half-life, the sentence names none rather than work one out here. */
export function horizonSensitivityText(h: {
  declared_refinery_horizon_days: number;
  declared_refinery_half_life_days?: number;
  reconstitution_residual?: number;
  declared_esdi: number;
  esdi_range: [number, number];
  evidence_kind_counts?: Record<string, number>;
} | null | undefined): string | null {
  if (!h || !h.esdi_range || h.esdi_range.length !== 2) return null;
  const [lo, hi] = h.esdi_range;
  const kinds = h.evidence_kind_counts ?? {};
  const total = Object.values(kinds).reduce((a, b) => a + b, 0);
  const who = total > 0 ? `${kinds.modelled ?? 0} of ${total} facilities still in the index fade` : "Facilities fade";
  const horizon = h.declared_refinery_horizon_days;
  const hl = h.declared_refinery_half_life_days;
  const left = h.reconstitution_residual;
  const how = hl != null && left != null
    ? `${who} on a modelled half-life: a refinery's contribution halves every ${fmtNum(hl, 0)} days, `
      + `so ${fmtNum(left * 100, 0)}% of it is left after ${horizon} days`
    : `${who} on a modelled half-life, set so that only a small residual of a refinery's contribution `
      + `is left after ${horizon} days`;
  return `${how}. No source supports that assumption, and it is not a reported repair time. `
    + `Halving or doubling it gives ${fmtNum(lo, 1)} to ${fmtNum(hi, 1)} against the published ${fmtNum(h.declared_esdi, 1)}.`;
}
