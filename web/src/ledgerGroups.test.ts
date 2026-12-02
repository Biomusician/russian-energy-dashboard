import { describe, it, expect } from "vitest";
import { ledgerGroups } from "./ledgerGroups";
import type { BuildChange } from "./types";

function row(category: string, nature: BuildChange["nature"]): BuildChange {
  return {
    category, nature, record_class: "input_change", id: `inputs:${category}`, asset_id: null,
    label: category, effective_date: null, first_seen_as_of: null, date: null, detail: "d",
  } as BuildChange;
}

describe("build ledger groups (iteration 24 fix round)", () => {
  // The scoring-code group hashes the explanation text too, so a moved fingerprint does not
  // establish that the measurement changed: it was filed under "The measurement changed".
  it("never files a moved code fingerprint under 'The measurement changed'", () => {
    const groups = ledgerGroups([row("scoring_code_changed", "methodology")]);
    expect(groups.map((g) => g.key)).toEqual(["code"]);
    expect(groups[0].label).not.toMatch(/measurement changed/i);
    expect(groups[0].blurb).toContain("not established");
  });

  it("keeps a real methodology change, and the other natures, where they were", () => {
    const groups = ledgerGroups([
      row("methodology_changed", "methodology"), row("scoring_code_changed", "methodology"),
      row("incident_added", "world"), row("source_revised", "data"),
    ]);
    expect(groups.map((g) => [g.key, g.rows.map((r) => r.category)])).toEqual([
      ["world", ["incident_added"]], ["data", ["source_revised"]],
      ["methodology", ["methodology_changed"]], ["code", ["scoring_code_changed"]],
    ]);
    expect(groups[2].label).toBe("The measurement changed");
  });

  it("shows no empty group and no time-progression group", () => {
    expect(ledgerGroups([])).toEqual([]);
    expect(ledgerGroups([row("x", "time_progression")])).toEqual([]);
  });
});
