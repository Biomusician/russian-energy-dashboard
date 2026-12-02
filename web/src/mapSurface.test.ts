/** A two-date comparison sets the theatre map's surface, whatever the Choropleth choice
 *  (iteration 24, found next to AB-14).
 *
 *  With "Change in ESDI · 30 days" chosen, the comparison's Date A painted each region's LEVEL on
 *  the diverging change scale under "Change in ESDI … Actual span compared: 31 days", and the hover
 *  printed the change formatter on a level: a dash for every region. With "Recorded events" chosen,
 *  Date A drew the event count to the scrubber's date under "Disruption exposure · Date A". The
 *  browser half (fill scale, legend) is in e2e/russia.e2e.ts. Each test fails on the old code.
 */

import { describe, expect, it } from "vitest";
import { mapSurface, regionSurfaceValue, surfaceValueText } from "./indexText";

const series = [0.7, 1.9, 0.5];
const base = { metric: "esdi_delta_30d", step: 2, refStep: 1, deltaDays: 30, incidents: 41 };

describe("a two-date comparison with a change metric chosen", () => {
  it("Date A and Date B draw the level, on the level scale, and the hover prints it", () => {
    for (const mode of ["A", "B"] as const) {
      const comparison = { stepA: 0, stepB: 1, mode };
      const surface = mapSurface("esdi_delta_30d", comparison);
      expect(surface).toEqual({ kind: "level", label: `Disruption exposure · Date ${mode}` });
      const v = regionSurfaceValue(series, { ...base, comparison });
      expect(v.value).toBe(mode === "A" ? 0.7 : 1.9);
      // The old hover printed the change formatter here: a dash for every region.
      expect(surfaceValueText(surface.kind, v)).toBe(mode === "A" ? "0.7" : "1.9");
    }
    expect(mapSurface("esdi_delta_90d", { mode: "A" }).kind).toBe("level");
  });

  it("Date A with Recorded events chosen draws exposure at Date A, as its label says, not the event count", () => {
    const v = regionSurfaceValue(series, { ...base, metric: "incidents", deltaDays: 0, comparison: { stepA: 0, stepB: 1, mode: "A" } });
    expect(v.value).toBe(0.7);
    expect(mapSurface("incidents", { mode: "A" }).label).toBe("Disruption exposure · Date A");
  });

  it("B − A, and the change metrics with no comparison, are still changes", () => {
    expect(mapSurface("esdi", { mode: "delta" })).toEqual({ kind: "change", label: "Change in modelled exposure · B − A" });
    expect(mapSurface("esdi_delta_30d", null)).toEqual({ kind: "change", label: "Change in ESDI · 30 days" });
    expect(mapSurface("esdi_delta_90d", null)).toEqual({ kind: "change", label: "Change in ESDI · 90 days" });
    expect(mapSurface("incidents", null)).toEqual({ kind: "events", label: "Recorded events" });
    expect(mapSurface("esdi", null)).toEqual({ kind: "level", label: "Disruption exposure" });
    const mv = regionSurfaceValue(series, { ...base, comparison: { stepA: 0, stepB: 2, mode: "delta" } });
    expect(surfaceValueText("change", mv)).toBe("−0.2");
    expect(surfaceValueText("events", { value: 41, before: null, after: null })).toBe("41");
    expect(surfaceValueText("level", { value: null, before: null, after: null })).toBe("—");
  });
});
