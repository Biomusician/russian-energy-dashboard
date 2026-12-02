/** A null or missing index value is never drawn, sorted, ranked or printed as 0 (iteration 24,
 *  absence audit AB-14).
 *
 *  Every regional ESDI read used `?? 0`, so a null step (or a region missing from the regional
 *  series) would rank, colour and print as a measured zero: the pattern iteration 14 removed from
 *  the national ribbon. Today's payload has no null regional step, so nothing here is visible on
 *  screen; these tests feed one through each surface that read it. Each fails on the `?? 0` code.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Color, createExpression, latest } from "@maplibre/maplibre-gl-style-spec";
import ComparisonTray from "./components/ComparisonTray";
import { RegionLevels, deltaWord } from "./components/Comparison";
import Timeline from "./components/Timeline";
import { EffectsTab, OverviewTab, RankingsTab, WhatChangedTab, rankRegions } from "./components/tabs";
import type { TabProps } from "./components/tabs";
import { Sparkline, seriesRuns } from "./components/ui";
import { buildBriefingContext, regionLabel } from "./briefing";
import { NO_INDEX_VALUE, indexAt, regionMove, regionSurfaceValue } from "./indexText";
import { NO_VALUE_FILL, SEVERITY_STOPS, choroplethFill } from "./palette";
import { NO_DATA } from "./global/context";
import type { Bundle, HistorySeries, Incident, RegionSnapshot } from "./types";

const DATES = ["2026-08-25", "2026-09-01", "2026-09-08"];

const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&#x27;/g, "'").replace(/&amp;/g, "&");

function region(code: string, name: string, over: Partial<RegionSnapshot> = {}): RegionSnapshot {
  return {
    code, name, district: "Central", country: "RU", esdi_included: true, analytic_scope: "aoi",
    sovereignty: null, de_facto_control: null, status_note: null, esdi: 1,
    sectors: { refining: 1, electric_generation: 1 }, unsized_sectors: [], incident_count: 2,
    struck_facility_count: 1, live_disruption_count: 1, unresolved_count: 1, oldest_unresolved_days: 30,
    median_unresolved_age_days: 30, reconstitution_backlog_days: 10, past_modelled_horizon_count: 0,
    affected_sectors: ["refining"], installed_mw: 1000, tracked_substations: 1, tracked_transmission_lines: 1,
    population_millions: 1,
    regional_intensity: { composite: 2.5, sectors: { electric_generation: 2.5 }, covered_sectors: ["electric_generation"],
                          missing_sectors: [], unsized_sectors: [] },
    effects: { generation_margin: null, fuel_production: 0, logistics: 0, transmission_burden: 0,
               heating_season_exposure: null, repair_burden: 0, recurrence: 2 },
    zero_basis: "NO_RECORDED_IMPAIRMENT", zero_note: null,
    ...over,
  } as RegionSnapshot;
}

// "Nullsk" has recorded events and no index value at step 1 (and no measurable intensity);
// "Valued" has a real 0.4 throughout and a real, measured 0 at nothing.
const NUL = region("RU-NUL", "Nullsk", {
  regional_intensity: { composite: null, sectors: { electric_generation: null }, covered_sectors: [],
                        missing_sectors: ["electric_generation"], unsized_sectors: ["electric_generation"] },
});
const VAL = region("RU-VAL", "Valued");

const EVENT = { incident_id: "i-nul", asset_id: "a", asset_name: "Plant", date: "2026-08-20", cause: "uav_strike",
  confidence: "confirmed", sources: [], region_code: "RU-NUL" } as unknown as Incident;
const EVENT_V = { ...EVENT, incident_id: "i-val", region_code: "RU-VAL" } as unknown as Incident;

const bundle = {
  national: { dates: DATES, esdi: [1, 1, 1], sectors: { refining: [1, 1, 1], electric_generation: [1, 1, 1] } },
  regional: { regions: {
    "RU-NUL": { esdi: [0.7, null, 0.5], sectors: { refining: [3, null, 2], electric_generation: [1, 1, 1] } },
    "RU-VAL": { esdi: [0.4, 0.4, 0.4], sectors: { refining: [1, 1, 1], electric_generation: [1, 1, 1] } },
  } },
  regions: [{ code: "RU-NUL", name: "Nullsk" }, { code: "RU-VAL", name: "Valued" }],
  incidents: [EVENT, EVENT_V],
  taxonomy: { sectors: { refining: "Refining", electric_generation: "Electric generation" }, asset_classes: {} },
  snapshot: {
    as_of: DATES[2], regions: { "RU-NUL": NUL, "RU-VAL": VAL },
    sectors_covered: ["refining", "electric_generation"], heating_season: false,
    recovery_stats: { unresolved_count: 2, unresolved_with_recovery_report: 0 },
    denominators: { refining_mtpa: 100, electric_generation_mw: 1000 },
    assessed_degradation: { quantified_incident_count: 0, total_incident_count: 2, quantified_mtpa: 0 },
    recovery_events: [], live_disruptions: [], not_modelled: {},
  },
} as unknown as Bundle;

const byRegion = new Map([["RU-NUL", [EVENT]], ["RU-VAL", [EVENT_V]]]);

function props(selected: string | null, step: number): TabProps {
  return {
    bundle, step, selected, currentDate: DATES[step], incidentsByRegion: byRegion,
    visibleIncidents: [EVENT, EVENT_V], onSelect: () => {}, onTab: () => {},
  };
}

describe("reading a series step (AB-14)", () => {
  it("is null for a null step, a step past the end, NaN and no series; a measured 0 stays 0", () => {
    expect(indexAt([1, null, 2], 1)).toBeNull();
    expect(indexAt([1, 2], 5)).toBeNull();
    expect(indexAt([Number.NaN], 0)).toBeNull();
    expect(indexAt(undefined, 0)).toBeNull();
    expect(indexAt([0], 0)).toBe(0);
    expect(indexAt([2.16], 0)).toBe(2.16);
  });

  it("has no movement when either end has no value", () => {
    expect(regionMove([1, null], 0, 1)).toEqual({ value: null, before: 1, after: null });
    expect(regionMove([null, 1], 0, 1).value).toBeNull();
    expect(regionMove(undefined, 0, 1).value).toBeNull();
    expect(regionMove([2.16, 0.33], 0, 1).value).toBeCloseTo(-1.83, 10);   // unchanged with values
  });
});

describe("the theatre map (AB-14)", () => {
  const base = { metric: "esdi", step: 1, refStep: 1, deltaDays: 0, comparison: null, incidents: 4 };
  const series = [0.7, null, 0.5];

  it("paints no value for a null step on every index surface, and the count where it shows counts", () => {
    expect(regionSurfaceValue(series, base).value).toBeNull();
    expect(regionSurfaceValue(undefined, base).value).toBeNull();
    expect(regionSurfaceValue(series, { ...base, metric: "esdi_delta_30d", deltaDays: 30, step: 2, refStep: 1 }).value).toBeNull();
    expect(regionSurfaceValue(series, { ...base, comparison: { stepA: 0, stepB: 1, mode: "B" } }).value).toBeNull();
    expect(regionSurfaceValue(series, { ...base, comparison: { stepA: 0, stepB: 1, mode: "delta" } }).value).toBeNull();
    expect(regionSurfaceValue(series, { ...base, metric: "incidents" }).value).toBe(4);
  });

  it("keeps every value it has exactly as before", () => {
    expect(regionSurfaceValue(series, { ...base, step: 2 }).value).toBe(0.5);
    expect(regionSurfaceValue([0, 0, 0], { ...base, step: 2 }).value).toBe(0);
    const mv = regionSurfaceValue(series, { ...base, metric: "esdi_delta_30d", deltaDays: 30, step: 2, refStep: 0 });
    expect(mv).toEqual({ value: 0.5 - 0.7, before: 0.7, after: 0.5 });
    expect(regionSurfaceValue(series, { ...base, comparison: { stepA: 0, stepB: 1, mode: "A" } }).value).toBe(0.7);
  });

  // The fill expression is evaluated by MapLibre's own expression engine, as the map evaluates it.
  const fill = (state: Record<string, unknown>) => {
    const parsed = createExpression(choroplethFill(SEVERITY_STOPS), latest.paint_fill["fill-color"] as never);
    if (parsed.result !== "success") throw new Error(JSON.stringify(parsed.value));
    return (parsed.value.evaluate({ zoom: 4 }, { type: 2, properties: {} } as never, state as never) as Color).toString();
  };
  const colour = (hex: string) => Color.parse(hex)!.toString();

  it("draws a null value in the no-value fill, not the ramp's lowest colour", () => {
    expect(fill({ value: null })).toBe(colour(NO_VALUE_FILL));
    expect(fill({})).toBe(colour(NO_VALUE_FILL));
    expect(fill({ value: null })).not.toBe(colour(SEVERITY_STOPS[0][1]));
  });

  it("draws a measured 0 and every other value on the ramp, as before", () => {
    expect(fill({ value: 0 })).toBe(colour(SEVERITY_STOPS[0][1]));
    expect(fill({ value: 12 })).toBe(colour(SEVERITY_STOPS[SEVERITY_STOPS.length - 1][1]));
    expect(fill({ value: 3 })).toBe(colour(SEVERITY_STOPS[3][1]));
  });

  it("uses the world map's no-data grey, and no ramp colour", () => {
    expect(NO_VALUE_FILL).toBe(NO_DATA);
    expect(SEVERITY_STOPS.map(([, c]) => c)).not.toContain(NO_VALUE_FILL);
  });
});

describe("trajectories leave a gap, never a drop to 0 (AB-14)", () => {
  it("splits a series at its null steps", () => {
    expect(seriesRuns([1, null, 3, 4])).toEqual([[[0, 1]], [[2, 3], [3, 4]]]);
    expect(seriesRuns([null, null])).toEqual([]);
  });

  it("draws no point at 0 and no marker on an unvalued step", () => {
    const html = renderToStaticMarkup(<Sparkline values={[2, null, 2]} markIndex={1} width={100} height={20} />);
    // With 2 at both ends and 0 the floor, a 0 point on the line would sit at the bottom (y = 17.0).
    const lines = [...html.matchAll(/<polyline points="([^"]+)" fill="none"/g)].map((m) => m[1]);
    expect(lines.length).toBe(2);
    expect(lines.join(" ")).not.toContain(",17.0");
    expect(html).not.toContain("<circle");
    const full = renderToStaticMarkup(<Sparkline values={[2, 1, 2]} markIndex={1} width={100} height={20} />);
    expect(full).toContain("<circle");
  });

  it("the timeline prints a dash for the selected region's unvalued step, and its line has no 0", () => {
    const html = renderToStaticMarkup(
      <Timeline bundle={bundle} step={1} setStep={() => {}} selected="RU-NUL" visibleIncidents={[]} />);
    expect(text(html)).toContain("— index");
    expect(text(html)).not.toContain("0.0 index");
    expect(html).toContain(`title="${NO_INDEX_VALUE}"`);
    expect(html).not.toContain("NaN");
    // Two runs: two "M" moves in the path, never an "L" down to the baseline at y = 54.
    const d = html.match(/<path d="([^"]+)"/)![1];
    expect(d.match(/M/g)!.length).toBe(2);
    expect(d).not.toMatch(/,54(\s|$)/);
  });

  it("the timeline draws no line and prints a dash for a selected region with no series, not the monitored area's", () => {
    // "Orphan" is in the snapshot but has no regional series; the monitored-area index is 1.0.
    const orphan = {
      ...bundle,
      snapshot: { ...bundle.snapshot, regions: { ...bundle.snapshot.regions, "RU-ORP": region("RU-ORP", "Orphan") } },
    } as unknown as Bundle;
    const html = renderToStaticMarkup(
      <Timeline bundle={orphan} step={1} setStep={() => {}} selected="RU-ORP" visibleIncidents={[]} />);
    expect(text(html)).toContain("Orphan · — index");
    expect(text(html)).not.toContain("1.0 index");
    expect(html).toContain(`title="${NO_INDEX_VALUE}"`);
    expect(html.match(/<path d="([^"]*)"/)![1]).toBe("");
    // With no region selected, the monitored-area line and value are drawn exactly as before.
    const national = renderToStaticMarkup(
      <Timeline bundle={orphan} step={1} setStep={() => {}} selected={null} visibleIncidents={[]} />);
    expect(text(national)).toContain("Monitored area · 1.0 index");
    expect(national.match(/<path d="([^"]*)"/)![1].match(/M/g)!.length).toBe(1);
  });
});

describe("the dossier (AB-14)", () => {
  it("leaves an unvalued region out of Most affected regions, and names it", () => {
    const t = text(renderToStaticMarkup(<OverviewTab {...props(null, 1)} />));
    expect(t).toContain("Valued");
    expect(t).not.toMatch(/Nullsk · 1 event/);   // not listed as a row
    expect(t).toContain(`Not ranked, ${NO_INDEX_VALUE}: Nullsk.`);
  });

  it("prints the region headline as a dash with the reason, not 0.0", () => {
    const html = renderToStaticMarkup(<OverviewTab {...props("RU-NUL", 1)} />);
    const t = text(html);
    expect(t).toContain(`—: ${NO_INDEX_VALUE}, not zero.`);
    expect(t).not.toMatch(/(^|\s)0\.0(\s|$)/);
    expect(html).not.toContain("NaN");
    // No meter bar for a value that does not exist.
    expect(html).toContain('<div class="meter"></div>');
  });

  it("keeps a valued region's headline as before", () => {
    const t = text(renderToStaticMarkup(<OverviewTab {...props("RU-VAL", 1)} />));
    expect(t).toContain("0.4");
    expect(t).not.toContain(NO_INDEX_VALUE);
  });

  it("What changed prints a dash and no movement for the unvalued step", () => {
    const t = text(renderToStaticMarkup(<WhatChangedTab {...props("RU-NUL", 1)} />));
    expect(t).toMatch(/Nullsk — now —/);
    expect(t).toMatch(/Change over the window —/);
    expect(t).not.toMatch(/Nullsk — now 0\.0/);
  });

  it("the Effects tab shows no sector value at an earlier step, not 0.0 or the publication-date value", () => {
    const t = text(renderToStaticMarkup(<EffectsTab {...props("RU-NUL", 1)} />));
    expect(t).toContain("Refining — no sector value exists for this date, not zero");
    expect(t).not.toMatch(/Refining\s+1\.0/);   // the snapshot's 1 is the publication date's
    expect(t).not.toMatch(/Refining\s+0\.0/);
  });
});

describe("rankings (AB-14)", () => {
  const ctx = { bundle, step: 1, incidentsByRegion: byRegion, currentDate: DATES[1] };

  it("exposure: an unvalued region is not ranked, and is named apart", () => {
    const { rows, unranked } = rankRegions("exposure", ctx, true);
    expect(rows.map((x) => x.r.code)).toEqual(["RU-VAL"]);
    expect(unranked.map((r) => r.code)).toEqual(["RU-NUL"]);
    // Ascending too: no value is not the lowest.
    expect(rankRegions("exposure", ctx, false).rows.map((x) => x.r.code)).toEqual(["RU-VAL"]);
  });

  it("intensity: a null composite is left out of the ranking", () => {
    const { rows, unranked } = rankRegions("intensity", ctx, true);
    expect(rows.map((x) => [x.r.code, x.value])).toEqual([["RU-VAL", 2.5]]);
    expect(unranked.map((r) => r.code)).toEqual(["RU-NUL"]);
  });

  it("the Rankings tab gives the unvalued region no rank and no 0.0", () => {
    const html = renderToStaticMarkup(<RankingsTab {...props(null, 1)} />);
    const t = text(html);
    expect(html.match(/class="rank-idx"/g)!.length).toBe(1);
    expect(t).toContain(`Not ranked, ${NO_INDEX_VALUE}: Nullsk.`);
    expect(t).not.toContain("not measured");   // the old unranked-row value text
  });
});

describe("the comparison tray and the Comparison view (AB-14)", () => {
  it("the tray prints a dash, says why, and states no 90-day change", () => {
    const html = renderToStaticMarkup(
      <ComparisonTray bundle={bundle} step={1} codes={["RU-NUL", "RU-VAL"]} onRemove={() => {}} onClear={() => {}} onSelect={() => {}} />);
    const t = text(html);
    expect(t).toMatch(/Nullsk × — ESDI no index value exists for this date/);
    expect(t).toMatch(/Nullsk.*?90-day change —/);
    expect(t).not.toMatch(/Nullsk × 0\.0/);
    expect(t).toMatch(/Valued × 0\.4/);
  });

  it("the region levels print a dash and no movement, with the reason", () => {
    const t = text(renderToStaticMarkup(<RegionLevels series={[0.7, null, 0.5]} stepA={0} stepB={1} />));
    expect(t).toContain("A 0.7 B — Δ —");
    expect(t).toContain(`At B: ${NO_INDEX_VALUE}, so no comparison was made.`);
    const ok = text(renderToStaticMarkup(<RegionLevels series={[0.7, null, 0.5]} stepA={0} stepB={2} />));
    expect(ok).toContain("A 0.7 B 0.5 Δ −0.2");
    expect(ok).not.toContain(NO_INDEX_VALUE);
  });

  it("the monitored-area reading states no direction without both values", () => {
    expect(deltaWord(null)).toContain("No comparison was made");
    expect(deltaWord(0)).toBe("no change in modelled exposure");
  });
});

describe("the briefing export (AB-14)", () => {
  it("labels an unvalued region as having no value, never 0.00", () => {
    expect(regionLabel(NUL, null, true)).toBe(`Nullsk · ${NO_INDEX_VALUE}`);
    expect(regionLabel(VAL, 0.4, true)).toBe("Valued · 0.40");
  });

  it("prints a dash and no movement for a reconstruction date with no value", () => {
    const history = { dates: [DATES[0], DATES[2]], esdi: [4.34, null] } as unknown as HistorySeries;
    const point = (step: number) => ({ requested_date: DATES[step * 2], resolved_series_date: DATES[step * 2], step, exact: true });
    const c = buildBriefingContext({
      bundle, step: 2, currentDate: DATES[2], metricId: "esdi", selectedRegion: null, selectionLabel: null,
      pipelinesVisible: false, history, compare: { a: DATES[0], b: DATES[2], mode: "delta" },
      pointA: point(0), pointB: point(1), episode: null, now: DATES[2],
    } as Parameters<typeof buildBriefingContext>[0]);
    expect(c.comparison!.aValue).toBe("4.3");
    expect(c.comparison!.bValue).toBe("—");
    expect(c.comparison!.delta).toBe("—");
  });
});

describe("no regional index read coerces to 0 in the source (AB-14)", () => {
  it("has no `?? 0` or `|| 0` on a regional ESDI step or an intensity composite", () => {
    const src = (p: string) => readFileSync(fileURLToPath(new URL(p, import.meta.url)), "utf-8");
    for (const p of ["./App.tsx", "./briefing.ts", "./indexText.ts", "./palette.ts", "./components/tabs.tsx",
                     "./components/MapPanel.tsx", "./components/ComparisonTray.tsx",
                     "./components/Comparison.tsx", "./components/Timeline.tsx"]) {
      const s = src(p);
      expect(s, p).not.toMatch(/esdi(\?\.)?\[[^\]]+\]\s*(\?\?|\|\|)\s*0\b/);
      expect(s, p).not.toMatch(/composite\s*(\?\?|\|\|)\s*0\b/);
      expect(s, p).not.toMatch(/\["coalesce", \["feature-state", "value"\], 0\]/);
      // Nor does a region's missing series borrow the monitored area's: that is a value too.
      expect(s, p).not.toMatch(/regions\[[^\]]+\]\?\.(esdi|sectors)\s*(\?\?|\|\|)\s*(bundle\.)?national\b/);
    }
  });
});
