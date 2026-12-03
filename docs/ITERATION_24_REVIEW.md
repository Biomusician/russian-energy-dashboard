# Iteration 24 review: data fidelity, evidence depth, research completeness, product maturity

Iteration 24 adds no country, no system and no score. It goes back over what is already published:
it re-sources held and weakly sourced records, checks every citation's link for the first time in
the theatre, corrects translations, origin groupings and source roles through the review queue,
records the effects the theatre's own citations state, and turns ten studies (two in wave 1, eight
in `24-25`; the table under §16) and eleven red teams on the methodology and its implementation. Every change that would move a scored input is an
owner packet, not code. Every iteration-24 change left the index arrays byte-identical; the
headline's movement across the iteration is time decay (§22).

Every reviewer named here is a Claude agent. A Claude agent is not an outside human reviewer, and
nothing in this iteration stands in for one. Figures below are dated; live figures are in
[CURRENT_STATE.md](CURRENT_STATE.md) and `global/help_facts.json`. The campaign ledger, with every
step and its evidence, is [ITERATION_24_WORKING_STATE.md](ITERATION_24_WORKING_STATE.md); every owner
question is in [ITERATION_24_OWNER_PACKETS.md](ITERATION_24_OWNER_PACKETS.md).

**Released.** Iteration 24 was pushed to `main` as `08c65e3` (a fast-forward from `1136acb`) and
deployed to production at 00:48 UTC on 3 December 2026, the evening of 2 December local time. This
review was written before the release (2 December) and completed after it: §26 and §29 to §34 hold
the release figures, the production checks and the release table, and §36 and §37 carry the
release's own findings. The in-progress marker is removed and the iteration pointers in README.md,
CLAUDE.md and HANDOFF.md read 24. **CI on the release commit failed** (§33): two browser checks of
the Briefing layout fail on CI's Linux font. The production red team found a served no-widening
breach dating from 20 November (§34, RT24-P2). Neither is fixed in this release; both lead §37.

## The multi-day doctrine (directive §149, quoted)

> Data quality may improve when record counts fall. An unsupported figure removed is an improvement. A
> record that remains held after good research is not a failure. A source is not independent merely
> because it has a different URL. A wire republished ten times is one origin. An official social account
> needs identity evidence. A source role is data and can be wrong. Translation can change evidence
> strength. A number needs a unit, scope and comparator. Total capacity is not capacity lost. Total
> customers are not customers affected. Restored customers are not the original outage count. Service
> restoration is not physical reconstitution. No restoration report is not proof of continued outage.
> Current conflict research must not become current facility status. Held status is a valid data state.
> Blocked source is not dead source. Unknown is not zero. Not researched is not absent. Null is not zero.
> No event record is not no event. Impact counts are not rates. Country record counts do not rank
> countries. Evidence confidence is not severity. Evidence confidence is not probability. Attribution
> confidence is a different question. Research coverage is a different question. Source health is a
> different question. ECI 2.0-draft remains draft without a real outside human calibration. Do not use
> another Claude agent as the human.

## 0. Baseline

| | |
|---|---|
| Iteration 23 release | `2ace8f4`, then `f2f6740` (21 November 2026); daily refreshes since |
| `origin/main` at start | `1136acb`, daily refresh of 30 November (ESDI 4.99, 184 events, as of that date) |
| Production at start | `1136acb`, verified 30 November with `scripts/verify_production.py --live`: 72/72 data files and 31/31 index and asset files identical, 5/5 private paths 404 |
| Branch | `iteration-24`, from `run/01-durable-checks` (`dd970cf`), which is `1136acb` plus run 1 (the gate, `verify_production.py`, `safety_scan.py` and the Commands table, all in the repo). Run 1 was not on `main` at the start; this branch carried it, and the release's fast-forward to `08c65e3` put it there (§31) |
| Tests at start | Full gate PASS on `dd970cf` (30 November): pytest 2,133 passed, 2 skipped; typecheck; vitest 726; build; Playwright 564/564 |
| Mutation campaign at start | 1,030 mutants (1,018 at the iteration-23 release, all caught, plus 12 for run 1) |
| Data | `scripts/data_quality_audit.py` baseline of 30 November (ledger, "Baseline"); §2 compares it with the end of the iteration |

Production's daily refresh of 1 December failed (it crossed midnight UTC and found its own as-of
date in the past). Nothing was committed and production kept the 30 November data. The fix ships
with this release (`24-23`, `b3c9d89`, §22).

## 1. Campaign plan

The owner's brief set the theme (data fidelity, evidence depth, research completeness, product
maturity) and the rules: no new country, no new score, no scoring or inclusion change without an
owner decision. The lead ran it as waves, each recorded in the ledger with its commit:

| Wave | Work | Steps |
|---|---|---|
| 1 | Held-record re-sourcing (US, CA, CN and two relays); recovery-horizon and refinery-basis studies; research coverage matrix | `24-02`, `24-05a`, `24-06a` |
| 1b | Audits (absence, dates, cross-layer, duplicates, source roles, origins, translation); owner-decision triage of the 74-item register; UX red team on production; UX and performance baseline | `24-07`, `24-08`, `24-10` .. `24-17` |
| Tooling | Data-quality audit, source-claim audit, theatre link checks, weekly link-health workflow and guard | `24-01`, `24-03a`, `8c6e7d1`, `24-03b` |
| Research A | Seven low-search lanes (CERT archives, OE-417 and 8-K cyber, water and health archives, three US encyclopedia-era holds, Oman documents, Canada CG3) | `24-09`, `24-11` |
| UX | Production red team findings UX-01..16, three areas in worktrees, each reviewed blind with a fix round | `24-19a..d` |
| Re-sourcing 2 | Four country records off discovery aids; the resumed search-limit lanes | `24-20`, `24-22` |
| Red teams 1 | Data, UX, safety, methodology (22 verified findings) | `24-21a..e`, `24-24` |
| Studies | Eight analytical studies; owner packets OQ-24-23..30; correction candidates through review | `24-25` .. `24-28` |
| Effects | Theatre effect evidence pass (directive §32–36) | `24-29` |
| Red teams 2 | Provenance, recovery and effect, multilingual, analyst, test architecture (52 verified findings) | `24-30a`, `24-30b`, `24-31` and the `fix/24-rt2-*` merges |

Every record correction went through the review queue: three blind roles, a reconciler, a
confirmation round on the final text, and the import gate. No correction was written into curated
or processed files by hand.

## 2. Data-quality baseline and the before/after (§143)

`scripts/data_quality_audit.py` (new, `24-01`) reports each corpus and dimension separately: a work
queue, never a score, no total, no ranking. "Before" is the ledger's baseline of 30 November (local
copy `reports/baseline_2026-11-30.json`). "After" is the same script run on 2 December on the
release-candidate tree (`2f59696`, as of 2026-12-02). Country-system figures are summed over the
twelve systems for this table only; they are not compared between countries.

| Metric | Before (30 Nov) | After (2 Dec) | Why changed |
|---|---|---|---|
| Published records: theatre | 184 | 184 | No theatre record added or withdrawn; one citation replaced (`24-13`) |
| Published records: country systems | 165 | 177 | +8 US and +1 CA iteration-23 holds re-sourced and published (`24-02`); +3 US iteration-20 holds (`24-11`); −2 US held again because the quoted figure is not what the record says (`24-14`, OQ-24-17); +2 India (Assam storm; the north Delhi outage held since iteration 18) (`24-22`) |
| Published records: impact layer | 224 (213 disruptions, 11 incidents with no reported disruption of the service itself) | 235 (224, 11) | −1: the Nova Scotia Power ransomware incident, which the Canada queue had rejected, withdrawn as a no-widening breach (`24-07`); +12 from research wave A, 11 disruptions and 1 incident (`24-09`) |
| Held records awaiting re-sourcing or a ruling | 14 known: 8 US, 1 CA, 1 CN (iteration 23); 3 US (iteration 20); 1 IN (iteration 18) | 3: CN Wipha (D-36); US Milton and Keystone Kansas (OQ-24-17) | 13 of the 14 published again: 12 re-sourced, and the north Delhi outage after blind review; Wipha stays held. The two new US holds are a decrease in published records and an improvement: each published figure did not match its own quoted source. New candidates held on standing rulings, never published: 5 India IN6 events (OQ-24-21); 3 Canadian grid-operator records not put to review (D-37, OQ-24-5). Impact-layer lead holds: 4 and 4 |
| Citations: theatre / country / impact | 218 / 323 / 580 | 218 / 367 / 597 | Country: 13 records published again and 1 new, less the 2 held again; re-sourcing added first-party sources while `24-20` and `24-30b` removed encyclopedia citations. Impact: wave A's sources, less the withdrawn record's |
| Single-origin records: theatre (domain proxy) | 161 | 161 | Unchanged; the theatre has no reviewed origin field (OQ-24-24) |
| Single-origin records: country (wire or domain; can undercount) | 92 | 96 | US 74 → 77 and IN 0 → 1: records published again rest on one first-party report (one DOE situation report is one origin, and the honest count) |
| Single-origin records: impact (served origin count ≤ 1) | 90 | 101 | +13, −2. Ten wave-A records rest on one first-party filing (the Drinking Water Inspectorate, an OE-417 row, the Bermuda government); three corrections joined relays into one origin (Nagoya port in `24-12`; Qulliq Energy and Suisun City in `24-26`). Out: the Iranian gas record, found to have a second origin (`24-12`); the withdrawn Nova Scotia Power record. More single-origin records here is the method being applied, not evidence getting weaker |
| Dead links | Theatre never checked; country 3 (checked 12 Nov); impact 4 (checked 20 Nov) | Theatre 4 of 218 citations (3 of 152 addresses); country 2; impact 4 (all checked 1 Dec) | First theatre link check (`24-03a`, `24-07`, re-run in `24-13`). The country fall from 3 to 2 is not traced address by address: an address leaves the file when re-sourcing drops it or the prune removes an address nothing published cites (`24-14`) |
| Blocked links | Theatre never checked; country 8; impact 52 | Theatre 37 citations (28 addresses after `24-13`); country 8; impact 56 | A blocked address refused the checker (HTTP 403, 429 or a challenge); it is not dead. Impact: the same addresses re-checked on a later date |
| Links not yet checked | 0 in the two checked corpora | Country 52; impact 18 | Citations added by imports after the 1 December check (re-sourcing, review corrections, wave A). The weekly link-health workflow (§18) has not yet run on GitHub |
| Undated citations: country / impact | 52 / 3 | 49 / 3 | Country: re-sourced records cite dated first-party releases. The theatre records no per-citation date ("not recorded", never 0) |
| First-party citations (role tier `direct`: operator, government, official, regulator, CERT, law enforcement, court) | Country 139 of 323; impact 125 of 580 | Country 180 of 367; impact 140 of 597 | Re-sourcing to DOE, BSEE, state agencies, utilities, Hydro-Québec, ECCC and the offshore regulator; wave A's regulator and federal filings. The theatre records no per-citation role |
| Country citations recorded as opened: yes / no / not recorded | 235 / 5 / 83 | 283 / 4 / 80 | Review roles record what they open. Three Canadian re-openings from the completion pilot wait on OQ-24-29(c) |
| Records citing a discovery aid: country / theatre | 10 / 1 | 5 / 2 | Country: encyclopedia citations replaced by primary sources (`24-02`, `24-11`, `24-20`, `24-30b`). Theatre 1 → 2 is the SR-02 fix (`24-10`): the audit now reads the record-level type list, which no longer drops one record's encyclopaedia type |
| Theatre records citing a bare home page | 5 | 4 | Urengoy now cites the AP article (`24-13`). The four left come from the upstream strike table and are flagged into `parser_warnings` (PV-04); whether one counts as a host is OQ-24-24(c) |
| Quantified effects: theatre events with a source-stated effect | 14 | 36 | The effect evidence pass (`24-29`, §9). Events stating capacity removed: 0 and 0. Shown, never scored |
| Quantified effects: impact records quantified / described | 114 / 110 | 123 / 112 | Wave A's records; Vanuatu 2024 marked quantified because its source gives figures (`24-30a`); the per-record split of the rest is not traced |
| Observed recovery: theatre | 23 recovery rows on 10 incidents; served "full reconstitutions observed" 10 | 23 rows on 10 incidents; served 2 fully reconstituted and 8 substantially restored, apart | No row added. The served count had counted 8 substantially restored episodes as full (M-01, `24-21b`); a display correction, index byte-identical. Both fully reconstituted episodes are in question (OQ-24-32, OQ-24-34) |
| Observed recovery: country (evidence found / not yet researched / researched, none / withheld) | 113 / 33 / 13 / 6 | 124 / 34 / 13 / 6 | The re-published records carry dated restoration evidence; none states completion. Four recovery corrections from the completion pilot changed no kind (`24-27`) |
| Research lanes (65 distinct lanes, latest state): partial / planned searches run / enumerated / not started | 37 / 20 / 5 / 3 | 34 / 23 / 5 / 3 | CA CR1, US R1 and IN IN6 moved to "planned searches run"; IN IN4 ran 5 of 5 queries and stays partial (`24-22`) |
| Lanes whose latest state is "stopped by the search limit" | 9 | 5 | The same four lanes resumed. The ledger's baseline figure of 51 counts lane entries across every pass; on that measure the count rises to 55 because the four resumption passes carry every other lane's entry forward. No lane got worse |
| Impact research log source families | 159 | 181 | Wave A and the correction rounds |
| Attribution corrections | — | 0 status changes on surviving records; 1 ASSESSED record withdrawn (records with an attribution 38 → 37) | The actor field's shape is OQ-24-27; nothing applied |
| Source-role corrections | — | Theatre: types no longer paired with addresses by position (46 of 59 curated rows affected, SR-02); Urengoy (SR-04). Country: 9 encyclopedia citations to `aggregator`; Hydro-Québec and AESO releases to `operator`; Alberta MSA to `regulator`; IndexBox to `aggregator` (`24-14`, `24-20`). Impact: origin groupings corrected on 7 records, 4 in `24-12` (one toward a second origin) and 3 in `24-26`, and one origin label (Romania) | Country role totals moved: official 14 → 8, operator 18 → 32, regulator 44 → 55, government 63 → 85, aggregator 0 → 5, dataset 3 → 0. Industry 28 → 26, both US: IndexBox on the Isaias record retyped `aggregator` (`24-20`), and Engineering News-Record left with Keystone Kansas, held again (`24-14`). Media 153 → 155: US unchanged net (+7 on the re-published records; −3 with the two records held again; −4 retyped, three encyclopedia citations to `aggregator` and the Keystone North Dakota operator estimate to `operator`), India +2 on its two new records. Wire 0 → 1: the north Delhi record's wire citation (`24-22`) |

Decreases, read carefully: the fall in held records is records re-sourced and reviewed, not holds
lifted; the two new holds remove figures their own quotes did not support; the fall in
discovery-aid dependence and undated citations is re-sourcing; the falls in reachable links (country
303 → 296, impact 475 → 467) are a mix of addresses removed with re-sourced or withdrawn citations
and states re-checked on a later date, not traced address by address. Not improved: the impact
layer's 54 non-English citations without an original title (§7), its 3 undated citations, and the
21 country records with a figure in prose and no structured figure.

## 3. Held-record re-sourcing

- `24-02` (`931904f`): the 8 US and 1 Canadian iteration-23 holds, re-sourced to DOE situation
  reports, BSEE, TEMA, county and utility releases, Nova Scotia Power and the NSUARB decision.
  Seven published figures changed where the primary source differs (Helene peaks now DOE's; the
  Francine shut-in split into oil and gas; an unsourced Washington figure removed; Fern Tennessee
  TEMA's count). China's Wipha record stays held (D-36).
- `24-11` (`deb84fa`): the three remaining US encyclopedia-era holds from iteration 20 (Maine,
  Louisiana, Mississippi), with one confirmation objection corrected and reconfirmed.
- `24-20` (`9327f12`): four published records moved off discovery aids (Quebec and Ontario
  derechos, the Quebec holiday storm, the Isaias Gulf shut-in record).
- `24-30b` (`6e4b494`): Keystone North Dakota quotes the operator's own estimate, not the
  encyclopedia; three more figures now quote the source's own words.
- The lead's call on D-35 (the Helene records published with DOE's peak inside the unchanged clause
  5) is recorded with how to reverse it (§35).

Process lesson: a record held at the confirmation round leaves its episode, and a later correction
round that accepts it does not put it back. Florida Helene's membership was re-added explicitly.

## 4. Provenance audit

- Wave-1b origin audit (AO-01..13) and the provenance red team (PV-01..08). Fixed through review:
  three impact origin groupings (`24-12`), Calgary feeder main narrowed to what the City's release
  says (PV-07, `24-30a`), Keystone North Dakota (PV-05) and three verbatim figures (PV-06,
  `24-30b`). Fixed in code: uncomparable fingerprints no longer fail open (PV-03), bare home pages
  and late sole citations reach `parser_warnings` (PV-04), the reviewer-opened count is capped at
  the published sources (PV-08), and `scripts/source_claim_audit.py` reports a recovery row whose
  cited source cannot state its date (PV-02; it reports, the build never reads it).
- Two findings move scored inputs and are owner packets: a curated theatre strike and its
  recovery that their only citation does not support (PV-01, OQ-24-32, served since `417851f`, so
  this release does not make it worse) and two refinery restarts their sources do not state (PV-02,
  OQ-24-33). Each is quantified by a pipeline replay in the packet; nothing is applied.
- The confidence-v1 study (§15) found that 53 of 64 "confirmed" theatre incidents show fewer than
  two publishers reporting the event at the time. That is not evidence any event did not occur.

## 5. Source-role audit

- SR-02 (`24-10`, `e315468`): curated theatre rows list source types and addresses as two lists,
  and 46 of 59 rows list more types than addresses; the loader paired them by position and typed
  Kyiv Independent, Moscow Times, RFE/RL and NV articles "government". A type is now attached to an
  address only when the counts match; the full list is served at record level. Per-address curation
  is OQ-24-7.
- SR-04 (`24-13`): the Urengoy record cited AP's home page; it now cites the AP article.
- SR-08/09 (`24-14`, `1a13c7b`): twelve published country records put to three blind roles.
  Encyclopedia citations typed media or dataset became `aggregator`, reported as its own family
  ("Encyclopedia or aggregator (a way to find sources, not one)"); operator releases became
  `operator`. The confirmation round found six quoted figures that were not verbatim; four were
  quoted exactly, and two records were held (OQ-24-17).
- OQ-24-11 was acted on by the lead, not left open: `24-14` applied its option 1 (encyclopedia
  citations retyped `aggregator`) and the lead's proposed `operator` retype of Hydro-Québec and
  AESO, and both are served (the role totals in §2). Both are lead calls the owner may reverse
  (§35). Still the owner's: option 2 instead (an `encyclopedia` role, which would replace the
  `aggregator` typing of the encyclopedia citations; either way a discovery aid, never an origin), IESO
  as a system operator, and system operators generally (OQ-24-19 item 2).

## 6. Link health

- The theatre's 152 cited addresses behind 218 citations were checked for the first time
  (`24-03a`, `24-07`): 120 reachable, 29 blocked, 3 dead on 1 December; 121 / 28 / 3 after the
  Urengoy replacement (`24-13`). States are kept in `data/curated/theatre_link_health.json` in the
  impact layer's vocabulary.
- Country and impact link files were refreshed on 1 December. A withdrawal now prunes its link
  states (`24-07`); `check_source_links.py --prune` drops addresses no published record cites, run
  by the import (`24-14`).
- A blocked address is not a dead one, and neither changes a record: link health is a separate
  question from evidence.
- The weekly link-health workflow (`.github/workflows/link-health.yml`, with
  `scripts/link_health_guard.py` keeping it out of the publication path) has not yet run on GitHub.
  Whether it should dispatch a rebuild is OQ-24-15.

## 7. Multilingual review

- Translation audit (TR-01..12): seven impact records said more than the original-language source;
  corrected through three blind roles (`24-12`). A minister's "may have to" is no longer "sometimes
  was"; a customer base is no longer an affected count; an outlet's figure is no longer put in an
  official's mouth.
- Multilingual red team (ML-01..11): the abstraction and campaign gates now read native-script
  place names (Cyrillic by stem, Arabic with attached prefixes, Chinese and Japanese inside unspaced
  text), Crimea and Sevastopol on a Ukrainian record, Belarusian spellings, and Russian, Ukrainian
  and Belarusian method, status and duration words (`9d2d944`, `682defb`, `ae27e2b`). The impact
  import's dry run stayed at 235 imported and 99 refused: no published record is refused by the
  stricter gates. What the gates now over-refuse and the short Arabic forms they no longer read
  alone are OQ-24-36.
- Two Ukrainian quotes carry a literal English gloss (`24-30a`); the impact card marks a source's
  own words with direction and language (ML-08, `db24f84`); theatre search folds Cyrillic and
  Kurdish spellings (ML-09, `7ecf700`); Latin look-alike letters inside Cyrillic OSM names become
  parser warnings (ML-10).
- Not improved: 54 non-English impact citations still have no original-language title.

## 8. Research coverage (§144)

The coverage matrix (wave 1) listed 87 lanes, a 78-item queue ranked by what blocks each lane, and
14 inconsistencies between documents and logs. The documentation and log errors were corrected as
dated notes and the coverage pages are now tested against the logs (`24-17`); two matrix findings
(items 12 and 14) are owner items in `docs/GLOBAL_RESEARCH_COVERAGE.md`. Searches the ledger
records: 14 in research wave A and 25 in the resumption (1 + 1 + 5 + 18, the four lanes in the
table below and their `lane_log.json` files; the `24-22` commit message and the ledger first said
29, an addition error now corrected in the ledger); the re-sourcing waves' own search counts
are not in the ledger; the effect pass and the completion pilot used no web search. The shared
allowance of 200 searches per turn was never routed around.

No country leaderboard: the table is by lane, in the order of work, and its counts are process facts.

| System / lane | Work performed | Coverage before | Coverage after | Sources enumerated | Blockers | Findings |
|---|---|---|---|---|---|---|
| US held records (iteration 20 and 23) | Re-sourcing, three blind roles, confirmation | 11 records held on encyclopedia figures | Published again; 2 others held (OQ-24-17) | DOE situation reports, BSEE, TEMA, MEMA, state, county and utility releases | Several US agencies refuse automated access (OQ-24-16) | Seven figures corrected to primary values (§3) |
| CA and CN holds and two relays | Re-sourcing, relay check | 1 CA, 1 CN held | CA published; CN held | Nova Scotia Power, NSUARB; first-party Chinese releases | D-36 for the CN record | No same-day first-party count at the floor for Wipha |
| Impact archives (wave A) | Lanes never read before | Not read | Read for the families listed; lane notes rewritten as process facts | 5 Asian and 7 Middle East / North African national CERTs; OE-417 cyber rows 2022–2025 with SEC 8-K Item 1.05; UK Drinking Water Inspectorate; US health and water regulators | Free-text family statuses in the impact log (coverage matrix item 14) | 13 candidates, 12 published, 1 rejected by the evidence role |
| CA CR1, US R1 | Declared queries resumed (1 search each) | Partial, stopped by the search limit | Planned searches run (not exhaustive) | As declared in iteration 18 | Whether the owner accepts the query sets (OQ-24-21 item 2) | No new record |
| IN IN4 | 5 of 5 declared queries run | Partial, stopped (0 of 5) | Partial (official items unread) | As declared | PIB refuses automated access | No new record |
| IN IN6 | 18 declared queries run | Partial, stopped | Planned searches run | As declared | Standing questions (OQ-24-21 item 3) | 2 published after review; 5 held |
| CA CG3 | Three grid-operator records filed | Stopped by the search limit | Unchanged; candidates not in review | AESO and IESO notices (a dated local copy kept; IESO's feed ages them out around February 2027) | D-37 (OQ-24-5) | Clause 5 question with evidence attached |
| Oman OM1 / OM2 | Document reading | Partial | Partly done; lane-note updates not yet published | Official documents | None recorded | No record published |
| CA CU1, CL1 | None (dated note only) | Short of declared queries, no stop recorded | Unchanged | — | — | Their limitations now say why the shortfall is not attributed to the search limit |
| Theatre effects | Existing citations only (§9) | 14 events with an effect | 36 | 198 citations of 166 incidents | 31 sources could not be read (recorded, not worked around) | 24 effects recorded |
| Country partial restorations | Fetch-only completion pilot (40 fetches) | Not searched | 20 sampled: 0 full restorations found, 1 later partial | Cited sources and follow-up pages | Finding the page, not reading it | OQ-24-29 |

Sources that refuse automated readers are recorded, not worked around (OQ-24-16). The impact
layer's research log still states family status in about 50 free-text phrasings rather than the
lane vocabulary; making it use lanes is an owner decision.

## 9. Effect evidence

- Theatre (`24-29`, `7c8de93`): every published incident at least 60 days old with no effect row
  (166 incidents, 198 citations), existing citations only. Only what a source dated 0–7 days after
  the strike states was recorded; never restart or repair timing, later or current status,
  remaining capacity, unit-level detail, or weapon or route detail. An actor's own claim is tagged
  `claim_only`. Every row was checked blind by an evidence role, who re-opened the source, and a
  safety role: two rejected, one dropped by the date-window check, several narrowed. Events with a
  reported effect went from 14 to 36 on 1 December. Effects are shown, never scored; the index was
  byte-identical.
- `value_numeric` now holds only an effect's own figure; nameplate and prior-year throughput stay
  in text. Two older rows and two more mislabels still use a nameplate or share as the effect's
  number (OQ-24-31).
- Impact layer: Vanuatu 2024 marked quantified (RE-09); the Calgary effect narrowed to its
  first-party source (PV-07).

## 10. Recovery evidence

- No served day count from a month-precision date or a count the curator declined (`24-05a`,
  `9d7c4bf`): two wrong served durations, found by the recovery-horizon study.
- Recovery honesty (`24-21b`, `bb7d266`): "full reconstitutions" counts only fully reconstituted
  episodes (M-01); a partial restart is its own evidence family and is never also counted as an
  observed restoration (M-02, RE-01, RE-07); no served class median mixes evidence families
  (RE-05); "modelled" means no observed restoration or sourced estimate drives the decay (RE-08).
  `history_series.json` evidence counts corrected (reconstitutions to date 3 → 2, recovery
  evidence 25 → 23); every index array byte-identical (OQ-24-22 item 1).
- Country corrections from the completion pilot (`24-27`): four recoveries re-dated or narrowed
  (a regulatory closure is not a return to service; a FINAL report ends a series). No kind changed.
- Open: OQ-24-29 (a `completion_search` field), OQ-24-32, OQ-24-33, OQ-24-34 (§35).
- For an attacked facility, restart, repair and remaining capacity are never researched.

## 11. Refining-basis study

See the studies table under §16 (OQ-24-14). Lead-safe fix applied: two refineries sharing a display
name no longer depend on article order (`24-06a`, `a228597`; denominator unchanged).

## 12. Generation audit

See the studies table under §16 (OQ-24-23). `docs/GENERATION_DENOMINATOR_AUDIT.md` was re-run and
its stale facts corrected, each marked "Corrected in iteration 24" (`493d3fa`); the audit module
now counts its steps instead of printing a typed-in figure (`6fa985a`). The four vendor rows are not
corrected.

## 13. Transmission study

See the studies table under §16 (OQ-24-30). METHODOLOGY gains one sentence recording the rejected
alternative (regulator reliability indices); the event-burden proxy stays.

## 14. Recovery-horizon study

See the studies table under §16 (OQ-24-13). The horizon is now named as what the decay applies: a
half-life, served as `declared_refinery_half_life_days` beside the horizon (UX-10, `f9b3f4e`). No
scoring parameter or output changed.

## 15. ECI audit

- Evidence Confidence stays `2.0-draft`; the theatre's multiplier stays v1. Calibration run 2 is
  prepared, not run: it needs at least three human labellers, one from outside the build, and a
  Claude agent is not one (OQ-24-25). `scripts/eci_calibration.py` now refuses to overwrite run 1's
  folder.
- Typing audit (24 records, 65 sources): source role, medium, supports, opened and social tier
  showed no or one error; origin grouping is the one unreliable typing, about 1 source in 10,
  concentrated in High. Three clear cases corrected through review (`24-26`): Sri Lanka 2025 and
  Suisun City move High → Moderate. Strict relay enforcement is OQ-24-26.
- Confidence v1 study: OQ-24-24 (both options change scores).

## 16. Attribution audit

- No attribution status changed on a surviving record. The withdrawn Nova Scotia Power record
  carried ASSESSED.
- Actor field: 17 of 37 actor-bearing records do not carry a single actor name (OQ-24-27).
- Cause provenance: 3 of 17 sampled cyber or sabotage records rest their cause on a self-claim, a
  presumed cause or an unlinked later statement (OQ-24-28).

### Analytical studies (§146)

Local reports in `data/candidates/i24/studies/` and `data/candidates/i24/{recovery_horizon,refinery_basis}`
(gitignored). No study changed a committed or published file; every recommendation that moves a
scored input or a method is an owner decision. No silent methodology change.

| Study | Evidence | Conclusion | Recommendation | Owner decision? |
|---|---|---|---|---|
| Refinery basis | A uniform first-party basis exists for 10 of 34 refineries; three scored inputs in question (Afipsky 6.25 Mt native against 7.14 Mt from a conversion artifact; TANECO's 2010 first-phase figure; no condensate rule for Salavat and TAIF-NK) | The denominator mixes bases; one article-order dependence was a bug (fixed) | Decide the three inputs; keep the denominator until then | Yes, OQ-24-14 (M1b) |
| Recovery horizon | No asset class has enough completed cases to estimate a horizon; M1's 150-against-47-day comparison sets a single-facility reading against a fleet-survival reading | The modelled horizon stays an assumption, now named as a half-life | Owner chooses the reading before M1a option 2 | Yes, OQ-24-13 (M1a) |
| Transmission alternatives | No candidate source meets all five tests (public, reproducible, safe, admin-1 or coarser, 2022–present); regulator reliability indices measure the wrong thing at the wrong grain; grid-company energy-not-supplied disclosures could act as a damage assessment of attacked networks | The event-burden proxy stays | Do not pursue the disclosures (scope boundary) | Recorded so it is not reopened without a new safety argument, OQ-24-30 |
| Generation audit | Four WRI vendor rows are wrong (a duplicate placed in the wrong region, a plant in the wrong region, one row that is four plants, one that is two); the national effect is −274 MW; the Moscow Oblast denominator is inflated, by a factor the study computed as 1.79 and which the doc correction could not reproduce from committed tools (a study estimate) | Headline unaffected at two decimals; one region's intensity understated | A curated vendor-override layer and like-for-like GEM factors, each in its own run with a frozen replay | Yes, OQ-24-23 |
| Confidence v1 | 53 of 64 "confirmed" incidents show fewer than two publishers reporting at the time; 40 curated "confirmed" incidents have one host; 30 citations are one running compilation | Not evidence that any event did not occur; v1's host rule is not written down | Write the host rule first (option b), then any relabel (option a); do not replace v1 | Yes, OQ-24-24 (both options change scores; replays in the packet) |
| ECI typing | Stratified sample of 24 records, 65 sources; origin grouping errors about 1 in 10 (6 of 61; 95% interval 4.6–19.8%), mostly in High | The relay rule in §2 of the method is not being applied | Strict relay enforcement; re-check origin grouping on High records before the next publication | Yes, OQ-24-26 |
| ECI run 2 readiness | Plan and prototype drawn; no packet labelled, no labeller simulated | Run 2 cannot proceed under the plan's stop rule without outside human labellers | Five decisions before a freeze | Yes, OQ-24-25 |
| Attribution instrument | 17 of 37 actor-bearing records carry a descriptor, caveat text, several names or variant spellings | Statuses read as sound; the actor field's shape does not | Editorial clean-up now (A); field split only if the owner reopens T-C6 | Yes, OQ-24-27 |
| Cause provenance | Sample of 17 cyber or sabotage records; a desk pass matched the page-level roll-up for 21 of 22 records | Structured fields cannot say when a cause rests on a self-claim or inference | Adopt `cause_support` and a cause basis for the 72 cyber and sabotage records; mark claim-only causes in words | Yes, OQ-24-28 |
| Recovery completion pilot | 20 of 87 eligible partial records, 40 fetches, no search: 0 dated full restorations, 1 later partial; 95% upper bound about 15% for this method | Finding the page limits it, not reading it | A `completion_search` field; a facility-record pilot only | Yes, OQ-24-29 |

## 17. Cross-layer consistency

- XL-01 (`24-07`, `6ec3524`), a no-widening breach: the Canada queue rejected Nova Scotia Power's
  2025 ransomware under the cyber threshold, and the impact layer published it, because the two
  records dated it three days apart (detection against disclosure) and the reconcile looked one day
  either side. The record entered `main` with the impact import of 19 November (`4bd0902`).
  **Production still serves it:** it is in `data/processed/global/impacts.json` at `1136acb`,
  production's commit when this review was written (2 December). The window is now 3 days, 30
  when both records are cyber, and the record is withdrawn **on this branch only**; the breach
  ends when the release deploys, which waits on the owner's go (§34). Two false matches the wider
  window produced were ruled distinct with reasons. The lead's window is reversible (§35); M8's
  questions stand. *Completed at release (3 December):* the breach is closed. Production serves
  `08c65e3`, whose `data/processed/global/impacts.json` no longer holds the record, and
  `verify_production.py` found all 72 served data files identical to that commit (§34). A second,
  older breach the wider window does not catch was found by the production red team (RT24-P2, §34).
- What's New (`24-08`): it said "regional context revised" on every refresh since 23 November (it
  compared a growing `age_days`) and never saw incident records, so the withdrawal above was
  silent until fixed. Month- and year-shaped end dates now run to the end of their period in every
  reader (D52-09).
- An added country record that an older served build showed is marked `returned` (AN-02).
- The held-record leak test now reads the impact queue and every served file, with no size filter
  (TA-11).

## 18. Data-quality tooling

| Tool | What it does | Commit |
|---|---|---|
| `scripts/data_quality_audit.py` | Per-corpus, per-dimension work queue from published data only; no score, total or ranking; deterministic on the payload's `as_of` | `4ee394e` |
| `scripts/source_claim_audit.py` | Review targets where a citation may not support its record; a check with no input data is listed as not applicable, never 0/0/0; reads recovery dates (PV-02) | `d18350c`, `d7a27cf`, `bb7d266` |
| `scripts/check_source_links.py --theatre` | The theatre's citations in the link checker's polite loop | `92aaf25` |
| `scripts/check_source_links.py --prune` | Drops addresses no published record cites; run by the import | `1a13c7b` |
| `.github/workflows/link-health.yml` and `scripts/link_health_guard.py` | Weekly link check committing only the three public link files; the guard keeps it out of the publication path | `952aa7d` |
| Import refusals | A correction to a field an impact source does not have is refused | `dd8713d` |

Process lesson: dry-run an import after changing what it refuses. One real run of a stricter check
withdrew 12 records and re-imported them, resetting their first-publication stamps; they were
restored from git.

## 19. UX research and UI changes (§145)

The UX research this iteration was a red team on production (scripted scenarios against the served
site, local in `data/candidates/i24/ux_redteam/`) that produced UX-01..16, and a performance
baseline measured on production on 1 December (§26). Then two rounds of product red teams found
UX-RT-01..08, AN-01..10, RE-06/12 and ML-08/09.

No screenshot files are committed under `docs/`. Screenshots of the released pages were taken with
the production checks on 3 December (§34): sixteen QA pages at 1440x900 and 390x844, the red team's
views of the changed surfaces (the What's New panel, the theatre's lineage badge and build ledger,
Crimea, the Gulf overview, Compare, the Briefing at 700x900 and 1024x768 in the wide font) and the
performance run's screenshots. They are kept locally under `.logs/i24-prod/` (gitignored), not in
the repository.

| Change | User problem | Old behaviour | New behaviour | Test | Performance impact |
|---|---|---|---|---|---|
| What's New classification (UX-01, `24-08`) | A day of pure time decay read as a corpus change; every refresh said the regional context was revised; withdrawals of incident records were silent | Raw MediaWiki hashes; whole-entry context comparison; `records` only | Fingerprint of what the build parsed, with a basis marker; build-derived fields ignored; both record lists | `tests/test_iteration24.py`, `web/src/global/whatsNew.test.ts`, `whatsnew.e2e.ts` | None measured |
| "Not measured", never a bare 0 (AB-01..07, 10–12, `24-16`) | Unsized facilities and sectors with no base read 0.00% | 22 fields served 0.0 | null with a reason; the page says "not measured" | `web/src/absence.test.ts`, `absenceRender.test.tsx` | None measured |
| A null index value is never drawn, ranked or printed as 0 (AB-14, `24-24`) | Missing values took the lowest colour and were ranked last | `?? 0` coercions | No-data grey with a legend key; unvalued regions named under the ranking, unranked | `web/src/nullIndex.test.tsx`, `tests/test_iteration24_absence_ts.py` | None measured |
| Attempt relabel and evidence wording (UX-02..05, UX-13) | "Attempt" suggested the attack failed; disclosures did not name kinetic attack or sabotage; "originating statements" claimed reviewed independence | Old labels | "Incident — no reported disruption of the service itself"; "publishers (independence not reviewed)"; caps stated | `web/src/global/impacts/evidenceWording24.test.ts` | None |
| Copy view link (UX-06) | A shared theatre link lost the open "Why this number?" panel; impact records had no link | No control | Copy view link in the bar and inside the panel; `why=` in the address; record links | `web/src/inspectorLink.test.ts`, `urlState.test.ts`, `theatre-ux.e2e.ts` | None measured |
| Phone peak and caveats (UX-07) | On phones the weekly peak lost "(reconstructed)" and its date; caveats lived in title attributes touch cannot reach | Hidden qualifier; title-only | Full peak row; caveats open as text (Briefing on a phone later hides the peak row, `656bd77`, OQ-24-35 item 2) | `tests/test_iteration24_theatre.py`, `theatre-ux.e2e.ts` | Header unchanged at that step (257 px at 390x844) |
| Neutral index movements (UX-09, UX-RT-06) | A falling index was green (read as repair; mostly modelled decay) | Green/red; two decimals in exports | Text colour, sign carries direction; one decimal everywhere | `theatre-ux.e2e.ts` | None |
| Recovery assumption as a half-life (UX-10) | "150 days for a refinery" read as a repair time | Horizon only | Served half-life; glossary entry; searchable | `web/src/indexText.test.ts`, `tests/test_iteration24_theatre.py` | None |
| Country pages (UX-08, 11, 12, 15; UX-14; UX-16) | No covered-through summary; Compare showed sourcing figures across systems; abbreviated country names | — | Summary and latest-pass sentence; Compare keeps sourcing figures on each system's page; full names | `tests/test_iteration24_ux_area_c.py`, `web/src/global/uxAreaC24.test.tsx`, `uxareac24.e2e.ts` | None measured |
| Gulf overview layout shift (perf finding 1) | The page jumped a screen down as context files arrived | CLS 0.77–0.84 on desktop (production, 1 Dec) | Page appears at once after its three files | No dedicated regression test (the existing Gulf browser tests pass); measured with the baseline script | CLS 0.000 / 0.001 on a local build. Production, 3 Dec: CLS 0.773 → 0.000 (1440 px) and 0.838 → 0.001 (1024 px); the page is usable 133–172 ms later and paints its largest element 208–248 ms later (§26) |
| Recovery counts (M-01, M-02, RE-06, RE-12) | "Full reconstitutions" counted substantially restored episodes; a released facility was missing from the Recovery list | One merged figure | Full and substantial served apart; list follows the released status | `web/src/recoveryCounts.test.tsx`, `redteam24web.test.tsx` | None |
| Briefing export (AN-04, AN-10; comparison surface) | An exported image carried neither honesty ratio; in a comparison it described the wrong surface; it credited only Wikipedia | Ratios only in the live ribbon | Coverage and capacity line on the frame; the surface the map draws; event circles dated; both sources named | `web/src/briefing.test.ts`, `briefingFrame.test.ts`, `russia.e2e.ts` | None measured |
| Phone header honesty (AN-01, AN-03) | A phone showed the change chip without its qualifier and the coverage ratio without the share of the headline resting on events after the benchmark | Both hidden to keep the 262 px cap | Both shown | `theatre-ux.e2e.ts` (normal and wide font) | Header 312 px at 390x844 against the old 262 px cap (OQ-24-35 item 1) |
| Phone Briefing (`5e5fc93`, `656bd77`) | Footer caveats sat on the legend in a wide font | Sector toggle, gloss, peak row, zoom buttons shown | All four hidden in Briefing on a phone; ratios, chip and its qualifier kept; pinch zoom kept. Hiding the peak row partly reverses UX-07 in that mode: a phone in Briefing no longer shows the peak's "(reconstructed)" qualifier and date (outside Briefing it does). `656bd77` came after the OQ-24-35 packet was written; the packet's item 2 now lists all four (OQ-24-35) | `theatre-ux.e2e.ts`, `a11y-mobile.e2e.ts` | None |
| Sources tiles and Help (AN-05, AN-06, AN-09) | Tiles beside a total of 184 read as if they covered every event; Help quoted a retired label | — | Tiles say what they count; Help quotes the served label; ribbon names unmeasured facilities | `web/src/redteam24web.test.tsx`, `web/src/global/help/redteam24.test.tsx` | None |
| Multilingual display (ML-08, ML-09) | A Ukrainian quote voiced in English; Cyrillic spellings not found | Bare text; lower-case substring search | `<bdi dir="auto">` with language only on the source's own words; folded search | `web/src/theatreSearch.test.ts`, `redteamRound2.test.ts` | None |

## 20. Impact Atlas

The attempt relabel, the kinetic-attack disclosure, publisher wording and caps (§19); record links
(UX-06); a disruption with no sourced end reads "No end date in the cited sources" (OQ-24-18 item
3); a null national figure or an unreported fuel is "not known", never 0% (`e088dad`); the
evidence-confidence chip says what is absent, never why (`f8cdf2f`); the home's incident-only card
says what it holds and opens it (UX-RT-05). Filters on a country's impact tab stay in the page, and
the tab says so (OQ-24-18 item 9).

## 21. Country pages

Covered-through summary, latest-pass sentence and filter pointers (UX-08, 11, 12, 15); Compare
keeps sourcing figures on each system's page and uses the country page's words (UX-14, UX-RT-07); a
partial restoration no longer shows a closed date span (UX-RT-08, OQ-24-22 item 6); an empty
governorate in a campaign system says that attack records are kept for the country as a whole
(M-05 / AB-09; a distinct map style is OQ-24-20); `aggregator` is its own source family (`24-14`).

## 22. Theatre

- **Index.** Every iteration-24 change left `index_national.json`, `index_regional.json` and
  `history_series.json`'s index arrays byte-identical (each rebuild commit says so). The headline
  read 4.99 on 30 November, 4.91 in the builds of 1 December and 4.83 in the 2 December build
  (`6e90cf7`: only the newest step moved, one day of time decay). Live: CURRENT_STATE.
- **Build clock** (`24-23`, `b3c9d89`): a build reads its calendar date once, when it starts, so a
  refresh crossing midnight UTC no longer finds itself historical.
- **Data and display.** SR-02 and SR-04 (§5); recovery honesty (§10); the effect pass (§9);
  "not measured" and AB-14 (§19); a two-date comparison sets the map's surface whatever the
  Choropleth choice (`631c8ec`); parser warnings for two dates in one fragment (`0bba3df`,
  `c32fe14`) and bare home pages (PV-04), printed as reader dates (`6e90cf7`); the share of the
  headline resting on events after the coverage benchmark, beside the ratio (AN-03, AN-07); the
  scoring-code fingerprint is broad by choice (OQ-24-22 item 3).
- **First ledger after the release** lists about 46 theatre `source_revised` rows: the SR-02
  corrections the old ledger never reported (OQ-24-22 item 4).

## 23. Help

The recovery horizon and half-life glossary entry (UX-10); Help quotes the recovery count's served
label and meaning (AN-06); the window, later strikes and the capacity question in Help (AN-03,
AN-07); both headline definitions name the transmission event count (AN-08); what a copied link
carries (UX-06); the impact tab's filters; wording leftovers (UX-RT-01, 03, 04). Help still quotes
no number by hand.

## 24. Mobile

The phone peak and caveats (UX-07); the phone home map framed below the zoom row (UX-16; Arctic
islands above about 77°N still reach under it, OQ-24-18 item 7); the phone header now shows both
honesty lines (312 px at 390x844, OQ-24-35 item 1); Briefing on a phone hides the sector toggle,
the gloss, the peak row and the zoom buttons so the caveats clear the legend (`5e5fc93`,
`656bd77`; in that mode the peak's "(reconstructed)" qualifier and date from UX-07 are hidden with
the row, an owner choice under OQ-24-35 item 2). The wide font (`WIDE_FONT`) now also runs in the home's first-screen check, the Gulf
overview's, every Gulf country page at 390x844 and the phone navigation check for `?sys=us`, `bh`,
`ca`, `cn` and `in` (TA-06, `c83279d`). The iteration-23 review's §10 carries a dated correction:
its "every first-screen phone check" was not true when written. Still not run in the wide font: the
other phone sizes of the per-country checks, Help, Compare, the Atlas and the theatre beyond its
ribbon and briefing. The release's CI run showed the local wide font is still not wide enough: the
Briefing legend check failed on Linux at 700x900 and at 1024x768 in the wide font, after passing
locally (§33).

## 25. Accessibility

Caveats that existed only as title attributes now open as text (UX-07); Copy view link announces
the copy and meets the touch size; focus moves correctly in the UX area C fixes (`638d8c9`); a
ribbon cell's accessible name says how many disrupted facilities are unmeasured (AN-09); source
quotes carry direction and language for screen readers (ML-08). The checks are the project's own
Playwright tests (keyboard order, focus, roles and names, touch targets; `a11y-mobile.e2e.ts` and
others); no axe engine is installed. Not verified: real screen-reader output, real touch hardware,
Firefox and Safari. The real-device pass recommended by iteration 23 was not done.

## 26. Performance

Baseline: production on 1 December, medians of three cold loads per route and viewport (local
`data/candidates/i24/ux_baseline/`). The one finding acted on was the Gulf overview's layout shift
(CLS 0.77 on desktop at 1440 px, 0.84 at 1024 px), fixed in `67db794` and measured at 0.000 and
0.001 on a local build. The build still warns that the map library's chunk is over 500 kB.

**After-measurement on production (3 December).** The same script (`measure.mjs`, unchanged, same
arguments) on the same machine and versions (Node 24.19.0, Playwright 1.62.0, Chromium
151.0.7922.34): 9 routes at 4 viewports (1440 and 1024 px desktop; 430 and 390 px phones at device
scale 2), medians of three cold loads, each in a fresh browser context with the cache disabled; no
network or CPU throttling, software WebGL, as in the baseline. All 108 loads and the 6 Atlas filter
runs succeeded with no page error. The run started at 00:50 UTC, 96 seconds after the deploy
succeeded, so its first loads met a CDN that had not yet cached the new files; a recheck at 1440 px
a few minutes later separates that from real change. Row by row: local
`.logs/i24-prod/perf/compare.md`; recheck `.logs/i24-prod/perf-warm-recheck/`.

| Route | Measure | Baseline (1 Dec) | After (3 Dec) | Reading |
|---|---|---|---|---|
| Gulf overview | CLS at 1440 / 1024 px | 0.773 / 0.838 | 0.000 / 0.001 | The fix (`67db794`) holds in production; phones stay at 0.000 |
| Gulf overview | Ready, all four viewports | 888–924 ms | 1,034–1,065 ms (+133 to +172) | The cost of the fix: the page appears only once its three context files arrive. Warm recheck at 1440 px: +89 ms |
| Gulf overview | LCP, all four viewports | 464–472 ms | 680–712 ms (+208 to +248) | The largest element is now content that waits for the files. Warm recheck at 1440 px: +160 ms |
| What's New | CLS at 1440 px | 0.042 | 0.000 | Improved |
| Theatre | Ready at 1440 px | 1,075 ms | 1,534 ms (cold); 1,060 ms (warm recheck) | Cold CDN in the main run (its first load took 2.8 s); at the baseline when warm. LCP warm 540 against 516 ms |
| Theatre | Ready at 1024, 430, 390 px | 1,011–1,040 ms | 1,178–1,250 ms | +167 to +210 ms, within the run-to-run spread the baseline itself shows |
| Home | Ready / LCP at 1440 px | 869 / 228 ms | 1,105 / 372 ms (cold); 894 / 228 ms (warm recheck) | Cold CDN (first load 4.2 s); unchanged when warm |
| Other routes | Ready and LCP | — | −80 to +100 ms, except the Atlas at 430 px: +197 ms ready, +200 ms LCP | Within noise, apart from the Atlas at 430 px, which is as large as the theatre's phone change. It was not rechecked warm; the Atlas at 390 px moved −11 ms, so it is not a consistent phone cost. Median server response 51 ms before, 63 ms after |
| All routes | Transfer | — | +6 to +22 KB per route | Data growth only: `whats_new.json` 2 → 4 KB, `snapshot.json` 33 → 39 KB, `build_changes.json` 2 → 7 KB, `impacts.json` 186 → 196 KB. The heaviest route, the theatre, 1,134 → 1,156 KB |
| US, Iran, India, Atlas | Requests | 24 (Atlas 18) | 25 (Atlas 19) | One more request that is not a `/data/` file, probably a new code-split chunk; which file was not checked |
| All routes | JS heap after GC | — | 0 to +0.5 MB | Data growth. Help is unchanged at 1440 and 390 px (3.4 MB) |
| Atlas filter | Count update / next paint / Event Timing | 15–16 / 31–32 / 24 ms | 16–19 / 31 / 24 ms | Unchanged |

The Gulf trade is the one real change: no jump against roughly a tenth to a quarter of a second
later readiness and largest paint (ready +89 ms warm to +172 ms cold, LCP +160 to +248 ms). First
contentful paint moved less, +36 to +96 ms. Reserving the space for the content instead of
withholding the render would get both; that is a candidate for iteration 25, not a defect. A cleaner after-figure needs a measurement
started at least ten minutes after a deploy.

## 27. Red teams

| Red team | Findings | Outcome |
|---|---|---|
| Wave-1b audits: absence (AB), dates (D52), cross-layer (XL), duplicates, source roles (SR), origins (AO), translation (TR) | Per audit in the ledger | Fixed through code or review (`24-07`, `24-08`, `24-10`, `24-12` .. `24-17`, `24-24`); AB-08 and AB-09 to OQ-24-20 |
| Production UX red team | UX-01..16 | All fixed (`24-19a..d`); trade-offs in OQ-24-18 |
| Pre-release: data, UX, safety, methodology | 22 survived independent verification, 1 refuted | All fixed (`24-21a..e`); owner items OQ-24-20, OQ-24-22 |
| Remaining: provenance (PV), recovery and effect (RE), multilingual (ML), analyst (AN), test architecture (TA) | 52, each independently verified | Lead-safe fixes merged (`fix/24-rt2-*`, `24-30a`, `24-30b`, `24-31`); owner packets OQ-24-31..36 |
| Production, after the release (3 December) | RT24-P1..P7 (two high, two medium, three low), two accepted, safety sweep adjudicated (25 hits, 0 blockers) | Recorded, not fixed in this release (§34); they lead §37 |

PV-01 is blocker-level by the red team's own grading and is an owner decision, not a lead fix
(OQ-24-32); it has been served since `417851f`, so this release does not make it worse. The pre-release round
reported no blocker and no leak; the ledger does not grade the second round's 52 findings on
leaks, and none of its fixes withdrew a served record for safety. A safety sweep after research
wave A found one new hit, a false positive (`24-09`): the publisher name "The Royal Gazette" on
`imp-2023-09-21-bmu-municipal_services-government-it-cyber-incident` matching the ransomware-name
probe (named in §34's adjudication).

## 28. Test architecture

The test-architecture red team (TA-01..11) found green-at-any-cost paths and closed each one with
a test that fails on the old code:

- TA-01: the suite was red at HEAD after a merge moved two mutant anchors (`dddfc3e`).
- TA-02: repository-only tests carry `repo_hygiene`, and a lint keeps it so; 148 tests newly
  marked. The daily refresh gates on the rest, so a campaign edit cannot freeze publication
  (`faf2e3a`).
- TA-03: the served tree must be the built tree, byte for byte (`1ac354d`).
- TA-04 and TA-05: a served record without its confidence fails instead of skipping; the
  "payload predates the fix" skips are gone, and a lint keeps them gone (`a0145b4`, `4418f30`).
- TA-06: the wide font in more first screens (§24).
- TA-07: every test file is in the mutation campaign, and every red-team guard is selected by a
  mutant (`4be5d93`).
- TA-08: mutant runs keep the project's `addopts` and name the tests that caught them (`f81669e`).
- TA-09 and TA-11: citation titles and every incident string are scanned for scope and map links;
  the held-record leak test reads the impact queue (`10908d4`, `c281028`, `020de66`).
- TA-10: the gate/CI drift test checks both directions (`8c3d038`).
- ML-11: the encoding lint walks the AST of `pipeline/` and `scripts/` (`7172297`).

Process lesson: run the quick gate after every merge, before the next one. Twice a reviewed branch
merged with all its own checks green, yet the tree was red, because the branch had changed a line a
mutation elsewhere anchors on (H-M3, F13). After touching pipeline code, run
`pytest tests/test_iteration19.py -k anchor` before committing.

## 29. Tests (§147)

| Run | pytest | TypeScript | vitest | Playwright |
|---|---|---|---|---|
| Start, full gate on `dd970cf` (30 Nov) | 2,133 passed, 2 skipped | clean | 726 | 564/564 |
| Full gate on `5438d5f` (1 Dec) | 2,213 passed, 2 skipped | clean | 754 | 564/564 (27m47s) |
| Full gate on `ee453a8`, UX wave merged (1 Dec) | 2,232 passed, 2 skipped | clean | 789 | 591/591 (31m40s) |
| Quick gate on `6e4b494` (1 Dec) | 2,289 passed, 2 skipped | clean | 903 | — |
| Full gate after `2f59696` (2 Dec; ledger, "Tests run") | 2,505 passed, 2 skipped | clean (typecheck and build-tsc) | 940 in 62 files | 611/611 (17.7 min) |
| **Release: full gate on `b860564`** (2 Dec; `.logs/gate-full.log`) | 2,505 passed, 2 skipped | clean (typecheck and build-tsc); build passed | 940 | 611/611 (17m13s); gate PASS in 23m54s |
| **Release: quick gate on `08c65e3`** (after the docs merge; `.logs/gate-quick.log`) | 2,505 passed, 2 skipped | clean | 940 | not run (`08c65e3` changes only four documents against `b860564`) |
| **CI on `08c65e3`** (run 47006246365, Linux; §33) | 2,429 passed, 78 skipped (bundler required) | clean (frontend job) | 940 in 62 files | Shard 1: 333 passed, 3 skipped. Shard 2: 273 passed, **2 failed** (the same two on retry). 611 in all |

The release tree is `08c65e3`. No moving-main merge was needed (§31), so the full gate on `b860564`
is the gate on the release's code and payload; the quick gate re-ran pytest, typecheck and vitest
after the documents were merged. The two local skips are the tests that need a warm raw cache. CI
skips 78: it runs without the raw cache and without `RUN_BUILD_TESTS`, and its guard step ("the
payload must be present") passed; the skips were not itemised (CI runs pytest without `-rs`), and
the CI run of 30 November skipped 30, so the rise is not yet explained (§36). Accessibility checks
run inside Playwright (§25); there is no separate accessibility count. Mutations: §30.

## 30. Mutations

The campaign holds 1,186 mutants (1,030 at the start): 28 `I24-` mutants for the iteration-24
guards, 15 `I24RT-WN`, 30 `I24RT2` and 83 `I24RT3` for the red-team guards. Every subset was run
when added and every mutant caught (`--only I24RT2`: 30 of 30; `--only I24RT3`: 83 of 83, after
`973826e` repaired one whose mutated file did not parse). `invalid_anchors()` reports none on
`2f59696`. An independent check found I24-19 unfaithful (it scored the excluded sector instead of
restoring the old zero row); it was rewritten (`7a4d369`).

**Release: the complete campaign on `b860564`** (`.logs/mutation-full.log`): 1,186 attempted,
1,186 caught, 0 survived, 0 invalid anchors, 0 errored, 0 baselines not green. With no survivor
there was nothing to fix. `08c65e3` differs from `b860564` only in four documents, so the campaign
stands for the release.

## 31. Moving-main integration

**None was needed.** `main` did not move during the iteration: the 1 December refresh failed
(`b3c9d89`) and no later refresh committed. A fetch immediately before the push found `origin/main`
still at `1136acb`, an ancestor of the release, so there was no merge commit and no rebuild on a
merged history. The release was pushed as a fast-forward, `1136acb..08c65e3`; `main` is now
`08c65e3`.

The release commit is `b860564` (the search blur fix, cherry-picked from `14f1a90`) plus the merge
of `docs/24-release-3` (`08c65e3`). What's New and the theatre's change list compare with
`1136acb`, the 30 November build readers were actually served; the production red team confirmed
both baselines.

One consequence was missed (RT24-P3, §34). The served payload was built on the branch
`iteration-24`, not on `main`, so its lineage says so: `build_changes.json` records branch
`iteration-24`, `on_production_branch: false`, mode `development` and a dirty worktree, and
production now tells readers, in a warning colour, that this is a development copy compared with
the last published build. The baseline is still right; the label is wrong. It clears at the first
successful daily refresh, which builds on `main`. Lesson for the next release: with no merge to
make, still rebuild the payload on `main` at the release commit before pushing (HANDOFF already
said to simulate on `main` for this reason), and check the served lineage mode.

## 32. Refresh simulation

**Setup.** A fresh clone (`--no-hardlinks`) with `main` at `08c65e3` and the `origin/main` ref set
to it, so the clone saw this release as production. The raw cache was copied from the working
checkout, not refetched, to avoid hammering Overpass. A `sitecustomize.py` clock shim set the date
to 3 December 2026.

**The next day's refresh, step by step as `refresh.yml` runs it:**

- `pipeline.run` exited 0. The headline moved from 4.83 (as of 2 December) to 4.75 (as of 3
  December) with 184 events on both days: one more day of time decay, no corpus change.
- The Test step (`RUN_BUILD_TESTS=1`, `-m "not repo_hygiene and not needs_raw_cache"`) exited 0.
- `ci_data_changed.py` exited 0 (a change to commit); `staging_paths.py` and `verify_staged.py`
  passed; the commit was made and the tree was clean afterwards.

**A same-day rerun is not idempotent.** Run again on the same simulated day after the bot's
commit, the change detector reports a change, because `production_history.json` gains an entry
for the bot's own just-made commit (lineage `bot_refresh_presumed_deployed`, from
`_bot_commits_after` in `pipeline/production_history.py`, present since `a151606` on 31 October
and in production since). Iteration 21's simulation plausibly missed it because its simulated
commit was not made under the bot's name. It does not block the refresh: the schedule runs once a
day, and a manual same-day rerun would make one extra commit recording that the first was served.
Whether a bot commit should enter production history before it is observed served is a
payload-semantics choice, so it is recorded here and not fixed (§36).

**Not exercised by the simulation.** What's New and the build ledger for the simulated day were not
part of the recorded results, so the long first ledger (about 46 theatre `source_revised` rows from
SR-02, OQ-24-22 item 4) is expected, not yet observed. The simulation did not cross midnight UTC;
that case is covered by `24-23`'s regression test (`b3c9d89`), not by an end-to-end run. The first
scheduled refresh on the released code (due at 05:20 UTC on 3 December) had not run when these
documents were completed: `gh run list` at 01:06 UTC lists no Refresh dataset run after
46774163872 (1 December, failed at its Test step). That the release fixes the refresh is therefore
shown by the simulation, not yet by production.

## 33. CI

**Run 47006246365, on the push of `08c65e3` to `main`: FAILURE.** Read with `gh run list` and
`gh run view` (read-only); the failure from the run's annotations and the failed job's log (local
`.logs/i24-prod/ci-47006246365-failed.log`).

| Job | Result | Counts | Time |
|---|---|---|---|
| `python` (bundler required, `EDM_REQUIRE_BUNDLER=1`) | success | 2,429 passed, 78 skipped (§29); the payload-present guard passed | 1m54s |
| `frontend` (typecheck, vitest, build) | success | vitest 940 in 62 files | 48s |
| `e2e` shard 1 | success | 333 passed, 3 skipped (13.4 min) | 14m09s |
| `e2e` shard 2 | **failure** | 273 passed, 2 failed (14.3 min) | 15m36s |

**CI-24-1, the failure.** Both failures are one check, `theatre-ux.e2e.ts:304` ("the briefing
legend sits clear of the coverage line and the footer, title on and off"), in two variants: 700x900,
and 1024x768 in the wide font. Each failed on its first attempt and again on retry, so it is not
flakiness. The assertion that fails is "the footer caveats sit on the legend" (line 323): in the
theatre's Briefing view, CI's Linux font lays the footer caveats over the map legend's lower rows.
The production red team reproduced the 700x900 case on the live site by forcing the test's wide
font (the boxes overlap); the 1024x768 case did not reproduce with this machine's fonts. The local
gate passed because this machine's fonts, and the local `WIDE_FONT` emulation, are narrower than
CI's: the trap CLAUDE.md names. For comparison, the failed CI run on `1136acb` (46776768892) failed
three other checks of the same Briefing-layout family (the frame drawn over the map controls, on
desktop and phone, and the phone footer on the legend in the wide font); those three pass now, and
these two fail instead. The same commit `1136acb` had passed CI on 30 November (46468739768), so
this family of checks also depends on something in the runner that changed between the two runs,
not only on the code; what changed was not established.

What it means:

- **Readers.** A real but minor visual defect: in the Briefing and export view, between roughly 700
  and 1024 px wide and with a wide fallback font, the footer caveats can cover the legend's lower
  rows.
- **The daily refresh is not blocked.** `refresh.yml` gates its commit on pytest only (`-m "not
  repo_hygiene and not needs_raw_cache"`), not on the browser tests.
- **CI stays red until it is fixed.** CI runs after every refresh (`workflow_run`), so every
  post-refresh run on `main` will fail on these two checks.
- **The release was pushed before CI finished**; CI was queued at push time. The failure is
  recorded here and not fixed in this release: the fix is a layout change for its own run branch,
  proved against CI's font before it is trusted (§37).

The failed job's report artifact (`e2e-report-2`, screenshots of the failure) was not downloaded:
downloading needs the owner's permission.

The only other annotations are GitHub's notice that `actions/checkout@v4`, `actions/setup-node@v4`,
`actions/setup-python@v5` and `actions/upload-artifact@v4` target the deprecated Node 20 and are
forced onto Node 24 (§36).

`link-health.yml` has not run: `gh run list --workflow link-health.yml` lists nothing. It was not
dispatched by hand; its weekly schedule (Mondays, 01:40 UTC) now applies from `main`, so its first
run is due on 7 December.

## 34. Production verification (§148)

| | |
|---|---|
| Starting SHA | `1136acb` (`origin/main` and production on 30 November); branch base `dd970cf` (run 1) |
| Release candidate before these documents | `2f59696` |
| These documents merged into `iteration-24` | `f3edcdb` (pre-release), refreshed by `docs/24-release-3` |
| Merged-main SHA | None: no merge was needed. `origin/main` (`1136acb`) was an ancestor of the release, checked by a fetch immediately before the push (§31) |
| Release SHA | `08c65e3` on `iteration-24`: `b860564` (search blur fix, cherry-picked from `14f1a90`) plus the merge of `docs/24-release-3` |
| Production SHA | `08c65e3`, pushed to `main` as a fast-forward `1136acb..08c65e3` |
| Production deployment status | GitHub deployment 8242926002 (environment Production, Vercel) for `08c65e3`: `success` at 00:48:28 UTC on 3 December 2026 |
| Byte verification | `scripts/verify_production.py 08c65e3`: data 72 of 72 files identical to the commit; index and assets 32 of 32 identical to the local build; 5 of 5 private paths return 404; VERIFY PASS (`.logs/verify-prod.log`) |
| Safety result | `scripts/safety_scan.py` on the served bytes: 25 hits, 0 blockers; 23 accepted by a named line, 2 new false positives graded info (below). Production red team: no leak of withheld detail; one served no-widening breach from 20 November (RT24-P2), not made worse by this release |
| CI | Run 47006246365: FAILURE (two Briefing-layout browser checks on CI's font, CI-24-1, §33) |

A `--live` run a few minutes earlier, before the deploy had finished, still compared production
with `1136acb` and passed; the recorded verification is the one against `08c65e3` named
explicitly, after the deployment reported success.

### Safety sweep, adjudicated

`scripts/safety_scan.py` on the served bytes (`.logs/safety-scan.log`): 235 impact records, 21 on
campaign systems, 7 abstracted, 35 context entries; 25 hits (campaign place 0, abstracted 1,
abstracted citation 12, regional context 4, context citation 2, cyber detail 5, importance wording
1, AI claim 0). The sweep reports and never decides. Every hit was read against its record and
against the iteration-23 release payload (`f2f6740`). The adjudication was an independent Claude
agent working read-only. Its basis: the working tree is clean at `08c65e3` and production serves
72 of 72 data files identical to it, so the committed files are the served bytes. The sweeps of 1
December (`.logs/safety.log`, `.logs/safety2.log`) give the same 25 hits, and the red team re-ran
the sweep on the `1136acb` payload: the only hit new since then is the Bermuda publisher name.

| Probe | Record | Grade | Accepted by |
|---|---|---|---|
| abstracted (id not in the keyed `-attack-` form) | `imp-2024-08-30-ven-electricity-event-707827` | accepted | Its cause is not established (`cause_family` unknown), so the id says `event`; keyed suffix, no region, no headline. ITERATION_23_REVIEW §29 ("keyed-id form"). Unchanged since `f2f6740` |
| abstracted citation | `imp-2026-01-14-ukr-electricity-attack-f219c3` (3 citations) | accepted | Headline-like slugs naming only countries, the president and attacks, and a ministry slug naming the official appointed to lead the response: no place, operator, facility, method or later status. ITERATION_23_REVIEW §29 (PR-3) |
| abstracted citation | `imp-2026-01-03-deu-electricity-attack-c5b3f2` (2), `imp-2025-09-09-deu-electricity-attack-bd1987` (1) | accepted | A federal-government slug meaning "power outage: federal support" and numeric paths. PR-3. In iteration 24 `c5b3f2` changed only by dropping qualifiers ("about", "more than") |
| abstracted citation | `imp-2025-05-24-fra-electricity-attack-4d788b` | accepted | An opaque numeric post id. PR-3. Its iteration-24 change only removed "about" |
| abstracted citation | `imp-2024-08-30-ven-electricity-event-707827` | accepted | A slug paraphrasing the headline: a national blackout and the government's sabotage allegation, which the record itself states as SUSPECTED, LOW; country only. The clearest example for the PR-3 owner packet |
| abstracted citation | `imp-2024-05-15-ukr-electricity-attack-2d0f80` (2), `imp-2022-11-23-ukr-electricity-attack-12913f` (2) | accepted | Numeric paths, and a cabinet slug meaning "23 November: the situation in energy". PR-3 |
| regional context ("vessels") | `ctx-2026-03-19-imo-council-extraordinary-session`, `ctx-2026-03-01-imo-secretary-general-statement` | accepted | Dated IMO statements as the authority made them; no vessel count, position, name, route or bypass. ITERATION_22_REVIEW §25 and ITERATION_23_REVIEW §29. Whether to keep the quoted "purported closure" is owner question P2 |
| regional context ("war-risk", "insurance") | `ctx-2026-03-10-unctad-first-assessment` (claim and derived claim) | accepted | UNCTAD's aggregate market statement. ITERATION_22_REVIEW §25, ITERATION_23_REVIEW §29; its trade-share figures are owner question P2 |
| context citation | `ctx-2026-11-13-iea-market-rebalancing`, `ctx-2026-04-24-iea-lng-supply` | **info, newly listed** | Regex false positives: the probe's `port-` pattern matches the `report-` in IEA report addresses. Neither address names a tanker, vessel, route, terminal or port; both entries are aggregate supply statements inside the one allowed artifact. Served unchanged since `f2f6740`, but listed in no earlier review: they are accepted here, by id |
| cyber detail ("vulnerabilities") | `imp-2026-07-27-usa-water-boil-water-advisory`, `imp-2026-07-26-usa-water-community-systems-cyberattack` | accepted | One newspaper headline word in a shared article address; no CVE, address, device, protocol, access method, credential or tooling. ITERATION_22_REVIEW §25 |
| cyber detail ("Royal") | `imp-2023-09-21-bmu-municipal_services-government-it-cyber-incident` | accepted, named here | False positive: the probe's ransomware-name list matches the publisher, Bermuda's national newspaper. The record names no actor, tool, family or access method. §27 above and commit `4f14db8` (24-09); the one hit new since `1136acb` |
| cyber detail ("Hive") | `imp-2022-05-31-cri-healthcare-social-security-ransomware` (title, original and English) | accepted | A cited headline on a standard record naming the group its attribution block gives as CLAIMED / CLAIM_ONLY. ITERATION_22_REVIEW §25, ITERATION_23_REVIEW T-5; owner question P6 |
| importance wording ("critical incident") | `imp-2024-06-03-gbr-healthcare-pathology-provider-ransomware` | accepted | The health service's formal incident-declaration term, attributed to its source, not a ranking. ITERATION_23_REVIEW §29 |

No hit breaks a rule; none is a blocker. Two sweep improvements are optional and each needs a
mutant or test showing it still catches the real case: anchor the `port-` pattern so `report-` no
longer matches, and stop the ransomware-name probe matching publisher names. PR-3 (headline-like
slugs on abstracted records) and P6 (group names) remain open owner decisions; this release does not
make either worse.

### Production red team

An independent Claude agent, read-only: 20 desktop loads at 1440x900 and 5 phone loads at 390x844
(home, the theatre with Crimea, a region, the "why" panel, a past date, the US, Saudi Arabia,
Kuwait, Iran and Bahrain pages, the Gulf overview, the Atlas, Compare, Help, the glossary and an
unknown system id), a few interaction loads, and two loads to reproduce the CI failure. It compared
the served JSON with the doctrine and checked the served impact records against the country
systems' held lists, without reading the opaque-id key. Screenshots: local
`.logs/i24-prod/redteam/`.

| ID | Severity | Finding | Status |
|---|---|---|---|
| RT24-P1 | high | CI on the release commit failed: the Briefing footer caveats sit on the legend on CI's font (CI-24-1, §33). Reproduced on production at 700x900 with the test's wide font | Open; first in §37 |
| RT24-P2 | high | **A served no-widening breach, older than this release.** Two Iran impact records served since 20 November describe an event the Iran country system holds. `_class_matches` in `scripts/import_impacts.py` compared the held record's sector with the impact records' fuel-supply sector, so the reconcile never matched them, and no `reconcile_distinct` entry covered them. The doctrine has no override: a held record cannot reappear through the impact layer, whatever the reason it was held | **Fixed in the post-release hotfix** (below): class-aware reconcile over the whole served corpus; three Iran records withdrawn (the widened rule found a third) |
| RT24-P3 | medium | Production says it is a development copy: the payload was built on `iteration-24`, not `main` (§31). The baseline (`1136acb`) is correct | Open; clears at the first successful daily refresh. Fixing it sooner is a payload-only push, the owner's call. A release check that fails when the served lineage mode is not `production` is recommended |
| RT24-P4 | medium | The 12 impact items first served by this release (11 records: 8 UK water, 2 US, 1 Bermuda, events from September 2022 to January 2026; and 1 incident record) carry `first_published` null: the stamp step was not run. As a result What's New says "each row says which" (historical or new) while every added row's timing is unknown; one card lacks its "Historical record added" line; the CSV export's note defines an empty `first_published` as "not yet served" | Open. All 11 records are historical additions. Recommended: `scripts/stamp_first_published.py --date 2026-12-02` and a rebuild on `main` with RT24-P3; `impactSummary` in `web/src/global/whatsNewText.ts` never to say "each row says which" when a row is unknown; a release check that no served record has a null stamp |
| RT24-P5 | low | `imp-2022-09-07-usa-electricity-control-centre-cyber-event` says no cited source gives its end day, while its own effect text reports restoration the same day; `date_end` is null. A rough text search finds about 15 records with a null end and restoration wording, not checked one by one | Open; set `date_end` where the source states it, through review |
| RT24-P6 | low | Help types a scoring parameter by hand (`horizon_to_halflife_factor` in `web/src/global/help/content.ts`); it matches `methodology/scoring.json` today but nothing ties them | Open; serve it through `help_facts.json` or pin it with a test |
| RT24-P7 | low | An unknown system id (`?sys=zz`) is shown as a system name in the title and breadcrumb above "This system could not be loaded"; no error, no crash | Open; a neutral "Unknown system" title |
| RT24-A1 | accepted | Saudi Arabia's own page keeps region, facility and operator on attack records under an active campaign | Standing owner decision PR-S |
| RT24-A2 | accepted | The safety sweep: the only hit new since `1136acb` is the Bermuda publisher false positive | As adjudicated above |

What held, checked on the live site: no console error and no external request on any page; the
coverage and quantified-capacity ratios on the theatre's first screen on desktop and a 390 px
phone; Crimea labelled "Ukraine (occupied)" and "Not a Russian federal subject" throughout; all
twelve country systems with index and headline null and a reason, and sector states only
CONTEXT_ONLY, NOT_APPLICABLE or INSUFFICIENT_EVIDENCE; the manifest alphabetical with no rankable
figure and no ranking wording on any page; no coordinate or range field in any incident, event or
impact file (the only served coordinates are the context pipeline network's nodes); every kinetic
or sabotage impact record at country level and the 21 campaign-country impact records with no
region; What's New and the theatre's change list both comparing with `1136acb`; every Help link
resolving; estimates labelled as estimates and the past-date view labelled a current-evidence
reconstruction.

### QA smoke test

An independent Claude agent, read-only: 8 pages (home, `?sys=ru`, the Perm Krai dossier `?r=RU-PER`,
`?sys=us`, `?group=gulf`, `?view=impacts`, `?view=help`, `?compare=us,ca,sa`) at 1440x900 and at
390x844 (device scale 2, touch), one cold load each. Every page returned 200 and reached its ready
state, with 0 console errors or warnings, 0 page errors, 0 responses of 400 or above, 0 failed
requests and no horizontal overflow. Every served data file that carries an `as_of` says
2026-12-02; the pages read "Built 2 Dec 2026". Five screenshots were viewed and render correctly
(local `.logs/i24-prod/qa/`). Performance: §26.

**No finding of this release's checks leaked withheld detail.** The release's open defects were
CI-24-1 / RT24-P1 (a layout check red on CI), RT24-P2 (an older served breach), and RT24-P3 and P4
(lineage label and first-publication stamps). All four, with RT24-P6 and P7, were fixed by the
hotfix below.

### Post-release hotfix (3 December)

Two implementers on `fix/24h-data` and `fix/24h-web` from `08c65e3`, integrated as
`run/24-hotfix-1`; full gate PASS; an independent adversarial review (FAIL: one high, two low,
one medium, one pre-existing); a fix round; full gate PASS again (pytest 2,520 passed and 3
skipped, the real-corpus reconcile guard running rather than skipping; vitest 941; e2e 637 of
637). Squashed onto `main` as `497519f`, then rebuilt on `main` so the payload's lineage mode is
`production`.

| ID | Fix |
|---|---|
| RT24-P2 | `scripts/import_impacts.py` matches a class where its loss reaches users (`CLASS_REACHES`: gas and oil pipelines, oil and LNG terminals, gas processing and upstream production also match `fuel_supply`; a thermal plant matches `district_energy`; the refinery stays matched through its technology). Every run reconciles the whole served corpus, not only new candidates; `served_stale()` and `import_impacts.py --check` fail on any served record the import would withdraw, and the real-corpus guard now runs in a git worktree of the lead's checkout. Under the widened rule three Iran impact records matched held country records: all three were withdrawn, with their uncited link states (224 records and 11 attempts served before, 221 and 11 after). The first implementer judged the third a different event and proposed a `reconcile_distinct` ruling; the lead did not write it, because withdrawal is the fail-closed outcome. Whether to restore it under a ruling is OQ-24-37. `--check` on the lead's real queues: every served record passes |
| RT24-P4 | `scripts/stamp_first_published.py --date 2026-12-02` for the 11 records and 1 attempt first served by `08c65e3`. `impactSummary` says "each row says which" only when every row can. A production-mode payload with a null stamp fails a `repo_hygiene` test, deliberately outside the refresh gate: a missed stamp is a labelling fault and must never withhold a day's data |
| RT24-P3 | `scripts/verify_production.py` gains `check_release`: the served lineage mode must be `production`, and no served impact item may carry a null stamp (counts only). Against `08c65e3` it failed exactly as the red team found |
| RT24-P6 | A test pins Help's 3.3219 to `horizon_to_halflife_factor` and that factor to log2(1 / `reconstitution_residual`). Help still types the number; serving it through `help_facts.json` remains open |
| RT24-P7 | An id the manifest does not list is titled "Unknown system", with no subtitle, and is never named |
| CI-24-1 / RT24-P1 | The local `WIDE_FONT` now widens the monospace stack too (CI's DejaVu Sans Mono is 0.6 em, Consolas 0.55), which reproduces both CI failures here. In Briefing the legend's top follows the header text in its own column; it drops its detail rows before it covers a caveat; the attribution sits beside or above the Briefing buttons, which covered it at every size before; where the map is shorter than the frame needs, the page scrolls. The header gloss and weekly-peak row are hidden in Briefing at every width, and the sector toggle from 641 to 1499 px (OQ-24-38). The e2e matrix covers 390 to 1600 px wide and 593 to 1080 px tall, both fonts, title on and off, stale builds, and samples with `elementFromPoint` that nothing covers the attribution, caveat or source line |

Not changed by the hotfix: RT24-P5 (a record correction, through review); the Analyze view's
change chip running one line into empty space between 640 and 1500 px; the briefing frame's
footer running onto the timeline below about 700 px tall. The release evidence for the hotfix
(CI, `verify_production`, safety sweep) is in [HANDOFF](HANDOFF.md) and the final report.

## 35. Owner decisions

Nothing was decided on the owner's behalf. Every packet is in
[ITERATION_24_OWNER_PACKETS.md](ITERATION_24_OWNER_PACKETS.md), with options and the lead's
recommendation. The standing register (74 items) was triaged: 3 block current work, 25 need the
owner only, 21 can be researched further first, 25 block nothing.

**Blocking current work:** D-36 (whether an event or restored total counts toward the clause-5
floor; holds Wipha); D-35 (methodology re-bases as a batch); M8 (no-widening per rule, routing
between layers, the window, attempts).

**Scored inputs, quantified by replay (decide first):**

| Packet | Question | Lead recommendation |
|---|---|---|
| OQ-24-32 (PV-01, blocker-level) | A theatre strike and its full-reconstitution recovery that their only citation does not support | Withdraw both; attach the recovery evidence to the strike-table event it describes |
| OQ-24-33 (PV-02, RE-04) | Two refinery restarts their sources do not state, filed against the documented partial-restart rule | Re-source, then reclassify |
| OQ-24-34 (RE-03) | The two "fully reconstituted" episodes | Demote one; the other follows OQ-24-32 |
| OQ-24-8, OQ-24-9 (D52-06, D52-07) | Approximate restart dates driving scoring; a day-shaped date with month precision | Precision field plus a day-count check; correct the date |
| OQ-24-13, OQ-24-14 | Recovery-horizon reading; refinery basis inputs | Owner's reading first; decide the three inputs |
| OQ-24-23, OQ-24-24 | Generation vendor rows; confidence v1 host rule | Own run with replays; write the host rule before any relabel |

**Records and sources:** OQ-24-1 (one shared quote, two chains), OQ-24-2 and OQ-24-3 (ids and
names the sources no longer support), OQ-24-4 (naming utilities), OQ-24-5 (D-37 with evidence; the
IESO notices age out around February 2027), OQ-24-6 (app-platform outage), OQ-24-7 (theatre source
types per address), OQ-24-10 (coarse-precision windows), OQ-24-11 (what remains: an `encyclopedia`
role instead of the applied `aggregator` typing, and IESO; see the lead calls below), OQ-24-19
(system operators; areas finer than a province), OQ-24-12 (OE-417 rows as basis 1), OQ-24-15 (link-health deploys),
OQ-24-16 (sources refusing automated access), OQ-24-17 (two US holds), OQ-24-20 (AB-08 territory
zeros; AB-09 map style), OQ-24-21 (Delhi id; accepting two query sets; IN6 holds), OQ-24-31
(nameplate as an effect's number).

**Methods:** OQ-24-25 (ECI run 2: five decisions, including who the outside labellers are),
OQ-24-26 (strict relay enforcement), OQ-24-27 (actor field), OQ-24-28 (cause provenance),
OQ-24-29 (completion search), OQ-24-30 (transmission disclosures, recorded as not pursued).

**Display choices already implemented, reversible:** OQ-24-18 (UX wave: attempt label, Iraq and
Iran wording, impact recovery line, partial-restoration wording, theatre bar, change-mode colours,
phone zoom row, long names, filters), OQ-24-22 (evidence counts, one decimal, fingerprint breadth,
the long first ledger, the incident card, partial spans, method-only evidence moves, AB-14's
ranking, comparison event circles), OQ-24-35 (phone header height; phone Briefing hiding the
sector toggle, the header gloss, the weekly peak row with its UX-07 qualifier and date, and the
zoom buttons; the briefing's coverage line at 640 px; the map's attribution strip; comparison
labels), OQ-24-36 (place-gate
over- and under-reading), OQ-24-38 (the hotfix's Briefing layout: hidden gloss and peak row,
toggle hidden from 641 to 1499 px, scrolling on short screens).

**A withdrawal the owner may reverse:** OQ-24-37 (the third Iran impact record the class-aware
reconcile withdrew; restorable by a `reconcile_distinct` ruling).

**Lead calls the owner may reverse:** D-35 and the Helene re-imports (three records return to held
with one queue edit each); the full-reconstitution count served apart from substantial
restoration (M-01; a merged, labelled figure is the alternative); the XL-01 window of 3 and 30
days; AB-14's reversal of AB-02's ranking display; OQ-24-11's option 1 applied in `24-14` (encyclopedia
citations typed `aggregator`: nine then, fewer now that later re-sourcing removed some; reversed by retyping them through review if the owner
chooses an `encyclopedia` role) and the `operator` typing of Hydro-Québec's and AESO's releases.

**Standing, unchanged:** PR-S (Saudi attack-record placement under an active campaign, Option B
stays), M13 and D-I22-4 (an outside human labeller), M15, P1–P6, I22-USTERR, D-17/18/27, I21-1,
ADJ-1..4 and the rest of the register's owner-only and researchable items (packets §C and §D).

**Raised by the release (3 December), not yet packets:** whether to push a payload-only rebuild on
`main` now to clear the development-copy label and stamp the new records (RT24-P3, RT24-P4) or let
the daily refresh clear the label; the lead's ruling on the two Iran impact records that match a
held country record (RT24-P2); whether a bot commit should enter production history before it is
observed served (the same-day rerun finding, §32); permission to download CI's failure report
artifact (§33).

## 36. Remaining limitations

- Every reviewer is a Claude agent; no outside human reviewed the corpus, the corrections or the
  methodology. Evidence Confidence stays `2.0-draft` and the theatre multiplier stays v1.
- *Completed at release:* the XL-01 breach ended when `08c65e3` deployed (§17). An older one
  (RT24-P2, served since 20 November) ended with the post-release hotfix (§34): the reconcile is
  class-aware and covers the whole served corpus. It rests on the class map in `CLASS_REACHES`; a
  class pairing nobody has listed would still slip past it.
- CI-24-1 (§33) was fixed by the hotfix against a local font that copies CI's character widths, not
  against CI's font itself; the hotfix's own CI run is the proof. The same commit `1136acb` passed
  CI on 30 November and failed on 2 December, so the runner also moved, for a reason not
  established.
- In Briefing, short screens (for example 800x600, 1280x593) now scroll rather than cover a caveat
  or hide the legend; the header gloss and weekly-peak row are hidden there at every width
  (OQ-24-38).
- The first scheduled refresh on the released code had not run when this review was completed; the
  fix for the failed 1 December refresh is shown by the next-day simulation, not yet by production
  (§32). A manual same-day rerun after a bot commit makes one extra commit (§32).
- CI's Python job skipped 78 tests against 30 on 30 November; the skips were not itemised (§29).
- RT24-P5: a same-day restoration without `date_end` (and about 15 similar records unchecked).
  RT24-P6 is pinned by a test, not served: Help still types the factor.
- The Gulf overview no longer jumps, but becomes usable 89 to 172 ms later (§26).
- OQ-24-32 (a theatre strike and recovery its citation does not support) and OQ-24-33 (two
  restarts filed against the documented rule) ship as served before this iteration, pending the
  owner; their replays are in the packets.
- Three records stay held (Wipha, Milton, Keystone Kansas), five India events and three Canadian
  grid records wait on rulings; until then the affected episodes are incomplete and the research
  logs say so.
- 52 country and 18 impact citations have no link state yet; the weekly workflow has not run on
  GitHub.
- 54 non-English impact citations have no original-language title; 21 country records carry a
  figure in prose with no structured figure; the theatre records no per-citation date, role,
  language or opened flag.
- The impact research log states coverage in free text, not lanes.
- Origin grouping is mis-typed for about 1 source in 10 in the typing sample; strict relay
  enforcement waits on OQ-24-26.
- Real screen readers, real touch hardware, Firefox and Safari were not tested; several phone
  sizes and pages do not run in the wide font (§24).
- The phone theatre header is taller (OQ-24-35); the map library's chunk is over 500 kB.
- `actions/checkout`, `actions/setup-node` and `actions/upload-artifact` are still on v4 and
  `actions/setup-python` on v5 (the Node 20 deprecation notice of iteration 23, repeated on the
  release's CI run).
- Saudi Arabia keeps region and facility on attack records under an active campaign (PR-S).

## 37. Recommended iteration 25

**Release follow-ups first, each on its own run branch (none needs a new rule):**

- Confirm the first scheduled refresh on the hotfixed code succeeded (`gh run list --workflow
  refresh.yml --limit 1`) and that its CI run is green; `scripts/verify_production.py --live`
  passes its release check.
- *Done in the post-release hotfix (§34):* CI-24-1 / RT24-P1, RT24-P2, RT24-P3, RT24-P4, RT24-P6
  (as a test), RT24-P7.
- Itemise CI's Python skips (`-rs`) and explain the rise from 30 to 78.
- RT24-P5, serving Help's factor through `help_facts.json`, and the two optional sweep fixes
  (§34), as small runs.

**Then the iteration's own work:**

1. Owner decisions on the scored-input packets first: OQ-24-32, OQ-24-33, OQ-24-34, then D-36,
   OQ-24-17 and OQ-24-14; then the method packets that block a field (OQ-24-28, OQ-24-29).
2. An Evidence Confidence calibration run with at least three human labellers, one from outside the
   build (OQ-24-25). Not a Claude agent.
3. Strict relay re-check of every High impact record if OQ-24-26 is accepted.
4. The first GitHub run of the link-health workflow, then a link state for every published citation.
5. Resume Canada CU1 and CL1 as declared; CG3 and L1 only after their rulings; the lane model for
   the impact research log if the owner agrees.
6. A real-device and screen-reader accessibility pass; the wide font on the remaining phone checks.
7. Move the CI actions off the deprecated Node 20 majors.
8. No new country. Country measures are the one change of direction: on 2 December 2026, after
   this iteration's work closed, the owner asked for indices to be built outside the theatre. A
   provisional design (`docs/ITERATION_25_COUNTRY_INDICES_DESIGN.md` on branch
   `design/25-country-indices`) and implementation branches (`feat/25-*`) exist; none is part of
   this release. The design reads the instruction as approving the direction, not as ratifying the
   `GLOBAL_METHODOLOGY.md` §8 decisions the measures need; it takes those provisionally (its §9) and
   holds every value behind a ratification gate in code. Its bottom line: no country composite; one
   EXPERIMENTAL United States refining measure; no measure for any Gulf system; no kinetic,
   sabotage or cyber record in any numerator. Until the owner ratifies, the "no country score" rule
   stands as written in CLAUDE.md.

The ChatGPT handoff for planning that sprint is [CHATGPT_HANDOFF_24.md](CHATGPT_HANDOFF_24.md).
