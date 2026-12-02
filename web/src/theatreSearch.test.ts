import { describe, expect, it } from "vitest";
import { normalizeForSearch as n } from "./global/searchNormalize";
import { searchTheatre, theatreIndex } from "./theatreSearch";
import type { Asset, PipelineEntity, RegionMeta } from "./types";

// Iteration 24, ML-09: the theatre search matched a plain lower-case substring, so a reader who typed
// a name without ё, in Russian spelling for a Belarusian name, or with Ukrainian і found nothing.

const region = (code: string, name: string, extra: Record<string, unknown> = {}) =>
  ({ code, name, district: "", country: code.slice(0, 2), esdi_included: true, centroid: [0, 0], bbox: [0, 0, 0, 0], ...extra }) as unknown as RegionMeta;
const asset = (name: string | null) => ({ asset_id: `a-${name}`, name, asset_class: "substation", region_code: "RU-BEL", lon: 0, lat: 0, source: "OSM", source_url: null }) as Asset;

const REGIONS = [region("RU-BEL", "Belgorod Oblast"), region("BY-HR", "Grodno Region"),
                 region("UA-CR", "Crimea", { natural_earth_name: "Crimea+Sevastopol" })];
const ASSETS = [asset("ПС «Магілёў-330»"), asset("Гродна-Паўднёвая"), asset("ПС Белгород-500"), asset("ТЭЦ Орёл"), asset(null)];
const PIPES = [{ canonical_pipeline_id: "p1", canonical_name: "Druzhba corridor", aliases: ["Дружба", "Barátság"], curated: true },
               { canonical_pipeline_id: "p2", canonical_name: "Дружба auto", aliases: [], curated: false }] as unknown as PipelineEntity[];

describe("theatre search", () => {
  const index = theatreIndex(REGIONS, ASSETS);

  it("folds ё, ў and і on both sides", () => {
    expect(searchTheatre(index, [], "Магилёў").assets.map((x) => x.a.name)).toEqual(["ПС «Магілёў-330»"]);
    expect(searchTheatre(index, [], "магилеу").assets.map((x) => x.a.name)).toEqual(["ПС «Магілёў-330»"]);
    expect(searchTheatre(index, [], "Орел").assets.map((x) => x.a.name)).toEqual(["ТЭЦ Орёл"]);
    expect(searchTheatre(index, [], "паудневая").assets.map((x) => x.a.name)).toEqual(["Гродна-Паўднёвая"]);
    expect(searchTheatre(index, [], "БЕЛГОРОД").assets.map((x) => x.a.name)).toEqual(["ПС Белгород-500"]);
  });

  it("keeps each asset's original index, which the map selects on", () => {
    expect(searchTheatre(index, [], "Белгород").assets[0].i).toBe(2);
  });

  it("finds a region by the boundary source's other name", () => {
    expect(searchTheatre(index, [], "sevastopol").regions.map((r) => r.code)).toEqual(["UA-CR"]);
    expect(searchTheatre(index, [], "belgorod").regions.map((r) => r.code)).toEqual(["RU-BEL"]);
  });

  it("offers curated pipelines by alias and says which alias matched", () => {
    const got = searchTheatre(index, PIPES, "дружба").pipelines;
    expect(got.map((x) => x.e.canonical_pipeline_id)).toEqual(["p1"]);
    expect(got[0].via).toBe("Дружба");
    expect(searchTheatre(index, PIPES, "baratsag").pipelines[0].via).toBe("Barátság");
  });

  it("asks for two characters before searching", () => {
    expect(searchTheatre(index, PIPES, "б")).toEqual({ regions: [], assets: [], pipelines: [] });
    expect(searchTheatre(index, PIPES, "  ")).toEqual({ regions: [], assets: [], pipelines: [] });
  });
});

describe("normalizeForSearch: Cyrillic and Kurdish letters (iteration 24)", () => {
  it("reads Ukrainian and Belarusian letters as the Russian ones", () => {
    expect(n("Мінськ")).toBe(n("Минськ"));
    expect(n("Бєлгород")).toBe(n("Белгород"));
    expect(n("Ґродно")).toBe(n("Гродно"));
    expect(n("Київ")).toBe(n("Киив"));
    expect(n("Орёл")).toBe("орел");
    expect(n("Магілёў")).toBe("магилеу");
  });

  it("folds the Kurdish letter forms the gate folds", () => {
    expect(n("هەولێر")).toBe(n("هه‌ولير"));
    expect(n("دهۆک")).toBe(n("دهوك"));
    expect(n("ڕانیە")).toBe(n("رانيه"));
    expect(n("هەڵەبجە")).toBe(n("ههلهبجه"));
  });
});
