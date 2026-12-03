# Energy Disruption Monitor — project instructions

<!-- current-iteration: 24 -->

Project-level rules. These override `~/.claude/CLAUDE.md` where they conflict.

## Commands

PowerShell, from the repository root. Python is always `.venv\Scripts\python.exe`; Node is not on
PATH, so npm goes through `scripts\npm.cmd`, which finds `tools\node` itself.

| What | Command |
|---|---|
| **Gate** (all CI checks, CI's order, ~26 min) | `.venv\Scripts\python.exe scripts\gate.py` |
| Gate, quick (pytest, typecheck, vitest) | `.venv\Scripts\python.exe scripts\gate.py --quick` |
| Gate, one step | `.venv\Scripts\python.exe scripts\gate.py --only build` (steps: pytest, typecheck, vitest, build-tsc, build, e2e) |
| Full Python suite | `.venv\Scripts\python.exe -m pytest` |
| One test file | `.venv\Scripts\python.exe -m pytest tests\test_run_checks.py` |
| One test by name | `.venv\Scripts\python.exe -m pytest tests\test_whats_new.py -k pr2_the_baseline` |
| Repository lints only | `.venv\Scripts\python.exe -m pytest -m repo_hygiene` |
| What the daily refresh gates on | `.venv\Scripts\python.exe -m pytest -m "not repo_hygiene and not needs_raw_cache"` |
| Typecheck | `cd web; ..\scripts\npm.cmd run typecheck` |
| Frontend unit tests | `cd web; ..\scripts\npm.cmd run test` |
| One browser test file | `cd web; ..\scripts\npm.cmd run e2e:only -- e2e/home.e2e.ts` (tests `web\dist`: build first) |
| Mutation subset | `.venv\Scripts\python.exe scripts\mutation_campaign.py --only RUN1` (mutants whose name starts with the prefix) |
| Full mutation campaign (release) | `.venv\Scripts\python.exe scripts\mutation_campaign.py` (hours; never commit while it runs) |
| Safety sweep of the payload | `.venv\Scripts\python.exe scripts\safety_scan.py` (reports, never decides) |
| Production serves the commit | `.venv\Scripts\python.exe scripts\verify_production.py --live` (or a SHA; read-only GETs) |
| Dev server (port 5178) | `cd web; ..\scripts\npm.cmd run dev` (the `dashboard` entry in `.claude/launch.json`) |

Each gate step's full output is in `web\.gate-logs\`. Set `PYTHONIOENCODING=utf-8` before running
other Python by hand (see Encoding below); the scripts above handle their own output.

## How a run works

- One goal per run, on its own `run/NN-slug` branch from `origin/main`.
- Done means `scripts\gate.py` exits 0 **and** the run's own stated criteria hold, each with evidence.
- A run ends with a diff for review on its branch: never a push, never a merge into `main`
  (a push to `main` deploys production; that decision is the owner's).
- No payload, curated-data or scoring change unless the run's goal names one.
- Every correction the owner makes becomes a line in this file, so the next run starts from it.

## What this is

An open-source-only dashboard tracking publicly reported degradation of energy
infrastructure in **Belarus, western Russia and the Siberian Federal District**,
aggregated to administrative region, 2022–present, with **Crimea** shown separately as an
occupied unit (internationally Ukrainian) that, since iteration 4, **contributes to the
headline Monitored-Area index** while keeping distinct styling and status. It is a
**research and monitoring instrument whose main product is calibrated honesty about what
is and is not known**, with a good map attached.

**Since iteration 14 the dashboard monitors six systems.** The theatre above is one, unchanged
and still the only one with an index. The other five are **country systems** — Canada, China,
India, Saudi Arabia, United States, the five largest total-energy producers outside Russia
(`docs/GLOBAL_COUNTRY_SELECTION.md`). They show reviewed, publicly reported major disruptions at
first-level-region precision, sector evidence states and sourced context, and **no score**: the
ESDI's weights, decay and transmission measure do not transfer (`docs/GLOBAL_METHODOLOGY.md`).
Architecture: `docs/GLOBAL_ARCHITECTURE.md`; adding a country: `docs/COUNTRY_ONBOARDING.md`.
Rules that follow from it, all tested:

- **The theatre never moves.** `data/processed/` is its root; countries live under
  `systems/<id>/`. One registry (`pipeline/systems.py`), one manifest; no country constants in
  React.
- **No country score, no zero.** `index` and `headline` are `null` with a reason. A sector state
  claiming a value (SCORED / EXPERIMENTAL) fails the build until code computes one, and that
  needs the owner decisions in `GLOBAL_METHODOLOGY.md` §8.
- **No ranking, no comparison of counts or scores across systems.** Systems are listed
  alphabetically; the manifest carries no rankable figure; counts appear only inside a country,
  beside its reporting environment.
- **The candidate queue (`data/candidates/`) never reaches a payload.** Only
  `scripts/import_candidates.py` moves reviewed records into `data/curated/systems/<id>/`.
- **Every scope rule applies to every country.** Same safety gates, recursing into the subtrees.
  Disputed territory follows the Crimea style: Natural Earth's line of actual control, rulings
  stated as sovereignty-neutral analytic choices. Taiwan is not part of the China system.

**Since iteration 19 there are thirteen systems: seven more country systems cover the Gulf
littoral** (Bahrain, Iran, Iraq, Kuwait, Oman, Qatar, United Arab Emirates; Saudi Arabia retained),
with a regional overview at `?group=gulf` (`docs/GULF_ARCHITECTURE.md`,
`docs/GULF_ENERGY_CONTEXT.md`). Every rule above applies to them. Rules added for them, all tested:

- **The Gulf is a regional energy picture, not a target set.** National totals are context, never
  importance. No Gulf index, no facility layer, and nothing about routes, straits, shipping,
  tankers, export-route dependence or bypass capacity (narrowed in iteration 22 for ONE artifact
  of aggregate, dated statements: see the regional-context rule below; everything else keeps the
  ban).
- **Admin-1 is a maximum, not an entitlement.** `geography.precision_policy` states where each
  system places a record. In the seven new systems an attack or sabotage record is the country's:
  no region, facility, operator or headline, an opaque id, and no citation whose address names
  the place, the operator or the method. The gate and the build both refuse otherwise.
- **Every Gulf system is under the campaign policy**; `UNCERTAIN` counts as active. Restart,
  repair, operating rate and remaining capacity of an attacked facility are neither researched
  nor published.
- **A research note is not a reviewed record.** Lane notes publish process facts only;
  `scripts/write_gulf_pass.py` removes the rest.
- **GCC and OPEC are membership fields**, never shorthand for the eight. Nothing nuclear beyond a
  national generation total.

**Since iteration 22 there is a second, non-scored corpus: the global impact layer**
(`docs/GLOBAL_IMPACT_METHODOLOGY.md`, `docs/EVIDENCE_CONFIDENCE_V2.md`). It holds reviewed cyber,
technical, natural-hazard and civilian-service impact records from any country
(`data/curated/global_impacts/` -> `global/impacts.json`), aggregate dated regional context for the
Gulf (`global/regional_context.json`) and the evidence-confidence method
(`global/evidence_confidence.json`). The thirteen systems stay thirteen. Rules, all tested:

- **The impact layer is never scored and never counted.** No record enters the ESDI, a country
  system's event count, a research gate or any index, and no analytic module imports it. A country
  that appears only there is an *impact-record country*: no index, no maturity claim, no onboarding
  dossier, no implied complete corpus. Counts are published records, never rates, never compared
  or ranked across countries.
- **It never widens publication.** A record held from a country system cannot reappear through the
  impact layer, whatever the reason it was held, a threshold included: the import reconciles and
  refuses, and there is no override. The lead may only state that a date-and-class match is a
  different event (`reconcile_distinct.json`, reason mandatory). **Every kinetic or sabotage impact record,
  everywhere, is country-abstracted**: country level, no facility, operator, place, region, method,
  headline or later status, and a keyed opaque id. Campaign-policy systems never carry a region.
- **Attribution, AI involvement and evidence confidence are three separate claims**, each with its
  own sources. An actor's own claim is `CLAIMED` and never yields more than `CLAIM_ONLY`, however
  widely it is repeated. AI involvement is `NONE_REPORTED` unless a cited source ties AI materially
  to that incident; a defender's use of AI, or a general warning, is not involvement.
- **Evidence Confidence v2 counts independent originating statements, never links.** It is not a
  probability, not severity, not importance, and no file ranks anything by it. **The theatre's
  scoring multiplier is still v1**; replacing it needs the eight conditions in
  `docs/EVIDENCE_CONFIDENCE_V2.md`, which have not been met.
- **Regional context is one artifact of aggregate, dated, sourced statements** (shipping status as
  an authority stated it, aggregate trade and supply, market and reserve responses, policy,
  civilian and environmental effects). Never a vessel, a vessel count that reads as monitoring, a
  position, a route, an alternate route, bypass capacity, a port's or facility's dependence, or a
  single open/closed status flag. It enters no figure and no country's record. Outside that
  artifact the Gulf ban above is unchanged.
- **Cyber records carry no exploit detail**: no IP address, CVE, device make or model, protocol,
  access method, credential, tooling or malware family; the broad mechanism is the ceiling.
- **A social post is a medium, not a quality level.** Tiers S1-S4 with a stated identity basis; an
  S3/S4 post or a self-claim is never the sole evidence that something happened; public posts
  only, text only, no imagery as evidence, no identification of people.
- **The impact queue (`data/candidates/impacts22/`) never reaches a payload** except through
  `scripts/import_impacts.py`, and only for records all three blind roles accepted.

The area of interest is locked in `AOI_FEDERAL_DISTRICTS` (`pipeline/config.py`). The
Far Eastern FD is defined but not enabled; adding it there turns it on with no refactor.
Do not reintroduce the ambiguous "SFD" abbreviation — a test forbids it.

**Since iteration 18 the world map shows national energy context for every country**
(`docs/GLOBAL_ENERGY_CONTEXT.md`). It is context, never monitoring: one source, one year, national
only. Context never enters analytics, a context-only country never carries an incident field, and
lane states have two dimensions (`docs/GLOBAL_METHODOLOGY.md`, "Research coverage vocabulary").

**Since iteration 23 the world map is the home's navigation, and teaching lives in the Help Center**
(`?view=help#<anchor>`, `web/src/global/help/`, live values from `global/help_facts.json`). National
energy context is the map's second mode. Rules, all tested:

- **The map is navigation, never a severity score.** The default mode colours only what one click
  does (monitored system, Crimea's occupied hatch, base), in neutral colours; hover cards carry no
  count; tiny monitored systems get a neutral fixed-size marker, not a highlight.
- **A country with impact records is not a monitored system**, and a country with no published
  record is not a country with no disruption: each gets its own card, read from the manifest's
  `impact_presence`, never from the impact corpus or a queue.
- **One regional view only** (the Gulf littoral). Existing URLs are the contract; the home's
  selection lives in its history entry, not in a new URL parameter.
- **Help never quotes a number by hand**; every live value comes from `help_facts.json`. The home
  orients; Help teaches.
- **A first-screen phone check also runs in a wide font** (`WIDE_FONT`): CI's Linux runner draws a
  wider font than this machine, and a layout that fits here can overflow there.

Read [docs/METHODOLOGY.md](docs/METHODOLOGY.md) before changing anything that produces a
number. For the current figures read [docs/CURRENT_STATE.md](docs/CURRENT_STATE.md), which
the build regenerates; for where the project actually is, read
[docs/HANDOFF.md](docs/HANDOFF.md) and the highest-numbered `docs/ITERATION_N_REVIEW.md`.
Never re-quote a live number into prose — this line used to point at the iteration-5 review
as "the current state" seven iterations after it stopped being so.

## SCOPE BOUNDARY — never relaxed

This models **publicly reported disruption to energy infrastructure, aggregated to
administrative region**. It is not, and must never become, a targeting or operational
tracking tool.

Never build or populate: current unit positions; readiness or force status; ammunition
or fuel state; vulnerability or defensive-gap assessment; target prioritisation or
ranking of undamaged assets; strike planning; ingress/egress routing; range-to-target
data; or building-level coordinates for sensitive facilities.

Specific consequences already implemented — do not undo them:

- The upstream Wikipedia strike table publishes a **"Distance (km)" column** giving
  range from Ukrainian-controlled territory. The parser deliberately does not read it.
- **Incident records never carry coordinates.** Events are region-scoped.
- `tests/test_pipeline.py` fails the build if a range-to-target field or an incident
  coordinate appears in emitted data. **Do not defeat these tests.**
- Occupied Ukrainian territory is excluded, **except Crimea** — a narrow, documented
  exception. Crimea is a separately-identified *occupied unit* (internationally Ukrainian,
  `analytic_scope: "occupied"`, `esdi_included: true` since iteration 4). It **contributes
  to the Monitored-Area index** through the sectors where it has qualifying events and a
  compatible denominator, but is **never labelled a Russian region** and keeps its distinct
  styling and sovereignty status. Index inclusion is an analytic choice, not a statement
  about sovereignty. Every analytic/safety limit still applies to it — no incident
  coordinates, admin-region precision only — the exception is only geographic. The other
  four annexed oblasts stay fully excluded. Tests enforce all of this.

Sources are public, open and unclassified, always.

## The rule that governs every design decision

**Never present an estimate as an observation.** If the data does not support a number,
emit `null` and make the UI say why.

This is the project's whole point and it has already shaped the architecture:

- The index measures **exposure**, not capacity loss, because open reporting does not
  support a loss figure. Do not "improve" it into a loss estimate.
- Recovery is **evidence-driven**: observed > estimated > modelled, and the `kind`
  travels with every recovery number so the UI never renders a guess like a report. Do
  not collapse these into one undifferentiated figure. (`pipeline/recovery.py`,
  `data/curated/recovery.csv`.)
- The four concepts — exposure, assessed degradation, recovery, confidence/coverage —
  stay **structurally distinct** in data and UI. A reported strike is not quantified
  degradation; a reported restart is not full reconstitution.
- Sectors with no capacity denominator are **excluded from the composite and the weights
  renormalised** — never counted as zero. Zero would mean "measured, nothing wrong".
- Effect categories that cannot be derived render as **"not modelled" with a reason**,
  never as a blank row and never as a plausible-looking guess.
- Rankings only ever include **affected** regions. Never rank undamaged infrastructure,
  and never present a ranking as target value.
- Where a source says a facility was hit "at least 16 times" without listing dates, only
  the extractable dates become events. The remainder is recorded as a known undercount.
- The dashboard states its own **coverage ratio** and **quantified-capacity ratio** in
  the top ribbon, at the same visual weight as the headline index.

Distinguish three absences and keep them distinct: **unknown**, **not applicable**, and
**not yet researched**.

## Data is reproducible from source

`data/curated/` is the truth. `data/processed/` is a build artifact — committed only
because Vercel builds the frontend alone and has no Python. **Never hand-edit processed
JSON**; fix the curated source or the pipeline and rebuild.

`data/raw/` is gitignored: large, regenerable, third-party licensed.

Every scoring parameter lives in `methodology/scoring.json`. Never hardcode a weight,
half-life or sector definition into Python or a component.

## Architecture decisions already made

Do not re-litigate without a good reason:

- **Stdlib-only ETL.** No pandas, geopandas, shapely, requests. Point-in-polygon,
  Douglas–Peucker and wikitext parsing are each a few dozen readable lines. The
  scheduled GitHub Action needs no toolchain and cannot break on a wheel.
- **No database.** Low thousands of assets, low hundreds of events (see CURRENT_STATE). Static JSON is the backend.
- **No basemap.** The choropleth is the map. Zero external network requests at runtime,
  no API key, no tile bill. This also rules out MapLibre symbol layers, which need an
  external glyph endpoint — region names go in the hover card and dossier.
- **Taxonomy is data.** Asset classes, sectors and causes come from `taxonomy.json`. The
  frontend never hardcodes them.
- **Pipeline routes are reconstructed from OSM route RELATIONS, not from ways.** A trunk line is
  a chain of ways split wherever a tag changes; judging each piece by its own length destroyed
  most of the network (`docs/PIPELINE_GAP_AUDIT.md`). Assemble the route, *then* threshold, *then*
  simplify. Segments join only on exactly-shared endpoints — the one distance rule (≤100 m) applies
  solely between components of the same relation, where OSM has already asserted they are one
  pipeline, and every such join is counted in provenance.
- **The context network is self-contained.** Its toggle is independent of the analytic layer, so
  overlap is MARKED (`analytic_overlap`) and the frontend suppresses double-draw. The pipeline
  never withholds data to make the map tidier.
- **Topology known ≠ geometry known.** Sourced connection facts live in
  `data/curated/pipeline_topology.csv` and must never be turned into a drawn line; tests enforce
  both halves of that.
- **Route/geometry quality is measured, never asserted.** OSM ships 5,000-vertex corridors and
  3-point placeholders under identical tags, so quality is derived from source vertex density.

## This machine

Windows 11. PowerShell primary, Git Bash available — different syntax, don't mix. Paths
contain spaces; quote them.

| Thing | Path | Notes |
|---|---|---|
| Python | `.venv\Scripts\python.exe` | 3.13. **Never** bare `python` — three are on PATH |
| Node | `scripts\node.cmd` | v24, portable, not on PATH, gitignored |
| npm | `scripts\npm.cmd` | 11.17 |
| Dev server | `cd web; ..\scripts\npm.cmd run dev` | port 5178 |

### Encoding — this bites silently

Python's preferred encoding here is **cp1252**, not UTF-8, and this dataset is full of
Cyrillic. Every file read/write **must** pass `encoding="utf-8"` explicitly or content is
corrupted with no error raised. There is a test enforcing it. When printing diagnostics
to the console, set `PYTHONIOENCODING=utf-8` first.

## Working style

- Boring, flat, readable. Plain functions over classes. Comments explain *why*.
- Run `python -m pytest` and exercise the actual dashboard before claiming anything
  works. A passing suite is not proof the feature works.
- When a source is malformed, **flag it into `parser_warnings`** — never guess at column
  alignment. There is precedent: one strike-table row is genuinely broken and is handled
  this way.
- Keep [docs/MVP_REVIEW.md](docs/MVP_REVIEW.md) honest. It is the document a reader
  should trust most.
