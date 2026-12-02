/** The seven analytical tabs of the right-hand panel. Each is a pure function of the
 *  bundle plus the current timeline position and selection. The central map stays the
 *  primary visualization; these give it depth. */

import { useMemo, useState } from "react";
import type { Bundle, CoverageDetail, Incident, LiveDisruption, RegionSnapshot } from "../types";
import { addDays, displayName, fmtDate, fmtNum, inWindow, plural, titleCase, windowRef, withArticle } from "../data";
import { fmtIndex, fmtIndexMove, indexAt, NO_INDEX_VALUE } from "../indexText";
import {
  classMedianTitle, countText, evidenceRowLabel, fullReconstitutions, isOwnEvidenceRow, MIXED_CLASS_TITLE,
  mixedClassText, modelledMeaning, reconstitutionTitle, substantialRestorations,
} from "../recoveryCounts";
import {
  classColor, evidence, severityColor, zeroIsUnmeasured,
} from "../palette";
import { Bar, EventRow, EvidenceChip, RecoveryLine, Sparkline, TheatreRecordsNote, Tile } from "./ui";
import {
  AT_PUBLICATION, SECTOR_PARTIAL, SECTOR_UNMEASURED, UNSIZED_REASON_LATEST_ONLY, ZERO_REASON_LATEST_ONLY,
  backlogText, burdenCell, intensityCaveats,
  intensityText, recurrenceText, regionSectorReading, sectorList, zeroReasonAt,
} from "../absence";
import { NO_REPORT_LABEL, noReportMeaning } from "../statusDelay";

/** A scored sector's series with no value at this step (AB-14). */
const NO_SECTOR_VALUE = "no sector value exists for this date";

/** What a still-in-the-index count means, for this bundle's publication date and policy.
 *  `withReport` only for the monitored-area count, the one figure the build breaks down. */
function noReport(bundle: Bundle, withReport?: number | null): string {
  return noReportMeaning(bundle.snapshot.as_of, bundle.snapshot.campaign_policy, withReport);
}

export interface TabProps {
  bundle: Bundle;
  step: number;
  selected: string | null;
  currentDate: string;
  incidentsByRegion: Map<string, Incident[]>;
  visibleIncidents: Incident[];
  onSelect: (code: string | null) => void;
  onTab: (tab: string) => void;
  /** Infrastructure classes currently enabled in the left rail. Views that read rows the
   *  incident filter does not already cover (e.g. the recovery-evidence log) apply it, so every
   *  count in the panel answers the same filtered question. */
  activeClasses?: Set<string>;
}

function Block({ title, right, children }: { title: React.ReactNode; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section style={{ padding: "10px 14px 14px", borderBottom: "1px solid var(--line-soft)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 6 }}>
        <div className="eyebrow">{title}</div>
        {right}
      </div>
      {children}
    </section>
  );
}

/** Vintage caveat for any figure derived from the WRI generation census.
 *
 *  Regional `installed_mw` is the denominator behind `regional_intensity.electric_generation`,
 *  and that is where the stale census bites hardest — Moscow Oblast's regional composite is
 *  100% generation-driven, so it moves ~12% under a realistic denominator correction against
 *  ~0.03 ESDI nationally. The disclosure was originally attached only to the national figure,
 *  which is the one place the error is smallest. */
function genBasisHint(bundle: Bundle): string | undefined {
  const b = bundle.snapshot.denominator_basis?.electric_generation_mw;
  if (!b) return undefined;
  return `${b.source} — ${b.census_vintage}. ${b.known_bias ?? ""} `
    + "Regional generation intensity is computed against this base, so it carries the same "
    + "vintage limitation. The denominator audit in the project documentation gives the detail.";
}

/** A region's installed generation. Null is "no capacity figure": the census lists no plant there,
 *  which for Crimea is a gap in the census, not an absence of power plants (iteration 23, F8). */
export function installedText(mw: number | null | undefined): string {
  return mw == null ? "no capacity figure in the census" : `${mw.toLocaleString("en-GB")} MW`;
}

function KV({ k, v, hint }: { k: string; v: React.ReactNode; hint?: string }) {
  return (
    <div className="kv" title={hint}>
      <span className="k">{k}</span>
      <span className="v">{v}</span>
    </div>
  );
}

function Note({ children, warn }: { children: React.ReactNode; warn?: boolean }) {
  return <div className={`note${warn ? " warn" : ""}`}>{children}</div>;
}

/** Inline ESDI trajectory (§18-19). Shows the series only UP TO the scrubber — never "future"
 *  relative to the selected date — with the current point marked, the 90-day change, and the
 *  peak-to-date. A trend at a glance without leaving the dossier. */
function TrajectorySpark({ series, dates, step, color }: { series: readonly (number | null)[] | undefined; dates: string[]; step: number; color?: string }) {
  if (!series || series.length < 2) return null;
  const upto = series.slice(0, step + 1);
  if (upto.length < 2) return null;
  // A step with no value is not 0 (AB-14): the change then prints a dash, and the peak is taken
  // over the steps that have one.
  const now = indexAt(series, step);
  const ref = windowRef(dates, step, 90);
  const then = indexAt(series, ref.comparisonStep);
  const known = upto.filter((v): v is number => v != null);
  const peak = known.length ? Math.max(...known) : null;
  // The change is drawn in the neutral text colour, rising or falling (iteration 24, UX-09): a calm
  // colour for a fall read as repair, and most of a fall is modelled decay. The sign carries direction.
  return (
    <div style={{ padding: "10px 14px", borderBottom: "1px solid var(--line-soft)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 5 }}>
        <span className="eyebrow">ESDI trajectory</span>
        <span style={{ fontSize: 10.5, color: "var(--text-faint)" }}>{fmtDate(dates[0])} → {fmtDate(dates[step])}</span>
      </div>
      <Sparkline values={upto} markIndex={step} color={color ?? "var(--accent)"} ariaLabel="ESDI trajectory" />
      <div style={{ display: "flex", gap: 16, marginTop: 6, fontSize: 10.5, color: "var(--text-dim)" }}>
        <span title={`Weekly series: compared with ${fmtDate(ref.comparisonDate)}, ${ref.actualComparisonDays} days back.`}>
          {/* One decimal, like the peak beside it (UX-RT-06): it read "−2.52". */}
          90-day change <span className="num" style={{ color: "var(--text)" }}>{fmtIndexMove(then, now)}</span>
        </span>
        <span>peak to date <span className="num">{fmtNum(peak, 1)}</span></span>
      </div>
    </div>
  );
}

// ============================================================ WHAT CHANGED

/** §13/§23 — the trailing-window "what changed" digest. Three DELIBERATELY separate measures
 *  over the last 7 / 30 / 90 days to the scrubber: new recorded events, new restoration
 *  evidence, and the change in the exposure index. They are never merged into one number
 *  because they answer different questions and are not additive. Scopes to the selected region
 *  when one is chosen, otherwise the whole monitored area. */
export function WhatChangedTab(p: TabProps) {
  const { bundle, step, selected, currentDate, onTab } = p;
  const [win, setWin] = useState<number>(30);
  const dates = bundle.national.dates;
  // Every window is a half-open interval (windowStart, currentDate] anchored on the SCRUBBER,
  // never on wall-clock now — so scrubbing into history shows that week's picture and nothing
  // dated after it can appear.
  const windowStart = addDays(currentDate, -win);
  const ref = windowRef(dates, step, win);
  const scope = selected ? bundle.snapshot.regions[selected] : null;
  const regionName = (code: string | null | undefined) =>
    (code && bundle.snapshot.regions[code]?.name) || undefined;

  // Reads the FILTERED incident set, like every other view — otherwise filtering the rail to
  // refineries would still report substation events here and the number would contradict the
  // map, the ribbon and the Recent tab.
  const newEvents = useMemo(
    () => inWindow(p.visibleIncidents, (i) => i.date, windowStart, currentDate,
                   (i) => !selected || i.region_code === selected)
      .sort((a, b) => b.date.localeCompare(a.date)),
    [p.visibleIncidents, windowStart, currentDate, selected],
  );

  // Recovery evidence comes from the COMPLETE recovery_events log, never live_disruptions:
  // that array holds only facilities still carrying disruption weight (and is truncated), so a
  // fully-restored facility is absent from it by construction — which would silently undercount
  // exactly the restorations this panel exists to surface.
  const newRecovery = useMemo(
    () => inWindow(
      bundle.snapshot.recovery_events ?? [], (e) => e.evidence_date, windowStart, currentDate,
      (e) => isOwnEvidenceRow(e) && (!selected || e.region_code === selected)
        && (!p.activeClasses || !e.asset_class || p.activeClasses.has(e.asset_class)),
    ).sort((a, b) => b.evidence_date.localeCompare(a.evidence_date)),
    [bundle.snapshot.recovery_events, windowStart, currentDate, selected, p.activeClasses],
  );
  const measuredDurations = newRecovery.filter((e) => e.counts_toward_observed_episodes).length;

  const series = selected ? bundle.regional.regions[selected]?.esdi : bundle.national.esdi;
  // Null, never 0, where the series has no value (AB-14): the level prints a dash, the change too.
  const esdiNow = indexAt(series, step);
  const esdiThen = indexAt(series, ref.comparisonStep);

  return (
    <>
      <Block
        title="What changed"
        right={
          <div className="seg">
            {[7, 30, 90].map((w) => (
              <button key={w} className={`seg-btn${win === w ? " on" : ""}`} onClick={() => setWin(w)}>
                {w}d
              </button>
            ))}
          </div>
        }
      >
        <Note>
          Three independent measures over the {win} days to {fmtDate(currentDate)}
          {scope ? ` in ${scope.name}` : " across the monitored area"}. Shown separately on
          purpose: a new event, a new restoration, and a change in the exposure index are
          different things and never sum. Everything is anchored on the timeline position, so
          nothing dated after {fmtDate(currentDate)} appears.
        </Note>
      </Block>

      <Block title="New recorded events" right={<span className="num" style={{ fontSize: 15 }}>{newEvents.length}</span>}>
        {newEvents.length === 0 ? (
          <Note>No events recorded in this window.</Note>
        ) : (
          <>
            {newEvents.slice(0, 6).map((i) => (
              <EventRow key={i.incident_id} incident={i} showRegion={!selected} regionName={regionName(i.region_code)} />
            ))}
            {newEvents.length > 6 && (
              <button className="linklike" onClick={() => onTab("Recent")}>
                +{newEvents.length - 6} more — open the Recent tab
              </button>
            )}
            <TheatreRecordsNote />
          </>
        )}
      </Block>

      <Block
        title="New restoration evidence"
        right={
          <span className="num" style={{ fontSize: 15, color: "var(--green)" }}>
            {bundle.snapshot.recovery_events ? newRecovery.length : "—"}
          </span>
        }
      >
        {/* "Unavailable" and "none" are different states and must not look alike (modelling rule
            7). A CDN edge can briefly serve a payload predating recovery_events during a deploy;
            reporting that as zero restorations would be a confident wrong answer. */}
        {!bundle.snapshot.recovery_events ? (
          <Note warn>
            Restoration evidence is unavailable in this version of the data — not zero. Reload in a moment;
            if it persists the dataset predates the recovery-evidence log.
          </Note>
        ) : newRecovery.length === 0 ? (
          <Note>No restoration evidence dated in this window. Absence of evidence is not restoration.</Note>
        ) : (
          <>
            {newRecovery.slice(0, 6).map((e, i) => (
              <div key={`${e.episode_id}:${e.evidence_date_kind}`}
                   style={{ padding: "6px 0", borderBottom: i < Math.min(6, newRecovery.length) - 1 ? "1px solid var(--line-soft)" : undefined }}>
                <div className="event-top">
                  <span className="event-name">{displayName(e.asset_name) || titleCase(e.asset_class ?? "facility")}</span>
                  <span className="num" style={{ fontSize: 11, color: "var(--text-dim)", whiteSpace: "nowrap" }}>{fmtDate(e.evidence_date)}</span>
                </div>
                <div className="event-meta">
                  {/* A partial restart is not a full restoration, and a substantial restoration is
                      not full reconstitution; the row says which claim the source made. */}
                  <span className="tag">{evidenceRowLabel(e)}</span>
                  {e.evidence_family && <span className="tag">{titleCase(e.evidence_family)}</span>}
                  <EvidenceChip kind={e.scoring_evidence_kind} />
                  {e.counts_toward_observed_episodes && e.observed_days != null && (
                    <span className="tag">{fmtNum(e.observed_days, 0)} d to restore</span>
                  )}
                  {!selected && e.region_code && <span className="tag">{regionName(e.region_code)}</span>}
                </div>
                {e.what_source_establishes && (
                  <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4, lineHeight: 1.45 }}>
                    {e.what_source_establishes}
                  </div>
                )}
                {e.sources.length > 0 && (
                  <div className="src-list">
                    {e.sources.slice(0, 2).map((s, n) => (
                      <a key={n} href={s.url} target="_blank" rel="noreferrer noopener">↗ source</a>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {newRecovery.length > 6 && (
              <button className="linklike" onClick={() => onTab("Reconstitution")}>
                +{newRecovery.length - 6} more — open the Recovery tab
              </button>
            )}
            <Note>
              {measuredDurations === newRecovery.length
                ? `All ${newRecovery.length === 1 ? "of this is" : "of these are"} a measured restoration duration.`
                : `${measuredDurations} of ${plural(newRecovery.length, "row")} ${measuredDurations === 1 ? "is" : "are"} a measured restoration duration; the rest are dated evidence without a usable duration.`}
            </Note>
          </>
        )}
      </Block>

      <Block title="Change in exposure index (ESDI)">
        {/* At the headline's one decimal, levels and change alike (UX-RT-06). */}
        <KV k={scope ? `${scope.name} — now` : "Monitored area — now"} v={<span className="num">{fmtIndex(esdiNow)}</span>} />
        <KV
          k={`Compared with ${fmtDate(ref.comparisonDate)}`}
          v={<span className="num">{fmtIndex(esdiThen)}</span>}
          hint={`The index series is weekly, so the nearest earlier step to ${win} days back is used.`}
        />
        <KV k="Change over the window" v={<span className="num" style={{ color: "var(--text)" }}>{fmtIndexMove(esdiThen, esdiNow)}</span>} />
        <Note>
          {/* Never assert an exact 30/90-day observation when the weekly series resolved to a
              different span — say the real one. */}
          Actual comparison span: <b>{ref.actualComparisonDays} days</b> (asked for {win}).
          {ref.truncatedBySeriesStart && " The series begins less than a full window before this date."}
        </Note>
        <Note>
          A modelled change in the exposure index — driven by new events and by recovery
          decay — not a measure of observed physical damage. On the map, the “Change in ESDI”
          choropleth shows this per region (blue = fell, red = rose).
        </Note>
      </Block>
    </>
  );
}

// ============================================================ OVERVIEW

export function OverviewTab(p: TabProps) {
  const { bundle, step, selected, currentDate, incidentsByRegion, onSelect } = p;
  const region = selected ? bundle.snapshot.regions[selected] : null;
  // A region's zero reason is computed for the publication date, so it is shown only there.
  const atLatest = step === bundle.national.dates.length - 1;

  if (!region) {
    const read = Object.values(bundle.snapshot.regions)
      .map((r) => ({ r, value: indexAt(bundle.regional.regions[r.code]?.esdi, step) }));
    const hasEvents = (code: string) => (incidentsByRegion.get(code)?.length ?? 0) > 0;
    // Only an affected region WITH a value is ranked. One with no value at this step used to sort
    // and draw as 0.0 (AB-14); it is named under the list instead, unranked.
    const ranked = read
      .filter((x): x is { r: RegionSnapshot; value: number } => x.value != null && (x.value > 0 || hasEvents(x.r.code)))
      .sort((a, b) => b.value - a.value)
      .slice(0, 12);
    const unvalued = read.filter((x) => x.value == null && hasEvents(x.r.code)).map((x) => x.r.name).sort();
    return (
      <div className="tab-body">
        <TrajectorySpark series={bundle.national.esdi} dates={bundle.national.dates} step={step} />
        <Block title="Monitored-area picture">
          <KV k="Disruption exposure (ESDI)" v={fmtIndex(bundle.national.esdi[step])} />
          <KV k="Events to date" v={p.visibleIncidents.length} />
          {/* Timeline-linked count above, as-at-build count below: without the marker the pair
              reads as impossible when scrubbed into history (18 events, 52 impaired). */}
          <KV
            k={NO_REPORT_LABEL}
            v={<>{bundle.snapshot.recovery_stats.unresolved_count}<span style={{ color: "var(--amber)", fontSize: 10 }}> · not timeline-linked</span></>}
            hint={`Counted at the publication date; it does not follow the timeline. ${noReport(bundle, bundle.snapshot.recovery_stats.unresolved_with_recovery_report)}`}
          />
          <KV k="Refining base tracked" v={`${fmtNum(bundle.snapshot.denominators.refining_mtpa, 0)} MTPA`} />
        </Block>
        <Block title="Most affected regions" right={<button className="ghost" style={{ padding: "1px 6px", fontSize: 10 }} onClick={() => p.onTab("Rankings")}>rankings ›</button>}>
          {ranked.length === 0 && unvalued.length === 0 && <div className="empty">No recorded disruption at this point in the timeline.</div>}
          {ranked.map(({ r, value }) => (
            <RegionMini key={r.code} region={r} value={value} count={incidentsByRegion.get(r.code)?.length ?? 0} onSelect={onSelect} atLatest={atLatest} />
          ))}
          {unvalued.length > 0 && <UnrankedNote names={unvalued} why={NO_INDEX_VALUE} />}
        </Block>
      </div>
    );
  }

  // Null, never 0, where the series has no value at this step (AB-14): the headline prints a dash
  // and says why, in the faint colour, with no meter.
  const esdiNow = indexAt(bundle.regional.regions[region.code]?.esdi, step);
  const esdiColor = region.analytic_scope !== "aoi" ? "var(--violet)" : esdiNow == null ? "var(--text-faint)" : severityColor(esdiNow);
  const regionIncidents = incidentsByRegion.get(region.code) ?? [];
  // The 32px headline read a bare 0.00 in severity colour for nine regions with live disruption
  // the index cannot size (iteration 24, AB-03). Same short reason as the map and the rankings.
  const zeroWhy = zeroReasonAt(esdiNow, region.zero_basis, atLatest);
  const zeroElsewhen = !atLatest && esdiNow === 0 && regionIncidents.length > 0;
  const intensity = intensityCaveats(region.regional_intensity);
  // Occupied-territory treatment is independent of index inclusion: Crimea is now IN the
  // Monitored-Area index but keeps its distinct violet styling and sovereignty banner.
  const isOccupied = region.analytic_scope !== "aoi";
  return (
    <div className="tab-body">
      {isOccupied && (
        <div className="context-banner">
          <div className="eyebrow" style={{ color: "var(--violet)" }}>Occupied territory — in the index, shown separately</div>
          <div style={{ fontSize: 11.5, marginTop: 4, lineHeight: 1.5 }}>
            <strong>Sovereignty:</strong> {region.sovereignty}<br />
            <strong>De-facto control:</strong> {region.de_facto_control}
          </div>
          {region.status_note && (
            <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 5, lineHeight: 1.45 }}>{region.status_note}</div>
          )}
        </div>
      )}
      <div style={{ padding: "12px 14px", borderBottom: "1px solid var(--line-soft)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div className="num" style={{ fontSize: 32, color: esdiColor }}>{fmtIndex(esdiNow)}</div>
          <div>
            <div className="eyebrow">Disruption exposure{isOccupied && " · occupied"}</div>
            <div style={{ fontSize: 11, color: "var(--text-dim)" }}>as at {fmtDate(currentDate)}</div>
          </div>
        </div>
        {esdiNow == null && (
          <div className="no-index-value" style={{ fontSize: 10.5, marginTop: 4, lineHeight: 1.4, color: "var(--text-faint)" }}>
            —: {NO_INDEX_VALUE}, not zero.
          </div>
        )}
        {zeroWhy && (
          <div className="zero-why" style={{
            fontSize: 10.5, marginTop: 4, lineHeight: 1.4,
            color: zeroIsUnmeasured(region.zero_basis) ? "var(--amber)" : "var(--text-faint)",
          }}>
            0.00: {zeroWhy}.
          </div>
        )}
        {zeroElsewhen && (
          <div className="zero-why" style={{ fontSize: 10.5, marginTop: 4, lineHeight: 1.4, color: "var(--text-faint)" }}>
            0.00 at this date: {ZERO_REASON_LATEST_ONLY}.
          </div>
        )}
        <div className="meter">{esdiNow != null && <i style={{ width: `${Math.min(100, esdiNow * 4)}%`, background: esdiColor }} />}</div>
      </div>

      <TrajectorySpark
        series={bundle.regional.regions[region.code]?.esdi}
        dates={bundle.national.dates}
        step={step}
        color={esdiColor}
      />

      <Block title="Recorded activity">
        <KV k="Events to date" v={regionIncidents.length} hint="follows the timeline date" />
        {/* The rows below are counted at the publication date and do not follow the scrubber;
            unmarked, "0 events to date" beside "2 with no report" read as a contradiction (UX
            red team, it. 16). One note under the block says so, not a marker on every row: a
            marker repeated on every recovery figure read as "these facilities, now" (it. 21). */}
        <KV k="Facilities with a reported disruption" v={region.struck_facility_count} />
        <KV k={NO_REPORT_LABEL} v={region.unresolved_count} hint={noReport(bundle)} />
        <KV k="Modelled reconstitution backlog" v={backlogText(region.reconstitution_backlog_days, region.past_modelled_horizon_count)} hint="an assumed repair time per facility type, minus the days since each disruption, summed over facilities still in the index with no full-restoration report by the cut-off; an assumption, not a report of any facility" />
        <div className="no-report-note" style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 4, lineHeight: 1.45 }}>
          The last three rows are counted at the publication date, not the timeline date. {noReport(bundle)}
        </div>
      </Block>

      <Block title="Regional intensity vs national contribution">
        <KV k="Contribution to national exposure" v={fmtIndex(esdiNow)} hint="follows the timeline date; this region's share of the national disrupted-capacity exposure" />
        {/* Intensity is worked out once, for the publication date, and does not follow the
            scrubber. Unmarked beside a timeline-linked row it read as a figure for the scrubbed
            date, and its "disruption reported at a facility with no capacity figure" caveat was
            stated at dates before that disruption happened (iteration 24 review, after AB-07). */}
        <KV
          k="Regional disruption intensity"
          v={atLatest
            ? intensityText(region.regional_intensity)
            : <>{intensityText(region.regional_intensity)}<span style={{ color: "var(--amber)", fontSize: 10 }}> · {AT_PUBLICATION}</span></>}
          hint="disruption vs the region's own tracked base (generation + transmission); counted at the publication date, not the timeline date"
        />
        {intensity.noBase.length > 0 && (
          <div style={{ fontSize: 10, color: "var(--amber)", marginTop: 4 }}>
            No regional denominator for {sectorList(intensity.noBase)} — excluded from intensity, not counted as zero.
          </div>
        )}
        {atLatest && intensity.unsized.length > 0 && (
          <div style={{ fontSize: 10, color: "var(--amber)", marginTop: 4 }}>
            Disruption reported in {sectorList(intensity.unsized)} at a facility with no capacity figure — not measured, not counted as zero.
          </div>
        )}
        {!atLatest && intensity.unsized.length > 0 && (
          <div className="unsized-elsewhen" style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 4 }}>
            {UNSIZED_REASON_LATEST_ONLY}.
          </div>
        )}
      </Block>

      <Block title="Network & sectors" right={<button className="ghost" style={{ padding: "1px 6px", fontSize: 10 }} onClick={() => p.onTab("Effects")}>effects ›</button>}>
        <KV
          k="Installed generation"
          v={installedText(region.installed_mw)}
          hint={genBasisHint(bundle)}
        />
        <KV k="Tracked substations (≥220 kV)" v={region.tracked_substations} />
        <KV k="Tracked HV lines (≥330 kV)" v={region.tracked_transmission_lines} />
        <KV k="Transmission burden" v={fmtNum(region.effects.transmission_burden, 2)} hint="weighted burden of recently-disrupted transmission facilities (not % offline)" />
        <KV k="Recurrence" v={recurrenceText(region.effects.recurrence)} hint="recorded events per facility with a recorded disruption; none where nothing was struck" />
      </Block>

      <Block title={`Events (${regionIncidents.length})`}>
        <div style={{ margin: "0 -14px" }}>
          {regionIncidents.length === 0 && <div className="empty">No events recorded here up to {fmtDate(currentDate)}.</div>}
          {[...regionIncidents].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 40).map((i) => (
            <EventRow key={i.incident_id} incident={i} />
          ))}
        </div>
        {regionIncidents.length > 0 && <TheatreRecordsNote />}
      </Block>
    </div>
  );
}

/** The affected regions a ranking leaves out because they have no value for it, and why. Named,
 *  not dropped silently: no value is not "nothing happened" (AB-14). */
function UnrankedNote({ names, why }: { names: string[]; why: string }) {
  return (
    <div className="unranked-note" style={{ fontSize: 10.5, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
      Not ranked, {why}: {names.join(", ")}. They have recorded events; no value is not zero.
    </div>
  );
}

/** A region left out of a ranking, by name, with the intensity gap it has where that is the
 *  measure (the caveats an intensity row carried when unmeasured rows were still listed). */
function unrankedName(r: RegionSnapshot, metricKey: string): string {
  if (metricKey !== "intensity") return r.name;
  const { noBase, unsized } = intensityCaveats(r.regional_intensity);
  if (unsized.length > 0) return `${r.name} (no capacity figure for the disrupted facility: ${sectorList(unsized)})`;
  if (noBase.length > 0) return `${r.name} (no regional base: ${sectorList(noBase)})`;
  return r.name;
}

function RegionMini({ region, value, count, onSelect, atLatest }: {
  region: RegionSnapshot; value: number; count: number; onSelect: (c: string) => void; atLatest: boolean;
}) {
  // "Moscow · 4 events · Central ... 0.0" read as a region looked at and found quiet; the row is
  // in this list because it has events, so its zero needs its reason (iteration 24, AB-03).
  const why = zeroReasonAt(value, region.zero_basis, atLatest);
  return (
    <div className="kv" style={{ cursor: "pointer", alignItems: "center" }} onClick={() => onSelect(region.code)}>
      <span className="k" style={{ flex: 1 }}>
        {region.name}
        <span style={{ color: "var(--text-faint)", fontSize: 10.5 }}> · {plural(count, "event")} · {region.district}</span>
        {why && (
          <span className="zero-why" style={{
            display: "block", fontSize: 10, lineHeight: 1.35,
            color: zeroIsUnmeasured(region.zero_basis) ? "var(--amber)" : "var(--text-faint)",
          }}>0.00: {why}</span>
        )}
      </span>
      <span style={{ width: 62 }}>
        <span className="meter" style={{ marginTop: 0 }}>
          <i style={{ width: `${Math.min(100, value * 12)}%`, background: severityColor(value) }} />
        </span>
      </span>
      <span className="v" style={{ width: 40, textAlign: "right" }}>{fmtNum(value, 1)}</span>
    </div>
  );
}

// ============================================================ RANKINGS

interface Metric {
  key: string;
  label: string;
  desc: string;
  /** Null where the region has no value for this metric (it cannot be measured), never 0. */
  value: (code: string, ctx: RankCtx) => number | null;
  /** Why a region has no value for this metric, for the note naming the regions left unranked. */
  absent?: string;
  fmt?: (v: number) => string;
  current?: boolean; // counted at the publication date rather than the timeline position
  noReport?: boolean; // a "no restoration report" figure: the status-delay meaning follows it
}

export interface RankCtx {
  bundle: Bundle;
  step: number;
  incidentsByRegion: Map<string, Incident[]>;
  currentDate: string;
}

const RANK_METRICS: Metric[] = [
  {
    key: "exposure",
    label: "Contribution to National Exposure",
    desc: "This region's share of the NATIONAL disrupted-capacity exposure, evidence- and recency-weighted. A large region can rank high without being intensely disrupted itself. NOT measured capacity loss.",
    // Null where the series has no value at this step; it used to rank as 0.0 (AB-14).
    value: (code, c) => indexAt(c.bundle.regional.regions[code]?.esdi, c.step),
    absent: NO_INDEX_VALUE,
    fmt: (v) => fmtNum(v, 1),
  },
  {
    key: "intensity",
    label: "Regional Disruption Intensity",
    desc: "Disruption relative to the REGION's OWN tracked base (generation MW + transmission burden). Refining/oil-logistics have no regional denominator and are excluded, shown as 'missing' — never counted as zero. Counted at the publication date.",
    // Null when the region has no measurable intensity: no regional base, or a struck facility
    // with no capacity figure. It used to rank as 0.0 (iteration 24, AB-02).
    value: (code, c) => c.bundle.snapshot.regions[code]?.regional_intensity?.composite ?? null,
    absent: "not measured",
    fmt: (v) => fmtNum(v, 1),
    current: true,
  },
  {
    key: "unresolved",
    label: NO_REPORT_LABEL,
    desc: "A model count: facilities whose modelled exposure is still above the index's cut-off and that no full-restoration report has closed.",
    value: (code, c) => c.bundle.snapshot.regions[code]?.unresolved_count ?? 0,
    current: true,
    noReport: true,
  },
  {
    key: "backlog",
    label: "Modelled reconstitution backlog (days)",
    desc: "An assumed repair time per facility type (or a sourced estimate where one exists), minus the days since each disruption, summed over the region's facilities still in the index with no full-restoration report by the cut-off. An assumption, not a report of any facility.",
    value: (code, c) => c.bundle.snapshot.regions[code]?.reconstitution_backlog_days ?? 0,
    current: true,
    noReport: true,
  },
  {
    key: "recent",
    label: "Recent activity (90 days)",
    desc: "Count of recorded events in the 90 days up to the selected date. A recency signal, not a severity measure.",
    value: (code, c) => {
      const cutoff = shift(c.currentDate, -90);
      return (c.incidentsByRegion.get(code) ?? []).filter((i) => i.date > cutoff).length;
    },
  },
  {
    key: "cumulative",
    label: "Cumulative events",
    desc: "Total recorded events in the region up to the selected date.",
    value: (code, c) => (c.incidentsByRegion.get(code) ?? []).length,
  },
  {
    key: "recurrence",
    label: "Recurrence (events / facility)",
    desc: "Mean recorded events per affected facility — how repeatedly the region's sites are hit.",
    value: (code, c) => {
      const inc = c.incidentsByRegion.get(code) ?? [];
      const fac = new Set(inc.map((i) => i.asset_id)).size;
      return fac ? inc.length / fac : 0;
    },
    fmt: (v) => fmtNum(v, 2),
  },
  {
    key: "confidence",
    label: "Data coverage / confidence",
    desc: "Share of the region's events sourced at 'confirmed' or 'probable'. A high value means well-corroborated reporting, NOT necessarily more disruption.",
    value: (code, c) => {
      const inc = c.incidentsByRegion.get(code) ?? [];
      if (!inc.length) return 0;
      const strong = inc.filter((i) => i.confidence === "confirmed" || i.confidence === "probable").length;
      return (strong / inc.length) * 100;
    },
    fmt: (v) => `${fmtNum(v, 0)}%`,
  },
];

function shift(date: string, days: number): string {
  const d = new Date(date + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** One metric's ranking, and the affected regions it leaves out.
 *
 *  Only regions that have actually been affected are ever ranked; undamaged infrastructure never
 *  is. And only a region WITH a value is ranked (AB-14). A region with no value for the metric
 *  (no measurable intensity, no index value at this step) used to be listed after the measured
 *  ones with a rank number of its own, and before iteration 24 ranked as 0.0. It is now returned
 *  apart, by name, for the note under the list: unranked, and not silently dropped either. */
export function rankRegions(metricKey: string, ctx: RankCtx, desc: boolean):
  { rows: { r: RegionSnapshot; value: number }[]; unranked: RegionSnapshot[] } {
  const metric = RANK_METRICS.find((m) => m.key === metricKey)!;
  const read = Object.values(ctx.bundle.snapshot.regions).map((r) => ({ r, value: metric.value(r.code, ctx) }));
  const hasEvents = (code: string) => (ctx.incidentsByRegion.get(code)?.length ?? 0) > 0;
  const rows = read
    .filter((x): x is { r: RegionSnapshot; value: number } => x.value != null && (x.value > 0 || hasEvents(x.r.code)))
    .sort((a, b) => (desc ? b.value - a.value : a.value - b.value))
    .slice(0, 40);
  const unranked = read.filter((x) => x.value == null && hasEvents(x.r.code)).map((x) => x.r)
    .sort((a, b) => a.name.localeCompare(b.name));
  return { rows, unranked };
}

export function RankingsTab(p: TabProps) {
  const [metricKey, setMetricKey] = useState("exposure");
  const [desc, setDesc] = useState(true);
  const [view, setView] = useState<"ranked" | "burden">("ranked");
  const metric = RANK_METRICS.find((m) => m.key === metricKey)!;
  const ctx: RankCtx = { bundle: p.bundle, step: p.step, incidentsByRegion: p.incidentsByRegion, currentDate: p.currentDate };

  const atLatest = p.step === p.bundle.national.dates.length - 1;
  const { rows, unranked } = useMemo(() => rankRegions(metricKey, ctx, desc),
    [metricKey, desc, p.step, p.incidentsByRegion]);

  const max = Math.max(1, ...rows.map((x) => x.value));

  if (view === "burden") return <ActiveBurdenTable p={p} onBack={() => setView("ranked")} />;

  return (
    <div className="tab-body">
      <div className="ranking-picker">
        <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 6 }}>
          <button className="ghost" aria-pressed={true}>Ranked</button>
          <button className="ghost" onClick={() => setView("burden")} title="Time since each region's disruptions still in the index with no full-restoration report by the cut-off, in columns">Time since disruption ›</button>
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <select className="ghost" value={metricKey} onChange={(e) => setMetricKey(e.target.value)}>
            {RANK_METRICS.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
          </select>
          <button className="ghost" onClick={() => setDesc((d) => !d)} title="Toggle order" style={{ flex: "none" }}>
            {desc ? "▼ high→low" : "▲ low→high"}
          </button>
        </div>
        <div className="ranking-desc">
          {metric.desc}
          {metric.current && <strong style={{ color: "var(--amber)" }}> (counted at the publication date, not timeline-linked)</strong>}
          {metric.noReport && <> {noReport(p.bundle)}</>}
        </div>
      </div>

      {rows.length === 0 && unranked.length === 0 && <div className="empty">No affected regions to rank at this point in the timeline.</div>}
      {rows.map((x, i) => (
        <div
          key={x.r.code}
          className="rank"
          data-selected={x.r.code === p.selected}
          onClick={() => p.onSelect(x.r.code === p.selected ? null : x.r.code)}
        >
          <span className="rank-idx">{i + 1}</span>
          <span>
            <div className="rank-name">
              {x.r.name}
              {x.r.analytic_scope !== "aoi" && <span className="tag context" style={{ marginLeft: 6 }}>occupied</span>}
            </div>
            <div className="rank-sub">
              {x.r.district} · {x.r.incident_count} events
              {/* A ranked region sitting at 0.00 is in the list because it HAS recorded
                  disruption — so the zero needs a reason beside it, or the row reads as a
                  region that was looked at and found fine. */}
              {/* zero_basis explains the EXPOSURE zero at the publication date only: not an
                  intensity or a count, and not an earlier timeline step (AB-07). */}
              {metricKey === "exposure" && zeroReasonAt(x.value, x.r.zero_basis, atLatest) && (
                <span style={{
                  color: zeroIsUnmeasured(x.r.zero_basis) ? "var(--amber)" : "var(--text-faint)",
                }}> · 0.00: {zeroReasonAt(x.value, x.r.zero_basis, atLatest)}</span>
              )}
              {metricKey === "intensity" && intensityCaveats(x.r.regional_intensity).noBase.length > 0 && (
                <span style={{ color: "var(--amber)" }}> · no regional base: {sectorList(intensityCaveats(x.r.regional_intensity).noBase)}</span>
              )}
              {metricKey === "intensity" && intensityCaveats(x.r.regional_intensity).unsized.length > 0 && (
                <span style={{ color: "var(--amber)" }}> · no capacity figure for the disrupted facility: {sectorList(intensityCaveats(x.r.regional_intensity).unsized)}</span>
              )}
            </div>
            <div className="rank-bar"><i style={{ width: `${(x.value / max) * 100}%`, background: metricKey === "confidence" ? "var(--accent)" : severityColor(metricKey === "exposure" || metricKey === "intensity" ? x.value : Math.min(12, x.value)) }} /></div>
          </span>
          <span className="rank-val">{(metric.fmt ?? ((v) => String(Math.round(v))))(x.value)}</span>
        </div>
      ))}
      {unranked.length > 0 && (
        <UnrankedNote names={unranked.map((r) => unrankedName(r, metricKey))} why={metric.absent ?? "no value for this measure"} />
      )}
      <Note>Rankings only ever include regions with recorded disruption. Undamaged infrastructure is never ranked, and no ranking represents target value. "Contribution to National Exposure" and "Regional Intensity" answer different questions — a big region can top the first without topping the second.</Note>
    </div>
  );
}

/** Time since disruption: a transparent sortable table (columns, not a composite) of each
 *  region's disruptions still in the index with no full-restoration report by the status cut-off. It was
 *  "Active burden ... right now", which a first-time reader took for a list of facilities down
 *  today (iteration 21); during the campaign a recent restoration is not yet used. */
function ActiveBurdenTable({ p, onBack }: { p: TabProps; onBack: () => void }) {
  // A column value is null only where it has none (no ages to take a median of); a measured 0
  // stays 0. The table used to print `value || "—"`, so a modelled backlog of 0 days read as the
  // dash the product uses for unknown (iteration 24, AB-10).
  type Col = { key: string; label: string; get: (r: RegionSnapshot) => number | null };
  const cols: Col[] = [
    { key: "unresolved_count", label: "Still in index", get: (r) => r.unresolved_count },
    { key: "oldest_unresolved_days", label: "Days since, oldest", get: (r) => r.oldest_unresolved_days },
    { key: "median_unresolved_age_days", label: "Days since, median", get: (r) => r.median_unresolved_age_days },
    { key: "reconstitution_backlog_days", label: "Modelled backlog (d)", get: (r) => r.reconstitution_backlog_days },
  ];
  const [sortKey, setSortKey] = useState("unresolved_count");
  const active = cols.find((c) => c.key === sortKey)!;
  const rows = Object.values(p.bundle.snapshot.regions)
    .filter((r) => r.unresolved_count > 0)
    .sort((a, b) => {
      const va = active.get(a), vb = active.get(b);
      if (va == null || vb == null) return (va == null ? 1 : 0) - (vb == null ? 1 : 0);
      return vb - va;
    })
    .slice(0, 40);

  return (
    <div className="tab-body">
      <div className="ranking-picker">
        <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 6 }}>
          <button className="ghost" onClick={onBack}>‹ Ranked</button>
          <button className="ghost" aria-pressed={true}>Time since disruption</button>
        </div>
        <div className="ranking-desc">
          Per region: how many disruptions are still in the index with no full-restoration report by the cut-off,
          and how many days have passed since them. Click a column to sort; click a region to
          select it. No hidden composite. {noReport(p.bundle)}
        </div>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table className="burden-table">
          <thead>
            <tr>
              <th style={{ textAlign: "left" }}>Region</th>
              {cols.map((c) => (
                <th key={c.key} onClick={() => setSortKey(c.key)}
                    aria-sort={sortKey === c.key ? "descending" : undefined}>
                  {c.label}{sortKey === c.key ? " ▼" : ""}
                </th>
              ))}
              <th style={{ textAlign: "left" }}>Sectors</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.code} onClick={() => p.onSelect(r.code)} className={r.code === p.selected ? "sel" : ""}>
                <td style={{ textAlign: "left" }}>
                  {r.name}{r.analytic_scope !== "aoi" && <span className="tag context" style={{ marginLeft: 5 }}>UA</span>}
                </td>
                {cols.map((c) => (
                  <td key={c.key} className="num"
                      title={c.key === "reconstitution_backlog_days" && (r.past_modelled_horizon_count ?? 0) > 0
                        ? backlogText(r.reconstitution_backlog_days, r.past_modelled_horizon_count) : undefined}>
                    {burdenCell(c.get(r))}
                    {c.key === "reconstitution_backlog_days" && (r.past_modelled_horizon_count ?? 0) > 0 && (
                      <span style={{ color: "var(--amber)", fontSize: 9.5 }}> · {r.past_modelled_horizon_count} past</span>
                    )}
                  </td>
                ))}
                <td style={{ textAlign: "left", color: "var(--text-dim)", fontSize: 10 }}>
                  {r.affected_sectors.map((s) => titleCase(s).replace("Electric ", "")).join(", ") || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && <div className="empty">No disruption is still in the index without a full-restoration report by the cut-off.</div>}
      <Note>Days are counted from the reported disruption to the publication date. Modelled backlog = an assumed repair time per facility type (or a sourced estimate) minus those days, summed. A facility past its assumed repair time adds 0 days but is still counted; “N past” marks those. A transparent view, not a score, and not the current state of any facility.</Note>
    </div>
  );
}

// ============================================================ RECENT

export function RecentTab(p: TabProps) {
  const recoveryByAsset = useMemo(
    () => new Map(p.bundle.snapshot.live_disruptions.map((d) => [d.asset_id, d])),
    [p.bundle.snapshot.live_disruptions],
  );
  const regionName = (code: string | null) => (code ? p.bundle.snapshot.regions[code]?.name : null);
  // The taxonomy's own label ("Oil pipeline"), not the key title-cased ("Pipeline Oil").
  const classLabel = (cls: string | null) =>
    (cls ? p.bundle.taxonomy.asset_classes[cls] : null) ?? titleCase(cls ?? "facility");

  const recent = useMemo(() => {
    const pool = p.selected
      ? p.visibleIncidents.filter((i) => i.region_code === p.selected)
      : p.visibleIncidents;
    return [...pool].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 10);
  }, [p.visibleIncidents, p.selected]);

  const isOccupiedRegion = (code: string | null) =>
    code ? p.bundle.snapshot.regions[code]?.analytic_scope !== "aoi" : false;

  return (
    <div className="tab-body">
      <div className="section-head" style={{ position: "static" }}>
        <h2 style={{ fontSize: 12 }}>Top 10 most recent</h2>
        <div style={{ display: "flex", gap: 5 }}>
          <button className="ghost" aria-pressed={!p.selected} onClick={() => p.onSelect(null)}>National</button>
          {p.selected && (
            <button className="ghost" aria-pressed={true}>
              {p.bundle.snapshot.regions[p.selected]?.name ?? "Region"}
            </button>
          )}
        </div>
      </div>
      {recent.length === 0 && <div className="empty">No events match the current filters and timeline position.</div>}
      {recent.map((i) => {
        const live = recoveryByAsset.get(i.asset_id);
        return (
          <div key={i.incident_id} className="rc" onClick={() => i.region_code && p.onSelect(i.region_code)}>
            <div className="rc-head">
              <span className="rc-title">{i.asset_name ?? "Unnamed facility"}</span>
              <span className="num" style={{ fontSize: 11, color: "var(--text-dim)" }}>{fmtDate(i.date)}</span>
            </div>
            <div className="rc-region">{regionName(i.region_code) ?? "—"} · {classLabel(i.asset_class)}</div>
            <div className="rc-meta">
              <span className="tag" style={{ color: classColor(i.asset_class), borderColor: "var(--line)" }}>{titleCase(i.cause)}</span>
              <span className={`tag ${i.confidence}`}>{i.confidence}</span>
              {isOccupiedRegion(i.region_code) && <span className="tag context">Ukraine · occupied</span>}
              {i.conflicting_reports && <span className="tag conflict">sources conflict</span>}
              {live && live.event_count > 1 && (
                <span className="tag repeat" title={`This facility has ${live.event_count} recorded disruption events in the corpus, not one.`}>
                  {live.event_count} recorded events
                </span>
              )}
            </div>
            <div className="rc-summary">{summarise(i, regionName(i.region_code), classLabel(i.asset_class))}</div>
            {live && <RecoveryLine r={live.recovery} />}
            {i.sources.length > 0 && (
              <div className="src-list" style={{ marginTop: 6 }}>
                {i.sources.slice(0, 2).map((s, n) => (
                  <a key={n} href={s.url} target="_blank" rel="noreferrer noopener">↗ {s.publisher || hostname(s.url)}</a>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <Note>Each summary is built the same way from the record's own fields (facility type, place, date, cause); nothing is added that the record does not hold. Each recovery line says whether it is observed, estimated or modelled.</Note>
    </div>
  );
}

/** Deterministic one-line summary from structured fields. No generative prose. */
function summarise(i: Incident, region: string | null, classLabel: string): string {
  const cause = {
    kinetic_strike: "Reported kinetic strike",
    sabotage: "Reported sabotage",
    cyber: "Reported cyber incident",
    technical: "Technical incident",
    sanctions: "Sanctions / supply-chain constraint",
    maintenance: "Scheduled maintenance",
    unknown: "Disruption of unknown cause",
  }[i.cause] ?? "Disruption";
  const loc = region ? ` in ${region}` : "";
  const conf = i.confidence === "confirmed" ? "corroborated by multiple sources"
    : i.confidence === "probable" ? "single-source reported"
    : "unconfirmed report";
  return `${cause} affecting ${withArticle(classLabel)}${loc}, ${fmtDate(i.date)} (${conf}).`;
}

function hostname(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url.slice(0, 30); }
}

// ============================================================ RECONSTITUTION

export function ReconstitutionTab(p: TabProps) {
  const rs = p.bundle.snapshot.recovery_stats;
  const kinds = rs.evidence_kind_counts;
  const totalKinds = Object.values(kinds).reduce((a, b) => a + b, 0) || 1;
  // The statistics below are pooled across the monitored area: observed recovery is too thin
  // (single-digit episodes) to summarise per region. With a region selected the panel header
  // names that region, so these blocks say they are area-wide, and only the facility list is
  // filtered. Before iteration 21 national figures sat unlabelled under a region's name.
  const region = p.selected ? p.bundle.snapshot.regions[p.selected] ?? null : null;
  // Any released recovery report counts, whatever drives the scoring. A substantially restored
  // facility scored on the modelled horizon (an undated report) used to be dropped, and the list
  // said its region had no published recovery evidence (iteration 24 red team, RE-06).
  const facilities = p.bundle.snapshot.live_disruptions
    .filter((d) => d.recovery.scoring_evidence_kind !== "modelled" ||
      d.recovery.resolved || d.recovery.estimate_days != null ||
      (d.recovery.recovery_status != null && d.recovery.recovery_status !== "impaired"
        && d.recovery.recovery_status !== "unknown"))
    .filter((d) => !region || d.region_code === region.code);

  return (
    <div className="tab-body">
      <div className="section-head recovery-scope" style={{ position: "static" }}>
        <h2 style={{ fontSize: 12 }}>Recovery evidence — whole monitored area</h2>
        {region && <span className="eyebrow">not filtered to {region.name}</span>}
      </div>
      {region && (
        <Note>
          These figures cover every region together; recovery evidence is too thin to summarise
          one region at a time. Only the facility list at the end is limited to {region.name},
          which has {plural(region.unresolved_count, "reported disruption")} still in the index with
          no full-restoration report by the cut-off (see Overview).
        </Note>
      )}
      <div className="concept-key">
        <span>Recovery evidence:</span>
        <EvidenceChip kind="observed" /><EvidenceChip kind="estimated" /><EvidenceChip kind="modelled" />
      </div>

      <div className="tiles">
        <Tile label={NO_REPORT_LABEL} value={rs.unresolved_count} />
        <Tile label="Full restoration reported, still in the index" value={rs.resolved_count} />
        <Tile
          label="Observed-restoration evidence"
          value={rs.observed_restoration_episodes}
          unit="episodes" kind="observed"
        />
        {/* Three different claims, each from its own field (iteration 24 red team, M-01): this
            tile read "Reconstitution" over a count that included substantial restorations. */}
        <Tile
          label="Episodes: fully reconstituted / substantially restored / partial restart"
          value={`${countText(fullReconstitutions(rs))} / ${countText(substantialRestorations(rs))} / ${rs.partial_restart_episodes}`}
          small
        />
      </div>
      <Note>{noReport(p.bundle)}</Note>

      <Note warn={rs.observed_restoration_episodes < (rs.min_sector_median_episodes ?? 3)}>
        Observed-restoration evidence across the monitored area rests on{" "}
        <b>{rs.observed_restoration_episodes} independent episodes</b> (episodes, not records: a
        multi-day strike counts once). No single "typical" repair time is claimed — a ~2-day
        oil-terminal restart and a ~205-day gas-plant repair are different repair problems, so a
        median is shown for an infrastructure class only once that class has ≥{" "}
        {rs.min_sector_median_episodes ?? 3} of its own observed episodes of one evidence
        family (see <i>By infrastructure class</i> below).
      </Note>

      {rs.median_observed_restoration_days != null && (
        <Note>
          <b>Mixed-infrastructure reference only:</b> the pooled median across all{" "}
          {rs.observed_restoration_episodes} episodes is {rs.median_observed_restoration_days}{" "}
          days. It mixes facility classes and blends first-restart with full-reconstitution
          evidence, so it is deliberately <i>not</i> used as a headline figure or a per-sector
          norm.
        </Note>
      )}
      {rs.observed_restoration_values.length > 0 && (
        <div style={{ padding: "0 14px 8px", fontSize: 11, color: "var(--text-dim)" }}>
          Observed restoration durations (days), by episode:{" "}
          <span className="num" style={{ color: "var(--green)" }}>{rs.observed_restoration_values.join(", ")}</span>
        </div>
      )}

      <Block title="Recovery evidence mix">
        <div className="bars">
          {["observed", "estimated", "modelled"].map((k) => (
            <div className="bar-row" key={k}>
              <span style={{ color: evidence(k).color }}>{evidence(k).label}</span>
              <span className="bar-track"><i style={{ width: `${((kinds[k] ?? 0) / totalKinds) * 100}%`, background: evidence(k).color }} /></span>
              <span className="bar-num">{kinds[k] ?? 0}</span>
            </div>
          ))}
        </div>
        <div style={{ fontSize: 10.5, color: "var(--text-faint)", padding: "0 14px" }}>
          {modelledMeaning(rs.modelled_with_unscored_recovery_report)}
        </div>
      </Block>

      {rs.evidence_family_counts && Object.keys(rs.evidence_family_counts).length > 0 && (
        <Block title="Evidence families">
          {([
            ["facility_reconstitution", "Facility reconstitution", "var(--green)", "the damaged equipment itself returned to service"],
            ["unit_restart", "Unit restart", "var(--text)", "a damaged unit resumed, full repair not always confirmed"],
            ["service_restoration", "Service restoration", "var(--amber)", "supply or output restored, often around a still-damaged node"],
            ["partial_operations", "Partial operations resumed", "var(--amber)", "some operations resumed at reduced capacity; not a restoration"],
            ["flow_rerouting", "Flow rerouting", "var(--amber)", "throughput restored by rerouting, node not repaired"],
            ["estimate", "Repair estimate", "var(--text-dim)", "a sourced repair-time projection, no restart yet"],
          ] as const).filter(([k]) => (rs.evidence_family_counts?.[k] ?? 0) > 0).map(([k, label, color, hint]) => (
            <div key={k} className="kv" title={hint} style={{ alignItems: "center" }}>
              <span className="k" style={{ flex: 1, color }}>{label}</span>
              <span className="v"><span className="num" style={{ color }}>{rs.evidence_family_counts?.[k]}</span></span>
            </div>
          ))}
          <div style={{ fontSize: 10.5, color: "var(--text-faint)", padding: "4px 14px 0", lineHeight: 1.45 }}>
            Only <b style={{ color: "var(--green)" }}>facility reconstitution</b> means the struck
            equipment returned. Service restoration and flow rerouting bring supply back around a
            node that may still be destroyed — never read as a repair. A partial restart is
            neither: some operations resumed, and no restoration was reported.
          </div>
        </Block>
      )}

      <Block title="By infrastructure class">
        {Object.keys(rs.by_sector).length === 0 && <div className="empty">No disrupted facilities to summarise.</div>}
        {Object.entries(rs.by_sector).map(([sector, s]) => (
          <div key={sector} className="kv" style={{ alignItems: "center" }}>
            <span className="k" style={{ flex: 1 }}>
              {titleCase(sector)}
              <span style={{ color: "var(--text-faint)", fontSize: 10 }}> · {s.unresolved}/{s.disrupted_facilities} with no full-restoration report</span>
            </span>
            <span className="v">
              {s.median_observed_restoration_days != null
                ? <><span style={{ color: "var(--green)" }} title={classMedianTitle(s.median_evidence_family)}>{s.median_observed_restoration_days}d median</span> <span className="tile-n">n={s.observed_restoration_episodes}</span></>
                : s.mixed_evidence_families && s.observed_restoration_episodes > 0
                  ? <span className="tile-n" title={MIXED_CLASS_TITLE}>
                      {mixedClassText(s.observed_restoration_by_family ?? {}, s.median_by_family ?? {})}
                    </span>
                : s.observed_restoration_episodes > 0
                  ? <span className="tile-n" title={`Below the ${rs.min_sector_median_episodes ?? 3}-episode gate for a class median`}>
                      {(s.observed_restoration_values ?? []).join(", ")}d · n={s.observed_restoration_episodes} (below median gate)
                    </span>
                  : (s.partial_restart_episodes ?? 0) > 0
                    ? <span className="tile-n" style={{ color: "var(--amber)" }} title="Partial restarts observed, but no full-restoration duration">
                        {s.partial_restart_episodes} partial restart(s), no full-restoration duration
                      </span>
                    : <span style={{ color: "var(--text-faint)", fontStyle: "italic", fontSize: 11 }}>no observed data</span>}
            </span>
          </div>
        ))}
        <div style={{ fontSize: 10.5, color: "var(--text-faint)", padding: "4px 14px 0" }}>
          A class shows a median only at ≥{rs.min_sector_median_episodes ?? 3} of its own
          observed episodes, all of one evidence family; below that, the individual durations
          are listed rather than a median that a small sample cannot support. A class whose
          episodes mix families (a unit restart and a reconstitution measure different
          endpoints) shows each family's durations instead.
        </div>
      </Block>

      <Block title={region ? `Facilities with published recovery evidence in ${region.name}` : "Facilities with published recovery evidence"}>
        <div className="recovery-facilities" style={{ margin: "0 -14px" }}>
          {facilities.length === 0 && (
            <div className="empty">
              {region
                ? `No facility in ${region.name} has published recovery evidence. That is not a statement about its current condition.`
                : "No facility has published recovery evidence."}
            </div>
          )}
          {facilities
            .slice(0, 20)
            .map((d) => <RecoveryFacility key={d.asset_id} d={d} regionName={p.bundle.snapshot.regions[d.region_code ?? ""]?.name} />)}
        </div>
      </Block>

      <Note>{rs.note}</Note>
    </div>
  );
}

function RecoveryFacility({ d, regionName }: { d: LiveDisruption; regionName?: string }) {
  return (
    <div className="event">
      <div className="event-top">
        <span className="event-name">{d.name}</span>
        <span className="num" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>{regionName}</span>
      </div>
      <RecoveryLine r={d.recovery} />
      {d.recovery.recovery_sources.length > 0 && (
        <div className="src-list" style={{ marginTop: 5 }}>
          {d.recovery.recovery_sources.slice(0, 2).map((s, n) => (
            <a key={n} href={s.url} target="_blank" rel="noreferrer noopener">↗ {hostname(s.url)}</a>
          ))}
        </div>
      )}
    </div>
  );
}

// ============================================================ EFFECTS

const EFFECT_LABEL: Record<string, string> = {
  production_halt: "Production halt", throughput_reduction: "Throughput reduction",
  power_outage: "Power outage", customers_affected: "Customers affected",
  heating_disruption: "Heating disruption", fuel_shortage: "Fuel shortage",
  export_interruption: "Export interruption", repair_cost: "Repair cost",
  war_effort_macro: "Strategic / macro effect",
};

/** One source-backed observed consequence (§25-28). The evidence tag governs its authority;
 *  the figure is shown only when a source gave one, never inferred. */
export function EffectItem({ e }: { e: import("../types").StrategicEffect }) {
  const n = e.value_numeric;
  const val = n != null
    ? `${Number.isInteger(n) ? n.toLocaleString("en-GB") : n}${e.value_unit ? " " + e.value_unit : ""}`
    : null;
  const cost = e.effect_type === "repair_cost" && e.value_numeric != null
    ? `${e.currency ?? ""} ${fmtNum(e.value_numeric, 0)}${e.cost_year ? ` (${e.cost_year})` : ""}`.trim()
    : null;
  return (
    <div className="event" style={{ borderLeft: "2px solid var(--line)", paddingLeft: 8 }}>
      <div className="event-top" style={{ gap: 6, flexWrap: "wrap" }}>
        <span className="event-name">{EFFECT_LABEL[e.effect_type] ?? titleCase(e.effect_type)}</span>
        <EvidenceChip kind={e.evidence_kind === "observed" ? "observed" : e.evidence_kind === "estimated" ? "estimated" : "modelled"} />
        {(cost ?? val) && <span className="num" style={{ color: "var(--text)", fontSize: 11 }}>{cost ?? val}</span>}
        {e.as_of_date && <span className="num" style={{ color: "var(--text-faint)", fontSize: 10 }}>{fmtDate(e.as_of_date)}</span>}
      </div>
      {e.value_text && <div style={{ fontSize: 11, color: "var(--text-dim)", lineHeight: 1.5, marginTop: 2 }}>{e.value_text}</div>}
      {e.source_url && (
        <div className="src-list" style={{ marginTop: 3, display: "flex", gap: 8, alignItems: "center" }}>
          <a href={e.source_url} target="_blank" rel="noreferrer noopener">↗ {hostname(e.source_url)}</a>
          {e.source_quality && (
            <span style={{ fontSize: 9.5, color: "var(--text-faint)", letterSpacing: 0.2 }}
                  title="Source-quality tier (triage/provenance, not a confidence score)">
              {e.source_quality.replace(/_/g, " ")}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

/** Layer badge: the three-layer distinction the brief insists on. A proxy must never
 *  carry the same visual authority as a measured observation. */
function LayerBadge({ layer }: { layer: "observed" | "structural" | "proxy" }) {
  const cfg = {
    observed: { c: "var(--green)", t: "Observed" },
    structural: { c: "var(--accent)", t: "Structural context" },
    proxy: { c: "var(--amber)", t: "Analytic proxy" },
  }[layer];
  return <span className={`layer-badge ${layer}`} style={{ color: cfg.c }}>{cfg.t}</span>;
}

export function EffectsTab(p: TabProps) {
  const { bundle, selected, step } = p;
  const region = selected ? bundle.snapshot.regions[selected] : null;
  const heating = bundle.snapshot.heating_season;
  const atLatest = step === bundle.national.dates.length - 1;
  // A region's sector bars follow the timeline, as the national ones do. They used to read the
  // publication-date snapshot at every step, unmarked, and since iteration 24 that snapshot also
  // says which sectors could not be measured: shown at an earlier step, that read as "disruption
  // reported" for a date before the disruption (iteration 24 review). The publication-date
  // reading, with its null and its caveats, applies at the latest step only.
  const regionSeries = region ? bundle.regional.regions[region.code]?.sectors : undefined;
  // Null where the sector has no value at this step: drawn as no value, never an empty bar at 0
  // (AB-14). An earlier step reads only its own series step; a missing one used to fall through
  // to the publication-date snapshot.
  const sectorNow = (s: string): number | null => {
    if (!region) return indexAt(bundle.national.sectors[s], step);
    return atLatest ? region.sectors[s] ?? null : indexAt(regionSeries?.[s], step);
  };
  const ad = bundle.snapshot.assessed_degradation;
  const econ = bundle.snapshot.economic_context;
  const genBasis = bundle.snapshot.denominator_basis?.electric_generation_mw;

  return (
    <div className="tab-body">
      <div className="section-head" style={{ position: "static" }}>
        <h2 style={{ fontSize: 12 }}>{region ? region.name : "National"} — effects</h2>
        {!region && <span className="eyebrow">select a region for detail</span>}
      </div>

      <div className="concept-key" style={{ gap: 8 }}>
        <LayerBadge layer="observed" /><LayerBadge layer="structural" /><LayerBadge layer="proxy" />
        <span style={{ fontSize: 9.5 }}>— a proxy is never shown with the authority of a measurement.</span>
      </div>

      {/* LAYER 1: OBSERVED */}
      <Block title={<><LayerBadge layer="observed" /> Observed effect</>}>
        <KV k="Quantified capacity effect (events)" v={`${ad.quantified_incident_count} of ${ad.total_incident_count}`} hint="events whose sources quantified the capacity lost" />
        <KV k="Quantified refining lost" v={ad.quantified_mtpa > 0 ? `${fmtNum(ad.quantified_mtpa, 1)} MTPA` : "—"} />
        {region && (
          <KV k={NO_REPORT_LABEL} v={region.unresolved_count} hint={`Counted at the publication date. ${noReport(bundle)}`} />
        )}
        <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 4, lineHeight: 1.45 }}>
          Directly reported consequences only. Open reporting rarely quantifies lost output, so this layer is deliberately sparse — it is not padded with model output.
        </div>
      </Block>

      {/* LAYER 1b: SOURCE-BACKED OBSERVED EFFECTS (§25-28) */}
      {(() => {
        const se = bundle.snapshot.strategic_effects;
        if (!se) return null;
        const national = se.national ?? [];
        // Per-incident effects for the selected region's incidents.
        const regionEffects = region
          ? bundle.incidents
              .filter((i) => i.region_code === region.code)
              .flatMap((i) => (se.by_incident[i.incident_id] ?? []).map((e) => ({ e, i })))
          : [];
        if (national.length === 0 && regionEffects.length === 0) return null;
        return (
          <Block title={<><LayerBadge layer="observed" /> {region ? "Observed effects in region" : "Observed strategic & macro effects"}</>}>
            <div style={{ margin: "0 -6px" }}>
              {region
                ? regionEffects.map(({ e, i }, n) => (
                    <div key={n}>
                      <div style={{ fontSize: 10, color: "var(--text-faint)", padding: "2px 8px 0" }}>{i.asset_name}</div>
                      <EffectItem e={e} />
                    </div>
                  ))
                : national.map((e, n) => <EffectItem key={n} e={e} />)}
            </div>
            <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
              Each effect is a single sourced consequence carrying its own evidence tag. Macro
              effects are strategic aggregates only. A civilian figure appears only when a source
              states people or customers were actually affected — never a region's population.
            </div>
          </Block>
        );
      })()}

      {/* LAYER 2: STRUCTURAL CONTEXT */}
      <Block title={<><LayerBadge layer="structural" /> Structural exposure / context</>}>
        {region ? (
          <>
            <KV k="Region population" v={region.population_millions != null ? `${fmtNum(region.population_millions, 1)} m` : "—"} hint="population POTENTIALLY exposed — not population actually affected" />
            <KV
          k="Installed generation"
          v={installedText(region.installed_mw)}
          hint={genBasisHint(bundle)}
        />
            <KV k="Tracked substations / HV lines" v={`${region.tracked_substations} / ${region.tracked_transmission_lines}`} />
            <KV k="Heating season" v={heating ? "active (Oct–Apr)" : "out of season"} />
          </>
        ) : (
          <>
            <KV k="Tracked refining base" v={`${fmtNum(bundle.snapshot.denominators.refining_mtpa, 0)} MTPA`} />
            <KV
              k="Tracked generation base"
              v={
                <>
                  {bundle.snapshot.denominators.electric_generation_mw.toLocaleString("en-GB")} MW
                  {genBasis ? <span style={{ color: "var(--text-faint)" }}> · {genBasis.census_vintage.split(" (")[0]} census</span> : null}
                </>
              }
              hint={genBasis ? `${genBasis.source} — ${genBasis.census_vintage}. ${genBasis.known_bias ?? ""}` : undefined}
            />
            <KV k="Heating season" v={heating ? "active (Oct–Apr)" : "out of season"} />
          </>
        )}
        <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 4, lineHeight: 1.45 }}>
          Factors that could make disruption consequential. Population is potentially exposed, never a claim that people were affected.
        </div>
      </Block>

      {/* LAYER 3: ANALYTIC PROXY */}
      <Block title={<><LayerBadge layer="proxy" /> Analytic proxy — sector exposure</>}>
        <div className="bars">
          {Object.entries(bundle.taxonomy.sectors).map(([k, label]) => {
            const covered = bundle.snapshot.sectors_covered.includes(k);
            // A region's scored sector can still have no value: every live facility in it here
            // carries no capacity figure. Moscow's refining drew an empty bar at 0.0 after four
            // strikes (iteration 24, AB-04).
            const reading = covered && region && atLatest ? regionSectorReading(region, k) : null;
            if (reading?.kind === "unmeasured") {
              return (
                <div className="bar-row sector-unmeasured" key={k}>
                  <span style={{ color: "var(--text-dim)" }}>{label}</span>
                  <span style={{ gridColumn: "2 / span 2", color: "var(--amber)", fontStyle: "italic", fontSize: 10.5 }}>{SECTOR_UNMEASURED}</span>
                </div>
              );
            }
            if (reading?.kind === "value" && reading.partial) {
              return (
                <div key={k}>
                  <Bar label={label} value={reading.value} max={100} color="var(--amber)" suffix="" />
                  <div className="sector-partial" style={{ fontSize: 10, color: "var(--amber)", margin: "-2px 0 4px" }}>{SECTOR_PARTIAL}</div>
                </div>
              );
            }
            if (!covered) {
              return (
                <div className="bar-row" key={k}>
                  <span style={{ color: "var(--text-faint)" }}>{label}</span>
                  <span style={{ gridColumn: "2 / span 2", color: "var(--text-faint)", fontStyle: "italic", fontSize: 10.5 }}>no capacity base — not scored</span>
                </div>
              );
            }
            const now = sectorNow(k);
            if (now == null) {
              return (
                <div className="bar-row sector-no-value" key={k}>
                  <span style={{ color: "var(--text-dim)" }}>{label}</span>
                  <span style={{ gridColumn: "2 / span 2", color: "var(--text-faint)", fontStyle: "italic", fontSize: 10.5 }}>— {NO_SECTOR_VALUE}, not zero</span>
                </div>
              );
            }
            return <Bar key={k} label={label} value={now} max={100} color="var(--amber)" suffix="" />;
          })}
        </div>
        {region && !atLatest && (region.unsized_sectors ?? []).length > 0 && (
          <div className="unsized-elsewhen" style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
            Values as at {fmtDate(p.currentDate)}. {UNSIZED_REASON_LATEST_ONLY}.
          </div>
        )}
        <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
          Model-derived exposure, NOT a measured effect. Refining and logistics exposure proxy the war-sustainment channel (fuel supply, export revenue) — strategic only, never tactical unit-supply inference.
        </div>
      </Block>

      {/* Observed external economic context (CREA), distinct from the proxy */}
      {econ && !region && (
        <Block title={<><LayerBadge layer="observed" /> Observed economic context (CREA)</>}>
          <EconContext econ={econ} />
        </Block>
      )}

      <Block title="Not modelled">
        {Object.entries(bundle.snapshot.not_modelled).map(([k, reason]) => (
          <div className="kv" key={k} title={reason}>
            <span className="k">{titleCase(k)}</span>
            <span className="v null">not modelled</span>
          </div>
        ))}
        <div style={{ fontSize: 10.5, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
          These require data sources not yet ingested. Shown explicitly so a blank is never read as "no effect".
        </div>
      </Block>
    </div>
  );
}

function EconContext({ econ }: { econ: NonNullable<Bundle["snapshot"]["economic_context"]> }) {
  const series = econ.metrics["total_fossil_export_revenue"] ?? [];
  const max = Math.max(1, ...series.map((x) => x.value ?? 0));
  return (
    <>
      <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginBottom: 6, lineHeight: 1.5 }}>
        Russian total fossil-fuel export revenue (EUR mn/day), monthly, from CREA. An
        observed external indicator — <strong>not</strong> attributed to strikes.
      </div>
      <div className="bars">
        {series.map((s) => (
          <div className="bar-row" key={s.reporting_month}>
            <span style={{ color: "var(--text-dim)" }}>{s.reporting_month}</span>
            {/* A month with no figure has no bar and a dash, not an empty bar at 0 (AB-14). */}
            <span className="bar-track">{s.value != null && <i style={{ width: `${(s.value / max) * 100}%`, background: "var(--accent-dim)" }} />}</span>
            <span className="bar-num">
              <a href={s.source_url ?? "#"} target="_blank" rel="noreferrer noopener" style={{ color: "var(--text-dim)" }}>{s.value ?? "—"}</a>
            </span>
          </div>
        ))}
      </div>
      <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>{econ.caveat}</div>
    </>
  );
}

// ============================================================ COSTS

export function CostsTab(p: TabProps) {
  const { bundle, selected } = p;
  const rs = bundle.snapshot.recovery_stats;
  const region = selected ? bundle.snapshot.regions[selected] : null;

  // Reconstitution burden aggregated without inventing a single dollar figure.
  const regionList = Object.values(bundle.snapshot.regions);
  const nationalBacklog = regionList.reduce((a, r) => a + (r.reconstitution_backlog_days || 0), 0);
  const backlogSource = region ? region.reconstitution_backlog_days : nationalBacklog;
  const unresolved = region ? region.unresolved_count : rs.unresolved_count;
  const withCost = bundle.incidents.filter(
    (i) => i.repair_cost_reported_usd_m != null || i.repair_cost_estimate_low_usd_m != null,
  );
  // The median and the episode counts are only published for the whole area. With a region
  // selected they say so, or they read as that region's figures under its name.
  const areaWide = region ? " · all regions" : "";
  return (
    <div className="tab-body">
      <div className="section-head" style={{ position: "static" }}>
        <h2 style={{ fontSize: 12 }}>{region ? region.name : "National"} — costs &amp; reconstitution</h2>
        <span className="eyebrow">repair burden</span>
      </div>

      <div className="tiles">
        <Tile label={NO_REPORT_LABEL} value={unresolved} />
        <Tile label="Modelled reconstitution backlog (days)" value={backlogSource} small />
        <Tile label={`Median days since disruption, no report${areaWide}`} value={rs.median_impairment_age_days ?? "—"} small />
        <Tile label={`Full reconstitutions reported${areaWide}`} value={countText(fullReconstitutions(rs))} small />
      </div>

      <Block title="Reconstitution burden — the non-monetary cost">
        <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginBottom: 8, lineHeight: 1.5 }}>
          Where repair-cost figures are absent, the cost signal is the
          <em> reconstitution burden</em>: how many struck facilities are still in the index with
          no full-restoration report by the cut-off, and how long since they were struck. The count and the days since
          come from public strike dates; the backlog in days is <strong>modelled</strong>: an
          assumed repair time per facility type minus the days elapsed, not a report of any
          facility's state. {noReport(bundle)}
        </div>
        <KV k={NO_REPORT_LABEL} v={unresolved} hint={noReport(bundle)} />
        <KV k="Summed remaining reconstitution time (modelled)" v={`${backlogSource} d`} hint="sum over those facilities of the assumed repair time for their type minus the days elapsed since the strike; an assumption, not an observation" />
        {/* RE-12: "not yet full" said full restoration was pending; some of these are reroutes
            around a node reported destroyed, and the data cannot say "yet". */}
        <KV k={`Partial restarts reported (full restoration not reported)${areaWide}`} v={rs.partial_restart_episodes} hint="a source reported operations resuming but not full reconstitution" />
        <KV k={`Substantially restored, not full reconstitution${areaWide}`} v={countText(substantialRestorations(rs))} hint="a source reported the facility substantially restored; that is a restoration, not a full reconstitution" />
        <KV k={`Full reconstitutions reported${areaWide}`} v={countText(fullReconstitutions(rs))} hint={reconstitutionTitle(rs)} />
      </Block>

      {bundle.snapshot.campaign_policy?.applied && (
        <Note>
          <strong>Active-campaign publication policy.</strong> {bundle.snapshot.campaign_policy.rule}{" "}
          Recovery reports held back under this rule:{bundle.snapshot.campaign_policy.withheld_records ?? 0};
          later effect reports held back: {bundle.snapshot.campaign_policy.withheld_effects ?? 0}. These are
          counts only; the facilities they concern are not identified.
        </Note>
      )}

      <Note warn>
        Monetary repair-cost and economic-consequence figures are populated only from public
        sources, and almost none exist today, so most dollar values are deliberately absent.
        Reported, externally-estimated and modelled costs are kept structurally distinct and
        none are invented. The reconstitution burden above stands in as the defensible,
        source-grounded cost measure.
      </Note>

      <div className="tiles">
        <Tile label="Incidents with a reported repair cost" value={withCost.filter((i) => i.repair_cost_reported_usd_m != null).length} small />
        <Tile label="Incidents with a cost estimate" value={withCost.filter((i) => i.repair_cost_estimate_low_usd_m != null).length} small />
      </div>

      {withCost.length === 0 ? (
        <div className="empty">
          No repair-cost figures have yet been collected from public sources. Each incident has room
          for a reported cost, an estimated range (low/high) and its basis; they fill in as sourced
          figures become available.
        </div>
      ) : (
        withCost.map((i) => (
          <div key={i.incident_id} className="event">
            <div className="event-top">
              <span className="event-name">{i.asset_name}</span>
              <span className="num" style={{ fontSize: 11 }}>{fmtDate(i.date)}</span>
            </div>
            <div style={{ fontSize: 11, marginTop: 4 }}>
              {i.repair_cost_reported_usd_m != null
                ? <><EvidenceChip kind="observed" text="Reported" /> ${i.repair_cost_reported_usd_m}M</>
                : <><EvidenceChip kind="estimated" text="Estimated" /> ${i.repair_cost_estimate_low_usd_m}–{i.repair_cost_estimate_high_usd_m}M</>}
            </div>
            {i.cost_basis && <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4 }}>{i.cost_basis}</div>}
          </div>
        ))
      )}

      <Block title="Economic figures not yet available">
        {["Reported repair cost", "Estimated repair-cost range", "Export / revenue effect", "Civilian economic consequence"].map((label) => (
          <div className="kv" key={label}>
            <span className="k">{label}</span>
            <span className="v null">no sourced figure yet</span>
          </div>
        ))}
        <div style={{ fontSize: 10.5, color: "var(--text-faint)", marginTop: 6, lineHeight: 1.45 }}>
          Each record has room for these; they stay empty until a public source gives a figure.
        </div>
      </Block>
      <Note>Candidate open sources for these costs, and their access constraints, are listed in the project documentation.</Note>
    </div>
  );
}

// ============================================================ SOURCES / CONFIDENCE

/** Evidence coverage heatmap: for each sector, how much evidence of each kind exists.
 *  The point is to separate "low disruption" (few events, but we would see them) from
 *  "little data" (a sector we simply have not populated) — a blank cell is not a zero. */
function EvidenceMatrix({ detail, sectors }: { detail: CoverageDetail; sectors: Record<string, string> }) {
  const matrix = detail.evidence_matrix ?? {};
  const cols: { key: "events" | "recovery" | "cost"; label: string }[] = [
    { key: "events", label: "Events" },
    { key: "recovery", label: "Recovery" },
    { key: "cost", label: "Cost" },
  ];
  const rows = Object.keys(sectors).filter((s) => matrix[s]);
  // Per-column max so intensity is comparable within a column, not across kinds.
  const colMax = (k: "events" | "recovery" | "cost") => Math.max(1, ...rows.map((s) => matrix[s]?.[k] ?? 0));
  const cell = (n: number, max: number) => {
    if (n === 0) return { background: "var(--line-soft)", color: "var(--text-faint)" };
    const t = 0.18 + 0.82 * (n / max);
    return { background: `color-mix(in srgb, var(--accent) ${Math.round(t * 100)}%, transparent)`, color: t > 0.55 ? "#04121f" : "var(--text)" };
  };
  return (
    <Block title="Evidence coverage matrix">
      <div style={{ fontSize: 10.5, color: "var(--text-dim)", margin: "0 14px 8px", lineHeight: 1.5 }}>
        How much evidence of each kind exists per sector. A faint cell means <em>little data
        here</em>, which is not the same as <em>low disruption</em> — read it as coverage, not effect.
      </div>
      <div className="ev-matrix" style={{ padding: "0 14px 4px" }}>
        <div className="ev-row ev-head">
          <span className="ev-sector" />
          {cols.map((c) => <span key={c.key} className="ev-cell-h">{c.label}</span>)}
        </div>
        {rows.map((s) => (
          <div className="ev-row" key={s}>
            <span className="ev-sector">{sectors[s]}</span>
            {cols.map((c) => {
              const n = matrix[s]?.[c.key] ?? 0;
              return <span key={c.key} className="ev-cell" style={cell(n, colMax(c.key))}>{n}</span>;
            })}
          </div>
        ))}
      </div>
    </Block>
  );
}

export function SourcesTab(p: TabProps) {
  const { bundle } = p;
  const cov = bundle.snapshot.coverage;
  const detail = bundle.snapshot.coverage_detail;
  const pool = p.selected ? p.visibleIncidents.filter((i) => i.region_code === p.selected) : p.visibleIncidents;

  const confCounts = pool.reduce<Record<string, number>>((a, i) => { a[i.confidence] = (a[i.confidence] ?? 0) + 1; return a; }, {});
  const conflicts = pool.filter((i) => i.conflicting_reports);
  const totalSources = pool.reduce((a, i) => a + i.sources.length, 0);

  const maxYear = Math.max(1, ...Object.values(detail.by_year));
  // The benchmark tiles are oil-sector strikes to the benchmark's last day, over the whole area.
  // Labelled "Events enumerated" they read as a wrong event count beside the event total, and they
  // ignored a region selection that the in-view blocks follow (iteration 24 red team, AN-05).
  const region = p.selected ? bundle.snapshot.regions[p.selected] ?? null : null;
  const windowEnd = cov?.numerator_window_end ? fmtDate(cov.numerator_window_end) : null;

  return (
    <div className="tab-body">
      {cov && (
        <>
          <div className="tiles">
            <Tile label={`Oil-sector strikes enumerated${windowEnd ? ` (to ${windowEnd})` : ""}`} value={cov.enumerated_in_this_dataset} />
            <Tile label="Reported oil-strike benchmark" value={cov.reported_total_strikes} />
            <Tile label="Oil-strike coverage" value={`${Math.round(cov.coverage_ratio * 100)}%`} small />
            <Tile label="Citations (in view)" value={totalSources} small />
          </div>
          <Note>
            {region && <><b>The first three tiles are for the whole monitored area, not filtered to {region.name}.</b>{" "}</>}
            {/* The served definition, word for word: it carries its own qualifiers (the benchmark's
                source does not say whether it counts Crimea), which a hand-written "the same
                universe" dropped. The ribbon shows the same string as its tooltip. */}
            {cov.numerator_definition
              ? <>They count {cov.numerator_definition}, against the strikes a public source reports.</>
              : <>They count oil-sector strikes{windowEnd ? ` dated on or before ${windowEnd}` : ""}, against the
                  strikes a public source reports; this build does not state how closely the two count the
                  same strikes.</>}
            {cov.enumerated_after_window != null && cov.enumerated_after_window > 0 && (
              <> {cov.enumerated_after_window} more oil-sector strikes recorded
                {windowEnd ? ` after ${windowEnd}` : " after the benchmark's end"} are outside the ratio.</>
            )}
            {" "}Other sectors have no benchmark
            {cov.total_events_all_sectors != null ? ` (${cov.total_events_all_sectors} events in all)` : ""}, so
            their coverage is not stated.
          </Note>
        </>
      )}

      <Block title="Confidence mix (in view)">
        <div className="bars">
          {["confirmed", "probable", "possible", "unverified"].map((c) => (
            <div className="bar-row" key={c}>
              <span style={{ color: "var(--text-dim)" }}>{titleCase(c)}</span>
              <span className="bar-track"><i style={{ width: `${((confCounts[c] ?? 0) / (pool.length || 1)) * 100}%`, background: c === "confirmed" ? "var(--green)" : c === "probable" ? "var(--accent)" : c === "possible" ? "var(--amber)" : "var(--text-faint)" }} /></span>
              <span className="bar-num">{confCounts[c] ?? 0}</span>
            </div>
          ))}
        </div>
        {conflicts.length > 0 && (
          <div style={{ padding: "4px 14px", fontSize: 10.5, color: "var(--red)" }}>
            {conflicts.length} event(s) flagged with conflicting reports.
          </div>
        )}
      </Block>

      <Block title="Coverage by year">
        <div className="bars">
          {Object.entries(detail.by_year).map(([y, n]) => (
            <div className="bar-row" key={y}>
              <span style={{ color: "var(--text-dim)" }}>{y}</span>
              <span className="bar-track"><i style={{ width: `${(n / maxYear) * 100}%`, background: "var(--accent-dim)" }} /></span>
              <span className="bar-num">{n}</span>
            </div>
          ))}
        </div>
      </Block>

      <Block title="Coverage by district">
        <div className="bars">
          {Object.entries(detail.by_district).sort((a, b) => b[1] - a[1]).map(([d, n]) => (
            <div className="bar-row" key={d}>
              <span style={{ color: "var(--text-dim)", fontSize: 10.5 }}>{d}</span>
              <span className="bar-track"><i style={{ width: `${(n / Math.max(1, ...Object.values(detail.by_district))) * 100}%`, background: "var(--accent-dim)" }} /></span>
              <span className="bar-num">{n}</span>
            </div>
          ))}
        </div>
      </Block>

      <EvidenceMatrix detail={detail} sectors={bundle.taxonomy.sectors} />

      <Note>{detail.note}</Note>

      <Block title="Source registry">
        {["Natural Earth 10m admin-1 — public domain",
          "WRI Global Power Plant DB v1.3 — CC BY 4.0",
          "OpenStreetMap via Overpass — ODbL",
          "English Wikipedia (Deep strike campaign, List of oil refineries) — CC BY-SA 4.0",
          "Curated incident & recovery files — per-row source URLs"].map((s) => (
          <div key={s} style={{ fontSize: 11, color: "var(--text-dim)", padding: "3px 0", borderTop: "1px solid var(--line-soft)" }}>{s}</div>
        ))}
      </Block>
    </div>
  );
}
