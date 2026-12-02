import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { HELP_SECTIONS, type HelpBlock } from "./content";
import { GLOSSARY } from "./glossary";
import { GLOSSARY_DETAIL } from "./glossaryDetail";
import TheatreBar from "../../components/TheatreBar";
import { CONCEPT_ENTRIES, HELP_ENTRIES, searchEntries } from "../searchIndex";

/** Iteration 24 red team: what Help says about the pages it describes (UX-RT-01, -03, -04). */

function blocksText(blocks: HelpBlock[]): string[] {
  const out: string[] = [];
  for (const b of blocks) {
    if (b.kind === "p") out.push(b.text);
    else if (b.kind === "list") out.push(...b.items);
    else if (b.kind === "details") { out.push(b.summary); out.push(...blocksText(b.blocks)); }
  }
  return out;
}

/** Every sentence of Help's sections, glossary and glossary detail. */
function helpSentences(): string[] {
  const out: string[] = [];
  for (const s of HELP_SECTIONS) {
    out.push(s.answer, ...blocksText(s.blocks));
    for (const sub of s.subsections ?? []) out.push(...blocksText(sub.blocks));
  }
  for (const g of GLOSSARY) out.push(g.plain, GLOSSARY_DETAIL[g.id].detail);
  return out.flatMap((t) => t.split(/(?<=[.;:])\s+/));
}

describe("UX-RT-01: Help says what the theatre's bar has", () => {
  const bar = renderToStaticMarkup(<TheatreBar name="Russia, Belarus & Crimea" mode="map" onMode={() => {}} tools={[]} />);

  it("the theatre bar renders a Copy view link", () => {
    expect(bar).toContain(">Copy view link<");
  });

  it("so no Help sentence says the theatre page lacks one, and one says it has one", () => {
    const sentences = helpSentences();
    const lacks = sentences.filter((s) => /Russia, Belarus & Crimea/.test(s) && /\bno “Copy view link”|has no “Copy view link”|without “Copy view link”/.test(s));
    expect(lacks).toEqual([]);
    const theatre = sentences.find((s) => /Russia, Belarus & Crimea page it is among the bar's tools/.test(s));
    expect(theatre).toBeDefined();
  });

  it("and says a panel opened straight on a facility or an event is not kept", () => {
    const what = HELP_SECTIONS.find((s) => s.id === "what-to-click")!;
    const copy = blocksText(what.blocks).find((t) => t.startsWith("“Copy view link”"))!;
    expect(copy).toMatch(/panel's own “copy link”/);
    expect(copy).toMatch(/a panel opened straight on a facility or an event is not kept/);
  });
});

describe("UX-RT-03: Help uses the iteration-24 label for incidents with no service disruption", () => {
  it("no section, glossary entry or detail keeps the retired 'attempt' wording", () => {
    for (const s of helpSentences()) {
      expect(s, s).not.toMatch(/Documented attempts|Attempts with no effect|no reported service disruption/i);
    }
  });

  it("the cyber section says such an incident is listed apart and that it does not mean the attack failed", () => {
    const cyber = blocksText(HELP_SECTIONS.find((s) => s.id === "cyber")!.blocks).join(" ");
    expect(cyber).toMatch(/no reported disruption of the service itself is listed in its own section/);
    expect(cyber).toMatch(/does not mean the attack failed/);
  });
});

describe("UX-RT-04: 'publisher' finds what a country card counts", () => {
  it("search for publisher and distinct publishers finds the originating-statement entry", () => {
    for (const q of ["publisher", "distinct publishers", "independence not reviewed"]) {
      const hits = searchEntries([...CONCEPT_ENTRIES, ...HELP_ENTRIES], q).map((h) => h.entry.key);
      expect(hits, q).toContain("concept:originating-statement");
    }
  });

  it("Help's main evidence paragraph says an unreviewed count is of distinct publishers", () => {
    const main = blocksText(HELP_SECTIONS.find((s) => s.id === "evidence-confidence")!.blocks)
      .find((t) => t.startsWith("It counts originating statements"))!;
    expect(main).toBeDefined();
    expect(main).not.toMatch(/^It counts independent originating statements, not links\./);
    expect(main).toMatch(/where nobody did, the count is of distinct publishers/);
    const entry = GLOSSARY.find((g) => g.id === "originating-statement")!;
    expect(entry.plain).toMatch(/distinct publishers/);
  });
});
