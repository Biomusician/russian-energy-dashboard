import { useState } from "react";
import type { Bundle } from "../types";
import { fmtDate, fmtNum } from "../data";
import {
  buildDeltaCount, buildDeltaLabel, buildDeltaQualifier, buildDeltaTitle, fmtIndex, fmtIndexMove, horizonSensitivityText, unbenchmarkedShort,
  unbenchmarkedTitle,
} from "../indexText";
import { assessFreshness } from "../freshness";
import { HEADLINE_SHARE, HEADLINE_WEIGHTING, TRANSMISSION_CAVEAT, reconstructionLabel } from "../briefing";
import { severityColor } from "../palette";
import { noReportMeaning } from "../statusDelay";
import { countText, fullReconstitutions, reconstitutionTitle } from "../recoveryCounts";
import type { InspectTarget } from "./Inspector";
import TheatreBar, { type TheatreTool } from "./TheatreBar";
import { LearnMore } from "../global/help/LearnMore";
import type { TheatreMode } from "../theatreMode";
import "../styles/theatre.css";

/** Plain-language reading of a sector's measurement basis, keyed on the basis the build itself
 *  publishes for that sector (`explanations.sectors[key].basis`). Not a sector definition: it
 *  says what KIND of number the cell is, so "transmission burden" stops being opaque jargon. */
const BASIS_GLOSS: Record<string, { short: string; long: string }> = {
  capacity_mtpa: {
    short: "capacity share",
    long: "Share of the tracked capacity base sitting at recently disrupted sites. Modelled exposure, not measured loss.",
  },
  capacity_mw: {
    short: "capacity share",
    long: "Share of the tracked capacity base sitting at recently disrupted sites. Modelled exposure, not measured loss.",
  },
  event_burden: {
    short: "event-burden proxy",
    long: `A count of disrupted substations and lines against a fixed saturation point. ${TRANSMISSION_CAVEAT}`,
  },
};

/** The highest index value up to `step`, with its date. Null when the series has no value. */
function peakTo(series: (number | null)[], dates: string[], step: number): { value: number; date: string } | null {
  let best: { value: number; date: string } | null = null;
  for (let i = 0; i <= step && i < series.length; i++) {
    const v = series[i];
    if (v == null) continue;
    if (!best || v > best.value) best = { value: v, date: dates[i] };
  }
  return best;
}

/** National summary strip.
 *
 *  Reading order is the order a first-time analyst needs: where am I and how do I leave (the bar),
 *  the headline and what it means, then how much of the picture is known — the two coverage
 *  ratios, kept beside the headline at the same weight and never scrolled out of view — then the
 *  per-sector scores and the recovery evidence. Labels are plain language and WRAP; nothing in
 *  this header scrolls sideways or truncates. */
export default function Ribbon({
  bundle, step, currentDate, onOpenMethodology, onExplain, onCompare, comparing,
  onLifecycle, lifecycleOpen, theatreName, mode, onMode,
}: {
  bundle: Bundle;
  step: number;
  currentDate: string;
  onOpenMethodology: () => void;
  /** Opens the Evidence Inspector on a target. Iteration 11 §2: the headline and every scored
   *  sector must be openable, not merely documented elsewhere. */
  onExplain: (t: InspectTarget) => void;
  /** Opens the two-date comparison workspace in the dossier rail (P6). */
  onCompare?: () => void;
  comparing?: boolean;
  /** The lifecycle explorer is also reachable from the Recovery tab, but that entry lives
   *  inside the tabbed rail — which is replaced while the comparison workspace is open. Without
   *  a ribbon entry there is no way to reach it while comparing. */
  onLifecycle?: () => void;
  lifecycleOpen?: boolean;
  theatreName: string;
  mode: TheatreMode;
  onMode: (m: TheatreMode) => void;
}) {
  const { national, snapshot, taxonomy } = bundle;
  // null, never 0, when the series has no value at this step: 0 would claim "measured, nothing
  // wrong" for a date the index was never computed on (iteration 14 found the `?? 0`).
  const esdi = national.esdi[step] ?? null;
  const isLatest = step === national.dates.length - 1;
  const payloadReconstructed = (bundle.snapshot.history_concept?.mode ?? "current_build") !== "current_build";
  const coverage = snapshot.coverage;
  const rs = snapshot.recovery_stats;
  const peak = peakTo(national.esdi, national.dates, step);

  const coveredSectors = snapshot.sectors_covered;
  const uncovered = snapshot.sectors_uncovered;
  const fresh = assessFreshness(snapshot.as_of, snapshot.publication_freshness, new Date());
  // Phones only: the sector and recovery row folds behind one labelled toggle (CSS hides the
  // toggle and always shows the row on wider screens).
  const [detailOpen, setDetailOpen] = useState(false);
  const explainHeadline = () => onExplain(isLatest ? { kind: "headline" } : { kind: "historical", step });
  // Iteration 24 (UX-07): the peak's explanation and the headline's main assumption lived only in
  // title attributes, which a touch screen (and a keyboard) cannot reach. Each now has a button that
  // opens the same words as visible text under the date line; one note at a time.
  const [note, setNote] = useState<"peak" | "assumption" | null>(null);
  const toggleNote = (n: "peak" | "assumption") => setNote((cur) => (cur === n ? null : n));
  const assumption = isLatest && esdi != null ? horizonSensitivityText(snapshot.recovery_horizon_sensitivity) : null;
  const peakNote = peak ? `The highest point of the weekly reconstruction to date, at ${fmtDate(peak.date)}: today's evidence and method applied at weekly steps, not a value the site published on that date.` : null;
  // Scrubbed into the past the assumption sentence no longer applies (the sweep is this build's), so
  // an open assumption note closes rather than show a Learn more with nothing before it.
  const noteText = note === "peak" ? peakNote : note === "assumption" ? assumption : null;

  const tools: TheatreTool[] = [];
  if (onCompare) tools.push({ label: "Compare dates", pressedLabel: "✓ comparing dates", onClick: onCompare, pressed: !!comparing });
  if (onLifecycle) tools.push({ label: "Recovery lifecycle", pressedLabel: "✓ recovery lifecycle", onClick: onLifecycle, pressed: !!lifecycleOpen });
  tools.push({ label: "Data quality", onClick: () => onExplain({ kind: "quality" }) });
  tools.push({ label: "Methodology & caveats", onClick: onOpenMethodology });

  return (
    <header className={`ribbon theatre-ribbon${detailOpen ? " show-sectors" : ""}`}>
      <TheatreBar name={theatreName} mode={mode} onMode={onMode} tools={tools} />

      <div className="ribbon-metrics">
        <section className="hl-block" aria-label="Headline">
          {/* Iteration 23 (ESDI-02): the served horizon sweep, on the number it moves. Only at
              the latest step: the sweep was computed for this build's date, not a past one. */}
          <div className="esdi-value" style={{ color: esdi == null ? "var(--text-faint)" : severityColor(esdi) }}
               title={esdi == null ? "No index value exists for this date."
                 : isLatest ? horizonSensitivityText(snapshot.recovery_horizon_sensitivity) ?? undefined : undefined}>
            {/* UX-07: the same sentence one tap away, as text: a phone cannot hover. The dotted
                underline is this header's mark for "tap to explain", as on the peak. */}
            {assumption ? (
              <button type="button" className="esdi-value-btn" aria-expanded={note === "assumption"}
                      aria-controls="hl-note" aria-label={`${fmtNum(esdi, 1)}: the key assumption behind the index`}
                      onClick={() => toggleNote("assumption")}>
                {fmtNum(esdi, 1)}
              </button>
            ) : fmtNum(esdi, 1)}
          </div>
          <div className="esdi-meta">
            <p className="hl-name">
              <span className="eyebrow">Monitored-Area ESDI</span>
              {/* The way into the Evidence Inspector sits ON the headline, in words a reader
                  would use. The accessible name keeps "Explain the Monitored-Area ESDI" so the
                  older label still finds it. */}
              <button type="button" className="why-btn"
                      aria-label="Why this number? Explain the Monitored-Area ESDI"
                      onClick={explainHeadline}>
                Why this number?
              </button>
              {" "}<LearnMore anchor="esdi" className="hl-learn" />
            </p>
            <p className="hl-scale" title="Belarus, the monitored Russian regions and occupied Crimea.">
              {/* METHODOLOGY §1 in one line: a share, weighted, and exposure rather than loss. */}
              0–100 exposure index: {HEADLINE_SHARE}<span className="hl-scale-weight">, {HEADLINE_WEIGHTING}</span> — not measured loss.
            </p>
            {/* P2: "live" used to mean nothing more than "the scrubber is at the last timeline
                step", which is equally true of a payload that stopped rebuilding eleven days ago.
                The word is now earned: it appears only when the build's own age is inside the
                cadence the payload publishes. */}
            <p className="hl-date">
              <span>
                {fmtDate(currentDate)}
                {isLatest && !payloadReconstructed && (
                  <span style={{ color: fresh.level === "fresh" ? "var(--accent)" : "var(--amber)" }}>
                    {" "}· {fresh.shortLabel}
                  </span>
                )}
              </span>
              {/* AN-09: the series is a weekly reconstruction (today's evidence and method at weekly
                  steps), so its highest point is not a value the site published on that date. UX-07:
                  the qualifier and the date are shown at every width (on a phone the peak takes a
                  row of its own, theatre.css), and the explanation opens as text, never a tooltip. */}
              {peak && <button type="button" className="peak-btn" aria-expanded={note === "peak"} aria-controls="hl-note" onClick={() => toggleNote("peak")}>weekly peak<span className="peak-long"> (reconstructed)</span> <span className="num">{fmtNum(peak.value, 1)}</span><span className="peak-date"> ({fmtDate(peak.date)})</span></button>}
              <BuildDelta bundle={bundle} isLatest={isLatest} onExplain={onExplain} />
            </p>
            {/* Always in the DOM so both buttons' aria-controls name a real element. */}
            <p id="hl-note" className="hl-note" hidden={!noteText}>
              {noteText && <>
                {noteText}
                {" "}<LearnMore anchor={note === "peak" ? "history" : "g-recovery-horizon"} />
              </>}
            </p>
            {/* Iteration 16: a past date on this ribbon is today's evidence evaluated at that date,
                never what the dashboard published then. A shared `d=` link lands here, so the label
                travels with the number rather than living only in exports. */}
            {(!isLatest || payloadReconstructed) && (
              <p className="reconstruction-tag" title="Today's code and evidence evaluated at this date. What the dashboard actually published on a date is under Compare dates → As published.">
                {payloadReconstructed && isLatest
                  ? bundle.snapshot.history_concept!.label
                  : reconstructionLabel(currentDate)}
                {" "}<LearnMore anchor="history" />
              </p>
            )}
          </div>
        </section>

        {/* The two coverage ratios: how much of the picture the headline can see. Same type size
            as each other and pinned beside the headline at every width. */}
        <section className="known-block" aria-label="How much is known">
          <div className="known-item">
            <span className="eyebrow" title="Oil-strike benchmark coverage">Oil-strike coverage</span>
            {coverage ? (
              <>
                <span className="known-num num">
                  {coverage.enumerated_in_this_dataset}
                  <span className="dimmer"> / {coverage.reported_total_strikes}</span>
                  <span className="dim"> ({Math.round(coverage.coverage_ratio * 100)}%)</span>
                </span>
                {/* Iteration 23 (C1): the numerator stops where the benchmark does, and says so. */}
                <span className="known-label" title={coverage.numerator_definition ?? undefined}>
                  oil-sector strikes recorded{coverage.numerator_window_end
                    ? ` to ${fmtDate(coverage.numerator_window_end)}, the benchmark's end` : ""}, of
                  the reported total; other sectors have no
                  benchmark{coverage.total_events_all_sectors
                    ? ` (${coverage.total_events_all_sectors} events in all)` : ""}.
                </span>
              </>
            ) : (
              <span className="known-label">benchmark unavailable</span>
            )}
          </div>
          {/* Iteration 24 red team (AN-03): the ratio beside it speaks for strikes up to the
              benchmark's end, while nearly all of today's headline rests on later events, where
              recording is not benchmarked. Both figures come from the build, never computed here. */}
          {coverage?.headline_after_window && (
            <div className="known-item known-unbenchmarked"
                 title={unbenchmarkedTitle(coverage.headline_after_window, coverage.newest_event_date)}>
              <span className="eyebrow">After benchmark</span>
              <span className="known-num num">
                {Math.round(coverage.headline_after_window.share * 100)}%
              </span>
              <span className="known-label">{unbenchmarkedShort(coverage.headline_after_window.window_end, coverage.newest_event_date)}</span>
            </div>
          )}
          <div className="known-item">
            <span className="eyebrow">Capacity quantified</span>
            <span className="known-num num">
              {snapshot.incidents_with_quantified_capacity}
              <span className="dimmer"> of {snapshot.incident_total}</span>
            </span>
            <span className="known-label"
                  title="The index measures exposure, not loss, because open reporting rarely states capacity removed. Reported effects are shown on each event and never enter the index.">
              events state capacity removed in MW or Mt/yr{snapshot.incidents_with_reported_effect != null
                ? `; ${snapshot.incidents_with_reported_effect} report a halt, outage or throughput effect, shown on the event, not scored` : ""}.
            </span>
          </div>
        </section>

        <button type="button" className="ribbon-more-toggle" aria-expanded={detailOpen}
                aria-controls="ribbon-detail" onClick={() => setDetailOpen((v) => !v)}
                onKeyDown={(e) => { if (e.key === "Escape" && detailOpen) { e.preventDefault(); e.stopPropagation(); setDetailOpen(false); } }}>
          {detailOpen ? "Hide sectors & recovery" : "Sector scores & recovery"}
        </button>

        {/* Sector scores, then recovery evidence. These WRAP onto a second line when the header is
            narrow; they used to scroll sideways, and at 1600px the sector cells measured 0px wide. */}
        <div className="ribbon-scroll" id="ribbon-detail">
          <div className="sector-strip" role="group" aria-label="Sector scores in the index">
            {coveredSectors.map((key) => {
              const value = national.sectors[key]?.[step] ?? null;
              const color = value == null ? "var(--text-faint)" : severityColor(value);
              const basis = snapshot.explanations?.sectors?.[key]?.basis ?? null;
              const gloss = basis ? BASIS_GLOSS[basis] : undefined;
              const name = taxonomy.sectors[key] ?? key;
              // AN-09: facilities with live disruption here but no capacity figure add nothing to
              // the value, so "<0.1" can measure one facility of six. Said as the Inspector says it,
              // and only at the latest step: the served list is the publication date's.
              const ex = isLatest ? snapshot.explanations?.sectors?.[key] : undefined;
              const unmeasured = ex && (ex.unsized_count ?? 0) > 0
                ? `${ex.unsized_count} of ${ex.contributing_count} disrupted facilities unmeasured` : null;
              return (
                <button
                  key={key}
                  type="button"
                  className="sector-cell as-button"
                  onClick={() => onExplain({ kind: "sector", sector: key })}
                  title={gloss ? `${name}: ${gloss.long}${unmeasured ? ` ${unmeasured}: no capacity figure, so not measured; not measured is not zero.` : ""} Click to see how it is built.` : `Explain ${name}`}
                  aria-label={`Explain ${name}: ${fmtIndex(value)}${gloss ? `, ${gloss.short}` : ""}${unmeasured ? `; ${unmeasured}` : ""}`}
                >
                  <span className="sc-top">
                    <span className="sc-name">{name}</span>
                    <span className="num sc-value" style={{ color }}>{fmtIndex(value)}</span>
                  </span>
                  {/* No value draws no bar, not an empty one at 0 (AB-14). */}
                  <span className="sector-bar">{value != null && <i style={{ width: `${Math.min(100, value)}%`, background: color }} />}</span>
                  {gloss && <span className="sc-basis">{gloss.short}</span>}
                  {unmeasured && <span className="sc-basis sc-unmeasured">{unmeasured}</span>}
                </button>
              );
            })}
            {uncovered.length > 0 && (
              <div className="sector-cell uncovered" title="No published capacity base, so these sectors are shown but not scored. Their weight is shared among the scored sectors; excluded is not zero.">
                <span className="sc-top">
                  <span className="sc-name">Not scored</span>
                  <span className="sc-uncovered">{uncovered.map((s) => taxonomy.sectors[s] ?? s).join(", ")}</span>
                </span>
                <span className="sc-basis">no capacity base — excluded, not zero</span>
              </div>
            )}
          </div>

          {/* Phones only (CSS): the headline's own Learn more is hidden there to keep the header
              under its cap, so the panel this toggle opens carries both links (iteration 23, H-09). */}
          <p className="ribbon-help">
            Learn more: <LearnMore anchor="esdi" label="what the index measures" /> · <LearnMore anchor="recovery" label="recovery evidence" />
          </p>
          {/* Recovery headline. §11: the headline is the national EVIDENCE COUNT, not the pooled
              cross-class median — a 2-day terminal restart and a 205-day gas-plant repair are not
              one repair time. These are as-at-build counts; only the ESDI follows the scrubber, so
              the group says so once, in words, instead of on every label. */}
          <div className="recovery-group" title="Counted at the publication date — these do not follow the timeline scrubber; only the index does.">
            <span className="rg-head">Recovery evidence · <span className="warn-text">not timeline-linked</span> · <LearnMore anchor="recovery" /></span>
            <div className="rg-stats">
              <RecoveryStat value={rs.unresolved_count} color="var(--amber)"
                            label="still in the index, no full-restoration report by the cut-off"
                            title={noReportMeaning(snapshot.as_of, snapshot.campaign_policy,
                                                   rs.unresolved_with_recovery_report)} />
              <RecoveryStat
                value={rs.observed_restoration_episodes}
                color="var(--green)"
                label="observed-restoration episodes"
                title={rs.median_observed_restoration_days != null
                  ? `Median ${rs.median_observed_restoration_days} days across all infrastructure types mixed — not a norm for any one sector. Per-type medians are in the Recovery tab.`
                  : `Fewer than ${rs.min_median_episodes} episodes, too few for a pooled median.`}
              />
              {/* Full reconstitution only (iteration 24 red team, M-01): this used to count
                  substantially restored episodes as well and call all of them reconstitutions. */}
              <RecoveryStat value={countText(fullReconstitutions(rs))} color="var(--green)"
                            label="reported fully reconstituted"
                            title={reconstitutionTitle(rs)} />
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}

function RecoveryStat({
  value, label, title, color,
}: {
  value: React.ReactNode; label: string; title?: string; color: string;
}) {
  return (
    <div className="rstat" title={title}>
      <span className="num rstat-value" style={{ color }}>{value}</span>
      <span className="rstat-label">{label}</span>
    </div>
  );
}

/** Movement since the previous build, and the way into the change ledger (§7-§10).
 *
 *  Shown only at the live end of the timeline. Scrubbed into the past the headline is a
 *  historical value, and a "since last build" delta beside it would be comparing two different
 *  things — exactly the mistake the recovery counters were caveated for.
 */
function BuildDelta({
  bundle, isLatest, onExplain,
}: { bundle: Bundle; isLatest: boolean; onExplain: (t: InspectTarget) => void }) {
  const bc = bundle.buildChanges;
  if (!isLatest || !bc) return null;

  // No previous build is not the same as a build in which nothing changed.
  if (bc.esdi_delta === null) {
    return (
      <button className="explain-btn" onClick={() => onExplain({ kind: "build" })}>
        no prior build
      </button>
    );
  }

  const move = fmtIndexMove(bc.esdi_before, bc.esdi_after);
  // Iteration 24 red team (AN-01): with only citation corrections beside a moved index, the chip
  // says they do not enter it and the movement is not separated from time decay.
  const qualifier = buildDeltaQualifier(bc);

  return (
    <button
      className="explain-btn build-delta"
      onClick={() => onExplain({ kind: "build" })}
      title={buildDeltaTitle(bc.previous_build) + (bc.inert_changes_note ? ` ${bc.inert_changes_note}` : "")}
      aria-label={`${move} since last build · ${buildDeltaLabel(bc)}`}
    >
      {/* Neutral, whichever way it moved (UX-09): theme.css says why. One decimal, read from the
          two levels as What's New reads them (UX-RT-06). diff_builds serves esdi_delta only when
          both levels are served, so a missing level is a dash, never a second rounding rule. */}
      <span className="delta-value">{move}</span>
      {" "}since last build · {buildDeltaCount(bc)}
      {qualifier && <span className="bd-qualifier">{qualifier}</span>}
    </button>
  );
}
