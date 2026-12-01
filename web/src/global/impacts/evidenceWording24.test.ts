import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { attributionCapText } from "./AttributionLine";
import { confidenceLimitText } from "./ConfidenceChip";
import { impactRecoveryLine } from "./model";
import { uniformConfidenceNote } from "../evidence";
import type { Attribution, ConfidenceMethod, EvidenceConfidence, ImpactRecord, ImpactsPayload } from "./types";

/** Evidence wording, iteration 24 (UX red team: UX-02, UX-05, UX-13). Pure functions over the
 *  served shapes, read from the synthetic e2e fixture the pipeline writes. */

const FIX = new URL("../../../e2e/fixtures/impacts22/global/", import.meta.url);
const read = <T,>(name: string): T => JSON.parse(readFileSync(fileURLToPath(new URL(name, FIX)), "utf-8")) as T;
const payload = read<ImpactsPayload>("impacts.json");
const method = read<ConfidenceMethod>("evidence_confidence.json");
const all: ImpactRecord[] = [...payload.records, ...(payload.attempts ?? [])];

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
  it("abstracted: no later status; attempt: not applicable; an observed end; otherwise not yet researched", () => {
    const abstracted = all.find((r) => r.publication_policy === "country_abstracted")!;
    expect(impactRecoveryLine(abstracted)).toMatchObject({ label: "Later status", state: "Not published" });
    const attempt = (payload.attempts ?? [])[0];
    expect(impactRecoveryLine(attempt).state).toBe("Not applicable");
    const plain = payload.records.find((r) => r.publication_policy === "standard" && r.record_kind === "disruption")!;
    const ended = impactRecoveryLine({ ...plain, date_end: "2024-03-02" });
    expect(ended.state).toBe("Ended 2 Mar 2024");
    expect(ended.text).toMatch(/observed end, not an estimate/);
    const open = impactRecoveryLine({ ...plain, date_end: null });
    expect(open.state).toBe("Not yet researched");
    // Never "researched, none found": the layer has no recovery-research step.
    expect(open.text).toMatch(/no separate research into restoration/);
    expect(`${open.state} ${open.text}`).not.toMatch(/no public evidence|none was found/i);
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
