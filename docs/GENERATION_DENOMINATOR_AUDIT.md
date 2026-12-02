# Generation denominator audit

**Nothing in this document changes a published number.** Iteration 10 §22/§32 require the
corrected denominator to be produced as a *sensitivity*, not deployed. Reproduce with:

```bash
.venv\Scripts\python.exe -X utf8 -m pipeline.audit_generation_denominator
```

> **Corrected in iteration 24 (2026-12-01).** An iteration-24 study found statements here that were
> already wrong when this document was committed (2026-08-30/31). The module above was re-run on
> 2026-12-01 against the current payload, and its functions were run against the payload as
> committed with this document (`17de6ff`, as of 2026-08-31). Both give the same history. Only
> statements reproduced that way are corrected, each marked in place:
>
> - the sweep's worst date and region (2025-07-26 and RU-ROS, not 2025-11-29 and RU-MOS);
> - the national generation peak (0.97 %, not 0.44 %);
> - Moscow Oblast as the largest regional effect (Rostov Oblast's is larger; it was not
>   mentioned);
> - "generation data 2019" (WRI reports no generation for any Russian row);
> - the GEM scenarios mix bases (see "Basis mismatch" under the sweep).
>
> No published number changes.

## The question, correctly framed

Iteration 9 found that the WRI Global Power Plant Database — which supplies
`denominators.electric_generation_mw` — carries roughly **23 GW that GEM records as retired**
([POWER_SOURCE_RECONCILIATION.md](POWER_SOURCE_RECONCILIATION.md)). The tempting conclusion is
"subtract 23 GW".

That conclusion is wrong in *both* directions, and the reason is temporal.

| | |
|---|---|
| WRI's newest Russian commissioning year | **2018** |
| WRI generation data for Russian rows | **none reported**: `generation_gwh_2013`–`2019` empty on all 545; WRI's own *estimates* cover 2013–2017 (corrected in iteration 24; this row read "newest generation data 2019") |
| WRI `year_of_capacity_data` for Russian rows | **empty on all 545** |
| WRI last data-touching commit | 2022-01-26 (AUS/IND/USA/GBR only) |
| WRI retirement field | **does not exist** |
| GEM operating status vintage | **August 2026** |
| ESDI series window | 2022 → present |

So WRI over-counts by including plants retired after its census **and** under-counts by missing
everything commissioned 2019–2026. And GEM's status is a single 2026 observation: applying it
across the series would assert that a plant retired in 2024 was already gone in 2022.

**The denominator is not one number that is wrong by 23 GW. It is a census at a date, and the
index needs the census as it stood at each scoring date.**

## Present-day sensitivity (as of 2026-08-31)

The figures in this section are for the payload of 2026-08-31 (ESDI 17.57). "Today" below means
that date. Re-run on 2026-12-01 (ESDI 4.91): generation 0.02 % on the same 219,992 MW, about
44 MW disrupted, and a maximum movement of ±0.0047, which cannot change the two-decimal headline.

The generation sector score is a capacity share (disrupted ÷ installed), so it is exactly
inversely proportional to the denominator and each scenario is one multiplication. The composite
renormalises over covered sectors (weights: refining 0.35, generation 0.20, transmission 0.10,
oil logistics 0.20; gas and coal are uncovered, not zero-disruption).

Baseline: generation **0.07 %** on **219,992 MW** — about **154 MW** of decay-weighted disrupted
generating capacity.

**Maximum movement at today's date, including deleting the sector outright: ±0.0165.** The
headline is published to two decimal places, so **the denominator can change it today.**

## Full-history sweep

Today is one step in a 245-step national series and 80 regional series (258 steps on
2026-12-01). Sweeping every timestep under each scenario (`sweep()` in the audit script):

| Scenario | Max \|ΔESDI\| national | Date | Max \|ΔESDI\| regional | Region |
|---|---:|---|---:|---|
| GEM Aug-2026 operating basis | **0.0287** | 2025-07-26 | 0.0287 | RU-ROS |
| WRI less GEM-retired | 0.0266 | 2025-07-26 | 0.0266 | RU-ROS |
| Denominator halved (bound) | 0.2282 | 2025-07-26 | 0.2282 | RU-ROS |
| Sector deleted (absolute bound) | 0.2282 | 2025-07-26 | 0.2282 | RU-ROS |

*Corrected in iteration 24 (2026-12-01).* The table gave every worst case at 2025-11-29 in RU-MOS,
and 0.0267 for the second row. `sweep()` returns 2025-07-26 and RU-ROS for every scenario, and
0.0266, on both the 2026-08-31 payload and the 2026-12-01 one.

**Regional ordering first changes on 2025-07-26.** National generation disruption peaked at
**0.97 % on 2025-07-26**, about fourteen times the 0.07 % of 2026-08-31. *(Corrected in iteration
24: this read "0.44 % around 2025-11-29 — six times today's level". 0.44 % on 2025-11-29 is the
peak of Moscow Oblast's series in `index_regional.json`, not the national one.)*

**Basis mismatch** (*added in iteration 24, 2026-12-01*). The two GEM scenarios apply
**whole-country** Russia + Belarus figures to an **AOI-only** denominator:

- GEM operating 251,687 MW and GEM retired 22,991 MW are both whole-country figures. They match
  WRI's whole-country Russia + Belarus total of 236,755 MW (228,220 + 8,535).
- `electric_generation_mw` is 219,992 MW, the area of interest only.
- So the module scales the denominator by 1.1441 and 0.8955.
- Like-for-like factors (GEM ÷ WRI, same footprint) are 1.0631 and 0.9029. With those, the worst
  movement is **0.0135** (operating basis) and **0.0245** (less retired), not 0.0287 and 0.0266.
  Both still fall on 2025-07-26 in RU-ROS.
- The module is unchanged. Whether future sensitivity runs use like-for-like factors is an owner
  decision, not yet taken (see "Vendor-row errors" below).

## Regional exposure — the largest effect, and the one nearly missed

**Rostov Oblast (RU-ROS) published `regional_intensity.sectors.electric_generation = 1.33`
against an `installed_mw` of 8,154 on 2026-08-31. Moscow Oblast (RU-MOS) published 0.29 against
14,589.** Both are WRI-derived regional denominators. Both regional composites are 100 %
generation-driven (`covered_sectors: ["electric_generation"]`), so they move with the denominator
roughly one-for-one: about ±12 % under the realistic scenarios as coded. On like-for-like factors
(above) it is about −6 % and +11 %. Either way it is an order of magnitude more than the national
headline. On 2026-12-01 the two read 0.46 and 0.0.

*Corrected in iteration 24 (2026-12-01).* This paragraph named Moscow Oblast as the largest regional
effect and did not mention Rostov Oblast. In the 2026-08-31 payload, Rostov carried the larger
intensity, and it is the region in every row of the sweep.

**78 regions publish `installed_mw` from this same 2018 census.** An earlier draft of this
document asserted that "no region has a non-zero generation intensity"; that was **false** — it
came from reading the wrong key (`regional_intensity.electric_generation` rather than
`regional_intensity.sectors.electric_generation`) and was never measured. The regional exposure
is the *largest* effect of the stale denominator, not the absent one.

## A scoring bug was suppressing the number this audit measures

The independent analytic red-team found that `_facility_registry` in `build_index.py` used to
`continue` on an `asset_id` it had already seen. Incidents arrive date-sorted, so the **earliest**
incident fixed a facility's capacity and every later one was discarded — including a later
`linked_asset_id`.

Novocherkasskaya GRES was struck twice. The first record carried no link; the second linked it to
a **2,214 MW** inventoried plant. The second was thrown away, and a station with a confirmed live
disruption contributed **0 MW**.

Fixed: capacity fields are now folded across every incident for a facility, first non-null per
field. Effects:

- Decay-weighted disrupted generation: **44 MW → 154 MW** (3.5×).
- Generation sector score: **0.02 % → 0.07 %**.
- National ESDI on 2026-08-31: **17.86 → 17.57** (most of that difference is one extra day of
  decay; the linkage fix raises generation and lowers nothing).
- Current-date denominator sensitivity: **0.0047 → 0.0165**, i.e. from below publication
  precision to above it.

**The earlier "analytically inert" conclusion was therefore doubly wrong:** it was scoped to a
single timestep, and it rested on a number a bug was suppressing 3.5×.

## Historical sensitivity — NOT computed, and why

Addendum §12: *"Do NOT retroactively apply 2026 operating status across 2022–2026. If historical
status dates are insufficient, say so and stop at the present-day sensitivity."*

They are insufficient. Building a census-at-date needs, per generating unit: capacity, a
commissioning date, and a retirement date. Against the sources actually in this repo:

| Requirement | WRI GPPD (in repo) | Status |
|---|---|---|
| Capacity MW | present | ok |
| Commissioning year | **275 of 545 plants (50 %); 35 % of capacity undated** | insufficient |
| Retirement year | **field does not exist** | fatal |
| Unit-level granularity | plant-level only | insufficient |

WRI dates only 14 Russian plants at 2015 or later and none after 2018, so it cannot even bound
the post-2018 build-out. **A historical census cannot be constructed from what is here, and no
historical sensitivity is reported. Constructing one from present-day status would be
fabrication, so it was not done.**

### What would close it

GEM's **Global Integrated Power Tracker** carries per-unit `Start year` and `Retired year`, which
is exactly the missing axis. It is form-gated like GGIT/GOIT, so it needs the same
human-in-the-loop acquisition the pipeline importer already models. With that file:

1. Crosswalk WRI plant ↔ GEM unit at **unit level**, rolled up to a station key (§13 of the
   addendum: crosswalk at the lowest defensible level). Ambiguous matches go to
   `data/review/`, never auto-merged.
2. Build `installed_mw(t)` as a step function from commissioning and retirement years.
3. Replay the frozen 2026-08-28 regression build on that basis and publish **both** series.

Until then the honest position is the one stated above: a dated census, its vintage disclosed.

## Vendor-row errors (iteration 24, 2026-12-01)

The iteration-24 study checked four WRI rows against sources and found all four wrong in the
vendor file:

- a duplicate Smolensk TPP-2 row placed in Rostov;
- Moscow's CHP-21 placed in the wrong region;
- a "CHP-23" row that is four plants;
- a "Surgut GRES-2" row that is two plants.

They are **not applied**, and the figures above are on the uncorrected rows. Correcting a
denominator is an owner decision, and two are open:

1. whether to correct these rows through a curated vendor-override layer (exclude, re-region or
   split by `gppd_idnr`, each with a source and a reason), which as a denominator change needs a
   frozen replay with both bases published;
2. whether future sensitivity runs use the like-for-like factors above instead of whole-country
   GEM figures.

The owner packet for both is OQ-24-23, filed with the iteration-24 owner packets
([ITERATION_24_OWNER_PACKETS.md](ITERATION_24_OWNER_PACKETS.md)).

## Recommendation

1. **Do not change the denominator in this iteration** — but not because it is harmless. It is
   not: it moves published values nationally and materially more regionally. A corrected
   present-day denominator applied backwards across 2022-2026 would assert 2026 retirements in
   2022, which is a different error, not a fix. The blocker is the missing temporal basis, and
   this is now a **known material defect awaiting a source**, not a curiosity.
2. **Disclose the vintage.** Publish the denominator's basis and census date alongside the value
   (`"basis": "WRI GPPD, Russian rows dated to 2018, no retirement field"`), so the figure cannot
   be read as current. This is a labelling change and touches no score.
3. **Acquire GIPT before attempting the historical series**, not after.
4. **Disclose the vintage on REGIONAL figures too**, not only the national one — that is where
   the exposure is largest.
5. **Re-run `sweep()` whenever generation incidents are added.** Break-even for moving the second
   decimal is a generation score near 0.17 %, not the 1 % an earlier draft guessed.

## Provenance

- WRI Global Power Plant Database v1.3.0, `output_database/global_power_plant_database.csv`,
  CC BY 4.0. Russian subset: 545 plants, 228,220 MW. Fetched by `pipeline/build_assets.py`.
- GEM Global Integrated Power Tracker figures quoted from
  [POWER_SOURCE_RECONCILIATION.md](POWER_SOURCE_RECONCILIATION.md) (iteration 9), CC BY 4.0.
  **Not re-verified in iteration 10** — GIPT was not acquired, and these enter this document as
  sensitivity inputs only, never as a denominator.
