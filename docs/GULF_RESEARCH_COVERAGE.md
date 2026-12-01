# Research coverage of the Gulf systems

**SOURCE FRESHNESS IS NOT RESEARCH COMPLETENESS, AND A RUN PROCEDURE IS NOT COMPLETE KNOWLEDGE.** This
page answers one question for each of the eight Gulf systems: how was its record of events searched
for? It carries process facts only. It ranks nothing, and a row with more lanes or more searches is
not a better-known country.

*Lane states as the curated research logs stand after the iteration-21 continuation pass (11 and 12
November 2026), with the corrections of iteration 24 below. Each country page shows the live state
lane by lane under Research coverage; if a later pass is logged, the country page is right and this
page is stale until it is updated (a test compares the two tables below with the logs).*

## The passes

- **Iteration 19 (2026-11-11), first systematic pass.** Seven systems were researched for the first
  time and Saudi Arabia was searched again on its own plan. Lanes, their languages and their queries
  were declared and committed before any search (`e825386`). Each research agent had a fixed share of
  a limit of 200 web searches per turn, shared by the whole session and not worked around. Most lanes
  were stopped by that limit, and said so.
- **Iteration 20 (2026-11-11), continuation.** The same lanes, worked further in the order of a
  continuation plan committed before any search (`c03bff6`,
  [GULF_CONTINUATION_PLAN_20](countries/GULF_CONTINUATION_PLAN_20.md)). Iraq and Oman were last worked
  in this pass.
- **Iteration 21 (2026-11-12), second continuation.** Only the lanes the search limit had stopped,
  and the Saudi archive lane SA4, were worked; every other lane of the six systems worked was carried
  forward and is marked so in the log. After it no Gulf lane is stopped by the search limit.

All seven systems onboarded in iteration 19 are marked **research preview**. Few records means few
found so far.

## Lanes

States are the reader terms of the Research coverage tab (`lane_summary_state`; terms in
`web/src/global/laneCoverage.ts`).

| System | Planned searches run (not exhaustive) | Partly searched | Source unavailable | Last systematic pass | Detail |
|---|---|---|---|---|---|
| Bahrain | BH3 | BH2 | BH1 | 2026-11-12 | [BH_SYSTEMATIC_SWEEP](countries/BH_SYSTEMATIC_SWEEP.md) |
| Iran | IR1, IR2, IR4, IR5, IR6 | none | IR3 | 2026-11-12 | [IR_SYSTEMATIC_SWEEP](countries/IR_SYSTEMATIC_SWEEP.md) |
| Iraq | IQ2, IQ4, IQ5 | none | IQ1, IQ3 | 2026-11-11 | [IQ_SYSTEMATIC_SWEEP](countries/IQ_SYSTEMATIC_SWEEP.md) |
| Kuwait | KW3, KW4 | KW1, KW2 | none | 2026-11-12 | [KW_SYSTEMATIC_SWEEP](countries/KW_SYSTEMATIC_SWEEP.md) |
| Oman | OM5 | OM1, OM2, OM3, OM4 | none | 2026-11-11 | [OM_SYSTEMATIC_SWEEP](countries/OM_SYSTEMATIC_SWEEP.md) |
| Qatar | QA2, QA3 | QA1 | none | 2026-11-12 | [QA_SYSTEMATIC_SWEEP](countries/QA_SYSTEMATIC_SWEEP.md) |
| Saudi Arabia | SA5 | SA3 | SA1, SA2, SA4 | 2026-11-12 | [SA_LANE_PASS_19](countries/SA_LANE_PASS_19.md) |
| United Arab Emirates | AE4 | AE2, AE3 | AE1 | 2026-11-12 | [AE_SYSTEMATIC_SWEEP](countries/AE_SYSTEMATIC_SWEEP.md) |

No Gulf lane reads "Every published item read", "Searched through the publisher's latest release",
"Stopped at this site's search limit" or "Not started".

"Planned searches run" means every declared query ran in every required language. It is never a
claim that every event was found: a declared query set has no complete list behind it. "Source
unavailable" means the lane's source refused automated access (HTTP 402 or 403, a login wall, a
script-only page) or did not respond; such a source was recorded as blocked and not approached
another way, and the lane reads unavailable however much else it did. Several lanes ran every
declared query and still read unavailable for that reason.

A declared query set's `covered_through` is set only where the pass recorded a date. Where it is
empty, the pass recorded none, so the date is unknown.

### Corrections made in iteration 24

Three lane labels contradicted the facts their own log entries record. They were corrected in every
Gulf pass that carried them; no lane was raised, and no review document was rewritten.

- **SA1** (Ministry of Energy statements as carried by SPA): source window `rolling_archive_gap`
  -> `inaccessible`. Its archive refused access (SPA, the ministry site) and the statements were read
  only as carried by other publishers; nothing in the log says the publisher keeps only a recent
  window. It now reads "Source unavailable", not "Partly searched".
- **SA2** (Aramco disclosures): source window `current_through_end_date` -> `inaccessible`. The
  Tadawul announcement list is one of the lane's two registry sources and refused access in every
  pass that tried it; iteration 18 labelled the same facts `inaccessible`, and iteration 19 changed
  the label without access being regained. The four annual reports for 2022-2025 were read, and its
  `covered_through` stays 2025-12-31. It now reads "Source unavailable", not "Partly searched".
- **OM3** (Oman LNG annual reports): source window `current_through_end_date` ->
  `publisher_not_yet_released`. The universe is the annual-report series, whose newest edition is
  2025, so the source cannot be current to a window ending in November 2026. The reader state is
  unchanged ("Partly searched").

The iteration-21 review (§17) lists BH1 among the lanes whose declared search is complete. The log
records BH1 as `partial` with an `inaccessible` source window, and has done so since iteration 19:
every declared query ran, but its source refused access. The log is the record; the review is left
as written.

## Languages

| System | Languages the plan requires | Lanes that did not run in every required language |
|---|---|---|
| Bahrain | ar, en | none |
| Iran | en, fa | none |
| Iraq | ar, en, ku | none |
| Kuwait | ar, en | none |
| Oman | ar, en | none |
| Qatar | ar, en | none |
| Saudi Arabia | ar, en | SA4 |
| United Arab Emirates | ar, en | none |

A lane searched in fewer languages than its plan requires is `partial`, whatever else it did.
Persian is required for Iran, Arabic for the Arab states, and Kurdish for the Kurdistan Region
lane of Iraq. SA4 (the OPEC report archive) needs English; the archive refused access and the lane
has not started. Required languages are declared per lane, in the plan documents and the logs; no
`system.json` declares them.

## What these passes could not do

- **Earlier years are thin.** The search tool gave little weight to year terms, so 2022 to 2024
  were reached mostly through publishers' own archives and listings, where those were readable.
- **Official archives were often unreadable.** Several ministries, regulators and national oil
  companies serve script-only pages, refuse automated access, or publish reports larger than the
  fetch tool reads. Those lanes say so; no workaround was attempted.
- **Two utilities forbid linking** in their terms of use (Bahrain's and Qatar's). They were not
  cited, which leaves both countries' electricity lanes resting on press copies of statements.
- **Attack records were researched for occurrence only.** Restart, repair and operating status
  were deliberately not collected for any system classified as under an active or uncertain
  campaign, which is all eight.

Citations were not link-checked in the iteration-19 pass. Gulf citations are now in the automated
link check with the other country systems (`scripts/check_source_links.py`), and the evidence
inspector shows the state of each citation's last check.

## Reading the published counts

Counts per system are on each country page, beside its reporting environment. They are not
comparable between systems: a country whose ministry publishes dated statements of power cuts
will show more records than one whose utility publishes nothing, whatever happened in each.
