/** Three absences read as zeros, found next to absence-audit finding AB-14 (iteration 24).
 *
 *  1. A country holding a monitored system with no production figure was summed into the
 *     monitored share of world production as 0.
 *  2. A fuel the source leaves blank got a 0% share of the production mix (and of electricity).
 *  3. The evidence-confidence breakdown printed "0" points beside a component the record does not
 *     carry; the method does not score a missing component as 0. Where the method does score 0
 *     because nothing is recorded, the words now say so.
 *  The fourth, the theatre map's two-date comparison, is in mapSurface.test.ts.
 *  Each test fails on the code before the fix.
 */

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { NationalFigures, WorldProfile } from "./NationalContext";
import {
  ELEC_FUELS, MIX_FUELS, dominantFuel, elecShares, mixMode, mixShares, monitoredProduction, unreportedFuels,
  type ContextRow, type EnergyContext,
} from "./context";
import { ConfidenceBreakdown, componentPointsText } from "./impacts/ConfidenceChip";
import type { EvidenceConfidence } from "./impacts/types";

const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&#x27;/g, "'").replace(/&amp;/g, "&");
const render = (el: React.ReactElement) => text(renderToStaticMarkup(el));

function row(a3: string, v: Record<string, number | null>, system_id: string | null = null): ContextRow {
  return { a3, name: a3, on_map: true, system_id, values: v, newer: {}, roles: { overall: null, by_commodity: {} } };
}
function ctx(countries: ContextRow[]): EnergyContext {
  const unit = { label: "x", unit: "quadrillion Btu", definition: "d", source_series: "s" };
  return { schema_version: 1, kind: "k", statement: "s", not_scoring: "n", comparison_year: 2024, comparison_year_reason: "r", balance_band: 0.15,
    source: { id: "i", name: "EIA", url: "u", release: "2026-10-16", retrieved: "2026-11-10", licence: "l", attribution: "a", update_cadence: "c" },
    map_metrics: [], coverage: {}, world: { values: { total_production: 100, prod_coal: 50, prod_gas: 50 } }, countries,
    metrics: Object.fromEntries(["total_production", "total_consumption", "crude_production", "gas_production", "coal_production", "electricity_generation"].map((k) => [k, unit])) };
}
const noop = () => {};

describe("1. the monitored share of world production", () => {
  it("is not stated when a monitored country has no figure, and names it", () => {
    const c = ctx([row("AAA", { total_production: 30 }, "aa"), row("BBB", { total_production: null }, "bb"), row("CCC", { total_production: 70 })]);
    expect(monitoredProduction(c)).toEqual({ total: null, missing: ["BBB"] });
    const out = render(<WorldProfile ctx={c} partly={new Set()} impactRecords={new Set()} onContext={noop} systemNames={{}} />);
    // The old sum read BBB as 0 and printed 30%.
    expect(out).not.toMatch(/produced \d+% of it/);
    expect(out).toContain("The share produced by the countries containing the monitored systems is not known: the source gives no 2024 production figure for BBB.");
  });

  it("is stated as before when every monitored country reports", () => {
    const c = ctx([row("AAA", { total_production: 30 }, "aa"), row("BBB", { total_production: 0 }, "bb"), row("CCC", { total_production: 70 })]);
    expect(monitoredProduction(c)).toEqual({ total: 30, missing: [] });
    expect(render(<WorldProfile ctx={c} partly={new Set()} impactRecords={new Set()} onContext={noop} systemNames={{}} />))
      .toContain("The countries containing the monitored systems produced 30% of it; the rest are shown for context only.");
  });
});

describe("2. a share of an unreported fuel", () => {
  const gap = row("AFG", { total_production: 10, prod_coal: 6, prod_gas: null, prod_oil: 0, prod_nuclear: 0, prod_renewables: 1 });

  it("is not a share at all, and the fuel is named with no data", () => {
    expect(mixShares(gap).map((s) => s.id)).toEqual(["prod_coal", "prod_renewables"]);
    expect(unreportedFuels(gap, MIX_FUELS, "total_production")).toEqual(["Natural gas"]);
    const out = render(<NationalFigures row={gap} ctx={ctx([gap])} />);
    expect(out).toContain("Coal 60% · Renewables and other 10% · Natural gas: no data (share not known, not 0%)");
  });

  it("a reported zero stays out of the mix with no note, as before", () => {
    const zero = row("ZZZ", { total_production: 10, prod_coal: 10, prod_gas: 0, prod_oil: 0, prod_nuclear: 0, prod_renewables: 0 });
    expect(unreportedFuels(zero, MIX_FUELS, "total_production")).toEqual([]);
    expect(render(<NationalFigures row={zero} ctx={ctx([zero])} />)).not.toContain("no data (share");
  });

  it("the largest source is not known when the unreported fuel could be larger", () => {
    // 6 + 1 reported of 10: the 3 left could be gas, which would not beat coal's 6.
    expect(dominantFuel(gap)).toBe("prod_coal");
    const open = row("OPN", { total_production: 10, prod_coal: 3, prod_gas: null, prod_oil: 1, prod_nuclear: 0, prod_renewables: 0 });
    expect(dominantFuel(open)).toBeNull();
    expect(mixMode(ctx([open])).describe(open)).toBe("largest source not known: no data for natural gas");
  });

  it("electricity by source names an unreported source instead of reading it as 0%", () => {
    const e = row("ELC", { electricity_generation: 100, elec_coal: 50, elec_gas: null, elec_oil: 0, elec_nuclear: 0, elec_hydro: 50, elec_wind: 0, elec_solar: 0 });
    expect(elecShares(e).map((s) => s.label)).toEqual(["Coal", "Hydro"]);
    expect(unreportedFuels(e, ELEC_FUELS, "electricity_generation")).toEqual(["Natural gas"]);
    expect(render(<NationalFigures row={e} ctx={ctx([e])} />)).toContain("Electricity by source: Coal 50% · Hydro 50% · Natural gas: no data (share not known, not 0%)");
  });
});

describe("3. evidence-confidence points", () => {
  const assessed: EvidenceConfidence = {
    category: "LIMITED", label: "Limited", score: 43, disputed: false, reason: null, cap: null,
    components: {
      directness: { tier: "independent", points: 28 }, origins: { count: 1, points: 0, basis: "publishers" },
      effect: { specificity: "described", points: 8 }, opened: { points: 0 }, contemporaneous: { points: 0, dated: "not_recorded" },
    },
    reasons: [],
  } as unknown as EvidenceConfidence;
  const rowOf = (out: string, label: string) => out.slice(out.indexOf(label), out.indexOf(label) + 220);

  it("a component the record does not carry is not scored, never 0", () => {
    const { opened: _opened, ...rest } = assessed.components as unknown as Record<string, unknown>;
    const v = { ...assessed, components: rest } as unknown as EvidenceConfidence;
    const out = render(<ConfidenceBreakdown value={v} method={null} />);
    expect(rowOf(out, "opened")).toMatch(/^opened not recorded not scored/);
    expect(componentPointsText(undefined)).toBe("not scored");
    expect(componentPointsText({ points: null })).toBe("not scored");
    expect(componentPointsText({ points: 0 })).toBe("0");
  });

  it("a 0 the method gives because nothing is recorded says so", () => {
    const out = render(<ConfidenceBreakdown value={assessed} method={null} />);
    expect(rowOf(out, "opened")).toContain("no cited source is recorded as opened, so it scores 0 0");
    expect(rowOf(out, "contemporaneous")).toContain("not recorded: no cited source carries a date, so it scores 0 0");
  });

  it("an opened 0 never says why: it may be nothing recorded or sources recorded as not opened", () => {
    // `assess` gives opened 0 both when every strong source has `opened: null` and when every one
    // has `opened: false`; the served component is only `{points: 0}`, so the text must hold for
    // both. It used to say "not because it was not opened", false for an all-`false` record.
    const opened = rowOf(render(<ConfidenceBreakdown value={assessed} method={null} />), "opened");
    expect(opened).not.toMatch(/not because it was not opened/);
    expect(opened).not.toMatch(/because it is not recorded/);
  });
});

