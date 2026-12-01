/** The absence helpers wired into the surfaces that showed the defects (iteration 24).
 *
 *  absence.test.ts pins the words. This renders the region dossier, the effects tab and the
 *  comparison tray from a small invented bundle, so a surface that stops calling the helpers
 *  (and goes back to printing a bare 0.00, an empty bar or a dash) fails here.
 */

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ComparisonTray from "./components/ComparisonTray";
import { EffectsTab, OverviewTab } from "./components/tabs";
import type { TabProps } from "./components/tabs";
import type { Bundle, Incident, RegionSnapshot } from "./types";
import { ZERO_SHORT } from "./palette";
import { AT_PUBLICATION, SECTOR_PARTIAL, SECTOR_UNMEASURED, UNSIZED_REASON_LATEST_ONLY } from "./absence";

const DATES = ["2025-11-01", "2025-11-08", "2025-11-15"];
const UNSIZED = "COVERED_IMPAIRMENT_WITH_NO_CAPACITY_FIGURE";

function region(code: string, over: Partial<RegionSnapshot>): RegionSnapshot {
  return {
    code, name: `Region ${code}`, district: "Central", country: "RU", esdi_included: true,
    analytic_scope: "aoi", sovereignty: null, de_facto_control: null, status_note: null, esdi: 0,
    sectors: { refining: 0, electric_generation: 0, transmission: 0, oil_logistics: 0, gas: null, coal: null },
    unsized_sectors: [], incident_count: 1, struck_facility_count: 1, live_disruption_count: 1,
    unresolved_count: 1, oldest_unresolved_days: 390, median_unresolved_age_days: 390,
    reconstitution_backlog_days: 0, past_modelled_horizon_count: 1, affected_sectors: ["electric_generation"],
    installed_mw: 3824, tracked_substations: 4, tracked_transmission_lines: 2, population_millions: 0.6,
    regional_intensity: {
      composite: null, sectors: { electric_generation: null, transmission: null }, covered_sectors: [],
      missing_sectors: ["electric_generation"], unsized_sectors: ["electric_generation"],
    },
    effects: {
      generation_margin: null, fuel_production: 0, logistics: 0, transmission_burden: 0,
      heating_season_exposure: null, repair_burden: 1, recurrence: 1,
    },
    zero_basis: UNSIZED, zero_note: "note",
    ...over,
  } as RegionSnapshot;
}

// Kostroma's shape: one live disruption at a plant with no capacity figure. And a quiet region.
const KOS = region("RU-KOS", {});
const MOW = region("RU-MOW", {
  sectors: { refining: null, electric_generation: 0, transmission: 0, oil_logistics: 0, gas: null, coal: null },
  unsized_sectors: ["refining"], affected_sectors: ["refining"],
  regional_intensity: { composite: 0, sectors: { electric_generation: 0, transmission: null },
                        covered_sectors: ["electric_generation"], missing_sectors: ["refining"], unsized_sectors: [] },
});
const QUIET = region("RU-AD", {
  incident_count: 0, struck_facility_count: 0, live_disruption_count: 0, unresolved_count: 0,
  oldest_unresolved_days: null, median_unresolved_age_days: null, past_modelled_horizon_count: 0,
  affected_sectors: [], effects: { generation_margin: 0, fuel_production: 0, logistics: 0, transmission_burden: 0,
                                   heating_season_exposure: 0, repair_burden: 0, recurrence: null },
  zero_basis: "NO_RECORDED_IMPAIRMENT",
});

const EVENT = {
  incident_id: "i-kos", asset_id: "kostroma-gres", asset_name: "Kostroma GRES", date: "2025-11-06",
  cause: "uav_strike", confidence: "confirmed", sources: [], attribution: "none", attribution_confidence: "not_applicable",
} as unknown as Incident;

const bundle = {
  national: { dates: DATES, esdi: [1, 1, 1], sectors: {} },
  regional: { regions: {
    "RU-KOS": { esdi: [0, 0, 0], sectors: { refining: [0, 0, 0], electric_generation: [0, 0, 0] } },
    // Moscow's refining series: a sized refinery struck at step 0 that has since decayed out,
    // and only the unsized one live at the publication date.
    "RU-MOW": { esdi: [0, 0, 0], sectors: { refining: [7.25, 0, 0], electric_generation: [0, 0, 0] } },
    "RU-AD": { esdi: [0, 0, 0], sectors: { refining: [0, 0, 0], electric_generation: [0, 0, 0] } },
  } },
  regions: [KOS, MOW, QUIET],
  incidents: [],
  taxonomy: { sectors: { refining: "Refining", electric_generation: "Electric generation", gas: "Gas" }, asset_classes: {} },
  snapshot: {
    as_of: DATES[2], regions: { "RU-KOS": KOS, "RU-MOW": MOW, "RU-AD": QUIET },
    sectors_covered: ["refining", "electric_generation"], heating_season: true,
    recovery_stats: { unresolved_count: 3, unresolved_with_recovery_report: 0 },
    denominators: { refining_mtpa: 273.8, electric_generation_mw: 200000 },
    assessed_degradation: { quantified_incident_count: 0, total_incident_count: 3, quantified_mtpa: 0 },
    live_disruptions: [],
    not_modelled: {},
  },
} as unknown as Bundle;

function props(selected: string | null, step: number): TabProps {
  return {
    bundle, step, selected, currentDate: DATES[step], incidentsByRegion: new Map([["RU-KOS", [EVENT]]]),
    visibleIncidents: [], onSelect: () => {}, onTab: () => {},
  };
}

describe("the region dossier (AB-02, AB-03, AB-07, AB-10, AB-11)", () => {
  it("gives the zero its reason at the latest step", () => {
    const html = renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 2)} />);
    expect(html).toContain(`0.00: ${ZERO_SHORT[UNSIZED]}`);
  });

  it("does not claim the publication date's reason at an earlier step", () => {
    const html = renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 0)} />);
    expect(html).not.toContain(ZERO_SHORT[UNSIZED]);
    expect(html).toContain("stated for the publication date only");
  });

  it("reads intensity as not measured, with the numerator named as the gap", () => {
    const html = renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 2)} />);
    expect(html).toContain("not measured");
    expect(html).toContain("at a facility with no capacity figure");
    expect(html).not.toContain("No regional denominator for Electric Generation");
    expect(html).not.toContain(UNSIZED_REASON_LATEST_ONLY);
  });

  it("does not say a disruption was reported at a date before it happened (review of AB-07)", () => {
    // Kostroma's only event is 2025-11-06; step 0 is 2025-11-01.
    const html = renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 0)} />);
    expect(html).not.toContain("at a facility with no capacity figure");
    expect(html).toContain(UNSIZED_REASON_LATEST_ONLY);
    // The intensity figure is the publication date's, and says so while scrubbed back.
    expect(html).toContain(`· ${AT_PUBLICATION}`);
    expect(renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 2)} />)).not.toContain(`· ${AT_PUBLICATION}`);
  });

  it("says a zero backlog is a clamp, and gives a quiet region no recurrence", () => {
    expect(renderToStaticMarkup(<OverviewTab {...props("RU-KOS", 2)} />))
      .toContain("0 d · 1 facility past the assumed repair time, still counted");
    expect(renderToStaticMarkup(<OverviewTab {...props("RU-AD", 2)} />)).toContain("— no events");
  });

  it("names the reason beside the zero in the most-affected list", () => {
    const html = renderToStaticMarkup(<OverviewTab {...props(null, 2)} />);
    expect(html).toContain(`0.00: ${ZERO_SHORT[UNSIZED]}`);
    expect(renderToStaticMarkup(<OverviewTab {...props(null, 1)} />)).not.toContain(ZERO_SHORT[UNSIZED]);
  });
});

describe("the effects tab (AB-04)", () => {
  it("draws no 0.0 bar for a scored sector with nothing sized", () => {
    const html = renderToStaticMarkup(<EffectsTab {...props("RU-MOW", 2)} />);
    expect(html).toContain("disruption reported, no capacity figure: not measured");
    expect(html).not.toContain(UNSIZED_REASON_LATEST_ONLY);
  });

  it("follows the timeline at an earlier step, without the publication date's caveat", () => {
    const html = renderToStaticMarkup(<EffectsTab {...props("RU-MOW", 0)} />);
    expect(html).not.toContain(SECTOR_UNMEASURED);
    expect(html).not.toContain(SECTOR_PARTIAL);
    expect(html).toContain("7.3");                       // the step-0 value from the series
    expect(html).toContain(UNSIZED_REASON_LATEST_ONLY);
    // A region with nothing unsized carries no such note.
    expect(renderToStaticMarkup(<EffectsTab {...props("RU-AD", 0)} />)).not.toContain(UNSIZED_REASON_LATEST_ONLY);
  });
});

describe("the comparison tray (AB-03, AB-07)", () => {
  const tray = (step: number) => renderToStaticMarkup(
    <ComparisonTray bundle={bundle} step={step} codes={["RU-KOS", "RU-AD"]}
                    onRemove={() => {}} onClear={() => {}} onSelect={() => {}} />);

  it("says which zero each pinned region's 0.00 is, at the latest step only", () => {
    expect(tray(2)).toContain(`0.00: ${ZERO_SHORT[UNSIZED]}`);
    expect(tray(2)).toContain(`0.00: ${ZERO_SHORT.NO_RECORDED_IMPAIRMENT}`);
    expect(tray(0)).not.toContain(ZERO_SHORT[UNSIZED]);
  });
});
