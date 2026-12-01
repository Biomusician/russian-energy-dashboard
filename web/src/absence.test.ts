/** Absence semantics on the page (iteration 24, AB-01..AB-12).
 *
 *  The payload now serves null with a reason wherever the index cannot measure something. These
 *  pin the words each surface uses for it, and the two errors the findings caught: a null
 *  printed as 0.00, and a measured 0 printed as the dash that means unknown.
 */

import { describe, expect, it } from "vitest";
import {
  NOT_MEASURED, NOT_SCORED, SECTOR_UNMEASURED, ZERO_REASON_LATEST_ONLY, backlogText, burdenCell,
  facilityFactorText, facilityIsMeasured, facilityPointsText, intensityCaveats, intensityText, inventoryText,
  maxMeasuredPoints, recurrenceText, regionSectorReading, zeroReasonAt,
} from "./absence";
import { ZERO_SHORT } from "./palette";
import type { ContributingFacility, CoverageMatrixEntry, RegionalIntensity, RegionSnapshot } from "./types";

const facility = (over: Partial<ContributingFacility>): ContributingFacility => ({
  asset_id: "a", name: "A", asset_class: "refinery", region_code: "RU-X", driving_incident_id: "i",
  mechanism: "capacity_share", impairment_weight: 0.336, sector_points: 1.25, raw_sector_points: 1.25,
  capacity_share_pct: 3.72, capacity_basis: "capacity_mtpa", capacity_value: 10, unsized: false,
  ...over,
} as ContributingFacility);

describe("a facility the index cannot measure (AB-01, AB-05)", () => {
  it("reads 'not measured', never 0.00% and 0.00 points", () => {
    const moscow = facility({ capacity_value: null, capacity_share_pct: null, sector_points: null,
                              raw_sector_points: null, unsized: true });
    expect(facilityFactorText(moscow)).toBe(NOT_MEASURED);
    expect(facilityPointsText(moscow)).toBe("not measured");
    expect(facilityFactorText(moscow)).not.toMatch(/0\.00/);
  });

  it("reads 'recorded, not scored' in a sector with no capacity base", () => {
    const orenburg = facility({ mechanism: "unscored", sector_points: null, raw_sector_points: null,
                                capacity_share_pct: undefined, unsized: undefined });
    expect(facilityFactorText(orenburg)).toBe(NOT_SCORED);
    expect(facilityPointsText(orenburg)).toBe("not scored");
  });

  it("keeps a measured facility's share and points, and the burden wording for transmission", () => {
    expect(facilityFactorText(facility({}))).toBe("3.72%");
    expect(facilityPointsText(facility({}))).toBe("1.25");
    expect(facilityFactorText(facility({ mechanism: "event_burden", event_burden_units: 2.5 }))).toBe("2.50 burden");
  });

  it("reads a payload built before iteration 24 the same way (review: the N-1 fallback)", () => {
    // The old shape: 0.0 points at a 0.00% share, no unsized flag, and no capacity figure.
    const oldMoscow = facility({ capacity_value: null, capacity_share_pct: 0, sector_points: 0,
                                 raw_sector_points: 0, unsized: undefined });
    expect(facilityIsMeasured(oldMoscow)).toBe(false);
    expect(facilityFactorText(oldMoscow)).toBe(NOT_MEASURED);
    expect(facilityPointsText(oldMoscow)).toBe("not measured");
    const oldOrenburg = facility({ mechanism: "unscored", sector_points: 0, raw_sector_points: 0 });
    expect(facilityIsMeasured(oldOrenburg)).toBe(false);
    expect(facilityPointsText(oldOrenburg)).toBe("not scored");
    expect(maxMeasuredPoints([oldMoscow, oldOrenburg])).toBe(0);
    // A measured facility and a transmission burden row stay measured.
    expect(facilityIsMeasured(facility({}))).toBe(true);
    expect(facilityIsMeasured(facility({ mechanism: "event_burden", capacity_value: undefined,
                                         capacity_share_pct: undefined, event_burden_units: 1 }))).toBe(true);
  });

  it("scales bars over measured rows only", () => {
    expect(maxMeasuredPoints([facility({ sector_points: null }), facility({ sector_points: 2 })])).toBe(2);
    expect(maxMeasuredPoints([facility({ sector_points: null })])).toBe(0);
  });
});

describe("a region's zero reason is true of the publication date only (AB-03, AB-07)", () => {
  const unsized = "COVERED_IMPAIRMENT_WITH_NO_CAPACITY_FIGURE";

  it("gives the short reason at the latest step", () => {
    expect(zeroReasonAt(0, unsized, true)).toBe(ZERO_SHORT[unsized]);
  });

  it("gives none at an earlier step, where the basis may be false", () => {
    // Kostroma before its only event: no disruption had been reported yet.
    expect(zeroReasonAt(0, unsized, false)).toBeNull();
    expect(ZERO_REASON_LATEST_ONLY).toMatch(/publication date/);
  });

  it("gives none for a value that is not zero, or a zero with no basis", () => {
    expect(zeroReasonAt(0.13, unsized, true)).toBeNull();
    expect(zeroReasonAt(0, null, true)).toBeNull();
    expect(zeroReasonAt(null, unsized, true)).toBeNull();
  });
});

describe("regional intensity names which gap it has (AB-02)", () => {
  const ri = (over: Partial<RegionalIntensity>): RegionalIntensity => ({
    composite: null, sectors: {}, covered_sectors: [], missing_sectors: [], unsized_sectors: [], ...over,
  });

  it("an unsized struck plant reads 'not measured', not 0.0, and is not called a missing base", () => {
    const kostroma = ri({ missing_sectors: ["electric_generation"], unsized_sectors: ["electric_generation"] });
    expect(intensityText(kostroma)).toBe("not measured");
    expect(intensityCaveats(kostroma)).toEqual({ noBase: [], unsized: ["electric_generation"] });
  });

  it("a sector with no regional base keeps its own caveat", () => {
    const moscow = ri({ composite: 0, covered_sectors: ["electric_generation"], missing_sectors: ["refining"] });
    expect(intensityText(moscow)).toBe("0.0");
    expect(intensityCaveats(moscow)).toEqual({ noBase: ["refining"], unsized: [] });
    expect(intensityText(ri({}))).toBe("—");
  });

  it("an N-1 payload without the field still renders", () => {
    const old = { composite: 1.08, sectors: {}, covered_sectors: ["transmission"], missing_sectors: ["electric_generation"] };
    expect(intensityCaveats(old).noBase).toEqual(["electric_generation"]);
    expect(intensityCaveats(undefined)).toEqual({ noBase: [], unsized: [] });
  });
});

describe("a region's scored sector with nothing sized is not an empty bar (AB-04)", () => {
  const region = (sectors: Record<string, number | null>, unsized: string[]) =>
    ({ sectors, unsized_sectors: unsized } as unknown as RegionSnapshot);

  it("reads as unmeasured where every live facility lacks a capacity figure", () => {
    expect(regionSectorReading(region({ refining: null }, ["refining"]), "refining")).toEqual({ kind: "unmeasured" });
    expect(SECTOR_UNMEASURED).toMatch(/no capacity figure/);
  });

  it("keeps a value, marked as a lower bound, where some are sized", () => {
    expect(regionSectorReading(region({ refining: 0.38 }, ["refining"]), "refining"))
      .toEqual({ kind: "value", value: 0.38, partial: true });
    expect(regionSectorReading(region({ refining: 0 }, []), "refining"))
      .toEqual({ kind: "value", value: 0, partial: false });
  });
});

describe("a measured zero prints as 0, a missing value as a dash (AB-10, AB-11)", () => {
  it("the time-since table prints a backlog of 0 as 0", () => {
    expect(burdenCell(0)).toBe("0");
    expect(burdenCell(null)).toBe("—");
    expect(burdenCell(135)).toBe("135");
  });

  it("a zero backlog says when it is a clamp", () => {
    expect(backlogText(0, 1)).toBe("0 d · 1 facility past the assumed repair time, still counted");
    expect(backlogText(0, 0)).toBe("0 d");
    expect(backlogText(78, undefined)).toBe("78 d");
  });

  it("recurrence where nothing was struck is not 0.00", () => {
    expect(recurrenceText(null)).toBe("— no events");
    expect(recurrenceText(1.5)).toBe("1.50");
  });
});

describe("the asset-inventory column (AB-12)", () => {
  const m = (over: Partial<CoverageMatrixEntry>) => ({ asset_inventory_count: 5, ...over } as CoverageMatrixEntry);
  it("reads 'not inventoried' for a sector with no inventory layer, not 0", () => {
    expect(inventoryText(m({ asset_inventory_count: null, asset_inventory_source: null }))).toBe("not inventoried");
  });
  it("names the refinery registry as the source of the refining count", () => {
    expect(inventoryText(m({ asset_inventory_count: 34, asset_inventory_source: "refinery_registry" }))).toBe("34 (registry)");
    expect(inventoryText(m({ asset_inventory_source: "asset_layer" }))).toBe("5");
    expect(inventoryText(m({ asset_inventory_count: 0 }))).toBe("0");
  });
});
