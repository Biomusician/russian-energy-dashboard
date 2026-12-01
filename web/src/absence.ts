/** How an unmeasured or unscored quantity reads on the page (iteration 24, absence semantics).
 *
 *  The payload serves null with a reason wherever the index cannot measure something: a facility
 *  with no capacity figure, a sector with no capacity base, a ratio with nothing to divide by. A
 *  renderer that prints null as 0.00, or prints a measured 0 as the dash that means unknown,
 *  undoes that. These helpers are the one place each of those readings is worded, so every
 *  surface says the same thing and a test can pin it.
 */

import type { ContributingFacility, CoverageMatrixEntry, RegionalIntensity, RegionSnapshot, ZeroBasis } from "./types";
import { fmtNum, titleCase } from "./data";
import { ZERO_SHORT } from "./palette";

/** Words for a facility the index cannot measure. */
export const NOT_MEASURED = "no capacity figure: not measured";
export const NOT_SCORED = "recorded, not scored: no capacity base";

/** The short reason beside a region's 0.00, or null.
 *
 *  `zero_basis` is worked out once, for the publication date. At an earlier timeline step it can
 *  be false both ways: Kostroma read "disruption reported, but no capacity figure" for dates
 *  before its only event, and Samara, which has no zero today, showed no reason where it read
 *  0.00 in the past (AB-07). So the reason is given only at the latest step. */
export function zeroReasonAt(
  value: number | null | undefined,
  basis: ZeroBasis | string | undefined,
  atLatest: boolean,
): string | null {
  if (!atLatest || value !== 0 || !basis) return null;
  return ZERO_SHORT[basis] ?? "see the Evidence Inspector";
}

/** Said instead, at an earlier step, where a region with recorded events reads 0.00. */
export const ZERO_REASON_LATEST_ONLY =
  "why it reads zero is stated for the publication date only";

/** The marker on a publication-date figure shown while the timeline is scrubbed back. */
export const AT_PUBLICATION = "at the publication date";

/** Said instead of the "no capacity figure" caveats at an earlier step. `unsized_sectors` is
 *  worked out for the publication date, so at a date before the disruption it named, the caveat
 *  said a disruption had been reported that had not happened yet (iteration 24 review, the AB-07
 *  lesson applied to the captions built from it). */
export const UNSIZED_REASON_LATEST_ONLY =
  "Which disrupted facilities here carry no capacity figure is stated for the publication date only";

/** Whether the index measured this facility at all.
 *
 *  The current payload says so with null points and `unsized`. A payload built before iteration
 *  24 (served until the next rebuild, or by an older deploy) said 0.0 points at a 0.00% share
 *  instead, with no `unsized` flag. Its tell is the capacity figure itself: a capacity-share
 *  facility with none has no numerator, exactly the case the scorer drops (`_share` returns 0
 *  for a missing or zero capacity). An unscored sector is never measured, whatever it carries. */
export function facilityIsMeasured(c: ContributingFacility): boolean {
  if (c.sector_points == null || c.mechanism === "unscored") return false;
  if (c.mechanism === "capacity_share") {
    return !c.unsized && c.capacity_share_pct != null && !!c.capacity_value;
  }
  return true;
}

/** The left-hand factor of a facility row: its share, its burden units, or why it has neither. */
export function facilityFactorText(c: ContributingFacility): string {
  if (c.mechanism === "event_burden") return `${fmtNum(c.event_burden_units, 2)} burden`;
  if (c.mechanism === "unscored") return NOT_SCORED;
  if (!facilityIsMeasured(c)) return NOT_MEASURED;
  return `${fmtNum(c.capacity_share_pct, 2)}%`;
}

/** A facility's points, or what stands in for them when it was not measured. */
export function facilityPointsText(c: ContributingFacility): string {
  if (facilityIsMeasured(c)) return fmtNum(c.sector_points, 2);
  return c.mechanism === "unscored" ? "not scored" : "not measured";
}

/** The largest measured contribution in a sector, for scaling the bars. Unmeasured rows have no
 *  bar at all rather than a zero-width one. */
export function maxMeasuredPoints(rows: ContributingFacility[]): number {
  let max = 0;
  for (const c of rows) if (facilityIsMeasured(c) && c.sector_points! > max) max = c.sector_points!;
  return max;
}

/** The caveats under a region's intensity figure. Two different gaps: the sector has no regional
 *  base at all (refining), or the region's base exists and the struck facility has no capacity
 *  figure to put against it (AB-02). The second used to show nothing, beside an intensity of 0.0. */
export function intensityCaveats(ri: RegionalIntensity | undefined): { noBase: string[]; unsized: string[] } {
  if (!ri) return { noBase: [], unsized: [] };
  const unsized = ri.unsized_sectors ?? [];
  return {
    noBase: ri.missing_sectors.filter((s) => !unsized.includes(s)),
    unsized,
  };
}

/** The intensity figure itself: a number, or why there is none. */
export function intensityText(ri: RegionalIntensity | undefined): string {
  if (ri?.composite != null) return fmtNum(ri.composite, 1);
  const { unsized } = intensityCaveats(ri);
  return unsized.length > 0 ? "not measured" : "—";
}

export type SectorReading =
  | { kind: "value"; value: number; partial: boolean }
  | { kind: "unmeasured" }
  | { kind: "none" };

/** How one sector reads for a region on the Effects tab (AB-04). A scored sector whose every
 *  live facility here has no capacity figure is null in the payload: "disruption reported, no
 *  capacity figure", not an empty bar at 0.0. Partly sized, the value is a lower bound. */
export function regionSectorReading(region: RegionSnapshot, sector: string): SectorReading {
  const v = region.sectors[sector];
  const unsized = (region.unsized_sectors ?? []).includes(sector);
  if (v == null) return unsized ? { kind: "unmeasured" } : { kind: "none" };
  return { kind: "value", value: v, partial: unsized };
}

export const SECTOR_UNMEASURED = "disruption reported, no capacity figure: not measured";
export const SECTOR_PARTIAL = "a lower bound: some disrupted facilities here carry no capacity figure";

/** One cell of the time-since-disruption table. A measured 0 prints as 0; only null is a dash
 *  (AB-10: a backlog of 0 printed the same dash the product uses for unknown). */
export function burdenCell(v: number | null | undefined): string {
  return v == null ? "—" : String(v);
}

/** The modelled backlog, saying when its 0 is a clamp rather than nothing outstanding. */
export function backlogText(days: number, pastHorizon: number | undefined): string {
  if (!pastHorizon) return `${days} d`;
  const who = pastHorizon === 1 ? "1 facility" : `${pastHorizon} facilities`;
  return `${days} d · ${who} past the assumed repair time, still counted`;
}

/** Recurrence (events per struck facility). Null where nothing was struck (AB-11). */
export function recurrenceText(v: number | null | undefined): string {
  return v == null ? "— no events" : fmtNum(v, 2);
}

/** The asset-inventory cell of the coverage matrix (AB-12). */
export function inventoryText(m: CoverageMatrixEntry): string {
  if (m.asset_inventory_count == null) return "not inventoried";
  return m.asset_inventory_source === "refinery_registry"
    ? `${m.asset_inventory_count} (registry)`
    : String(m.asset_inventory_count);
}

/** Sector names for a caveat line. */
export function sectorList(sectors: string[]): string {
  return sectors.map((s) => titleCase(s)).join(", ");
}
