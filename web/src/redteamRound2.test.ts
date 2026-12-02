import { describe, expect, it } from "vitest";
import {
  buildDeltaCount, buildDeltaLabel, buildDeltaQualifier, indexMoveText, unbenchmarkedLabel, unbenchmarkedShort,
  unbenchmarkedTitle,
} from "./indexText";
import { classMedianTitle, mixedClassText, modelledMeaning } from "./recoveryCounts";
import { changeSummary, itemText } from "./global/whatsNewText";
import { FAMILY_LABEL } from "./data";

/** Iteration 24 red team, second round: reader text for the build ledger, recovery and coverage.
 *  Each case failed on the code before its fix. */

describe("the ribbon's chip says when no change can move the index (AN-01)", () => {
  const bc = { time_progression_only: false, change_count: 47, esdi_delta: -0.08 };
  it("names it beside a moved index", () => {
    expect(buildDeltaLabel({ ...bc, changes_enter_index: false }))
      .toBe("47 changes, none entering the index; movement not separated from time decay");
    expect(buildDeltaCount({ ...bc, changes_enter_index: false }) + buildDeltaQualifier({ ...bc, changes_enter_index: false }))
      .toBe(buildDeltaLabel({ ...bc, changes_enter_index: false }));
  });
  it("says nothing more when a change can move it, the index did not move, or the ledger predates the field", () => {
    expect(buildDeltaLabel({ ...bc, changes_enter_index: true })).toBe("47 changes");
    expect(buildDeltaLabel({ ...bc, esdi_delta: 0, changes_enter_index: false })).toBe("47 changes");
    expect(buildDeltaLabel(bc)).toBe("47 changes");
    expect(buildDeltaLabel({ ...bc, change_count: 0 })).toBe("no changes");
    expect(buildDeltaLabel({ ...bc, time_progression_only: true })).toBe("date moved only");
  });
});

describe("What's New says why a movement is not separable (PV-03)", () => {
  it("does not claim a method change it cannot establish", () => {
    const t = indexMoveText("Monitored-Area ESDI", 4.99, 4.91, false, false);
    expect(t).toContain("input fingerprints cannot be compared");
    expect(t).toContain("time decay");
    expect(t).not.toContain("The method changed too");
  });
  it("keeps the method sentence for a known method change, and nothing for a separable move", () => {
    expect(indexMoveText("Monitored-Area ESDI", 4.99, 4.91, false)).toContain("The method changed too");
    expect(indexMoveText("Monitored-Area ESDI", 4.99, 4.91, true, false)).toBe("Monitored-Area ESDI 5.0 to 4.9 (−0.1).");
  });
});

describe("a record shown before and held is not a research find (AN-02)", () => {
  const it0 = { key: "us-change-01", date: "2024-09-26", date_precision: "day", region: "Florida", class: "System-wide" };
  it("says when it was shown and what was corrected", () => {
    expect(itemText({ ...it0, returned: { shown_until: "2026-11-15", fields: ["reported figure"] } }))
      .toBe("26 Sep 2024 · Florida · System-wide — shown until 15 Nov 2026, held for re-review, published again with corrected: reported figure");
    expect(itemText({ ...it0, returned: { shown_until: "2026-11-15", fields: [] } })).toContain("published again unchanged");
  });
  it("the category line does not call them found by research", () => {
    const all = changeSummary({ category: "records_added", notes: [], event_dates: ["2022-09-24", "2024-09-26"],
      all_predate_previous_build: true, includes_returned: true, all_returned: true });
    expect(all).toContain("held for re-review and published again");
    expect(all).not.toContain("Found by research");
    expect(all).not.toContain("the record catching up");
    const some = changeSummary({ category: "records_added", notes: [], event_dates: ["2022-09-24", "2024-09-26"],
      all_predate_previous_build: false, includes_returned: true, all_returned: false });
    expect(some).toContain("Some were shown in an earlier build");
  });
});

describe("recovery wording (RE-01, RE-05, RE-08)", () => {
  it("a partial restart has its own family label, not service restoration", () => {
    expect(FAMILY_LABEL.partial_operations).toBe("partial operations resumed");
  });
  it("a class median names its one family, and a mixed class shows no class median", () => {
    expect(classMedianTitle("unit_restart")).toBe("Median of this class's own observed episodes, all unit restart evidence");
    const t = mixedClassText({ facility_reconstitution: [98], unit_restart: [7, 22, 72] }, { unit_restart: 22 });
    expect(t).toBe("mixed evidence, no class median: facility reconstitution 98d, n=1 · unit restart 22d median, n=3");
    expect(t).not.toContain("47");
  });
  it("'modelled' says what drives the decay, and counts the reports that are shown but not scored", () => {
    expect(modelledMeaning(5)).toContain("no observed restoration or sourced estimate drives the decay");
    expect(modelledMeaning(5)).toContain("5 of these facilities carry a partial-restart or undated restoration report");
    expect(modelledMeaning(0)).not.toContain("of these");
    expect(modelledMeaning(5)).not.toContain("no source-reported timing exists");
  });
});

describe("the unbenchmarked share is worded from served figures (AN-03)", () => {
  const h = { share: 0.95, window_end: "2026-06-30", index_points_after: 4.68, index_points_within: 0.23, index_points_unmatched: 0 };
  it("names the window and the newest event", () => {
    expect(unbenchmarkedLabel(h, "2026-10-10"))
      .toBe("of today's index rests on events after 30 Jun 2026, the benchmark's end, where recording is not benchmarked; newest recorded event 10 Oct 2026.");
    expect(unbenchmarkedLabel(h, null)).not.toContain("newest");
  });
  it("the ribbon's short form names the window's end and keeps the newest event date", () => {
    // A phone hides the coverage ratio's own line, so this is where the first screen dates the window.
    expect(unbenchmarkedShort("2026-06-30", "2026-10-10"))
      .toBe("of today's index rests on events after 30 Jun 2026, where recording is not benchmarked; newest event 10 Oct 2026.");
    expect(unbenchmarkedShort("2026-06-30", null)).not.toContain("newest");
  });
  it("the tooltip gives the points and says what cannot be told apart", () => {
    const t = unbenchmarkedTitle(h, "2026-10-10");
    expect(t).toContain("95% of today's index (4.68 of 4.91 points)");
    expect(t).toContain("a fall in recording and a real decline look alike");
  });
});
