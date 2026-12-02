import { useEffect, useRef, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { localDayOf } from "../freshness";
import type { Bundle } from "../types";
import { fmtDate, fmtNum, titleCase } from "../data";
import { HEADLINE_SCALE } from "../briefing";
import { unbenchmarkedLabel } from "../indexText";
import { readerText } from "../global/readerText";
import { inventoryText } from "../absence";

/** In-app methodology. The brief asks for methodology to be visible in the product,
 *  not only in a repository file someone has to go find. Anything that would change
 *  how a number should be read belongs here. */
export default function Methodology({ bundle, onClose }: { bundle: Bundle; onClose: () => void }) {
  const s = bundle.snapshot;
  // Iteration 21: this modal used to leave focus on the button behind it, ignore Escape, and let
  // Tab walk into the page it covers. Same contract as the Evidence Inspector: focus moves in on
  // open, stays inside, Escape closes, and focus returns to whatever opened it.
  const panelRef = useRef<HTMLDivElement | null>(null);
  const openerRef = useRef<Element | null>(null);
  useEffect(() => {
    openerRef.current = document.activeElement;
    panelRef.current?.focus();
    return () => {
      const el = openerRef.current;
      if (el instanceof HTMLElement && document.contains(el)) el.focus();
    };
  }, []);
  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab") return;
    const root = panelRef.current;
    if (!root) return;
    const items = [...root.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), summary,'
      + ' textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
      .filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === root)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  };
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Methodology and caveats"
      onKeyDown={onKeyDown}
      onClick={onClose}
      style={{
        position: "fixed", inset: 0, background: "rgba(3,5,7,0.78)",
        zIndex: 50, display: "flex", alignItems: "center", justifyContent: "center", padding: 28,
      }}
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        className="method-panel"
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--bg-panel)", border: "1px solid var(--line)", borderRadius: 4,
          maxWidth: 760, width: "100%", maxHeight: "100%", overflowY: "auto",
        }}
      >
        <div className="section-head">
          <h2 style={{ fontSize: 14 }}>Methodology &amp; caveats</h2>
          <button className="ghost" onClick={onClose}>close</button>
        </div>

        <div style={{ padding: "14px 18px", lineHeight: 1.65, fontSize: 12.5, color: "var(--text-dim)" }}>
          {/* The five things a first-time reader needs, before the detail. Each restates a section
              below; none adds a claim of its own. */}
          <div className="method-summary">
            <H>In short</H>
            <ul>
              <li>The headline ({fmtNum(s.esdi, 1)}, on a 0–100 scale) is <b>exposure</b>: {HEADLINE_SCALE} — not measured loss.</li>
              <li>Each event fades on a half-life set by recovery evidence: observed, then estimated, then a modelled assumption.</li>
              <li>Sectors without a capacity base ({s.sectors_uncovered.map(titleCase).join(", ") || "none"}) are left out and their weight shared, never counted as zero.</li>
              <li>{s.incidents_with_quantified_capacity} of {s.incident_total} events state capacity removed in MW or Mt/yr{s.incidents_with_reported_effect != null ? `, and ${s.incidents_with_reported_effect} report a halt, outage or throughput effect that is shown but not scored` : ""}; coverage of oil strikes is measured against a public benchmark, other sectors have none{s.coverage?.headline_after_window
                ? `, and ${Math.round(s.coverage.headline_after_window.share * 100)}% of today's index rests on events after the benchmark's end, where recording is not benchmarked`
                : ""}.</li>
              <li>Public sources only, aggregated to administrative region. Crimea is shown as occupied Ukrainian territory and included in the index as an analytic choice.</li>
            </ul>
          </div>
          <H>What the index measures</H>
          <p>
            The Energy System Disruption Exposure Index answers one question: <em>what
            share of the tracked installed base sits at facilities disrupted recently
            enough to still be plausibly impaired</em>, weighted by evidence strength,
            cause, and time elapsed. That holds for the sectors with a capacity base.
            Transmission has none: its part of the headline is a count of disrupted
            facilities against a saturation point, not a capacity share.
          </p>
          <p style={{ color: "var(--amber)" }}>
            It is not a measurement of lost throughput or lost generation. Open
            reporting almost never states how much capacity a given event removed, and
            nothing here fills that gap with an estimate. Of {s.incident_total} events
            in the dataset, {s.incidents_with_quantified_capacity} state capacity removed in
            the index's units (MW or Mt/yr).{s.incidents_with_reported_effect != null
              ? ` ${s.incidents_with_reported_effect} carry an observed effect from a source, such as a halt, an outage or a throughput cut, shown on the event and never scored.` : ""}
          </p>

          <H>How a score is built</H>
          <p>
            Each event contributes <code>confidence × cause × damage severity × 0.5^(days ÷ half-life)</code>,
            where the half-life is set by the recovery evidence (below), and a credible report of
            full restoration caps what remains at a small residual. Per facility the
            single strongest live contribution wins rather than the sum, so a site hit
            four times cannot exceed being fully disrupted. Facility contributions are
            then weighted by that facility's share of the Russian national capacity base for its
            sector, and sectors are combined using published weights.
          </p>

          <H>Recovery / reconstitution</H>
          <p>
            The decay half-life is evidence-driven, in priority order:{" "}
            <strong style={{ color: "var(--green)" }}>observed</strong> (a source reported
            how long restoration actually took) &gt;{" "}
            <strong style={{ color: "var(--amber)" }}>estimated</strong> (a source gave a
            reconstitution window) &gt;{" "}
            <strong style={{ color: "var(--text-dim)" }}>modelled</strong> (neither exists,
            so a generic per-sector assumption is used). The kind is carried on every
            number and shown in the Recovery tab, so an observed restart never looks like a
            guess. A credible report of full reconstitution caps a facility's contribution at a
            small residual from that date; it does not remove it.
          </p>
          <p>
            The modelled fallback horizons are the weakest input — assumptions about how
            quickly each asset class returns to service, not measurements. All of them, and
            every other weight, are published with the project's source code.
          </p>

          <H>Denominators</H>
          <ul>
            <li>Refining: {s.denominators.refining_mtpa} MTPA across the tracked <b>Russian</b> national refinery inventory (the monitored-area aggregate is Belarus + Russian regions + Crimea, but this capacity denominator is Russia-only).</li>
            <li>
              Electric generation: {s.denominators.electric_generation_mw.toLocaleString("en-GB")} MW installed in the area of interest (a capacity share).
              {s.denominator_basis?.electric_generation_mw && (
                <div style={{ color: "var(--amber)", marginTop: 3 }}>
                  Known limitation: this is a <b>{s.denominator_basis.electric_generation_mw.census_vintage}</b> census
                  from {s.denominator_basis.electric_generation_mw.source}, frozen {fmtDate(s.denominator_basis.electric_generation_mw.source_frozen)}.
                  It {s.denominator_basis.electric_generation_mw.known_bias}. This is a
                  <b> known material limitation</b>, not a rounding detail: a realistic correction
                  shifts the published second decimal both today and across the series (max ~0.029
                  ESDI nationally), and moves <b>Moscow Oblast's regional generation intensity by
                  about 12%</b>, because that region's composite is entirely generation-driven.
                  It is disclosed rather than corrected because applying a present-day fleet
                  backwards across 2022–2026 would assert 2026 retirements in 2022 — a different
                  error, not a fix. Correcting it needs per-unit commissioning and retirement
                  dates, which no source currently in this repo supplies.
                </div>
              )}
            </li>
            <li>Transmission: an event/recovery-burden measure against a saturation of {s.denominators.transmission_saturation_events} weighted concurrent facility-events — never a capacity-offline claim.</li>
            <li>Oil logistics uses the refining base as a proxy; it has no published throughput denominator.</li>
            {s.sectors_uncovered.length > 0 && (
              <li style={{ color: "var(--amber)" }}>
                No capacity base for: {s.sectors_uncovered.map(titleCase).join(", ")}. These
                sectors are excluded from the composite and their weights redistributed,
                rather than counted as zero.
              </li>
            )}
          </ul>

          {s.refinery_reconciliation?.reference_nameplate_mtpa && (() => {
            const r = s.refinery_reconciliation!;
            return (
              <p style={{ fontSize: 10.5, color: "var(--text-faint)" }}>
                <b>Refining denominator completeness:</b> {r.tracked_mtpa} MTPA tracked ≈{" "}
                {r.denominator_coverage_pct}% of a crude-fuels nameplate reference (~
                {r.reference_crude_nameplate_mtpa} MTPA; full Russian nameplate{" "}
                {r.reference_nameplate_mtpa} MTPA, range {r.reference_range_mtpa?.[0]}–
                {r.reference_range_mtpa?.[1]}, {r.reference_year}). <b>No major crude refinery is
                missing</b>: the gap is ~{r.gap_decomposition?.excluded_condensate_splitters_mtpa} MTPA
                of gas-condensate splitters (Surgut, Ust-Luga, Astrakhan) excluded like Tobolsk, plus ~
                {r.gap_decomposition?.conservative_basis_understatement_mtpa} MTPA because the tracked
                figures use one consistent source ~10-15% below current nameplate. Refining exposure
                is a capacity <i>share</i>, but its two sides are not drawn from one source: the
                denominator comes from the refinery registry and each struck plant's capacity from
                the strike table, and the two disagree. So a revaluation of the plants does not
                leave the score unchanged, and the conservative basis cannot be said to leave it
                unbiased; which basis to use is an open methodology decision. This is denominator
                completeness, NOT event coverage.
              </p>
            );
          })()}

          {s.refinery_reconciliation?.canonical_linkage && (
            <p style={{ fontSize: 10.5, color: "var(--text-faint)" }}>
              Refineries resolve to a canonical registry (stable id + aliases), so the
              denominator and incidents share one identity. Petrochemical complexes
              (Tobolsk/ZapSibNeftekhim) are excluded from the fuels-refining base.{" "}
              <b>Canonical linkage {s.refinery_reconciliation.canonical_linkage.struck_refineries}/
              {s.refinery_reconciliation.canonical_linkage.denominator_refineries} refineries
              struck = {s.refinery_reconciliation.canonical_linkage.pct_denominator_mtpa_struck}% of
              denominator capacity</b> — this is identity/linkage completeness, not disruption coverage.
            </p>
          )}

          {(s.uncovered_zero_assumption_sensitivity ?? s.esdi_all_sectors) != null && (() => {
            const zero = (s.uncovered_zero_assumption_sensitivity ?? s.esdi_all_sectors)!;
            return (
              <p style={{ color: "var(--amber)" }}>
                The headline ESDI ({s.esdi.toFixed(1)}) renormalises the covered sectors. The{" "}
                <b>uncovered-sectors-zero sensitivity</b> recomputes it under the explicitly
                <i> false</i> assumption that gas &amp; coal are zero, giving {zero.toFixed(1)} — so
                excluding them lifts the headline by {(s.esdi - zero).toFixed(1)}. It is a
                sensitivity under an assumption, <b>not a second valid ESDI</b>: unknown stays
                unknown. Gas carries documented strikes that are not scored, for want of a
                defensible denominator.
              </p>
            );
          })()}
          {s.experimental_indices?.gas_processing && (() => {
            const g = s.experimental_indices!.gas_processing!;
            return (
              <>
                <H>Gas processing — experimental (not in the headline)</H>
                <p>
                  Gas is uncovered in the headline ESDI because no defensible national
                  denominator exists. As a separate, <b style={{ color: "var(--amber)" }}>experimental</b>{" "}
                  measure only, disrupted gas-processing capacity is compared against a{" "}
                  bottom-up census of {g.census_plants} publicly-sourced plants totalling{" "}
                  {g.census_bcm_y} bcm/y raw gas. {g.struck_plants} of them still contribute
                  modelled exposure, giving a <b>within-census exposure of{" "}
                  {g.within_census_exposure_pct != null ? `${g.within_census_exposure_pct}%` : "—"}</b>.
                </p>
                <p style={{ color: "var(--amber)", fontSize: 11 }}>
                  This is <b>not</b> national gas-processing exposure. The census is a
                  non-exhaustive sample — Russia processes far more gas than {g.census_bcm_y}{" "}
                  bcm/y — so the ratio overstates the national picture and is deliberately kept
                  out of the headline ESDI pending an independent review.{" "}
                  {g.uncertain_bcm_y > 0 && `${g.uncertain_bcm_y} bcm/y of the census is flagged uncertain; `}
                  {g.aggregate_bcm_y > 0 && `${g.aggregate_bcm_y} bcm/y is multi-plant aggregate. `}
                  Capacities are structured bcm/y fields, never parsed from prose at scoring time.
                </p>
                <p style={{ fontSize: 10.5, color: "var(--text-faint)" }}>
                  <b>Why it stays experimental.</b> A defensible headline sub-sector
                  would need a matched external denominator and internally comparable capacities;
                  an open-source census found neither — no all-Russia/AOI gas-processing capacity
                  total exists, and the census mixes design nameplate (Orenburg, Astrakhan) with
                  actual throughput. It is never summed with LNG (MTPA) or gas pipelines into a
                  single "Gas" score — different functions and units.
                </p>
                {/* Iteration 23 (IA-16): an exposure-model statement, never an operating status.
                    "Live-disrupted plants" read as which named attacked plants are down now. */}
                {g.struck.length > 0 && (
                  <p style={{ fontSize: 10.5, color: "var(--text-faint)" }}>
                    Plants contributing modelled gas-processing exposure (census capacity × model
                    weight, which decays with time; not an operating status):{" "}
                    {g.struck.map((p) => `${p.name} (${p.bcm_y} bcm/y × ${p.disruption_weight})`).join(", ")}.
                  </p>
                )}
              </>
            );
          })()}
          {/* Iteration 23 (IA-16): built from served figures only. A hard-coded sentence naming
              one power link as what "transmission" means went stale with the data and read as a
              statement about that facility. */}
          {s.transmission_concentration && s.transmission_concentration.top.length > 0 && (
            <p style={{ color: "var(--text-faint)" }}>
              Transmission is theatre-concentrated, not a national-grid measure: the largest single
              contributor carries {s.transmission_concentration.top[0].pct}% of the sector, and
              occupied Crimea {s.transmission_concentration.occupied_share_pct}% of it. Read it as a
              burden on a handful of sites, not as the state of the wider Russian grid.
            </p>
          )}
          {s.recovery_horizon_sensitivity && (() => {
            const h = s.recovery_horizon_sensitivity!;
            const [lo, hi] = h.esdi_range;
            const kinds = h.evidence_kind_counts ?? {};
            const total = Object.values(kinds).reduce((a, b) => a + b, 0);
            const modelled = kinds.modelled ?? 0;
            return (
              <p style={{ color: "var(--text-faint)", fontSize: 11 }}>
                <b>The assumption the headline rests on.</b> Impairment decays on a{" "}
                <i>modelled</i> reconstitution horizon — {h.declared_refinery_horizon_days} days
                for a refinery — and no source says a struck refinery is substantially restored
                after that long. The horizon is not the half-life: the decay halves a contribution
                {h.declared_refinery_half_life_days != null
                  ? <> every {fmtNum(h.declared_refinery_half_life_days, 0)} days for a refinery</>
                  : <> on a half-life derived from the horizon</>}, so that only a small residual is
                left at the horizon.{" "}
                {total > 0 && (
                  <>
                    {modelled} of {total} live facilities decay on that assumption rather than on
                    recovery evidence.{" "}
                  </>
                )}
                Halving and doubling the horizons moves the headline between <b>{fmtNum(lo, 1)}</b> and{" "}
                <b>{fmtNum(hi, 1)}</b>, against a declared {fmtNum(h.declared_esdi, 1)}:{" "}
                {h.sweep.map((r) => `${r.refinery_horizon_days} days → ${fmtNum(r.esdi, 1)}`).join(", ")}. A
                sensitivity, not a tuning knob — the declared horizons are unchanged, and what
                narrows this range is recovery evidence, not a better guess.
              </p>
            );
          })()}
          {s.transmission_sensitivity && (() => {
            const t = s.transmission_sensitivity!;
            return (
              <>
                <p style={{ color: "var(--text-faint)", fontSize: 11 }}>
                  <b>Transmission sensitivity.</b> The value is an event-burden against a chosen
                  saturation constant ({t.saturation_constant}), spread over just{" "}
                  {t.distinct_affected_regions} region(s) / {t.distinct_facilities} facilities
                  {t.top_region_share_pct != null && <> (top theatre {t.top_region_share_pct}%)</>}.
                  It moves sharply with that constant:{" "}
                  {t.saturation_sweep.map((r) => `sat ${r.saturation}→${r.sector_value}`).join(", ")}.
                  Published as a sensitivity, not a tuning knob — the formula is unchanged.
                </p>
                {t.alternative_models && (
                  <p style={{ color: "var(--text-faint)", fontSize: 10.5 }}>
                    <b>Alternative formulations</b> (same data): A current {t.alternative_models.A_current_global_saturation};
                    B per-region-capped {t.alternative_models.B_per_region_saturation_breadth_aware};
                    C breadth {t.alternative_models.C_breadth_affected_regions} region(s) × intensity{" "}
                    {t.alternative_models.C_intensity_max_region_pct} (worst theatre);
                    D distinct-facility {t.alternative_models.D_distinct_facility_burden};
                    {t.alternative_models.E_esdi_if_transmission_removed != null &&
                      ` E: headline would be ${t.alternative_models.E_esdi_if_transmission_removed.toFixed(1)} without transmission.`}
                    {" "}None claims a percent of grid offline.
                  </p>
                )}
                <p style={{ color: "var(--text-faint)", fontSize: 10.5, fontStyle: "italic" }}>
                  Why it stays in the headline (an earlier internal review): {readerText(t.red_team_verdict)}
                </p>
              </>
            );
          })()}

          <H>Coverage</H>
          {s.coverage && (
            <p>
              <b>Oil-strike benchmark coverage ≈ {Math.round(s.coverage.coverage_ratio * 100)}%</b>:{" "}
              {s.coverage.enumerated_in_this_dataset} enumerated oil-sector strikes vs the{" "}
              {s.coverage.reported_total_strikes} reported strikes on Russian oil facilities
              {s.coverage.numerator_window_end && <>
                , both counted to {fmtDate(s.coverage.numerator_window_end)}, where the benchmark's
                table ends{s.coverage.enumerated_after_window
                  ? ` (${s.coverage.enumerated_after_window} strikes recorded after that are outside the ratio)` : ""}
              </>}. The
              numerator and denominator are the same oil-strike universe — earlier versions
              divided <i>all</i> energy events ({s.coverage.total_events_all_sectors} across all
              sectors) by this oil-only benchmark, which overstated coverage; that is corrected.
              Other sectors have no known-total benchmark and are shown as unbenchmarked, never a
              fabricated percentage.
              {/* Iteration 24 red team (AN-03): what the ratio can speak for in today's headline. */}
              {s.coverage.headline_after_window && <>
                {" "}<b>{Math.round(s.coverage.headline_after_window.share * 100)}%</b>{" "}
                {unbenchmarkedLabel(s.coverage.headline_after_window, s.coverage.newest_event_date)}
                {" "}A fall in recording after that date and a real decline look alike in the headline.
              </>}
            </p>
          )}
          {s.coverage_matrix && (
            <table className="cov-matrix" style={{ width: "100%", fontSize: 11, borderCollapse: "collapse", marginTop: 6 }}>
              <thead><tr style={{ color: "var(--text-faint)", textAlign: "left" }}>
                <th>Sector</th><th>Events</th><th>Assets</th><th>Recov.</th><th>Event coverage</th>
              </tr></thead>
              <tbody>
                {Object.entries(s.coverage_matrix).map(([sec, m]) => (
                  <tr key={sec} style={{ borderTop: "1px solid var(--line)" }}>
                    <td>{titleCase(sec)}</td>
                    <td>{m.event_count}</td>
                    <td title={m.asset_inventory_note ?? undefined}
                        style={m.asset_inventory_count == null ? { color: "var(--text-faint)", fontStyle: "italic" } : undefined}>
                      {inventoryText(m)}
                    </td>
                    <td>{m.recovery_episodes}</td>
                    <td style={{ color: m.has_event_benchmark ? "var(--text)" : "var(--text-faint)" }}>
                      {m.has_event_benchmark ? "oil-strike benchmark" : m.event_coverage_state}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p style={{ fontSize: 10.5, color: "var(--text-faint)", marginTop: 4 }}>
            Three distinct concepts, never merged: <b>event coverage</b> (only the oil sectors have a
            defensible benchmark), <b>asset-inventory coverage</b>, and <b>recovery-evidence coverage</b>.
            Assets are counted from the inventory behind each sector: refineries from the registry the
            refining base is built from; oil logistics has no inventory layer, so it reads “not
            inventoried”, not 0.
          </p>
          {s.coverage && (
            <p style={{ fontSize: 10.5, color: "var(--text-faint)" }}>
              Events not individually enumerated in open structured sources are absent, and the
              index is correspondingly conservative.
            </p>
          )}

          <H>Attribution</H>
          <p>
            Attribution is reported, never asserted. Events drawn from the strike table are
            labelled probable, reflecting media reporting of responsibility rather than
            independent confirmation. Curated events carry a label set by hand, which has no
            test of independent confirmation behind it, so the dashboard shows every theatre
            attribution as reported, never as confirmed. The label does not enter the score.
          </p>

          <H>Scope boundary</H>
          <p>
            This models publicly reported damage to energy infrastructure, aggregated to
            administrative region. It holds no operational status for individual facilities.
            Major export pipelines carry publicly reported physical and commercial-flow status as
            dated, sourced intervals — public structural reporting, not a live feed. There is no
            vulnerability or gap assessment, and no ranking of undamaged assets. Facility
            positions are published permanent locations or administrative centroids, never
            inferred from reporting. Range-to-target data present in one upstream source is
            deliberately not ingested.
          </p>

          <H>Not modelled</H>
          <ul>
            {Object.entries(s.not_modelled).map(([k, v]) => (
              <li key={k}><strong style={{ color: "var(--text)" }}>{titleCase(k)}</strong> — {v}</li>
            ))}
          </ul>

          <H>Assumptions worth knowing</H>
          <ul>
            <li>Monitored area: Belarus, the six western Russian federal districts, the Siberian Federal District, and occupied Crimea. The headline <strong style={{ color: "var(--text)" }}>Monitored-Area ESDI</strong> covers all of these. The Far Eastern district is defined but not yet enabled.</li>
            <li>Crimea is internationally recognised as Ukraine and is under Russian occupation. It is shown as a separate unit with distinct styling and status, and it now contributes to the index through the sectors where it has qualifying events and a compatible denominator (transmission, oil logistics) — never labelled a Russian region. Inclusion in the index is an analytic choice, not a statement about sovereignty. The other occupied Ukrainian oblasts remain excluded.</li>
            <li>Transmission lines and pipelines are assigned to the region containing their midpoint, and are counted, never scored.</li>
            <li>Month-precision dates are anchored to the first of the month for decay arithmetic; the precision is preserved and shown.</li>
          </ul>

          {s.parser_warnings.length > 0 && (
            <>
              <H>Parser warnings from this build</H>
              <ul>
                {/* The warnings are the parser's own text, with ISO days; the page prints dates as a
                    reader reads them, as everywhere else in this panel. */}
                {s.parser_warnings.map((w, i) => (
                  <li key={i} style={{ color: "var(--amber)" }}>
                    {w.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (d) => fmtDate(d))}
                  </li>
                ))}
              </ul>
            </>
          )}

          <H>Sources</H>
          <ul>
            <li>Global Energy Monitor GGIT / GOIT (CC BY 4.0) — pipeline identity and route quality cross-reference. Currently a <b>provisional live export with no release identifier</b>, not a citable quarterly release.</li>
            <li>ENTSOG Transparency Platform — cross-border connection points and operators. Topology only; ENTSOG’s schematic diagram coordinates are never used as geography.</li>
            <li>Natural Earth 10m admin-1 boundaries — public domain</li>
            <li>WRI Global Power Plant Database v1.3 — CC BY 4.0</li>
            <li>OpenStreetMap via Overpass — ODbL</li>
            <li>English Wikipedia, “Deep strike campaign”, “List of oil refineries”, “2025–2026 Russian fuel crisis” — CC BY-SA 4.0</li>
            <li>Curated incident file — per-row source URLs, shown on each event</li>
          </ul>

          <p style={{ color: "var(--text-faint)", marginTop: 18, lineHeight: 1.5 }}>
            Data as at {fmtDate(s.as_of)}; the dataset is rebuilt daily (last build{" "}
            {fmtDate(localDayOf(s.build_time))}). Sources refresh at their own cadence,
            not all daily — strike reporting continuously, the power-plant and grid
            inventories rarely, CREA economic figures monthly (each shown with its own
            reporting month), and curated incidents when a sourced update is added.
          </p>
        </div>
      </div>
    </div>
  );
}

function H({ children }: { children: React.ReactNode }) {
  return (
    <div className="eyebrow" style={{ marginTop: 18, marginBottom: 5, color: "var(--accent)" }}>
      {children}
    </div>
  );
}
