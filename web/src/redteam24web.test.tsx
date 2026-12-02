/** Iteration 24 red team, second round, web findings (AN-04, AN-05, AN-06, AN-09, AN-10, RE-06,
 *  RE-12, ML-08).
 *
 *  Each block renders the surface the finding was about, from the served data or a small invented
 *  bundle, and asserts on what a reader sees. Every one of them failed on the code before the fix.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it } from "vitest";
import { DEFAULT_OPTIONS, SOURCE_FOOTER, buildBriefingContext, knownNote, type BriefingOptions } from "./briefing";
import { drawBriefingFrame } from "./briefingFrame";
import Briefing from "./components/Briefing";
import Ribbon from "./components/Ribbon";
import { CostsTab, ReconstitutionTab, SourcesTab, type TabProps } from "./components/tabs";
import { THEATRE_KNOWN, cardFor } from "./global/homeSelection";
import { HelpDocument } from "./global/help/HelpPage";
import type { HelpData } from "./global/help/HelpDerived";
import { HELP_SECTIONS, type HelpBlock } from "./global/help/content";
import { GLOSSARY_DETAIL } from "./global/help/glossaryDetail";
import type { Manifest } from "./global/manifest";
import { ImpactCard } from "./global/impacts/ImpactCard";
import { forgetVocabularies, registerMethod, registerVocabularies } from "./global/impacts/vocab";
import type { ConfidenceMethod, ImpactRecord, ImpactsPayload } from "./global/impacts/types";
import { NO_REPORT_LABEL, NO_REPORT_SOME_MAY } from "./statusDelay";
import type { Bundle, LiveDisruption } from "./types";

const DATA = new URL("../public/data/", import.meta.url);
const read = (name: string, base = DATA) => JSON.parse(readFileSync(fileURLToPath(new URL(name, base)), "utf-8"));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'")
  .replace(/&quot;/g, "\"").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\s+/g, " ").trim();

/** The served theatre, as App loads it (the parts these surfaces read). */
function servedBundle(): Bundle {
  return {
    national: read("index_national.json"),
    regional: read("index_regional.json"),
    snapshot: read("snapshot.json"),
    taxonomy: read("taxonomy.json"),
    regions: [],
    incidents: [],
    assets: [],
    buildChanges: read("build_changes.json"),
  } as unknown as Bundle;
}

// ---------------------------------------------------------------- AN-04: the honesty ratios travel

const COVERAGE = {
  reported_total_strikes: 305, enumerated_in_this_dataset: 116, coverage_ratio: 0.38,
  total_events_all_sectors: 184, numerator_window_end: "2026-06-30", enumerated_after_window: 37,
  by_period: [], source_url: "", note: "",
};

function smallBundle(snapshot: Record<string, unknown> = {}): Bundle {
  return {
    national: { dates: ["2026-11-24", "2026-12-01"], esdi: [5.0, 4.91], sectors: {} },
    regional: { regions: {} },
    regions: [{ code: "UA-CR", name: "Crimea" }],
    incidents: [],
    assets: [],
    buildChanges: null,
    snapshot: {
      as_of: "2026-12-01", schema_version: 2, sectors_covered: ["refining"], regions: {},
      incident_total: 184, incidents_with_quantified_capacity: 0, coverage: COVERAGE, ...snapshot,
    },
  } as unknown as Bundle;
}

function briefing(b: Bundle) {
  return buildBriefingContext({
    bundle: b, step: 1, currentDate: "2026-12-01", metricId: "esdi", selectedRegion: null,
    selectionLabel: null, pipelinesVisible: false, history: null, compare: null, pointA: null,
    pointB: null, episode: null, now: "2026-12-01",
  });
}

/** A recording 2D context, as briefingFrame.test.ts uses: every string drawn, with its position. */
function drawn(options: BriefingOptions, b = smallBundle()) {
  const texts: { text: string; y: number }[] = [];
  const c = {
    font: "", fillStyle: "", textAlign: "left", textBaseline: "alphabetic", lineWidth: 1, strokeStyle: "",
    drawImage: () => {}, fillRect: () => {}, fillText: (t: string, _x: number, y: number) => texts.push({ text: t, y }),
    measureText: (t: string) => ({ width: t.length * 8 }), createLinearGradient: () => ({ addColorStop: () => {} }),
    beginPath: () => {}, arc: () => {}, fill: () => {}, stroke: () => {}, strokeRect: () => {}, setLineDash: () => {},
  };
  const canvas = { width: 1920, height: 1080, getContext: () => c } as unknown as HTMLCanvasElement;
  const g = globalThis as unknown as { document?: unknown };
  const had = g.document;
  g.document = { createElement: () => canvas };
  try {
    drawBriefingFrame(canvas, briefing(b), options);
  } finally {
    g.document = had;
  }
  return texts;
}

const NONE: BriefingOptions = {
  title: false, selectionLabel: false, scopeNote: false, legend: false, sourceFooter: false, comparisonSummary: false,
};

describe("the briefing frame carries both honesty ratios beside the value (AN-04)", () => {
  it("states oil-strike coverage with its window, the after-window count and capacity quantified, from the payload", () => {
    const n = knownNote(smallBundle().snapshot);
    expect(n).toContain("116 / 305 (38%)");
    expect(n).toContain("to 30 Jun 2026, the benchmark's end");
    expect(n).toContain("37 more recorded after it are outside the ratio");
    expect(n).toContain("other sectors have no benchmark");
    expect(n).toContain("Capacity quantified: 0 of 184 events");
    expect(briefing(smallBundle()).knownNote).toBe(n);
  });

  it("says what is missing rather than inventing a figure", () => {
    const n = knownNote(smallBundle({ coverage: null, incidents_with_quantified_capacity: undefined }).snapshot);
    expect(n).toContain("oil-strike coverage: benchmark unavailable");
    expect(n).toContain("Capacity quantified: not stated in this build");
    expect(n).not.toMatch(/\d/);
  });

  it("is drawn into the exported image beside the value, and every Include switch off still draws it", () => {
    const joined = (t: { text: string }[]) => t.map((x) => x.text).join(" ");
    const on = drawn(DEFAULT_OPTIONS);
    expect(joined(on)).toContain("116 / 305 (38%)");
    expect(joined(on)).toContain("0 of 184 events");
    // In the header, above the map and the footer: the value is at the top of the frame.
    const value = on.find((t) => t.text === "4.9")!;
    const known = on.find((t) => t.text.includes("116 / 305"))!;
    expect(known.y).toBeGreaterThan(value.y);
    expect(known.y).toBeLessThan(1080 / 3);
    const off = drawn(NONE);
    expect(joined(off)).toContain("116 / 305 (38%)");
    expect(joined(off)).toContain("0 of 184 events");
  });

  it("is on the live briefing frame, with the title on or off", () => {
    const ctx = briefing(smallBundle());
    for (const options of [DEFAULT_OPTIONS, NONE]) {
      const t = text(renderToStaticMarkup(
        <Briefing ctx={ctx} options={options} onOptions={() => {}} onExit={() => {}} onExport={() => {}}
                  busy={false} error={null} lastResult={null} />));
      expect(t).toContain("116 / 305 (38%)");
      expect(t).toContain("0 of 184 events");
    }
  });

  it("the home's theatre card says where the two ratios are, with no number typed", () => {
    const m = read("global/manifest.json") as Manifest;
    const card = cardFor("ru", null, m)!;
    expect(card.lines).toContain(THEATRE_KNOWN);
    expect(THEATRE_KNOWN).toMatch(/oil-strike coverage/i);
    expect(THEATRE_KNOWN).toMatch(/capacity quantified/i);
    expect(THEATRE_KNOWN).not.toMatch(/\d/);
  });
});

// ---------------------------------------------------------------- AN-10: the footer names both event sources

describe("the briefing footer names where the events come from (AN-10)", () => {
  it("credits the parsed strike table and the curated records", () => {
    expect(SOURCE_FOOTER).toContain("Events: a parsed public strike table (Wikipedia, CC BY-SA 4.0) and curated records citing news and official sources.");
    expect(SOURCE_FOOTER).not.toContain("Events: Wikipedia (CC BY-SA 4.0).");
  });
});

// ---------------------------------------------------------------- AN-05: the Sources tab tiles

function sourcesProps(b: Bundle, selected: string | null): TabProps {
  return {
    bundle: b, step: 1, selected, currentDate: "2026-12-01", incidentsByRegion: new Map(),
    visibleIncidents: [], onSelect: () => {}, onTab: () => {},
  };
}

function sourcesBundle(): Bundle {
  const b = smallBundle({
    coverage_detail: { by_year: {}, by_district: {}, evidence_matrix: {}, note: "" },
    regions: { "RU-VGG": { code: "RU-VGG", name: "Volgograd Oblast" } },
  });
  return { ...b, taxonomy: { sectors: {}, asset_classes: {} } } as unknown as Bundle;
}

describe("the Sources tab says its coverage tiles are oil-sector strikes to the benchmark's end (AN-05)", () => {
  it("names the oil sector, the window, the after-window count and the sectors with no benchmark", () => {
    const t = text(renderToStaticMarkup(<SourcesTab {...sourcesProps(sourcesBundle(), null)} />));
    expect(t).toContain("Oil-sector strikes enumerated (to 30 Jun 2026)");
    expect(t).toContain("Reported oil-strike benchmark");
    expect(t).toContain("Oil-strike coverage");
    expect(t).toContain("37 more oil-sector strikes recorded after 30 Jun 2026");
    expect(t).toContain("Other sectors have no benchmark");
    expect(t).toContain("184 events in all");
    expect(t).not.toContain("Events enumerated");
    expect(t).not.toContain("Reported strike total");
  });

  it("says the tiles are whole-area when a region is selected, while the in-view blocks follow it", () => {
    const t = text(renderToStaticMarkup(<SourcesTab {...sourcesProps(sourcesBundle(), "RU-VGG")} />));
    expect(t).toContain("whole monitored area, not filtered to Volgograd Oblast");
    expect(t).toContain("Citations (in view)");
    const none = text(renderToStaticMarkup(<SourcesTab {...sourcesProps(sourcesBundle(), null)} />));
    expect(none).not.toContain("not filtered to");
  });

  // Fix round: the note hand-wrote "the same universe" and dropped the served definition's own
  // qualifier, that the benchmark's source does not say whether it counts Crimea.
  it("quotes the served numerator definition, qualifiers included, and never claims the same universe", () => {
    const served = servedBundle();
    const def = served.snapshot.coverage!.numerator_definition!;
    expect(def).toMatch(/does not say whether it counts Crimea/);
    const b = sourcesBundle();
    const withDef = { ...b, snapshot: { ...b.snapshot, coverage: { ...COVERAGE, numerator_definition: def } } } as unknown as Bundle;
    const t = text(renderToStaticMarkup(<SourcesTab {...sourcesProps(withDef, null)} />));
    expect(t).toContain(def);
    expect(t).not.toMatch(/same universe/i);
    // Unserved: says so, and still claims no match.
    const without = text(renderToStaticMarkup(<SourcesTab {...sourcesProps(sourcesBundle(), null)} />));
    expect(without).toContain("this build does not state how closely the two count the same strikes");
    expect(without).not.toMatch(/same universe/i);
  });
});

// ---------------------------------------------------------------- AN-06: Help quotes the current label

function servedHelp(): HelpData {
  return {
    facts: { value: read("global/help_facts.json"), failed: false },
    manifest: { value: read("global/manifest.json"), failed: false },
    method: { value: read("global/evidence_confidence.json"), failed: false },
    whatsNew: { value: read("global/whats_new.json"), failed: false },
  };
}

function helpProse(): string[] {
  const out: string[] = [];
  const walk = (blocks: HelpBlock[]) => {
    for (const b of blocks) {
      if (b.kind === "p") out.push(b.text);
      else if (b.kind === "list") out.push(...b.items);
      else if (b.kind === "details") { out.push(b.summary); walk(b.blocks); }
    }
  };
  for (const s of HELP_SECTIONS) { out.push(s.answer); walk(s.blocks); for (const sub of s.subsections ?? []) walk(sub.blocks); }
  for (const g of Object.values(GLOSSARY_DETAIL)) out.push(g.detail);
  return out;
}

describe("Help quotes the recovery count's current label and meaning (AN-06)", () => {
  const RETIRED = /no restoration report by the cut-off/i;

  it("never contains the label retired in iteration 23, in its prose or on the rendered page", () => {
    for (const s of helpProse()) expect(s, s).not.toMatch(RETIRED);
    const page = text(renderToStaticMarkup(<HelpDocument data={servedHelp()} />));
    expect(page).not.toMatch(RETIRED);
    expect(page).not.toMatch(/means none was found/i);
  });

  it("quotes NO_REPORT_LABEL and the ribbon's own meaning, with the delay from the served facts", () => {
    const page = text(renderToStaticMarkup(<HelpDocument data={servedHelp()} />));
    expect(page).toContain(`“${NO_REPORT_LABEL}”`);
    expect(page).toContain("A model count, not a reporting fact");
    expect(page).toContain(NO_REPORT_SOME_MAY);
    const days = read("global/help_facts.json").theatre.status_delay_days;
    if (days != null) expect(page).toContain(`a restoration report is used only once it is ${days} days old`);
  });
});

// ---------------------------------------------------------------- AN-09: unsized facilities on the ribbon

describe("a ribbon sector cell says how many of its facilities the index cannot measure (AN-09)", () => {
  it("prints 'N of M disrupted facilities unmeasured' in the cell and its accessible name, from the served explanation", () => {
    const b = servedBundle();
    const last = b.national.dates.length - 1;
    const html = renderToStaticMarkup(
      <Ribbon bundle={b} step={last} currentDate={b.national.dates[last]} onOpenMethodology={() => {}}
              onExplain={() => {}} theatreName="Russia, Belarus & Crimea" mode="analyze" onMode={() => {}} />);
    const sectors = b.snapshot.explanations!.sectors;
    let checked = 0;
    for (const key of b.snapshot.sectors_covered) {
      const e = sectors[key];
      const phrase = `${e.unsized_count} of ${e.contributing_count} disrupted facilities unmeasured`;
      if ((e.unsized_count ?? 0) > 0) {
        expect(text(html), key).toContain(phrase);
        expect(html, key).toMatch(new RegExp(`aria-label="Explain [^"]*; ${phrase}"`));
        checked += 1;
      }
    }
    // Electric generation (5 of 6 unsized) was the reported case; it must be among those checked.
    expect((sectors.electric_generation.unsized_count ?? 0) > 0).toBe(true);
    expect(checked).toBeGreaterThan(0);
  });

  it("says nothing of the kind at a past step, where the build's facility list does not describe the value", () => {
    const b = servedBundle();
    const html = renderToStaticMarkup(
      <Ribbon bundle={b} step={0} currentDate={b.national.dates[0]} onOpenMethodology={() => {}}
              onExplain={() => {}} theatreName="Russia, Belarus & Crimea" mode="analyze" onMode={() => {}} />);
    expect(html).not.toContain("disrupted facilities unmeasured");
  });
});

// ---------------------------------------------------------------- RE-06, RE-12: the Recovery and Costs tabs

function disruption(status: LiveDisruption["recovery"]["recovery_status"], over: Partial<LiveDisruption["recovery"]> = {}): LiveDisruption {
  return {
    asset_id: `plant-${status}`, name: `Plant ${status}`, region_code: "RU-VGG",
    recovery: {
      incident_id: "x", recovery_status: status, scoring_evidence_kind: "modelled", reconstitution_horizon_days: 150,
      resolved: false, impairment_age_days: 180, observed_days: null, observed_date: null,
      partial_operations_resumed_at: null, partial_or_full: null, estimate_days: null, estimate_used_for_scoring: false,
      what_source_establishes: null, source_confidence: null, recovery_sources: [],
      publication_note: "Status reported as of 31 Jul 2026, released under the delay rule.", ...over,
    },
  } as unknown as LiveDisruption;
}

function recoveryBundle(live: LiveDisruption[]): Bundle {
  return {
    national: { dates: ["2026-12-01"], esdi: [4.9], sectors: {} },
    regional: { regions: {} }, regions: [], incidents: [],
    taxonomy: { sectors: {}, asset_classes: {} },
    snapshot: {
      as_of: "2026-12-01", sectors_covered: [],
      regions: { "RU-VGG": { code: "RU-VGG", name: "Volgograd Oblast", unresolved_count: 0, reconstitution_backlog_days: 0 } },
      recovery_stats: {
        unresolved_count: 48, resolved_count: 0, min_median_episodes: 5, min_sector_median_episodes: 3,
        median_observed_restoration_days: null, median_meaningful: false, observed_restoration_episodes: 9,
        observed_restoration_values: [], median_impairment_age_days: null, impairment_age_sample: 0,
        estimate_episodes: 0, recovery_record_count: 23, evidence_kind_counts: { modelled: 48 }, by_sector: {},
        note: "", full_reconstitution_episodes: 2, substantially_restored_episodes: 8, partial_restart_episodes: 13,
      },
      recovery_events: [], live_disruptions: live,
    },
  } as unknown as Bundle;
}

const recProps = (b: Bundle, selected: string | null): TabProps => ({
  bundle: b, step: 0, selected, currentDate: "2026-12-01", incidentsByRegion: new Map(),
  visibleIncidents: [], onSelect: () => {}, onTab: () => {},
});

describe("the Recovery tab lists every facility with released recovery evidence (RE-06)", () => {
  it("lists a substantially restored facility scored on the modelled horizon, and does not say none has evidence", () => {
    const b = recoveryBundle([disruption("substantially_restored"), disruption("impaired")]);
    const t = text(renderToStaticMarkup(<ReconstitutionTab {...recProps(b, "RU-VGG")} />));
    expect(t).toContain("Plant substantially_restored");
    expect(t).toContain("Substantially restored");
    expect(t).not.toContain("No facility in Volgograd Oblast has published recovery evidence");
    // A facility with no released report is still not on the list.
    expect(t).not.toContain("Plant impaired");
    const all = text(renderToStaticMarkup(<ReconstitutionTab {...recProps(b, null)} />));
    expect(all).toContain("Plant substantially_restored");
  });

  it("still lists the cases it listed before, and a region with only unreported or unknown facilities gets the empty line", () => {
    const b = recoveryBundle([disruption("fully_reconstituted", { resolved: true }), disruption("partial_restart"), disruption("unknown")]);
    const t = text(renderToStaticMarkup(<ReconstitutionTab {...recProps(b, null)} />));
    expect(t).toContain("Plant fully_reconstituted");
    expect(t).toContain("Plant partial_restart");
    expect(t).not.toContain("Plant unknown");
    const empty = text(renderToStaticMarkup(<ReconstitutionTab {...recProps(recoveryBundle([disruption("unknown")]), "RU-VGG")} />));
    expect(empty).toContain("No facility in Volgograd Oblast has published recovery evidence");
  });
});

describe("the Costs tab does not say full restoration is pending (RE-12)", () => {
  it("labels partial restarts as 'full restoration not reported', never 'not yet full'", () => {
    const t = text(renderToStaticMarkup(<CostsTab {...recProps(recoveryBundle([]), null)} />));
    expect(t).toContain("Partial restarts reported (full restoration not reported)");
    expect(t).not.toContain("not yet full");
  });
});

// ---------------------------------------------------------------- ML-08: a quote in its own language

describe("an impact card marks the source's words with their language and direction (ML-08)", () => {
  const FIX = new URL("../e2e/fixtures/impacts22/global/", import.meta.url);
  const payload = read("impacts.json", FIX) as ImpactsPayload;

  beforeAll(() => {
    forgetVocabularies();
    registerVocabularies(payload.vocabularies);
    registerMethod(read("evidence_confidence.json", FIX) as ConfidenceMethod);
  });

  function withQuote(says: string, langs: (string | null)[]): ImpactRecord {
    const base = payload.records.find((r) => r.civilian_service_impact.length > 0) ?? payload.records[0];
    const sources = langs.map((language, i) => ({ ...base.sources[0], ref: `q${i + 1}`, language }));
    return {
      ...base,
      sources,
      civilian_service_impact: [{
        service: base.civilian_service_impact[0]?.service ?? "electricity", geographic_scope: "national",
        affected: { value: null, unit: "electricity consumers", qualifier: null, source_says: says },
        duration_text: null, source_refs: sources.map((s) => s.ref),
      }],
    } as ImpactRecord;
  }

  it("wraps a Ukrainian quote in <bdi dir=auto lang=uk>", () => {
    const quote = "переважну більшість споживачів електроенергії в усій країні";
    const html = renderToStaticMarkup(<ImpactCard record={withQuote(quote, ["uk", "en"])} />);
    expect(html).toContain(`<bdi dir="auto" lang="uk">${quote}</bdi>`);
  });

  it("isolates an English paraphrase too, but never tags it with a foreign source's language", () => {
    const html = renderToStaticMarkup(<ImpactCard record={withQuote("more than 50 cement plants", ["fa"])} />);
    expect(html).toContain(`<bdi dir="auto">more than 50 cement plants</bdi>`);
    expect(html).not.toContain('lang="fa"');
  });
});
