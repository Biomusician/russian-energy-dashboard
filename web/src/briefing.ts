/** Briefing context: everything an exported image needs to survive detached from the app.
 *
 *  THE GOVERNING RULE. A PNG that leaves this application carries no tooltips, no methodology
 *  page and no operator. Whatever it fails to say, a reader will guess — and the guesses are
 *  predictable: that the index measures capacity lost, that a falling number means repairs, that
 *  a transmission figure is percent-of-grid-offline. So the caveat travels in the image, chosen
 *  for the metric actually displayed rather than a single disclaimer applied to everything.
 *
 *  Pure functions over authoritative state. No component computes a caveat or a filename inline;
 *  this module is the one place either is decided, and it is unit-tested.
 */

import type { Bundle, HistorySeries, LifecycleEpisode, RegionSnapshot, ResolvedPoint, ProductionHistory } from "./types";
import { FAMILY_LABEL, fmtDate, fmtNum, asPublishedOn } from "./data";
import { assessFreshnessOn } from "./freshness";
import { fmtIndex, fmtIndexMove, indexAt, mapSurface, NO_INDEX_VALUE, type MapSurfaceKind } from "./indexText";
import { zeroReasonAt } from "./absence";

/** The two-date comparison the theatre map draws, or null when it draws none. One rule for the
 *  map (App passes this to MapPanel) and for the exported frame (`buildBriefingContext`), so the
 *  frame cannot describe a different surface from the one captured beside it. An as-published
 *  comparison carries headline figures only, so the map keeps the current build for it. */
export type MapComparison = { stepA: number; stepB: number; mode: "A" | "B" | "delta" };
export function mapComparisonFor(
  compare: { mode: "A" | "B" | "delta"; history?: "reconstruction" | "published" } | null | undefined,
  stepA: number | null | undefined,
  stepB: number | null | undefined,
): MapComparison | null {
  if (!compare || compare.history === "published" || stepA == null || stepB == null) return null;
  return { stepA, stepB, mode: compare.mode };
}

/** The selected region's label on the surface the map is drawing. Without a comparison, or on a
 *  comparison's Date A or Date B, it is the region's level at the date shown (`regionLabel`); on
 *  B − A it is the region's movement between the two dates, printed from its two levels as the
 *  map's hover prints it. The label used to read the level at the scrubber's date whatever the
 *  map showed, a date the exported frame states nowhere (iteration 24, next to AB-14). */
export function regionSelectionLabel(
  region: RegionSnapshot, series: readonly (number | null)[] | undefined,
  o: { step: number; lastStep: number; comparison: MapComparison | null },
): string {
  const cmp = o.comparison;
  if (cmp?.mode === "delta") {
    const move = fmtIndexMove(indexAt(series, cmp.stepA), indexAt(series, cmp.stepB));
    // The dash the map's hover prints, and the reason. "No movement" read as "unchanged": a
    // missing value taken for a stable index, the misreading AB-14 forbids.
    return move === "—"
      ? `${region.name} · B − A — (no change is stated: no index value exists at Date A or Date B)`
      : `${region.name} · B − A ${move}`;
  }
  const shown = cmp ? (cmp.mode === "A" ? cmp.stepA : cmp.stepB) : o.step;
  return regionLabel(region, indexAt(series, shown), shown === o.lastStep);
}

/** A region's label for the briefing frame and the exported image.
 *
 *  It read "Krasnodar Krai · 0.00" for a region with live recorded impairment that the index
 *  cannot size — indistinguishable, in an image that will outlive this page, from a region that
 *  was looked at and found undisturbed. The zero taxonomy travels on the region record, so the
 *  label can say which zero it is. A step with no value says that, never "0.00" (AB-14). */
export function regionLabel(region: RegionSnapshot, value: number | null, atLatest: boolean): string {
  if (value == null) return `${region.name} · ${NO_INDEX_VALUE}`;
  const base = `${region.name} · ${fmtNum(value, 2)}`;
  if (value !== 0) return base;
  // The basis is true of the publication date only, so an earlier step gets no reason (AB-07).
  const why = zeroReasonAt(value, region.zero_basis, atLatest);
  return why ? `${base} — ${why}` : base;
}

export interface BriefingOptions {
  title: boolean;
  selectionLabel: boolean;
  scopeNote: boolean;
  legend: boolean;
  sourceFooter: boolean;
  comparisonSummary: boolean;
}

/** Defaults produce a clean analytical graphic. Deliberately few switches (§9). */
export const DEFAULT_OPTIONS: BriefingOptions = {
  title: true,
  selectionLabel: true,
  scopeNote: true,
  legend: true,
  sourceFooter: true,
  comparisonSummary: true,
};

export interface BriefingContext {
  title: string;
  /** The surface the map is drawing, not necessarily the Choropleth choice: a two-date
   *  comparison sets the surface (`mapSurface`). Label, value, caveat and legend follow it. */
  metricId: string;
  metricLabel: string;
  metricValue: string | null;
  /** Which colour ramp the map is painting, so the exported legend draws the same one. */
  surfaceKind: MapSurfaceKind;
  /** What the dataset itself is current to. */
  asOf: string;
  /** The analytical date being displayed, when it differs from as-of. */
  analyticalDate: string | null;
  exportedAt: string;
  caveat: string;
  /** What the picture is filtered to, when it is filtered. An exported frame that silently shows
   *  a subset is a claim about the whole. */
  filterNote: string | null;
  /** P2: set only when this build is old enough that a reader must be told. An exported image
   *  outlives the page it came from, so the warning has to travel with the pixels — and it is
   *  never droppable by an Include toggle, for the same reason the caveat is not. */
  stalenessNote: string | null;
  /** The date the event circles count to, set only when the frame's own date does not say it: a
   *  two-date comparison sets the shading's date, while the circles stay on the timeline's date. */
  haloDate: string | null;
  /** The sentence that says so. Never droppable by a toggle: the circles are in every capture. */
  haloNote: string | null;
  /** The two honesty ratios the ribbon pins beside the headline (oil-strike coverage with its
   *  benchmark window, and capacity quantified), drawn beside the value. The ribbon is not in the
   *  exported image, so without this the image carried the number with neither (iteration 24 red
   *  team, AN-04). Never droppable by a toggle, like the caveat. */
  knownNote: string;
  scopeNote: string;
  crimeaNote: string | null;
  sourceFooter: string;
  comparison: ComparisonSummary | null;
  episode: EpisodeSummary | null;
  buildDelta: BuildDeltaSummary | null;
  selection: string | null;
  provenance: Record<string, string | null>;
}

/** The heading an exported comparison carries, so a detached image never loses which history it
 *  shows (iteration 16): a reconstruction and an as-published value are different claims. */
export function historyHeading(concept: "reconstruction" | "published", a: string, b: string): string {
  return concept === "published"
    ? `AS PUBLISHED ON ${a} AND ${b}`
    : `CURRENT-EVIDENCE RECONSTRUCTION FOR ${a} AND ${b}`;
}

/** A single-date label: a scrubbed map is a reconstruction for that date, never "the" value then. */
export function reconstructionLabel(date: string): string {
  return `CURRENT-EVIDENCE RECONSTRUCTION FOR ${date}`;
}

export interface ComparisonSummary {
  /** Which historical question the values answer. */
  concept: "reconstruction" | "published";
  heading: string;
  aRequested: string;
  aResolved: string;
  bRequested: string;
  bResolved: string;
  aValue: string;
  bValue: string;
  delta: string;
  resolvedNote: string | null;
  mode: string;
}

/** A recovery episode as an exported image must state it.
 *
 *  The failure this prevents: a briefing slide that says a facility "recovered" without saying
 *  which claim was made about it. "Service restored" and "facility reconstituted" are different
 *  assertions, an estimate is not an observation, and a restoration report with no date is
 *  neither "restored" nor "no evidence". Each of those distinctions travels in the image.
 */
export interface EpisodeSummary {
  facility: string;
  assetClass: string | null;
  disruptionDate: string;
  family: string;
  familyLabel: string;
  /** What is actually claimed, in words: an observed span, a projected horizon, an undated
   *  report, or no evidence at all. */
  outcome: string;
  durationDays: number | null;
}

export interface BuildDeltaSummary {
  previousAsOf: string;
  currentAsOf: string;
  delta: string;
}

export const METRIC_LABEL: Record<string, string> = {
  esdi: "Energy System Disruption Exposure Index",
  esdi_delta_30d: "Change in modelled disruption exposure · 30 days",
  esdi_delta_90d: "Change in modelled disruption exposure · 90 days",
  incidents: "Recorded events",
  // A two-date comparison's B − A surface. Its frame label is the map legend's (`mapSurface`)
  // with the two dates; this is the name where no dates are at hand.
  esdi_change_b_minus_a: "Change in modelled disruption exposure · B − A",
};

/** The id the exported frame records for the surface a two-date comparison draws. */
export const COMPARISON_CHANGE_METRIC = "esdi_change_b_minus_a";

/** One caveat per metric, not one disclaimer for everything (§7). Each names the specific
 *  misreading that metric invites. */
export const METRIC_CAVEAT: Record<string, string> = {
  esdi: "Modelled disruption exposure — capacity AT disrupted sites, not measured capacity loss.",
  esdi_delta_30d:
    "Change in modelled disruption exposure. Not necessarily observed physical damage or repair; "
    + "impairment also decays with time.",
  esdi_delta_90d:
    "Change in modelled disruption exposure. Not necessarily observed physical damage or repair; "
    + "impairment also decays with time.",
  esdi_change_b_minus_a:
    "Change in modelled disruption exposure. Not necessarily observed physical damage or repair; "
    + "impairment also decays with time.",
  incidents: "Count of recorded events. Not a measure of severity or of capacity affected.",
};

/** What the headline's 0–100 measures, in METHODOLOGY §1's own terms: capacity SHARES, WEIGHTED
 *  by evidence, cause and elapsed time. The ribbon used to say only "the share of tracked capacity
 *  at recently disrupted sites", which reads as a plain capacity count; iteration 23 (ESDI-07)
 *  added the transmission part, which is an event-burden count and not a capacity share. One
 *  string, so the ribbon and the methodology panel cannot drift apart. */
// METHODOLOGY §1, in two parts so a phone can show the share and keep the weighting for screen
// readers and "Why this number?" without the header outgrowing its height. "Mostly" is what a
// phone keeps of the transmission part; the second half names it.
export const HEADLINE_SHARE = "mostly capacity shares at recently disrupted sites";
export const HEADLINE_WEIGHTING = "plus a transmission event count, weighted by evidence, cause and elapsed time";
export const HEADLINE_SCALE = `${HEADLINE_SHARE}, ${HEADLINE_WEIGHTING}`;

export const TRANSMISSION_CAVEAT =
  "Transmission disruption burden is an event-burden proxy, not percent of grid offline.";

export const PIPELINE_CAVEAT =
  "Pipeline routes combine mapped, generalised and schematic source geometry; generalised "
  + "segments are not precise surveyed routes.";

export const HISTORICAL_CAVEAT =
  "Reconstructed with the current dataset and methodology. Not an archive of what was known at "
  + "those dates.";

/** Iteration 16: an as-published comparison is NOT a reconstruction, and its map is the current
 *  build — the image must say both, because the in-app warning does not travel with a PNG. */
export const PUBLISHED_CAVEAT =
  "Figures are what the deployed dashboard served on each date, read from deployed builds. The "
  + "map is today's build, not either past build: past regional figures are not archived.";

/** §8: concise, and never dropped for a tidier graphic. */
/** §19: a recovery view names an evidence family, and the families are not interchangeable. */
export const EPISODE_FAMILY_CAVEAT =
  "Recovery families are distinct claims: service restored is not the same as a facility "
  + "rebuilt, and an estimated horizon is not an observation.";

export const CRIMEA_NOTE =
  "Crimea is internationally recognised as part of Ukraine and is shown separately; its "
  + "inclusion in the Monitored-Area index is an analytical choice.";

export const SCOPE_NOTE =
  "Monitored area: Belarus, western Russia and the Siberian Federal District, plus occupied "
  + "Crimea. Aggregated to administrative region.";

// Events come from two places: a parsed public strike table and curated records whose sources
// are news agencies and official statements. Crediting Wikipedia alone (still required by its
// licence) left about a third of the events unaccounted for (iteration 24 red team, AN-10).
export const SOURCE_FOOTER =
  "Public open sources only. Boundaries: Natural Earth. Grid and pipelines: OpenStreetMap "
  + "(ODbL), cross-referenced with Global Energy Monitor. Generation: WRI GPPD (CC BY 4.0). "
  + "Events: a parsed public strike table (Wikipedia, CC BY-SA 4.0) and curated records citing "
  + "news and official sources.";

/** How much of the picture the headline can see: the ribbon's two ratios, in one line for an
 *  exported frame. Every figure is the payload's (`snapshot.coverage`, the quantified-capacity
 *  count and the event total), counted at the publication date over the whole record; a field
 *  the build does not serve is said to be missing, never filled in. */
export function knownNote(s: Pick<Bundle["snapshot"], "coverage" | "incidents_with_quantified_capacity" | "incident_total">): string {
  const c = s.coverage;
  const oil = c
    ? `oil-strike coverage ${c.enumerated_in_this_dataset} / ${c.reported_total_strikes} `
      + `(${Math.round(c.coverage_ratio * 100)}%), oil-sector strikes recorded`
      + `${c.numerator_window_end ? ` to ${fmtDate(c.numerator_window_end)}, the benchmark's end` : ""}`
      + `${c.enumerated_after_window != null ? ` (${c.enumerated_after_window} more recorded after it are outside the ratio)` : ""}`
      + "; other sectors have no benchmark"
    : "oil-strike coverage: benchmark unavailable";
  const q = s.incidents_with_quantified_capacity != null && s.incident_total != null
    ? `Capacity quantified: ${s.incidents_with_quantified_capacity} of ${s.incident_total} events state capacity removed in MW or Mt/yr`
    : "Capacity quantified: not stated in this build";
  return `HOW MUCH IS KNOWN (whole record, at the publication date): ${oil}. ${q}.`;
}

function sanitize(part: string): string {
  return part.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

/** Deterministic, informative, filesystem-safe (§20). */
export function briefingFilename(ctx: BriefingContext, ext = "png"): string {
  const base = "energy-disruption-monitor";
  if (ctx.comparison) {
    // The concept is in the name: two histories of the same dates are different claims.
    const concept = ctx.comparison.concept === "published" ? "as-published" : "reconstruction";
    return `${base}_${concept}_${sanitize(ctx.comparison.aResolved)}_to_`
      + `${sanitize(ctx.comparison.bResolved)}.${ext}`;
  }
  if (ctx.episode) {
    return `${base}_${sanitize(ctx.episode.disruptionDate)}_recovery_`
      + `${sanitize(ctx.episode.facility)}.${ext}`;
  }
  const date = ctx.analyticalDate ?? ctx.asOf;
  const metric = ctx.metricId === "esdi_delta_30d" ? "30d-change"
    : ctx.metricId === "esdi_delta_90d" ? "90d-change"
    : sanitize(ctx.metricId);
  return `${base}_${sanitize(date)}_${metric}.${ext}`;
}

/** Which caveats a given view needs. Order matters: the metric's own caveat leads. */
export function caveatsFor(opts: {
  metricId: string;
  transmissionVisible: boolean;
  pipelinesVisible: boolean;
  historical: boolean;
  /** An as-published comparison: replaces the reconstruction caveat, never joins it. */
  published?: boolean;
  episode?: boolean;
}): string[] {
  const out = [METRIC_CAVEAT[opts.metricId] ?? METRIC_CAVEAT.esdi];
  if (opts.transmissionVisible) out.push(TRANSMISSION_CAVEAT);
  if (opts.pipelinesVisible) out.push(PIPELINE_CAVEAT);
  if (opts.published) out.push(PUBLISHED_CAVEAT);
  else if (opts.historical) out.push(HISTORICAL_CAVEAT);
  if (opts.episode) out.push(EPISODE_FAMILY_CAVEAT);
  return out;
}

/** Reduce an episode to the few facts an exported image must carry.
 *
 *  Deliberately does NOT state a restoration date for the estimate family: a projected horizon
 *  rendered as a date is exactly how a model becomes an observation in somebody's slide deck.
 */
export function episodeSummary(e: LifecycleEpisode): EpisodeSummary {
  const family = e.evidence_family ?? "none";
  let outcome: string;
  if (family === "estimate") {
    outcome = "projected repair horizon, no observed restoration";
  } else if (e.undated_restoration_claim) {
    outcome = "restoration reported, no date recorded — on no timeline, drives no scoring change";
  } else if (e.duration_days != null && e.duration_end) {
    outcome = `${e.duration_days} days, ${fmtDate(e.duration_start)} to ${fmtDate(e.duration_end)}`;
  } else if (family === "none") {
    outcome = "no recovery evidence";
  } else {
    outcome = "recovery evidence present, span not measurable";
  }
  return {
    facility: e.asset_name ?? e.asset_id,
    assetClass: e.asset_class,
    disruptionDate: e.incident_date,
    family,
    familyLabel: FAMILY_LABEL[family] ?? family,
    outcome,
    durationDays: family === "estimate" ? null : e.duration_days,
  };
}

/** One line naming every filter that is narrowing the picture, or null when none is.
 *
 *  Without it an exported frame of "kinetic strikes, confirmed only" was indistinguishable from
 *  one of everything — same title, same caveat, a smaller number and no explanation for it. */
function filterNote(
  counts: { classes: [number, number]; causes: [number, number]; confidences: [number, number] }
    | undefined,
  activityWindow?: string,
): string | null {
  const parts: string[] = [];
  const add = (label: string, c: [number, number] | undefined) => {
    if (c && c[0] < c[1]) parts.push(`${c[0]} of ${c[1]} ${label}`);
  };
  add("asset classes", counts?.classes);
  add("causes", counts?.causes);
  add("confidence levels", counts?.confidences);
  if (activityWindow && activityWindow !== "cumulative") {
    parts.push(`activity halo limited to ${activityWindow}`);
  }
  if (!parts.length) return null;
  return `FILTERED VIEW — showing ${parts.join("; ")}. This is a subset, not the whole corpus.`;
}

/** The date the event circles count to, and the sentence saying so, when the frame's own date
 *  does not. The circles are counted to the timeline's date (App's `visibleIncidents` and
 *  `haloByRegion`), whatever a comparison does to the shading. A frame of Date A is dated Date A,
 *  so without this a year of later events read as recorded by Date A; a B − A frame states a
 *  span, and the circles are not the events inside it. Briefing frame only (overlay and PNG):
 *  the live page shows the timeline's date beside the map. */
export function haloDateNote(
  mapCmp: MapComparison | null,
  shownDate: string | null,
  timelineDate: string,
  activityWindow: string | undefined,
): { haloDate: string | null; haloNote: string | null } {
  if (!mapCmp || (mapCmp.mode !== "delta" && shownDate === timelineDate)) {
    return { haloDate: null, haloNote: null };
  }
  const days = activityWindow === "30d" ? 30 : activityWindow === "90d" ? 90 : null;
  const counted = days
    ? `the events recorded in the ${days} days to ${fmtDate(timelineDate)}`
    : `every recorded event to ${fmtDate(timelineDate)}`;
  const shading = mapCmp.mode === "delta" || !shownDate
    ? "the shading is the change between Date A and Date B"
    : `the shading is Date ${mapCmp.mode} (${fmtDate(shownDate)})`;
  return {
    haloDate: timelineDate,
    haloNote: `EVENT CIRCLES ARE ON THE TIMELINE'S DATE — they count ${counted}, while ${shading}.`,
  };
}

export function buildBriefingContext(args: {
  bundle: Bundle;
  step: number;
  currentDate: string;
  metricId: string;
  selectedRegion: string | null;
  selectionLabel: string | null;
  pipelinesVisible: boolean;
  history: HistorySeries | null;
  compare: { a: string; b: string; mode: "A" | "B" | "delta"; history?: "reconstruction" | "published" } | null;
  /** As-published history, needed only when the comparison shows it. */
  published?: ProductionHistory | null;
  pointA: ResolvedPoint | null;
  pointB: ResolvedPoint | null;
  /** The recovery episode the reader has open, if any (§19). */
  episode: LifecycleEpisode | null;
  /** Non-cumulative activity windows also narrow what the map shows. */
  activityWindow?: string;
  /** Wall-clock at export time. Passed in rather than read here so the function stays pure. */
  now: string;
  /** Events the map is actually drawing: filtered, and up to `currentDate`. */
  visibleIncidentCount?: number;
  /** [selected, available] per filter, so the frame can say when it is showing a subset. */
  filterCounts?: {
    classes: [number, number];
    causes: [number, number];
    confidences: [number, number];
  };
}): BriefingContext {
  const { bundle, step, compare, pointA, pointB, history } = args;
  const asOf = bundle.snapshot.as_of;

  // What the map is drawing. A reconstruction comparison sets the surface whatever the Choropleth
  // choice (`mapSurface`), and so it sets the frame's label, value, date, caveat and legend too.
  // Before this (iteration 24, next to AB-14) the frame followed the Choropleth choice and the
  // scrubber: a PNG of Date A with "Change in ESDI · 30 days" chosen printed the change label and
  // caveat, no value and today's date over a map of the level at Date A.
  const mapCmp = mapComparisonFor(compare, pointA?.step, pointB?.step);
  const surface = mapSurface(args.metricId, mapCmp);
  // The comparison's own values come from the same series as its Date A / Date B cells below.
  const cmpSeries = history?.esdi ?? bundle.national.esdi;
  let metricId = args.metricId;
  let currentDate = args.currentDate;
  let metricLabel = METRIC_LABEL[metricId] ?? metricId;
  let cmpValue: string | null = null;
  let cmpSpan: string | null = null;
  if (mapCmp && pointA && pointB) {
    if (mapCmp.mode === "delta") {
      metricId = COMPARISON_CHANGE_METRIC;
      // A change has no single analytical date: the label carries its two ends.
      metricLabel = `${surface.label} (${fmtDate(pointA.resolved_series_date)} → `
        + `${fmtDate(pointB.resolved_series_date)})`;
      cmpValue = fmtIndexMove(indexAt(cmpSeries, mapCmp.stepA), indexAt(cmpSeries, mapCmp.stepB));
      cmpSpan = `${pointA.resolved_series_date}/${pointB.resolved_series_date}`;
    } else {
      const shown = mapCmp.mode === "A" ? pointA : pointB;
      metricId = "esdi";
      metricLabel = surface.label;
      currentDate = shown.resolved_series_date;
      cmpValue = fmtIndex(indexAt(cmpSeries, shown.step));
    }
  }
  const isLive = currentDate === asOf;
  // A B − A frame describes a span, so it states no single analytical date; its label names both.
  const analyticalDate = cmpSpan || isLive ? null : currentDate;
  // The circles stay on the timeline's date (`args.currentDate`) while the comparison moves the
  // shading's, so the frame states theirs wherever the two differ.
  const halo = haloDateNote(mapCmp, cmpSpan ? null : currentDate, args.currentDate, args.activityWindow);

  let metricValue: string | null = null;
  if (mapCmp) {
    metricValue = cmpValue;
  } else if (metricId === "esdi") {
    // One decimal, as on the ribbon and the timeline: the headline is published at one decimal
    // because a second would claim a precision the modelled decay does not support. ("—", never
    // 0.0, if absent.) Comparisons below use one decimal too, as the app does (iteration 24 red team,
    // UX-RT-06); a move too small to show at one decimal is said in words, not rounded away.
    metricValue = fmtNum(bundle.national.esdi[step] ?? null, 1);
  } else if (metricId === "incidents") {
    // The count the MAP is showing: filtered, and up to the displayed date. `incident_total` is
    // the as-of total for the whole corpus, so a frame scrubbed to 2024 — or filtered to one
    // cause — carried today's unfiltered number as though it described the picture beside it.
    metricValue = String(args.visibleIncidentCount ?? bundle.snapshot.incident_total ?? "");
  }

  let comparison: ComparisonSummary | null = null;
  if (compare && compare.history === "published") {
    const pub = args.published ?? null;
    const A = pub ? asPublishedOn(pub, compare.a) : null;
    const B = pub ? asPublishedOn(pub, compare.b) : null;
    const d = A && B && A.esdi != null && B.esdi != null ? +(B.esdi - A.esdi).toFixed(2) : null;
    comparison = {
      concept: "published",
      heading: historyHeading("published", compare.a, compare.b),
      aRequested: compare.a,
      aResolved: A ? A.as_of : compare.a,
      bRequested: compare.b,
      bResolved: B ? B.as_of : compare.b,
      aValue: A ? fmtIndex(A.esdi) : "unavailable",
      bValue: B ? fmtIndex(B.esdi) : "unavailable",
      delta: d == null ? "—" : fmtIndexMove(A?.esdi, B?.esdi),
      resolvedNote: (!A || !B)
        ? `No published build before ${pub?.earliest_reliable_as_published_date ?? "the first deploy"}: unavailable, not reconstructed.`
        : `Builds served: ${A.sha.slice(0, 7)} (analytical date ${A.as_of}) and ${B.sha.slice(0, 7)} (analytical date ${B.as_of}).`,
      mode: compare.mode,
    };
  } else if (compare && pointA && pointB && history) {
    // A date with no value reads "—" and no movement is stated; never 0.0 (AB-14).
    const a = indexAt(history.esdi, pointA.step);
    const b = indexAt(history.esdi, pointB.step);
    comparison = {
      concept: "reconstruction",
      heading: historyHeading("reconstruction", pointA.resolved_series_date, pointB.resolved_series_date),
      aRequested: compare.a,
      aResolved: pointA.resolved_series_date,
      bRequested: compare.b,
      bResolved: pointB.resolved_series_date,
      aValue: fmtIndex(a),
      bValue: fmtIndex(b),
      delta: fmtIndexMove(a, b),
      // Only stated when a requested day actually differed from the series point used.
      resolvedNote: (!pointA.exact || !pointB.exact)
        ? `Weekly series: requested ${compare.a} and ${compare.b} resolved to `
          + `${pointA.resolved_series_date} and ${pointB.resolved_series_date}.`
        : null,
      mode: compare.mode,
    };
  }

  // §16: a build delta is exported ONLY with provable lineage. "No prior build" is a fact about
  // this repository's git state, not an analytical finding, and must never leave the app as one.
  const bc = bundle.buildChanges;
  const buildDelta = (bc && bc.lineage?.valid && bc.esdi_delta !== null
    && bc.previous_as_of && bc.current_as_of)
    ? {
      previousAsOf: bc.previous_as_of,
      currentAsOf: bc.current_as_of,
      // As the ribbon prints it, so an exported frame and the app agree on the same pair.
      delta: fmtIndexMove(bc.esdi_before, bc.esdi_after),
    }
    : null;

  const episode = args.episode ? episodeSummary(args.episode) : null;

  const transmissionVisible = (bundle.snapshot.sectors_covered ?? []).includes("transmission");
  const caveats = caveatsFor({
    metricId,
    transmissionVisible: transmissionVisible && metricId === "esdi",
    pipelinesVisible: args.pipelinesVisible,
    // A recovery trajectory is reconstructed from the current evidence set whatever date the map
    // is on, so it earns the reconstruction caveat even at the live date. So does a map drawing a
    // comparison, even before the history series behind the comparison block has loaded.
    historical: !!comparison || !!mapCmp || !isLive || !!episode,
    published: comparison?.concept === "published",
    episode: !!episode,
  });

  // Crimea is in the monitored area and contributes to the index, so the note applies whenever
  // the monitored-area figure is shown. It is never dropped to tidy the graphic.
  const crimeaInScope = bundle.regions.some((r) => /crimea/i.test(r.name));

  return {
    title: "Energy Disruption Monitor",
    metricId,
    metricLabel,
    metricValue,
    surfaceKind: surface.kind,
    asOf,
    analyticalDate,
    exportedAt: args.now,
    caveat: caveats.join(" "),
    filterNote: filterNote(args.filterCounts, args.activityWindow),
    // `args.now` is the export date, which is exactly the clock to measure build age by.
    stalenessNote: assessFreshnessOn(
      asOf, bundle.snapshot.publication_freshness, args.now).banner,
    haloDate: halo.haloDate,
    haloNote: halo.haloNote,
    knownNote: knownNote(bundle.snapshot),
    scopeNote: SCOPE_NOTE,
    crimeaNote: crimeaInScope ? CRIMEA_NOTE : null,
    sourceFooter: SOURCE_FOOTER,
    comparison,
    episode,
    buildDelta,
    selection: args.selectionLabel,
    provenance: {
      build_sha: bc?.lineage?.current_commit ?? null,
      data_as_of: asOf,
      // A B − A frame's two ends, as an ISO 8601 interval.
      analytical_date: cmpSpan ?? (isLive ? asOf : currentDate),
      exported_at: args.now,
      metric: metricId,
      schema_version: String(bundle.snapshot.schema_version ?? ""),
    },
  };
}

/** Human-readable summary line, used in the print header and as the image alt text. */
export function briefingSummaryLine(ctx: BriefingContext): string {
  const parts = [ctx.metricLabel];
  if (ctx.metricValue) parts.push(ctx.metricValue);
  parts.push(ctx.analyticalDate
    ? `${reconstructionLabel(ctx.analyticalDate)} (data as of ${fmtDate(ctx.asOf)})`
    : `as of ${fmtDate(ctx.asOf)}`);
  return parts.join(" · ");
}


/** Pixel dimensions and device ratio for an export request (§11, §12).
 *
 *  A NAMED size means those pixels. Multiplying 1920x1080 by a 1.25 device ratio produced a
 *  2400x1350 file — sharper, but not what someone building a 1920x1080 slide asked for. The
 *  viewport option is the opposite case: it should match what the reader is looking at, at their
 *  screen's sharpness, so it keeps the device ratio.
 *
 *  Either way the map renders at the final pixel count directly; nothing is captured small and
 *  scaled up afterwards, which is what makes an export look soft.
 */
export function exportPixelSize(
  size: string, viewportW: number, viewportH: number, dpr: number,
): { width: number; height: number; pixelRatio: number } {
  if (size === "viewport") {
    return {
      width: viewportW,
      height: viewportH,
      pixelRatio: Math.max(1, Math.min(2, dpr || 1)),
    };
  }
  const [w, h] = size.split("x").map(Number);
  return { width: w, height: h, pixelRatio: 1 };
}
