# Iteration 24 owner decision packets

Each packet asks one question the lead may not decide. Nothing here has been decided silently:
where the lead made a call inside its remit, the call is stated with how to reverse it. Ids are
the decision register's (`docs/OWNER_DECISION_MATRIX_20.md`, `docs/OWNER_DECISIONS_22.md`,
`docs/METHODOLOGY_RED_TEAM_23.md`) or new (`OQ-24-n`). Live figures are never quoted here; see
`docs/CURRENT_STATE.md`.

Triage of the whole standing register (74 items, iteration 24): 3 block current work, 25 need
the owner only, 21 can be researched further before a decision, 25 block nothing. The three
blocking items come first.

## A. Blocking current work

### D-36 — does an event or restored total count toward the clause-5 floor?

- **Blocks:** one held China typhoon record (Guangdong, 2025) that rests on a cumulative household
  figure, and any re-sourced record whose only figure is an event or restored total.
- **Iteration 24 research:** the relay lane looked for a same-day first-party count at or above
  the floor and found none, so the record stays held under the interim practice.
- **Options:**
  1. at-one-time counts only (the current interim practice);
  2. totals accepted with a stated multiplier floor;
  3. totals accepted with the qualifier `component_only`.
- **Lead recommendation:** 1, unchanged. A total and a peak are different measures, and the
  methodology's "never present an estimate as an observation" points that way.

### D-35 — methodology re-bases as a batch

- **Triage flag:** the three Helene records (Georgia, North Carolina, Florida) published again in
  `931904f` might be the re-base D-35 asks about.
- **Lead call (reversible):** they are not. All three keep threshold clause 5, unchanged. Only the
  figure changed: from an estimate or an unsourced value to DOE's first-party at-one-time peak,
  through three blind roles. The lead treats that as a stricter figure correction inside the
  existing clause. Milton was not touched.
- **To reverse:** one queue edit per record returns each to held.
- **Still open:** the rest of the D-35 batch.

### M8 — no-widening per rule, and routing between layers

- **Evidence from iteration 24 (XL-01):** an impact record republished a Canadian cyber event the
  Canada queue had rejected under the cyber threshold. The two records dated the incident three
  days apart (detection against disclosure), and the reconcile looked only one day either side.
- **Fixed in `24-07`:**
  - the window is now 3 days, and 30 days when both records are cyber;
  - the impact record is withdrawn;
  - two false matches the wider window produced were ruled distinct, with reasons.
- **Owner questions:**
  1. Is the window right? A wider window means more refusals for the lead to answer; it never
     lifts a hold.
  2. Should no-widening also hold a whole class that a country system holds pending an owner
     decision (for example EEA-3 without load shed, D-37)?
  3. Should an impact record that meets a system clause be routed into that system's queue?
  4. Does the rule cover `attempt_no_service_impact` records? As written it makes no exception,
     and the lead applied it to one.

## B. New in iteration 24

### OQ-24-1 — does one shared official quote merge two reporting chains?

- **Case:** an Iranian water record. Two outlets each quote the same official sentence but
  otherwise report independently.
- **The choice:** under publisher joining, they could be one origin (the quote) or two (the
  chains). Evidence Confidence v2 counts origins, so the answer moves the record's category.
- **Lead recommendation:** one origin for the claim the quote carries, two for anything else
  either outlet reports itself.

### OQ-24-2 — a storm name in an id the sources no longer support

- **Case:** `us-2022-12-23-winter-storm-elliott-maine-outages` is published again. No opened source
  names Elliott, so `hazard_name` is null and the record is outside the Elliott episode.
- **Options:**
  1. keep the id; ids are permanent references, and a Duke record already does this;
  2. rename it, with the old id as `renamed_from`.

### OQ-24-3 — Winter Storm Fern: Tennessee id date and the episode name

- The Tennessee record's id says 24 January; the reviewed date is 25 January.
- The episode's "23-27 January" span matches MEMA's own wording but no other source.
- **Lead recommendation:** keep both and note them, or rename the id with `renamed_from`.

### OQ-24-4 — naming utilities in the Washington bomb-cyclone record

- The record says "a second utility" where the source names it.
- **Owner call:** name the utilities as the source does, or keep the abstraction.

### OQ-24-5 — EEA-3 with no load shed (D-37), now with evidence

- **New evidence:** research wave A filed three Canadian grid-operator records under clause 5:
  - an AESO EEA-3;
  - an IESO Emergency Operating State;
  - one more of the same kind.
- **Status:** they wait on D-37 and are not in review.
- **Time limit:** the IESO notices age out of the operator's feed in about February 2027; the lane
  saved a dated copy locally.

### OQ-24-6 — is an app-platform outage "telecom"?

- **Case:** the October 2022 Kakao data-centre fire outage in Korea (messaging, payments,
  transport apps). It is not filed.
- **Options:**
  1. telecom;
  2. outside the sector vocabulary (the current reading);
  3. a new `digital_platform` service.

### OQ-24-7 — theatre source types: per address or per record?

- **Background (SR-02, fixed in `24-10`):** curated theatre rows list types and addresses as two
  lists, and 46 of 59 rows list more types than addresses.
- **Current behaviour:** the payload attaches a type to an address only when the counts match,
  and serves the full list at record level.
- **Owner call:**
  1. curate types per address (a curation pass over 59 rows);
  2. declare them record-level and drop the per-address field.

### OQ-24-8 — approximate restart dates that drive scoring (D52-06)

- **Case:** two theatre recovery rows give an approximate restart: one says "second half of June",
  the other "end of August". Each is served as a day-precise observation with an observed day
  count, and that count drives the scoring horizon.
- **The question:** may an approximate restart drive scoring as "observed"?
- **Options:**
  1. serve it with a precision field and keep it driving scoring;
  2. demote it to "estimated";
  3. do not let it drive scoring.
- **Lead recommendation:** 1, plus a build check that the stated day count matches the dates. One
  row is 205 days stated against 209 by the dates.

### OQ-24-9 — one theatre record dated to a day the curator says is not established (D52-07)

- **Case:** a 2025 theatre record carries `date_precision: month` with a day-shaped date. The
  index anchors it on that day.
- **Effect of a fix:** correcting the date to the month moves a scored input, so the ESDI shifts
  slightly.
- **Lead recommendation:** correct it, and add the shape check the country systems already have.
  Not done without a ruling, because it changes a number.

### OQ-24-10 — coarse-precision evidence windows (D52-15)

- **Case:** a year-precision impact record counts as "at the time" for any source dated within
  that year plus 30 days.
- **Owner call:** keep the window, or narrow it for month and year precision. The CSV dictionary
  now says "day, month or year" (`24-08`).

### OQ-24-11 — source roles of encyclopedias and grid operators (SR-08, SR-09)

- **Encyclopedias:** nine country citations type Wikipedia as media or dataset. Options:
  1. retype them as `aggregator` (the discovery-aid role);
  2. add an `encyclopedia` role.
- **Grid operators:** Hydro-Québec and AESO releases are typed `official` on records where they
  are the affected operator. The lead would retype them `operator` through review.
- **IESO:** a system operator, not the affected party. Owner call.
- **Status (added 2 December 2026):** the lead applied option 1 and the operator retype in `24-14`
  (`1a13c7b`), through three blind roles, and both are served. They are lead calls, reversible: if
  the owner chooses option 2, the encyclopedia citations are retyped through review (either role
  is a discovery aid and never an origin). IESO and system operators generally (OQ-24-19 item 2)
  remain open.

### OQ-24-12 — OE-417 rows as inclusion basis 1

- **Ruling by the blind evidence and attribution roles:** an OE-417 row stands alone on basis 1
  when its federal criterion itself states a lost operational function, such as complete loss of
  control-centre monitoring for at least 30 minutes. A generic "causes interruptions" checkbox
  with no stated effect does not.
- **Status:** two records are published on that reading (`24-09`).
- **Owner call:** confirm, or require corroboration beyond the filing.

### OQ-24-13 — the recovery-horizon reading (before M1a option 2)

- **Finding (iteration-24 study):** M1's 150-against-47-day comparison sets a single-facility
  reading against a fleet-survival reading. No asset class has enough completed cases to estimate
  a horizon.
- **The question:** which reading does the owner intend?

### OQ-24-14 — refinery capacity basis inputs (M1b)

- **Finding (iteration-24 study):** a uniform first-party basis covers 10 of 34 refineries.
- **Three scored inputs are in question:**
  - Afipsky: 6.25 Mt native against 7.14 Mt from a conversion artifact;
  - TANECO: a 2010 first-phase design figure;
  - condensate: a rule for Salavat and TAIF-NK.
- **Already done (`24-06a`):** the article-order dependence is fixed. The denominator is
  unchanged.

### OQ-24-15 — link-health commits and deploys

- **Case:** the weekly link-health workflow commits only the three public link files. A link state
  reaches the served payload through the build.
- **Options:**
  1. the workflow dispatches a rebuild;
  2. it waits for the next daily refresh (the current design).

### OQ-24-16 — sources that refuse automated access

- **The sources:**
  - India: IN1 and IN2 (PIB) and IN7;
  - Saudi Arabia: SA4 (OPEC MOMR, HTTP 402);
  - United States: TSB, ferc.gov, BSEE and PHMSA;
  - the Turkish CERT's successor site.
- **Options:**
  1. a person reads them in a browser;
  2. the lanes are re-declared without them, and their state says so.

### OQ-24-17 — two published US records held because their quoted figure is not what the record says

Found in the confirmation round of the source-role pass (SR-08). Both records were published before
this iteration, and both leave the published set at the next release unless decided.

- **`us-2024-10-09-hurricane-milton-florida-outages`**
  - **Problem:** the only quoted source says "more than 3 million homes and buildings were left
    without power", but the record's unit is customers.
  - **Related:** this record is also in the D-35 re-base batch, to the DOE per-state peak.
  - **Options:**
    1. re-source it to a customer count (DOE or the Florida PSC);
    2. change the unit to what the source counts;
    3. drop the figure.
  - **Lead recommendation:** 1, within D-35.
- **`us-2022-12-07-keystone-kansas-spill`**
  - **Problem:** the quoted figure is the flow the line carries ("about 622,000 barrels per day"),
    but the record files it as facility size.
  - **Options:**
    1. measure `other`, quoted as flow carried;
    2. drop the figure (the record's inclusion rests on the spill, not the flow);
    3. re-source a stated capacity.
  - **Lead recommendation:** 2.

### OQ-24-18 — open questions from the UX wave (24-19)

Each item below is already implemented as described. The owner can reverse any of them; none
changes a score, a record or an inclusion.

1. **The impact layer's attempt label.** Readers now see "INCIDENT — NO REPORTED DISRUPTION OF THE
   SERVICE ITSELF" instead of "ATTEMPT — NO REPORTED SERVICE DISRUPTION". The definition says that
   billing, customer or business systems may have been affected and data taken, so the label no
   longer suggests the attack failed. Only the wording changed: `methodology/impact_taxonomy.json`,
   with `record_kind` unchanged. Lead recommendation: keep.
2. **Iraq and Iran `precision_policy.reason`.** These two curated strings now say
   "kinetic-attack or physical-sabotage record" and name a cyber incident as outside the rule. The
   lead counts this as wording: no policy key, record or placement changed. Lead recommendation:
   keep.
3. **Recovery on impact records.** The layer has no restoration research step. A disruption with no
   sourced end now reads "No end date in the cited sources" and points to Reported effect. If the
   owner wants restoration researched for impact records, that needs a new curated field.
4. **"Searched and not found" versus "not searched" on partial restorations.** No country record
   stores this distinction. The card now says the record does not distinguish the two unless its
   note does. A per-record answer needs a curated field (for example
   `completion_search: searched | not_searched`) and a pass over the 83 partial records.
5. **Theatre bar layout.**
   - At 1280–1535 px the view switch shows its short labels (Analyze / Focus / Brief), as phones
     already do.
   - Below 1700 px the "Monitored system" caption is hidden, so Copy view link fits on one row.
   - The alternative is a second bar row, which costs 31 px of map.
   - 1280–1420 px already took two rows before this iteration.
   - Lead recommendation: keep.
6. **The change-mode map colours.** The map uses blue/red diverging colours (blue where the index
   fell, red where it rose). UX-09 made every signed number neutral. This map encodes direction,
   not a value, but it carries the same warm-for-rise connotation. A neutral two-hue scale is
   possible.
7. **The phone home map's zoom row.** The world is now framed below the zoom row. Canada's Arctic
   islands north of about 77°N still reach under it, and clearing them means moving the controls
   off the map on phones, which costs first-screen height. The country, regional and Gulf maps
   still draw the zoom row over their own top-left corner (for example Yukon); turning on
   `clearTools` there changes their goldens.
8. **Country names.** The world layer now uses Natural Earth's long names, and the impact layer
   reads them (Bosnia and Herzegovina, Dominican Republic, Democratic Republic of the Congo). For
   the Falklands this is "Falkland Islands / Malvinas", Natural Earth's own long name and the one
   the national-context table already showed. Confirm.
9. **Filters on a country's impact tab** are kept in the page, not the address. Help and the tab
   say so. Putting them in the address would need keys distinct from the country page's own
   `f.*` keys.

### OQ-24-19 — from the second source-role pass (role2, 24-20)

1. **Areas inside a province on natural-hazard records.** A reviewer's correction to the Quebec
   derecho record named three regions inside Quebec. The reconciler left them out because the
   country systems place records at first-level region at most. Canada's published text already
   says "eastern Ontario" in one recovery note. Should natural-hazard records ever name areas finer
   than a province? Lead recommendation: no; keep admin-1 as the ceiling for every cause. The
   "eastern Ontario" wording is a candidate for the next correction pass. Published practice
   differs from that recommendation: city and facility names already appear in non-campaign records
   (Texas City, Commerce City, a Delhi substation fire). The India Assam storm record published in
   24-22 quotes its source's district and city figures. A ruling either way applies to all of these.
2. **Independent system operators.** IESO, and AESO from 24-14, are typed `operator` (family
   "Company or operator"). `system_operator` exists in the vocabulary, but no published record uses
   it. Should independent system operators be shown as "System operator"? If so, retype IESO and
   both AESO citations together.

### OQ-24-20 — absence-audit items that never reached a packet (AB-08, AB-09)

Found by the wave-1b absence audit and flagged as needing an owner decision. The 24-16 merge
covered AB-01..07 and 10-12 only. The pre-release methodology red team found that these two had
not been carried into any committed document.

- **AB-08: energy context zeros.**
  - Six territories (French Guiana, Guadeloupe, Martinique, the Northern Mariana Islands, Réunion
    and Tuvalu) are served with total production 0 and total consumption 0. On the world map,
    Tuvalu and the Northern Marianas are coloured as a reported zero.
  - The build script itself treats production 0 with consumption 0 as no basis.
  - Options:
    1. serve null with "no basis in the source year" whenever both totals are 0;
    2. keep the source's zeros as reported.
  - Lead recommendation: 1. A territory that consumes no energy is not a plausible observation; it
    is the source's absence, and the project keeps "unknown" apart from a measured zero.
- **AB-09: country-level placement and empty governorates.** In Iraq, Iran, Kuwait, Oman and Qatar,
  attack and sabotage records are kept for the country as a whole. An empty governorate's panel
  said "none were found" without saying so. The fix wave (24-21) adds that sentence to the panel,
  reading it from the system's placement policy. The open decision is whether such systems should
  also draw their governorates in a distinct "attacks not placed here" style on the map.

### OQ-24-21 — from the resumed research lanes (24-22)

1. **India's north Delhi outage id.** The record `in-2025-08-north-delhi-outage` is now dated to the
   day (22 August 2025). Role C proposed renaming it `in-2025-08-22-north-delhi-outage` to match the
   id pattern. Ids are permanent and renames are yours. Lead recommendation: keep the id; the
   month-shaped id is accurate, only less precise.
2. **Two plan-A.1 lanes are now "Planned searches run".** Canada CR1 and US R1 have run all 16
   declared queries. In iteration 16 these lanes were called "partial by construction" until the
   owner accepted the query set. The iteration-18 vocabulary was built for exactly this case:
   `declared_search_complete` reads "Planned searches run (not exhaustive)". The lead applied it.
   Revert both to `partial` if you have not accepted those query sets.
3. **India IN6 holds that wait on standing rulings:**
   - two supply-shortfall load-shedding cases (Assam 2023, Karnataka 2025): the supply-shortfall
     cause question;
   - a Rajasthan storm's aggregate renewable-evacuation loss: whether clause 4 can be met by an
     aggregate across unnamed plants.

### OQ-24-22 — from the pre-release red-team fix wave (24-21)

Each item below is implemented as described. The owner can reverse any of them; none moves the index.

1. **Two evidence counts in the history series changed.** `history_series.json`'s
   `reconstitutions_to_date` falls from 3 to 2 and `recovery_evidence_to_date` from 25 to 23. A
   fully reconstituted record's earlier partial-restart row is no longer counted as a
   reconstitution (M-01), and a partial restart is no longer also counted as an observed
   restoration (M-02). Every index array in the file is byte-identical.
2. **Index movements are shown at one decimal everywhere**, including the briefing export and the
   Comparison workspace, which used to keep two decimals so small moves stayed visible. A movement
   is the difference of the two printed one-decimal levels, so a raw −0.02 from 4.96 to 4.94 reads
   −0.1. The ribbon, What's New, the dossier and the map hover now agree.
3. **The scoring-code fingerprint is broad.** It hashes `build_index.py` and every pipeline module
   it imports (config, explain, history, lifecycle, recovery, refinery_registry, util). A
   wording-only edit to `explain.py` therefore reads as "the code that computes the index changed",
   and that day's index movement is not attributed to time decay. The lead preferred an honest
   false positive to a hand-narrowed list that could let a real scoring change read as decay.
4. **The first published ledger after the release will be long.** It lists about 46 theatre
   `source_revised` rows. These are source-type corrections from 24-10 (SR-02) that the old ledger
   never reported.
5. **The home's incident-only card** (Belarus, Singapore) opens the Atlas with its incident
   section open, not the single record. Linking the record would need record ids in the manifest's
   `impact_presence`, a shape change the home tests pin.
6. **Partial restorations no longer show a closed date span.** The header shows the onset and the
   partial restoration. For one Canadian thunderstorm record, `date_end` (2 July) may be the storm's
   last day rather than the restoration's (3 July). Showing a hazard's own end would need a curated
   field that says which date it is.
7. **Impact evidence moves from a method revision alone** (no record or source change) are still
   filed as evidence strengthened or weakened. The impact layer does not read the evidence
   method's version. Should such moves become a methodology note?
8. **Unvalued regions leave the intensity ranking (AB-14, `24-24`).**
   - **The change.** Belgorod, Kostroma and Oryol have no intensity composite. AB-02 listed them
     last with a rank number and "not measured". They are now named under the ranking, unranked,
     with the same capacity-figure caveat.
   - **On the map.** A region with no value at a date is drawn in the world map's no-data grey,
     with a legend key. Before, it would have coalesced to the lowest colour.
   - **To reverse.** Restore AB-02's rows; the null-safe helpers stay.
9. **The event circles in a two-date comparison (`1737379`).**
   - **What the map does:** in Date A, Date B or B − A, the shading follows the comparison, but the event
     circles still count events up to the timeline's date.
   - **The briefing export now:** it says so in a footer line no toggle removes, and dates the circles'
     legend key.
   - **The question:** should the live map's circles follow the comparison date instead (and, for B − A,
     show the events between the two dates)? That changes map behaviour.

### OQ-24-23 — generation denominator: four vendor-row errors (study §46)

The re-run audit checked four WRI rows against sources. All four are wrong in the vendor file:
1. a duplicate 275 MW Smolensk TPP-2 row, placed in Rostov;
2. Moscow's CHP-21, placed in the wrong region;
3. a "CHP-23" row that is four Mosenergo plants, three of them in Moscow city;
4. a "Surgut GRES-2" row that is two plants.

Correcting them barely touches the national figure (−274 MW) and cannot move today's two-decimal
headline. It does change Moscow Oblast: its regional generation denominator is inflated by 79%, so
its published regional intensity is understated by a factor of 1.79 (0.29 should have been 0.52 on
2026-08-31). The 1.79 factor and the 0.52 value are the study's own computation. The engineer who
corrected the audit doc could not reproduce them from the committed tools, so treat them as a study
estimate until the correction is replayed.

- **Decision 1.** Should the rows be corrected through a curated vendor-override layer? The layer
  would exclude, re-region or split rows by `gppd_idnr`, each with a source and a reason. Because
  this changes a denominator, the iteration-9 §30 and iteration-10 §22/§32 rules apply: a frozen
  replay, with both bases published.
- **Decision 2.** Should future sensitivity runs use like-for-like, AOI-scaled GEM factors? The audit
  module compares whole-country GEM against an AOI-only denominator. On a like-for-like basis the
  worst historical movement is 0.0135–0.0245, not 0.0287.
- **Lead recommendation:**
  - yes to both, in their own run;
  - first identify the two generic Quandra rows (R-1) and the possible Ivanovo overlap (R-2);
  - retirements stay a GIPT acquisition question (memos M-1 to M-5).
- **Status.** The stale facts in `docs/GENERATION_DENOMINATOR_AUDIT.md` are corrected in this
  iteration; the rows themselves are not.

### OQ-24-24 — confidence v1: what counts as a second host (study §91)

In 53 of 64 "confirmed" incidents (83%), the citations show fewer than two publishers reporting
the event at the time. None of this is evidence that an event did not occur. Two decisions, and
both change scores:

- **(a) Re-label 41 curated "confirmed" incidents as "probable" under v1's own host rule.** These
  are the 40 curated "confirmed" incidents with one host, plus `cur-2022-12-20-urengoy`, whose
  second host is Wikipedia. Headline effect: 4.91 → 4.77 today, and up to −9% at replay dates.
- **(b) Stop counting three kinds of citation as a corroborating host in v1 and as an origin in
  v2:**
  - a running compilation (the Moscow Times factbox, cited 30 times);
  - a citation dated before the event;
  - a citation dated more than 30 days after the event.

  Applied to the 12 strike-table cases, the headline moves 4.91 → 4.86.

(c), added by the pre-release provenance red team (PV-04): should a bare home page (for example
`https://euromaidanpress.com/`) count as a host? Four strike-table events cite one. For Gazprom Neftekhim
Salavat 2025-09-18, the home page is the only reason the event is "confirmed" (multiplier 1.0 instead of
0.75). The 24-30 fix wave flags such citations into `parser_warnings`; it changes no label.

**Lead recommendation:** take (b) before (a). Under (b) the method says which citations do not
corroborate. (a) is a curated relabel, and it should follow from a written host rule rather than
precede one. Do not replace v1: conditions 1, 2, 5 and 8 of the eight are untouched.

The study also found a parser fault: two dates in one upstream fragment, with no comma between
them. In this iteration it is flagged into `parser_warnings` and not guessed. No label or weight
moves.

### OQ-24-25 — ECI calibration run 2: five decisions before a freeze (study §92)

Run 2 is prepared, not run. Under the plan's §9 stop rule it cannot proceed without at least three
human labellers, one from outside the build. A Claude agent is not one.

1. **D-I22-4.** Confirm the bar, including the "every pair" reading of the κ 0.6 floor. Confirm the
   sign test with an amendment for the ends of the scale (High, Preliminary), or replace it with a
   marginal-homogeneity test.
2. **Red-team M13 options 2–3** ("opened" and "dated" as gates). Adopt them before run 2 or not?
   They change the frozen method, so they must come before the packets.
3. **The §4 dispute rules** (a denial later superseded; a disagreement inside one source). Change
   the model, or keep today's rule knowingly?
4. **Measurement organisations.** Which comparison of the options decides the question (memo,
   case 3)?
5. **Labellers.** Who are the three or more labellers, and which is from outside the build?

**Done in this iteration:** `scripts/eci_calibration.py` now refuses to overwrite run 1's folder and
takes an explicit run folder. The plan's §6.7 names the `origin` field, and its population figures
are marked to be regenerated at freeze time.

### OQ-24-26 — evidence confidence v2: strict relay enforcement (study §93)

Origin grouping is the one unreliable typing. About 1 source in 10 is mis-grouped, and the errors
concentrate in High. The usual shape is two outlets relaying one first-party statement that the
record does not itself cite, typed as two origins.

**Question.** Should §2's "a relay never adds an origin, cited or not" be enforced strictly? That
includes press reports that relay the same uncited statement but add different second-hand material
(the Germany pattern). In the sample, strict enforcement moves 2–3 of 8 High records to Moderate.

**If yes:** re-check origin grouping on all High records before the next publication. That is about
2–3 sources per record, with no web search needed.

**Lead recommendation:** yes. It is the method's own written rule, and the sample shows it is not
being applied.

**Already in progress:** the three clear cases (Sri Lanka, Suisun City, Qulliq) are going through
the impact correction round.

### OQ-24-27 — impact layer: named actor vs descriptor (study §94)

The attribution statuses read as sound. The actor field's shape does not: in 17 of the 37
actor-bearing records the field is not a single actor name.

| Kind of value | Records |
|---|---|
| Descriptor | 7 (one on an ATTRIBUTED record) |
| Name wrapped in caveat text | 4 |
| Multi-name or alias string | 3 |
| Name with an abbreviation packed in | 1 |
| Same party, spelled differently | 2 |

Options:
- **(A)** Editorial clean-up only, as a lead normalisation. Touches 15 records.
- **(B)** Split the field into `actor_named` and `actor_descriptor`, and restore `actor_aliases`.
  - This reverses iteration 23's T-C6 decision.
  - It loosens the "a status must name an actor" gate.
  - The attribution reviewer must re-review 17 records.
- **(C)** Null the actor on the 7 descriptor records. Risk: an ATTRIBUTED record shown as "actor not
  named" can read as weaker than its source.
- **(D)** Add an `actor_kind` field. Risk: it could become a filter to count or rank by, which the
  ban on an actor leaderboard rules out.

**Lead recommendation:** A now; B in its own run if the owner accepts reopening T-C6; C only if B
is refused; not D.

### OQ-24-28 — impact layer: cause provenance (study §95)

**Recommendation: adopt for a subset.**
- **The 72 cyber and sabotage records** get two new fields:
  - a per-source `cause_support` (yes / partly / no / not_stated) with a one-line reason;
  - a record-level cause basis (stated_by_authority / reported / claim_only / linked_by_inference /
    not_stated).
- **Unknown-cause records** get a separate record-level reason instead (stated_not_established /
  candidate_unconfirmed / sources_silent).
- **The other 154 records:** no extension until the field is tested on them.

In the sample, 3 of 17 cyber or sabotage records rest their cause on a self-claim, a presumed cause
or an unlinked later statement, and today's structured fields cannot say so.

**Cost.** A desk pass over the existing `derived_claim` text matched the page-level roll-up for 21
of 22 records, so most of the page re-reading can be avoided.

**Question.** Adopt as recommended? If so, should records with a claim_only or not_stated basis be
visibly marked in the UI, the way CLAIMED already caps evidence confidence?

**Lead recommendation:** adopt. Mark them in the UI with words, not a colour.

### OQ-24-29 — recovery: completion search (study, OQ-24-18 item 4)

A fetch-only check found a dated full-restoration statement for 0 of 20 partial records. The 95%
upper bound for this method is about 15%. What limits it is finding the page, not reading it. Some
series also end structurally: DOE's Helene reports end with one titled FINAL, and utilities rarely
say "100% restored".

- **(a)** Should the schema gain `recovery.completion_search`?
  - Values: searched_found / searched_not_found / not_searched, with not_searched the default.
  - For searched records: searched_on, method (fetch_only / search), sources_opened, and
    optionally a not-found reason.
  - The field never changes a recovery `kind` on its own.
- **(b)** Should the remaining 67 records stay not_searched? Or should a search-enabled pass be
  authorised, starting with the 8 facility (partial_restart) records, where PHMSA case closures and
  BSEE final updates are likelier?
  - **Safety limit:** for an attacked facility, restart, repair and remaining capacity are never
    researched. This pass covers non-conflict records only.
- **(c)** May a study re-opening a source set `sources[].opened` to true? This affects 12 of 87
  records' recovery sources and Evidence Confidence v2's "opened" component.

**Lead recommendation:**
- (a) yes;
- (b) the facility pilot only;
- (c) yes, but only through the review pipeline, never by a study writing directly. The three
  Canadian re-openings are held for this ruling.

**Corrections now in review:** four recovery corrections (Mississippi's later partial date, the
Arkansas PHMSA case closure as a regulatory fact, Helene's FINAL report, the Ontario derecho's
evidence date).

### OQ-24-30 — transmission: grid-company outage disclosures (study §47/§90)

No candidate source meets the five tests, so the event-burden proxy stays. A sentence recording the
rejected alternative, regulator reliability indices, is added to METHODOLOGY.

The one source that measures the right quantity is energy not supplied, in grid companies' monthly
emergency-outage disclosures (Decree 24, §19(г)). It is published by grid zone, and it is not
verified to still be published for 2022–present.

**Lead recommendation:** do not pursue. Month-by-zone outage tables with causes can act as a
damage and restoration assessment of attacked networks, which the scope boundary forbids. This is
recorded so the question is not reopened without a new safety argument.

### OQ-24-31 — theatre effects: may a nameplate figure be an effect's number? (`24-29`)

The effect card prints `value_numeric` beside the effect's label, as the effect's own figure.

**Current data.** Two older rows put a facility's capacity there:
- Syzran on 18 April: 170,000 bbl/d;
- Orsk: 115,200 bbl/d.
Both carry "production halt", so the card reads "Production halt · 170,000 bbl_d". That is true
for a full halt, but it is a nameplate figure, not a measured loss.

**What the 24-29 pass did.** It keeps capacity and prior-year throughput figures in the text only;
`value_numeric` holds figures that state the effect itself.

**Options:**
1. Apply the same rule to the two older rows (a curated display change; no score moves).
2. Keep both conventions, and have the card label a nameplate figure as such (needs a field
   saying which kind of number it is).

**Lead recommendation:** 1.

**Two more mislabels** (from the recovery red team, RE-02):
- Salavat's "Throughput reduction 2.7 pct" is the plant's share of national throughput.
- Ryazan's 13.1 Mt is prior-year throughput.
Both rows would follow the same rule.

### OQ-24-32 — a theatre strike and its recovery that their only citation does not support (PV-01, blocker)

**The record.** The curated incident `tuapse-refinery-tuapse-oil-terminal:2025-01-28` ("confirmed") and its
`fully_reconstituted` recovery (observed 2025-05-06, 98 days) cite one article.
- **The article:** a Kyiv Independent piece dated 7 May 2024, about the 25 January 2024 strike and its
  repair. It gives no 2025 date.
- **The curated notes:** they repeat its facts with 2025 put in.
- **The strike table:** it already carries the 2024 strike as `tuapse-...:2024-01-24`, with no recovery.

Two independent checks confirmed this. Production has served it since `417851f`, so the release does
not make it worse.

**What correcting it moves** (a replay; nothing applied):
- **Index:** today's figure is unchanged (4.91). The history falls by up to 1.58 points at 2025-02-01
  (3.96 → 2.38), across 6 steps.
- **Recovery figures:**
  - the refining class median goes from 47 to 22 days;
  - full reconstitutions observed go from 2 to 1.

**Options:**
1. Withdraw both rows.
2. Withdraw both rows, and attach the recovery evidence to the 2024-01-24 strike-table event. That is
   historical and past the embargo, and it would move 2024's history; this was not replayed.
3. Look for a public source for a January 2025 strike first.

**Lead recommendation:** 2. The citation describes the 2024 event; nothing in the record supports a
2025 one.

**Lead-safe, in the 24-30 fix wave:** `scripts/source_claim_audit.py` now reads `recovery.csv` and reports
a recovery row whose cited source does not state its date. It reports; it does not refuse the build.

### OQ-24-33 — two refinery restarts their sources do not state, and the rule they break (PV-02, RE-04)

**What the sources say:**
- **Kuibyshev 2026-06-09:** recorded restarted 21 Aug 2026 (72 days). Both cited pages are dated 10 June
  and report only the halt.
- **Saratov 2026-05-30:** recorded restarted "second half of June" (22 days). Its page is dated 24 Aug
  2026 and names no refinery.

**The rule they break.** Both rows are filed `substantially_restored`, so they shorten the scoring
horizon. Yet `pipeline/recovery.py`, `methodology/scoring.json`, METHODOLOGY and Help all say "operations
resumed" is a partial restart, which never speeds the decay. Kuibyshev's own text says "not proven
full-capacity reconstitution".

**What correcting it moves** (a replay: both rows removed, which scores the same as reclassifying them to
display-only partial restarts):
- **Index:** today 4.91 → 4.95. The history moves by up to +0.5 at 2026-06-27, across 27 steps.
- **Recovery figures:** the refining class median becomes null (below the n ≥ 3 floor), and the pooled
  median goes from 22 to 7 days.

**Options:**
- (a) Reclassify both as `partial_restart`, keeping the dates display-only.
- (b) Re-source both, then reclassify. A historical search is allowed: both are past the 60-day embargo.
- (c) Keep them, and change the documented rule to define when "resumed after repairs" counts as
  substantial.

**Lead recommendation:** (b). The rule is written in four places and these two rows break it.

### OQ-24-34 — the two "fully reconstituted" theatre episodes (RE-03)

- **Ust-Luga 2025-08-24** is filed `fully_reconstituted` with kind `unit_rebuilt`. Its text establishes only
  that throughput returned to the pre-strike level. That is the pattern Kursk was curated one level
  lower for.
- **Tuapse 2025-01-28** is the record in OQ-24-32.

**What demoting both moves** (a replay, to `substantially_restored`): the index is unchanged; full
reconstitutions go from 2 to 0, and substantially restored episodes from 8 to 10.

**Lead recommendation:** demote Ust-Luga. Tuapse follows OQ-24-32.

### OQ-24-35 — display choices made in the second red-team fix wave (`24-31` and the merges before it)

Each change below is implemented and tested, and the owner can reverse any of them. None moves an
index.

1. **The phone theatre header is taller.**
   - **What it now shows:** the What's New chip's qualifier (AN-01: these changes do not enter the
     index, and the movement is not separated from time decay), and the share of today's headline
     resting on events after the coverage benchmark (AN-03).
   - **Cost:** at 390 × 844 the header is 312 px. The old cap was 31% of the screen, 262 px. The phone
     tests now allow that 31% plus the measured height of those two lines.
   - **The alternative:** drop something else from the phone header (the peak row, the scale line or
     the sector toggle).
2. **Briefing mode on a phone** hides the ribbon's "Sector scores & recovery" toggle, so the footer's
   caveats clear the legend (`5e5fc93`). **Added 2 December 2026:** after this packet was written,
   `656bd77` also hides, in Briefing on a phone only, the header's one-line gloss (the frame's
   caveat restates it), the weekly peak row and the map's zoom buttons (pinch zoom remains). The
   ratios, the change chip and its qualifier stay.
   - **What this partly reverses:** UX-07 kept the peak's "(reconstructed)" qualifier and date on
     phones. In Briefing on a phone the whole peak row, qualifier and date included, is now hidden;
     outside Briefing it is shown as UX-07 left it.
   - **The alternative:** keep the peak row in Briefing and give the space back elsewhere (as in
     item 1's alternative).
3. **The briefing's live frame hides its coverage line at 640 px and below**, where the ribbon above
   shows the same ratios. The exported image and print always carry it.
4. **The live map's attribution strip still reads "Events: Wikipedia (CC BY-SA 4.0)".** The briefing
   footer now names the curated records too (AN-10). The longer strip failed the 200%-zoom legend test;
   changing it needs the legend offset reworked.
5. **Briefing labels in a comparison** use the live legend's short words ("Disruption exposure · Date
   A"), not the full index name.

### OQ-24-36 — the stricter place gates: what they now refuse and what they no longer read alone (ML-01..07)

The abstraction and campaign gates now read the following forms, each refused where a record may not
name a place:
- native-script names (Cyrillic by stem, Arabic with attached prefixes, Chinese and Japanese within a
  run of text);
- Crimea and Sevastopol on a Ukrainian record;
- Belarusian spellings;
- Russian and Ukrainian method, status and duration words.

No published record is refused: the impact dry run stays at 235 imported and 99 refused. Calls the
owner may revisit:
- **Over-refusal (the safe direction):**
  - "Дніпро / Днепр" also names the river;
  - Saudi "Hail", English "Northern Borders" and Latin "Medina" are unit names, so a sentence using
    those words on a Saudi campaign record is refused;
  - Russian stems can catch surnames and streets.
- **Under-reading (the unsafe direction):** to stop "eastern Europe" or "kindergarten" (رياض الأطفال)
  being read as a Saudi region, a compass word or common noun that is also a unit name is no longer
  read on its own. Some examples:
  - "الشرقية" alone, without "منطقة";
  - Qatar's "الشمال";
  - Kuwait's and Bahrain's "العاصمة" without "محافظة".

  A campaign record that names such a region only in that bare short form passes the region check.
  The full forms, and "in/at + compass adjective", are still refused.
- **Lead recommendation:** keep as built. Every gate is stricter than before this iteration, and each
  short form above is a common word in ordinary Arabic.

### OQ-24-37 — the third impact record withdrawn by the class-aware reconcile (post-release hotfix)

The hotfix (review §34) widened the reconcile's class match and ran it over the whole served corpus.
Besides the two Iran records the red team found, it matched a third Iran impact record, served since
20 November, against a record held in a country queue. The implementer who found it read its
sources and judged it a different event, and proposed a `reconcile_distinct` ruling with a reason
(kept, gitignored, with the lead's queues). The lead did not write the ruling and the record was
withdrawn: under the no-widening rule a doubtful match is resolved by not publishing.
- **Options:** (a) keep it withdrawn; (b) the owner reads both records and, if they are different
  events, the lead writes the ruling and the next import restores it.
- **Lead recommendation:** (a) until someone other than the implementer reads the pair. Restoring a
  record is cheap; un-publishing one is not.

### OQ-24-38 — Briefing layout choices made in the hotfix

To keep every caveat readable on CI's wider font, Briefing now:
- hides the header's one-line gloss and the weekly-peak row at every width (phones already did);
- hides the sector toggle from 641 to 1499 px;
- scrolls the page where the map is shorter than the frame needs (for example 800x600, 1280x593,
  and stale builds at 1366x657), instead of covering a caveat or hiding the legend;
- puts the map attribution beside or above the Briefing buttons, which covered it before.

The alternative to scrolling is hiding the frame's on-screen coverage line on short screens, as a
phone already does; the exported PNG is unaffected either way.
- **Lead recommendation:** keep as built. The coverage line is the dashboard's own statement of what
  it does not know, and scrolling keeps it.

## C. Standing owner-only items (unchanged this iteration; triage priority)

High:
- PR-S: Saudi harmonisation, Option B or C (= D-11, D-33).
- M13 and D-I22-4: an outside human labeller as the bar for leaving `2.0-draft`.

Medium:
- M15: social tier of unverified official accounts.
- P1: error-reporting route.
- P2: Hormuz share figures.
- I22-USTERR: US territories.
- D-37: see OQ-24-5.
- D-17, D-18, D-27: clause limbs, to decide together with M7.
- I21-1: per-record review dates in campaign systems.
- ADJ-1: can query-set lanes ever read "complete".

Low:
- M3, M14, P4, P5.
- RRA (= D-13), D-34.
- D-28, D-29, D-30, D-39.
- ADJ-3, ADJ-4.

## D. Researchable before a decision (21)

- High: M1a, M1b, M2-T, M4, M6, M7, M10, PR-3.
- Medium: M2, M5, M9, M11, M12, P6, D-07, D-12, D-23, D-38.
- Low: P3, D-41, ADJ-2.

Iteration 24 has advanced M1a and M1b (studies above). The remaining items are queued for
research, not decided.
