# Data schema

All emitted files are UTF-8 JSON in `data/processed/`, mirrored to `web/public/data/`.
TypeScript mirrors of these shapes live in [`web/src/types.ts`](../web/src/types.ts), so
a schema change surfaces as a type error rather than as `undefined` at runtime.

> **Iteration 1 additions** (detailed below): `data/curated/recovery.csv`; the
> `recovery`, `recovery_stats`, `assessed_degradation` and `coverage_detail` blocks in
> `snapshot.json`; per-region `unresolved_count`; and cost fields on incidents. The
> four analytic concepts — exposure, assessed degradation, recovery, confidence/coverage
> — are kept structurally distinct.

---

## Input: `data/curated/recovery.csv` (iteration 1)

**Iteration 2: keyed by `incident_id`, not facility.** Each disruption has its own
recovery trajectory; recovery of one strike never resolves a later one. **A row with no
`source_urls` is skipped** (provenance is mandatory for a recovery claim). Legacy
facility-keyed rows still load for backward compatibility.

| Column | Meaning |
|---|---|
| `incident_id` | The specific incident this recovery applies to (e.g. `omsk-refinery:2026-07-06`) |
| `recovery_status` | `impaired` / `partial_restart` / `substantially_restored` / `fully_reconstituted` / `unknown` |
| `source_confidence` | `high` / `medium` / `low` — decides whether the evidence overrides the model |
| `observed_date` | Date the status was reached (for observed) |
| `observed_days` | **Observed** days from disruption to that status |
| `partial_operations_resumed_at` | Date partial operations resumed (partial restart) |
| `partial_or_full` | `partial` / `full` — what the source actually establishes |
| `est_lower_days` / `est_central_days` / `est_upper_days` | **Estimated** reconstitution window |
| `estimate_basis` / `estimate_method` | Provenance of the estimate |
| `what_source_establishes` | Free text: exactly what the source supports, and by whom |
| `source_types`, `source_urls` | `\|`-separated. **Required.** |

**Evidence precedence (rule-based).** observed full/substantial reconstitution
(conf ≥ medium) → credible sourced estimate (≥ medium) → modelled fallback. A
**partial restart** updates state and records the date but is display-only for scoring;
a **low-confidence estimate** is shown but does not drive the decay curve. The
`scoring_evidence_kind` (observed / estimated / modelled) is emitted on every live
disruption so the UI never renders a guess like a report. See
`methodology/scoring.json` → `recovery_precedence`.

---

## Input: `data/curated/refineries_supplement.csv` (iteration 2)

Sourced additions to the national refinery denominator that the automated *List of oil
refineries* parse omits. De-duplicated by canonical name against the base list.

| Column | Meaning |
|---|---|
| `name`, `region_code`, `capacity_mtpa`, `operator` | Refinery identity and capacity |
| `source_url`, `source_date` | Provenance |
| `inclusion_reason` | Why it was added and why it is not a double-count |

---

## Input: `data/curated/incidents.csv`

The analyst-maintained extension point. Everything the automated parsers cannot reach
goes here — non-kinetic causes, electricity and gas events, anything reported only in
prose. **A row with no `source_urls` is skipped with a warning, not ingested.**

| Column | Type | Notes |
|---|---|---|
| `incident_id` | string | Unique. Convention: `cur-YYYY-MM-DD-slug` |
| `date` | ISO date | `YYYY-MM-DD` or `YYYY-MM` for month precision |
| `date_end` | ISO date | Optional, for events with duration |
| `date_precision` | `day` \| `month` | Must match `date`'s shape |
| `scope` | `asset` \| `region` \| `national` | What the record describes |
| `region_code` | string | Canonical code, e.g. `RU-LEN`. Null for national-scope |
| `asset_id` | string | Stable slug; groups repeat events at one facility |
| `linked_asset_id` | string | Optional. A `wri-*` or `osm-*` id from `assets.json`. When set, that asset's **full capacity** becomes the exposure base |
| `asset_name` | string | Display name |
| `asset_class` | enum | See asset classes below |
| `cause` | enum | `kinetic_strike` \| `sabotage` \| `cyber` \| `technical` \| `sanctions` \| `maintenance` \| `unknown` |
| `attribution` | string | `none` \| `reported_ukrainian_strike` \| … |
| `attribution_confidence` | enum | `not_applicable` \| `possible` \| `probable` \| `confirmed` |
| `status` | enum | `active` \| `degraded` \| `repaired` \| `unknown` |
| `confidence` | enum | `confirmed` \| `probable` \| `possible` \| `unverified` — occurrence, not attribution |
| `capacity_affected_mw` | float | Only if a source states it. Leave blank otherwise |
| `capacity_affected_mtpa` | float | As above |
| `capacity_affected_pct` | float | As above |
| `repair_cost_reported_usd_m` | float | **Reported** repair cost (a source stated it). Leave blank otherwise |
| `repair_cost_estimate_low_usd_m` / `_high_usd_m` | float | **Estimated** repair-cost range from an external analyst |
| `cost_basis` | string | Who estimated/reported the cost and how |
| `first_seen` | ISO date | When this record entered the dataset |
| `last_verified` | ISO date | When a human last checked it |
| `conflicting_reports` | `true` \| `false` | Sources disagree on a material fact |
| `notes` | string | Free text. Record *why* a judgement was made |
| `source_types` | `\|`-separated | `news_agency`, `news_outlet`, `government_statement`, `encyclopaedia`, … |
| `source_urls` | `\|`-separated | **Required.** At least one |

### Three distinct absences

The schema distinguishes them and the UI must preserve the distinction:

- **`null` / blank** — not known, or not yet researched.
- **`0`** — measured and genuinely zero.
- **`not modelled`** — no data source exists for this category in the MVP. Emitted
  explicitly in `snapshot.not_modelled` with a reason.

---

## Output: `snapshot.json`

Current state, plus the honesty metadata.

```jsonc
{
  "as_of": "2026-08-26",
  "build_time": "2026-08-26T21:41:03+00:00",
  "esdi": 15.35,
  "sectors": { "refining": 31.02, "electric_power": 0.0, ... },
  "sectors_covered":   ["refining", "electric_power", "oil_logistics"],
  "sectors_uncovered": ["gas", "coal"],          // no capacity base; excluded from composite
  "heating_season": false,
  "denominators": { "refining_mtpa": 280.6, "electric_power_mw": 179662 },
  "incident_total": 128,
  "incidents_with_quantified_capacity": 0,        // shown in the UI, not hidden

  // Sector split (iteration 3): electric_generation (capacity basis) and transmission
  // (event-burden basis) are separate sectors; "electric_power" no longer exists.
  "denominators": { "refining_mtpa": 280.6, "electric_generation_mw": 219992,
                    "transmission_saturation_events": 8.0 },

  // Concept 2 — assessed degradation, kept separate from exposure (quantified only)
  "assessed_degradation": { "quantified_incident_count": 0, "total_incident_count": 132,
                            "quantified_mw": 0, "quantified_mtpa": 0, "note": "…" },

  // Concept 3 — reconstitution statistics. Deduplicated by episode_id; the "typical"
  // median is gated on >= 5 DISTINCT episodes (min_median_episodes), never records.
  "recovery_stats": {
    "unresolved_count": 40, "resolved_count": 6,
    "recovery_record_count": 6, "observed_restoration_episodes": 3,
    "min_median_episodes": 5, "median_meaningful": false,
    "median_observed_restoration_days": null,       // suppressed below the episode gate
    "observed_restoration_values": [22, 72, 98],
    // Three claims, counted apart and never summed (iteration 24 red team, M-01): only a
    // source reporting full reconstitution counts in full_reconstitution_episodes.
    "full_reconstitution_episodes": 1, "substantially_restored_episodes": 2,
    "partial_restart_episodes": 1, "estimate_episodes": 2,
    "median_impairment_age_days": 51, "impairment_age_sample": 33,
    "evidence_kind_counts": { "observed": 3, "estimated": 2, "modelled": 32 },
    "by_sector": { "refining": { "disrupted_facilities", "unresolved",
                                 "observed_restoration_episodes",
                                 "median_observed_restoration_days" } },
    "note": "…"
  },

  // Concept 4 — categorical coverage. No fabricated confidence interval. The
  // evidence_matrix gives per-sector event/recovery/cost counts so the UI can tell
  // "little data" from "low disruption".
  "coverage_detail": { "by_year", "by_sector", "by_district", "by_cause",
                       "evidence_matrix": { "refining": { "events": 84, "recovery": 6, "cost": 0 } },
                       "note" },

  // Each live disruption now carries a `recovery` object (see below)
  "live_disruptions": [ { "asset_id", "name", "asset_class", "sector", "region_code",
                          "disruption_weight", "event_count", "latest",
                          "recovery": { /* RecoveryState */ } } ],
  "regions": { "RU-LEN": { /* RegionSnapshot — now incl. regional_intensity,
                              population_millions, transmission_burden,
                              reconstitution_backlog_days, affected_sectors */ } },
  "not_modelled": { "industrial_impact": "reason", ... },
  "coverage": {
    "reported_total_strikes": 305,
    "enumerated_in_this_dataset": 132,
    "coverage_ratio": 0.43,
    "by_period": [ { "period": "3rd", "strikes": 92, "cumulative": 108 } ]
  },

  // Iteration 3 — refinery denominator reconciliation (honest lower bound, not padded)
  "refinery_reconciliation": { "national_public_estimate_mtpa": 330.0, "tracked_mtpa": 280.6,
                               "coverage_pct": 85.0, "gap_mtpa": 49.4, "tracked_refineries": 35,
                               "national_estimate_source": "…", "note": "…" },

  // Iteration 3 — observed economic context (CREA), NEVER attributed to strikes. Each
  // point carries reporting_month, snapshot_date, source_url, revision_status.
  "economic_context": { "provider": "…CREA…", "cadence": "monthly",
                        "kind": "observed_economic_context", "caveat": "…NOT attributed…",
                        "metrics": { "total_fossil_export_revenue": [ { "reporting_month",
                          "snapshot_date", "value", "units", "source_url", "revision_status" } ] } },

  "parser_warnings": ["…: source row has 6 cells, expected 7; capacity not read"]
}
```

### `RecoveryState` (per live disruption)

```jsonc
{
  "recovery_evidence_kind": "observed",   // observed | estimated | modelled — the key field
  "reconstitution_horizon_days": 46,
  "resolved": true,
  "impairment_age_days": null,            // null once resolved
  "observed_restoration_days": 72,        // present only for observed
  "reconstitution_observed_days": 72,
  "estimate_days": null,                  // { lower, central, upper, basis, method, confidence } for estimated
  "reconstitution_level": "substantial",
  "partial_operations_resumed_at": "2026-08-21",
  "reconstituted_at": "2026-08-21",
  "recovery_sources": [ { "url": "…" } ]
}
```

`recovery_evidence_kind` is the one field the UI must always honour: **observed** and
**estimated** and **modelled** are rendered in visibly different language, and a
`modelled` record never carries an `observed_*` day count.

`parser_warnings` is surfaced in the in-app methodology panel. A malformed upstream row
becomes a visible warning, never a silently misaligned record.

### `RegionSnapshot`

```jsonc
{
  "code": "RU-LEN", "name": "Leningrad Oblast",
  "district": "Northwestern", "country": "RU",
  "esdi": 3.31,
  "sectors": { "refining": 6.9, ... },
  "incident_count": 22,
  "struck_facility_count": 5,
  "live_disruption_count": 5,
  "unresolved_count": 5,               // facilities impaired with no reported restoration
  "installed_mw": 7915,
  "effects": {
    "generation_margin": 0.0,          // % of region's own installed MW
    "fuel_production": 3.38,           // % of NATIONAL refining base impaired here
    "logistics": 0.90,
    "heating_season_exposure": 0.0,
    "repair_burden": 5,
    "recurrence": 4.40,
    "industrial_impact": null,         // not modelled — see snapshot.not_modelled
    "civilian_electricity_reliability": null,
    "military_industrial": null,
    "cross_region_dependencies": null
  }
}
```

---

## Output: `incidents.json`

One record per event. **Never carries coordinates** — events are region-scoped, and a
lat/lon on an event record would be exactly the asset-level precision this MVP rules
out. There is a test.

```jsonc
{
  "incident_id": "kirishi-refinery-kinef:2026-07-09",
  "asset_id": "kirishi-refinery-kinef",
  "asset_name": "Kirishi Refinery (Kinef)",
  "asset_class": "refinery",
  "region_code": "RU-LEN",
  "date": "2026-07-09",
  "date_precision": "day",
  "cause": "kinetic_strike",
  "attribution": "reported_ukrainian_strike",
  "attribution_confidence": "probable",
  "confidence": "confirmed",           // occurrence: 2+ independent outlets cited
  "status": "unknown",
  "origin": "wikipedia_strike_table",  // or "curated"
  "sources": [ { "url", "title", "publisher", "date" } ],
  "part_of_unenumerated_series": false // true = the real count exceeds what is plotted
}
```

**Occurrence confidence** is derived from citation count: 2+ distinct publisher hosts →
`confirmed`, 1 → `probable`, 0 → `possible`. **Attribution confidence** is separate and
never exceeds `probable` from strike-table sources.

---

## Output: time series

`index_national.json` and `index_regional.json` share a date axis; values are parallel
arrays rather than objects, which roughly halves the payload.

```jsonc
// index_national.json
{ "dates": ["2022-01-01", ...], "esdi": [0.0, ...], "sectors": { "refining": [0.0, ...] } }

// index_regional.json
{ "dates": [...], "regions": { "RU-LEN": { "esdi": [...], "sectors": {...} } } }
```

244 weekly steps from 2022-01-01. Weekly, not daily: decay half-lives are measured in
weeks, so daily resolution would quadruple the payload without changing any visible
conclusion.

---

## Output: `assets.json`, geometry

`assets.json` — point infrastructure with real published coordinates (WRI plants, OSM
substations). `regions.geojson` — simplified display boundaries, ~1 km tolerance.
`assets_lines.geojson` — transmission and pipeline lines, region-assigned by midpoint.
`taxonomy.json` — asset classes, sectors and causes, so the frontend never hardcodes
them.

---

## Asset classes

`power_plant_thermal` · `power_plant_nuclear` · `power_plant_hydro` ·
`power_plant_other` · `refinery` · `oil_terminal` · `gas_processing` · `lng_terminal` ·
`pipeline_oil` · `pipeline_gas` · `substation` · `transmission_line` · `coal` ·
`interconnector`

Sector rollup is defined by `SECTOR_OF_CLASS` in `pipeline/config.py`. A class absent
from that map is displayed but not scored.

## Iteration 5 additions

### Scope on assets and lines
Every emitted asset (`assets.json`) and network line (`assets_lines.geojson`) carries
`scope: "analytic"`. Analytic lines also carry `osm_id` (used to de-duplicate the context
network against them). The continental context network lives in separate files and is
`scope: "context"` — display-only, never scored.

### Output: `data_manifest.json`
`{ schema_version, build_time, files: [{ name, bytes, optional }] }`. A single stamp of the
data-contract version and the files this build emitted, so a client can distinguish app/data
skew from a genuine outage. `snapshot.json` also carries `schema_version`.

### Output: optional context layers (lazy-loaded)
- `rivers.geojson` — Natural Earth river centrelines. Per feature: `scalerank`, `reveal_zoom`,
  optional `name` and, for major systems, `label_name`/`label_lon`/`label_lat`/`label_zoom`.
- `context_gas_network.geojson`, `context_oil_network.geojson` — OSM trunk routes. Per
  feature: `asset_class` (`pipeline_gas`/`pipeline_oil`), `scope: "context"`, `route_quality`
  (`osm_mapped`), `osm_id`, `name`, `operator`.
These are marked `optional` in the manifest and lazy-loaded on first toggle; a missing one
must not break the core dashboard.

### `context_land.geojson` (broadened)
Every in-frame Natural Earth admin-0 country except Russia/Belarus. Per feature: `iso`,
`name`, `labelrank`, `label_min_zoom`, `label_lon`, `label_lat` — display metadata only.

### `facet_counts.context_route_class`
Context trunk-route counts (`pipeline_gas`, `pipeline_oil`), kept **separate** from analytic
`line_class` and from `incident_asset_class`, so context routes never imply incidents.

### Input: `data/candidate/candidate_incidents.csv`
The analyst candidate queue. Columns: `candidate_id, proposed_date, region_code, asset_name,
asset_class, cause, confidence_or_status, research_status (accepted|rejected|hold),
decision_reason, source_urls`. **Not read by the scoring pipeline** — only analyst-approved
rows are copied into `incidents.csv`.

## Iteration 15: `snapshot.source_revisions`

The theatre snapshot lists the Wikipedia revision each live article input was read at:
`page`, `revid`, `timestamp` (null for a current build; the revision's own time for a pinned
one), `pinned_to` (the `--as-of` date for a historical build, else null) and `url` (an `oldid`
link that opens exactly that revision). See `pipeline/wikirev.py`.

## Iteration 14: country systems and the global manifest

Everything below lives beside the theatre's files, never in place of them. Generated paths are
declared in `pipeline/artifacts.py`.

### Input: `data/curated/systems/<id>/system.json` (hand-curated)

| Field | Meaning |
|---|---|
| `reporting_environment` | one of `mandatory_regulatory`, `mixed_regulatory`, `corporate_disclosure`, `media_only`, `conflict_restricted` |
| `reporting_note` | country-specific sentence on how disruption gets reported |
| `geography` | `unit_label`, `units_expected` (the build fails on a mismatch), `note`, `rulings[]` (`code`, `status`: `contains_disputed_area` / `disputed_unassigned` / `note`, `note`) |
| `sectors[]` | one per sector: `sector`, `state` (GLOBAL_METHODOLOGY §7.1), `assessed_readiness` (the lane's verdict on what the evidence could reach), `reason` |
| `sources[]` | `name`, `role`, `licence`. Since iteration 16: `last_checked` (required), `source_release` and `content_vintage` (where known), and for a source in use `publication_cadence`, `stale_policy` (a key of `build_systems.STALE_POLICIES`) and `stale_after_days`, which must equal that policy's days. These are display policy only; they never enter acceptance or a number |
| `research_gaps[]`, `audit_docs[]` | provenance |

### Input: `data/curated/systems/<id>/episodes.json` (hand-curated, iteration 15)

`{"note", "episodes": [{"episode_id", "name", "basis", "event_ids", "hazard"?, "evidence"?}]}`.
Since iteration 16, `basis` is one of `build_systems.EPISODE_BASES`:

- `named_hazard`: needs `hazard`. Every member's `hazard_name` equals it, and every record
  naming that hazard is a member.
- `explicit_common_event`, `coordinated_wave`, `explicit_continuation`: each needs
  `evidence {url, says}`, with the url among the members' sources.

The retired bases (`single_statement`, `continuing_shortfall`, `single_record`) are refused.
A declared episode groups at least two records. A record in no declared episode is a
`singleton` under its own id. The build also refuses an unknown record, a record in two
episodes, an episode id equal to an event id, or an episode id without the system's prefix.

### Input: `data/curated/systems/<id>/research_log.json` (hand-curated, iteration 15)

`{"note", "passes": [{"date", "by", "kind": "systematic" | "targeted", "window": [start, end],
"scope", "status": "complete" | "partial", "status_reason", "lanes"?, "outcome"}]}`.

A systematic pass declares `lanes[]`. Each lane has `lane`, `source_family`, `status`, and a
`reason` if partial; the build refuses any other key. A pass is `complete` only if it is
systematic and every lane is complete. `outcome` holds integer counts only (`records`,
`accepted`, `insufficient_evidence`, `rejected`, `duplicate`, `out_of_scope`, `held`); the build
refuses any other key, so a queue narrative cannot reach the payload this way.

### Input: `data/curated/systems/<id>/events.json` (written by `scripts/import_candidates.py`)

`{"system_id", "events": [...]}`; each event has exactly the fields in
`build_systems.EVENT_FIELDS`: `event_id`, `date`, `date_precision`, `date_end`, `region_code`
(null unless `geography_precision` is `admin1`), `region_name`, `geography_precision`
(`admin1` | `country`), `regions_affected` (listed, never counted), `facility_name`,
`facility_name_local`, `operator`, `asset_class`, `cause`, `summary`, `effect`,
`inclusion_basis` (`reported_effect` | `occurrence`), `criterion_met` (threshold clause 1-7),
`threshold_basis`, `capacity_affected` (`value`, `unit`, `source_says`), `sources[]` (`url`,
`publisher`, `date`, `language`, `source_role`, `opened`: true / false / null = not recorded;
no headline titles), `recovery` (`research_status`: `EVIDENCE_FOUND` |
`RESEARCHED_NO_PUBLIC_EVIDENCE` | `NOT_YET_RESEARCHED`; `kind`, required with evidence and null
otherwise: `full_restart`, `partial_restart`, `service_restored`, `partial_restoration`,
`estimate`, `supply_unaffected_statement`, `no_supply_lost`; `date`, `evidence`, `url`),
`review` (iteration 16):

- `reviewed_at`, `threshold_version`;
- `review_status`: `dual_reviewed` | `legacy_single_review`. The latter is allowed only for ids
  in `review_grandfathered.json`;
- `primary_review_complete`, `independent_review_complete`, `reviewer_count`;
- `disposition`: `confirmed` | `corrected` | null for legacy;
- `source_count`, which must equal the published sources;
- `sources_opened_by_reviewer`, `process`, `source_access`.

Then:

- `hazard_name`: the source's own name for the hazard, in the form "Hurricane Ian (2022)", or
  null;
- `episode_id`, added by the build;
- `publication`, added by the build: null, or under an active campaign `{rule, campaign_id,
  withheld: ["recovery", "status_citations"], note}`;
- `recovery.research_status` may also be `WITHHELD_ACTIVE_CAMPAIGN`. That is a publication
  state, not a research state, and it is allowed only on a record an active campaign covers.

**No coordinates, ever.**

### Input: `data/curated/systems/review_grandfathered.json` (iteration 16)

`frozen_on` plus `event_ids`: the records published before dual review was required. A test
holds the list at or below its frozen size, so it can only shrink.

### Input: `data/curated/systems/conflict_campaigns.json` (iteration 16)

`note`, `policy_version`, `release_rule` (proposed, not approved) and `campaigns[]`. Each
campaign has:

- `campaign_id`, `system_id`, `name`;
- `status` (`active` | `ended`), `status_basis`, `status_checked`, `ended`;
- `policy_applied`, plus `not_applied_reason` where the policy is not applied;
- `member_rule {causes, from}`. See CURRENT_EVENT_PUBLICATION_POLICY.md.

### Input: `data/curated/systems/inclusion_threshold.json`

The versioned major-disruption standard: `version`, `rule`, `clauses` (1-7), `exclusions`,
`known_weaknesses`. Applies to country systems only, never to the theatre corpus.

### Output: `systems/<id>/system.json`

The curated definition plus: `evidence_readiness` (derived from sector states: `INDEX_READY`,
`EXPERIMENTAL`, `CONTEXT_ONLY`, `INSUFFICIENT_EVIDENCE`), `index: null`, `headline: null`,
`no_index_reason`, `comparability: "none"`, `comparability_statement`, `geography.bounds`
(antimeridian-safe) and `geography.view_bounds` (where the map opens; curated for the US),
`event_summary` (counts, `excluded_after_as_of`, recovery status and kind splits, date range),
the threshold, the taxonomy labels actually used, `profile` (sourced context metrics),
`record_reviewed` and `review_freshness_days` (the curated record's own date, distinct from the
build date), and `onboarding_gate` (the eight items of GLOBAL_METHODOLOGY §7.2, each `met`,
`partial` or `unmet` with a note). Since iteration 15 also `event_summary.episodes` and
`multi_record_episodes`, `episode_bases` (labels), and `research_log` (as curated).

Since iteration 16, also:

- `research_freshness`: `last_systematic_pass`, `coverage_window`, `completeness`
  (`complete` | `partial` | `never_systematic`), `research_cadence_days`, `next_due`, `note`;
- `stale_policies`: days plus rationale for each policy;
- `review_summary`: dual-reviewed and legacy counts, with a note;
- `publication_policy`: `withheld_records`, the system's applied campaigns, and the release
  rule.

`onboarding_gate` item 7 is now two items: `7A` (source freshness) and `7B` (systematic
research coverage).

The key is `evidence_readiness`, not `readiness`: `readiness` is on the scope boundary's
forbidden-field list (force readiness), and the safety gate is not exempted for a synonym.

### Output: `systems/<id>/events.json`, `systems/<id>/regions.geojson`

Events as above, sorted by date, plus `episodes[]`: `episode_id`, `name` (null for a single
record), `basis` (`singleton` for one), `hazard`, `event_ids`, `records`, `first_date`, `last_date`,
`region_codes`, `has_country_level_record`. Computed after the as-of filter. Regions: one feature per first-level unit with `code` (ISO
3166-2, Indian codes as revised in 2023, `CN-HK`/`CN-MO` for the SARs), `name`, `status`, `note`,
`recorded_events` (count of admin-1 events; `null` for a disputed, unassigned unit).

### Output: `global/manifest.json`, `global/world.geojson`

Manifest: `schema_version`, `build_time`, `selection` (rule, source, source_url, caveat; no
country figures), `order` (a statement that the order is alphabetical, never by a figure),
`comparability_statement`, `reporting_environments`, and `systems[]` in registry
(alphabetical) order, each with `id`, `name`, `kind`, `root`, `evidence_readiness`, `index`,
`headline` (theatre only: `value`, `as_of`, `label`, `meaning`), `reporting_environment`,
`as_of`, `bounds`, `files`. It carries no count, score or rank for any country.

World: admin-0 features `a3`, `name`, `system_id` (null if unmonitored), `status`. Russia is
drawn from admin-1; Crimea and Sevastopol are `a3: "UKR"`, `status: "occupied"`.

## Iteration 16: the three histories

### `snapshot.history_concept`

`{mode, label, note}`. `mode` is `current_build` for a build at today's date, or
`current_evidence_reconstruction` for `--mode reconstruction --as-of` a past date, or
`engineering_fixture` for `--mode fixture`. `snapshot.build_mode` (iteration 17) is `current`,
`reconstruction` or `fixture`; only a `current` build is ever written to `data/processed/`
(`pipeline/outputs.py`), and the committed payload is tested to say so. A reconstruction is today's code
and corpus at that date, with Wikipedia inputs pinned. It is never what the dashboard published
then. `snapshot.context_geometry_inputs` records each OSM context file's Overpass
`timestamp_osm_base`, sha256 prefix, bytes and query hash, with `scored: false`. OSM geometry is
context only and enters no number (HISTORICAL_REPRODUCIBILITY.md).

### Output: `production_history.json`

The as-published history: `concept: "as_published"`, `label`, `what_this_answers`,
`what_this_does_not_answer`, `source`, `earliest_reliable_as_published_date`, `before_earliest`
(what is said for earlier dates), `excluded` (commits left out, and why), `ledger_captured_at`,
and `entries[]`, one per committed production payload. Each entry has:

- `sha`, `served_from`, `committed_at`;
- `lineage`: `deployed` | `deploy_status_unverified` | `bot_refresh_presumed_deployed`;
- `as_of`, `build_time`, `esdi`, `incident_total`, `schema_version`;
- `methodology_fingerprint` (the blob of `methodology/scoring.json`);
- `inputs_fingerprint` (sha256 of `build_inputs.groups`);
- `outputs_fingerprint`, `snapshot_blob`, `event_ids_fingerprint`;
- `events_added`, `events_removed`.

It is read from git (`pipeline/production_history.py`) and computes nothing: values are what
each deployed commit served. Before the earliest reliable date the answer is unavailable,
never reconstructed.

### Input: `data/curated/production_deployments.json`

Vercel production deployments from GitHub's public deployments API, written by
`scripts/capture_deployments.py`: `note`, `repo`, `captured_at` and `deployments[]`. Each
deployment has `deployment_id`, `sha`, `created_at`, `creator`, `environment` and `state`; a
state may be null until it is fetched.

## Iteration 17 additions

### Theatre

- `methodology/scoring.json` → `campaign_publication.evidence_embargo_days` (60).
- `snapshot.build_mode`: `current` | `reconstruction` | `fixture`. The committed payload is
  always `current`.
- `snapshot.campaign_policy`: `{applied, campaign_id, evidence_embargo_days, rule,
  withheld_records, withheld_effects}`. Counts only; the ids of withheld records are never
  emitted.
- `RecoveryState.publication_note` (per live disruption): the withheld-status sentence, on every
  campaign disruption with no released evidence; absent otherwise.
- `history_series.json`: `asset_names` (id → inventory or incident name) and
  `unresolved_asset_ids` (ids with no name anywhere). `data_quality.json` →
  `unresolved_asset_labels: {ids, note}`. The UI shows a derived label or "Unknown asset", never
  a raw id.
- Lifecycle episodes: `first_seen` is null or `{status, build_date, commit}`, where `status` is
  `present_before_tracking` (no date claimed) or `first_served`. Field
  `dashboard_first_seen_build` is `available: true`.
- `production_history.json` → `first_seen`: incident id → `{status, served_from, sha}`.
- `snapshot.context_geometry_inputs.files[]`: every OSM file now carries `query_sha256` (the two
  pipeline-relation queries were null before); `osm_pipeline_relations.json` adds `relation_count`
  and `relation_ids_sha256` (sha256 prefix of the sorted relation ids).

### Country systems

- `events[].review.review_status` adds `blind_reviewed`, which requires `reviewer_count` 4
  (researcher plus three roles) and `roles: {evidence, safety, taxonomy}`, each `ACCEPT` or
  `ACCEPT_WITH_CORRECTION`. Reasoning is never published.
- `system.json` → `review_summary.blind_reviewed` (count).
- `research_log.json` → `passes[].lanes[].covered_through`: the last date the lane's universe was
  searched to. A lane is `complete` only if this is the end of the pass window; the build fails a
  "complete" lane that ends early.
- `system.json` → `source_health`: `{events, citations, publishers, by_role, by_language,
  opened: {opened, not_opened, not_recorded}, dated, single_source_events,
  events_with_first_party_source, first_party_roles, first_party_excludes, note}`. Inside one
  country only; never in the manifest. Wikipedia never counts as first-party.
- `global/manifest.json` → `corpus`: `{countries, records, episodes, independently_reviewed,
  blind_reviewed, registry_sources, records_with_observed_recovery,
  records_with_recovery_estimate_only, research_lanes_complete, research_lanes, note}`. Totals for
  the five countries together, scalars only, never one figure per country.
- A record under an active campaign carries `date_end: null` (an end date would say when the
  facility's outage ended); the build refuses one that does not.

### Theatre inputs

- `data/curated/recovery.csv` → optional `evidence_as_of`: the date the cited source reports the
  state as of, where it gives no restart date. The campaign embargo counts from it. A record with an
  observed status and no date of any kind is never released during a campaign; nor is an effect row
  with no `as_of_date`.

### Tests

- Marker `needs_raw_cache`: tests that need the gitignored `data/raw` source cache. CI skips them;
  the refresh gate deselects them; run them locally.

## Iteration 18 additions

### Global

- `global/energy_context.json`: `{schema_version, kind, statement, not_scoring, source, comparison_year, comparison_year_reason, balance_band, map_metrics, metrics, coverage, world, countries[]}`. A country row is `{a3, name, on_map, system_id, values, newer, roles}`; `values` entries are numbers or null. Never an incident field. See `docs/GLOBAL_ENERGY_CONTEXT.md`.
- `global/data_quality.json`: `{note, context_vintage, systems[], recovery_by_class}`. Process and vintage only; no count per country.
- `global/recent_evidence.json`: `{order, scope, episodes[]}`, newest first, campaign members with `effect: null` and `withheld: true`.
- `manifest.corpus`: `research_lane_states` (keyed by state, never by country), `records_reported_fully_back`.

### Country `system.json`

- `recovery_coverage`: fixed keys, see GLOBAL_METHODOLOGY.
- `source_families`: a set of family labels, not a score.
- `citation_quality`: `{citations, with_publication_date, languages, event_date_precision, link_check, link_check_date, link_check_note}`. Inside a country only.
- `research_freshness`: adds `lane_states`, `first_systematic_pass`.

### Research log lanes (`research_log.json`, newest pass)

`execution`, `source_window`, `universe_kind`, `covered_through`, `languages_required`, `languages_executed`, `queries_declared`, `queries_run`, `items_enumerated`, `items_in_universe`, `limitation`, `finding`, `carried_forward`, `stopped_by`. Text is published: it never names a held record.

## Iteration 19 additions

### Manifest (`global/manifest.json`)

- `groups`: `{<group_id>: {label, kind: "geographic" | "membership", note, slug, context, members[]}}`.
  `members` are system ids in alphabetical order of name. `slug` and `context` are set only for a
  group with a regional view. A membership group states its `as_of` date and basis in `note`.
- Per system: `aliases[]` (search names, including local-language ones), `regional_groups[]`,
  `maturity`, `campaign_restricted`.
- `selection.regional_rule`: why the Gulf systems were added.

### Regional context (`global/gulf.json`)

`{group, label, note, statement, not_built, memberships, order, sources[], metrics, systems[], region, recent}`. `not_built` is one sentence saying what the view leaves out by design.

- `metrics`: `{<id>: {label, unit, year}}`. One year and one source per metric.
- `systems[]`: `{system_id, name, a3, gcc_member, opec_member, maturity, recovery_status_withheld,
  values, role, last_systematic_pass, lane_states, languages_required, languages_executed,
  reporting_environment}`. `values` entries are numbers or null. No event count.
- `region`: per metric `{value, world_share, reason}`; `value` is null with a reason when any
  member is missing, never a partial sum.
- `recent`: `{order, scope, note, episodes[]}`, newest first by `last_date`; members under an active or uncertain campaign
  carry `effect: null` and `withheld: true`.
- A key containing a rank, a share of a route, a trend, a delta or a coordinate fails the build.

### Country `system.json`

- `geography.precision_policy`: `{kinetic: "country" | "admin1", other?: "country" | "admin1",
  no_event_units?: [codes], reason}`.
- `maturity`: `"research_preview"` or absent.
- `campaign_state`: `{state, checked, basis, limitation}` from `conflict_campaigns.json`.
- `aliases[]`, `regional_groups[]`.

### Country events

- `source_date_text`, `date_calendar` (`gregorian`, `solar_hijri`, `hijri`), `conversion_basis`.
- `sources[]`: `language`, `title_original`, `title_en` (both optional; dropped at the gate when
  unsafe).
- Under `kinetic: "country"` an attack or sabotage record has `geography_precision: "country"`, no
  `region_code`, `regions_affected`, `facility_name` or `operator`, and an id of the form
  `<cc>-<date>-<class>-attack-<n>`.

### Campaign register (`conflict_campaigns.json`)

- `system_states`: `{<system_id>: {state, checked, basis, campaign_id, limitation}}`.
- Campaign `status` may be `active`, `uncertain` or `ended`; `policy_applied` is the switch.

### Added after the iteration-19 release reviews

- `system.json` → `geography.display_names` `{code: name}`: the name shown for a unit where the map
  file's name is a former name or an unusual spelling. `geography.unit_aliases` `{code: [names]}`:
  the unit's own name in other spellings and scripts, and the name of its capital. Served: the import gate
  reads them when it checks citation addresses, and the site search finds the unit by them.
  `geography.gate_aliases` `{code: [names]}` (with `gate_aliases_note`): every other place inside the unit
  that a citation address could name (towns, ports, islands, industrial areas, terminals, refinery, LNG and
  gas-processing sites, fields). Read by the import gate only and **never served**: the build strips them
  and refuses a name listed in both (round 3, NS-2: research broadly, publish narrowly).
- `regions.geojson` feature → `records_placed` (boolean). `false` where this system places no
  record in the unit; `recorded_events` is then `null`, never `0`.
- `conflict_campaigns.json` → `status_sources` is a list of `{publisher, published}`. No address.
- `research_log.json`, passes written from iteration 19: a lane has no `finding`, and its
  `limitation` is made only of the sentences in `write_gulf_pass.LANE_NOTES`.
- `review_edits.json`, systems under the campaign policy: every edit is a `set` of the final text
  with a reason of the form `<label>: reconciled correction; ...`. One edit per record and field.
- `global/gulf.json` → `member_names`, and per membership `member_names`, `as_of`, `basis`.
  `recent.episodes[].episode_id` is a row key (`<system>-row-NN`). `systems[].role` is gone.
- Queue records (local): `independent_review.confirmed` `{evidence, safety, taxonomy}`, required
  by the gate for a record of an iteration-19 or later pass.

## Iteration 21 additions

### What's new in the data

- `global/whats_new.json` (`pipeline/whats_new.py`): `{schema_version, available, unavailable_reason,
  comparison, categories[], order, note, global[], systems[], unchanged[]}`. `comparison` is
  `{previous_as_of, current_as_of, mode, basis, note?}`; the previous build is the last production
  build readers were served that is dated BEFORE this one (`lineage.previous_dated_build`; with no
  deployment ledger every committed build counts), so a same-day rebuild produces the same file. `categories` is the closed list of causes (ten, plus six for the impact
  layer since iteration 22; see below). A change is
  `{category, notes[], items?, more?, event_dates?, all_predate_previous_build?, aggregated?}`; an
  item is `{key, date, date_precision, region, class, fields?, recovery_kind?, evidence_date?}`,
  with a row key (`<system>-change-NN`) and never an event id, effect, cause or facility. No count
  anywhere: lists are capped and flagged `more`. A system under the campaign rule shows withdrawn or
  held records as one `aggregated` sentence and no recovery change. `systems[]` is alphabetical and
  lists only systems that changed; the theatre row adds `index {label, before, after, separable}`
  or `unavailable`. `unchanged[]` is `{system_id, name}`. A non-current build writes
  `available: false`, never an empty list.
- **Iteration 22, record level.** The closed list is now sixteen causes (six for the impact layer:
  `impact_record_added`, `evidence_strengthened`, `evidence_weakened`, `attribution_updated`,
  `ai_status_updated`, `regional_context_updated`). An item may carry `record_id`, the record's
  public event id, **only** in a system outside the campaign rule and never on a withdrawn record;
  the panel links it to `?sys=<id>#ev-<record id>`. Under the rule an item is exactly as before. A
  change may carry `link`: `{system_id, tab}` (`research` or `method`, a tab of the country page,
  opened by `#tab-<name>`) or `{help}` (a section of the Help page, opened by
  `?view=help#<section>`; iteration 23 replaced `{anchor}`, which pointed at a home-page section
  about choosing systems); never a record.
  `impact_layer` is `null` when the build publishes no impact layer, `[]` when it does and nothing
  in it changed, else a list of changes derived from `global/impacts.json` and
  `global/regional_context.json` in the previous and the current build. An impact item is
  `{key, impact_id, date, date_precision, country, sector, timing?, first_published?, from?, to?}`;
  `timing` is `backfill` (the event's observed end, else the end of its date's period, more than 30
  days before `first_published`; the same rule as the card's "Historical record added" line since
  iteration 23), `new_event` or `unknown`. A layer with no predecessor is one change with
  `first_release: true` and one sentence, never a list of its records; a regional context published
  for the first time in the same build is its own `regional_context_updated` sentence beside it.
- **Iteration 24 red team.** Seventeen causes: `impact_record_corrected` (after
  `ai_status_updated`) reports a correction to an existing impact record. Its item adds
  `fields?` (labels only: date, place, record kind, sector, cause, wording, effect, civilian service
  impact, attribution details, AI-involvement details, dispute, sources, source grouping, episode
  grouping, inclusion basis; never on a `country_abstracted` record, where the label would hint at
  what was corrected) and, when the correction moved the evidence category with no address added
  or removed and none newly opened, `from`, `to` and `recalculated: true`; such a move is no longer
  `evidence_strengthened`/`evidence_weakened`. A country record's `sources` correction now compares
  each citation's `(url, date, source_role)`, not the address alone. A change to
  `geography.precision_policy` whose only difference is its `reason` is a `build_only` note
  ("reworded"), not a methodology change. The theatre ledger adds `source_replaced` (an address
  removed and another added on one record; `urls`, `removed_urls`), `source_removed` and
  `scoring_code_changed` (nature `methodology`; it makes the transition non-separable). The
  snapshot's `build_inputs` gains the group `scoring_code`: a hash of `pipeline/build_index.py` and
  every pipeline module it imports, followed transitively, each by its syntax tree without comments
  or docstrings, with `basis.scoring_code` = `ast-v1-py<major>.<minor>`. Two fingerprints whose
  `basis` differ, or whose group names differ, are not comparable (`build_manifest.compare`), so the
  first build carrying the group, or built on another Python, claims neither a methodology change
  nor time decay only. Fix round: a country citation is compared on every field except
  `link_check` and `opened` (so a corrected publisher, language or title is a `sources`
  correction). The theatre ledger adds `source_revised` (an address kept, its date, publisher,
  title or type corrected; `urls`, `fields` = the names of the details that moved, never their
  values); reordering and link checks are not corrections. Because the code group also hashes the
  explanation text (`explain.py`) and helpers, `scoring_code_changed` carries
  `rescales_sector: false`, its detail and the non-separable reason say whether the measurement
  changed is not established, the Inspector lists it under its own heading ("The code behind the
  index changed"), and the `methodology` category's meaning says a code change alone does not
  establish a measurement change.
- **Three "historical" rules, side by side (iteration 23, XL-03).** Each layer tells a backfill from
  a new event by its own rule, and they are not the same rule. Unifying them would change what each
  panel calls historical, which is a methodology decision, so they are documented, not merged:

  | Layer | Where | Called historical / backfill when | Month-precision date |
  |---|---|---|---|
  | Theatre ledger | `diff_builds._is_new_in_world` | the effective date is before the previous build's `as_of` (no window) | anchored to its first day |
  | Country records | `whats_new._record_changes` (`all_predate_previous_build`) | every added record's date lies wholly before the previous build's `as_of` (no window) | its last day (iteration 23, XL-04) |
  | Impact records | `whats_new.impact_timing`, `isHistoricalAddition` | the event ended more than 30 days before `first_published` | its last day | A withdrawn impact record is one `aggregated` sentence: no id, no
  count, nothing about candidates.
- **Iteration 23 additions.** `system.json` carries `attack_records`: `{region, facility,
  campaign_covered}` (booleans, never a count) describing what the system's served kinetic and
  sabotage records carry, or `null` when it serves none; Compare reads it. `global/world.geojson`
  features carry `a2`, the ISO 3166-1 alpha-2 code every first-level region code of that country
  starts with (Crimea and Sevastopol: `UA`); the impact gate reads it. `source_health.first_party_roles`
  is the evidence-confidence method's direct tier (`methodology/evidence_confidence.json`
  `role_tier`). A served `review.process` that claims an independent review ends with the sentence
  that every reviewer was a separate session of the same AI model as the researcher.
- **Evidence confidence on country records (iteration 22).** Each event in
  `systems/<id>/events.json` carries `evidence_confidence`: `{category, label, score, disputed,
  reason, cap, components {directness {tier, points}, origins {count, points, basis}, effect
  {specificity, points}, opened {points}, contemporaneous {points}}, reasons[]}`, computed by the
  build from the served record alone (`pipeline/evidence_confidence.py`,
  `docs/EVIDENCE_CONFIDENCE_V2.md`). **`category` is `null`** for a record cited only through a
  discovery aid (Wikipedia, an aggregator), with `reason` saying so, `score` and every `points`
  `null`: not assessed, never Preliminary and never zero. `origins.basis` says what `count`
  counts: `"reviewed"` (independent originating statements, checked by the source-and-attribution
  reviewer) or `"publishers"` (distinct publishers cited; whether they relay one statement was not
  reviewed), and only the first may be worded as independent. `cap` names a rule that held the
  category down (`origins_not_reviewed`: a `"publishers"` record is at most Moderate;
  `unverified_only`) or is `null`. `score` is also `null` on a Disputed record (no total is shown
  for a contested reading). `contemporaneous.dated` is `at_the_time`, `later_formal_account`,
  `outside_window` or `not_recorded`. The points are points, never a percentage. `system.json`
  carries `evidence_confidence_summary`: `{by_category, not_assessed, not_assessed_reason,
  method_version, status, statement, note}`, inside the country only; `status` is
  `"provisional: thresholds not calibrated; calibration run 1 (19 November 2026) was performed and did not pass"` while the method version ends `-draft`. Neither
  appears in the manifest or any cross-country file, and neither reaches the theatre's index.
