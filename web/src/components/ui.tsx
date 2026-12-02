/** Small shared presentational atoms for the analytical panel. Kept in one file so the
 *  observed/estimated/unknown visual language is defined once and reused everywhere. */

import type { Incident, RecoveryState } from "../types";
import { CAUSE_COLOR, evidence, severityColor } from "../palette";
import { fmtDate, fmtNum, titleCase } from "../data";
import { readerText } from "../global/readerText";
import { LearnMore } from "../global/help/LearnMore";

/** The unbroken runs of a series, as [index, value] pairs. A step with no value ends a run: it is
 *  a gap in the line, never a drop to 0 (iteration 24, AB-14). */
export function seriesRuns(values: readonly (number | null | undefined)[]): [number, number][][] {
  const runs: [number, number][][] = [];
  let run: [number, number][] = [];
  values.forEach((v, i) => {
    if (v == null || Number.isNaN(v)) {
      if (run.length) runs.push(run);
      run = [];
    } else {
      run.push([i, v]);
    }
  });
  if (run.length) runs.push(run);
  return runs;
}

/** A dependency-free inline SVG sparkline (§18-19). Draws a value series as a filled line with
 *  the current scrubber position marked, so the dossier shows a trajectory at a glance rather
 *  than a single point in time. Scaled to the series' own min/max; purely presentational. A step
 *  with no value is left as a gap, and an unvalued current step has no marker. */
export function Sparkline({
  values, width = 168, height = 36, color = "var(--accent)", markIndex, ariaLabel,
}: {
  values: readonly (number | null)[];
  width?: number;
  height?: number;
  color?: string;
  markIndex?: number;
  ariaLabel?: string;
}) {
  if (!values || values.length < 2) return null;
  const runs = seriesRuns(values);
  if (runs.length === 0) return null;
  const known = runs.flat().map(([, v]) => v);
  const pad = 3;
  const w = width - pad * 2;
  const h = height - pad * 2;
  const max = Math.max(...known);
  const min = Math.min(...known, 0);
  const span = max - min || 1;
  const px = (i: number) => pad + (i / (values.length - 1)) * w;
  const py = (v: number) => pad + h - ((v - min) / span) * h;
  const mi = markIndex != null ? Math.max(0, Math.min(values.length - 1, markIndex)) : null;
  const marked = mi != null ? values[mi] : null;
  return (
    // A viewBox plus max-width lets the fixed drawing coordinates scale down inside a narrow
    // rail. Without it the 300px lifecycle sparkline was silently clipped by the dossier's
    // overflow-x:hidden between roughly 1560 and 1726px — common unmaximised laptop widths.
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}
         preserveAspectRatio="xMidYMid meet" role="img" aria-label={ariaLabel}
         style={{ display: "block", overflow: "visible", maxWidth: "100%" }}>
      {runs.map((run) => {
        const line = run.map(([i, v]) => `${px(i).toFixed(1)},${py(v).toFixed(1)}`).join(" ");
        const x0 = px(run[0][0]).toFixed(1);
        const x1 = px(run[run.length - 1][0]).toFixed(1);
        const floor = (pad + h).toFixed(1);
        return (
          <g key={run[0][0]}>
            <polyline points={`${x0},${floor} ${line} ${x1},${floor}`} fill={color} fillOpacity={0.12} stroke="none" />
            <polyline points={line} fill="none" stroke={color} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
          </g>
        );
      })}
      {mi != null && marked != null && <circle cx={px(mi)} cy={py(marked)} r={2.6} fill={color} />}
    </svg>
  );
}

export function EvidenceChip({ kind, text }: { kind: string; text?: string }) {
  const e = evidence(kind);
  return (
    <span className={`ev ${kind}`} style={{ color: e.color }} title={`${e.label} value`}>
      <span className="glyph">{e.glyph}</span>
      {text ?? e.label}
    </span>
  );
}

export function Tile({
  label, value, unit, n, kind, null: isNull, small,
}: {
  label: string;
  value: React.ReactNode;
  unit?: string;
  n?: number | null;
  kind?: string;
  null?: boolean;
  small?: boolean;
}) {
  return (
    <div className={`tile${isNull ? " tile-null" : ""}`}>
      <div className={`tile-val${small ? " small" : ""}`}>
        {value}
        {unit && !isNull && <span style={{ fontSize: 11, color: "var(--text-dim)" }}> {unit}</span>}
      </div>
      <div className="tile-label">{label}</div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 3 }}>
        {kind && <EvidenceChip kind={kind} />}
        {n !== undefined && n !== null && <span className="tile-n">n = {n}</span>}
      </div>
    </div>
  );
}

export function Bar({
  label, value, max, color, suffix,
}: {
  label: string;
  value: number;
  max: number;
  color?: string;
  suffix?: string;
}) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="bar-row">
      <span style={{ color: "var(--text-dim)" }}>{label}</span>
      <span className="bar-track">
        <i style={{ width: `${pct}%`, background: color ?? severityColor(value) }} />
      </span>
      <span className="bar-num">{typeof value === "number" ? fmtNum(value, value < 10 ? 1 : 0) : value}{suffix ?? ""}</span>
    </div>
  );
}

// "impaired" is the model's state for a disruption with no restoration report. Shown as
// "Impaired" it read as an observed operating status (iteration 21 first-time-user review).
const STATUS_LABEL: Record<string, string> = {
  impaired: "No restoration report",
  partial_restart: "Partial restart",
  substantially_restored: "Substantially restored",
  fully_reconstituted: "Fully reconstituted",
  unknown: "Unknown",
};

/** Whether a record's CURRENT facility status is withheld under the active-campaign policy.
 *
 *  The pipeline attaches a publication note to every campaign record scored on the modelled
 *  horizon. Where nothing has been released (still "impaired" or unknown) the note says the
 *  current status is withheld; where released evidence is old enough to show, the note dates it.
 *  Only the first case is "withheld" here — the second shows its released, dated status. */
export function statusWithheld(r: RecoveryState): boolean {
  return Boolean(r.publication_note) && !r.resolved
    && (r.recovery_status == null || r.recovery_status === "impaired" || r.recovery_status === "unknown");
}

/** The whole recovery line for a withheld record: nothing else.
 *
 *  It used to print "MODELLED · Impaired · impaired 33 d · modelled horizon ~100 d" beside the
 *  withheld note, and a first-time reader took that as the facility's current condition — the
 *  very thing the note says is not published. The modelled decay is an input to the index and
 *  is explained in the Evidence Inspector; it is not a status, so it is not shown per facility. */
function WithheldStatus({ note }: { note: string }) {
  return (
    <details className="rc-recovery withheld-status" onClick={(e) => e.stopPropagation()}>
      <summary>Status withheld</summary>
      <span className="withheld-note">
        {note} This dashboard does not publish the current condition of a facility during an
        active campaign. How the facility counts in the index is explained in the Evidence
        Inspector.
      </span>
    </details>
  );
}

/** Compact recovery line: observed / estimated / modelled, always tagged, and never
 *  presenting a partial restart or a low-confidence estimate as full recovery. */
export function RecoveryLine({ r }: { r: RecoveryState }) {
  if (statusWithheld(r)) return <WithheldStatus note={r.publication_note!} />;
  // A dated publication note: the status shown is released, historical evidence. Anything that
  // describes the facility NOW (impairment age, the modelled horizon, an estimate) is withheld.
  const releasedOnly = Boolean(r.publication_note);
  const kind = r.scoring_evidence_kind;
  if (r.resolved) {
    return (
      <div className="rc-recovery">
        <EvidenceChip kind="observed" text="Reconstituted" />
        {r.observed_date && <span style={{ color: "var(--text-dim)" }}>by {fmtDate(r.observed_date)}</span>}
        {r.observed_days != null && <span style={{ color: "var(--green)" }}>{r.observed_days} d observed</span>}
        {r.recovery_kind && <RecoveryKind kind={r.recovery_kind} />}
      </div>
    );
  }
  return (
    <div className="rc-recovery">
      {!releasedOnly && <EvidenceChip kind={kind} />}
      <span style={{ color: "var(--text-dim)" }}>{STATUS_LABEL[r.recovery_status] ?? r.recovery_status}</span>
      {r.recovery_kind && <RecoveryKind kind={r.recovery_kind} />}
      {!releasedOnly && r.impairment_age_days != null && (
        <span style={{ color: "var(--text-dim)" }}>{r.impairment_age_days} d since disruption</span>
      )}
      {r.recovery_status === "partial_restart" && r.partial_operations_resumed_at && (
        <span style={{ color: "var(--amber)" }}>
          partial restart {fmtDate(r.partial_operations_resumed_at)} — not full reconstitution
        </span>
      )}
      {!releasedOnly && r.estimate_days?.central != null && (
        <span style={{ color: r.estimate_days.used_for_scoring ? "var(--amber)" : "var(--text-faint)" }}>
          est. ~{r.estimate_days.central} d
          {r.estimate_days.lower != null && r.estimate_days.upper != null &&
            ` (${r.estimate_days.lower}–${r.estimate_days.upper})`}
          {!r.estimate_days.used_for_scoring && " · low conf, not scored"}
        </span>
      )}
      {!releasedOnly && kind === "modelled" && r.recovery_status !== "partial_restart" && !r.estimate_days && (
        <span style={{ color: "var(--text-faint)" }}>
          modelled horizon ~{r.reconstitution_horizon_days} d (assumption)
        </span>
      )}
      {r.publication_note && (
        <span className="withheld-note" style={{ color: "var(--text-dim)", flexBasis: "100%" }}>
          {r.publication_note}
        </span>
      )}
    </div>
  );
}

/** §13: the granular "what the source proves" token. Flow-rerouted / partial-throughput kinds
 *  are amber because they are explicitly NOT facility reconstitution; unit repairs are neutral. */
function RecoveryKind({ kind }: { kind: string }) {
  const flowOnly = /flow_rerouted|partial_throughput|partial_operations|interim|loadings_resumed/.test(kind);
  return (
    <span
      title="What the source establishes (distinct from the scoring bucket)"
      style={{
        fontSize: 9.5, letterSpacing: 0.2, padding: "0 5px", borderRadius: 2,
        border: "1px solid var(--line)",
        color: flowOnly ? "var(--amber)" : "var(--text-faint)",
      }}
    >
      {kind.replace(/_/g, " ")}
    </span>
  );
}

/** Where the theatre's records come from (iteration 23, H-06), under every list of them. Help said
 *  it and no theatre page did: these records did not pass the three-role review, and their
 *  confirmed / probable / possible labels are the older method, not Evidence Confidence. */
export const THEATRE_RECORDS_NOTE = "These records come from an older curated workflow, partly parsed from a public table of strikes, "
  + "and did not pass the three-role review that country and impact records do. Confirmed, probable and possible are the "
  + "older evidence labels: for a row from the strike table, confirmed means two or more different websites are cited; other "
  + "records are labelled by hand. They are not Evidence Confidence.";

export function TheatreRecordsNote() {
  return (
    <p className="theatre-records-note">
      {THEATRE_RECORDS_NOTE} <LearnMore anchor="g-theatre-evidence-labels" />
    </p>
  );
}

/** Event row shared by Overview, Recent and Sources tabs. */
export function EventRow({
  incident, showRegion, regionName,
}: {
  incident: Incident;
  showRegion?: boolean;
  regionName?: string;
}) {
  const attribution = theatreAttribution(incident.attribution, incident.attribution_confidence);
  return (
    <div className="event">
      <div className="event-top">
        <span className="event-name">{incident.asset_name ?? "Unnamed facility"}</span>
        <span className="num" style={{ fontSize: 11, color: "var(--text-dim)", whiteSpace: "nowrap" }}>
          {fmtDate(incident.date)}
        </span>
      </div>
      <div className="event-meta">
        <span className="tag" style={{ color: CAUSE_COLOR[incident.cause], borderColor: "var(--line)" }}>
          {titleCase(incident.cause)}
        </span>
        <span className={`tag ${incident.confidence}`}
              title="The older evidence label (the index's own method), not Evidence Confidence">{incident.confidence}</span>
        {incident.date_precision === "month" && <span className="tag">month precision</span>}
        {incident.conflicting_reports && <span className="tag conflict">sources conflict</span>}
        {incident.part_of_unenumerated_series && (
          <span className="tag" title={
            incident.unenumerated_series_total
              ? `The source reports at least ${incident.unenumerated_series_total} strikes on `
                + `this facility but dates only ${incident.series_events_extracted}. The rest `
                + `cannot become events here, so this is a known undercount.`
              : "The source reports more strikes than it dates. Known undercount."}>
            {incident.unenumerated_series_total
              ? `${incident.series_events_extracted} of ≥${incident.unenumerated_series_total} dated`
              : "series undercounted"}
          </span>
        )}
        {showRegion && regionName && <span className="tag">{regionName}</span>}
      </div>
      {attribution && (
        <div style={{ fontSize: 10.5, color: "var(--text-faint)", marginTop: 4 }}>
          {attribution.line}
        </div>
      )}
      {incident.notes && (
        <div style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4, lineHeight: 1.45 }}>
          {readerText(incident.notes)}
        </div>
      )}
      {incident.sources.length > 0 ? (
        <div className="src-list">
          {incident.sources.slice(0, 3).map((s, n) => (
            <a key={n} href={s.url} target="_blank" rel="noreferrer noopener">
              ↗ {s.publisher || s.title || hostOf(s.url)}
            </a>
          ))}
        </div>
      ) : (
        <div style={{ fontSize: 10, color: "var(--text-faint)", marginTop: 4 }}>
          No direct citation captured — listed in source table without a per-event reference
        </div>
      )}
    </div>
  );
}

/** Reader words for a theatre incident's attribution (iteration 23, C6 / F6 / XL-06).
 *
 *  The curated file's `attribution_confidence` is a label typed by hand with no test of
 *  independent confirmation behind it: 38 curated strikes, most resting on one article, carried
 *  "confirmed" and rendered "(confirmed) — reported, not independently confirmed". The label is
 *  not read by the score. On screen every theatre attribution reads as reported; "possible" and
 *  "unverified" keep their doubt. Null when no attribution is reported. */
export function theatreAttribution(
  attribution: string | null | undefined, confidence: string | null | undefined,
): { label: string; line: string } | null {
  if (attribution !== "reported_ukrainian_strike") return null;
  const doubtful = confidence === "possible" || confidence === "unverified";
  const label = doubtful ? "Possibly a Ukrainian strike, as reported" : "Reported Ukrainian strike";
  return { label, line: `Attribution: ${label.charAt(0).toLowerCase()}${label.slice(1)} — media reporting of responsibility, not independent confirmation` };
}

export function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${fmtNum(value, 2)}%`;
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url.slice(0, 40);
  }
}

/** "Explain this number" affordance (iteration 11 §2). Quiet on purpose: it sits beside many
 *  figures, and a loud repeated button would compete with the data it annotates. */
export function ExplainButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button
      className="explain-btn"
      onClick={(e) => { e.stopPropagation(); onClick(); }}
      title={`Explain ${label}`}
      aria-label={`Explain ${label}`}
    >
      explain
    </button>
  );
}
