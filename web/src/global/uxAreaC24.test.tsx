import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import ResearchCoverage from "./ResearchCoverage";
import type { CountryBundle, CountrySystem, ResearchLane, ResearchPass } from "./manifest";
import { coveredThroughLine, heldLineText, latestLanes } from "./laneCoverage";
import { linkClearedNote, type FilterDef } from "./recordFilters";
import { LONG_LIST, LongList, sheetOrder } from "./RecordFilterBar";
import { HELP_SECTIONS } from "./help/content";
import { IMPACT_FILTERS_NOT_IN_LINK } from "./countryOverview";
import { TAB_LABEL, fragmentTab } from "./countryTabs";
import { exploreAttribution, zoomHint } from "./homeSelection";
import { impactAnchor, recordFromAnchor } from "./impacts/model";
import { ImpactCard } from "./impacts/ImpactCard";
import type { ImpactRecord } from "./impacts/types";

/** Iteration 24, UX area C: country, compare, navigation, mobile. Each block names its finding. */

const DATA = new URL("../../public/data/", import.meta.url);
const read = (p: string) => JSON.parse(readFileSync(fileURLToPath(new URL(p, DATA)), "utf-8"));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&").replace(/\s+/g, " ");

const lane = (x: Partial<ResearchLane>): ResearchLane => ({
  lane: "T1", universe_kind: "declared_query_set", execution: "declared_search_complete",
  source_window: "no_census_exists", languages_required: ["en"], languages_executed: ["en"],
  queries_declared: 4, queries_run: 4, covered_through: "2026-11-11", ...x,
});
const pass = (lanes: ResearchLane[]): ResearchPass => ({ date: "2026-11-12", kind: "systematic", status: "partial", lanes } as unknown as ResearchPass);

describe("UX-08: the earliest covered-through date is in the summary", () => {
  it("names the earliest date and its group when the groups differ, never only the latest", () => {
    const rows = latestLanes([pass([lane({ lane: "A1" }), lane({ lane: "A6", covered_through: "2026-07-14" }), lane({ lane: "A2" })])]);
    const line = coveredThroughLine(rows)!;
    expect(line).toContain("the earliest is 14 Jul 2026 (A6)");
    expect(line).toContain("the latest 11 Nov 2026");
  });
  it("says a group that reached no date apart, and folds nothing into a date", () => {
    const line = coveredThroughLine(latestLanes([pass([lane({ lane: "A1" }), lane({ lane: "A3", covered_through: undefined })])]))!;
    expect(line).toContain("Every source group that reached a date is covered through 11 Nov 2026.");
    expect(line).toContain("One source group reached no date in full (A3).");
  });
  it("one shared date is one sentence; no group, no line", () => {
    expect(coveredThroughLine(latestLanes([pass([lane({ lane: "A1" }), lane({ lane: "A2" })])]))).toBe("Every source group is covered through 11 Nov 2026.");
    expect(coveredThroughLine([])).toBeNull();
  });
  it("Iran's served research tab shows IR6's earlier date in the summary and says Recorded in pass", () => {
    const sys = read("systems/ir/system.json") as CountrySystem;
    const rows = latestLanes(sys.research_log.passes);
    const ir6 = rows.find((r) => r.lane.lane === "IR6");
    expect(ir6, "IR6 is served").toBeTruthy();
    const dated = rows.map((r) => r.lane.covered_through).filter((d): d is string => !!d).sort();
    const bundle = { system: sys, events: [], episodes: [], regions: { type: "FeatureCollection", features: [] } } as unknown as CountryBundle;
    const out = text(renderToStaticMarkup(<ResearchCoverage bundle={bundle} />));
    if (dated[0] !== dated.at(-1)) {
      const earliestIds = rows.filter((r) => r.lane.covered_through === dated[0]).map((r) => r.lane.lane).join(", ");
      expect(out).toContain(`(${earliestIds})`);
    }
    expect(out).not.toMatch(/\bLogged in\b(?! an earlier format)/);
    expect(out).toContain("Each state describes a source group as a whole.");
  });
});

describe("UX-15: the pass sentence says which pass and gives its own count", () => {
  it("names the latest pass, its accepted count, and that the published total spans every pass", () => {
    const s = heldLineText({ candidates: 28, accepted: 3, held: 17, rejected: 5, duplicate: 3 }, "2026-11-10", 27);
    expect(s).toContain("In the latest research pass (10 Nov 2026), 28 candidate records were looked at");
    expect(s).toContain("3 were accepted for publication");
    expect(s).toContain("17 are not shown");
    expect(s).toContain("The 27 published records come from every pass so far, not only this one.");
    expect(s).not.toContain("or published");
  });
  it("without an accepted count it cannot split the pass's published share out, and says so as before", () => {
    const s = heldLineText({ candidates: 5, held: 0 }, "2026-11-10", 0);
    expect(s).toContain("none is held back");
    expect(s).toContain("out of scope or published");
    expect(s).not.toContain("come from every pass");
  });
});

describe("UX-11: the phone sheet puts long lists last", () => {
  it("a list longer than LONG_LIST moves after the short ones, which keep their order", () => {
    const opts = (n: number) => Array.from({ length: n }, (_, i) => ({ value: `v${i}`, label: `V${i}` }));
    const defs: FilterDef<unknown>[] = [
      { kind: "date", id: "date", label: "Date", start: () => "2024-01-01" },
      { kind: "choice", id: "country", label: "Country", options: opts(LONG_LIST + 1), values: () => [] },
      { kind: "choice", id: "sector", label: "Sector", options: opts(5), values: () => [] },
      { kind: "choice", id: "cause", label: "Cause family", options: opts(LONG_LIST), values: () => [] },
    ];
    expect(sheetOrder(defs).map((d) => d.id)).toEqual(["date", "sector", "cause", "country"]);
  });
});

describe("UX-06: impact records have a link of their own", () => {
  it("the fragment round-trips, and a filter cleared for it is said by name", () => {
    expect(recordFromAnchor(`#${impactAnchor("imp-2026-01-14-ukr-electricity-attack-f219c3")}`)).toBe("imp-2026-01-14-ukr-electricity-attack-f219c3");
    const defs: FilterDef<unknown>[] = [{ kind: "choice", id: "cause", label: "Cause", options: [], values: () => [] }];
    expect(linkClearedNote(defs, ["cause"])).toBe("The linked record was hidden by the Cause filter, so that filter was cleared to show it.");
  });
  it("a linkable card offers Link to this record, pointing at its own anchor; a plain card does not", () => {
    const rec = (read("global/impacts.json").records as ImpactRecord[])[0];
    const on = renderToStaticMarkup(<ImpactCard record={rec} linkable />);
    expect(on).toContain(`href="#${impactAnchor(rec.impact_id)}"`);
    expect(text(on)).toContain("Link to this record");
    expect(text(renderToStaticMarkup(<ImpactCard record={rec} />))).not.toContain("Link to this record");
  });
  it("an attack record's link carries only its opaque id", () => {
    const abstracted = (read("global/impacts.json").records as ImpactRecord[]).filter((r) => r.publication_policy === "country_abstracted");
    for (const r of abstracted) {
      const html = renderToStaticMarkup(<ImpactCard record={r} linkable />);
      const href = /href="(#impact-[^"]+)"/.exec(html)?.[1] ?? "";
      expect(href).toBe(`#impact-${r.impact_id}`);
      // The opaque form: country, date, sector, a kind word and a hash; no place or operator.
      expect(r.impact_id).toMatch(/^imp-\d{4}-\d{2}-\d{2}-[a-z]{3}-[a-z_]+-(attack|event|sabotage)-[0-9a-f]{6}$/);
    }
  });
});

describe("Review fixes: links say what they carry, and a tab's fragment does not outlive it", () => {
  it("Help's Copy view link line names the one view whose filters stay on the page, by the tab's own label", () => {
    const items = HELP_SECTIONS.flatMap((s) => s.blocks).flatMap((b) => (b.kind === "list" ? b.items : []));
    const line = items.find((t) => t.startsWith("“Copy view link”"))!;
    expect(line).toContain("its filters");
    expect(line).toContain(`“${TAB_LABEL.impacts}” tab: they stay on the page`);
    expect(IMPACT_FILTERS_NOT_IN_LINK).toContain("copied view link opens this tab with every impact record shown");
  });
  it("a record's or a tab's fragment names its tab; the prefixes are the anchors' own", () => {
    expect(fragmentTab(`#${impactAnchor("imp-2025-04-25-can-electricity-x")}`)).toBe("impacts");
    expect(fragmentTab("#ev-2024-01-01-us-x")).toBe("events");
    expect(fragmentTab("#tab-research")).toBe("research");
    expect(fragmentTab("tab-method")).toBe("method");
    for (const other of ["", "#", "#impact-", "#ev-", "#tab-sources", "#country-details"]) expect(fragmentTab(other)).toBeNull();
  });
  it("a long list in the phone sheet opens already expanded only when one of its values is chosen", () => {
    const def: FilterDef<unknown> & { kind: "choice" } = { kind: "choice", id: "country", label: "Country",
      options: Array.from({ length: LONG_LIST + 1 }, (_, i) => ({ value: `v${i}`, label: `V${i}` })), values: () => [] };
    expect(renderToStaticMarkup(<LongList def={def} chosen>x</LongList>)).toMatch(/<details[^>]* open=""/);
    expect(renderToStaticMarkup(<LongList def={def} chosen={false}>x</LongList>)).not.toMatch(/ open=""/);
    expect(text(renderToStaticMarkup(<LongList def={def} chosen={false}>x</LongList>))).toContain(`Show ${LONG_LIST + 1} country options`);
  });
});

describe("UX-16: touch wording", () => {
  it("a finger is told about fingers, a mouse about Ctrl and the wheel", () => {
    expect(zoomHint(true)).not.toMatch(/Ctrl|scroll/);
    expect(exploreAttribution(true)).toContain("Two fingers");
    expect(exploreAttribution(false)).toContain("Ctrl (⌘) + scroll zooms.");
  });
});
