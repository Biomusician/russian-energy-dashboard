/** Shareable deep-link state (§20-22). The full analyst view — choropleth surface, activity
 *  window, timeline position, selected region, layer toggles, filter subsets, camera and, since
 *  iteration 24, the open Evidence Inspector ("Why this number?") — is
 *  encoded into the URL query so a link reproduces exactly what the sender was looking at, and
 *  a bookmark survives a reload. Encoding rules:
 *    - only NON-DEFAULT values are written, so an untouched dashboard keeps a clean URL;
 *    - the timeline is stored as a DATE (survives a dataset rebuild that changes step counts),
 *      resolved back to a step via stepFor() on load;
 *    - filter sets are written only when they are a strict subset of "everything".
 *  Nothing here is operational: it is view state over public, aggregated data. */

import type { ActivityWindow, Metric } from "./App";

export interface CameraState {
  lng: number;
  lat: number;
  zoom: number;
}

/** Everything a link can carry. All optional — absent means "use the app default". */
export interface DeepLink {
  metric?: Metric;
  activityWindow?: ActivityWindow;
  date?: string;
  selected?: string;
  classes?: string[];
  causes?: string[];
  confidences?: string[];
  showLines?: boolean;
  showAssets?: boolean;
  showRivers?: boolean;
  showGasNetwork?: boolean;
  showOilNetwork?: boolean;
  camera?: CameraState;
  compare?: string[];
  /** The open Evidence Inspector (iteration 24, UX-06), as `inspectorLink.ts` names it. */
  why?: string;
}

/** What `why=` may hold: the index, the build ledger, data quality, a sector or a region. Anything
 *  else is dropped on read; whether the sector or region exists is checked against the bundle. */
const WHY = /^(index|build|quality|sector:[a-z_]+|region:[A-Za-z0-9-]+)$/;

const METRIC_CODE: Record<Metric, string> = {
  esdi: "esdi",
  incidents: "ev",
  esdi_delta_30d: "d30",
  esdi_delta_90d: "d90",
};
const CODE_METRIC: Record<string, Metric> = { ev: "incidents", d30: "esdi_delta_30d", d90: "esdi_delta_90d", esdi: "esdi" };
const ACT_CODE: Record<ActivityWindow, string> = { cumulative: "cum", "30d": "30", "90d": "90" };
const CODE_ACT: Record<string, ActivityWindow> = { "30": "30d", "90": "90d", cum: "cumulative" };

/** Explicit "the reader turned everything off". No taxonomy key is "-", and no old link contains
 *  one, so adding it costs nothing in compatibility.
 *
 *  Without it, an empty filter set encoded as `cls=` and decoded back to "no filter pinned",
 *  i.e. ALL. The sender saw an empty map; the recipient saw everything on it. A link that shows
 *  MORE than the person sharing it could see is the worst kind this feature can produce. */
const NONE = "-";

/** `o[k]` where `o` is a plain object literal reaches Object.prototype, so `m=constructor`
 *  yields a FUNCTION and `r=constructor` passes an existence check for a region that does not
 *  exist. Every lookup keyed by a value from the query string goes through this. */
export function has(o: object, k: string): boolean {
  return Object.prototype.hasOwnProperty.call(o, k);
}

/** Build the query string (without a leading "?") for the given view. `allClasses` etc. are the
 *  full key universes, so a set equal to "all" is omitted rather than spelled out. */
export function encodeDeepLink(
  v: {
    metric: Metric;
    activityWindow: ActivityWindow;
    date: string | null;
    latestDate: string;
    selected: string | null;
    classes: Set<string>;
    causes: Set<string>;
    confidences: Set<string>;
    allClasses: string[];
    allCauses: string[];
    allConfidences: string[];
    showLines: boolean;
    showAssets: boolean;
    showRivers: boolean;
    showGasNetwork: boolean;
    showOilNetwork: boolean;
    camera: CameraState | null;
    compare: string[];
    /** The open Inspector's link name, or null when it is closed (or opened somewhere a link does
     *  not reach). Optional so a caller that predates it writes no `why`. */
    why?: string | null;
  },
): string {
  const p = new URLSearchParams();
  if (v.metric !== "esdi") p.set("m", METRIC_CODE[v.metric]);
  if (v.activityWindow !== "cumulative") p.set("a", ACT_CODE[v.activityWindow]);
  if (v.date && v.date !== v.latestDate) p.set("d", v.date);
  if (v.selected) p.set("r", v.selected);

  const subset = (set: Set<string>, all: string[]) => {
    if (set.size >= all.length) return null;          // equals the default: omit it
    if (set.size === 0) return NONE;                  // explicitly nothing, not "unspecified"
    return all.filter((k) => set.has(k)).join(",");
  };
  const cls = subset(v.classes, v.allClasses);
  const cau = subset(v.causes, v.allCauses);
  const con = subset(v.confidences, v.allConfidences);
  if (cls !== null) p.set("cls", cls);
  if (cau !== null) p.set("cau", cau);
  if (con !== null) p.set("con", con);

  // Layers: assets default ON, the rest default OFF — encode only the departures.
  const ly: string[] = [];
  if (v.showLines) ly.push("lines");
  if (!v.showAssets) ly.push("noassets");
  if (v.showRivers) ly.push("rivers");
  if (v.showGasNetwork) ly.push("gas");
  if (v.showOilNetwork) ly.push("oil");
  if (ly.length) p.set("ly", ly.join(","));

  if (v.camera) {
    p.set("cam", `${v.camera.lng.toFixed(3)},${v.camera.lat.toFixed(3)},${v.camera.zoom.toFixed(2)}`);
  }
  if (v.compare.length) p.set("cmp", v.compare.join(","));
  if (v.why && WHY.test(v.why)) p.set("why", v.why);
  return p.toString();
}

/** Parse a query string (with or without a leading "?") into a partial DeepLink. Unknown or
 *  malformed values are ignored, never thrown — a bad link degrades to defaults, not a crash. */
export function decodeDeepLink(search: string): DeepLink {
  const p = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const out: DeepLink = {};

  const m = p.get("m");
  if (m && has(CODE_METRIC, m)) out.metric = CODE_METRIC[m];
  const a = p.get("a");
  if (a && has(CODE_ACT, a)) out.activityWindow = CODE_ACT[a];
  const d = p.get("d");
  if (d && /^\d{4}-\d{2}-\d{2}$/.test(d)) out.date = d;
  const r = p.get("r");
  if (r) out.selected = r;

  const list = (key: string) => {
    const raw = p.get(key);
    if (raw == null) return undefined;                 // not pinned at all -> caller's default
    if (raw === NONE) return [];                       // pinned to nothing, which is not "all"
    const parts = raw.split(",").filter(Boolean);
    return parts.length ? parts : undefined;           // legacy "cls=" meant unspecified
  };
  const cls = list("cls"); if (cls) out.classes = cls;
  const cau = list("cau"); if (cau) out.causes = cau;
  const con = list("con"); if (con) out.confidences = con;

  const ly = p.get("ly");
  if (ly != null) {
    const set = new Set(ly.split(","));
    out.showLines = set.has("lines");
    out.showAssets = !set.has("noassets");
    out.showRivers = set.has("rivers");
    out.showGasNetwork = set.has("gas");
    out.showOilNetwork = set.has("oil");
  }

  const cam = p.get("cam");
  if (cam) {
    const [lng, lat, zoom] = cam.split(",").map(Number);
    // Clamp rather than reject a merely out-of-range camera: an absurd zoom or an off-globe
    // centre from a mangled link should land somewhere sensible, not blank the map. Bounds match
    // the map's own maxZoom and the valid lat/lon domain.
    if ([lng, lat, zoom].every(Number.isFinite)) {
      out.camera = {
        lng: clamp(lng, -180, 180),
        lat: clamp(lat, -85, 85),
        zoom: clamp(zoom, 0, 9),
      };
    }
  }
  const cmp = p.get("cmp");
  if (cmp) {
    // De-duplicate before capping, so "A,A,A,B" keeps two regions rather than one.
    out.compare = [...new Set(cmp.split(",").map((s) => s.trim()).filter(Boolean))].slice(0, 3);
  }
  const why = p.get("why");
  if (why && WHY.test(why)) out.why = why;
  return out;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}
