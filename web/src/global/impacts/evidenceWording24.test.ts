import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { attributionCapText } from "./AttributionLine";
import { confidenceLimitText } from "./ConfidenceChip";
import { impactDateText, impactRecoveryLine } from "./model";
import { registerVocabularies } from "./vocab";
import { uniformConfidenceNote } from "../evidence";
import type { Attribution, ConfidenceMethod, EvidenceConfidence, ImpactRecord, ImpactsPayload } from "./types";

/** Evidence wording, iteration 24 (UX red team: UX-02, UX-05, UX-13). Pure functions over the
 *  served shapes, read from the synthetic e2e fixture the pipeline writes. */

const FIX = new URL("../../../e2e/fixtures/impacts22/global/", import.meta.url);
const read = <T,>(name: string): T => JSON.parse(readFileSync(fileURLToPath(new URL(name, FIX)), "utf-8")) as T;
const payload = read<ImpactsPayload>("impacts.json");
const method = read<ConfidenceMethod>("evidence_confidence.json");
const all: ImpactRecord[] = [...payload.records, ...(payload.attempts ?? [])];
// The served absence words, as the page registers them: an absence word is not a description.
registerVocabularies(payload.vocabularies);

function conf(over: Partial<EvidenceConfidence> & { basis?: string }): EvidenceConfidence {
  const { basis = "reviewed", ...rest } = over;
  return {
    category: "MODERATE", label: "Moderate", score: 80, disputed: false, reason: null, cap: null, reasons: [],
    components: { directness: { tier: "independent", points: 28 }, origins: { count: 3, points: 25, basis },
      effect: { specificity: "quantified", points: 15 }, opened: { points: 10 }, contemporaneous: { points: 10, dated: "at_the_time" } },
    ...rest,
  };
}

describe("the attempt label says what the class means (UX-02)", () => {
  it("never says 'attempt', and names the service itself", () => {
    expect(payload.attempts_label).toBe("INCIDENT — NO REPORTED DISRUPTION OF THE SERVICE ITSELF");
    const kind = payload.vocabularies.record_kinds.find((k) => k.id === "attempt_no_service_impact")!;
    expect(kind.label).not.toMatch(/attempt/i);
    expect(kind.definition).toMatch(/does not mean the attack failed/);
    expect(kind.definition).toMatch(/Billing, customer, website or other business systems may have been affected/);
  });

  it("no served field note keeps the retired 'attempt' wording, and the list's note uses the label (UX-RT-03)", () => {
    // Iteration 24 red team: the field note still read "Documented attempts with no reported service
    // disruption", and the atlas printed it under the section note that had replaced those words.
    const notes = payload.field_notes ?? {};
    expect(Object.keys(notes).length).toBeGreaterThan(0);
    for (const [k, v] of Object.entries(notes)) {
      expect(v, k).not.toMatch(/Documented attempts|Attempts with no effect|no reported service disruption/i);
    }
    expect(notes.attempts).toContain(payload.attempts_label!);
    expect(notes.attempts).toMatch(/does not mean the attack failed/);
  });

  it("one test for both lists: a disruption includes a degraded delivery function with supply continuing", () => {
    const d = payload.vocabularies.record_kinds.find((k) => k.id === "disruption")!;
    expect(d.definition).toMatch(/even where end-user supply continued/);
  });
});

describe("the abstraction rule names the records it covers (UX-03)", () => {
  it("kinetic attack or physical sabotage, and says cyber records are not covered", () => {
    const p = payload.vocabularies.publication_policies.find((k) => k.id === "country_abstracted")!;
    expect(p.definition).toMatch(/kinetic-attack or physical-sabotage/);
    expect(p.definition).toMatch(/A cyber record is not covered by this rule/);
    expect(payload.scope_statement).not.toMatch(/\bAn attack or sabotage record\b/);
    expect(payload.caveats.join(" ")).toMatch(/Cyber records follow the cyber rules/);
  });
});

describe("an impact record says what its recovery state is (UX-05)", () => {
  it("abstracted: no later status; an observed end by day or by month", () => {
    const abstracted = all.find((r) => r.publication_policy === "country_abstracted")!;
    expect(impactRecoveryLine(abstracted)).toMatchObject({ label: "Later status", state: "Not published" });
    const plain = payload.records.find((r) => r.publication_policy === "standard" && r.record_kind === "disruption")!;
    const ended = impactRecoveryLine({ ...plain, date_end: "2024-03-02" });
    expect(ended.state).toBe("Ended 2 Mar 2024");
    expect(ended.text).toMatch(/observed end, not an estimate/);
    // Review finding: a month-precision end ("2023-08") fell through to "Not yet researched".
    const byMonth = { ...plain, date: "2022-07", date_precision: "month", date_end: "2023-08" };
    expect(impactRecoveryLine(byMonth).state).toBe("Ended Aug 2023");
    expect(impactRecoveryLine(byMonth).text).toMatch(/ended in Aug 2023 \(the month only\)/);
    expect(impactDateText(byMonth)).toBe("Jul 2022 – Aug 2023");
  });

  it("no end: says no cited source gives one, points to the card's own elements, never 'not yet researched'", () => {
    // Review finding: a record whose Reported effect describes a return said "Not yet researched",
    // which Help defines as nobody having looked, and pointed to a "service line" the card does not have.
    const plain = payload.records.find((r) => r.publication_policy === "standard" && r.record_kind === "disruption")!;
    const open = impactRecoveryLine({ ...plain, date_end: null,
      effect: "The line was reconnected by 14:30 but power took more than six hours to return to all affected areas.",
      civilian_service_impact: [] });
    expect(open.state).toBe("No end date in the cited sources");
    expect(`${open.state} ${open.text}`).not.toMatch(/not yet researched|no public evidence|none was found|service line/i);
    expect(open.text).toMatch(/is under Reported effect\./);
    expect(open.text).toMatch(/not a finding that the disruption continued/);
    const withDuration = impactRecoveryLine({ ...plain, date_end: null, effect: "Power was lost.",
      civilian_service_impact: [{ service: "electricity", geographic_scope: "regional", affected: null,
        duration_text: "about six hours", source_refs: [] }] });
    expect(withDuration.text).toMatch(/under Reported effect and the duration under Civilian-service impact\./);
    // An absence word in the duration is not a description of restoration.
    const absent = impactRecoveryLine({ ...plain, date_end: null, effect: "Power was lost.",
      civilian_service_impact: [{ service: "electricity", geographic_scope: "regional", affected: null,
        duration_text: "not_researched", source_refs: [] }] });
    expect(absent.text).not.toMatch(/Civilian-service impact/);
  });

  it("an incident with no service disruption never says there was nothing to recover from, and keeps a sourced end", () => {
    // Review finding: billing or customer systems may have been affected, and the Nova Scotia Power
    // record's sourced end (2026-03-31) was discarded behind "nothing to recover from".
    const attempt = { ...(payload.attempts ?? [])[0], date: "2025-04-25", date_precision: "day", date_end: null };
    const open = impactRecoveryLine(attempt);
    expect(open.state).toBe("Service: not applicable");
    expect(open.text).not.toMatch(/nothing to recover/);
    expect(open.text).toMatch(/such as billing or customer systems/);
    const ended = impactRecoveryLine({ ...attempt, date_end: "2026-03-31" });
    expect(ended.state).toBe("Ended 31 Mar 2026");
    expect(ended.text).toMatch(/^No disruption of the service itself is reported\. A cited source reports/);
    expect(ended.text).toMatch(/ended on 31 Mar 2026: an observed end, not an estimate\./);
  });

  it("an abstracted record's line carries no restart, repair or operating word", () => {
    const abstracted = all.find((r) => r.publication_policy === "country_abstracted")!;
    const l = impactRecoveryLine({ ...abstracted, date_end: "2024-03-02" });
    expect(`${l.state} ${l.text}`).not.toMatch(/restart|repair|back online|operat|ended/i);
  });
});

describe("a uniform Moderate says it is a limit, and the two scales are named (UX-13)", () => {
  it("the chip says when the category is held, and when independence was not reviewed", () => {
    expect(confidenceLimitText(conf({ basis: "publishers", cap: "origins_not_reviewed" })))
      .toBe("held at Moderate: independence of the sources not reviewed");
    expect(confidenceLimitText(conf({ basis: "publishers" }))).toBe("independence of the sources not reviewed");
    expect(confidenceLimitText(conf({ category: "HIGH", label: "High" }))).toBeNull();
    expect(confidenceLimitText({ ...conf({}), category: null })).toBeNull();
  });

  it("the summary says the shared category is partly the limit, with the count held at it", () => {
    const held = { evidence_confidence: conf({ basis: "publishers", cap: "origins_not_reviewed" }) };
    const earned = { evidence_confidence: conf({ basis: "publishers" }) };
    expect(uniformConfidenceNote([held, earned, earned], "Moderate")).toBe(
      " No record here has had the independence of its sources reviewed, and Moderate is the most such a record can be: "
      + "1 of the 3 is held at Moderate by that rule, so the shared category is partly that limit, not equal evidence.");
    expect(uniformConfidenceNote([earned], "Moderate")).toBe(" No record here has had the independence of its sources reviewed.");
    expect(uniformConfidenceNote([held, { evidence_confidence: conf({}) }], "Moderate")).toBe("");
  });

  it("an attribution below High says why, from the served method", () => {
    const attributed: Attribution = { status: "ATTRIBUTED", actor: "Example State", actor_type: "state", basis: ["government"],
      as_of: "2022-05-10", statement: null, competing: [], source_refs: [], confidence: "MODERATE" };
    const why = attributionCapText(attributed, method)!;
    expect(why).toMatch(/^Why not high: high needs /);
    expect(why).toMatch(/a second attribution of a different kind/);
    const assessed: Attribution = { ...attributed, status: "ASSESSED" };
    expect(attributionCapText(assessed, method)).toMatch(/^Why not higher: the status caps it\./);
    expect(attributionCapText({ ...attributed, confidence: "HIGH" }, method)).toBeNull();
    expect(attributionCapText(attributed, null)).toBeNull();
  });
});
