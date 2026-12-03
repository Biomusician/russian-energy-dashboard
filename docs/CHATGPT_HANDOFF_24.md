# Handoff to ChatGPT: after iteration 24, plan the next sprint (improvement, features, UI)

This is a working brief for a ChatGPT conversation that plans the next Claude Code sprint on the
Energy Disruption Monitor. It is self-contained: read it all before starting. It replaces
[CHATGPT_HANDOFF_22.md](CHATGPT_HANDOFF_22.md), which stays as the record of that pass.

Claude Code owns the repository, the machine, the builds and every release step. ChatGPT's part is
planning, red-teaming, research design and drafting. Return work in the formats in §7 so Claude Code
can apply it through the project's own gates.

**The main deliverable is the next directive for Claude Code (§6, P1).** The owner wants that sprint
to cover three tracks together:

- another improvement run on data fidelity;
- feature development;
- UI improvement.

**This brief is dated 1 December 2026, before iteration 24's release; §3 and §4 were refreshed
after the release (3 December 2026, UTC).** Where they differ from this brief, these files win:

- `docs/HANDOFF.md`
- `docs/ITERATION_24_REVIEW.md`
- `docs/CURRENT_STATE.md` (the build regenerates it)

## 1. What the project is (one paragraph)

The project is an open-source-only dashboard of publicly reported disruption to energy and essential
civilian infrastructure. Its main product is calibrated honesty about what is and is not known:

- it never presents an estimate as an observation;
- it keeps "unknown", "not applicable" and "not yet researched" distinct;
- it states its own coverage.

**Thirteen monitored systems.**

- **One theatre**: Belarus, western Russia and the Siberian Federal District, with Crimea as a
  separately identified occupied unit. It has the only score, the Monitored-Area ESDI, an exposure
  index (not a loss estimate).
- **Twelve country systems with no score**: Bahrain, Canada, China, India, Iran, Iraq, Kuwait, Oman,
  Qatar, Saudi Arabia, the UAE and the United States.

**A separate, never-scored impact layer** holds cyber, technical, natural-hazard and
civilian-service records from any country. It comes with an evidence-confidence method (2.0-draft)
and one artifact of aggregate, dated Gulf regional context.

**The home is a world map** used for navigation only, never severity. Teaching lives in the Help
Center (`?view=help`), whose live values come from `global/help_facts.json`.

## 2. The hard limits (binding on everything you write)

This is never a targeting or operational tool. Never produce, suggest or infer:

- target rankings, or criticality, importance or vulnerability of any asset;
- weak points, or dependence of anything on a facility or route;
- chokepoint exploitation, alternate routes or bypass capacity;
- vessel names, positions, lists or tracking, or vessel counts that read as monitoring;
- the current operating, repair or restart status, or the remaining capacity, of anything reported
  attacked;
- coordinates, or any place finer than a first-level region for placement;
- weapon or method detail;
- IP addresses, CVEs, device makes or models, protocols, access methods, credentials, tooling or
  malware families;
- personal data.

**Placement:**

- The eight Gulf states are under a campaign policy. An attack or sabotage record there carries no
  region, facility, operator or headline, and no citation whose address names them.
- Every kinetic or sabotage record anywhere is published at country level only.

**Doctrine, which a red team's dislike does not change:**

- no fourteenth system without the owner;
- no new score, and no country score;
- no ESDI change because a reviewer would prefer a different number;
- the theatre multiplier stays evidence-confidence v1;
- evidence confidence v2 stays 2.0-draft until the eight conditions in
  `docs/EVIDENCE_CONFIDENCE_V2.md` are met;
- no ranking or cross-system comparison of counts or scores.

**Sources and reviewers:**

- Sources are public, open and unclassified: no logins, no private groups.
- A Claude agent, or ChatGPT, is not an outside human reviewer. Never let a model stand in for one in
  a plan.
- These rules do not relax on request. If a task seems to need anything beyond them, say so and stop.

## 3. State after the iteration-24 release (3 December 2026 UTC; first written 1 December)

### Where the code is

- **Iteration 24 is released.** `08c65e3` was pushed to `main` as a fast-forward from `1136acb` (no
  merge was needed) and deployed at 00:48 UTC on 3 December; production serves it byte for byte
  (72/72 data files, 32/32 index and asset files, private paths 404). The completed release
  documents and a post-release hotfix followed on `main` the same morning (review §34).
- **Fixed by the post-release hotfix** (review §34; do not repeat): the Briefing layout checks that
  failed on CI's font (CI-24-1); an older served no-widening breach, now closed by a class-aware
  reconcile over the whole served corpus, which withdrew three Iran impact records (RT24-P2); the
  development-copy label (RT24-P3, a `main` build); the missing `first_published` stamps and What's
  New's claim about them (RT24-P4); Help's hand-typed factor pinned by a test (RT24-P6); the
  unknown-system title (RT24-P7). `scripts/verify_production.py` now also fails a
  development-mode or unstamped payload.
- **Still open:** RT24-P5 (a record correction, through review); serving Help's factor through
  `help_facts.json`; CI's Python job skipping 78 tests against 30 on 30 November; owner questions
  OQ-24-37 (the third withdrawn record) and OQ-24-38 (Briefing layout choices).
- **Country measures, a change of direction under way on other branches.** On 2 December the owner
  asked for indices to be built outside the theatre. A provisional design
  (`docs/ITERATION_25_COUNTRY_INDICES_DESIGN.md` on branch `design/25-country-indices`) and
  implementation branches (`feat/25-*`) exist; they are not part of the iteration-24 release. The
  design reads the instruction as approving the direction, takes the `GLOBAL_METHODOLOGY.md` §8
  decisions provisionally (its §9), and holds every value behind a ratification gate in code. Its
  bottom line: no country composite; one EXPERIMENTAL United States refining measure; no measure
  for any Gulf system; no kinetic, sabotage or cyber record in any numerator. §2's "no country
  score" stands until the owner ratifies. A directive should treat this work as in progress on its
  own branches, not re-plan it, and never extend it to a Gulf system or to any ranking.
- **Full gate PASS on the release's code** (`b860564`, 2 December): pytest 2,505 passed and 2
  skipped; typecheck; vitest 940; build; Playwright 611/611. The complete mutation campaign: 1,186
  of 1,186 caught, 0 survived, 0 invalid anchors.
- **Production's 1 December daily refresh failed.** The run started at 23:54 UTC and crossed
  midnight, so the build found its own date in the past and refused to commit. The fix (`24-23`: a
  build reads its date once, when it starts) shipped with the release. Nothing was lost; production
  kept the 30 November data until the release.
- **Where to read it.** The review is [ITERATION_24_REVIEW.md](ITERATION_24_REVIEW.md) (the
  before/after data table is its §2, the studies table is under §16, the UI table is §19). The
  ledger is [ITERATION_24_WORKING_STATE.md](ITERATION_24_WORKING_STATE.md). The owner questions are
  in [ITERATION_24_OWNER_PACKETS.md](ITERATION_24_OWNER_PACKETS.md).

### Done in iteration 24 (data fidelity and product maturity)

No score, weight, inclusion rule or country changed, and every iteration-24 change left the index
arrays byte-identical: the headline's movement over the iteration is time decay.

**Re-sourcing and corrections.** Every record correction went through the review queue: three blind
roles, a reconciler, a confirmation round on the final text, and the import gate.

- 11 US and 1 Canadian records that had been held for resting on an encyclopedia were re-sourced to
  first-party sources (DOE, BSEE, state agencies, utilities). They were published again, most with
  corrected figures. Two other US records were held because their quoted figure is not what the
  record says (OQ-24-17).
- 12 new impact records came from low-search lanes: UK water, OE-417 control-centre cyber rows,
  Bermuda and a US water attempt.
- Impact records corrected in four rounds: translations, origin groupings (relays joined into one
  origin), a narrowed effect, two Ukrainian glosses.
- Country records: four recovery corrections from a completion pilot; four figures that now quote
  their source's own words.
- Source roles were made honest:
  - an encyclopedia or content aggregator is now its own "discovery aid" family (encyclopedia
    citations typed `aggregator`: the lead applied OQ-24-11's option 1, and the owner may still
    choose an `encyclopedia` role instead);
  - an operator's own release is "operator";
  - four more records were moved off discovery aids onto Hydro-Québec, Environment and Climate
    Change Canada and the federal offshore regulator;
  - theatre source types are no longer paired with addresses by position.

**Evidence.** A theatre effect pass over existing citations recorded effects stated within seven
days of each strike, each row checked blind by an evidence and a safety role: events with a
reported effect went from 14 to 36 (1 December). Effects are shown, never scored. The theatre's 152
cited addresses were link-checked for the first time.

**Integrity fixes.**

- **No-widening breach.** A Canadian ransomware record that the country queue had rejected
  reappeared through the impact layer because the dates differed by three days. The reconcile window
  is now 3 days, and 30 for a cyber pair, and the record was withdrawn. Production stopped serving
  it with the release (`08c65e3`).
- **What's New.** It had reported "regional context revised" on every refresh. It now separates time
  decay, corrections, wording and code changes, and reports corrections to citations and impact
  records.
- **Absence semantics.** The page says "not measured", never a bare 0, and an included sector's tiny
  contribution reads "<0.01". A null index value is never drawn, ranked or printed as 0; unvalued
  regions are named under the ranking, unranked.
- **Recovery honesty.**
  - "Full reconstitutions" counts only full ones; substantially restored is served separately.
  - A partial restart is its own evidence family, never also an observed restoration.
- **The recovery assumption** is served as a half-life beside the horizon.

**Research.** The four country lanes stopped by the search limit in iteration 18 were resumed as
declared: Canada CR1, US R1, India IN4 and IN6.

- CR1, R1 and IN6 now read "Planned searches run".
- Two India records were published: an Assam storm and a north Delhi outage.
- Coverage pages and lane documents were updated, and a test compares them with the logs.

**Studies (ten: two in wave 1, eight in `24-25`; nothing applied without the owner).** Refinery
basis, recovery horizon, transmission alternatives, generation audit, confidence v1, Evidence
Confidence typing, Evidence Confidence run-2 readiness, attribution actors, cause provenance, and a
recovery completion pilot. Each conclusion
and recommendation is in the review's studies table; each decision is an owner packet.

**UX wave from a production red team (UX-01..16).**

- One classification for a source re-read.
- The impact layer's attempt class relabelled "INCIDENT — NO REPORTED DISRUPTION OF THE SERVICE
  ITSELF".
- Kinetic-attack and physical-sabotage named in every abstraction disclosure.
- "Distinct publishers (independence not reviewed)" where origins were not reviewed.
- Copy-link controls, including one inside the open "Why this number?" panel.
- Index changes drawn in a neutral colour, shown at one decimal everywhere.
- Full country names.
- No layout shift on the Gulf overview.

**Red teams.** Two rounds after the UX wave, each finding independently verified:

- pre-release (data, UX, safety, methodology): 22 findings survived and all are fixed;
- remaining (provenance, recovery and effect, multilingual, analyst, test architecture): 52
  findings; the lead-safe fixes are merged, and the rest are owner packets OQ-24-31..36. One of
  them, OQ-24-32 (PV-01), is blocker-level: a theatre strike and its recovery that their only
  citation does not support. It has been served since before this iteration, so the release does
  not make it worse.

What those rounds changed: briefing exports carry both honesty ratios and describe the surface the
map draws; the phone header shows the change chip's qualifier and the share of the headline resting
on events after the coverage benchmark; the place gates read native scripts, Crimea on Ukrainian
records, and method and status words in Russian, Ukrainian and Belarusian; repository-only tests are
marked so the daily refresh cannot be frozen by them; the served tree must equal the built tree byte
for byte.

### Corpus as served in production at `08c65e3` (as of 2026-12-02)

| | Count |
|---|---|
| Theatre events | 184 |
| Theatre headline ESDI | See `docs/CURRENT_STATE.md` (4.83 in the 2 December build; no iteration-24 change moved it, the movement is time decay) |
| Country-system published records | 177 across the twelve country systems (165 on 30 November). Per-system counts are deliberately not listed side by side here: each appears only on its own country page, beside its reporting environment |
| Impact-layer disruption records | 224 |
| Impact-layer incident records (no reported disruption of the service itself) | 11 |
| Countries in the impact layer | 71 with a disruption record; 73 counting incident records |
| Impact citations | 597 |

Counts are published records, never rates. They are never compared or ranked across systems, and a
directive must not plan by one country's count against another's.

### Owner packets added since this brief was first written (OQ-24-23..36)

§5 below lists OQ-24-1 to OQ-24-22. These came later; a directive must leave each alone:

- **Scored inputs, each quantified by a replay in its packet:** OQ-24-32 (the blocker-level
  theatre record above), OQ-24-33 (two refinery restarts filed against the documented
  partial-restart rule), OQ-24-34 (the two "fully reconstituted" episodes), OQ-24-23 (four
  generation vendor rows), OQ-24-24 (what counts as a second host in confidence v1).
- **Methods:** OQ-24-25 (Evidence Confidence run 2: five decisions, including the outside human
  labellers), OQ-24-26 (strict relay enforcement), OQ-24-27 (actor field), OQ-24-28 (cause
  provenance fields), OQ-24-29 (a `completion_search` field), OQ-24-30 (transmission disclosures,
  recorded as not pursued on scope grounds).
- **Display and gates, implemented and reversible:** OQ-24-31 (a nameplate figure as an effect's
  number), OQ-24-35 (the taller phone header; phone Briefing hiding the sector toggle, the header
  gloss, the weekly peak row and the zoom buttons, which partly reverses UX-07 in that mode),
  OQ-24-36 (what the stricter place
  gates over- and under-read).

## 4. The iteration-24 release (done; Claude Code's work)

Every step is done. What each found (review §26, §29–§34):

1. **Moving main.** `origin/main` had not moved from `1136acb`, an ancestor of the release, so no
   merge was made; the release was pushed as a fast-forward `1136acb..08c65e3`. The payload was
   built on the release branch, not `main`, which is why production reads as a development copy
   until the next refresh (§3).
2. **Next-day simulation** on a fresh clone of `main` at `08c65e3` with a clock shim for 3
   December: the build, the refresh's tests, the change detector, staging and the commit all passed;
   the headline moved by one day of time decay (4.83 as of 2 December to 4.75 as of 3 December, 184
   events both days). A manual same-day rerun after the bot's commit makes one more commit, because
   production history records the bot's own commit as presumed served; it does not block the daily
   refresh and is recorded, not fixed.
3. **Full gate** on the release's code passed (numbers in §3); **mutation campaign** 1,186 of 1,186
   caught.
4. **Pushed and deployed** (GitHub deployment `success`, 00:48 UTC, 3 December). **CI failed** on
   two Briefing-layout browser checks (§3). `verify_production.py`: 72/72 data, 32/32 index and
   assets, 5/5 private paths 404. `safety_scan.py`: 25 hits, 0 blockers, each accepted by id in
   review §34 (two newly listed false positives). The production red team found no leak of
   withheld detail; its findings are RT24-P1..P7 (§3 has the four that matter most).
5. **Performance** against the 1 December production baseline: the Gulf overview's layout shift is
   gone in production (CLS 0.773 to 0.000 at 1440 px), at the cost of 89 to 172 ms later
   readiness; other routes are within noise once the CDN is warm.
6. **Documents.** The review's release sections are filled, the in-progress marker is removed, the
   three `current-iteration` markers read 24, and HANDOFF says released.

The release shipped `iteration-24` alone; the iteration-25 country-measure branches (§3) are not in
it. The directive you write starts after this. It should assume released `main`, must not repeat
release work, and should put the open items in §3 ahead of new work.

## 5. Open items the next directive must account for

### Owner decisions (never implement silently)

`docs/ITERATION_24_OWNER_PACKETS.md` holds OQ-24-1 to OQ-24-22, plus the standing items:

- D-35, the Helene/Milton re-base;
- D-36, Wipha;
- D-37, a grid emergency with no load shed;
- D52-06/07, approximate theatre restart dates and a curator-declined date;
- M8.

These matter most for planning:

- **OQ-24-1:** should one shared official quote merge two otherwise independent reporting chains
  (the Iranian water record)?
- **OQ-24-5 / D-37:** blocks Canada lane CG3 and three grid candidates.
- **OQ-24-13 and OQ-24-14:** how to read the recovery horizon, and the refinery capacity basis. Both
  are scored inputs; only the owner moves them.
- **OQ-24-18:**
  - the attempt relabel;
  - theatre bar layout trade-offs;
  - neutral change-mode map colours;
  - the phone map's zoom row;
  - impact-tab filters not kept in the address;
  - a `completion_search` field for partial restorations.
- **OQ-24-19 / OQ-24-21:**
  - are names finer than a province allowed in natural-hazard text? Published practice already
    includes some;
  - are independent system operators typed `system_operator`?
  - two plan-A.1 lanes now read "planned searches run".
- **OQ-24-20 (AB-08):** six territories served as reported zeros in energy context; the lead
  recommends null.
- **OQ-24-22:**
  - the scoring-code fingerprint's breadth;
  - one-decimal exports;
  - a hazard end-date field;
  - record ids in the manifest for the home's incident card.

### Research still owed (state these as not yet researched, never as absent)

- **Canada CG3 and US L1** wait on owner rulings. **Canada CU1 and CL1** ran short of their
  declared queries with no recorded stop.
- **Sources that refuse automated readers** and need a person in a browser, a legitimate mirror, or
  a re-declared universe:
  - India PIB (IN2, IN3), Grid-India and the RLDCs (IN1), and the five credited outlets (IN7);
  - China State Grid and NEA (CN2);
  - TSB, ferc.gov, BSEE and PHMSA files.
- **Oman OM1/OM2** document reading is partly done. Its lane notes are not yet published.
- **The impact layer's research log does not use the lane model**, so its coverage is stated only in
  prose (owner decision, coverage matrix item 14).
- **Five India events found in the resumed IN6 lane are held**:
  - two wait on the standing supply-shortfall cause question;
  - one on whether an aggregate renewable-evacuation loss meets clause 4;
  - two lack a customer figure.

### Process lessons (for the directive's rules)

- **Dry-run every import after changing what it refuses.** One real run withdrew 12 records and
  reset their first-publication stamps.
- **A record held at confirmation leaves its episode.** A later correction round must restore the
  membership explicitly.
- **Workflow worktrees can start from `main`.** Each implementer must branch from the iteration
  branch first.
- **Parallel fix branches collide on new test-file names.** Give each branch its own file name.
- **A build reads its date once**, so a run crossing midnight UTC no longer fails. The scheduled
  refresh can start late.
- **The web-search allowance is 200 calls per turn, shared with every agent.** Never route around
  it. Many official sites refuse automated clients; a refusal is recorded, never worked around.
- **Never junction a working tree into a worktree; copy only.** The review queue
  (`data/candidates/**`, with its secret id key) never leaves the machine.

## 6. What to produce in this pass

### P1. The next directive for Claude Code (main deliverable): "Iteration 25"

Write one directive with three tracks that can run in parallel waves. Each track needs:

- at most six chosen items, each justified against the candidates below or a better one you
  propose;
- testable "done" criteria, measured, with evidence the run can produce;
- explicit stop conditions:
  - no push on a red gate;
  - no release if production bytes differ from the commit;
  - no release if the production safety scan or the final red team finds a blocker;
- a budget order, so release-critical work runs before optional research;
- the list of what must never be added (§2).

Leave every owner decision in §5 alone: a directive may prepare a decision memo, never take the
decision.

**Track 1: improvement run (data fidelity).** Candidates:

1. Resume CU1 and CL1 as declared. Run CG3 and L1 only if the owner has ruled.
2. A completion search for the country systems' partial restorations. It is the evidence step
   behind the `completion_search` field (OQ-24-18 item 4): record "searched, none found" versus
   "not searched" per record.
3. Second origins for impact records resting on one originating statement. Central Asia and the
   Gulf civilian-service records come first.
4. Read the official archives end to end with declared plans and `covered_through`: CISA, EPA, HC3,
   CERT-UA, NERC and the national CERTs not yet read.
5. A dated link-health refresh of every published citation. The weekly workflow exists but has not
   yet run on GitHub.
6. Clear the citation-quality leftovers: any record whose only support for a figure is a discovery
   aid, found by `scripts/source_claim_audit.py`.

**Track 2: feature development.** Candidates; each needs a data contract, tests and safety review:

1. A `completion_search` field on recovery blocks, with UI that tells "found" from "not researched".
2. A hazard or event end-date field distinct from a restoration date, so a card can show both
   honestly.
3. Impact record ids in the manifest's `impact_presence`, so the home's incident card links the
   record, without loading the corpus or making anything rankable.
4. The lane model for the impact layer's research log, so its coverage can be stated like a
   country's. Owner decision first.
5. Country impact-tab filters kept in the address, with keys distinct from the page's own.
6. A narrower or explicit scoring-code fingerprint, if the owner rules on OQ-24-22 item 3.

**Track 3: UI improvement.** Candidates; each needs phone, wide-font and keyboard checks, and none
may rank, score, or render null as 0:

1. The theatre bar at 1280–1420 px, which takes two rows (OQ-24-18 item 5).
2. Neutral change-mode map colours, if the owner agrees (OQ-24-18 item 6).
3. Phone map controls that do not cover the map. Turn `clearTools` on for the country, regional and
   Gulf maps.
4. Screens the iteration-24 UX red team did not reach:
   - region dossiers on the phone, and Crimea's;
   - the theatre Tools menu on the phone;
   - printouts and PNG and CSV exports;
   - theme switching and contrast;
   - screen-reader announcements.
5. Discoverability of the Atlas's incident section and of the Help Center from every page.
6. Performance, following the production after-measurement: bundle chunking (the build warns about
   chunk size) and first-screen time on the heaviest pages.

### P2. A critique of the iteration-24 owner packets (optional)

For each OQ in `docs/ITERATION_24_OWNER_PACKETS.md`, say whether its options are complete and
whether the lead's recommendation follows from the rules. ChatGPT does not decide them.

### P3. A fresh red team of the served bytes (optional, if the user attaches them)

Use four lenses: data fidelity, UX honesty, safety and scope, methodology. Every finding needs a
severity, a record id or context id, and a field path.

### Attachments the user can provide

These come from the local checkout, or from `main` after the release:

- `CLAUDE.md`
- `docs/HANDOFF.md`
- `docs/ITERATION_24_WORKING_STATE.md`
- `docs/ITERATION_24_OWNER_PACKETS.md`
- `docs/GLOBAL_RESEARCH_COVERAGE.md`
- `docs/CURRENT_STATE.md`
- `docs/METHODOLOGY.md`
- `docs/GLOBAL_IMPACT_METHODOLOGY.md`
- `docs/EVIDENCE_CONFIDENCE_V2.md`
- `data/processed/global/manifest.json`, `impacts.json`, `whats_new.json`, `help_facts.json`

The served files contain no withheld material by design. The review queue does, and must never be
uploaded anywhere.

## 7. How to hand results back to Claude Code

Claude Code applies nothing directly to data. Corrections go through the review queue and the
import gate. Return one of these:

- **A directive.** Markdown, numbered sections, the three tracks, explicit stop conditions, and a
  final report format.
- **A findings list.** Markdown, numbered. Each item gives:
  - the severity;
  - the record or context id;
  - the field path;
  - what it says;
  - what the source or rule says;
  - the fix.
- **Corrections (JSON).**
  - Impact records: `{"<impact_id>": {"reason": "...", "set": {"<field path>": <value>},
    "remove_sources": ["s3"]}}`.
  - Country records: the same shape, keyed by `event_id`.
  - Field paths are dotted. List items go by index (`civilian_service_impact[0].affected.qualifier`).
  - Impact sources go by ref (`sources[s2].title_en`).
- **Holds:** `{"<id>": "reason"}` for any record that should not be published at all.

Never include in a reply anything §2 forbids, even to explain a finding. Describe a leak generically
("the URL path names the facility") and give the id and field path.
