import type { RecoveryEvent, RecoveryStats } from "./types";

/** The recovery-outcome counts, each read from the field that counts exactly that claim
 *  (iteration 24 red team, M-01). "Fully reconstituted", "substantially restored" and "partial
 *  restart" are three different claims a source can make, and a reported restart is not full
 *  reconstitution. Before this fix `full_reconstitution_episodes` also counted substantially
 *  restored episodes (10 served where the evidence had 2), and the views called all of them
 *  reconstitutions. Pure, so the rule is tested without a browser. */

type Counts = Pick<RecoveryStats, "full_reconstitution_episodes" | "substantially_restored_episodes"
  | "partial_restart_episodes">;

/** Episodes a source reports fully reconstituted, or null for a payload built before the fix: in
 *  that payload the field also counted substantially restored episodes, and printing it under a
 *  "fully reconstituted" label would repeat the error. Such a payload serves no
 *  `substantially_restored_episodes`, which is how it is recognised. */
export function fullReconstitutions(rs: Counts): number | null {
  return rs.substantially_restored_episodes == null ? null : rs.full_reconstitution_episodes;
}

/** Episodes reported substantially restored and not fully reconstituted; null when not served. */
export function substantialRestorations(rs: Counts): number | null {
  return rs.substantially_restored_episodes ?? null;
}

/** A count, or a dash when the build does not serve it: unavailable is not zero. */
export function countText(n: number | null): string {
  return n == null ? "—" : String(n);
}

const RESTORED = new Set(["substantially_restored", "fully_reconstituted"]);

/** Whether a recovery-log row is evidence in its own right. A payload built before the M-02 fix
 *  also emitted a "restoration" row for a partial-restart record (its observed_date is the
 *  restart), so one restart appeared twice, once as a restoration; that row is dropped here, and a
 *  payload built after the fix has none to drop. */
export function isOwnEvidenceRow(e: Pick<RecoveryEvent, "evidence_date_kind" | "recovery_status">): boolean {
  return e.evidence_date_kind === "partial_restart" || RESTORED.has(e.recovery_status ?? "");
}

/** The tag on a recovery-log row: which claim the source made, never a generic "restored". */
export function evidenceRowLabel(e: Pick<RecoveryEvent, "evidence_date_kind" | "recovery_status">): string {
  if (e.evidence_date_kind === "partial_restart") return "partial restart";
  return e.recovery_status === "fully_reconstituted" ? "fully reconstituted" : "substantially restored";
}

/** What the full-reconstitution count does and does not include, in one sentence. */
export function reconstitutionTitle(rs: Counts): string {
  const sub = substantialRestorations(rs);
  if (sub == null) {
    return "This version of the data does not separate full reconstitution from substantial restoration, so no full-reconstitution count is shown.";
  }
  return `Episodes a source reports fully reconstituted. ${sub} more ${sub === 1 ? "is" : "are"} reported substantially `
    + `restored and ${rs.partial_restart_episodes} as a partial restart; neither is full reconstitution, and neither is counted here.`;
}

// ---- class medians and the "modelled" label (iteration 24 red team, second round) ------------

const FAMILY_WORDS: Record<string, string> = {
  facility_reconstitution: "facility reconstitution",
  unit_restart: "unit restart",
  service_restoration: "service restoration",
  partial_operations: "partial operations resumed",
  flow_rerouting: "flow rerouting",
  estimate: "estimate",
  unknown: "unclassified evidence",
};

function familyWords(f: string): string {
  return FAMILY_WORDS[f] ?? f.replace(/_/g, " ");
}

/** The tooltip on a class median. The build serves a class median only when every observed episode
 *  in the class is one evidence family (RE-05), and the tooltip names it: "Refining 47d median"
 *  used to pool a physical reconstitution with three unit restarts. */
export function classMedianTitle(family: string | null | undefined): string {
  return family
    ? `Median of this class's own observed episodes, all ${familyWords(family)} evidence`
    : "Median of this class's own observed episodes";
}

/** A class whose observed episodes mix evidence families shows no class median: each family's own
 *  median where that family clears the gate, and its individual durations otherwise (RE-05). */
export function mixedClassText(byFamily: Record<string, number[]>, medianByFamily: Record<string, number>): string {
  const parts = Object.entries(byFamily).map(([f, v]) => (medianByFamily[f] != null
    ? `${familyWords(f)} ${medianByFamily[f]}d median, n=${v.length}`
    : `${familyWords(f)} ${v.join(", ")}d, n=${v.length}`));
  return `mixed evidence, no class median: ${parts.join(" · ")}`;
}

export const MIXED_CLASS_TITLE =
  "This class's observed episodes are of different evidence families (for example a unit restart and a "
  + "facility reconstitution). They measure different endpoints, so no single class median is shown; each "
  + "family's own durations are, with a median only where that family alone has enough episodes.";

/** What "modelled" means under the recovery-evidence bars (RE-08). It used to say "no source-reported
 *  timing exists", beside facilities whose cards show a reported partial restart: those reports are
 *  shown but, by rule, do not drive the decay. `reported` is the build's own count of them. */
export function modelledMeaning(reported: number | null | undefined): string {
  const base = "'Modelled' means no observed restoration or sourced estimate drives the decay, so a generic "
    + "per-sector assumption was used.";
  if (!reported) return base;
  return `${base} ${reported} of these ${reported === 1 ? "facility carries" : "facilities carry"} a partial-restart `
    + "or undated restoration report that is shown but does not drive the decay.";
}
