# Methodology

Every parameter referenced here lives in [`methodology/scoring.json`](../methodology/scoring.json).
That file is the single source of truth; this document explains it.

---

## 1. What the index measures

**Energy System Disruption Exposure Index (ESDI)**, 0–100.

> The share of the tracked installed base sitting at facilities disrupted recently
> enough to still be plausibly impaired, weighted by evidence strength, cause, and
> elapsed time.

That definition holds for the sectors with a capacity base. Transmission has none: its part
of the headline is a voltage-weighted count of disrupted facilities against a saturation
point (§3), so the headline as a whole is a weighted mix of capacity shares and one
event-burden figure, not a single capacity share.

### Why exposure and not capacity loss

The brief asked for "estimated capacity unavailable". We cannot honestly produce it.

Open reporting on strikes against Russian energy infrastructure reliably states *that*
a facility was hit and *when*. It very rarely states how much throughput was removed or
for how long. Only a handful of the events in the current dataset carry a quantified
capacity effect from their sources (the live count is in [CURRENT_STATE.md](CURRENT_STATE.md)).

Three options were available:

1. Estimate the loss per event. Rejected — it would be invention dressed as analysis,
   and the estimate would drive the headline number.
2. Score only the events that quantify their impact. Rejected — that scores almost
   nothing, and silently treats unquantified events as harmless.
3. Measure exposure: how much capacity sits at disrupted sites. **Chosen.** It uses
   only facts the sources actually assert (this facility was hit, on this date, and it
   has this published capacity), and it treats quantified and unquantified events
   consistently.

The index is named for what it measures, and the UI repeats the distinction next to the
headline figure. Where a source *does* quantify a loss, the figure is carried on the
incident record and displayed — it just is not what drives the score.

---

## 2. How a score is built

### Per event

```
weight(event, t) = confidence × cause × damage_severity × 0.5 ^ (days_elapsed / half_life)
```

| Factor | Values | Rationale |
|---|---|---|
| `confidence` | confirmed 1.0 · probable 0.75 · possible 0.45 · unverified 0.2 | Evidence strength for whether the event occurred. Weak evidence is down-weighted, not discarded. |
| `cause` | strike/sabotage 1.0 · cyber 0.8 · technical 0.8 · sanctions 0.6 · maintenance 0.15 · unknown 0.7 | Scheduled maintenance is planned downtime, not degradation. Sanctions bite gradually rather than removing capacity outright. |
| `damage_severity` | destroyed/damaged/shutdown/active/unknown 1.0 · degraded 0.7 | How badly the facility was reported hit, read from the incident's own damage observation. |
| `half_life` | evidence-driven (§5) | Set by observed → estimated → modelled recovery evidence. |

Events below a 0.01 contribution are dropped so the time series does not carry a long
meaningless tail.

`damage_severity` is **always** applied, and deliberately orthogonal to recovery:
recovery evidence changes the DECAY and the floor of the tail, never this initial
multiplier. That orthogonality is what makes adding a recovery record monotonic — it
can only speed the decay or cap the tail, and can never remove damage that was
observed.

> The `status_multipliers` block in `methodology/scoring.json` (repaired 0.1 ·
> degraded 0.7) is **DEPRECATED** and is not read by the scorer. It applied only when
> the recovery kind was `modelled`; iteration 7 replaced it with `damage_severity`. It
> is retained so an N-1 config reader does not break. Do not reintroduce it.

### Per facility

The **strongest single live contribution wins** — not the sum of a facility's events.

A refinery hit four times in a month is heavily disrupted, but it cannot be more than
100% disrupted. Summing would let repeated strikes on one site outweigh the entire rest
of the sector, which is both wrong and easy to do accidentally.

### Per sector

```
sector_exposure = Σ over facilities ( facility_capacity ÷ national_base × facility_weight )
sector_index    = min(1, sector_exposure) × 100
```

### Composite

```
ESDI = Σ (sector_weight × sector_index) ÷ Σ sector_weight     — over covered sectors only
```

Sector weights: refining 0.35, **electric generation 0.20**, **transmission 0.10**, oil
logistics 0.20, gas 0.10, coal 0.05. These are a judgement about systemic importance, not
a measured quantity. Electric power was split into two sectors in iteration 3 because
generation and transmission are not commensurable (see §3).

**Sectors without a capacity base are excluded and the weights renormalised**, rather
than counted as zero. Counting an unmeasurable sector as zero would treat "we cannot
measure this" as "nothing is wrong here", which understates the composite. There is a
test for this.

---

## 3. Denominators

| Sector | Base | Source |
|---|---|---|
| Refining | **tracked refinery base** (current figure in [CURRENT_STATE.md](CURRENT_STATE.md)) | National inventory: Wikipedia's *List of oil refineries* plus a sourced curated supplement, audited in iteration 2. A `refinery_reconciliation` block reports it as a share of the national crude nameplate reference, an explicit lower bound — not padded toward the reference with unlike facilities. (The iteration-2 figures, 280.6 MTPA and 85% of ~330, are historical.) |
| Electric generation | **installed MW in the AOI** (current figure in [CURRENT_STATE.md](CURRENT_STATE.md)) | Sum of WRI plant capacities inside the AOI (thermal + hydro + nuclear + other), capacity basis like refining |
| Transmission | **event-burden, not capacity** | No open capacity denominator exists. A voltage-weighted count of disrupted substations/lines is scored against a documented **saturation constant of 8 weighted concurrent events = 100**. Network inventory (substations, lines) is *context, not a denominator*; the measure is never expressed as "% offline". Public regulator reliability indices (P_saidi / P_saifi under Minenergo Order 1256) were assessed in iteration 24 and rejected as a replacement: their exclusion rule leaves attack-caused outages out or undefined, they measure distribution rather than transmission, and their grain is the grid company, so the event-burden proxy stays |
| Oil logistics | Refining base (proxy) | No published throughput denominator exists; flagged as a proxy in the emitted metadata |
| Gas, coal | *none* | Excluded from the composite |

**Regional Disruption Intensity** (iteration 3) scores a region's disruption against its
**own** base, but only for sectors that have a regional denominator — **electric generation**
(regional installed MW) and **transmission** (regional saturation). Refining and oil
logistics have no per-region base, so they are reported as **missing, never scored as
zero**. This is distinct from **Contribution to National Exposure**, which uses the national
denominator. The two are separate, switchable rankings, never conflated.

**Refining denominator audit (iteration 2).** The base parse missed several major
refineries (Moscow, Ilsky, Slavyansk, TAIF-NK, Mari El). A curated, de-duplicated,
sourced supplement (`data/curated/refineries_supplement.csv`) added them: **247.0 →
280.6 MTPA**, which lowered refining exposure 34.3 → 30.2 and ESDI 16.7 → 14.7 — an
honest correction from a more complete denominator, not a re-tune. It is **still a lower
bound**: mini-refineries and some mid-size plants remain absent (the true national total
is ~330 MTPA), so refining exposure percentages remain somewhat inflated. Refining
exposure is measured against *tracked major refining capacity* and labelled as such.

Barrels-per-day figures convert at 0.136 tonnes/barrel (1 bbl/d = 49.6 t/yr).
Cross-check: Omsk at 22.0 MTPA in the strike table converts to ~443,000 bbl/d, matching
its published capacity within 3%. There is a test for this.

---

## 4. Regional scores — two explicit framings

There are **two** regional measures, kept separate and switchable in the UI (iteration 3),
because they answer different questions and conflating them was misleading:

**Contribution to National Exposure** — (disrupted capacity in region) ÷ (national base).
This is the default and the one that sums to the national ESDI. It is deliberate: our only
regional refining capacities come from the set of refineries known to have been struck, so
a regional refining denominator built from them would make every affected region 100%
disrupted by construction. Contribution avoids that fake denominator, and reads as "how
much of the *national* base is impaired here".

**Regional Disruption Intensity** — disruption measured against the **region's own** base,
but *only* for sectors that have a genuine regional denominator: **electric generation**
(regional installed MW, from WRI) and **transmission** (regional saturation). Sectors with
no per-region base — refining, oil logistics — are reported as **missing, never scored as
zero**, so "we have no regional denominator" is never silently rendered as "no disruption".

Treating unknown as zero here would be the same error §2 avoids in the composite; a test
enforces the missing-not-zero behaviour.

---

## 5. Recovery / reconstitution — incident-level, evidence over assumption

**Iteration 2 moved recovery from facility-level to incident-level.** Each disruption has
its own recovery trajectory; recovery from one strike never resolves a later one. A
facility hit repeatedly shows the strongest *still-live* incident, not a single state
smeared backwards through time. Recovery records in `data/curated/recovery.csv` key on
`incident_id`.

Recovery states: `impaired`, `partial_restart`, `substantially_restored`,
`fully_reconstituted`, `unknown`. **A partial restart ("operations resumed") is recorded
and displayed but never treated as full reconstitution, and never invents a
restored-capacity percentage.**

### Evidence precedence (rule-based, not a confidence multiplier)

Confidence decides *whether* a recovery claim overrides the model, via clear rules in
`methodology/scoring.json` (`recovery_precedence`), not by scaling a repair time by a
percentage:

1. **Observed full reconstitution**, confidence ≥ medium → closes the incident (capped
   at the residual from the reconstitution date).
2. **Observed substantial restoration**, ≥ medium → observed days become the horizon.
3. **A credible sourced estimate**, ≥ medium → its central value becomes the horizon
   (kind = estimated).
4. **Partial restart** → display only; records the restart date, does not accelerate
   decay, never implies full recovery.
5. **A low-confidence estimate** (< medium) → shown in the UI but does **not** drive the
   decay curve; scoring falls back to the modelled horizon.
6. Otherwise → the modelled per-sector fallback below.

The decay half-life is then set by whichever rule fired. Priority: **observed >
credible sourced estimate > modelled**. The `kind` (observed / estimated / modelled) is
carried on every recovery number and rendered in visibly different language. **A sourced
restart never looks like a guess, and a low-confidence guess never drives the index.**

A reconstitution horizon `H` (disruption → substantially restored) maps to a half-life
of `H / 3.3219`, so impairment is ~10% (the residual) at `H`.

### Modelled fallback horizons (days)

Used only when no observed or estimated evidence exists.

| Class | Horizon | Class | Horizon |
|---|---|---|---|
| Transmission line | 46 | Refinery | 150 |
| Oil/gas pipeline | 70 | Coal | 150 |
| Oil terminal, substation | 100 | Gas processing, thermal plant | 200 |
| LNG terminal | 300 | Nuclear, hydro | 400 |

These are **assumptions, not measurements**, and remain the single largest lever on any
score where no evidence exists. They were set so the implied half-lives match the
original MVP model (keeping the index continuous) — a refinery unit hit today is ~50%
"still impaired" at ~6 weeks and ~10% at ~5 months. Whether that matches reported repair
timelines is untested: the few observed refinery restorations in the corpus are much
shorter than 150 days (the per-class median is in [CURRENT_STATE.md](CURRENT_STATE.md)), and
the published horizon sweep shows how far the headline moves with this assumption. Whether
to change the horizons is an open owner decision. No systematic dataset of Russian repair durations was consulted because none
is openly available. **Replacing these with curated observed durations is the highest-
value model improvement**, and the framework now makes each such replacement visible as
an "observed" record.

Records are deduplicated by `episode_id` — a multi-day strike is one episode. Iteration 6
redesigned how the median is presented: the pooled cross-class figure is now shown only as
"mixed-infrastructure evidence" (a 2-day terminal restart and a 205-day gas-plant repair are
not one repair time), and a **per-class** median appears only once a class has ≥ 3 of its own
observed episodes, all of one evidence family. Since iteration 24's red team (RE-05) a class
whose observed episodes mix families (a unit restart and a physical reconstitution measure
different endpoints) shows no class median, only a median per (class, family) where that family
alone clears the gate. A partial restart is its own evidence family (RE-01): its date is shown,
never counted as a service restoration or pooled with one. The dashboard leads with the national observed-episode count, not the mixed
median. The dashboard shows this whole breakdown rather than hiding how much rests on assumption.

> **Live corpus counts (episodes, records, per-class medians) are generated:** see
> [CURRENT_STATE.md](CURRENT_STATE.md), not embedded here, so they cannot drift.

## 5a. Crimea and the area of interest (iteration 2; index inclusion iteration 4)

The blanket occupied-territory exclusion is narrowly, deliberately superseded **for
Crimea only**. Crimea is a **separately identified occupied unit** (`UA-CR`,
`analytic_scope: "occupied"`), not a Russian federal subject:

- It is **internationally recognised as Ukraine**, under Russian occupation. Since
  **iteration 4** it **contributes to the headline Monitored-Area ESDI** — but only through
  the sectors where it has qualifying events and a compatible denominator: **transmission**
  (event-burden; its substations/lines are context, not a denominator) and **oil logistics**
  (events vs the proxy denominator, like every region). It is **excluded from refining and
  electric generation** for lack of an inventoried base — not silently zeroed. This is
  enforced in `build_index` and by tests, including one that Crimea's contribution is
  recomputed across the whole historical series.
- Index inclusion is an **analytic choice, not a statement about sovereignty**. The headline
  is named **"Monitored-Area ESDI"** (Belarus + monitored Russian regions + Crimea) so the
  point is explicit. Crimea is **never** rendered as the Russian choropleth or labelled a
  Russian region; its distinct dashed-violet treatment, sovereignty/occupation banner and
  "occupied"/"UA" tags are driven by `analytic_scope`, independent of index inclusion.
- Every analytic/safety limit (no coordinates, no range-to-target, no facility-level asset
  deck, no targeting) applies to Crimea exactly as elsewhere. The exception is only geographic.
- The other four annexed oblasts (Donetsk, Luhansk, Zaporizhzhia, Kherson) remain fully
  excluded and resolve as `excluded_occupied`.

Surrounding **context countries and the Black Sea** are drawn from Natural Earth 50m as
display-only geography — no infrastructure is ingested and nothing there is scored. The
**Far Eastern Federal District remains structurally supported but analytically
disabled** pending sufficient event/coverage justification.

---

## 6. Regional effect categories

Derived from data:

| Category | Definition |
|---|---|
| Generation margin | Impaired MW ÷ region's own installed MW |
| Fuel production | Impaired refining MTPA ÷ national refining base |
| Logistics | Weighted count of impaired oil-logistics nodes |
| Heating season exposure | Impaired thermal generation, October–April only |
| Repair burden | Count of facilities with impairment still decaying |
| Recurrence | Mean recorded events per affected facility |

**Not modelled** — emitted as `null` with a reason, and displayed in the UI as "not
modelled" rather than omitted:

| Category | Why |
|---|---|
| Industrial impact | No open regional industrial-consumption data ingested |
| Civilian electricity reliability | No outage-duration or customer-minutes-lost source |
| Military-industrial implications | Would require mapping defence production to energy supply — out of scope |
| Cross-region dependencies | Requires grid topology and inter-regional flow data |

A missing row would read as "nothing happening", which is a different and wrong claim
from "we have no data". Hence the explicit null.

---

## 7. Assumptions

1. **Area of interest (locked in iteration 1).** Belarus, the six western Russian
   federal districts (Central, Northwestern, Southern, North Caucasian, Volga, Ural)
   and the **Siberian Federal District** — 79 regions. The original brief's ambiguous
   "west of the division" phrasing has been retired in favour of this explicit list.
   The **Far Eastern Federal District** is defined in `FE_REGIONS` but not enabled;
   adding `"Far Eastern"` to `AOI_FEDERAL_DISTRICTS` in `pipeline/config.py` turns it
   on with no other change. Buryatia and Zabaykalsky Krai are treated as Far Eastern
   (they were transferred there from Siberia in 2018), so they are currently out of
   scope; Natural Earth's metadata still miscalls them Siberian.

2. **Occupied Ukrainian territory is excluded, with one documented exception.** All of
   it is internationally recognised as Ukraine, and none of it is a Russian federal
   subject. Natural Earth files Crimea and Sevastopol under Russia; the pipeline
   overrides that, and there is a test.

   The **four oblasts claimed in 2022 are fully excluded.**

   **Crimea is the exception.** Since iteration 4 it is carried as a separately
   identified *occupied unit* — `analytic_scope: "occupied"`, `esdi_included: true`
   (`SPECIAL_UNITS` in `pipeline/config.py`, where Crimea and Sevastopol are merged
   into `UA-CR`) — and it **contributes to the headline Monitored-Area index** through
   the sectors where it has qualifying events and a compatible denominator. It keeps
   distinct styling and sovereignty wording throughout, and is never labelled a Russian
   region. Index inclusion is an analytic choice about where disruption is being
   measured; it is not a statement about sovereignty. Every other limit still applies
   to it unchanged — no incident coordinates, administrative-region precision only. See
   §5a and `CLAUDE.md`.

   This paragraph previously said Crimea was excluded, which contradicted both the code
   and §5a of this same document. The error is recorded here rather than silently
   deleted, because a future reader finding the two accounts needs to know which one
   was wrong.

3. **Natural Earth's `region` field is unusable** and is not used. It predates the 2010
   creation of the North Caucasian Federal District and files the entire Southern FD
   under "Volga". The federal-district mapping is carried in `pipeline/config.py`
   instead. Natural Earth's ISO codes for the two Moscow entities are also swapped
   relative to the official standard, so the join key is the region *name*.

4. **Lines are assigned to the region containing their midpoint.** A 500 kV line can
   cross four oblasts. Lines are counted, never used as a capacity input, so a
   misassigned line cannot move a score.

5. **Month-precision dates are anchored to the first of the month** for decay
   arithmetic. The precision is preserved on the record and shown in the UI.

6. **Attribution is reported, never asserted.** Events from the strike table carry
   `attribution_confidence = "probable"`, reflecting media reporting of responsibility
   rather than independent confirmation. Curated events carry a hand-set label
   (`confirmed`, `probable` or `possible`) with no test of independent confirmation behind
   it; most of the curated "confirmed" labels rest on a single article. The label is not
   read by the score, and the dashboard shows every theatre attribution as *reported*,
   never as confirmed (iteration 23). An event with no reported attribution carries
   `not_applicable`.

7. **Unenumerated event series are counted, not invented.** Where a source says a
   facility was hit "at least 16 times" without listing dates, only the extractable
   bounding dates become events; the count is recorded separately and the UI flags the
   series as undercounted. There is a test.

---

## 8. Coverage

The dashboard states its own coverage in the top ribbon: enumerated oil-sector strikes
against the benchmark's reported total (the live figures are in
[CURRENT_STATE.md](CURRENT_STATE.md)). The numerator counts only strikes dated on or before
the end of the benchmark's last period, read from the table's own period label; strikes
recorded after it are outside the ratio and counted separately (iteration 23). Counting them
made the ratio rise with every build without any new benchmark.

The benchmark comes from the source article's own tabulation of reported strikes on
Russian oil facilities by war year. It is used only to state coverage and is never an
input to any score.

The gap is events reported only in prose. The main Wikipedia article covering attacks
in Russia is 298,000 characters with zero structured tables; parsing it into incidents
reliably is beyond MVP scope and would risk fabricated records.

**Sparse 2022 coverage is correct, not a gap.** The benchmark records 3 strikes in the
first war year and 13 in the second. A near-empty 2022 reflects reality.

## 8a. Facet counts and data-driven controls (iteration 4)

The pipeline emits `snapshot.facet_counts` — whole-corpus counts per UI dimension, with the
kinds kept **separate**: point assets, network lines, incident classes, sectors, causes,
confidence, recovery state, evidence kind. A class can have infrastructure but no incidents
(LNG today) or incidents but no inventoried asset (refineries) — these are different numbers,
never merged. The left-rail filters derive **visibility** from these corpus totals: a control
exists iff the whole current dataset holds a record for it, so controls never flicker as the
timeline or another filter moves. A category that becomes non-zero in a later rebuild
reappears on its own. Every genuinely-zero control is audited in
[ZERO_COUNT_AUDIT.md](ZERO_COUNT_AUDIT.md) before being hidden — coverage is improved from
public sources first, and only what stays zero is hidden.

**Gas is tracked but uncovered.** LNG liquefaction (MTPA), gas-processing throughput (bcm/y)
and pipeline capacity (bcm/y) are incompatible units and are **never summed** into a single
"gas capacity". The gas sector therefore carries records (events and infrastructure) but a
**score of 0** — record count is not the sector score. Gas re-enters the composite only if a
defensible single-basis denominator is established.

## 9. Analytic scope vs geographic/network context (iteration 5)

Iteration 5 makes one distinction first-class: **what the dashboard SCORES** versus **what
it DISPLAYS**. The map can depict much more of Eurasia than the degradation model covers.

- **Analytic scope** is unchanged: Belarus + the monitored western-Russian federal districts
  + the Siberian FD, plus **Crimea** under its documented occupied-unit methodology (§5a).
  Everything analytic carries `scope="analytic"`. The Far Eastern FD stays outside the model.
- **Context scope** (`scope="context"`) is display-only geography: the continental oil/gas
  trunk network, the broadened country layer, and major rivers. **Nothing with
  `scope="context"` can enter ESDI, regional intensity, rankings, recovery, or incident
  counts.** `build_index` never reads the context files; regression tests enforce it.

**Continental pipeline network.** A separate ingestion path (`build_pipeline_network.py`)
collects major oil/gas trunks across Eurasia from **OpenStreetMap/Overpass (ODbL)**.

Routes are reconstructed from OSM **route RELATIONS, not from ways** (iteration 9). A trunk
line is a chain of ways split wherever any tag changes, so judging each piece against a length
threshold destroyed most of the network — see [PIPELINE_GAP_AUDIT.md](PIPELINE_GAP_AUDIT.md).
The order is: assemble the route, *then* threshold, *then* simplify. Segments join only on
exactly-shared endpoints; the single distance rule (≤ 100 m) applies solely between components
of the same relation, where OSM has already asserted they are one pipeline, and every such join
is counted in provenance.

Overlap with the analytic layer is **MARKED, never deleted** (`analytic_overlap`), and the
frontend suppresses the double-draw. The context toggle is independent of the analytic layer,
so withholding data to make the map tidier would make the context layer wrong on its own terms.

Route/geometry quality is **derived from source vertex density, never asserted**: OSM ships
5,000-vertex corridors and 3-point placeholders under identical tags, so `route_quality`
reports what the source actually contains. **Topology known ≠ geometry known** — sourced
connection facts live in `data/curated/pipeline_topology.csv` and are never turned into a drawn
line; tests enforce both halves.

**Global Energy Monitor's GGIT/GOIT are the authoritative trackers and the cited
cross-reference.** Their provisional `map-data` branch was ingested in iteration 10; see
[SOURCES.md](SOURCES.md) §7 for what that does and does not establish. Facet counts keep
analytic pipeline lines and context routes as **separate dimensions** (`line_class` vs
`context_route_class`) so context can never imply disruption.

> This paragraph described the pre-iteration-9 way-based builder — named
> `usage=transmission` ways ≥ 50 km, de-duplicated by way id — until iteration 12. That
> design is explicitly forbidden by `CLAUDE.md`, and the audit of why is in
> PIPELINE_GAP_AUDIT.md.

**Country geography & rivers.** The country layer is geographic, not a hand-picked list:
every Natural Earth 50m admin-0 country intersecting the Eurasian context frame is drawn,
except Russia/Belarus (analytic) — which also keeps Crimea, filed by Natural Earth inside the
Russian polygon, from ever being painted as ordinary Russian context. Country-label priority
is data-driven from Natural Earth **LABELRANK**; a zero-energy-data country still gets a
border and a label. Major rivers come from Natural Earth `rivers_lake_centerlines`, emphasis
by **scalerank**. Both are pure context — never scored.

### 9a. Gas and coal: covered? (iteration 5 decision)

- **Gas stays UNCOVERED.** LNG liquefaction (MTPA), gas processing (bcm/y) and pipeline flow
  (bcm/y) are incommensurable and are never summed. No single "Gas" denominator is defensible,
  so gas is exposed only as separate sub-measures and its weight is renormalised away — it
  carries real records (including GPP strikes) but scores 0, which the UI states. Activating
  gas was red-teamed and rejected as misleading.
- **Coal stays UNSUPPORTED.** The `coal` asset class was split into `coal_mine` +
  `coal_terminal` (coal-fired generation remains under electric generation — no double count).
  Coal is now inventoried, but **no kinetic/sabotage disruption to AOI coal infrastructure
  exists** in credible open sources, so the sector does not score. An inventory is not
  disruption.

### 9b. Curated strikes on inventoried refineries

A curated strike on a refinery that is already in the national refining inventory now
contributes that refinery's **full tracked capacity as exposure**, via an explicit
`linked_asset_id` to a refinery asset — the identical treatment a wiki-sourced strike on the
same refinery already receives. This is *exposure* (share of the tracked base sitting at a
disrupted site), never a claim of quantified capacity loss (`capacity_affected` stays null,
and the quantified-capacity count stays 0). It removes an inconsistency where a curated
strike scored 0 only because it was curated rather than parsed from the wiki table.

### 9c. Data contract

The emitted payload carries `schema_version` and a `data_manifest.json` (files + sizes +
optional flags). The frontend renders schema N and N-1, degrades on skew, and lazy-loads the
optional context layers — a missing or late optional file yields an empty layer, never a
white screen.

## 10. Country systems (iteration 14)

Full analysis: [GLOBAL_METHODOLOGY.md](GLOBAL_METHODOLOGY.md). The decisions in force:

- **The Monitored-Area ESDI stays theatre-only.** Its sector weights are an unvalidated judgement
  set at the MVP; its decay horizons were calibrated on repeated strikes with almost no restart
  reporting; its transmission measure saturates at eight struck substations, which any country
  with routine grid reporting would pin at 100. None of that transfers to hurricanes, wildfires
  and refinery fires. Re-using it silently would produce numbers that look comparable and are
  not. This section changes nothing about how the ESDI itself is computed.
- **Country systems publish no score.** `index` and `headline` are `null` with a stated reason.
  Every sector carries one of six states (SCORED, EXPERIMENTAL, CONTEXT_ONLY,
  INSUFFICIENT_EVIDENCE, NOT_APPLICABLE, NOT_YET_RESEARCHED) and a reason; this iteration none
  exceeds CONTEXT_ONLY, because no recovery model for a country has been approved. The lanes'
  assessments of what each sector *could* reach are published beside the state.
- **Events meet a declared threshold** (`data/curated/systems/inclusion_threshold.json`, seven
  clauses) and carry the clause they met. The threshold is not applied to the theatre corpus,
  which predates it and mostly would not pass it.
- **No cross-country comparison of counts or scores.** Context, freshness, readiness, evidence
  coverage and reporting environment may be compared; counts and scores may not. Systems are
  listed alphabetically, and every count appears beside the reporting environment that produced
  it.
- **Owner decisions outstanding** are listed in GLOBAL_METHODOLOGY.md §8: the recovery model for
  non-conflict events, new causes (natural hazard, labour, supply shortfall) and an upstream
  sector, threshold parameters, grid consequence measures, and disputed-territory aggregate rules.

## 11. History, provenance and review (iteration 16)

None of this changes a number. It changes what a historical number is allowed to be called.

- **Three histories, never one line.** A *current-evidence reconstruction* is today's code and
  corpus evaluated at a past date; the comparison workspace defaults to it, and so does the
  timeline. *As published* is what the deployed dashboard actually served, read from
  deployed commits. It is reliable from 2026-08-29 and unavailable, never reconstructed, before
  then. *Engineering regression fixtures* are synthetic test inputs. The pinned-source run
  (`--as-of 2026-08-28` with Wikipedia inputs pinned) is a reconstruction reference, not an
  archive. See [HISTORICAL_REPRODUCIBILITY.md](HISTORICAL_REPRODUCIBILITY.md).
- **One event date is not one knowledge date.** The build of 2026-10-10 first served seven
  events dated before the 2026-10-09 build. As published, the ESDI moved from 9.08 to 14.40.
  A reconstruction places those events on their own dates, so it does not put their effect
  between those two days. Both
  are true, and they answer different questions. A test pins both.
- **OSM geometry is context only.** Substations and lines feed the transmission context
  measure. A fresh OSM fetch changed the geometry and left the ESDI and every sector value
  identical. Each build records the Overpass base timestamp and a hash per input
  (`snapshot.context_geometry_inputs`).
- **Country records need independent review** ([REVIEW_GOVERNANCE.md](REVIEW_GOVERNANCE.md)), and a
  record under an active attack campaign publishes the event but not the facility's status
  ([CURRENT_EVENT_PUBLICATION_POLICY.md](CURRENT_EVENT_PUBLICATION_POLICY.md)). Since iteration
  17 the theatre's own campaign is under a policy of its own (§12).
- **Non-conflict recovery** stays observed-only, with sourced estimates labelled as estimates.
  Options for a model are evaluated, not deployed, in
  [NONCONFLICT_RECOVERY_OPTIONS.md](NONCONFLICT_RECOVERY_OPTIONS.md).

## 12. Campaign publication policy, review and output isolation (iteration 17)

**The theatre's recovery evidence waits until it is history.** While the theatre's campaign is
active (`data/curated/systems/conflict_campaigns.json`), a recovery record for one of its
incidents is used, for display, for scoring and for the build ledger alike, only when:

1. its evidence date (the observed restoration or partial-restart date; for a record with
   neither, the incident date) is at least `campaign_publication.evidence_embargo_days` old
   (60, in `methodology/scoring.json`); **and**
2. if it carries a repair estimate, the incident date plus the estimate's upper bound has passed.

A record with no date at all is never released. Until release the incident is scored on the
modelled class horizon (§5, rule 6), which **overstates exposure** for the embargo period; at 60
days the largest effect at any tested date is +0.48 points, and nothing today. An effect report
dated within 7 days of the strike is occurrence and is published at once; a later one is held
like recovery evidence. A current build refuses to run while an embargoed record is in the
curated files, because the repository is published too.

What is published instead: occurrence at administrative-region level as before; the modelled
exposure; the rule and the **counts** withheld (`snapshot.campaign_policy`), never the ids; and,
on every campaign disruption without released evidence, "Current facility status withheld during
active campaign; historical recovery evidence may be published later." The note appears on all
such disruptions, not only where a record was withheld, so that its presence reveals nothing.
Evidence for D, the options considered, and the leakage audits:
[OPERATIONAL_STATUS_DELAY_OPTIONS.md](OPERATIONAL_STATUS_DELAY_OPTIONS.md).

**Review is blind and three-role.** A country record is published as `blind_reviewed` only after
an evidence reviewer, a safety reviewer and a taxonomy reviewer, none seeing the researcher's
reasoning or each other, all accept it, and all confirm the reconciled text. Any reject rejects;
any hold, duplicate or owner question holds. There is no majority vote. The 94 records
published in iteration 14 on a single review were put through it; the grandfather list is now
empty. [REVIEW_GOVERNANCE.md](REVIEW_GOVERNANCE.md) §7.

**Outputs are isolated by build mode** (`pipeline/outputs.py`). Only a `current` build (as-of
today) may write the production payload, mirror it to the web bundle, write CURRENT_STATE or
extend the production ledger. A `reconstruction` needs an explicit output root outside both; a
`fixture` writes only to test directories. What the dashboard served on a past day is extracted
from git by `scripts/extract_published.py`, which runs no scoring code.

**First seen is taken from the as-published history**, never inferred from an event date:
`present_before_tracking` for a record already in the first reliable production build (no date
is claimed), or the date of the first deployed build that carried it.

None of these changes a current number. The pinned-source reconstruction reference
(`--as-of 2026-08-28`) moves from 16.16 to 16.48: +0.48 from the embargo, −0.16 from the
iteration's other curated changes.
