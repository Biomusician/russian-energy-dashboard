import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { STATUS, cardFor, indexWorld, stateOf } from "./homeSelection";
import { IMPACT_INCIDENTS_ANCHOR, impactIncidentsHref } from "./router";
import { fmtEventDate } from "./EventCard";
import { COUNTRY_EVENT_FIELDS } from "./recordCsv";
import { attacksNotPlacedText } from "./countryCopy";
import type { CountryEvent, CountrySystem, Manifest } from "./manifest";

/** Iteration 24 red team: the home's attempt-only card, the partial-return date line and the empty
 *  governorate of a campaign system (UX-RT-05, UX-RT-08, M-05 / AB-09). */

const DATA = new URL("../../public/data/", import.meta.url);
const read = (p: string) => JSON.parse(readFileSync(fileURLToPath(new URL(p, DATA)), "utf-8"));
const src = (p: string) => readFileSync(fileURLToPath(new URL(p, import.meta.url)), "utf-8");
const manifest = read("global/manifest.json") as Manifest;
const world = read("global/world.geojson") as GeoJSON.FeatureCollection;

describe("UX-RT-05: an incident-only country's card says what it holds and opens it", () => {
  const idx = indexWorld(world);
  const units = (manifest.impact_presence?.attempt_only ?? []).filter((u) => stateOf(u, idx, manifest) === "attempt_only");

  it("the served manifest has such a country outside every system", () => {
    expect(units.length).toBeGreaterThan(0);
  });

  it("its status says incident records, never 'No published impact record'", () => {
    expect(STATUS.attempt_only).not.toBe(STATUS.no_record);
    expect(STATUS.attempt_only).not.toMatch(/No published impact record/);
    expect(STATUS.attempt_only).toMatch(/Incident records only/);
    // A status is never "no disruption": the home's card test forbids that phrasing.
    expect(STATUS.attempt_only).not.toMatch(/\bno (reported )?disruptions?\b/i);
  });

  it("its one action opens the Atlas's incident section, not the Atlas's top", () => {
    for (const u of units) {
      const card = cardFor(u, idx, manifest)!;
      expect(card.status).toBe(STATUS.attempt_only);
      const hrefs = card.actions.map((a) => a.href);
      expect(hrefs, u).toContain(impactIncidentsHref());
      expect(hrefs, u).not.toContain("?view=impacts");
      for (const h of hrefs) expect(h).not.toContain("f.country");
    }
    expect(impactIncidentsHref()).toBe(`?view=impacts#${IMPACT_INCIDENTS_ANCHOR}`);
  });

  it("the Atlas's incident section carries that anchor and opens on it", () => {
    const atlas = src("./impacts/ImpactAtlas.tsx");
    expect(atlas).toMatch(/className="panel atlas-attempts" id=\{IMPACT_INCIDENTS_ANCHOR\}/);
    expect(atlas).toMatch(/window\.location\.hash !== `#\$\{IMPACT_INCIDENTS_ANCHOR\}`/);
  });

  it("the home reads the manifest only: it never loads the impact corpus to do this", () => {
    const home = src("./homeSelection.ts");
    expect(home).not.toMatch(/impacts\/|loadImpacts/);
  });
});

describe("UX-RT-08: a partial return is not shown as the end of the event", () => {
  const base = {
    date: "2026-08-25", date_precision: "day", date_end: "2026-09-13",
    recovery: { research_status: "EVIDENCE_FOUND", kind: "partial_restart", date: "2026-09-13", evidence: null, url: null },
  } as unknown as CountryEvent;

  it("onset, then the partial restart marked, never a closed span", () => {
    expect(fmtEventDate(base)).toBe("25 Aug 2026 · partial restart 13 Sep 2026");
    const restoration = { ...base, recovery: { ...base.recovery, kind: "partial_restoration" } } as CountryEvent;
    expect(fmtEventDate(restoration)).toBe("25 Aug 2026 · partial restoration 13 Sep 2026");
  });

  it("a full restart or no recovery evidence keeps the span; a month-precision onset stays a month", () => {
    const full = { ...base, recovery: { ...base.recovery, kind: "full_restart" } } as CountryEvent;
    expect(fmtEventDate(full)).toBe("25 Aug 2026 – 13 Sep 2026");
    const month = { ...base, date: "2024-06", date_precision: "month", date_end: "2025-09-03",
      recovery: { ...base.recovery, date: "2025-09-03" } } as CountryEvent;
    expect(fmtEventDate(month)).toBe("Jun 2024 · partial restart 3 Sep 2025");
  });

  it("no served partial-return record shows a closed span", () => {
    let checked = 0;
    for (const s of manifest.systems.filter((x) => x.kind === "country")) {
      const events = read(`${s.root}/events.json`) as { events?: CountryEvent[] } | CountryEvent[];
      for (const e of Array.isArray(events) ? events : events.events ?? []) {
        if (!e.date_end || !/^partial_/.test(e.recovery?.kind ?? "")) continue;
        checked += 1;
        expect(fmtEventDate(e), e.event_id).not.toContain("–");
      }
    }
    expect(checked).toBeGreaterThan(0);
  });

  it("the CSV dictionary says date_end can be the day of a partial return", () => {
    expect(COUNTRY_EVENT_FIELDS.date_end).not.toBe("The last day of the event, where the sources give one.");
    expect(COUNTRY_EVENT_FIELDS.date_end).toMatch(/partial_restart or partial_restoration/);
    expect(COUNTRY_EVENT_FIELDS.date_end).toMatch(/not the end of the disruption/);
  });
});

describe("M-05 / AB-09: an empty governorate says attacks are kept for the country as a whole", () => {
  it("says so only where precision_policy.kinetic is country, naming the unit", () => {
    expect(attacksNotPlacedText("country", "governorate")).toMatch(/never placed in a governorate/);
    expect(attacksNotPlacedText("country", "governorate")).toMatch(/national list/);
    expect(attacksNotPlacedText("admin1", "state")).toBeNull();
    expect(attacksNotPlacedText(undefined, "state")).toBeNull();
  });

  it("every served system that keeps attacks nationally gets it, read from its own policy", () => {
    const kept: string[] = [];
    for (const s of manifest.systems.filter((x) => x.kind === "country")) {
      const sys = read(`${s.root}/system.json`) as CountrySystem;
      const t = attacksNotPlacedText(sys.geography.precision_policy?.kinetic, sys.geography.unit_label);
      if (sys.geography.precision_policy?.kinetic === "country") { kept.push(s.id); expect(t, s.id).not.toBeNull(); }
      else expect(t, s.id).toBeNull();
    }
    expect(kept.length).toBeGreaterThan(0);
  });

  it("it never says such records exist: most of these systems serve none", () => {
    const t = attacksNotPlacedText("country", "governorate")!;
    expect(t).not.toMatch(/They are in the national list/);
    expect(t).toMatch(/Any such record is in the national list\.$/);
    // The served fact behind the wording: a system that keeps attacks nationally and serves no record at
    // all (the national list opens on the empty-corpus panel) must not be told its attacks are listed.
    let empty = 0;
    for (const s of manifest.systems.filter((x) => x.kind === "country")) {
      const sys = read(`${s.root}/system.json`) as CountrySystem;
      if (sys.geography.precision_policy?.kinetic !== "country") continue;
      const events = read(`${s.root}/events.json`) as { events?: CountryEvent[] } | CountryEvent[];
      if ((Array.isArray(events) ? events : events.events ?? []).length === 0) empty += 1;
    }
    expect(empty).toBeGreaterThan(0);
  });

  it("the country page's region view prints it from the policy, with a way to the national list", () => {
    const view = src("./CountryView.tsx");
    expect(view).toMatch(/attacksNotPlacedText\(bundle\.system\.geography\.precision_policy\?\.kinetic, unit\)/);
    expect(view).toMatch(/\{attacksNotPlaced\}\{" "\}\s*<button type="button" className="linkish" onClick=\{onClear\}>Show the national list<\/button>/);
  });
});
