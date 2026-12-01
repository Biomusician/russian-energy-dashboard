# Research coverage of the Gulf systems

**SOURCE FRESHNESS IS NOT RESEARCH COMPLETENESS, AND A RUN PROCEDURE IS NOT COMPLETE KNOWLEDGE.** This
page answers one question for each of the eight Gulf systems: how was its record of events searched
for? It carries process facts only. It ranks nothing, and a row with more lanes or more searches is
not a better-known country.

*Lane states as the curated research logs stand after the iteration-21 continuation pass (11 and 12
November 2026), with the iteration-24 correction notes described below. Each country page shows the live state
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
| Saudi Arabia | SA5 | SA1, SA2, SA3 | SA4 | 2026-11-12 | [SA_LANE_PASS_19](countries/SA_LANE_PASS_19.md) |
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

### Corrections noted in iteration 24 (2026-12-01)

The iteration-24 coverage matrix questioned the source window of six Gulf lanes: SA1, SA2, OM1,
OM2, OM3 and OM4. All six were tested against one evidence standard, stated here so that it is
applied the same way to every lane:

> A lane's current source window is corrected exactly when the lane's own log entries, its pass
> plan, or the source audit written for that pass record that one of the lane's declared registry
> sources refused automated access or could not be read (an HTTP refusal, a script-only page, a
> terms gate, a certificate failure, a page that returned no text) during the passes the lane's
> newest entry states. The record has to tie the failure to a named registry source: the fixed
> sentence "At least one source in this lane refused automated access", or a count of refused
> endpoints that names none, does not meet the standard on its own. A refusal recorded only in an
> earlier series of passes does not meet it either.

"The passes the lane's newest entry states" are, for Oman, iterations 19 and 20 (both 2026-11-11;
the iteration-20 entry states each lane after both), with the plan's Part A in
[OM_SYSTEMATIC_SWEEP](countries/OM_SYSTEMATIC_SWEEP.md) and
[OM_SOURCE_AUDIT](countries/OM_SOURCE_AUDIT.md), both written on 2026-11-11 for iteration 19; for
Saudi Arabia, iterations 19 to 21 (2026-11-11 to 2026-11-12) under the plan
[SA_LANE_PASS_19](countries/SA_LANE_PASS_19.md). The Saudi source audit (2026-10-30) and the
iteration-17 and -18 entries belong to earlier passes and are not used.

A correction changes no label. A pass keeps what it was logged with (`pipeline/build_systems.py`,
beside `RESEARCH_LANE_KEYS_V2`), so the per-pass documents and the iteration-20 review still match
the logs. The correction is a fixed, dated sentence added to the lane's limitation in the newest
systematic pass, which is the pass the country page reads lanes from. A Gulf lane carries fixed
sentences only, a correction included (`scripts/write_gulf_pass.py`, `NOTE_CORRECTED_WINDOW`).
Because the label is unchanged, the table above still shows the corrected lanes as "Partly
searched": the computed state follows the logged label, and the correction sentence beside it says
the lane should read "Source unavailable". A later systematic pass that works these lanes labels
them on its own facts. No state is raised by a correction.

Every one of the six meets the standard, and each carries the sentence:

- **SA1** (Ministry of Energy statements as carried by SPA), logged `rolling_archive_gap` in the
  iteration-20 and -21 passes. Plan: Part A of SA_LANE_PASS_19 names the lane's two endpoints,
  spa.gov.sa and moenergy.gov.sa, as refused on 2026-11-10 and tried once more; Part B records that
  "Four official sources refused access again", and Part A names exactly four as refused before the
  pass (these two, saudiexchange.sa for SA2 and opec.org for SA4). Entries: all three carry the
  refused-source sentence and the iteration-21 entry the script-built-listing sentence. Nothing
  records access regained, and nothing in the log says the publisher keeps only a recent window.
- **SA2** (Aramco disclosures), logged `current_through_end_date` in the iteration-19, -20 and -21
  passes. Its entries in this series carry only the fixed refused-source sentence and do not name
  the source; Tadawul is named only in the iteration-17 and -18 entries, an earlier series, so the
  entries are not the basis. Plan: Part A of SA_LANE_PASS_19 names saudiexchange.sa, the Tadawul
  announcement list and one of the lane's two registry sources, as refused on 2026-11-10 and tried
  once more, and Part B records the four refusing again (as for SA1). Nothing in passes 20 or 21
  records access regained. The four annual reports for 2022-2025 were read (`covered_through`
  2025-12-31).
- **OM1** (Ministry of Energy and Minerals statements through the Oman News Agency, and the NCSI
  monthly bulletin), logged `current_through_end_date` in the iteration-19 and -20 passes. Its
  entries record no refused source. Plan: Part A records mem.gov.om returning a script-only shell
  and omannews.gov.om a certificate error on 2026-11-11, the two endpoints of the registry source
  "Ministry of Energy and Minerals statements (Oman News Agency)". Audit: §2.3 and §2.14 mark both
  SOURCE_BLOCKED. The continuation plan counts 2 endpoints refused or unreadable for the lane in
  iteration 19, and the iteration-20 entry records neither as read. The bulletin was readable; its
  gap is reading (5 of 58 items), which `partial` already says.
- **OM2** (OQ group and PDO reports and releases, Muscat Stock Exchange disclosures), logged
  `current_through_end_date` in the iteration-19 and -20 passes. The iteration-20 entry carries the
  fixed refused-source sentence, which names no source. Plan: Part A records the exchange's
  disclosure listing (msx.om) as script-loaded and OQ Gas Networks (oqgn.om) behind a terms gate,
  both under the registry source "Muscat Stock Exchange company disclosures". Audit: §2.8 found the
  disclosure listing empty to a fetch and §2.6 marks oqgn.om SOURCE_BLOCKED. The continuation plan
  counts 12 endpoints refused or unreadable for the lane in iteration 19. OQ's own report list was
  readable (`covered_through` 2025-12-31); the standard turns on any declared registry source, and
  the exchange's is one.
- **OM3** (Oman LNG annual reports), logged `current_through_end_date` in the iteration-19 and -20
  passes. The lane's only registry source is the annual-report series. Plan: Part A records that its
  2025 edition is a web page that returned no body text on 2026-11-11. Audit: §0 and §2.10 record
  the same. The iteration-20 entry carries the refused-source sentence, and the continuation plan
  counts 3 endpoints refused or unreadable in iteration 19. The 2024 edition is as far as the
  reading got (`covered_through` 2024-12-31). That was a reading failure, not the publisher's
  timing: `inaccessible`, not `publisher_not_yet_released`.
- **OM4** (Nama Power and Water Procurement reports, the regulator's findings), logged
  `current_through_end_date` in the iteration-19 and -20 passes. Its entries record no refused
  source (the notes are the search allowance, a document too large for the fetch tool, and the
  default note). Plan: Part A records apsr.om returning a script-only shell on 2026-11-11, and the
  Authority for Public Services Regulation is one of the lane's two registry sources. Audit: §0 and
  §2.13 mark apsr.om SOURCE_BLOCKED. The continuation plan counts 7 endpoints refused or unreadable
  for the lane in iteration 19. The procurement company's reports were read through 2025
  (`covered_through` 2025-12-31).

An earlier version of this section (commit `179f317`) corrected SA1, SA2 and OM3 only and left OM1,
OM2 and OM4 as logged because their entries named no refusing source. It said SA2's entries name
Tadawul; its iteration-19 to -21 entries do not, so SA2 had in fact been corrected on its plan
while the Oman lanes were held to their entries alone. The standard above replaces that uneven
test. Gulf lanes outside these six were not re-examined against it in iteration 24.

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
