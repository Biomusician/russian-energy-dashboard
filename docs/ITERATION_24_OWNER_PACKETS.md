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
