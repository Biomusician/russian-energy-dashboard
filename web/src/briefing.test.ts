/** Briefing/export tests (iteration 11 P8 §28).
 *
 *  The failure these guard against is an image that leaves the application and is then read
 *  wrongly, with nobody present to correct it. Every assertion here is about what the pixels
 *  say — the caveat matched to the metric, the dates that are actually shown, and the claims
 *  that must never appear.
 */

import { describe, expect, it } from "vitest";
import {
  COMPARISON_CHANGE_METRIC, CRIMEA_NOTE, DEFAULT_OPTIONS, EPISODE_FAMILY_CAVEAT, HISTORICAL_CAVEAT,
  METRIC_CAVEAT, PIPELINE_CAVEAT, TRANSMISSION_CAVEAT, briefingFilename, briefingSummaryLine,
  buildBriefingContext, caveatsFor, episodeSummary, exportPixelSize, mapComparisonFor,
  regionSelectionLabel, type MapComparison,
} from "./briefing";
import type { Bundle, HistorySeries, LifecycleEpisode, RegionSnapshot } from "./types";

function bundle(over: Record<string, unknown> = {}): Bundle {
  // `snapshot` is pulled out of the spread on purpose. A trailing `...over` used to re-add
  // over.snapshot AFTER the merged one, so `bundle({ snapshot: { x: 1 } })` silently produced a
  // bundle with no as_of, no sectors and no regions — a fixture that quietly tests nothing.
  const { snapshot: snapshotOver, ...rest } = over;
  return {
    national: { dates: ["2026-08-27", "2026-09-03"], esdi: [17.5, 16.98] },
    regional: { regions: { "RU-KDA": { esdi: [3.1, 2.9] } } },
    regions: [{ code: "RU-KDA", name: "Krasnodar Krai" }, { code: "UA-43", name: "Crimea" }],
    incidents: [],
    assets: [],
    buildChanges: null,
    ...rest,
    snapshot: {
      as_of: "2026-09-03",
      schema_version: 2,
      incident_total: 175,
      sectors_covered: ["refining", "electric_generation", "transmission", "oil_logistics"],
      regions: { "RU-KDA": { code: "RU-KDA", name: "Krasnodar Krai" } },
      ...(snapshotOver as object ?? {}),
    },
  } as unknown as Bundle;
}

const history = {
  dates: ["2025-08-30", "2026-09-03"],
  esdi: [4.34, 16.98],
} as unknown as HistorySeries;

function ctx(over: Record<string, unknown> = {}) {
  return buildBriefingContext({
    bundle: bundle(),
    step: 1,
    currentDate: "2026-09-03",
    metricId: "esdi",
    selectedRegion: null,
    selectionLabel: null,
    pipelinesVisible: false,
    history: null,
    compare: null,
    pointA: null,
    pointB: null,
    episode: null,
    now: "2026-09-03",
    ...over,
  } as Parameters<typeof buildBriefingContext>[0]);
}

describe("exported context", () => {
  it("states the data as-of date", () => {
    // §28.3. An image with no date is undatable once it leaves the app.
    expect(ctx().asOf).toBe("2026-09-03");
    expect(ctx().analyticalDate).toBeNull();
  });

  it("distinguishes an analytical date from the data as-of date", () => {
    // §28.4. Scrubbed into the past, the headline is a historical value and the image must not
    // present it as current.
    const c = ctx({ currentDate: "2026-08-27", step: 0 });
    expect(c.analyticalDate).toBe("2026-08-27");
    expect(c.asOf).toBe("2026-09-03");
    expect(briefingSummaryLine(c)).toContain("CURRENT-EVIDENCE RECONSTRUCTION FOR");
    expect(briefingSummaryLine(c)).toContain("data as of");
  });

  it("carries the export timestamp separately from both", () => {
    expect(ctx({ now: "2026-09-10" }).exportedAt).toBe("2026-09-10");
  });
});

describe("metric-specific caveats", () => {
  it("uses the ESDI caveat for the index", () => {
    // §28.6.
    expect(ctx().caveat).toContain("not measured capacity loss");
  });

  it("uses a change caveat for a delta surface, not the exposure one", () => {
    // §28.7. A change surface invites a different misreading and gets a different sentence.
    const c = ctx({ metricId: "esdi_delta_30d" });
    expect(c.caveat).toContain("Not necessarily observed physical damage or repair");
    expect(c.caveat).not.toContain("capacity AT disrupted sites");
  });

  it("adds the transmission proxy caveat where transmission is in the index", () => {
    // §28.8.
    expect(ctx().caveat).toContain("event-burden proxy, not percent of grid offline");
  });

  it("adds the pipeline geometry caveat only when networks are shown", () => {
    expect(ctx().caveat).not.toContain("generalised");
    expect(ctx({ pipelinesVisible: true }).caveat).toContain("generalised");
  });

  it("adds the reconstruction caveat for any historical view", () => {
    const c = ctx({ currentDate: "2026-08-27", step: 0 });
    expect(c.caveat).toContain("Not an archive of what was known");
  });

  it("never applies one generic disclaimer to every metric", () => {
    const a = ctx().caveat;
    const b = ctx({ metricId: "incidents" }).caveat;
    expect(a).not.toEqual(b);
  });

  it("composes only the caveats a view actually needs", () => {
    const only = caveatsFor({
      metricId: "esdi", transmissionVisible: false, pipelinesVisible: false, historical: false,
    });
    expect(only).toEqual([METRIC_CAVEAT.esdi]);
    const all = caveatsFor({
      metricId: "esdi", transmissionVisible: true, pipelinesVisible: true, historical: true,
    });
    expect(all).toEqual([METRIC_CAVEAT.esdi, TRANSMISSION_CAVEAT, PIPELINE_CAVEAT,
      HISTORICAL_CAVEAT]);
  });
});

describe("scope wording", () => {
  it("keeps the Crimea sovereignty note when Crimea is in scope", () => {
    // §28.9. Never dropped to produce a cleaner graphic.
    const c = ctx();
    expect(c.crimeaNote).toBe(CRIMEA_NOTE);
    expect(c.crimeaNote).toContain("internationally recognised as part of Ukraine");
    expect(c.crimeaNote).toContain("analytical choice");
  });

  it("omits it when Crimea is not in the displayed scope", () => {
    const b = bundle({ regions: [{ code: "RU-KDA", name: "Krasnodar Krai" }] });
    expect(ctx({ bundle: b }).crimeaNote).toBeNull();
  });

  it("always states the monitored area", () => {
    expect(ctx().scopeNote).toContain("Belarus, western Russia");
    expect(ctx().scopeNote).toContain("administrative region");
  });
});

describe("comparison export", () => {
  const compare = { a: "2025-08-30", b: "2026-09-03", mode: "delta" };
  const pointA = { requested_date: "2025-08-30", resolved_series_date: "2025-08-30", step: 0, exact: true };
  const pointB = { requested_date: "2026-09-03", resolved_series_date: "2026-09-03", step: 1, exact: true };

  it("carries both dates and the delta with its sign convention", () => {
    // §28.5.
    const c = ctx({ compare, pointA, pointB, history });
    expect(c.comparison).toBeTruthy();
    // One decimal, as the app's comparison view prints the same pair (iteration 24, UX-RT-06):
    // the movement is the difference of the printed levels, 17.0 − 4.3.
    expect(c.comparison!.aValue).toBe("4.3");
    expect(c.comparison!.bValue).toBe("17.0");
    expect(c.comparison!.delta).toBe("+12.7");
  });

  it("exposes a resolved series date when the requested day was not one", () => {
    const inexact = { ...pointA, requested_date: "2025-09-01", exact: false };
    const c = ctx({ compare: { ...compare, a: "2025-09-01" }, pointA: inexact, pointB, history });
    expect(c.comparison!.resolvedNote).toContain("resolved to");
    expect(c.comparison!.resolvedNote).toContain("2025-08-30");
  });

  it("says nothing about resolution when both dates were exact series points", () => {
    expect(ctx({ compare, pointA, pointB, history }).comparison!.resolvedNote).toBeNull();
  });

  // Iteration 16: a detached image must say which history it shows.
  it("labels a reconstruction as a current-evidence reconstruction", () => {
    const c = ctx({ compare, pointA, pointB, history });
    expect(c.comparison!.concept).toBe("reconstruction");
    expect(c.comparison!.heading).toBe("CURRENT-EVIDENCE RECONSTRUCTION FOR 2025-08-30 AND 2026-09-03");
  });

  const build = (sha: string, served: string, asOf: string, esdi: number) => ({
    sha, served_from: `${served}T11:00:00Z`, committed_at: null, lineage: "deployed" as const,
    as_of: asOf, build_time: null, esdi, incident_total: 184, schema_version: 2,
    methodology_fingerprint: null, inputs_fingerprint: null, outputs_fingerprint: null,
    snapshot_blob: null, event_ids_fingerprint: null, events_added: [], events_removed: [],
  });
  const published = {
    concept: "as_published" as const, label: "As published", what_this_answers: "",
    what_this_does_not_answer: "", source: "", before_earliest: "unavailable" as const,
    earliest_reliable_as_published_date: "2026-08-29",
    entries: [build("aaaaaaa1", "2026-08-29", "2026-08-29", 15.34), build("bbbbbbb2", "2026-10-10", "2026-10-10", 14.4)],
  };

  it("labels as-published values as published, with the builds that were served", () => {
    const c = ctx({ compare: { a: "2026-09-01", b: "2026-10-10", mode: "delta", history: "published" },
                    pointA, pointB, history, published });
    expect(c.comparison!.concept).toBe("published");
    expect(c.comparison!.heading).toBe("AS PUBLISHED ON 2026-09-01 AND 2026-10-10");
    expect(c.comparison!.aValue).toBe("15.3");
    expect(c.comparison!.bValue).toBe("14.4");
    expect(c.comparison!.delta).toBe("−0.9");
    expect(c.comparison!.resolvedNote).toContain("aaaaaaa");
    // Red team, iteration 16: the export used to call these figures "Reconstructed".
    expect(c.caveat).not.toContain("Reconstructed");
    expect(c.caveat).toContain("The map is today's build");
    expect(briefingFilename(c)).toMatch(/_as-published_/);
  });

  it("says unavailable, not a reconstructed value, before the first published build", () => {
    const c = ctx({ compare: { a: "2026-08-28", b: "2026-10-10", mode: "delta", history: "published" },
                    pointA, pointB, history, published });
    expect(c.comparison!.aValue).toBe("unavailable");
    expect(c.comparison!.delta).toBe("—");
    expect(c.comparison!.resolvedNote).toContain("unavailable, not reconstructed");
  });
});

describe("a two-date comparison sets the frame's surface, as it sets the map's (iteration 24)", () => {
  // 631c8ec made the map follow the comparison whatever the Choropleth choice (`mapSurface`). The
  // frame did not: an export of Date A with "Change in ESDI · 30 days" chosen printed the 30-day
  // change label and caveat with no value, dated to the scrubber, over a map of the level at Date A.
  const pointA = { requested_date: "2025-08-30", resolved_series_date: "2025-08-30", step: 0, exact: true };
  const pointB = { requested_date: "2026-09-03", resolved_series_date: "2026-09-03", step: 1, exact: true };
  const cmp = (mode: "A" | "B" | "delta", metricId: string, over: Record<string, unknown> = {}) => ctx({
    compare: { a: "2025-08-30", b: "2026-09-03", mode }, pointA, pointB, history, metricId, ...over,
  });

  for (const metricId of ["esdi", "esdi_delta_30d", "esdi_delta_90d", "incidents"]) {
    it(`Date A with "${metricId}" chosen: the level at Date A, dated Date A, with the exposure caveat`, () => {
      const c = cmp("A", metricId, { visibleIncidentCount: 41 });
      expect(c.metricId).toBe("esdi");
      expect(c.metricLabel).toBe("Disruption exposure · Date A");
      expect(c.surfaceKind).toBe("level");
      expect(c.metricValue).toBe("4.3");
      expect(c.analyticalDate).toBe("2025-08-30");
      expect(c.caveat.startsWith(METRIC_CAVEAT.esdi)).toBe(true);
      expect(c.caveat).toContain(TRANSMISSION_CAVEAT);
      expect(c.caveat).toContain(HISTORICAL_CAVEAT);
      expect(c.provenance.metric).toBe("esdi");
      expect(c.provenance.analytical_date).toBe("2025-08-30");
    });

    it(`B − A with "${metricId}" chosen: the change between the two dates, with the change caveat`, () => {
      const c = cmp("delta", metricId, { visibleIncidentCount: 41 });
      expect(c.metricId).toBe(COMPARISON_CHANGE_METRIC);
      expect(c.metricLabel).toBe("Change in modelled exposure · B − A (30 Aug 2025 → 3 Sep 2026)");
      expect(c.surfaceKind).toBe("change");
      // The comparison block's own movement, from the two printed levels.
      expect(c.metricValue).toBe("+12.7");
      expect(c.metricValue).toBe(c.comparison!.delta);
      expect(c.analyticalDate).toBeNull();
      expect(c.caveat.startsWith(METRIC_CAVEAT.esdi_delta_30d)).toBe(true);
      expect(c.caveat).not.toContain("capacity AT disrupted sites");
      expect(c.caveat).toContain(HISTORICAL_CAVEAT);
      expect(c.provenance.metric).toBe(COMPARISON_CHANGE_METRIC);
      expect(c.provenance.analytical_date).toBe("2025-08-30/2026-09-03");
    });
  }

  it("Date B at the live edge is the live level, stated as of the build", () => {
    const c = cmp("B", "esdi_delta_90d", { step: 0, currentDate: "2026-08-27" });
    expect(c.metricLabel).toBe("Disruption exposure · Date B");
    expect(c.metricValue).toBe("17.0");
    expect(c.analyticalDate).toBeNull();
    // Still a comparison of reconstructions.
    expect(c.caveat).toContain(HISTORICAL_CAVEAT);
  });

  it("the frame's value is the comparison cell's for the same date", () => {
    const c = cmp("A", "esdi");
    expect(c.metricValue).toBe(c.comparison!.aValue);
    // The scrubber is on the live date; the old frame printed its 17.0 over a map of Date A.
    expect(c.metricValue).not.toBe("17.0");
  });

  it("an as-published comparison leaves the map, and so the frame, on the Choropleth choice", () => {
    const c = cmp("A", "esdi_delta_30d", { compare: { a: "2025-08-30", b: "2026-09-03", mode: "A", history: "published" } });
    expect(c.metricId).toBe("esdi_delta_30d");
    expect(c.surfaceKind).toBe("change");
    expect(c.metricLabel).toBe("Change in modelled disruption exposure · 30 days");
    expect(mapComparisonFor({ mode: "A", history: "published" }, 0, 1)).toBeNull();
  });

  it("without a comparison the frame follows the Choropleth choice, as before", () => {
    expect(ctx({ metricId: "esdi_delta_30d" }).surfaceKind).toBe("change");
    expect(ctx({ metricId: "esdi_delta_30d" }).metricLabel).toBe("Change in modelled disruption exposure · 30 days");
    expect(ctx({ metricId: "incidents", visibleIncidentCount: 41 }).metricValue).toBe("41");
    expect(ctx({ metricId: "incidents" }).surfaceKind).toBe("events");
    expect(ctx().metricLabel).toBe("Energy System Disruption Exposure Index");
    expect(ctx().metricValue).toBe("17.0");
  });
});

describe("the selected region's label follows the map's surface (iteration 24)", () => {
  const region = { code: "RU-KDA", name: "Krasnodar Krai" } as unknown as RegionSnapshot;
  const series = [3.1, 2.9, 2.5];
  const at = (comparison: MapComparison | null) =>
    regionSelectionLabel(region, series, { step: 2, lastStep: 2, comparison });

  it("is the level at the scrubber's date without a comparison", () => {
    expect(at(null)).toBe("Krasnodar Krai · 2.50");
  });

  it("is the level at Date A or Date B, not at the scrubber's date", () => {
    expect(at({ stepA: 0, stepB: 1, mode: "A" })).toBe("Krasnodar Krai · 3.10");
    expect(at({ stepA: 0, stepB: 1, mode: "B" })).toBe("Krasnodar Krai · 2.90");
  });

  it("is the movement on B − A, printed as the map's hover prints it", () => {
    expect(at({ stepA: 0, stepB: 1, mode: "delta" })).toBe("Krasnodar Krai · B − A −0.2");
    const gap = regionSelectionLabel(region, [null, 2.9], { step: 1, lastStep: 1, comparison: { stepA: 0, stepB: 1, mode: "delta" } });
    // The map's hover prints a dash for this region; the label says why. "No movement" read as
    // "unchanged", a missing value taken for a stable index (AB-14).
    expect(gap).toBe("Krasnodar Krai · B − A — (no change is stated: no index value exists at Date A or Date B)");
    expect(gap).not.toMatch(/no movement|unchanged|±0|0\.0/);
  });
});

describe("the event circles' date travels with a comparison's frame (iteration 24)", () => {
  // The circles are counted to the timeline's date whatever a comparison does to the shading. A
  // frame of Date A is dated Date A, so a year of later events read as recorded by Date A.
  const pointA = { requested_date: "2025-08-30", resolved_series_date: "2025-08-30", step: 0, exact: true };
  const pointB = { requested_date: "2026-09-03", resolved_series_date: "2026-09-03", step: 1, exact: true };
  const cmp = (mode: "A" | "B" | "delta", over: Record<string, unknown> = {}) => ctx({
    compare: { a: "2025-08-30", b: "2026-09-03", mode }, pointA, pointB, history, ...over,
  });

  it("Date A with the timeline on the live date: the circles' date is stated", () => {
    const c = cmp("A");
    expect(c.analyticalDate).toBe("2025-08-30");
    expect(c.haloDate).toBe("2026-09-03");
    expect(c.haloNote).toBe("EVENT CIRCLES ARE ON THE TIMELINE'S DATE — they count every recorded "
      + "event to 3 Sep 2026, while the shading is Date A (30 Aug 2025).");
  });

  it("names the activity window when the circles count one", () => {
    expect(cmp("A", { activityWindow: "30d" }).haloNote)
      .toContain("the events recorded in the 30 days to 3 Sep 2026");
    expect(cmp("A", { activityWindow: "90d" }).haloNote)
      .toContain("the events recorded in the 90 days to 3 Sep 2026");
  });

  it("B − A always states it: the circles are not the events between the two dates", () => {
    const c = cmp("delta");
    expect(c.haloDate).toBe("2026-09-03");
    expect(c.haloNote).toContain("every recorded event to 3 Sep 2026");
    expect(c.haloNote).toContain("the shading is the change between Date A and Date B");
  });

  it("is silent where the shading and the circles share a date", () => {
    // Date B on the timeline's own date, no comparison, and an as-published comparison (the map
    // keeps the Choropleth choice, so the frame is dated to the timeline like the circles).
    expect(cmp("B").haloNote).toBeNull();
    expect(cmp("B").haloDate).toBeNull();
    expect(ctx().haloNote).toBeNull();
    expect(ctx({ currentDate: "2026-08-27", step: 0 }).haloNote).toBeNull();
    expect(cmp("A", { compare: { a: "2025-08-30", b: "2026-09-03", mode: "A", history: "published" } }).haloNote)
      .toBeNull();
  });

  it("states it for Date B when the timeline is elsewhere", () => {
    const c = cmp("B", { step: 0, currentDate: "2026-08-27" });
    expect(c.haloDate).toBe("2026-08-27");
    expect(c.haloNote).toContain("every recorded event to 27 Aug 2026, while the shading is Date B (3 Sep 2026)");
  });
});

describe("build ledger in exports", () => {
  const valid = {
    lineage: { valid: true, current_commit: "abc1234" },
    // diff_builds serves esdi_delta only beside both levels.
    esdi_before: 5.1,
    esdi_after: 4.93,
    esdi_delta: -0.17,
    previous_as_of: "2026-09-02",
    current_as_of: "2026-09-03",
  };

  it("includes the build delta with both dates when lineage is provable", () => {
    // §28.11. One decimal, from the two levels (UX-RT-06): 5.1 → 4.9.
    const c = ctx({ bundle: bundle({ buildChanges: valid }) });
    expect(c.buildDelta).toEqual({
      previousAsOf: "2026-09-02", currentAsOf: "2026-09-03", delta: "−0.2",
    });
  });

  it("never rounds a bare delta by a second rule when a level is missing", () => {
    // diff_builds never serves this shape; if it did, the export says no comparison was printed
    // rather than rounding −0.17 on its own (fix-round review: one rounding rule for movements).
    const c = ctx({ bundle: bundle({ buildChanges: { ...valid, esdi_before: null } }) });
    expect(c.buildDelta!.delta).toBe("—");
  });

  it("prints the build delta as the ribbon and What's New print the same pair (UX-RT-06)", () => {
    // 5.04 → 4.96: printed 5.0 → 5.0, so the movement is below the one published decimal and is
    // said in words; it used to export "−0.08" beside a headline published to one decimal.
    const c = ctx({ bundle: bundle({ buildChanges: { ...valid, esdi_before: 5.04, esdi_after: 4.96, esdi_delta: -0.08 } }) });
    expect(c.buildDelta!.delta).toBe("down <0.1");
    const c2 = ctx({ bundle: bundle({ buildChanges: { ...valid, esdi_before: 4.96, esdi_after: 4.94, esdi_delta: -0.02 } }) });
    expect(c2.buildDelta!.delta).toBe("−0.1");
  });

  it("omits it entirely when lineage is invalid", () => {
    // §28.10. "No prior build" is a fact about a git repository, not an analytical finding, and
    // must never leave the application looking like one.
    const invalid = { lineage: { valid: false }, esdi_delta: null,
      previous_as_of: null, current_as_of: "2026-09-03" };
    const c = ctx({ bundle: bundle({ buildChanges: invalid }) });
    expect(c.buildDelta).toBeNull();
  });

  it("omits it when there is no ledger at all", () => {
    expect(ctx().buildDelta).toBeNull();
  });
});

describe("filenames", () => {
  it("is deterministic and describes the view", () => {
    // §28.17.
    expect(briefingFilename(ctx())).toBe("energy-disruption-monitor_2026-09-03_esdi.png");
    expect(briefingFilename(ctx({ metricId: "esdi_delta_30d" })))
      .toBe("energy-disruption-monitor_2026-09-03_30d-change.png");
  });

  it("names both endpoints for a comparison", () => {
    const c = ctx({
      compare: { a: "2025-08-30", b: "2026-09-03", mode: "delta" },
      pointA: { requested_date: "2025-08-30", resolved_series_date: "2025-08-30", step: 0, exact: true },
      pointB: { requested_date: "2026-09-03", resolved_series_date: "2026-09-03", step: 1, exact: true },
      history,
    });
    expect(briefingFilename(c))
      .toBe("energy-disruption-monitor_reconstruction_2025-08-30_to_2026-09-03.png");
  });

  it("uses the analytical date when scrubbed into the past", () => {
    expect(briefingFilename(ctx({ currentDate: "2026-08-27", step: 0 })))
      .toContain("2026-08-27");
  });

  it("produces filesystem-safe names", () => {
    const name = briefingFilename(ctx());
    expect(name).toMatch(/^[a-z0-9._-]+$/);
  });
});

describe("provenance", () => {
  it("records build, dates and metric without relying on them being visible", () => {
    // §21: metadata is a bonus. The visible image already carries the same facts.
    const c = ctx({ bundle: bundle({ buildChanges: { lineage: { valid: true, current_commit: "deadbee" } } }) });
    expect(c.provenance.build_sha).toBe("deadbee");
    expect(c.provenance.data_as_of).toBe("2026-09-03");
    expect(c.provenance.metric).toBe("esdi");
    expect(c.sourceFooter).toContain("Public open sources only");
  });

  it("defaults produce a complete graphic", () => {
    expect(DEFAULT_OPTIONS.title).toBe(true);
    expect(DEFAULT_OPTIONS.scopeNote).toBe(true);
    expect(DEFAULT_OPTIONS.sourceFooter).toBe(true);
  });
});

describe("selection labelling", () => {
  it("marks a region-centroid asset as administrative placement", () => {
    // §28.12. The marker is not where the facility is, and an exported label must say so.
    const c = ctx({ selectionLabel: "Ryazan refinery — administrative-region placement, not facility location" });
    expect(c.selection).toContain("administrative-region placement");
    expect(c.selection).not.toMatch(/\d+\.\d+°/);
  });

  it("never carries coordinates", () => {
    const blob = JSON.stringify(ctx({ selectionLabel: "Some Facility · Krasnodar Krai" }));
    expect(blob).not.toMatch(/"lat"|"lon"|coordinates/);
  });
});

describe("export dimensions", () => {
  it("renders a named size at exactly those pixels", () => {
    // The defect this pins: a 1.25 device ratio turned a requested 1920x1080 into a 2400x1350
    // file. Sharper, but not the size someone building a slide asked for.
    expect(exportPixelSize("1920x1080", 1067, 562, 1.25))
      .toEqual({ width: 1920, height: 1080, pixelRatio: 1 });
    expect(exportPixelSize("2560x1440", 1067, 562, 2))
      .toEqual({ width: 2560, height: 1440, pixelRatio: 1 });
  });

  it("matches the reader's screen for a viewport export", () => {
    expect(exportPixelSize("viewport", 1289, 845, 1.25))
      .toEqual({ width: 1289, height: 845, pixelRatio: 1.25 });
  });

  it("clamps the device ratio so a 3x screen does not produce an enormous file", () => {
    expect(exportPixelSize("viewport", 1000, 800, 3).pixelRatio).toBe(2);
    expect(exportPixelSize("viewport", 1000, 800, 0).pixelRatio).toBe(1);
  });

  it("never distorts geography by changing only one axis", () => {
    const a = exportPixelSize("1920x1080", 1067, 562, 1);
    expect(a.width / a.height).toBeCloseTo(16 / 9, 5);
  });
});


describe("recovery episode exports", () => {
  function ep(over: Partial<LifecycleEpisode> = {}): LifecycleEpisode {
    return {
      episode_id: "ep-1",
      asset_id: "ru-ref-ryazan",
      asset_name: "Ryazan refinery",
      asset_class: "Refinery",
      incident_date: "2026-08-02",
      evidence_family: "service_restoration",
      undated_restoration_claim: false,
      duration_days: 14,
      duration_start: "2026-08-02",
      duration_end: "2026-08-16",
      ...over,
    } as unknown as LifecycleEpisode;
  }

  it("names the facility, the family and the observed span", () => {
    // The gap this closes: entering Briefing Mode from the recovery explorer produced a graphic
    // that said nothing about the episode on screen.
    const e = episodeSummary(ep());
    expect(e.facility).toBe("Ryazan refinery");
    expect(e.familyLabel).toBe("service restoration");
    expect(e.outcome).toContain("14 days");
    expect(e.outcome).toContain("2 Aug 2026");
  });

  it("never states a restoration date for an estimated horizon", () => {
    // A projected horizon rendered as a date is how a model becomes an observation in a slide.
    const e = episodeSummary(ep({ evidence_family: "estimate", duration_days: 45 }));
    expect(e.outcome).toBe("projected repair horizon, no observed restoration");
    expect(e.durationDays).toBeNull();
  });

  it("distinguishes an undated restoration claim from both restored and no evidence", () => {
    const e = episodeSummary(ep({
      undated_restoration_claim: true, duration_days: null, duration_end: null,
    }));
    expect(e.outcome).toContain("no date recorded");
    expect(e.outcome).toContain("drives no scoring change");
  });

  it("says so plainly when there is no recovery evidence", () => {
    const e = episodeSummary(ep({
      evidence_family: null, duration_days: null, duration_end: null,
    }));
    expect(e.familyLabel).toBe("no recovery evidence");
    expect(e.outcome).toBe("no recovery evidence");
  });

  it("adds the family caveat and the reconstruction caveat even at the live date", () => {
    // A trajectory is rebuilt from the current evidence set whatever date the map is on.
    const c = ctx({ episode: ep() });
    expect(c.caveat).toContain(EPISODE_FAMILY_CAVEAT);
    expect(c.caveat).toContain(HISTORICAL_CAVEAT);
    expect(c.analyticalDate).toBeNull();
  });

  it("names the episode in the filename", () => {
    expect(briefingFilename(ctx({ episode: ep() })))
      .toBe("energy-disruption-monitor_2026-08-02_recovery_ryazan-refinery.png");
  });

  it("lets an active comparison keep the filename, since that is what the map shows", () => {
    const c = ctx({
      episode: ep(),
      compare: { a: "2025-08-30", b: "2026-09-03", mode: "delta" },
      pointA: { requested_date: "2025-08-30", resolved_series_date: "2025-08-30", step: 0, exact: true },
      pointB: { requested_date: "2026-09-03", resolved_series_date: "2026-09-03", step: 1, exact: true },
      history,
    });
    expect(briefingFilename(c)).toBe("energy-disruption-monitor_reconstruction_2025-08-30_to_2026-09-03.png");
    // ...but the episode is still described in the frame.
    expect(c.episode!.facility).toBe("Ryazan refinery");
  });

  it("carries no coordinates", () => {
    const blob = JSON.stringify(ctx({ episode: ep() }));
    expect(blob).not.toMatch(/"lat"|"lon"|coordinates/);
  });
});

describe("the exported context knows how old the build is (P2)", () => {
  const CADENCE = {
    ageing_after_days: 2, stale_after_days: 3, badly_stale_after_days: 7,
    expected_cadence_days: 1,
  };

  it("warns when the export is taken from a build that stopped refreshing", () => {
    // The real failure: production served 2026-09-20 for eleven days and every PNG taken from it
    // looked exactly like one taken the morning of the build.
    const c = ctx({
      bundle: bundle({ snapshot: { publication_freshness: CADENCE } }),
      now: "2026-09-14",
    });
    expect(c.stalenessNote).toContain("NOT CURRENT");
    expect(c.stalenessNote).toContain("11 days");
  });

  it("stays silent on a current build, so a healthy export is not cluttered", () => {
    const c = ctx({ bundle: bundle({ snapshot: { publication_freshness: CADENCE } }) });
    expect(c.stalenessNote).toBeNull();
  });

  it("measures age against the export clock, not the build clock", () => {
    const b = bundle({ snapshot: { publication_freshness: CADENCE } });
    expect(ctx({ bundle: b, now: "2026-09-05" }).stalenessNote).toContain("2 days ago");
    expect(ctx({ bundle: b, now: "2026-09-08" }).stalenessNote).toContain("NOT CURRENT");
  });

  it("offers no verdict when the payload publishes no cadence", () => {
    // An N-1 payload has no thresholds. Inventing one in the frontend would be the component
    // hardcoding a number the payload is supposed to own.
    expect(ctx({ now: "2026-09-30" }).stalenessNote).toBeNull();
  });
});
