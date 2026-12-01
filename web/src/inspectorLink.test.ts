import { describe, it, expect } from "vitest";
import type { Bundle } from "./types";
import { inspectorFromLink, inspectorLink } from "./inspectorLink";

// Iteration 24 (UX-06): a link carries where the Inspector was opened from, and a link that names
// something this build does not have opens nothing.
const bundle = {
  national: { dates: ["2026-01-05", "2026-01-12", "2026-01-19"] },
  snapshot: {
    explanations: { sectors: { refining: {}, transmission: {} } },
    regions: { "RU-PER": {}, "UA-43": {} },
  },
} as unknown as Bundle;

describe("inspectorLink", () => {
  it("names the first entry of the drill-down, never the trail", () => {
    expect(inspectorLink(null)).toBeNull();
    expect(inspectorLink([])).toBeNull();
    expect(inspectorLink([{ kind: "headline" }, { kind: "sector", sector: "refining" }, { kind: "facility", assetId: "a" }])).toBe("index");
    expect(inspectorLink([{ kind: "historical", step: 1 }])).toBe("index");
    expect(inspectorLink([{ kind: "build" }])).toBe("build");
    expect(inspectorLink([{ kind: "quality" }])).toBe("quality");
    expect(inspectorLink([{ kind: "sector", sector: "refining" }])).toBe("sector:refining");
    expect(inspectorLink([{ kind: "region", code: "RU-PER" }])).toBe("region:RU-PER");
    // Opened straight on a facility or an event: not carried.
    expect(inspectorLink([{ kind: "facility", assetId: "a" }])).toBeNull();
    expect(inspectorLink([{ kind: "incident", incidentId: "i" }])).toBeNull();
  });
});

describe("inspectorFromLink", () => {
  it("opens the headline at the latest step and that date's decomposition at a past one", () => {
    expect(inspectorFromLink("index", bundle, 2)).toEqual({ kind: "headline" });
    expect(inspectorFromLink("index", bundle, 0)).toEqual({ kind: "historical", step: 0 });
  });

  it("opens what the build has, and nothing for what it does not", () => {
    expect(inspectorFromLink(undefined, bundle, 2)).toBeNull();
    expect(inspectorFromLink("build", bundle, 2)).toEqual({ kind: "build" });
    expect(inspectorFromLink("quality", bundle, 2)).toEqual({ kind: "quality" });
    expect(inspectorFromLink("sector:refining", bundle, 2)).toEqual({ kind: "sector", sector: "refining" });
    expect(inspectorFromLink("region:UA-43", bundle, 2)).toEqual({ kind: "region", code: "UA-43" });
    expect(inspectorFromLink("sector:coal", bundle, 2)).toBeNull();
    expect(inspectorFromLink("region:RU-XXX", bundle, 2)).toBeNull();
    // A plain-object lookup would find these on Object.prototype.
    expect(inspectorFromLink("sector:constructor", bundle, 2)).toBeNull();
    expect(inspectorFromLink("region:toString", bundle, 2)).toBeNull();
  });
});
