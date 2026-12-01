import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { buildDeltaTitle, excludedSectorEventsText, fmtIndex, indexMoveText, horizonSensitivityText } from "./indexText";
import { localDayOf } from "./freshness";
import { LANE_STATE_LABEL, laneChips, laneLine, laneStatePhrase } from "./global/laneCoverage";

/** Iteration 21 methodology red team: display rules that keep the theatre's numbers honest. */

const servedSnapshot = JSON.parse(readFileSync(fileURLToPath(new URL("../public/data/snapshot.json", import.meta.url)), "utf-8"));

describe("fmtIndex — a small live value never reads as a measured zero", () => {
  it("prints the headline's one decimal", () => {
    expect(fmtIndex(6.69)).toBe("6.7");
    expect(fmtIndex(14.28)).toBe("14.3");
  });
  it("prints a value above zero but under 0.05 as <0.1, not 0.0", () => {
    expect(fmtIndex(0.03)).toBe("<0.1");
    expect(fmtIndex(0.01)).toBe("<0.1");
    expect(fmtIndex(0.05)).toBe("0.1");
  });
  it("keeps an exact zero (measured) and a null (never computed) distinct", () => {
    expect(fmtIndex(0)).toBe("0.0");
    expect(fmtIndex(null)).toBe("—");
    expect(fmtIndex(undefined)).toBe("—");
  });
  it("covers every scored sector in the served build without a false 0.0", () => {
    const covered: string[] = servedSnapshot.sectors_covered;
    expect(covered.length).toBeGreaterThan(0);
    for (const s of covered) {
      const v: number = servedSnapshot.sectors[s];
      if (v > 0) expect(fmtIndex(v)).not.toBe("0.0");
    }
  });
});

describe("excludedSectorEventsText — claims only the events that exist", () => {
  it("names the count when there are events", () => {
    expect(excludedSectorEventsText(8)).toBe("8 recorded events in this sector are not scored.");
    expect(excludedSectorEventsText(1)).toBe("1 recorded event in this sector is not scored.");
  });
  it("says no event is recorded, and that this is not evidence of none, at zero", () => {
    const t = excludedSectorEventsText(0);
    expect(t).toMatch(/^No event in this sector is recorded/);
    expect(t).toMatch(/not evidence that none occurred/);
    expect(t).not.toMatch(/exist/);
  });
  it("claims nothing either way without a count", () => {
    expect(excludedSectorEventsText(undefined)).toBe("Any events recorded in this sector are not scored.");
  });
  it("is fed by the served per-sector count for every unscored sector", () => {
    const uncovered: string[] = servedSnapshot.sectors_uncovered;
    expect(uncovered.length).toBeGreaterThan(0);
    for (const s of uncovered) {
      expect(typeof servedSnapshot.coverage_matrix[s]?.event_count).toBe("number");
    }
  });
});

describe("indexMoveText — levels and movement at one decimal", () => {
  it("never prints a level at two decimals", () => {
    const t = indexMoveText("Monitored-Area ESDI", 6.8, 6.69, true);
    expect(t).toBe("Monitored-Area ESDI 6.8 to 6.7 (−0.1).");
    expect(t).not.toMatch(/\d\.\d\d/);
  });

  it("prints the movement as the difference of the printed levels (UX-01)", () => {
    // 30 Nov 2026: 5.07 to 4.99 was printed "5.1 to 5.0 (−0.08)", which does not add up on the page.
    expect(indexMoveText("Monitored-Area ESDI", 5.07, 4.99, true)).toBe("Monitored-Area ESDI 5.1 to 5.0 (−0.1).");
  });

  it("says a movement below one decimal in words, never as ±0.0", () => {
    const t = indexMoveText("Monitored-Area ESDI", 6.66, 6.69, true);
    expect(t).toBe("Monitored-Area ESDI 6.7, up by less than 0.1 (below the one decimal the index is published to).");
    expect(t).not.toMatch(/0\.0\b|\d\.\d\d/);
  });
});

describe("buildDeltaTitle — the ribbon names its baseline", () => {
  it("dates the previous build and points to What's new's different baseline", () => {
    const t = buildDeltaTitle("2026-11-12T13:48:46+00:00");
    expect(t).toMatch(/previous build \(built \d{1,2} Nov 2026\)/);
    expect(t).toMatch(/What's new compares with the last build dated before this one/);
    expect(buildDeltaTitle(null)).not.toMatch(/built/);
  });
});

describe("localDayOf — the reader's calendar day", () => {
  it("returns a plain day unchanged, whatever the time zone", () => {
    expect(localDayOf("2026-11-12")).toBe("2026-11-12");
  });
  it("reads a UTC timestamp on the local calendar", () => {
    const ts = "2026-11-13T04:21:45+00:00";
    const d = new Date(ts);
    const p = (n: number) => String(n).padStart(2, "0");
    expect(localDayOf(ts)).toBe(`${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`);
  });
  it("returns null for nothing or nonsense", () => {
    expect(localDayOf(null)).toBeNull();
    expect(localDayOf("not a date")).toBeNull();
  });
});

describe("laneStatePhrase — the number counts source groups, not searches", () => {
  it("keeps 'planned searches run' from reading as a number of searches", () => {
    expect(laneStatePhrase("declared_query_set_run", 5)).toBe("5 with planned searches run (not exhaustive)");
    expect(laneStatePhrase("declared_query_set_run", 1)).not.toMatch(/^1 planned searches/);
    expect(laneStatePhrase("partially_searched", 2)).toBe("2 partly searched");
    expect(LANE_STATE_LABEL.declared_query_set_run).toBe("Planned searches run (not exhaustive)");
  });
  it("orders states the same way everywhere and drops none", () => {
    expect(laneChips({ blocked_by_source: 1, declared_query_set_run: 3, mystery_state: 2 }))
      .toBe("3 with planned searches run (not exhaustive) · 1 with the source unavailable · 2 mystery state");
  });
  it("sums a system up in one line with its total of source groups, never 'N of M complete'", () => {
    expect(laneLine({ declared_query_set_run: 5, partially_searched: 1 }, 6))
      .toBe("6 source groups: 5 with planned searches run (not exhaustive) · 1 partly searched.");
    expect(laneLine({ not_started: 1 })).toBe("1 source group: 1 not started.");
  });
});

// Iteration 23 (ESDI-02): the served horizon sweep, where the headline is explained.
describe("horizonSensitivityText", () => {
  it("states the served range and the modelled share, and claims nothing without a sweep", () => {
    const s = horizonSensitivityText({ declared_refinery_horizon_days: 150, declared_esdi: 5.87,
      esdi_range: [1.73, 13.89], evidence_kind_counts: { modelled: 50 } });
    expect(s).toContain("50 of 50 facilities");
    expect(s).toContain("1.7 to 13.9");
    expect(s).toContain("published 5.9");
    expect(horizonSensitivityText(null)).toBeNull();
    expect(horizonSensitivityText(undefined)).toBeNull();
  });

  // Iteration 24 (UX-10): "a modelled recovery horizon (150 days for a refinery)" read as a repair
  // time or as the half-life. The decay is a half-life; the sentence says so, with served figures.
  it("names the served half-life, and never reads as a repair time", () => {
    const s = horizonSensitivityText({ declared_refinery_horizon_days: 150, declared_refinery_half_life_days: 45.2,
      reconstitution_residual: 0.1, declared_esdi: 4.99, esdi_range: [1.12, 12.7], evidence_kind_counts: { modelled: 48 } })!;
    expect(s).toContain("modelled half-life");
    expect(s).toContain("halves every 45 days");
    expect(s).toContain("10% of it is left after 150 days");
    expect(s).toContain("not a reported repair time");
    expect(s).toContain("1.1 to 12.7");
    expect(s).not.toMatch(/recover\w* in \d+ days|\(\d+ days for a refinery\)/);
  });

  it("names no half-life figure when the build serves none, rather than working one out", () => {
    const s = horizonSensitivityText({ declared_refinery_horizon_days: 150, declared_esdi: 4.99, esdi_range: [1.12, 12.7] })!;
    expect(s).toContain("modelled half-life");
    expect(s).toContain("after 150 days");
    expect(s).not.toMatch(/halves every/);
    expect(s).toMatch(/^Facilities fade/);
  });
});
