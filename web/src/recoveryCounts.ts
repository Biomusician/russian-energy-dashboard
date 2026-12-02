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
