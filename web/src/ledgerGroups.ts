import type { BuildChange, ChangeNature } from "./types";

/** The build ledger's rows, grouped under the heading a reader sees (Evidence Inspector).
 *
 *  Grouped by nature, with one exception: a moved scoring-code fingerprint (`scoring_code_changed`)
 *  is natured `methodology` so the movement is never called time decay or data, but the code it
 *  hashes includes the explanation text, so "The measurement changed" would claim more than is
 *  known (iteration 24 fix round). It gets a heading of its own that says so. */

export interface LedgerGroup {
  key: ChangeNature | "code";
  label: string;
  blurb: string;
  rows: BuildChange[];
}

const COPY: Record<LedgerGroup["key"], { label: string; blurb: string }> = {
  world: {
    label: "The world changed",
    blurb: "Something happened and was reported: a new event, or an observed restoration.",
  },
  data: {
    label: "The record changed",
    blurb: "What we assert changed; the world did not. A correction, a new source, a withdrawal.",
  },
  methodology: {
    label: "The measurement changed",
    blurb: "We changed how the index is computed. Movement here is ours, not the world's.",
  },
  code: {
    label: "The code behind the index changed",
    blurb: "The code that computes the index, or the code that explains it, changed. Whether the "
      + "measurement itself changed is not established, so the movement is not attributed.",
  },
  time_progression: {
    label: "Time passed",
    blurb: "The model's weight for a disruption fades as the days pass. Never evidence of repair.",
  },
};

const CODE_CATEGORIES = new Set(["scoring_code_changed"]);
const ORDER: LedgerGroup["key"][] = ["world", "data", "methodology", "code"];

/** Non-empty groups, in reading order. Time progression is said in the ledger's head, not here. */
export function ledgerGroups(changes: BuildChange[]): LedgerGroup[] {
  const keyOf = (c: BuildChange): LedgerGroup["key"] =>
    CODE_CATEGORIES.has(c.category) ? "code" : c.nature;
  return ORDER
    .map((key) => ({ key, ...COPY[key], rows: changes.filter((c) => keyOf(c) === key) }))
    .filter((g) => g.rows.length > 0);
}
