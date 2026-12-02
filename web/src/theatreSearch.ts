/** The theatre's region / facility / pipeline search (§21), as a pure function so a test can hold it.
 *
 *  Matching runs both sides through the site search's fold (global/searchNormalize.ts), never a
 *  plain lower-case substring (iteration 24, ML-09): most facility names are Cyrillic as OSM writes
 *  them, some in Belarusian spelling, and a reader who types "Белгород" without ё, "Гомел" for
 *  "Гомель", or "Мінск" for "Минск" must still find them. Public names only: region names, the
 *  boundary source's name for a unit, facility names, curated pipeline names and aliases. Nothing
 *  here reads, indexes or returns a coordinate. */
import { normalizeForSearch } from "./global/searchNormalize";
import type { Asset, PipelineEntity, RegionMeta } from "./types";

/** The served region row may carry the boundary source's name ("Crimea+Sevastopol"); each part is
 *  a name a reader may type (the same reading as the global search's unitAliases). */
type RegionRow = RegionMeta & { natural_earth_name?: unknown };

export interface TheatreIndex {
  regions: { r: RegionMeta; folded: string[] }[];
  assets: { a: Asset; i: number; folded: string }[];
}

export function theatreIndex(regions: RegionMeta[], assets: Asset[]): TheatreIndex {
  return {
    regions: regions.map((r) => {
      const source = (r as RegionRow).natural_earth_name;
      const others = typeof source === "string" ? source.split("+").map((s) => s.trim()).filter((s) => s && s !== r.name) : [];
      return { r, folded: [r.name, ...others].map(normalizeForSearch) };
    }),
    // Keep the original array index: it is the asset feature id the map selects on.
    assets: assets.map((a, i) => ({ a, i, folded: normalizeForSearch(a.name ?? "") })),
  };
}

export interface TheatreResults {
  regions: RegionMeta[];
  assets: { a: Asset; i: number }[];
  pipelines: { e: PipelineEntity; via: string | null }[];
}

export const NO_RESULTS: TheatreResults = { regions: [], assets: [], pipelines: [] };

export function searchTheatre(index: TheatreIndex, entities: PipelineEntity[], query: string): TheatreResults {
  if (query.trim().length < 2) return NO_RESULTS;
  const needle = normalizeForSearch(query);
  if (!needle) return NO_RESULTS;
  const regions = index.regions.filter(({ folded }) => folded.some((f) => f.includes(needle))).map(({ r }) => r).slice(0, 6);
  const assets = index.assets.filter(({ folded }) => folded.includes(needle)).map(({ a, i }) => ({ a, i })).slice(0, 8);
  // Only CURATED entities are offered. The auto-derived ones carry a source's raw name and an
  // `auto-osm-rel-…` id, which is not an identity a reader should be searching against.
  const pipelines = entities
    .filter((e) => e.curated)
    .map((e) => {
      if (normalizeForSearch(e.canonical_name).includes(needle)) return { e, via: null as string | null };
      const alias = (e.aliases ?? []).find((a) => normalizeForSearch(a).includes(needle));
      return alias ? { e, via: alias } : null;
    })
    .filter((x): x is { e: PipelineEntity; via: string | null } => x !== null)
    .slice(0, 6);
  return { regions, assets, pipelines };
}
