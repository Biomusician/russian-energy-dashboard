import { useEffect, useMemo, useRef, useState } from "react";
import { addDays, loadBundle, loadLines, stepFor } from "./data";
import type { Asset, Bundle, Incident, RegionSnapshot, ProductionHistory } from "./types";
import { decodeDeepLink, encodeDeepLink, has, type CameraState } from "./urlState";
import Ribbon from "./components/Ribbon";
import StalenessNotice from "./components/StalenessNotice";
import Filters from "./components/Filters";
import MapPanel from "./components/MapPanel";
import Dossier from "./components/Dossier";
import Timeline from "./components/Timeline";
import Methodology from "./components/Methodology";
import Inspector, { type InspectTarget } from "./components/Inspector";
import { inspectorFromLink, inspectorLink } from "./inspectorLink";
import type { CompareState } from "./components/Comparison";
import Briefing, { type ExportSize } from "./components/Briefing";
import {
  DEFAULT_OPTIONS, briefingFilename, buildBriefingContext, exportPixelSize,
} from "./briefing";
import { downloadBlob, exportMapPng, withSourceData } from "./mapExport";
import { localISODate } from "./freshness";
import { zeroReasonAt } from "./absence";
import { drawBriefingFrame } from "./briefingFrame";
import { fmtNum, loadHistorySeries, loadLifecycle, loadProductionHistory, resolvePoint } from "./data";
import type maplibregl from "maplibre-gl";
import type { HistorySeries, LifecyclePayload } from "./types";
import ComparisonTray from "./components/ComparisonTray";
import { useLayoutMode } from "./useLayoutMode";
import { LayoutChrome } from "./components/LayoutChrome";
import { useTheatreName } from "./components/TheatreBar";
import { modeOf, type TheatreMode } from "./theatreMode";

/** Choropleth surfaces. The two "esdi_delta" surfaces are a DIVERGING change view (§14-15):
 *  how much a region's exposure index rose or fell over the trailing window, never a claim of
 *  physical damage. */
export type Metric = "esdi" | "incidents" | "esdi_delta_30d" | "esdi_delta_90d";

/** Recent-activity halo window (§16). "activity" = new recorded events in the trailing window;
 *  it is NOT current impairment and NOT damage. "cumulative" is every event to the scrubber. */
export type ActivityWindow = "cumulative" | "30d" | "90d";

/** A one-shot request for the map to frame something (from search, §21). The nonce lets the same
 *  target be re-triggered; bounds fits a region bbox, center+zoom frames an asset point. */
export interface FlyTarget {
  bounds?: [number, number, number, number];
  center?: [number, number];
  zoom?: number;
  nonce: number;
}

export interface FilterState {
  classes: Set<string>;
  causes: Set<string>;
  confidences: Set<string>;
  showLines: boolean;
  showAssets: boolean;
  showRivers: boolean;
  showGasNetwork: boolean;
  showOilNetwork: boolean;
  metric: Metric;
  activityWindow: ActivityWindow;
}

const ALL_CONFIDENCES = ["confirmed", "probable", "possible", "unverified"];

/** A region's label for the briefing frame and the exported image.
 *
 *  It read "Krasnodar Krai · 0.00" for a region with live recorded impairment that the index
 *  cannot size — indistinguishable, in an image that will outlive this page, from a region that
 *  was looked at and found undisturbed. The zero taxonomy travels on the region record, so the
 *  label can say which zero it is. */
function regionLabel(region: RegionSnapshot, value: number, atLatest: boolean): string {
  const base = `${region.name} · ${fmtNum(value, 2)}`;
  if (value !== 0) return base;
  // The basis is true of the publication date only, so an earlier step gets no reason (AB-07).
  const why = zeroReasonAt(value, region.zero_basis, atLatest);
  return why ? `${base} — ${why}` : base;
}

export default function App() {
  // Deep-link the sender was looking at (§20-22), read once. Absent keys fall back to defaults.
  const initial = useMemo(() => decodeDeepLink(window.location.search), []);

  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The line network arrives on its own request (iteration 22): the map draws its regions and
  // controls first and adds the lines when this lands. A failure costs that layer, not the page.
  const [lines, setLines] = useState<GeoJSON.FeatureCollection | null>(null);
  const [linesFailed, setLinesFailed] = useState(false);
  const requestLines = () => {
    setLinesFailed(false);
    loadLines().then(setLines).catch(() => setLinesFailed(true));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(requestLines, []);
  const [step, setStep] = useState(0);
  const [selected, setSelected] = useState<string | null>(initial.selected ?? null);
  const [selectedAsset, setSelectedAsset] = useState<{ asset: Asset; key: string } | null>(null);
  const [methodOpen, setMethodOpen] = useState(false);
  // The Inspector navigation stack (iteration 11 §3). A stack rather than a single target so
  // a reader who drilled headline -> sector -> facility -> event can walk back out the way
  // they came in instead of restarting the trail.
  const [inspect, setInspect] = useState<InspectTarget[] | null>(null);
  // Two-date comparison (P6). Null when closed; the dossier becomes the workspace when set.
  const [compare, setCompare] = useState<CompareState | null>(null);
  // Recovery lifecycle explorer. The selected episode is held here, not in the panel, so
  // closing and reopening returns the reader to where they were (P7 §18).
  const [lifecycleOpen, setLifecycleOpen] = useState(false);
  const [lifecycleEpisode, setLifecycleEpisode] = useState<string | null>(null);

  // --- briefing / export (P8) --------------------------------------------------------------
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [briefing, setBriefing] = useState(false);
  const [briefOptions, setBriefOptions] = useState(DEFAULT_OPTIONS);
  const [exportBusy, setExportBusy] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportResult, setExportResult] = useState<string | null>(null);
  const [history, setHistory] = useState<HistorySeries | null>(null);
  const [published, setPublished] = useState<ProductionHistory | null>(null);
  // Panel state to restore when briefing ends (§5). Briefing implies map focus; exiting must
  // not leave the reader in a stripped-down interface they did not choose.
  const preBriefing = useRef<{ mapFocus: boolean; dossier: boolean; filters: boolean } | null>(null);

  const [lifecycleData, setLifecycleData] = useState<LifecyclePayload | null>(null);

  useEffect(() => {
    if (briefing) loadHistorySeries().then(setHistory);
    if (briefing || compare?.history === "published") loadProductionHistory().then(setPublished);
  }, [briefing, compare?.history]);

  // The exported frame must be able to name the episode the reader has open, so the payload is
  // fetched whenever an episode is selected — not only while the explorer panel is mounted.
  useEffect(() => {
    if (lifecycleEpisode && !lifecycleData) loadLifecycle().then(setLifecycleData);
  }, [lifecycleEpisode, lifecycleData]);

  const enterBriefing = () => {
    preBriefing.current = { mapFocus, dossier: dossierOpen, filters: filtersOpen };
    setMapFocus(true);
    setDossierOpen(false);
    setFiltersOpen(false);
    setBriefing(true);
  };

  const exitBriefing = () => {
    setBriefing(false);
    const prev = preBriefing.current;
    if (prev) {
      setMapFocus(prev.mapFocus);
      setDossierOpen(prev.dossier);
      setFiltersOpen(prev.filters);
    }
    preBriefing.current = null;
    setExportError(null);
    setExportResult(null);
  };
  // The three views (Analyze · Map focus · Briefing) are derived from the two booleans above, so
  // the mode switch adds no new state. It deliberately touches nothing that the URL mirrors —
  // selection, filters, date, camera, comparison tray — so a mode change can never alter a link.
  const switchMode = (target: TheatreMode) => {
    if (target === "brief") {
      if (!briefing) enterBriefing();
      return;
    }
    // Leaving briefing restores the panels the reader had; the target then sets map focus.
    if (briefing) exitBriefing();
    setMapFocus(target === "focus");
  };

  // One reader-facing name for the theatre, from the manifest, in the header and the tab title.
  const theatreName = useTheatreName();
  useEffect(() => { document.title = `Energy Disruption Monitor — ${theatreName}`; }, [theatreName]);

  // Region comparison tray (§17): up to three pinned regions; a fourth pushes out the oldest.
  const [compareRegions, setCompareRegions] = useState<string[]>(initial.compare ?? []);
  const toggleCompare = (code: string) =>
    setCompareRegions((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code)
      : prev.length >= 3 ? [...prev.slice(1), code]
      : [...prev, code]);
  // Search-driven map framing (§21). A monotonically increasing nonce re-triggers the same target.
  const [flyTarget, setFlyTarget] = useState<FlyTarget | null>(null);
  const flyNonce = useRef(0);
  // Camera is first-class shareable state (§22): seeded from the link, then kept in sync as
  // the user pans/zooms so the URL always reproduces the current frame.
  const [camera, setCamera] = useState<CameraState | null>(initial.camera ?? null);

  const [filters, setFilters] = useState<FilterState>({
    classes: new Set(),
    causes: new Set(),
    confidences: new Set(),
    showLines: initial.showLines ?? false,
    showAssets: initial.showAssets ?? true,
    showRivers: initial.showRivers ?? false,
    showGasNetwork: initial.showGasNetwork ?? false,
    showOilNetwork: initial.showOilNetwork ?? false,
    metric: initial.metric ?? "esdi",
    activityWindow: initial.activityWindow ?? "cumulative",
  });

  useEffect(() => {
    loadBundle()
      .then((b) => {
        setBundle(b);
        // Open at the deep-linked date if any, else at the present — the question a monitoring
        // dashboard is usually asked; the scrubber is there to walk backwards.
        const openStep = initial.date ? stepFor(b.national.dates, initial.date) : b.national.dates.length - 1;
        setStep(openStep);
        // A link made with "Why this number?" open reopens it (iteration 24, UX-06).
        const linked = inspectorFromLink(initial.why, b, openStep);
        if (linked) setInspect([linked]);
        // A deep-linked region that no longer exists (renamed, rescoped, or simply mistyped) is
        // dropped rather than left selected — a dossier for a phantom region is worse than none.
        // `has`, not `regions[code]`: a plain-object lookup reaches Object.prototype, so
        // `?r=constructor` found a "region", kept it, and rendered a dossier headed "Object".
        // `?cmp=constructor` went further — the comparison tray read `snap.sectors` off that
        // phantom and threw, and with no error boundary the whole app unmounted to a white page.
        if (initial.selected && !has(b.snapshot.regions, initial.selected)) setSelected(null);
        setCompareRegions((prev) => prev.filter((c) => has(b.snapshot.regions, c)));

        const allClasses = Object.keys(b.taxonomy.asset_classes);
        const allCauses = Object.keys(b.taxonomy.causes);
        // A link may pin a filter SUBSET; otherwise everything is on. Intersect with the real key
        // universe so a stale link can never inject a key the taxonomy no longer has. If nothing
        // survives the intersection the link is meaningless, so fall back to "all" rather than
        // showing an empty map the reader cannot explain.
        // Three distinct cases, and collapsing the first two is how a shared link came to show
        // MORE than its sender could see: `undefined` is "not pinned" (so: all), `[]` is "pinned
        // to nothing" (so: nothing), and a non-empty list that survives nothing is a stale link
        // whose keys the taxonomy has dropped (so: all, because an unexplainable empty map is
        // worse than an unfiltered one).
        const pick = (linked: string[] | undefined, all: string[]) => {
          if (!linked) return new Set(all);
          if (linked.length === 0) return new Set<string>();
          const kept = linked.filter((k) => all.includes(k));
          return new Set(kept.length ? kept : all);
        };
        setFilters((f) => ({
          ...f,
          classes: pick(initial.classes, allClasses),
          causes: pick(initial.causes, allCauses),
          confidences: pick(initial.confidences, ALL_CONFIDENCES),
        }));
      })
      .catch((e) => setError(String(e.message ?? e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const currentDate = bundle ? bundle.national.dates[step] : "";

  /** Incidents up to the scrubber position that pass every active filter. */
  const visibleIncidents = useMemo<Incident[]>(() => {
    if (!bundle) return [];
    return bundle.incidents.filter(
      (i) =>
        i.date <= currentDate &&
        (!i.asset_class || filters.classes.has(i.asset_class)) &&
        filters.causes.has(i.cause) &&
        filters.confidences.has(i.confidence),
    );
  }, [bundle, currentDate, filters]);

  const incidentsByRegion = useMemo(() => {
    const m = new Map<string, Incident[]>();
    for (const i of visibleIncidents) {
      if (!i.region_code) continue;
      const list = m.get(i.region_code);
      if (list) list.push(i);
      else m.set(i.region_code, [i]);
    }
    return m;
  }, [visibleIncidents]);

  // Asset ids named anywhere in disruption reporting (identity, not a location) — lets the
  // dossier sub-card say whether the selected asset appears in events.
  const struckAssetIds = useMemo(
    () => (bundle ? new Set(bundle.incidents.map((i) => i.asset_id).filter(Boolean)) : new Set<string>()),
    [bundle],
  );

  // Other curated assets sharing the selected asset's administrative centroid (§9), so the
  // dossier sub-card discloses the same multiplicity the stacked map marker signals.
  const selectedAlsoHere = useMemo<Asset[]>(() => {
    const a = selectedAsset?.asset;
    if (!bundle || !a || a.precision !== "region") return [];
    return bundle.assets.filter(
      (o) => o !== a && o.precision === "region" && o.lon === a.lon && o.lat === a.lat,
    );
  }, [bundle, selectedAsset]);

  // Recent-activity halos (§16): count only the events RECORDED inside the trailing window,
  // ending at the scrubber. This is "activity" (new reports), never current impairment. In
  // "cumulative" mode we return undefined so the map keeps its original every-event-to-date
  // halo. Windows are relative to the scrubber date, so they stay meaningful while scrubbing.
  const haloByRegion = useMemo<Map<string, number> | undefined>(() => {
    if (filters.activityWindow === "cumulative" || !currentDate) return undefined;
    const days = filters.activityWindow === "30d" ? 30 : 90;
    const windowStart = addDays(currentDate, -days);
    const m = new Map<string, number>();
    for (const i of visibleIncidents) {
      if (!i.region_code || i.date <= windowStart) continue;
      m.set(i.region_code, (m.get(i.region_code) ?? 0) + 1);
    }
    return m;
  }, [filters.activityWindow, visibleIncidents, currentDate]);

  // Selecting a region clears a stale asset sub-card unless the asset belongs to that region
  // (the asset-click path selects the asset's own region, so its sub-card is preserved).
  const selectRegion = (code: string | null) => {
    setSelected(code);
    setSelectedAsset((a) => (a && a.asset.region_code === code ? a : null));
  };

  // Search picks (§21): select the target and ask the map to frame it. A region fits its bbox; an
  // asset is centred at its public point and its containing region dossier opens alongside.
  const pickRegionFromSearch = (code: string) => {
    selectRegion(code);
    const meta = bundle?.regions.find((r) => r.code === code);
    if (meta?.bbox) setFlyTarget({ bounds: meta.bbox, nonce: ++flyNonce.current });
  };
  const pickAssetFromSearch = (asset: Asset, index: number) => {
    setSelectedAsset({ asset, key: `${asset.asset_id}:${index}` });
    if (asset.region_code) setSelected(asset.region_code);
    // A region-precision asset has no facility coordinate, so flying to a tight point frame would
    // make a precision claim the card explicitly denies — and would write that precision into the
    // shareable URL, where the qualifying card does not travel. Frame its REGION instead.
    const meta = asset.region_code ? bundle?.regions.find((r) => r.code === asset.region_code) : null;
    if (asset.precision === "region" && meta?.bbox) {
      setFlyTarget({ bounds: meta.bbox, nonce: ++flyNonce.current });
    } else {
      setFlyTarget({ center: [asset.lon, asset.lat], zoom: 7, nonce: ++flyNonce.current });
    }
  };

  // Mirror the shareable view into the URL (§20-22). replaceState, so scrubbing and panning
  // never floods browser history; only NON-DEFAULT state is written, so an untouched dashboard
  // keeps a clean URL. Runs after the bundle is loaded, so the key universes are known.
  useEffect(() => {
    if (!bundle) return;
    const dates = bundle.national.dates;
    const q = encodeDeepLink({
      metric: filters.metric,
      activityWindow: filters.activityWindow,
      date: dates[step] ?? null,
      latestDate: dates[dates.length - 1],
      selected,
      classes: filters.classes,
      causes: filters.causes,
      confidences: filters.confidences,
      allClasses: Object.keys(bundle.taxonomy.asset_classes),
      allCauses: Object.keys(bundle.taxonomy.causes),
      allConfidences: ALL_CONFIDENCES,
      showLines: filters.showLines,
      showAssets: filters.showAssets,
      showRivers: filters.showRivers,
      showGasNetwork: filters.showGasNetwork,
      showOilNetwork: filters.showOilNetwork,
      camera,
      compare: compareRegions,
      why: inspectorLink(inspect),
    });
    // `sys=ru` leads every theatre URL (iteration 14). A bare URL now opens the global home, so
    // without it the theatre's own default view would reload as a different page. Links made
    // before iteration 14 carry no `sys` and still open here: see global/router.ts.
    window.history.replaceState(null, "", `${window.location.pathname}?sys=ru${q ? `&${q}` : ""}`);
  }, [bundle, filters, selected, step, camera, compareRegions, inspect]);

  // --- responsive layout (hotfix) ---------------------------------------------------------
  // The mode is imposed by the viewport; map focus is chosen by the user. Kept as two separate
  // axes so that leaving map focus restores what the person had, rather than what the window
  // size implies.
  const layoutMode = useLayoutMode();
  // Shown on the Layers button so a collapsed drawer never hides the fact that a filter is on.
  const activeFilterCount = useMemo(() => {
    let n = 0;
    if (filters.causes.size) n += 1;
    if (filters.confidences.size && filters.confidences.size < ALL_CONFIDENCES.length) n += 1;
    if (filters.activityWindow !== "cumulative") n += 1;
    if (filters.showRivers) n += 1;
    if (filters.showGasNetwork) n += 1;
    if (filters.showOilNetwork) n += 1;
    if (!filters.showLines) n += 1;
    if (!filters.showAssets) n += 1;
    return n;
  }, [filters]);
  const [mapFocus, setMapFocus] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [dossierOpen, setDossierOpen] = useState(false);

  // Which panels are drawers right now. Docked panels ignore the open flags entirely, so panel
  // STATE never has to be duplicated or reset when the mode changes — only its presentation.
  const filtersIsDrawer = mapFocus || layoutMode === "narrow";
  const dossierIsDrawer = mapFocus || layoutMode !== "wide";

  useEffect(() => {
    document.documentElement.setAttribute("data-mapfocus", mapFocus ? "on" : "off");
  }, [mapFocus]);

  // Compact chrome is a HEIGHT question, not a width one: the ribbon and timeline cost the same
  // absolute pixels at every width, so they only become expensive when the viewport is short.
  useEffect(() => {
    const apply = () => {
      // <= 900, not < 900. A 1600x900 desktop keeps the full three-column layout, and with
      // full-height chrome (126px ribbon + 111px timeline) that left the map at 49% — just under
      // target. Compacting the chrome at exactly 900 brings it to ~56% while keeping all three
      // columns, which is the better trade: the rich desktop survives, the bars give way.
      const compact = window.innerHeight <= 900 || mapFocus;
      document.documentElement.setAttribute("data-chrome", compact ? "compact" : "full");
    };
    apply();
    window.addEventListener("resize", apply);
    // Same reasoning as useLayoutMode: the resize event is not guaranteed for every change to
    // the CSS viewport, so observe the root element too.
    const ro = new ResizeObserver(apply);
    ro.observe(document.documentElement);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", apply);
    };
  }, [mapFocus]);

  // Selecting a region or an asset should reveal the dossier when it is a drawer — otherwise a
  // click appears to do nothing. It must NOT force the drawer open again on every re-render,
  // so this keys on the selection changing, not on its current value.
  const prevSelection = useRef<string | null>(null);
  useEffect(() => {
    const key = selected ?? (selectedAsset ? selectedAsset.key : null);
    if (key && key !== prevSelection.current && dossierIsDrawer) setDossierOpen(true);
    prevSelection.current = key;
  }, [selected, selectedAsset, dossierIsDrawer]);

  // Opening the comparison must reveal it. At compact and narrow the dossier is an overlay
  // drawer, so without this the workspace mounts inside a closed drawer and the button appears
  // to do nothing at exactly the sizes where the affordance is least discoverable.
  useEffect(() => {
    if (compare && dossierIsDrawer) setDossierOpen(true);
  }, [compare, dossierIsDrawer]);

  useEffect(() => {
    if (lifecycleOpen && dossierIsDrawer) setDossierOpen(true);
  }, [lifecycleOpen, dossierIsDrawer]);

  useEffect(() => {
    document.documentElement.setAttribute("data-briefing", briefing ? "on" : "off");
  }, [briefing]);

  // Built from the SAME state the map is rendering, so the exported frame can never describe a
  // different view from the one captured beside it.
  const briefingContext = useMemo(() => {
    if (!bundle) return null;
    const dates = bundle.national.dates;
    const region = selected ? bundle.snapshot.regions[selected] : null;
    const label = selectedAsset
      // §13: a region-centroid marker must say so wherever it is named.
      ? `${selectedAsset.asset.name ?? selectedAsset.asset.asset_id}`
        + (selectedAsset.asset.precision === "region"
          ? " — administrative-region placement, not facility location" : "")
      : region ? regionLabel(region, bundle.regional.regions[region.code]?.esdi[step] ?? 0, step === dates.length - 1)
      : null;
    return buildBriefingContext({
      bundle, step, currentDate,
      metricId: filters.metric,
      selectedRegion: selected,
      selectionLabel: label,
      pipelinesVisible: filters.showGasNetwork || filters.showOilNetwork,
      history,
      compare: compare ? { a: compare.a, b: compare.b, mode: compare.mode, history: compare.history } : null,
      published,
      pointA: compare ? resolvePoint(dates, compare.a) : null,
      pointB: compare ? resolvePoint(dates, compare.b) : null,
      episode: lifecycleEpisode
        ? lifecycleData?.episodes.find((e) => e.episode_id === lifecycleEpisode) ?? null
        : null,
      // The reader's own calendar date, not the UTC one. toISOString() gave UTC, so after local
      // midnight-minus-offset the exported frame measured build age a day differently from the
      // ribbon beside it — two clocks on one page, visible as "11 days" in the header and
      // "12 days" in the briefing footer.
      now: localISODate(new Date()),
      // What the map is actually drawing, so a frame scrubbed to 2024 or filtered to one cause
      // stops carrying today's unfiltered corpus total as its headline number.
      visibleIncidentCount: visibleIncidents.length,
      activityWindow: filters.activityWindow,
      filterCounts: {
        classes: [filters.classes.size, Object.keys(bundle.taxonomy.asset_classes).length],
        causes: [filters.causes.size, Object.keys(bundle.taxonomy.causes).length],
        confidences: [filters.confidences.size, ALL_CONFIDENCES.length],
      },
    });
  }, [bundle, step, currentDate, filters, selected, selectedAsset, compare, history, published,
      lifecycleEpisode, lifecycleData, visibleIncidents]);

  const runExport = async (size: ExportSize) => {
    const map = mapRef.current;
    // A click that silently does nothing is worse than an error: the reader is left unsure
    // whether the file was written.
    if (!map || !briefingContext) {
      setExportError("The map is not ready yet. Wait for it to finish loading and try again.");
      return;
    }
    setExportBusy(true);
    setExportError(null);
    setExportResult(null);
    try {
      const canvas = map.getCanvas();
      const dims = exportPixelSize(
        size, canvas.clientWidth, canvas.clientHeight, window.devicePixelRatio);
      // With the line layer on, the image waits for the line file and carries it, however far the
      // screen had got: an export made in the first second must not come out without its lines.
      let lineData: GeoJSON.FeatureCollection | null = null;
      if (filters.showLines) {
        try {
          lineData = await loadLines();
        } catch {
          throw new Error("The network lines could not be loaded, so an image with that layer switched on "
            + "cannot be made. Switch the layer off, or try again.");
        }
      }
      const res = await exportMapPng({
        source: map, ...dims,
        transformStyle: lineData ? (style) => withSourceData(style, "lines", lineData) : undefined,
        // The choropleth lives in feature state, which a copied style does not carry. Hover is
        // left behind: it is where the pointer was, not something the reader chose.
        featureStates: [{ source: "regions", ids: (bundle?.regions ?? []).map((r) => r.code), keys: ["value", "selected"] }],
        // The framing is drawn INTO the image. On screen it is DOM sitting over the map; in a
        // file it has to be pixels, or the reader gets a coloured map of Russia with nothing
        // saying it measures exposure rather than damage.
        compose: (mapCanvas) => drawBriefingFrame(mapCanvas, briefingContext, briefOptions),
      });
      downloadBlob(res.blob, briefingFilename(briefingContext));
      setExportResult(
        `Exported ${res.width}×${res.height} in ${Math.round(res.ms)} ms.`);
    } catch (err) {
      // Never a blank file: the exporter throws rather than writing an empty image, and the
      // reason reaches the reader instead of a silent failure.
      setExportError(err instanceof Error ? err.message : String(err));
    } finally {
      setExportBusy(false);
    }
  };

  // Escape closes the topmost dismissible thing. Non-modal drawers must not trap focus, so this
  // is the dismissal path rather than a focus trap.
  //
  // Briefing Mode is included because it covers the whole shell: without a key that leaves it,
  // a keyboard-only reader who entered it had no way back out except finding one button.
  useEffect(() => {
    if (!filtersOpen && !dossierOpen && !briefing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (inspect) return; // the Inspector is on top and handles its own dismissal
      if (briefing) exitBriefing();
      else if (dossierOpen) setDossierOpen(false);
      else if (filtersOpen) setFiltersOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [filtersOpen, dossierOpen, inspect, briefing]);

  if (error) {
    return (
      <div className="empty" style={{ padding: 40 }}>
        <div className="eyebrow">Data unavailable</div>
        <p style={{ maxWidth: 560, lineHeight: 1.6 }}>{error}</p>
        <p style={{ color: "var(--text-faint)" }}>
          Build the dataset with <code>python -m pipeline.run</code> from the repository
          root, then reload.
        </p>
      </div>
    );
  }

  if (!bundle) {
    return (
      <div className="empty" style={{ padding: 40 }}>
        <div className="eyebrow">Loading</div>
        <p>Reading dataset…</p>
      </div>
    );
  }

  return (
    <div className="shell">
      {/* P2: first element in the grid, so a reader cannot have taken in the headline before
          learning the headline is weeks old. */}
      <StalenessNotice snapshot={bundle.snapshot} />
      <Ribbon
        bundle={bundle}
        step={step}
        currentDate={currentDate}
        onOpenMethodology={() => setMethodOpen(true)}
        onExplain={(t) => setInspect([t])}
        onCompare={() => setCompare(compare ? null : {
          // Opens on a year-wide window ending at the live edge, which is the comparison a
          // reader almost always wants first and costs no extra interaction.
          a: addDays(currentDate, -365),
          b: currentDate,
          mode: "delta",
        })}
        comparing={!!compare}
        onLifecycle={() => setLifecycleOpen((v) => !v)}
        lifecycleOpen={lifecycleOpen}
        theatreName={theatreName}
        mode={modeOf(mapFocus, briefing)}
        onMode={switchMode}
      />
      {/* After the ribbon in the DOM, so Tab reaches the page title and header before the drawer
          toggles that sit on the map below it (iteration 21). Its controls are absolutely placed
          in the map's grid area with their own z-index, so the source order changes nothing drawn. */}
      <LayoutChrome
        mode={layoutMode}
        mapFocus={mapFocus}
        filtersIsDrawer={filtersIsDrawer}
        dossierIsDrawer={dossierIsDrawer}
        filtersOpen={filtersOpen}
        dossierOpen={dossierOpen}
        onToggleFilters={() => setFiltersOpen((v) => !v)}
        onToggleDossier={() => setDossierOpen((v) => !v)}
        onCloseDrawers={() => { setFiltersOpen(false); setDossierOpen(false); }}
        activeFilterCount={activeFilterCount}
        hasSelection={Boolean(selected || selectedAsset)}
      />
      <Filters
        drawer={filtersIsDrawer}
        open={filtersOpen}
        onCloseDrawer={() => setFiltersOpen(false)}
        bundle={bundle}
        lines={lines}
        filters={filters}
        setFilters={setFilters}
        visibleIncidents={visibleIncidents}
        onPickRegion={pickRegionFromSearch}
        onPickAsset={pickAssetFromSearch}
        compareCount={compareRegions.length}
      />
      <MapPanel
        bundle={bundle}
        step={step}
        filters={filters}
        selected={selected}
        onSelect={selectRegion}
        incidentsByRegion={incidentsByRegion}
        haloByRegion={haloByRegion}
        selectedAssetKey={selectedAsset?.key ?? null}
        onSelectAsset={(asset, key) => setSelectedAsset(asset && key ? { asset, key } : null)}
        initialCamera={initial.camera ?? null}
        onCamera={setCamera}
        flyTarget={flyTarget}
        layoutSignal={`${layoutMode}:${mapFocus}:${filtersIsDrawer}:${dossierIsDrawer}`}
        onMapReady={(m) => { mapRef.current = m; }}
        lines={lines}
        linesFailed={linesFailed}
        onRetryLines={requestLines}
        // As published carries headline figures only: the map keeps the current build rather than
        // paint a reconstruction under an as-published label.
        comparison={compare && compare.history !== "published" ? {
          stepA: stepFor(bundle.national.dates, compare.a),
          stepB: stepFor(bundle.national.dates, compare.b),
          mode: compare.mode,
        } : null}
      />
      <Dossier
        drawer={dossierIsDrawer}
        open={dossierOpen}
        onCloseDrawer={() => setDossierOpen(false)}
        bundle={bundle}
        step={step}
        selected={selected}
        currentDate={currentDate}
        incidentsByRegion={incidentsByRegion}
        visibleIncidents={visibleIncidents}
        onSelect={selectRegion}
        selectedAsset={selectedAsset?.asset ?? null}
        onClearAsset={() => setSelectedAsset(null)}
        assetStruck={selectedAsset ? struckAssetIds.has(selectedAsset.asset.asset_id) : undefined}
        assetAlsoHere={selectedAlsoHere}
        activeClasses={filters.classes}
        onExplain={(t) => setInspect([t])}
        compare={compare}
        onCompareChange={setCompare}
        onCloseCompare={() => setCompare(null)}
        lifecycleOpen={lifecycleOpen}
        onCloseLifecycle={() => setLifecycleOpen(false)}
        lifecycleEpisode={lifecycleEpisode}
        onSelectEpisode={setLifecycleEpisode}
        onOpenLifecycle={() => setLifecycleOpen(true)}
        compareRegions={compareRegions}
        onToggleCompare={toggleCompare}
        theatreName={theatreName}
      />
      <Timeline
        bundle={bundle}
        step={step}
        setStep={setStep}
        selected={selected}
        visibleIncidents={visibleIncidents}
      />
      <ComparisonTray
        bundle={bundle}
        step={step}
        codes={compareRegions}
        onRemove={(code) => setCompareRegions((p) => p.filter((c) => c !== code))}
        onClear={() => setCompareRegions([])}
        onSelect={selectRegion}
      />
      {briefing && briefingContext && (
        <Briefing
          ctx={briefingContext!}
          options={briefOptions}
          onOptions={setBriefOptions}
          onExit={exitBriefing}
          onExport={runExport}
          busy={exportBusy}
          error={exportError}
          lastResult={exportResult}
        />
      )}
      {methodOpen && <Methodology bundle={bundle} onClose={() => setMethodOpen(false)} />}
      {inspect && (
        <Inspector
          bundle={bundle}
          target={inspect}
          onNavigate={setInspect}
          onClose={() => setInspect(null)}
          onOpenLifecycle={(id) => {
            setLifecycleEpisode(id);
            setLifecycleOpen(true);
            setInspect(null);
          }}
        />
      )}
    </div>
  );
}
