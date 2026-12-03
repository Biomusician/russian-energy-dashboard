# Iteration 24 working state (durable campaign ledger)

Theme: data fidelity, evidence depth, research completeness, product maturity. Directive: the
owner's iteration-24 brief (multi-day). No new country, no new score, no scoring or inclusion change
without an owner decision. A fresh session resumes from CLAUDE.md, docs/HANDOFF.md and this file.

This file is committed: it carries counts, published ids and process facts only. Queue content,
held-facility detail, reviewer rationale and agent rosters live in `data/candidates/i24/`
(gitignored; `LOCAL_STATE.md` there).

## Git

| | |
|---|---|
| Branch | `iteration-24`, from `run/01-durable-checks` (`dd970cf`), which is `origin/main` `1136acb` plus run 1 (the gate and checks in the repo). Run 1 was not on `main` at the start; this branch carried it, and the release's fast-forward to `08c65e3` put it there |
| origin/main at start | `1136acb` (daily refresh 2026-11-30, ESDI 4.99, 184 events) |
| Production at start | `1136acb`, verified 2026-11-30 with `scripts/verify_production.py --live`: 72/72 data files, 31/31 index and assets identical, 5/5 private paths 404 |
| Moving main | Daily refresh commits land on `main`; do not merge them during feature work. Before release: fetch, merge, COMMIT the merge, then rebuild (iteration-23 lesson, review §27) |
| Released | `08c65e3`, pushed to `main` as a fast-forward from `1136acb` (no merge needed); deployed 2026-12-03 00:48 UTC. The payload was built on `iteration-24`, so production reads as a development copy until the first refresh on `main` (RT24-P3, review §31) |
| Worktrees | 28 stale `.claude/worktrees/agent-*` from iterations 21–23 exist; untouched (not this campaign's; may hold work) |

## Commands

The gate and every check: CLAUDE.md, "Commands". New this iteration: `scripts/data_quality_audit.py`
(work queue, never a score; writes `reports/data_quality.json`, gitignored).

## Baseline (2026-11-30, before any iteration-24 change)

Data, from `scripts/data_quality_audit.py` (local copy `reports/baseline_2026-11-30.json`):

| Corpus | Measure | Baseline |
|---|---|---|
| Theatre | events / citations | 184 / 218 |
| Theatre | per-citation date, role, language, opened | not recorded in the data model |
| Theatre | events with at most one origin domain (domain proxy) | 161 |
| Theatre | events citing a bare home page | 5 |
| Theatre | events with a capacity figure / figure only in notes | 0 / 4 |
| Theatre | recovery rows (by kind: 13 kinds) / events with one | 23 / 10 |
| Theatre | citations ever link-checked | 0 of 218 |
| Country systems (13) | records / citations | 165 / 323 |
| Country systems | undated citations / without role | 52 / 0 |
| Country systems | opened true / false / not recorded | 235 / 5 / 83 |
| Country systems | records with at most one origin (domain/wire proxy) | 92 |
| Country systems | records citing a discovery aid | 10 |
| Country systems | figure in prose, no structured figure (review targets) | 21 |
| Country systems | recovery: evidence found / not yet researched / researched, none / withheld | 113 / 33 / 13 / 6 |
| Country systems | links reachable / redirected / blocked / dead / error (checked 2026-11-12) | 303 / 1 / 8 / 3 / 8 |
| Impact layer | disruptions / attempts / countries | 213 / 11 / 72 |
| Impact layer | citations / undated / opened false | 580 / 3 / 48 |
| Impact layer | single-origin records (served origin count ≤ 1) | 90 |
| Impact layer | non-English citations / without original title / without English title | 89 / 54 / 54 |
| Impact layer | citations with origin metadata | 203 |
| Impact layer | social citations by tier S1 / S2 / S4 | 9 / 42 / 3 |
| Impact layer | effect quantified / described | 114 / 110 |
| Impact layer | with attribution / disputed / AI involvement | 38 / 7 / 0 |
| Impact layer | links reachable / redirected / blocked / dead / error (checked 2026-11-20) | 475 / 46 / 52 / 4 / 3 |
| Held (iteration 23) | US / CA / CN, awaiting re-source or owner | 8 / 1 / 1 |
| Research logs | lanes stopped by the search limit (all systems) | 51 |

Findings already visible in the baseline (to work, not yet fixed):
- No theatre citation has ever been link-checked.
- The impact layer's research log records family status in free text (about 50 distinct phrasings),
  not the controlled execution/source-window vocabulary the country systems use.
- 83 country citations do not record whether they were opened (pre-iteration-16 lanes).

UX baseline: pending (wave 1b).

## Waves

| Wave | Work | State |
|---|---|---|
| 1 | Held-record re-sourcing (US; CA/CN + two relays); recovery-horizon study; refinery-basis study; research coverage matrix | done |
| 1b | Audits (absence, dates, cross-layer, duplicates, source roles, origins), owner-decision triage, UX red team on production, UX/perf baseline | returned; fixes in progress (24-07, 24-08) |
| Tooling | `scripts/source_claim_audit.py`, `.github/workflows/link-health.yml` + `scripts/link_health_guard.py` (worktree, independently reviewed, merged `8c6e7d1`, review defect fixed `d7a27cf`) | done; workflow not yet run on GitHub |
| Review24 | Blind three-role review of the 9 re-sourced holds; reconcile; confirm; correction round for 2; import (`931904f`) | done |
| Research A | Seven low-search lanes from the coverage queue (CERT archives Asia/Middle East, OE-417 + 8-K cyber, water/health archives, the 3 remaining US encyclopedia holds, Oman documents OM1/OM2, Canada CG3) | done: 12 of 13 impact candidates published (`24-09`), 3 US holds published (`24-11`), 3 Canada grid candidates wait on D-37 (OQ-24-5), Oman log updates pending; 14 searches |

## Completed

- `24-02` (`931904f`): the 8 US and 1 Canadian iteration-23 holds re-sourced to primary sources, blind-reviewed by three roles, confirmed, published again (US 111 → 119 records, CA 27 → 28). Seven carry corrected figures or text (Helene peaks now DOE's; Francine oil 38.56% and gas 48.77%; Washington's unsourced 650,000 removed; Fern TN TEMA 309,000). China's Wipha record stays held (owner D-36).
- `24-05a` (`9d7c4bf`): the recovery lifecycle no longer serves a day count from a month-precision date or one the curator declined (two wrong served durations, found by the recovery-horizon study).
- `24-06a` (`a228597`): two refineries sharing a display name no longer depend on article order (TANECO/TAIF Nizhnekamsk); denominator unchanged.
- `24-03a`/`24-03b`: theatre link checks; source-claim audit; weekly link-health workflow.
- `24-07` (`6ec3524`): XL-01, a no-widening breach. The Canada queue rejected Nova Scotia Power's 2025 ransomware (no operational effect, cyber threshold); the impact layer published it as an attempt on 2026-11-20 because its date (detection, 25 Apr) was three days from the queue's (disclosure, 28 Apr) and the reconcile looked one day either side. Reconcile window now 3 days, 30 when both records are cyber; the record is withdrawn (published impact records 224 → 223); a withdrawal now prunes its link states. Two false matches from the wider window ruled distinct by the lead with reasons (local file). First theatre link check: 152 addresses, 120 reachable / 29 blocked / 3 dead.
- `24-09` (`4f14db8`): 12 impact records from wave A (8 UK water, 2 OE-417 control-centre cyber rows, Bermuda government IT, 1 US water attempt); 14 lane-note entries rewritten as process facts.
- `24-10` (`e315468`): SR-02, theatre source types no longer paired with addresses by position; record-level `source_types`.
- `24-11` (`deb84fa`): the last three US encyclopedia-era holds (iteration 20) published again after blind review, confirmation and a one-field correction round (US 119 → 122).
- `24-12` (`dd8713d`): ten published impact records corrected after a three-role correction round (7 translations, 3 origin groupings; evidence category moves: 2 down, 1 up); the import refuses a correction to a non-schema source field.
- Owner packets: `docs/ITERATION_24_OWNER_PACKETS.md` (`6eaa6fc`; OQ-24-17 added with 24-14).
- `24-13` (`6e1c73c`): SR-04, the Urengoy theatre record cites the AP article, not AP's home page.
- `24-14` (`1a13c7b`): SR-08/09 source roles through review; six quotes made verbatim; Milton FL and Keystone Kansas held (OQ-24-17; US 122 → 120); `aggregator` is its own family; country link file pruned on import.
- `24-15` (`ceb5731`): XL-05 mutation anchor; strict holds lifted by re-sourcing allowed in the test.
- `24-16` (`710e2d7`): absence semantics merged (AB-01..07, 10-12): "not measured", never a bare 0; index byte-identical.
- `24-17` (merge + `5438d5f`): coverage pages and research-log corrections (dated notes, one evidence standard for six Gulf lanes; pages tested against the logs).
- `24-08` (`e236103`): What's New said "regional context revised" on every daily refresh since 2026-11-23 (it compared the growing `age_days`); it never saw attempts at all (so 24-07's withdrawal was silent until fixed); a month-shaped impact end date ended at its start month in three readers.
- `24-18` (`09c3a4c`): mutation campaign grows by 23 I24 mutants, one per iteration-24 guard; all
  caught, each by the test that names the guarded behaviour (campaign now 1,053 mutants). Three
  guards that no test exercised gained tests first. An independent check found I24-19 unfaithful
  (it scored the excluded sector instead of restoring the old zero row); it was rewritten.
- `24-19` (`784c3ef` and its two parent merges): UX wave from the production red team. There were
  three areas, each implemented in a worktree, reviewed blind and given a fix round.
  - **Area A**
    - UX-01: a Wikipedia page re-read with unchanged tables is time decay in both What's New and
      the ledger. The fingerprint now hashes what the build parsed, with a `basis` marker, so the
      first build after the change says "fingerprints cannot be compared" once.
    - UX-02: attempt relabel (wording only).
    - UX-03: "kinetic-attack or physical-sabotage" in every abstraction disclosure.
    - UX-04: "publishers (independence not reviewed)", not "originating statements".
    - UX-05: recovery wording claims only what the record holds.
    - UX-13: evidence-confidence caps are stated.
  - **Area B**
    - UX-06 (theatre): Copy view link, and a copy link inside the open "Why this number?" panel.
    - UX-07: the phone peak keeps its qualifier.
    - UX-09: index changes are drawn neutral everywhere.
    - UX-10: the recovery assumption is named as a half-life, served as
      `declared_refinery_half_life_days` 45.2.
  - **Area C**
    - UX-06: impact-record links.
    - UX-08, 11, 12, 15: country-page summaries and pointers.
    - UX-14: Compare shows no sourcing figures.
    - UX-16: full country names; the phone home map is framed below the zoom row.
    - Gulf CLS: the overview is revealed at once.
  - **Merge:** conflicts were resolved by combining both sides (D52-09 year-shaped end kept;
    Compare takes area C's rule in area A's vocabulary).
  - **Rebuild:** ESDI is 4.91, unchanged. Owner questions are in OQ-24-18.
- `24-19d` (`ee453a8`): payload rebuilt after the UX merges. FULL GATE PASS on it: pytest 2,232
  passed and 2 skipped; vitest 789; e2e 591/591 (31m40s).
- `24-20` (`9327f12`): four country records re-sourced off discovery aids, and the Bermuda impact
  correction.
  - **The four country records** were blind-reviewed by three roles and confirmed; the Ontario
    summary went through one correction round.
    - **Quebec derecho:**
      - Recovery and peak now come from Hydro-Québec's own post-event account.
      - The hazard is now "Ontario-Quebec derecho (2022)", named by ECCC and Western's Northern
        Tornadoes Project. Both derecho records and their episode carry it.
    - **Holiday storm:** the Hydro-Québec release now cites its readable address.
    - **Isaias:**
      - IndexBox is typed as an aggregator.
      - Effect and recovery now come from the federal regulator's daily releases.
  - **Bermuda (DF-01):** the House-sitting clause stated one of two accounts in its source as
    settled. The impact import was dry-run before the real run: 235 imported, none withdrawn.
- `24-22` (`25b7cdb`): the four country lanes stopped by the search limit were resumed as declared,
  25 searches in all: CA CR1 1, US R1 1, IN IN4 5 and IN IN6 18 (each lane's `lane_log.json`).
  Corrected 2 December 2026: this line and the commit message first said 29, an addition error.
  - Logged as a systematic resumption pass per country, inside the iteration-18 window, with every
    other lane carried forward.
  - CR1, R1 and IN6 now read "Planned searches run"; IN4 reads "Partly searched".
  - Two India records were published after blind review: the Assam storm and the north Delhi
    outage (held since iteration 18). Five holds wait on standing questions (OQ-24-21).
  - The compare count-guard test was fixed: it had matched dates and decimals.
- Pre-release red teams (data, UX, safety, methodology; every finding independently verified): 22
  findings survived and 1 was refuted; none is a blocker or a leak. Being fixed in `24-21`; owner
  items in OQ-24-20.
- `24-24`: AB-14 merged after independent review and one fix round.
  - **Rule:** a null or missing index value is never drawn, ranked or printed as 0.
  - **Where it applies:** the map fill and hover, the rankings, the dossier, Compare, the tray, the
    briefing, the timeline and the sparklines.
  - **Map fill:** a region with no value takes the world map's no-data grey. The legend key for it
    appears only when such a region is on screen.
  - **Intensity ranking:** the three null-composite regions (Belgorod, Kostroma, Oryol) are now
    named under the list, unranked, instead of being ranked last as "not measured". This reverses
    AB-02's display; the owner may reverse it (OQ-24-22).
  - **Test dependency:** `@maplibre/maplibre-gl-style-spec` is now declared as a pinned dev
    dependency, because the regression test evaluates the real fill expression.
  - **Payload:** none changed; this is a web-only fix.
- Studies, eight in all (`24-25`, local reports in `data/candidates/i24/studies/`):
  - **Owner packets:** OQ-24-23..30.
  - **Correction candidates:** sent to review.
    - Impact layer: correction round 3, ST-01..04.
    - Country systems: blind packets role3_us and role3_ca.
  - **Code and doc follow-ups** (in review):
    - the two-dates parser warning;
    - protection for ECI calibration run 1;
    - the generation-audit doc facts;
    - the METHODOLOGY transmission sentence;
    - the ECI plan's §6.7.
- AB-14 neighbours (`fix/24-ab14-adjacent`, merged): global-layer nulls are no longer read as 0.
  - A null national production makes the monitored-production share "not known".
  - An unreported fuel's mix share is unknown, not 0%. Afghanistan's gas now reads "no data".
  - The confidence chip says what is absent, never why.
  - A two-date comparison sets the theatre map's surface, whatever the Choropleth choice.
- Briefing export (`1737379`): the export describes the surface the map draws. In a comparison it
  dates its event circles.
- `24-26`: impact correction round 3 (Sri Lanka, Suisun City, Qulliq, Romania).
  - Sri Lanka 2025 and Suisun City move from High to Moderate.
- `24-27`: four country recovery corrections from the completion pilot (US 3, CA 1). No recovery kind
  changed.
- `24-28`: the payload is rebuilt; the two-dates parser warning is served.
- `24-29`: the theatre effect evidence pass (directive §32–36), 24 source-stated effects.
  - Scope: 166 embargo-cleared incidents, using existing citations only.
  - Only effects reported within 7 days of the strike were recorded.
  - Each row was checked blind by an evidence role and a safety role.
  - Events with a reported effect: 14 → 36. The index is unchanged.
- Remaining red teams (provenance, recovery and effect, multilingual, analyst, test architecture): 52
  findings, each independently verified.
  - TA-01 (`dddfc3e`): the suite was red after the AB-14-adjacent merge. The F13 mutants were
    re-anchored and their test follows the new wording.
  - Record corrections:
    - `24-30a`: impact round 4 (Calgary feeder main, two Ukrainian glosses, Vanuatu);
    - `24-30b`: four country source corrections (Keystone, Par Pacific, Numaligarh, Sichuan).
  - Owner packets: OQ-24-31..34, each quantified by a pipeline replay.
  - The lead-safe code fixes are in four review branches (`fix/24-rt2-*`).
- Earlier studies (local reports in `data/candidates/i24/`): recovery horizon (no class has enough completed cases to estimate a horizon; M1's 150-vs-47 compares a single-facility reading with a fleet-survival reading); refinery basis (a uniform basis covers 10 of 34 refineries only; Afipsky conversion artifact and TANECO stale vintage are scored inputs → owner); coverage matrix (87 lanes, ranked 78-item queue, 14 doc/log inconsistencies).

- Run 1 (branch `run/01-durable-checks`): `scripts/gate.py`, `verify_production.py`, `safety_scan.py`, CLAUDE.md Commands; full gate PASS 2026-11-30 (pytest 2,133 passed / 2 skipped; tsc; vitest 726; build; Playwright 564/564).
- `scripts/data_quality_audit.py` + tests; baseline above.

## Pending (in priority order)

Status on 2 December 2026: items 1 to 4 are done (merges `0c216c9`, `828e70b`, the effect pass
`24-29` and the second red-team round `24-30a`, `24-30b`, `24-31` with the `fix/24-rt2-*` merges).
Item 5, the release, is done: `08c65e3`, deployed 3 December 00:48 UTC (Next exact action).

1. AB-14's adjacent items, in review:
   - three global-layer `?? 0` coercions (NationalContext, the context mix share, the
     ConfidenceChip "0 points");
   - the A/B change-metric map paint.
2. Study follow-ups in review: impact correction round 3, the role3 country packets, and the
   code/doc branch. Then import, rebuild, full gate.
3. Effect evidence pass (historical, policy-compliant, existing citations first) and a recovery
   completion pass if the pilot shows it pays.
4. Remaining targeted red teams: provenance, recovery, effect, multilingual, analyst, test
   architecture.
5. Release freeze, then release (Next exact action).

## Blockers

None.

## Owner decisions

Standing and new decisions are not decided here. Triage (BLOCKS / DOES NOT BLOCK / CAN BE RESEARCHED
/ OWNER ONLY) is a wave-1b task; result goes here.

## Data changes awaiting review

From the source-role review (SR-08/09), reviewer notes not applied in that pass:
- `ca-2022-05-21-derecho-quebec`: its partial-restoration figures rest only on the encyclopedia (now
  typed a discovery aid): re-source or hold the recovery claim.
- Episode `ca-2022-05-derecho`: its named-hazard basis is the encyclopedia's article title; re-base
  on a primary or media source.
- `us` Hurricane Isaias Gulf shut-in record: IndexBox typed `industry`, but the build treats it as a
  discovery aid; retype `aggregator` through review.
- `ca-2022-12-23-holiday-storm-quebec`: the Hydro-Québec release returns only a newsroom shell
  (re-check; no figure depends on it).

- Japan port-ransomware impact record: done in `24-12` (its three citations share one origin, the
  association's notices).
- AB-14 (absence audit): done in `24-24`.
- Iranian water impact record: owner question OQ-24-1 first (should one shared official quote merge two otherwise independent reporting chains under publisher joining?).

## Lead calls the owner may reverse

- **D-35 and the Helene re-imports (24-02).** Triage flagged D-35 (re-basing Helene GA/NC/FL and
  Milton) as blocking the three Helene records published again in `931904f`. Checked against the
  pre-hold file: all three keep threshold clause 5, unchanged; only the figure changed, from an
  estimate or an unsourced value (about 1.28M; at least 879k; about 1.69M) to DOE's first-party
  at-one-time peak (1,100,015; 1,004,273; 1,323,821), each through three blind roles. The lead
  treats this as a stricter figure correction inside the existing clause, not the clause re-base
  D-35 asks about. Milton was not touched. If the owner reads D-35 as covering any change to these
  records, the three revert to held with one queue edit each.
- **Full-reconstitution count (24-21, M-01).** The theatre's "Full reconstitutions observed"
  served 10. It counted 8 substantially restored episodes as full, while the curated data has 2
  full reconstitutions. The count now holds only fully reconstituted episodes, and substantially
  restored episodes are served as their own count. This is a display correction, not a scoring
  change: the index is byte-identical. The owner may prefer one merged figure, labelled
  "substantial or full restoration reported".
- **XL-01 window (24-07).** Three days, thirty for a cyber pair, chosen by the lead; the rule says
  "no override", so a wider net (more refusals the lead must answer) was preferred to a narrower one.

## Owner questions raised so far (packets to follow)

OQ-24-1 shared-quote origin merge (Iran water); Fern Tennessee id date (01-24 vs reviewed 01-25); Fern episode name ("23-27 January" unsourced); Washington record naming its utilities vs "one county utility"; Wipha (D-36); the reading of the recovery horizon (single facility vs fleet survival) before M1 option 2; refinery Afipsky 6.25 Mt native, TANECO stale vintage, a condensate rule; the weekly link-health commit: dispatch a rebuild or wait for the daily refresh; IN1/IN2/IN7/SA4 and four US agencies refusing automated access (a person in a browser, or re-declare).

## Process lesson (for HANDOFF)

Dry-run an import after changing what it refuses. In `24-12` a stricter path check was run for real
first; it withdrew 12 records and re-imported them as new, resetting their first-publication stamps,
which the import cannot recover. The stamps were restored from git.

Run the quick gate after every merge, before the next one. Twice in this iteration a reviewed
branch was merged with every one of its own checks green, yet the tree was red. In both cases the
branch had changed a line that a mutation elsewhere anchors on (H-M3 and F13).

A code change can move a mutation anchor. `24-23` changed one line in `run.py` that mutant H-M3
anchors on, and the quick gate caught it through the two anchor tests, not the change's own test.
Fixed in `c05c997`. After touching pipeline code, run
`pytest tests/test_iteration19.py -k anchor` before committing.

A record held at the confirmation round leaves its episode (`apply_reviews --confirm`); a later correction round that accepts it does not put it back. Re-add the episode membership explicitly (this pass: Florida Helene).

## Tests run

- 2026-12-03 (UTC), the release, `08c65e3`:
  - CI run 47006246365 on the push: **FAILURE**. `python` (bundler required) 2,429 passed / 78
    skipped; `frontend` (typecheck, vitest 940, build) passed; e2e shard 1 333 passed / 3 skipped;
    e2e shard 2 273 passed / 2 failed: `theatre-ux.e2e.ts:304` at 700x900 and at 1024x768 in the wide
    font, "the footer caveats sit on the legend", the same on retry (CI-24-1, review §33).
  - `scripts/verify_production.py 08c65e3`: data 72/72 identical, index and assets 32/32
    identical, private 5/5 return 404, VERIFY PASS (`.logs/verify-prod.log`). GitHub deployment
    8242926002 (Production) `success` at 00:48:28 UTC.
  - `scripts/safety_scan.py` on the served bytes: 25 hits, 0 blockers; adjudicated by id in review
    §34 (`.logs/safety-scan.log`).
  - Production red team (RT24-P1..P7) and QA smoke test (16 page loads, 0 console errors, 0
    failed requests); performance after-measurement, 108 loads (review §26; local
    `.logs/i24-prod/`).
- 2026-12-02: next-day simulation (fresh clone, `main` at `08c65e3`, raw cache copied, clock shim
  2026-12-03): `pipeline.run` exit 0; ESDI 4.83 (as of 2026-12-02) → 4.75 (as of 2026-12-03), 184
  events both days; the refresh's Test step exit 0; `ci_data_changed` exit 0 (change);
  `staging_paths` and `verify_staged` pass; commit made, tree clean. A same-day rerun after the bot
  commit reports a change again (review §32).
- 2026-12-02: quick gate PASS on `08c65e3`, after the docs merge: pytest 2,505 passed / 2 skipped;
  typecheck; vitest 940 (`.logs/gate-quick.log`).
- 2026-12-02: complete mutation campaign on `b860564`: 1,186 attempted, 1,186 caught, 0 survived,
  0 invalid anchors, 0 errored, 0 baselines not green (`.logs/mutation-full.log`).
- 2026-12-02: FULL GATE PASS on `b860564`, the release's code: pytest 2,505 passed / 2 skipped;
  typecheck; vitest 940; build-tsc; build; Playwright 611/611 (17m13s); 23m54s in all
  (`.logs/gate-full.log`).
- 2026-12-02: FULL GATE PASS run after `2f59696` (main checkout, `.logs/gate-full.log`, finished
  07:48 UTC): pytest 2,505 passed / 2 skipped; typecheck; vitest 940; build-tsc; build; Playwright
  611/611 (17.7 min); 25m17s in all.
- 2026-12-01: quick gate PASS on `6e4b494`: pytest 2,289 passed / 2 skipped; typecheck; vitest 903.
- 2026-12-01: FULL GATE PASS on the merged UX wave (`24-19d`, `ee453a8`): pytest 2,232 passed / 2
  skipped; typecheck; vitest 789; build-tsc; build; Playwright 591/591 (31m40s).
- 2026-12-01: quick gate PASS on `24-20` and on `24-22` (after two test fixes: a held-wording
  research-log phrase, and the compare count guard matching a date and a decimal).
- 2026-12-01: FULL GATE PASS on `5438d5f` (after 24-16/24-17): pytest 2,213 passed / 2 skipped;
  typecheck; vitest 754; build-tsc; build; Playwright 564/564 (27m47s).
- 2026-11-30: full gate PASS on `dd970cf` (see Completed).

## Daily checkpoint: 2026-12-01 (directive §113)

- **DONE TODAY:**
  - 24-07 to 24-23: XL-01; What's New context and attempts; wave-A impact records; SR-02, SR-04 and
    SR-08/09; absence semantics; coverage docs;
  - 23 I24 mutants;
  - the UX wave (UX-01..16, Gulf layout shift);
  - re-sourcing off discovery aids;
  - the resumed lanes (CR1, R1, IN4, IN6);
  - the red-team fix wave (22 findings);
  - the gate's two-letter native-name check;
  - the build-clock fix for production's failed 1 December refresh.
- **DATA CHANGED:**
  - country records re-sourced or corrected: US 11 plus 5 source-role or quote corrections, CA 6;
  - impact records added: 12; impact records corrected: 11;
  - a theatre citation replaced (Urengoy); source roles retyped.
- **RECORDS HELD:** Milton FL and Keystone Kansas (OQ-24-17); five India IN6 events (OQ-24-21).
- **RECORDS RESTORED:** 11 US, 1 CA (re-sourced holds) and the north Delhi outage; new: the Assam
  storm.
- **SOURCES ADDED:** first-party releases from DOE, BSEE/MMA, state agencies, Hydro-Québec, ECCC,
  NRCan and others (per record in `review_edits.json`).
- **RESEARCH LANES ADVANCED:**
  - CA CR1, US R1 and IN IN6: partial (stopped by the search limit) → planned searches run;
  - IN IN4: 0/5 → 5/5 queries, still partial.
- **UI CHANGED:** the UX wave (24-19) and the red-team fixes (24-21); see Completed.
- **TESTS:** see Tests run.
- **MUTANTS:** 1,068 in the campaign (I24 23 and I24RT-WN 15, all caught when run); the full
  campaign is not yet rerun.
- **RED-TEAM FINDINGS:** 22 verified pre-release findings, all fixed; production red team UX-01..16
  fixed.
- **OWNER QUESTIONS:** OQ-24-1 to OQ-24-30 (`docs/ITERATION_24_OWNER_PACKETS.md`).
- **NEXT FIRST ACTION:** see below.

## Next exact action

**Done.** Iteration 24 is released. Every step below is complete; the evidence:

- Step 4, the release. `origin/main` had not moved (`1136acb`, an ancestor, checked by a fetch
  immediately before the push), so no merge was made. Release `08c65e3` (`b860564`, the search blur
  fix cherry-picked from `14f1a90`, plus the merge of `docs/24-release-3`) was pushed to `main` as a
  fast-forward `1136acb..08c65e3`. Next-day simulation, full gate, complete mutation campaign, CI,
  `verify_production`, safety sweep, production red team, QA and performance after-measurement:
  see Tests run (2026-12-02 and 2026-12-03) and review §26, §29 to §34.
- Step 5. The review's release sections are filled and its in-progress marker removed; the three
  `current-iteration` markers read 24; HANDOFF says released (branch `docs/24-release-final`).
- Step 6. `docs/CHATGPT_HANDOFF_24.md` §3–§4 say released.

Open after the release, not part of this ledger's work (review §37): CI-24-1 (CI red on two
Briefing checks), RT24-P2 (an older served no-widening breach), RT24-P3 and RT24-P4 (development-copy
label, null first-publication stamps), and observing the first scheduled refresh on the released
code.

The plan as it stood before the release:

1. Merge the AB-14 adjacent branch and the studies follow-up branch after review.
2. Finish the study correction candidates:
   - impact: lead file, then dry-run import, then import;
   - country: merge, reconcile, apply, confirm, import.
   Then rebuild, commit the payload, full gate.
3. Effect pass and remaining red teams, then freeze.
4. Release: fetch and merge `origin/main` (unmoved since `1136acb`: production's 1 December refresh
   failed, see `24-23`), commit the merge, rebuild, next-day simulation, full gate plus the full
   mutation campaign, push, CI, `verify_production --live`, `safety_scan`, production red team,
   perf after-measurement on production.
5. `docs/ITERATION_24_REVIEW.md` (§0–37), HANDOFF, final reports (§143–148).
6. The ChatGPT handoff for the next sprint is written (`docs/CHATGPT_HANDOFF_24.md`); refresh its
   §3–§4 after the release.
