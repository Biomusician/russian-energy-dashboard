/** Loads the static JSON payload the Python pipeline writes into public/data/.
 *  There is no API: every file here is a build artifact served straight off the CDN.
 *
 *  Deploy-window resilience (iteration 5): on a static CDN, a freshly deployed bundle can
 *  briefly fetch data files an edge node has not caught up to. Core files stay required and
 *  fail loudly if genuinely absent; optional context layers degrade to empty rather than
 *  white-screening the whole dashboard; and a one-version schema skew (N or N-1) is
 *  tolerated. See docs/DEPLOYMENT.md. */

import type {
  Bundle, SchemaCheck, PipelineRegistry, RegionExplanation, BuildChanges, DataQuality, HistorySeries, ResolvedPoint, LifecyclePayload, ProductionHistory, PublishedBuild,
} from "./types";

const BASE = `${import.meta.env.BASE_URL}data`;

/** Schema this frontend build was written for, and the oldest it still renders. */
export const SUPPORTED_SCHEMA = 2;
export const MIN_SUPPORTED_SCHEMA = 1;

const EMPTY_FC: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

/** Decide whether a payload of `dataVersion` is safe for an app built for `appVersion`.
 *  The static-CDN deploy window means new code briefly reading old data (back-compat) or,
 *  more rarely, old code reading new data (forward). We render in every case and only flag
 *  a genuine skew: a one-day-stale dashboard beats a white screen. A payload with no
 *  schema_version predates the field and is version 1 by definition. */
export function schemaCompatibility(
  dataVersion: number | undefined | null,
  appVersion: number = SUPPORTED_SCHEMA,
  minVersion: number = MIN_SUPPORTED_SCHEMA,
): SchemaCheck {
  const v = dataVersion ?? 1;
  let mode: SchemaCheck["mode"];
  if (v === appVersion) mode = "exact";
  else if (v > appVersion) mode = "forward";
  else mode = v >= minVersion ? "back" : "unsupported";
  return { dataVersion: v, appVersion, ok: mode !== "unsupported", mode };
}

async function grab<T>(name: string): Promise<T> {
  const res = await fetch(`${BASE}/${name}`);
  if (!res.ok) {
    throw new Error(`could not load ${name} (HTTP ${res.status}) — run the pipeline first`);
  }
  return (await res.json()) as T;
}

/** Load a file that may legitimately be absent: an optional context layer, or a file a
 *  stale CDN edge has not caught up to during a deploy. Returns `fallback` instead of
 *  throwing, so a missing optional layer degrades the map rather than crashing the app. */
export async function grabOptional<T>(name: string, fallback: T): Promise<T> {
  try {
    const res = await fetch(`${BASE}/${name}`);
    if (!res.ok) {
      console.warn(`optional layer ${name} absent (HTTP ${res.status}); continuing without it`);
      return fallback;
    }
    return (await res.json()) as T;
  } catch (err) {
    console.warn(`optional layer ${name} failed to load; continuing without it`, err);
    return fallback;
  }
}

// One theatre load per page (iteration 21): started by prefetchRoute as soon as the theatre's route
// is known, in parallel with the theatre's own code, and picked up by App when it mounts. A failure
// is not kept, so a retry fetches again.
let bundlePromise: Promise<Bundle> | null = null;

export function loadBundle(): Promise<Bundle> {
  if (!bundlePromise) {
    const p = fetchBundle();
    bundlePromise = p;
    p.catch(() => { if (bundlePromise === p) bundlePromise = null; });
  }
  return bundlePromise;
}

// regions.json is read by two consumers: the theatre's bundle and the global search (which wants
// the region names the first time the search box is focused). They share one request, so a reader
// who searches on the home page and then opens the theatre does not download the file twice.
// A failure is not kept, so the next caller retries.
let regionsPromise: Promise<Bundle["regions"]> | null = null;

export function loadRegionRows(): Promise<Bundle["regions"]> {
  if (!regionsPromise) {
    const p = grab<Bundle["regions"]>("regions.json");
    regionsPromise = p;
    p.catch(() => { if (regionsPromise === p) regionsPromise = null; });
  }
  return regionsPromise;
}

export function prefetchBundle(): void {
  loadBundle().catch(() => undefined);
}

// The theatre's line network (iteration 22). At about 2.4 MB it is the theatre's largest file, and
// neither the choropleth nor the controls need it: its layer is off by default. It used to be one of
// the files the whole dashboard waited for. Now it is its own request, started at the same moment
// as the others so it arrives no later than before, and the map adds the lines when it lands. The
// file, its name and its contents are unchanged. A failure is not kept, so "Try again" asks again.
let linesPromise: Promise<GeoJSON.FeatureCollection> | null = null;

export function loadLines(): Promise<GeoJSON.FeatureCollection> {
  if (!linesPromise) {
    const p = grab<GeoJSON.FeatureCollection>("assets_lines.geojson");
    linesPromise = p;
    p.catch(() => { if (linesPromise === p) linesPromise = null; });
  }
  return linesPromise;
}

async function fetchBundle(): Promise<Bundle> {
  // Started here, not awaited: in flight alongside the core files, picked up by App.
  loadLines().catch(() => undefined);
  const [
    snapshot, national, regional, incidents, regions, assets, taxonomy,
    regionsGeo, contextLand, contextBorders, ocean,
  ] = await Promise.all([
    grab<Bundle["snapshot"]>("snapshot.json"),
    grab<Bundle["national"]>("index_national.json"),
    grab<Bundle["regional"]>("index_regional.json"),
    grab<Bundle["incidents"]>("incidents.json"),
    loadRegionRows(),
    grab<Bundle["assets"]>("assets.json"),
    grab<Bundle["taxonomy"]>("taxonomy.json"),
    grab<Bundle["regionsGeo"]>("regions.geojson"),
    grab<Bundle["contextLand"]>("context_land.geojson"),
    grab<Bundle["contextBorders"]>("context_borders.geojson"),
    grab<Bundle["ocean"]>("ocean.geojson"),
  ]);

  // Optional context layers (iteration 5): absent on older data or a lagging edge -> empty.
  // Rivers and the continental pipeline networks are NOT loaded here. They are off by
  // default and can be large, so they lazy-load on first toggle via loadContextLayer()
  // below — keeping the analytic dashboard's first paint fast (§16).
  // Absent on an N-1 payload or a lagging edge -> null, which the UI reports as "no
  // comparison available" rather than as a build in which nothing changed.
  const buildChanges = await grabOptional<BuildChanges | null>("build_changes.json", null);

  const schema = schemaCompatibility(snapshot.schema_version);
  if (schema.mode !== "exact") {
    console.warn(
      `data schema ${schema.dataVersion} vs app schema ${schema.appVersion} (${schema.mode}); ` +
        "rendering best-effort",
    );
  }

  return {
    snapshot, national, regional, incidents, regions, assets, taxonomy,
    regionsGeo, contextLand, contextBorders, ocean,
    buildChanges,
    schema,
  };
}

/** Lazy-load an optional context layer (rivers or a pipeline network) on first use, then
 *  cache it for the session. Absent/late files degrade to an empty FeatureCollection rather
 *  than throwing, so the core dashboard never depends on them (§16, §35). */
const contextLayerCache = new Map<string, GeoJSON.FeatureCollection>();
export async function loadContextLayer(file: string): Promise<GeoJSON.FeatureCollection> {
  const cached = contextLayerCache.get(file);
  if (cached) return cached;
  const fc = await grabOptional<GeoJSON.FeatureCollection>(file, EMPTY_FC);
  contextLayerCache.set(file, fc);
  return fc;
}

/** Index of the timeline step at or before `date`. */
export function stepFor(dates: string[], date: string): number {
  let lo = 0;
  let hi = dates.length - 1;
  if (date <= dates[0]) return 0;
  if (date >= dates[hi]) return hi;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (dates[mid] <= date) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/** ISO date `delta` days from `iso` (delta may be negative). Deterministic — used for the
 *  trend windows, which are always relative to the scrubber position, never wall-clock now. */
export function addDays(iso: string, delta: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return iso; // empty/malformed -> pass through rather than throw
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() + delta);
  return dt.toISOString().slice(0, 10);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  // Curated source records carry prose dates ("6 July 2026") alongside ISO ones. Splitting one
  // of those on "-" yields a NaN month and renders "undefined 6 July 2026"; it is already
  // human-readable, so pass it through untouched.
  if (!/^\d{4}-\d{2}(-\d{2})?$/.test(iso)) return iso;
  const [y, m, d] = iso.split("-");
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const mon = months[Number(m) - 1] ?? m;
  return d ? `${Number(d)} ${mon} ${y}` : `${mon} ${y}`;
}

export function fmtNum(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Acronyms that must not be sentence-cased ("Lng Terminal" reads as a typo, and the left rail
 *  spells the same class "LNG terminal"). */
const ACRONYMS: Record<string, string> = { lng: "LNG", gpp: "GPP", chp: "CHP", npp: "NPP", hv: "HV" };

/** Evidence families, spelled the same way everywhere.
 *
 *  Shared rather than duplicated because the distinction is load-bearing: "service restored" and
 *  "facility reconstituted" are different claims about different things, and an exported image
 *  that blurs them is the misreading P7 exists to prevent.
 */
export const FAMILY_LABEL: Record<string, string> = {
  service_restoration: "service restoration",
  unit_restart: "unit restart",
  facility_reconstitution: "facility reconstitution",
  // A partial restart is its own family (iteration 24 red team, RE-01), never "service restoration".
  partial_operations: "partial operations resumed",
  flow_rerouting: "flow rerouting",
  estimate: "estimate",
  none: "no recovery evidence",
};

export function titleCase(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\b\w+/g, (w) => ACRONYMS[w.toLowerCase()] ?? w.charAt(0).toUpperCase() + w.slice(1));
}

/** "an oil refinery", "an LNG terminal", "a gas processing site": a taxonomy label inside a
 *  sentence, with the right article. The Recent tab printed "a oil terminal / storage" and
 *  "a pipeline oil". Labels that end in an activity rather than a thing get "site". */
export function withArticle(label: string): string {
  // Keep acronyms (LNG); lower-case the rest so the label reads inside a sentence.
  let phrase = label.split(" ").map((w) => (/^[A-Z]{2,}$/.test(w) ? w : w.toLowerCase())).join(" ");
  if (/(processing|generation)$/.test(phrase)) phrase += " site";
  const vowel = /^[aeiou]/.test(phrase) || /^(LNG|LPG)\b/.test(phrase);
  return `${vowel ? "an" : "a"} ${phrase}`;
}

/** "1 event" / "2 events" — an unconditional plural is a small tell that nobody read the output. */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Signed, fixed-precision delta (e.g. "+1.21", "−0.69", "±0.00"). Uses a real minus sign so a
 *  negative never looks like a hyphenated range. For the PARTS of a decomposition (a sector's or a
 *  facility's points), which keep two decimals so they add up and say so beside them. An index
 *  movement itself goes through `fmtIndexMove` (indexText.ts), at the headline's one decimal
 *  (iteration 24 red team, UX-RT-06). */
export function fmtDelta(v: number, digits = 2): string {
  return (v > 0 ? "+" : v < 0 ? "−" : "±") + Math.abs(v).toFixed(digits);
}

/** What a "last N days" comparison ACTUALLY resolved to.
 *
 *  The index series is weekly, so a "30-day change" is really a comparison against the nearest
 *  earlier weekly step — typically 28 or 35 days back, and less near the start of the series.
 *  Every consumer gets the real numbers so the UI can label a 28-day comparison honestly instead
 *  of asserting an exact 30-day observation. `comparisonStep <= step` always, so a window can
 *  never reach into the future of the scrubber. */
export interface WindowRef {
  requestedWindowDays: number;
  actualComparisonDays: number;
  comparisonDate: string;
  comparisonStep: number;
  /** True when the series starts less than the requested window before the scrubber, so the
   *  comparison is necessarily shorter than asked for. */
  truncatedBySeriesStart: boolean;
}

export function windowRef(dates: string[], step: number, requestedWindowDays: number): WindowRef {
  const here = Math.max(0, Math.min(dates.length - 1, step));
  const target = addDays(dates[here], -requestedWindowDays);
  const comparisonStep = Math.min(here, stepFor(dates, target));
  const comparisonDate = dates[comparisonStep];
  return {
    requestedWindowDays,
    actualComparisonDays: daysBetween(comparisonDate, dates[here]),
    comparisonDate,
    comparisonStep,
    truncatedBySeriesStart: comparisonStep === 0 && dates[0] > target,
  };
}

/** Whole days from `a` to `b` (negative if b precedes a). */
export function daysBetween(a: string, b: string): number {
  const p = (iso: string) => {
    const [y, m, d] = iso.split("-").map(Number);
    return Date.UTC(y, m - 1, d);
  };
  return Math.round((p(b) - p(a)) / 86400000);
}

/** Rows whose date falls in the half-open trailing window (windowStart, windowEnd].
 *
 *  Half-open on purpose: the window END is the scrubber date and is INCLUDED (something recorded
 *  today is "what changed today"), while the start boundary is excluded so adjacent windows do
 *  not double-count a row. Nothing dated after the scrubber can ever pass, which is what keeps
 *  the panel honest when the reader scrubs into history. */
export function inWindow<T>(
  rows: readonly T[],
  dateOf: (row: T) => string | null | undefined,
  windowStart: string,
  windowEnd: string,
  keep?: (row: T) => boolean,
): T[] {
  return rows.filter((r) => {
    const d = dateOf(r);
    if (!d || d <= windowStart || d > windowEnd) return false;
    return keep ? keep(r) : true;
  });
}

/** A reader-facing label for an asset id: its name if any source gives one, else a label derived
 *  from the slug ("kuibyshev-refinery" -> "Kuibyshev refinery"), else "Unknown asset". Never the
 *  raw id (iteration 17 defect: nine contributing facilities printed as internal ids). */
export function assetLabel(id: string, ...names: (string | null | undefined)[]): string {
  const named = names.find((n) => n && n.trim());
  if (named) return displayName(named);
  const words = id.replace(/:.*$/, "").split(/[-_]+/).filter((w) => w && !/^\d+$/.test(w));
  if (!words.length) return "Unknown asset";
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** First line of a name, for single-line UI rows.
 *
 *  A few curated corpus entries are multi-line complexes ("Ust-Luga Multimodal Complex\n* Ust-Luga
 *  Oil JSC terminal\n* ..."). Rendered raw in a compact row that collapses into an unreadable run
 *  of text, so rows take the head and mark that more is folded in. The underlying data is left
 *  alone — this is presentation only. */
export function displayName(name: string | null | undefined): string {
  if (!name) return "";
  const [head, ...rest] = name.split("\n");
  const trimmed = head.trim();
  return rest.some((r) => r.trim()) ? `${trimmed} (+${rest.filter((r) => r.trim()).length})` : trimmed;
}

/** Canonical pipeline registry: entity identity, source mappings, temporal status and
 *  segment-weighted geometry completeness, keyed by canonical id.
 *
 *  Lazy like the network layers, and for the same reason — it is only needed once a reader
 *  clicks a route, so it must not sit in the first paint. Absent file degrades to an empty
 *  registry: the route panel then shows what the feature itself carries and says the rest is
 *  unavailable, rather than the app failing. */
let registryCache: PipelineRegistry | null = null;
export async function loadPipelineRegistry(): Promise<PipelineRegistry> {
  if (registryCache) return registryCache;
  registryCache = await grabOptional<PipelineRegistry>("pipeline_registry.json", {
    entities: {}, nodes: {}, generated_note: "",
  });
  return registryCache;
}

/** Per-region decomposition (iteration 11). Kept out of the first paint: it covers all 80
 *  regions and is only read when someone asks a region "why". Absent file degrades to an empty
 *  map, and the Inspector then says the explanation is unavailable for this build rather than
 *  inventing one. */
let regionalExplanationCache: Record<string, RegionExplanation> | null = null;
export async function loadRegionalExplanations(): Promise<Record<string, RegionExplanation>> {
  if (regionalExplanationCache) return regionalExplanationCache;
  regionalExplanationCache = await grabOptional<Record<string, RegionExplanation>>(
    "explanations_regional.json", {});
  return regionalExplanationCache;
}

/** Source freshness and quality (iteration 11). Opened on demand rather than loaded with the
 *  bundle: it is a reference view, not something the first paint needs. Absent file degrades to
 *  null and the panel says the payload predates it, rather than rendering an empty bill of
 *  health — which would be the most misleading possible failure for this particular view. */
let dataQualityCache: DataQuality | null = null;
export async function loadDataQuality(): Promise<DataQuality | null> {
  if (dataQualityCache) return dataQualityCache;
  dataQualityCache = await grabOptional<DataQuality | null>("data_quality.json", null);
  return dataQualityCache;
}

/** The per-step historical series the comparison workspace consumes (P6). Lazy: it is only read
 *  when someone opens the comparison, and it holds every timestep. Absent file degrades to null
 *  and the workspace says the payload predates it rather than reconstructing anything. */
let publishedCache: ProductionHistory | null = null;

/** What the dashboard actually served (iteration 16). Optional: an older payload has none. */
export async function loadProductionHistory(): Promise<ProductionHistory | null> {
  if (publishedCache) return publishedCache;
  publishedCache = await grabOptional<ProductionHistory | null>("production_history.json", null);
  return publishedCache;
}

/** The build being served at the end of `day` (UTC), or null before history begins. Mirrors
 *  `production_history.as_published_on`; it chooses a served build and computes nothing. */
export function asPublishedOn(h: ProductionHistory, day: string): PublishedBuild | null {
  let current: PublishedBuild | null = null;
  for (const e of h.entries) {
    if (e.served_from.slice(0, 10) <= day) current = e;
    else break;
  }
  return current;
}

/** Events first SERVED after the build in force on `a` and up to the one in force on `b`. */
export function firstServedBetween(h: ProductionHistory, a: string, b: string): string[] {
  const out: string[] = [];
  for (const e of h.entries) {
    const d = e.served_from.slice(0, 10);
    if (d > a && d <= b) out.push(...(e.events_added ?? []));
  }
  return out;
}

let historyCache: HistorySeries | null = null;
export async function loadHistorySeries(): Promise<HistorySeries | null> {
  if (historyCache) return historyCache;
  historyCache = await grabOptional<HistorySeries | null>("history_series.json", null);
  return historyCache;
}

/** Resolve a requested date to the series point at or before it (§11).
 *
 *  Mirrors `history.resolve_step` in the pipeline, and is the one piece of date arithmetic the
 *  frontend does. It computes no scores — it only chooses which precomputed step to read — so
 *  it cannot drift into being a second scoring model. `exact` drives the UI's disclosure: a
 *  weekly series point must never be presented as a daily observation. */
export function resolvePoint(dates: string[], requested: string): ResolvedPoint | null {
  if (!dates.length) return null;
  const step = stepFor(dates, requested);
  return {
    requested_date: requested,
    resolved_series_date: dates[step],
    step,
    exact: dates[step] === requested,
  };
}

/** Recovery lifecycle episodes (P7). Lazy: each episode carries a per-step modelled trajectory
 *  and most sessions never open the explorer. */
let lifecycleCache: LifecyclePayload | null = null;
export async function loadLifecycle(): Promise<LifecyclePayload | null> {
  if (lifecycleCache) return lifecycleCache;
  lifecycleCache = await grabOptional<LifecyclePayload | null>("recovery_lifecycle.json", null);
  return lifecycleCache;
}
