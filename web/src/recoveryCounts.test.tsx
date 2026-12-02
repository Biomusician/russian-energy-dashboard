/** Iteration 24 red team, theatre recovery and number honesty (M-01, M-02, AB-13, UX-RT-06).
 *
 *  The pure rules are pinned first; then the surfaces that showed the defects are rendered from a
 *  small invented bundle, so a surface that goes back to the old field or the old format fails
 *  here and not only in a reader's eyes.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CostsTab, ReconstitutionTab, WhatChangedTab, type TabProps } from "./components/tabs";
import { windowRef } from "./data";
import { Derived, type HelpData } from "./global/help/HelpDerived";
import type { HelpFacts } from "./global/help/facts";
import { fmtIndexMove, fmtPart, indexMoveText, regionMove } from "./indexText";
import {
  countText, evidenceRowLabel, fullReconstitutions, isOwnEvidenceRow, reconstitutionTitle,
  substantialRestorations,
} from "./recoveryCounts";
import type { Bundle, RecoveryEvent, RecoveryStats } from "./types";

// The served shape after the fix: 2 fully reconstituted, 8 substantially restored, 13 partial.
const FIXED = { full_reconstitution_episodes: 2, substantially_restored_episodes: 8, partial_restart_episodes: 13 };
// A payload built before the fix: the "full" field also counted substantial restorations.
const OLD = { full_reconstitution_episodes: 10, partial_restart_episodes: 13 };

describe("recovery outcome counts (M-01)", () => {
  it("reads full reconstitution from its own field, never added to substantial restoration", () => {
    expect(fullReconstitutions(FIXED)).toBe(2);
    expect(substantialRestorations(FIXED)).toBe(8);
  });

  it("refuses the old combined field under a full-reconstitution label", () => {
    // 10 was served as "full reconstitutions" where recovery.csv has 2.
    expect(fullReconstitutions(OLD)).toBeNull();
    expect(countText(fullReconstitutions(OLD))).toBe("—");
    expect(reconstitutionTitle(OLD)).toContain("does not separate");
  });

  it("says what the count leaves out", () => {
    const t = reconstitutionTitle(FIXED);
    expect(t).toContain("8 more are reported substantially restored");
    expect(t).toContain("13 as a partial restart");
    expect(t).toContain("neither is full reconstitution");
  });
});

describe("recovery-log rows (M-02)", () => {
  const row = (kind: RecoveryEvent["evidence_date_kind"], status: string) =>
    ({ evidence_date_kind: kind, recovery_status: status });

  it("drops a restoration row on a partial-restart record (an old payload's duplicate)", () => {
    expect(isOwnEvidenceRow(row("observed_restoration", "partial_restart"))).toBe(false);
    expect(isOwnEvidenceRow(row("partial_restart", "partial_restart"))).toBe(true);
    expect(isOwnEvidenceRow(row("observed_restoration", "substantially_restored"))).toBe(true);
    expect(isOwnEvidenceRow(row("partial_restart", "fully_reconstituted"))).toBe(true);
  });

  it("names the claim the source made, never a generic restoration", () => {
    expect(evidenceRowLabel(row("partial_restart", "fully_reconstituted"))).toBe("partial restart");
    expect(evidenceRowLabel(row("observed_restoration", "fully_reconstituted"))).toBe("fully reconstituted");
    expect(evidenceRowLabel(row("observed_restoration", "substantially_restored"))).toBe("substantially restored");
  });
});

describe("fmtPart — a real part below display resolution is not a zero (AB-13)", () => {
  it("prints electric generation's 0.004 points as <0.01, from the served 0.0 and its raw value", () => {
    expect(fmtPart(0.0, 0.004022482546830581 > 0)).toBe("<0.01");
    expect(fmtPart(0.004)).toBe("<0.01");
  });
  it("leaves a measured zero, a visible value and a missing one alone", () => {
    expect(fmtPart(0, false)).toBe("0.00");
    expect(fmtPart(0.28, true)).toBe("0.28");
    expect(fmtPart(0.005, true)).toBe("0.01");
    expect(fmtPart(null)).toBe("—");
  });
});

describe("index movements at one decimal (UX-RT-06)", () => {
  it("prints the difference of the printed levels", () => {
    expect(fmtIndexMove(5.0, 4.92)).toBe("−0.1");
    expect(fmtIndexMove(7.43, 4.91)).toBe("−2.5");
    expect(fmtIndexMove(4.3, 17.0)).toBe("+12.7");
  });
  it("says a movement below the published decimal in words, and keeps an exact zero", () => {
    expect(fmtIndexMove(5.04, 4.96)).toBe("down <0.1");
    expect(fmtIndexMove(4.96, 5.04)).toBe("up <0.1");
    expect(fmtIndexMove(4.91, 4.91)).toBe("±0.0");
    expect(fmtIndexMove(null, 4.91)).toBe("—");
  });
  // Fix-round review: the map's change hover rounded the bare delta (−1.8 for Leningrad 2.16 → 0.33)
  // while the dossier, tray and Comparison took the difference of the printed levels (−1.9). One
  // rule now: every index movement is printed from its two levels.
  it("prints a region's change on the map as the dossier prints it, for the reviewer's cases", () => {
    const hover = (before: number, after: number) => {
      const mv = regionMove([before, after], 0, 1);
      return fmtIndexMove(mv.before, mv.after);
    };
    expect(hover(2.16, 0.33)).toBe("−1.9");       // RU-LEN, 90 days to 2026-12-01 (map said −1.8)
    expect(hover(0.73, 0.17)).toBe("−0.5");       // RU-YAR (map said −0.6)
    expect(hover(0.24, 0.37)).toBe("+0.2");       // RU-BA (map said +0.1)
    expect(hover(1.08, 1.13)).toBe("up <0.1");    // RU-OMS, 2026-11-28 (map said +0.1)
    // No series has no movement: null, never a painted 0 (AB-14).
    expect(regionMove(undefined, 0, 1)).toEqual({ value: null, before: null, after: null });
    expect(fmtIndexMove(null, null)).toBe("—");
  });

  it("agrees with the dossier and the comparison views for every region, step and window served", () => {
    const read = (name: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../public/data/${name}`, import.meta.url)), "utf-8"));
    const dates: string[] = read("index_national.json").dates;
    const regions: Record<string, { esdi: number[] }> = read("index_regional.json").regions;
    let compared = 0;
    for (const [code, { esdi }] of Object.entries(regions)) {
      for (let step = 1; step < dates.length; step += 1) {
        for (const days of [30, 90]) {
          // MapPanel's change surface: regionMove(series, refStep, step), printed from its levels.
          const refStep = windowRef(dates, step, days).comparisonStep;
          const mv = regionMove(esdi, refStep, step);
          expect(mv.value).toBe(esdi[step] - esdi[refStep]);   // the painted value is unchanged
          // The dossier's TrajectorySpark and the ComparisonTray: fmtIndexMove(series[ref], series[step]).
          const dossier = fmtIndexMove(esdi[refStep], esdi[step]);
          expect(`${code}@${step}/${days}: ${fmtIndexMove(mv.before, mv.after)}`).toBe(`${code}@${step}/${days}: ${dossier}`);
          compared += 1;
        }
      }
    }
    expect(compared).toBeGreaterThan(1000);
  });

  it("leaves no second formatter for a bare movement in the source", () => {
    const src = (p: string) => readFileSync(fileURLToPath(new URL(p, import.meta.url)), "utf-8");
    const map = src("./components/MapPanel.tsx");
    // The hover prints through `surfaceValueText` since the A/B fix (iteration 24, next to AB-14),
    // which prints a change from its two levels.
    expect(map).toContain("surfaceValueText(surfaceKind, hover)");
    expect(src("./indexText.ts")).toContain('if (kind === "change") return fmtIndexMove(v.before, v.after);');
    // The hover never formats the painted delta itself.
    expect(map).not.toMatch(/isDelta \? fmt\w*\(hover\.value\)/);
    for (const p of ["./indexText.ts", "./components/MapPanel.tsx", "./components/Ribbon.tsx",
                     "./components/Inspector.tsx", "./briefing.ts"]) {
      expect(src(p), p).not.toContain("fmtIndexDelta");
    }
  });

  it("agrees with What's New for every pair of builds", () => {
    // The ribbon chip and What's New must say the same thing about the same two builds.
    for (let a = 0; a <= 700; a += 7) {
      for (let b = 0; b <= 700; b += 11) {
        const before = a / 100, after = b / 100;
        const chip = fmtIndexMove(before, after);
        const sentence = indexMoveText("ESDI", before, after, true);
        if (chip === "±0.0") expect(sentence).toContain("unchanged");
        else if (chip.endsWith("<0.1")) expect(sentence).toContain(`${chip.startsWith("up") ? "up" : "down"} by less than 0.1`);
        else expect(sentence).toContain(`(${chip})`);
      }
    }
  });
});

// ---------------------------------------------------------------- rendered surfaces

const DATES = ["2026-08-25", "2026-09-01", "2026-09-08"];

function ev(over: Partial<RecoveryEvent>): RecoveryEvent {
  return {
    incident_id: "i", episode_id: "e", asset_id: "a", asset_name: "Plant", asset_class: "refinery",
    sector: "refining", region_code: "RU-X", incident_date: "2026-08-01", evidence_date: "2026-09-05",
    evidence_date_kind: "partial_restart", recovery_status: "partial_restart", scoring_evidence_kind: "modelled",
    observed_days: null, counts_toward_observed_episodes: false, sources: [], ...over,
  };
}

// One partial restart in the window, served twice by an old payload (once as a "restoration");
// one substantial restoration and one full reconstitution.
const EVENTS = [
  ev({ episode_id: "orenburg", evidence_date_kind: "partial_restart" }),
  ev({ episode_id: "orenburg", evidence_date_kind: "observed_restoration" }),
  ev({ episode_id: "salavat", asset_name: "Salavat", evidence_date_kind: "observed_restoration",
       recovery_status: "substantially_restored", scoring_evidence_kind: "observed", observed_days: 7,
       counts_toward_observed_episodes: true }),
  ev({ episode_id: "tuapse", asset_name: "Tuapse", evidence_date_kind: "observed_restoration",
       recovery_status: "fully_reconstituted", scoring_evidence_kind: "observed", observed_days: 98,
       counts_toward_observed_episodes: true }),
];

function bundle(rs: Partial<RecoveryStats>, national = [5.04, 7.43, 4.91]): Bundle {
  return {
    national: { dates: DATES, esdi: national, sectors: {} },
    regional: { regions: {} },
    regions: [],
    incidents: [],
    taxonomy: { sectors: {}, asset_classes: {} },
    snapshot: {
      as_of: DATES[2], regions: {}, sectors_covered: [],
      recovery_stats: {
        unresolved_count: 48, resolved_count: 0, min_median_episodes: 5, min_sector_median_episodes: 3,
        median_observed_restoration_days: null, median_meaningful: false, observed_restoration_episodes: 9,
        observed_restoration_values: [], median_impairment_age_days: null, impairment_age_sample: 0,
        estimate_episodes: 0, recovery_record_count: 23, evidence_kind_counts: { modelled: 48 },
        by_sector: {}, note: "", ...rs,
      },
      recovery_events: EVENTS,
      live_disruptions: [],
    },
  } as unknown as Bundle;
}

function props(b: Bundle): TabProps {
  return {
    bundle: b, step: 2, selected: null, currentDate: DATES[2], incidentsByRegion: new Map(),
    visibleIncidents: [], onSelect: () => {}, onTab: () => {},
  };
}

const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&#x27;/g, "'").replace(/&amp;/g, "&");

describe("the Recovery and Costs tabs read each outcome from its own field (M-01)", () => {
  it("shows 2 / 8 / 13 under labels that say which claim each is", () => {
    const t = text(renderToStaticMarkup(<ReconstitutionTab {...props(bundle(FIXED))} />));
    expect(t).toContain("Episodes: fully reconstituted / substantially restored / partial restart");
    expect(t).toContain("2 / 8 / 13");
    expect(t).not.toContain("Reconstitution / partial-restart episodes");
  });

  it("never prints the old combined 10 as full reconstitutions", () => {
    const t = text(renderToStaticMarkup(<CostsTab {...props(bundle(OLD))} />));
    expect(t).toContain("Full reconstitutions reported");
    expect(t).not.toMatch(/Full reconstitutions reported\s*10/);
    const fixed = text(renderToStaticMarkup(<CostsTab {...props(bundle(FIXED))} />));
    expect(fixed).toMatch(/Full reconstitutions reported\s*2/);
    expect(fixed).toMatch(/Substantially restored, not full reconstitution\s*8/);
  });
});

describe("What changed (M-02, UX-RT-06)", () => {
  it("counts a partial restart once and labels each row with its claim", () => {
    const html = renderToStaticMarkup(<WhatChangedTab {...props(bundle(FIXED))} />);
    const t = text(html);
    // Three rows, not four: the old payload's "restoration" copy of the restart is dropped.
    expect(html.match(/class="event-top"/g)?.length).toBe(3);
    expect(t).not.toContain("restoration observed");
    expect(t).toContain("partial restart");
    expect(t).toContain("substantially restored");
    expect(t).toContain("fully reconstituted");
  });

  it("prints the index levels and the change at one decimal", () => {
    const t = text(renderToStaticMarkup(<WhatChangedTab {...props(bundle(FIXED))} />));
    // 30-day window: compared with 2026-08-25 (5.04) — printed 5.0 → 4.9.
    expect(t).toContain("Change over the window −0.1");
    expect(t).not.toContain("−0.13");
    expect(t).not.toContain("4.91");
  });
});

describe("Help prints a real part below display resolution as <0.01 (AB-13)", () => {
  const contribution = (sector: string, value: number, weight: number, points: number, raw?: number) => ({
    sector, included: true, sector_value: value, nominal_weight: 0.2, effective_weight: weight,
    index_points: points, raw_sector_value: value, raw_index_points: raw, excluded_reason: null,
  });
  const data = (contributions: unknown[]): HelpData => ({
    facts: { value: { theatre: { contributions } } as unknown as HelpFacts, failed: false },
    manifest: { value: null, failed: false }, method: { value: null, failed: false }, whatsNew: { value: null, failed: false },
  });

  it("reads the served raw points", () => {
    const t = text(renderToStaticMarkup(<Derived k="esdi.contributions" data={data([
      contribution("Refining", 10.66, 0.4118, 4.39, 4.389),
      contribution("Electric generation", 0.02, 0.2353, 0.0, 0.004022),
    ])} />));
    expect(t).toContain("Electric generation 0.02 0.24 <0.01");
    expect(t).not.toContain("0.24 0.00");
  });

  it("falls back on the sector value in a facts file without raw points", () => {
    const t = text(renderToStaticMarkup(<Derived k="esdi.contributions" data={data([
      contribution("Electric generation", 0.02, 0.2353, 0.0),
    ])} />));
    expect(t).toContain("<0.01");
  });
});
