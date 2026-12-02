/** What the EXPORTED IMAGE says (iteration 11 P10).
 *
 *  These exist because of a defect that shipped through P8 and was caught only in the release
 *  gate: the exporter wrote the raw MapLibre canvas to a file, so the caveat, scope note, Crimea
 *  note and sources were on the reader's screen and NOT in the PNG. The suite at the time was
 *  green, because every briefing test asserted on the pure context builder — the object feeding
 *  the overlay — and nothing asserted on what reached the image.
 *
 *  So these tests drive the real compositor against a recording 2D context and assert on the
 *  text actually drawn. A future refactor that stops painting the caveat fails here.
 */

import { describe, expect, it } from "vitest";
import { CRIMEA_KEY, drawBriefingFrame, HALO_KEY } from "./briefingFrame";
import { DEFAULT_OPTIONS, buildBriefingContext, type BriefingContext, type BriefingOptions } from "./briefing";
import { ESDI_DELTA_STOPS, SEVERITY_STOPS } from "./palette";
import type { Bundle, HistorySeries } from "./types";

/** Records every string drawn, and enough geometry to tell a footer from a header. */
function recorder() {
  const texts: { text: string; x: number; y: number }[] = [];
  const rects: { x: number; y: number; w: number; h: number }[] = [];
  const ctx = {
    canvas: null as unknown,
    font: "",
    fillStyle: "",
    textAlign: "left",
    textBaseline: "alphabetic",
    drawImage: () => {},
    fillRect: (x: number, y: number, w: number, h: number) => rects.push({ x, y, w, h }),
    fillText: (text: string, x: number, y: number) => texts.push({ text, x, y }),
    // Proportional enough that wrapping actually happens at realistic widths.
    measureText: (t: string) => ({ width: t.length * 8 }),
    createLinearGradient: () => ({ addColorStop: () => {} }),
    lineWidth: 1,
    strokeStyle: "",
    beginPath: () => {},
    arc: () => {},
    fill: () => {},
    stroke: () => {},
    strokeRect: () => {},
    setLineDash: () => {},
  };
  return { ctx, texts, rects };
}

function fakeCanvas(width = 1920, height = 1080) {
  const r = recorder();
  const canvas = { width, height, getContext: () => r.ctx } as unknown as HTMLCanvasElement;
  return { canvas, ...r };
}

/** drawBriefingFrame creates its own output canvas via document.createElement.
 *
 *  The suite runs in the node environment, so there may be no document at all — the stub stands
 *  in for one rather than pulling in jsdom for a single factory call. */
function install(width = 1920, height = 1080) {
  const made = fakeCanvas(width, height);
  const g = globalThis as unknown as { document?: { createElement: (t: string) => unknown } };
  const had = g.document;
  g.document = {
    createElement: (tag: string) => (tag === "canvas" ? made.canvas : {}),
  };
  return { ...made, restore: () => { g.document = had; } };
}

const CTX: BriefingContext = {
  title: "Energy Disruption Monitor",
  metricId: "esdi",
  metricLabel: "Energy System Disruption Exposure Index",
  metricValue: "16.69",
  surfaceKind: "level",
  asOf: "2026-09-03",
  analyticalDate: null,
  exportedAt: "2026-09-03",
  caveat: "Modelled disruption exposure — capacity AT disrupted sites, not measured capacity "
    + "loss. Transmission disruption burden is an event-burden proxy, not percent of grid offline.",
  stalenessNote: null,
  filterNote: null,
  haloDate: null,
  haloNote: null,
  knownNote: "HOW MUCH IS KNOWN (whole record, at the publication date): oil-strike coverage 116 / 305 (38%).",
  scopeNote: "Monitored area: Belarus, western Russia and the Siberian Federal District, plus "
    + "occupied Crimea. Aggregated to administrative region.",
  crimeaNote: "Crimea is internationally recognised as part of Ukraine and is shown separately; "
    + "its inclusion in the Monitored-Area index is an analytical choice.",
  sourceFooter: "Public open sources only. Boundaries: Natural Earth.",
  comparison: null,
  episode: null,
  buildDelta: null,
  selection: null,
  provenance: {},
};

function draw(ctx: BriefingContext = CTX, options: BriefingOptions = DEFAULT_OPTIONS,
              w = 1920, h = 1080) {
  const h2 = install(w, h);
  try {
    drawBriefingFrame(h2.canvas, ctx, options);
    return { drawn: h2.texts.map((t) => t.text).join(" "), texts: h2.texts, rects: h2.rects, h, w };
  } finally {
    h2.restore();
  }
}

describe("the exported image carries its own context", () => {
  it("paints the caveat into the picture, not just the overlay", () => {
    // THE REGRESSION. A PNG with no caveat is a coloured map of Russia that a reader will take
    // for measured damage.
    expect(draw().drawn).toContain("not measured capacity loss");
  });

  it("paints the transmission proxy caveat when it applies", () => {
    expect(draw().drawn).toContain("event-burden proxy");
  });

  it("paints the scope note and the Crimea sovereignty note", () => {
    const d = draw().drawn;
    expect(d).toContain("Belarus, western Russia");
    expect(d).toContain("internationally recognised as part of Ukraine");
  });

  it("paints the metric, its value and the as-of date", () => {
    const d = draw().drawn;
    expect(d).toContain("Energy System Disruption Exposure Index");
    expect(d).toContain("16.69");
    expect(d).toContain("3 Sep 2026");
  });

  it("paints the source footer", () => {
    expect(draw().drawn).toContain("Public open sources only");
  });

  it("distinguishes an analytical date from the data as-of date in the image", () => {
    const d = draw({ ...CTX, analyticalDate: "2026-08-27" }).drawn;
    expect(d).toContain("CURRENT-EVIDENCE RECONSTRUCTION FOR");
    expect(d).toContain("data as of");
  });

  it("keeps the caveat in the lower half, where a caption belongs", () => {
    const { texts, h } = draw();
    const caveat = texts.find((t) => t.text.includes("not measured capacity loss"));
    expect(caveat).toBeTruthy();
    expect(caveat!.y).toBeGreaterThan(h * 0.5);
  });
});

describe("optional annotation actually changes the image", () => {
  it("drops the scope and Crimea notes when the reader turns them off", () => {
    // The Include toggles previously affected only the on-screen overlay: the PNG ignored them.
    const off = draw(CTX, { ...DEFAULT_OPTIONS, scopeNote: false }).drawn;
    expect(off).not.toContain("Belarus, western Russia");
    expect(off).not.toContain("internationally recognised as part of Ukraine");
  });

  it("drops the source footer when turned off", () => {
    expect(draw(CTX, { ...DEFAULT_OPTIONS, sourceFooter: false }).drawn)
      .not.toContain("Public open sources only");
  });

  it("never drops the caveat, whatever is switched off", () => {
    const none: BriefingOptions = {
      title: false, selectionLabel: false, scopeNote: false, legend: false,
      sourceFooter: false, comparisonSummary: false,
    };
    expect(draw(CTX, none).drawn).toContain("not measured capacity loss");
  });
});

describe("a stale build warns inside the exported image (P2)", () => {
  const STALE = {
    ...CTX,
    stalenessNote: "NOT CURRENT — this dashboard has not rebuilt in 11 days, which indicates its "
      + "refresh has failed rather than merely slipped.",
  };

  it("paints the warning into the picture", () => {
    // An image outlives the page it was taken from. A frozen choropleth with a confident number
    // and no date context is the worst artifact this project can emit.
    const d = draw(STALE).drawn;
    expect(d).toContain("NOT CURRENT");
    expect(d).toContain("has not rebuilt in 11 days");
  });

  it("keeps it even when every Include toggle is off", () => {
    const none: BriefingOptions = {
      title: false, selectionLabel: false, scopeNote: false, legend: false,
      sourceFooter: false, comparisonSummary: false,
    };
    expect(draw(STALE, none).drawn).toContain("NOT CURRENT");
  });

  it("puts it above the caveat, so it is read first", () => {
    const { texts } = draw(STALE);
    const warn = texts.findIndex((t) => t.text.includes("NOT CURRENT"));
    const caveat = texts.findIndex((t) => t.text.includes("not measured capacity loss"));
    expect(warn).toBeGreaterThanOrEqual(0);
    expect(warn).toBeLessThan(caveat);
  });

  it("says nothing at all when the build is current", () => {
    expect(draw().drawn).not.toContain("NOT CURRENT");
  });
});

describe("comparison and episode framing reach the image", () => {
  it("paints both dates, both values and the delta", () => {
    const d = draw({
      ...CTX,
      comparison: {
        aRequested: "2025-08-30", aResolved: "2025-08-30",
        bRequested: "2026-09-03", bResolved: "2026-09-03",
        aValue: "4.34", bValue: "16.69", delta: "+12.35",
        resolvedNote: null, mode: "delta",
      },
    }).drawn;
    expect(d).toContain("4.34");
    expect(d).toContain("16.69");
    expect(d).toContain("+12.35");
    expect(d).toContain("30 Aug 2025");
  });

  it("paints the recovery episode's family and outcome, not just its name", () => {
    const d = draw({
      ...CTX,
      episode: {
        facility: "Orsk refinery", assetClass: "refinery", disruptionDate: "2026-08-11",
        family: "estimate", familyLabel: "estimate",
        outcome: "projected repair horizon, no observed restoration", durationDays: null,
      },
    }).drawn;
    expect(d).toContain("Orsk refinery");
    expect(d).toContain("estimate");
    expect(d).toContain("projected repair horizon");
  });

  it("paints a build delta only when one is present", () => {
    expect(draw().drawn).not.toContain("Since last build");
    const d = draw({
      ...CTX,
      buildDelta: { previousAsOf: "2026-09-02", currentAsOf: "2026-09-03", delta: "−0.17" },
    }).drawn;
    expect(d).toContain("Since last build");
  });
});

describe("an image says when it is showing only part of the picture", () => {
  const FILTERED = {
    ...CTX,
    filterNote: "FILTERED VIEW — showing 1 of 12 asset classes; 2 of 7 causes. This is a subset, "
      + "not the whole corpus.",
  };

  it("paints the filter note into the picture", () => {
    expect(draw(FILTERED).drawn).toContain("FILTERED VIEW");
    expect(draw(FILTERED).drawn).toContain("1 of 12 asset classes");
  });

  it("keeps it even when every Include toggle is off", () => {
    const none: BriefingOptions = {
      title: false, selectionLabel: false, scopeNote: false, legend: false,
      sourceFooter: false, comparisonSummary: false,
    };
    expect(draw(FILTERED, none).drawn).toContain("FILTERED VIEW");
  });

  it("says nothing when the view is unfiltered", () => {
    expect(draw().drawn).not.toContain("FILTERED VIEW");
  });
});

describe("turning the title off does not make the image undatable", () => {
  it("still carries the metric and the as-of date", () => {
    // Switching the title off used to remove the metric, the value AND every date, leaving a
    // coloured map of Russia that could be from any day of the war.
    const d = draw(CTX, { ...DEFAULT_OPTIONS, title: false }).drawn;
    expect(d).toContain("Energy System Disruption Exposure Index");
    expect(d).toContain("3 Sep 2026");
  });

  it("still distinguishes an analytical date from the data as-of date", () => {
    const d = draw({ ...CTX, analyticalDate: "2026-08-27" },
                   { ...DEFAULT_OPTIONS, title: false }).drawn;
    expect(d).toContain("CURRENT-EVIDENCE RECONSTRUCTION FOR");
    expect(d).toContain("data as of");
  });
});

describe("the legend checkbox actually draws a legend", () => {
  it("draws a colour key and labels its ends when switched on", () => {
    // The Include toggle for this shipped in P8 and was never read by anything: `options.legend`
    // appeared in no expression in the compositor, so the exported image had no key at all.
    const on = draw(CTX, { ...DEFAULT_OPTIONS, legend: true });
    expect(on.drawn).toContain("low");
    expect(on.drawn).toContain("high");
    expect(on.drawn).toContain("ENERGY SYSTEM DISRUPTION EXPOSURE INDEX");
  });

  it("carries the live legend's halo and Crimea keys, so red circles never read as damage", () => {
    // Iteration-21 production export QA: the image had the colour ramp only.
    const on = draw(CTX, { ...DEFAULT_OPTIONS, legend: true }).drawn;
    expect(on).toContain(HALO_KEY);
    expect(HALO_KEY).toContain("activity, not current damage");
    expect(on).toContain(CRIMEA_KEY);
    const noCrimea = draw({ ...CTX, crimeaNote: null }, { ...DEFAULT_OPTIONS, legend: true }).drawn;
    expect(noCrimea).toContain(HALO_KEY);
    expect(noCrimea).not.toContain(CRIMEA_KEY);
  });

  it("keys a change surface on the diverging ramp the map paints, not the exposure ramp", () => {
    // Iteration 24, next to AB-14: the exported legend drew the exposure ramp and "low … high"
    // under every label, so a B − A or 30-day change image keyed its blues and reds wrongly.
    const fills: string[] = [];
    const h2 = install();
    const rec = h2.canvas.getContext("2d") as unknown as { fillRect: (...a: number[]) => void; fillStyle: string };
    const fr = rec.fillRect;
    rec.fillRect = (...a: number[]) => { fills.push(String(rec.fillStyle)); fr(...a); };
    try {
      drawBriefingFrame(h2.canvas, { ...CTX, surfaceKind: "change", metricLabel: "Change in modelled exposure · B − A" },
                        { ...DEFAULT_OPTIONS, legend: true });
    } finally {
      h2.restore();
    }
    const drawn = h2.texts.map((t) => t.text).join(" ");
    expect(drawn).toContain("index fell");
    expect(drawn).toContain("index rose");
    expect(drawn).not.toMatch(/\blow\b|\bhigh\b/);
    for (const [, colour] of ESDI_DELTA_STOPS) expect(fills).toContain(colour);
    expect(fills).not.toContain(SEVERITY_STOPS[SEVERITY_STOPS.length - 2][1]);
    // A level surface keeps the exposure ramp.
    const level = draw(CTX, { ...DEFAULT_OPTIONS, legend: true }).drawn;
    expect(level).toContain("low");
    expect(level).not.toContain("index rose");
  });

  it("draws nothing when switched off", () => {
    const off = draw(CTX, { ...DEFAULT_OPTIONS, legend: false }).drawn;
    expect(off).not.toContain("low");
    expect(off).not.toContain("high");
  });
});

describe("a two-date comparison's image describes the surface the map draws (iteration 24)", () => {
  // The map follows the comparison whatever the Choropleth choice (`mapSurface`); the frame used
  // to follow the Choropleth choice and the scrubber. With "Change in ESDI · 30 days" chosen and
  // Date A shown, the PNG printed the 30-day change label and caveat, no value and today's date
  // over a map of the level at Date A.
  const bundle = {
    national: { dates: ["2025-11-29", "2026-11-24", "2026-12-01"], esdi: [10.8, 5.0, 4.9] },
    regional: { regions: {} },
    regions: [{ code: "RU-KDA", name: "Krasnodar Krai" }],
    buildChanges: null,
    snapshot: { as_of: "2026-12-01", schema_version: 2, sectors_covered: ["refining", "transmission"], regions: {} },
  } as unknown as Bundle;
  const history = { dates: bundle.national.dates, esdi: bundle.national.esdi } as unknown as HistorySeries;
  const point = (step: number) => ({
    requested_date: bundle.national.dates[step], resolved_series_date: bundle.national.dates[step], step, exact: true,
  });
  const image = (metricId: string, mode: "A" | "B" | "delta") => {
    const ctx = buildBriefingContext({
      bundle, step: 2, currentDate: "2026-12-01", metricId, selectedRegion: null, selectionLabel: null,
      pipelinesVisible: false, history, compare: { a: "2025-11-29", b: "2026-12-01", mode },
      pointA: point(0), pointB: point(2), episode: null, now: "2026-12-01",
    });
    return draw(ctx, { ...DEFAULT_OPTIONS, legend: true });
  };

  it("Date A with a change metric chosen: the level at Date A, its date and the exposure caveat", () => {
    const d = image("esdi_delta_30d", "A").drawn;
    expect(d).toContain("Disruption exposure · Date A");
    expect(d).toContain("DISRUPTION EXPOSURE · DATE A");
    expect(d).toContain("CURRENT-EVIDENCE RECONSTRUCTION FOR 2025-11-29");
    expect(d).toContain("10.8");
    expect(d).toContain("capacity AT disrupted sites");
    expect(d).not.toContain("30 days");
    expect(d).not.toContain("Not necessarily observed physical damage or repair");
  });

  it("Date A with recorded events chosen: no event count over an exposure map", () => {
    const { drawn, texts } = image("incidents", "A");
    expect(drawn).toContain("Disruption exposure · Date A");
    expect(drawn).toContain("10.8");
    expect(texts.map((t) => t.text)).not.toContain("Recorded events");
    expect(drawn).not.toContain("Count of recorded events");
  });

  it("B − A with the index chosen: the change, its span and the change caveat and ramp", () => {
    const d = image("esdi", "delta").drawn;
    expect(d).toContain("Change in modelled exposure · B − A (29 Nov 2025 → 1 Dec 2026)");
    expect(d).toContain("−5.9");
    expect(d).toContain("Not necessarily observed physical damage or repair");
    expect(d).not.toContain("capacity AT disrupted sites");
    expect(d).toContain("index rose");
  });

  it("dates the event circles where the frame's own date is not theirs", () => {
    // The circles are counted to the timeline's date (1 Dec 2026); the frame is dated Date A. The
    // image read "reconstruction for 2025-11-29" over circles holding a year of later events.
    const a = image("esdi", "A");
    expect(a.drawn).toContain("CURRENT-EVIDENCE RECONSTRUCTION FOR 2025-11-29");
    expect(a.drawn).toContain("EVENT CIRCLES ARE ON THE TIMELINE'S DATE");
    expect(a.drawn).toContain("1 Dec 2026");
    expect(a.drawn).toContain(`${HALO_KEY} · to 1 Dec 2026`);
    // In the footer, with the caveat, where no Include toggle removes it.
    const note = a.texts.find((t) => t.text.startsWith("EVENT CIRCLES"))!;
    expect(note.y).toBeGreaterThan(a.h / 2);
    const bare = draw(buildBriefingContext({
      bundle, step: 2, currentDate: "2026-12-01", metricId: "esdi", selectedRegion: null, selectionLabel: null,
      pipelinesVisible: false, history, compare: { a: "2025-11-29", b: "2026-12-01", mode: "A" },
      pointA: point(0), pointB: point(2), episode: null, now: "2026-12-01",
    }), { title: false, selectionLabel: false, scopeNote: false, legend: false, sourceFooter: false, comparisonSummary: false });
    expect(bare.drawn).toContain("EVENT CIRCLES ARE ON THE TIMELINE'S DATE");

    expect(image("esdi", "delta").drawn).toContain("EVENT CIRCLES ARE ON THE TIMELINE'S DATE");
    // Date B is the timeline's date here: the frame's date is the circles' date, so no note.
    const b = image("esdi", "B").drawn;
    expect(b).not.toContain("EVENT CIRCLES");
    expect(b).not.toContain(`${HALO_KEY} · to`);
    expect(b).toContain(HALO_KEY);
  });
});

describe("the frame scales with the image", () => {
  it("keeps the caveat inside a 2560-wide export", () => {
    const { texts, h } = draw(CTX, DEFAULT_OPTIONS, 2560, 1440);
    const caveat = texts.find((t) => t.text.includes("not measured capacity loss"));
    expect(caveat).toBeTruthy();
    expect(caveat!.y).toBeLessThan(h);
    expect(caveat!.y).toBeGreaterThan(h * 0.5);
  });

  it("draws a backing band so text stays readable over any choropleth colour", () => {
    expect(draw().rects.length).toBeGreaterThan(0);
  });
});
