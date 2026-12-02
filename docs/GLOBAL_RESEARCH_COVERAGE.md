# Research coverage of the country systems

**SOURCE FRESHNESS IS NOT RESEARCH COMPLETENESS.** This page answers one question for each system:
how was its record of events searched for? Whether its sources are current is a separate question,
answered on each country page. It carries process facts only and is dated.

*Lane states as the curated research logs stand after the iteration-18 pass of 2026-11-10 (China)
and its iteration-24 resumption of 2026-12-01 (Canada, India and the United States), the last
systematic passes of these four systems. The resumption ran only the declared queries of the
iteration-18 plans that the shared search limit had stopped, kept that pass's window, and carried
every other lane forward unchanged. The other passes logged in iterations 23 and 24 were targeted
re-readings and re-sourcings of published or held records, ran no search for new events and declare
no lanes. Each country page shows the live state lane by lane
under Research coverage; if a later systematic pass is logged, the country page is right and this
page is stale until it is updated (a test compares the table below with the logs).* Saudi Arabia,
the fifth of the original country systems, is researched with the Gulf systems since iteration 19:
its lanes are in [GULF_RESEARCH_COVERAGE.md](GULF_RESEARCH_COVERAGE.md).

## The coverage model

Since iteration 18 every lane states two things, kept apart: how far the analyst got (`execution`:
`not_started`, `partial`, `declared_search_complete`, `enumerated_complete`) and what the source
allows (`source_window`: `current_through_end_date`, `publisher_not_yet_released`, `inaccessible`,
`no_census_exists`, `rolling_archive_gap`, `unknown`). There is no percentage: a lane waiting on a
publisher and a lane that ran two of ninety queries must not add up to one number. A declared query
set is never a census. A lane stopped by this pass's own search allowance says so with `stopped_by`.
A reader is told one state computed from the two (`lane_summary_state`), in the terms of
`web/src/global/laneCoverage.ts`.

## The four country systems outside the Gulf

**The 2026-11-10 pass stopped early.** A shared limit of 200 web searches per turn was reached. It
was not worked around. Each lane states what did not run. On 2026-12-01 four of the stopped lanes were
resumed as declared (Canada CR1, India IN4 and IN6, US R1); Canada CG3 and US L1 were not, because
each waits on an owner ruling (D-37 for CG3; terminals not operating in the window for L1).

| System | Searched through the publisher's latest release | Planned searches run (not exhaustive) | Partly searched | Stopped at this site's search limit | Source unavailable | Detail |
|---|---|---|---|---|---|---|
| Canada | CG1, CG2 | CR1 | CH1, CL1, CU1 | CG3 | CP1 | [CA_LANE_PASS_18](countries/CA_LANE_PASS_18.md) |
| China | CN1 | CN3, CN5, CN6 | none | none | CN2, CN4 | [CN_LANE_PASS_18](countries/CN_LANE_PASS_18.md) |
| India | none | IN6 | IN4, IN5 | none | IN1, IN2, IN3, IN7 | [IN_LANE_PASS_18](countries/IN_LANE_PASS_18.md) |
| United States | G1, H2 | C1, R1 | H1 | L1 | G2, P1, U1 | [US_LANE_PASS_18](countries/US_LANE_PASS_18.md) |

No lane of these four reads "Every published item read" or "Not started". None of the states is
complete knowledge: "Searched through the publisher's latest release" waits on the publisher's next
release, and "Planned searches run" has no complete list behind it. The per-lane tables and
limitations are in each country's lane-pass document, and on the country page under Research
coverage.

Two lanes ran short of their declared queries in the iteration-18 pass with no stop recorded:
Canada CU1 and CL1. Their iteration-18 entries name the queries that did not run but not why, and a
dated iteration-24 sentence in each limitation says so; neither is marked as stopped by the search
limit, because nothing in that pass's log shows that it was. (In iteration 17 both were short
because of that pass's personal search caps, as the record of that pass below says; the
iteration-18 shortfall is a separate one.)

US H1's lane entry is the iteration-18 one, carried forward by the resumption. The iteration-24 re-sourcing opened DOE situation
reports for records already held; it is logged as a targeted pass, not as H1 lane work, and the
lane's state changes only with a new systematic pass.

## The theatre

The theatre's corpus is not under the country-system research model. It is enumerated from the
Wikipedia strike table, pinned per build, plus a curated set of incidents, and its coverage is
stated as a ratio in the ribbon (enumerated oil strikes against reported). That ratio is a
different measure from 7B and is not comparable with it. Iteration 17 gathered no new tactical
detail for the theatre; it reviewed only what was already published.

## How the search was done in iteration 17 (a record of that pass)

- **Search budget.** Each research agent had a fixed personal search cap (15 to 30 searches)
  and wrote its lane log after every source family, so a cap hit lost nothing already done. The
  caps, not the sources, are why US L1, Canada CU1 and CL1, China CN4 to CN6 and India IN5 and
  IN6 are short.
- **Refused access is never worked around.** Grid-India and the RLDCs, Tadawul, OPEC's MOMR
  archive, BSEE, PHMSA's incident files, TSB, ferc.gov and several news sites refused automated access. Each is recorded
  as a reason, not bypassed.
- **Review.** Every lane-accepted record went through the blind three-role review
  ([REVIEW_GOVERNANCE.md](REVIEW_GOVERNANCE.md) §7) before import: 13 records, 10 published and
  3 held. The reviewers were separate model sessions: independent in context and
  evidence-reading, not in model.

## Order of work

Read from the lane states above; it ranks lanes by what blocks them, never by country or by how many
records a lane might yield.

1. **Lanes stopped by this site's own search limit**, which can be resumed as declared: Canada CG3
   and US L1 (Canada CR1, India IN4 and IN6 and US R1 were resumed on 2026-12-01; CG3 waits on D-37
   and L1 on the ruling under 2). Three more lanes were stopped by the same limit but
   read "Source unavailable" in the table, because a source of theirs also refused access or could
   not be read, and that decides what a reader is told: China CN2 (3 of 18 declared queries ran;
   State Grid's site did not respond, NEA's listing is script-only), India IN2 (0 of 5; every PIB
   endpoint returned HTTP 403) and India IN3 (0 of 10; the Ministry of Petroleum and Natural Gas
   releases on PIB returned HTTP 403). Their unrun queries can be resumed the same way, but each lane stays unavailable until
   its refusing source is read, so each is listed again below: CN2 under 2, IN2 and IN3 under 4.
   Then the two lanes short of declared queries with no recorded stop, Canada CU1 and CL1 (CL1's
   plan names a terminal under its former name, Canaport, now Saint John LNG).
2. **Owner rulings that decide whether a lane can ever be run in full:** China CN2 requires English
   but declares no English query; US L1 counts queries for terminals not operating in the window,
   which can never run; India IN1 (whether RPC minutes are an acceptable proxy for the refused
   Grid-India universe).
3. **Lanes waiting on a publisher**, re-run when the next release appears: Canada CG1, CG2 and CH1,
   China CN1, US G1 and H2.
4. **Sources that refuse an automated reader** and need a person in a browser, a legitimately
   published mirror, or a re-declared universe: India IN2 (PIB), IN3 (the petroleum ministry's PIB
   releases) and IN7 (the five credited outlets), China CN2 (State Grid's site, which did not
   respond, and NEA's script-only general news listing),
   Grid-India and the RLDCs, TSB, ferc.gov, BSEE and PHMSA's incident files. None is worked around.

## Open items for the owner

Two findings of the iteration-24 coverage matrix are not lane states and are not settled on this
page. Each needs an owner decision; nothing here changes because of them.

- **US queue records that carried the encyclopedia-only hold note** (matrix item 12). The matrix
  found them in the local research queue: eight held in iteration 23 and five held earlier.
  The eight were re-sourced and published again in `24-02` (`931904f`), and three of the five in
  `24-11` (`deb84fa`); the matrix lists two of the five as Puerto Rico, outside the geography.
  Whether those two are closed for good, and whether the queue's old hold notes are cleared, is a
  queue decision for the owner and the lead. The queue is local and never served, so this page
  carries no count of its own and no test checks it.
- **The global impact layer's research log does not use the lane vocabulary** (matrix item 14).
  `data/curated/global_impacts/research_log.json` states its status, source families, regions
  worked and limitations as prose: no lanes, no execution, no source window, no languages, no
  `covered_through`. Its coverage therefore cannot be stated in the reader terms of the table
  above, and no test can compare it with a page. Adopting the lane model for it changes that log's
  shape and what the dashboard says about the layer's coverage, so it waits for the owner. Until
  then the impact layer's coverage is described only in prose (`docs/GLOBAL_IMPACT_METHODOLOGY.md`).
