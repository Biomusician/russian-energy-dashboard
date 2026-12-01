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
| Branch | `iteration-24`, from `run/01-durable-checks` (`dd970cf`), which is `origin/main` `1136acb` plus run 1 (the gate and checks in the repo). Run 1 is not merged to `main`; this branch carries it |
| origin/main at start | `1136acb` (daily refresh 2026-11-30, ESDI 4.99, 184 events) |
| Production at start | `1136acb`, verified 2026-11-30 with `scripts/verify_production.py --live`: 72/72 data files, 31/31 index and assets identical, 5/5 private paths 404 |
| Moving main | Daily refresh commits land on `main`; do not merge them during feature work. Before release: fetch, merge, COMMIT the merge, then rebuild (iteration-23 lesson, review §27) |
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
| 1 | Held-record re-sourcing (US; CA/CN + two relays); recovery-horizon study; refinery-basis study; research coverage matrix | running (5 agents) |
| 1b | Audits (absence, dates, cross-layer, duplicates, source roles, origins), owner-decision triage, UX red team on production, UX/perf baseline | next |

## Completed

- Run 1 (branch `run/01-durable-checks`): `scripts/gate.py`, `verify_production.py`, `safety_scan.py`, CLAUDE.md Commands; full gate PASS 2026-11-30 (pytest 2,133 passed / 2 skipped; tsc; vitest 726; build; Playwright 564/564).
- `scripts/data_quality_audit.py` + tests; baseline above.

## Pending (in priority order)

1. Wave-1 results → blind three-role review of re-sourced records → import.
2. Wave 1b audits and UX baseline.
3. Link-health refresh of every published citation, theatre included.
4. Research lanes from the coverage matrix (top of its ranked queue).
5. Effects and recovery evidence passes; denominator and horizon studies to owner memos.
6. UI wave from UX findings; Help; mobile/a11y; performance.
7. Red teams; release.

## Blockers

None.

## Owner decisions

Standing and new decisions are not decided here. Triage (BLOCKS / DOES NOT BLOCK / CAN BE RESEARCHED
/ OWNER ONLY) is a wave-1b task; result goes here.

## Data changes awaiting review

None yet.

## Tests run

- 2026-11-30: full gate PASS on `dd970cf` (see Completed).
- 2026-11-30: `tests/test_data_quality_audit.py` 7 passed.

## Next exact action

Commit this file and the audit tool; launch wave 1b (workflow); integrate wave-1 results as they
arrive (read `data/candidates/i24/<lane>/REPORT.md`).
