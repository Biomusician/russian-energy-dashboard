"""Iteration 24 red team, second round: the web fixes, run as shipped so the mutation campaign sees them.

Each of these was guarded only in vitest (web/src/redteam24web.test.tsx, redteamRound2.test.ts,
theatreSearch.test.ts) or a Playwright test (web/e2e/theatre-ux.e2e.ts), which the campaign cannot
run, so a release-time "every mutant caught" said nothing about them (the second mutant-candidate
list, I24RT3 in scripts/mutation_campaign.py). The tests below bundle the shipped modules with
esbuild, as tests/test_iteration21_testarch.py does, and assert what the vitest asserts.

The browser tests measure layout, which no bundle can; for those the CSS rules the fix depends on
are read instead (as tests/test_iteration24_theatre.py does for UX-07). The browser test stays the
proof that the layout holds; these only make the rule's removal visible to the campaign.

  AN-03  the ribbon's short unbenchmarked line names the window's end.
  AN-04  the briefing frame, the exported image and the home card carry both honesty ratios.
  AN-05  the Sources tab's tiles are oil-sector strikes to the benchmark's end, whole-area.
  AN-06  Help quotes the recovery count's current label and the ribbon's meaning.
  AN-09  a ribbon sector cell says how many of its facilities the index cannot measure.
  AN-10  the briefing footer names both event sources.
  RE-06  the Recovery tab lists every facility with released recovery evidence.
  RE-12  the Costs tab never says full restoration is pending.
  ML-08  an impact card marks the source's words with their language and direction.
  ML-09  the theatre search folds Ukrainian, Belarusian and Kurdish letters.
"""
import json
import re

import pytest

from tests.test_iteration21_testarch import SRC, WEB, needs_bundler, run_ts

needs_web = pytest.mark.skipif(not (WEB / "snapshot.json").exists(), reason="no mirrored payload")

# One module set, so the bundle is built once per session.
MODULES = {
    "brief": "briefing.ts", "frame": "briefingFrame.ts", "briefingView": "components/Briefing.tsx",
    "ribbon": "components/Ribbon.tsx", "tabs": "components/tabs.tsx", "hs": "global/homeSelection.ts",
    "helpPage": "global/help/HelpPage.tsx", "content": "global/help/content.ts",
    "gloss": "global/help/glossaryDetail.ts", "sd": "statusDelay.ts", "card": "global/impacts/ImpactCard.tsx",
    "vocab": "global/impacts/vocab.ts", "it": "indexText.ts", "sn": "global/searchNormalize.ts",
    "tsearch": "theatreSearch.ts",
}

# The vitest's helpers, in the bundle's terms. `smallBundle` is redteam24web.test.tsx's.
HELPERS = """
const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&#x27;/g, "'")
  .replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\\s+/g, " ").trim();
const COVERAGE = {
  reported_total_strikes: 305, enumerated_in_this_dataset: 116, coverage_ratio: 0.38,
  total_events_all_sectors: 184, numerator_window_end: "2026-06-30", enumerated_after_window: 37,
  by_period: [], source_url: "", note: "",
};
const smallBundle = (snapshot = {}) => ({
  national: { dates: ["2026-11-24", "2026-12-01"], esdi: [5.0, 4.91], sectors: {} },
  regional: { regions: {} }, regions: [{ code: "UA-CR", name: "Crimea" }], incidents: [], assets: [],
  buildChanges: null,
  snapshot: { as_of: "2026-12-01", schema_version: 2, sectors_covered: ["refining"], regions: {},
              incident_total: 184, incidents_with_quantified_capacity: 0, coverage: COVERAGE, ...snapshot },
});
const briefingCtx = (b) => brief.buildBriefingContext({
  bundle: b, step: 1, currentDate: "2026-12-01", metricId: "esdi", selectedRegion: null,
  selectionLabel: null, pipelinesVisible: false, history: null, compare: null, pointA: null,
  pointB: null, episode: null, now: "2026-12-01",
});
const NONE = { title: false, selectionLabel: false, scopeNote: false, legend: false, sourceFooter: false,
               comparisonSummary: false };
"""


def _ts(tmp_path_factory, body, payload=None):
    return run_ts(tmp_path_factory, MODULES, HELPERS + body, payload)


def _read(rel):
    return json.loads((WEB / rel).read_text(encoding="utf-8"))


def _served_bundle():
    return {"national": _read("index_national.json"), "regional": _read("index_regional.json"),
            "snapshot": _read("snapshot.json"), "taxonomy": _read("taxonomy.json"), "regions": [],
            "incidents": [], "assets": [], "buildChanges": _read("build_changes.json")}


# ---------------------------------------------------------------- AN-03: the ribbon's short form

@needs_bundler
def test_an03_the_ribbons_short_unbenchmarked_line_names_the_windows_end(tmp_path_factory):
    out = _ts(tmp_path_factory, """
return { both: it.unbenchmarkedShort("2026-06-30", "2026-10-10"), none: it.unbenchmarkedShort("2026-06-30", null) };
""")
    # A phone hides the coverage ratio's own line, so this is where the first screen dates the window.
    assert out["both"] == ("of today's index rests on events after 30 Jun 2026, where recording is not "
                           "benchmarked; newest event 10 Oct 2026.")
    assert "newest" not in out["none"]


# ---------------------------------------------------------------- AN-04: the honesty ratios travel

@needs_bundler
def test_an04_the_known_note_states_the_window_and_the_after_window_count(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const b = smallBundle();
return { n: brief.knownNote(b.snapshot), ctx: briefingCtx(b).knownNote,
         missing: brief.knownNote(smallBundle({ coverage: null, incidents_with_quantified_capacity: undefined }).snapshot) };
""")
    n = out["n"]
    for part in ("116 / 305 (38%)", "to 30 Jun 2026, the benchmark's end", "37 more recorded after it are outside the ratio",
                 "other sectors have no benchmark", "Capacity quantified: 0 of 184 events"):
        assert part in n, (part, n)
    assert out["ctx"] == n
    assert "oil-strike coverage: benchmark unavailable" in out["missing"]
    assert "Capacity quantified: not stated in this build" in out["missing"]
    assert not re.search(r"\d", out["missing"])


DRAWN = """
const drawn = (options) => {
  const texts = [];
  const c = {
    font: "", fillStyle: "", textAlign: "left", textBaseline: "alphabetic", lineWidth: 1, strokeStyle: "",
    drawImage: () => {}, fillRect: () => {}, fillText: (t, _x, y) => texts.push({ text: t, y }),
    measureText: (t) => ({ width: t.length * 8 }), createLinearGradient: () => ({ addColorStop: () => {} }),
    beginPath: () => {}, arc: () => {}, fill: () => {}, stroke: () => {}, strokeRect: () => {}, setLineDash: () => {},
  };
  const canvas = { width: 1920, height: 1080, getContext: () => c };
  const had = globalThis.document;
  globalThis.document = { createElement: () => canvas };
  try { frame.drawBriefingFrame(canvas, briefingCtx(smallBundle()), options); } finally { globalThis.document = had; }
  return texts;
};
const on = drawn(brief.DEFAULT_OPTIONS);
const off = drawn(NONE);
const value = on.find((t) => t.text === "4.9");
const known = on.find((t) => t.text.includes("116 / 305"));
return { on: on.map((t) => t.text).join(" "), off: off.map((t) => t.text).join(" "),
         valueY: value ? value.y : null, knownY: known ? known.y : null };
"""


@needs_bundler
def test_an04_the_exported_image_draws_the_known_line_with_the_title_on_and_off(tmp_path_factory):
    out = _ts(tmp_path_factory, DRAWN)
    assert "116 / 305 (38%)" in out["on"] and "0 of 184 events" in out["on"], out["on"]
    # In the header, above the map and the footer: the value is at the top of the frame.
    assert out["valueY"] is not None and out["knownY"] is not None
    assert out["valueY"] < out["knownY"] < 1080 / 3
    # Every Include switch off still draws it.
    assert "116 / 305 (38%)" in out["off"] and "0 of 184 events" in out["off"], out["off"]


@needs_bundler
def test_an04_the_live_briefing_frame_shows_the_known_line_with_the_title_on_and_off(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const ctx = briefingCtx(smallBundle());
return [brief.DEFAULT_OPTIONS, NONE].map((options) => text(renderToStaticMarkup(React.createElement(briefingView.default, {
  ctx, options, onOptions: () => {}, onExit: () => {}, onExport: () => {}, busy: false, error: null, lastResult: null }))));
""")
    for t in out:
        assert "116 / 305 (38%)" in t and "0 of 184 events" in t, t


@needs_bundler
@needs_web
def test_an04_the_homes_theatre_card_says_where_the_two_ratios_are(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const card = hs.cardFor("ru", null, input);
return { lines: card ? card.lines : null, known: hs.THEATRE_KNOWN };
""", _read("global/manifest.json"))
    assert out["known"] in out["lines"]
    assert re.search(r"oil-strike coverage", out["known"], re.I) and re.search(r"capacity quantified", out["known"], re.I)
    assert not re.search(r"\d", out["known"])


# ---------------------------------------------------------------- AN-10: the footer's event sources

@needs_bundler
def test_an10_the_briefing_footer_credits_the_strike_table_and_the_curated_records(tmp_path_factory):
    footer = _ts(tmp_path_factory, "return brief.SOURCE_FOOTER;")
    assert ("Events: a parsed public strike table (Wikipedia, CC BY-SA 4.0) and curated records citing news and "
            "official sources.") in footer
    assert "Events: Wikipedia (CC BY-SA 4.0)." not in footer


# ---------------------------------------------------------------- AN-05: the Sources tab tiles

SOURCES = """
const sourcesBundle = () => {
  const b = smallBundle({ coverage_detail: { by_year: {}, by_district: {}, evidence_matrix: {}, note: "" },
                          regions: { "RU-VGG": { code: "RU-VGG", name: "Volgograd Oblast" } } });
  return { ...b, taxonomy: { sectors: {}, asset_classes: {} } };
};
const sources = (b, selected) => text(renderToStaticMarkup(React.createElement(tabs.SourcesTab, {
  bundle: b, step: 1, selected, currentDate: "2026-12-01", incidentsByRegion: new Map(), visibleIncidents: [],
  onSelect: () => {}, onTab: () => {} })));
"""


@needs_bundler
def test_an05_the_sources_tiles_name_the_oil_sector_the_window_and_the_after_window_count(tmp_path_factory):
    t = _ts(tmp_path_factory, SOURCES + "return sources(sourcesBundle(), null);")
    for part in ("Oil-sector strikes enumerated (to 30 Jun 2026)", "Reported oil-strike benchmark", "Oil-strike coverage",
                 "37 more oil-sector strikes recorded after 30 Jun 2026", "Other sectors have no benchmark",
                 "184 events in all"):
        assert part in t, (part, t)
    assert "Events enumerated" not in t and "Reported strike total" not in t


@needs_bundler
def test_an05_the_sources_tiles_say_they_are_whole_area_when_a_region_is_selected(tmp_path_factory):
    out = _ts(tmp_path_factory, SOURCES + """
return { region: sources(sourcesBundle(), "RU-VGG"), none: sources(sourcesBundle(), null) };
""")
    assert "whole monitored area, not filtered to Volgograd Oblast" in out["region"]
    assert "Citations (in view)" in out["region"]
    assert "not filtered to" not in out["none"]


@needs_bundler
@needs_web
def test_an05_the_sources_note_quotes_the_served_numerator_definition(tmp_path_factory):
    definition = _read("snapshot.json")["coverage"]["numerator_definition"]
    assert re.search(r"does not say whether it counts Crimea", definition)
    out = _ts(tmp_path_factory, SOURCES + """
const b = sourcesBundle();
const withDef = { ...b, snapshot: { ...b.snapshot, coverage: { ...COVERAGE, numerator_definition: input.def } } };
return { with: sources(withDef, null), without: sources(sourcesBundle(), null) };
""", {"def": definition})
    assert definition in out["with"]
    assert not re.search(r"same universe", out["with"], re.I)
    assert "this build does not state how closely the two count the same strikes" in out["without"]
    assert not re.search(r"same universe", out["without"], re.I)


# ---------------------------------------------------------------- AN-06: Help's recovery label

HELP = """
const data = { facts: { value: input.facts, failed: false }, manifest: { value: input.manifest, failed: false },
               method: { value: input.method, failed: false }, whatsNew: { value: input.whatsNew, failed: false } };
const page = text(renderToStaticMarkup(React.createElement(helpPage.HelpDocument, { data })));
const prose = [];
const walk = (blocks) => {
  for (const b of blocks) {
    if (b.kind === "p") prose.push(b.text);
    else if (b.kind === "list") prose.push(...b.items);
    else if (b.kind === "details") { prose.push(b.summary); walk(b.blocks); }
  }
};
for (const s of content.HELP_SECTIONS) { prose.push(s.answer); walk(s.blocks); for (const sub of s.subsections ?? []) walk(sub.blocks); }
for (const g of Object.values(gloss.GLOSSARY_DETAIL)) prose.push(g.detail);
return { page, prose, label: sd.NO_REPORT_LABEL, someMay: sd.NO_REPORT_SOME_MAY };
"""


def _help_payload():
    return {"facts": _read("global/help_facts.json"), "manifest": _read("global/manifest.json"),
            "method": _read("global/evidence_confidence.json"), "whatsNew": _read("global/whats_new.json")}


@needs_bundler
@needs_web
def test_an06_help_never_contains_the_label_retired_in_iteration_23(tmp_path_factory):
    out = _ts(tmp_path_factory, HELP, _help_payload())
    retired = re.compile(r"no restoration report by the cut-off", re.I)
    assert [s for s in out["prose"] if retired.search(s)] == []
    assert not retired.search(out["page"])
    assert not re.search(r"means none was found", out["page"], re.I)


@needs_bundler
@needs_web
def test_an06_help_quotes_the_current_label_and_the_ribbons_meaning(tmp_path_factory):
    payload = _help_payload()
    out = _ts(tmp_path_factory, HELP, payload)
    page = out["page"]
    assert f"“{out['label']}”" in page
    assert "A model count, not a reporting fact" in page
    assert out["someMay"] in page
    days = payload["facts"]["theatre"]["status_delay_days"]
    if days is not None:
        assert f"a restoration report is used only once it is {days} days old" in page


# ---------------------------------------------------------------- AN-09: unsized facilities on the ribbon

RIBBON = """
const ribbonAt = (step) => renderToStaticMarkup(React.createElement(ribbon.default, {
  bundle: input, step, currentDate: input.national.dates[step], onOpenMethodology: () => {}, onExplain: () => {},
  theatreName: "Russia, Belarus & Crimea", mode: "analyze", onMode: () => {} }));
"""


@needs_bundler
@needs_web
def test_an09_a_sector_cell_names_its_unmeasured_facilities_in_text_and_accessible_name(tmp_path_factory):
    b = _served_bundle()
    html = _ts(tmp_path_factory, RIBBON + "return ribbonAt(input.national.dates.length - 1);", b)
    sectors = b["snapshot"]["explanations"]["sectors"]
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    checked = 0
    for key in b["snapshot"]["sectors_covered"]:
        e = sectors[key]
        if (e.get("unsized_count") or 0) > 0:
            phrase = f"{e['unsized_count']} of {e['contributing_count']} disrupted facilities unmeasured"
            assert phrase in plain, key
            assert re.search(f'aria-label="Explain [^"]*; {re.escape(phrase)}"', html), key
            checked += 1
    # Electric generation (5 of 6 unsized) was the reported case; it must be among those checked.
    assert (sectors["electric_generation"].get("unsized_count") or 0) > 0
    assert checked > 0


@needs_bundler
@needs_web
def test_an09_a_past_step_says_nothing_of_unmeasured_facilities(tmp_path_factory):
    html = _ts(tmp_path_factory, RIBBON + "return ribbonAt(0);", _served_bundle())
    assert "disrupted facilities unmeasured" not in html


# ---------------------------------------------------------------- RE-06, RE-12: Recovery and Costs tabs

RECOVERY = """
const disruption = (status, over = {}) => ({
  asset_id: `plant-${status}`, name: `Plant ${status}`, region_code: "RU-VGG",
  recovery: { incident_id: "x", recovery_status: status, scoring_evidence_kind: "modelled", reconstitution_horizon_days: 150,
    resolved: false, impairment_age_days: 180, observed_days: null, observed_date: null,
    partial_operations_resumed_at: null, partial_or_full: null, estimate_days: null, estimate_used_for_scoring: false,
    what_source_establishes: null, source_confidence: null, recovery_sources: [],
    publication_note: "Status reported as of 31 Jul 2026, released under the delay rule.", ...over },
});
const recoveryBundle = (live) => ({
  national: { dates: ["2026-12-01"], esdi: [4.9], sectors: {} },
  regional: { regions: {} }, regions: [], incidents: [], taxonomy: { sectors: {}, asset_classes: {} },
  snapshot: {
    as_of: "2026-12-01", sectors_covered: [],
    regions: { "RU-VGG": { code: "RU-VGG", name: "Volgograd Oblast", unresolved_count: 0, reconstitution_backlog_days: 0 } },
    recovery_stats: {
      unresolved_count: 48, resolved_count: 0, min_median_episodes: 5, min_sector_median_episodes: 3,
      median_observed_restoration_days: null, median_meaningful: false, observed_restoration_episodes: 9,
      observed_restoration_values: [], median_impairment_age_days: null, impairment_age_sample: 0,
      estimate_episodes: 0, recovery_record_count: 23, evidence_kind_counts: { modelled: 48 }, by_sector: {},
      note: "", full_reconstitution_episodes: 2, substantially_restored_episodes: 8, partial_restart_episodes: 13,
    },
    recovery_events: [], live_disruptions: live,
  },
});
const render = (Tab, b, selected) => text(renderToStaticMarkup(React.createElement(Tab, {
  bundle: b, step: 0, selected, currentDate: "2026-12-01", incidentsByRegion: new Map(), visibleIncidents: [],
  onSelect: () => {}, onTab: () => {} })));
"""


@needs_bundler
def test_re06_the_recovery_tab_lists_a_substantially_restored_facility_on_the_modelled_horizon(tmp_path_factory):
    out = _ts(tmp_path_factory, RECOVERY + """
const b = recoveryBundle([disruption("substantially_restored"), disruption("impaired")]);
return { region: render(tabs.ReconstitutionTab, b, "RU-VGG"), all: render(tabs.ReconstitutionTab, b, null) };
""")
    t = out["region"]
    assert "Plant substantially_restored" in t and "Substantially restored" in t
    assert "No facility in Volgograd Oblast has published recovery evidence" not in t
    # A facility with no released report is still not on the list.
    assert "Plant impaired" not in t
    assert "Plant substantially_restored" in out["all"]


@needs_bundler
def test_re06_the_recovery_tab_keeps_its_old_cases_and_leaves_out_unknown(tmp_path_factory):
    out = _ts(tmp_path_factory, RECOVERY + """
const b = recoveryBundle([disruption("fully_reconstituted", { resolved: true }), disruption("partial_restart"), disruption("unknown")]);
return { all: render(tabs.ReconstitutionTab, b, null),
         empty: render(tabs.ReconstitutionTab, recoveryBundle([disruption("unknown")]), "RU-VGG") };
""")
    assert "Plant fully_reconstituted" in out["all"] and "Plant partial_restart" in out["all"]
    assert "Plant unknown" not in out["all"]
    assert "No facility in Volgograd Oblast has published recovery evidence" in out["empty"]


@needs_bundler
def test_re12_the_costs_tab_says_full_restoration_not_reported(tmp_path_factory):
    t = _ts(tmp_path_factory, RECOVERY + "return render(tabs.CostsTab, recoveryBundle([]), null);")
    assert "Partial restarts reported (full restoration not reported)" in t
    assert "not yet full" not in t


# ---------------------------------------------------------------- ML-08: a quote in its own language

CARD = """
vocab.forgetVocabularies();
vocab.registerVocabularies(input.impacts.vocabularies);
vocab.registerMethod(input.method);
const base = input.impacts.records.find((r) => r.civilian_service_impact.length > 0) ?? input.impacts.records[0];
const withQuote = (says, langs) => {
  const srcs = langs.map((language, i) => ({ ...base.sources[0], ref: `q${i + 1}`, language }));
  return { ...base, sources: srcs, civilian_service_impact: [{
    service: base.civilian_service_impact[0]?.service ?? "electricity", geographic_scope: "national",
    affected: { value: null, unit: "electricity consumers", qualifier: null, source_says: says },
    duration_text: null, source_refs: srcs.map((s) => s.ref) }] };
};
const cardHtml = (says, langs) => renderToStaticMarkup(React.createElement(card.ImpactCard, { record: withQuote(says, langs) }));
"""


def _impacts():
    return {"impacts": _read("global/impacts.json"), "method": _read("global/evidence_confidence.json")}


UK_QUOTE = "переважну більшість споживачів електроенергії в усій країні"


@needs_bundler
@needs_web
def test_ml08_a_ukrainian_quote_is_wrapped_in_bdi_with_its_language(tmp_path_factory):
    html = _ts(tmp_path_factory, CARD + "return cardHtml(input.q, [\"uk\", \"en\"]);", {**_impacts(), "q": UK_QUOTE})
    assert f'<bdi dir="auto" lang="uk">{UK_QUOTE}</bdi>' in html


@needs_bundler
@needs_web
def test_ml08_an_english_paraphrase_is_isolated_but_never_tagged_with_a_foreign_language(tmp_path_factory):
    html = _ts(tmp_path_factory, CARD + "return cardHtml(\"more than 50 cement plants\", [\"fa\"]);", _impacts())
    assert '<bdi dir="auto">more than 50 cement plants</bdi>' in html
    assert 'lang="fa"' not in html


# ---------------------------------------------------------------- ML-09: the theatre search's folding

@needs_bundler
def test_ml09_search_reads_ukrainian_and_belarusian_letters_as_the_russian_ones(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const n = sn.normalizeForSearch;
return [[n("Мінськ"), n("Минськ")], [n("Бєлгород"), n("Белгород")], [n("Ґродно"), n("Гродно")], [n("Київ"), n("Киив")],
        [n("Орёл"), "орел"], [n("Магілёў"), "магилеу"]];
""")
    for got, want in out:
        assert got == want


@needs_bundler
def test_ml09_search_folds_the_kurdish_letter_forms_the_gate_folds(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const n = sn.normalizeForSearch;
return [[n("هەولێر"), n("هه\\u200cولير")], [n("دهۆک"), n("دهوك")], [n("ڕانیە"), n("رانيه")], [n("هەڵەبجە"), n("ههلهبجه")]];
""")
    for got, want in out:
        assert got == want


@needs_bundler
def test_ml09_theatre_search_folds_on_both_sides(tmp_path_factory):
    out = _ts(tmp_path_factory, """
const region = (code, name) => ({ code, name, district: "", country: code.slice(0, 2), esdi_included: true,
                                   centroid: [0, 0], bbox: [0, 0, 0, 0] });
const asset = (name) => ({ asset_id: `a-${name}`, name, asset_class: "substation", region_code: "RU-BEL", lon: 0, lat: 0,
                           source: "OSM", source_url: null });
const index = tsearch.theatreIndex([region("RU-BEL", "Belgorod Oblast"), region("BY-HR", "Grodno Region")],
  [asset("ПС «Магілёў-330»"), asset("Гродна-Паўднёвая"), asset("ПС Белгород-500"), asset("ТЭЦ Орёл"), asset(null)]);
const names = (q) => tsearch.searchTheatre(index, [], q).assets.map((x) => x.a.name);
return { mag1: names("Магилёў"), mag2: names("магилеу"), orel: names("Орел"), pd: names("паудневая"), bel: names("БЕЛГОРОД") };
""")
    assert out == {"mag1": ["ПС «Магілёў-330»"], "mag2": ["ПС «Магілёў-330»"], "orel": ["ТЭЦ Орёл"],
                   "pd": ["Гродна-Паўднёвая"], "bel": ["ПС Белгород-500"]}


# ---------------------------------------------------------------- the browser-tested CSS rules

def _theatre_css():
    return re.sub(r"/\*.*?\*/", "", (SRC / "styles" / "theatre.css").read_text(encoding="utf-8"), flags=re.S)


def _media_blocks(css, query):
    """The inner text of every `@media <query> { ... }` block, braces matched."""
    out = []
    head = f"@media {query} {{"
    at = css.find(head)
    while at != -1:
        i, depth = at + len(head), 1
        start = i
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[start:i - 1])
        at = css.find(head, i)
    return out


def _rules(block):
    """(selectors, declarations) for each plain rule in a block."""
    return [([s.strip() for s in sel.split(",")], decl)
            for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", block)]


PHONE = "(max-width: 640px)"


@pytest.mark.repo_hygiene
def test_an03_the_phone_keeps_the_unbenchmarked_share_and_the_chips_qualifier():
    """theatre-ux.e2e.ts, AN-01 and AN-03 fix round: at 390 px the chip says the changes do not enter
    the index and the unbenchmarked share is on screen. Hidden on a phone, the first screen showed
    the 38% ratio alone beside a headline resting 95% on later events."""
    rules = [r for b in _media_blocks(_theatre_css(), PHONE) for r in _rules(b)]
    for sels, decl in rules:
        if re.search(r"display:\s*none", decl):
            hidden = [s for s in sels if re.search(r"\.known-unbenchmarked$|\.bd-qualifier$", s)]
            assert hidden == [], f"a phone hides {hidden}"
    # The phone hides every .known-label; the unbenchmarked share's own label is shown again.
    assert any(".known-unbenchmarked .known-label" in sels and re.search(r"display:\s*block", decl)
               for sels, decl in rules), "the phone hides the unbenchmarked share's sentence"


@pytest.mark.repo_hygiene
def test_an01_a_phone_briefing_drops_the_sector_toggle():
    """theatre-ux.e2e.ts, wide fallback font: the header grew by the chip's qualifier and the
    unbenchmarked share, and on a phone Briefing the footer caveats reached the legend until the
    sector toggle was dropped there."""
    rules = [r for b in _media_blocks(_theatre_css(), PHONE) for r in _rules(b)]
    assert any('html[data-briefing="on"] .ribbon-more-toggle' in sels and re.search(r"display:\s*none", decl)
               for sels, decl in rules), "a phone Briefing keeps the sector toggle"


@pytest.mark.repo_hygiene
def test_an04_the_briefing_zoom_buttons_and_legend_clear_the_measured_coverage_line():
    """theatre-ux.e2e.ts, desktop: the zoom buttons sit under the frame's measured coverage line
    (--brief-known-bottom, set by Briefing.tsx), and the legend under the header text measured in its
    own column (--brief-legend-top; iteration 24 post-release, round 2: the coverage line's bottom
    alone made it step aside on short laptop screens where the line ends far to its left). The zoom
    rule repeats the drawer-toggle offset rule's `:has()` selector to outrank it; without it the
    buttons sat on the frame's title."""
    css = _theatre_css()
    desktop = [r for b in _media_blocks(css, "(min-width: 641px)") for r in _rules(b)]
    zoom = [(sels, decl) for sels, decl in desktop
            if any(s.endswith(".maplibregl-ctrl-top-left") and 'html[data-briefing="on"]' in s for s in sels)]
    assert zoom, "no Briefing rule moves the zoom buttons"
    assert any(any(":has(.drawer-toggles" in s for s in sels) and "var(--brief-known-bottom" in decl
               for sels, decl in zoom), "the Briefing zoom rule no longer outranks the drawer-toggle offset rule"
    legend = [decl for sels, decl in _rules(css) if 'html[data-briefing="on"] .map-legend' in sels]
    assert legend and all(re.search(r"top:\s*var\(--brief-legend-top", d) for d in legend
                          if "top:" in d), "the Briefing legend no longer clears the measured header text"
    tsx = (SRC / "components" / "Briefing.tsx").read_text(encoding="utf-8")
    assert "--brief-known-bottom" in tsx and '"--brief-legend-top"' in tsx


@pytest.mark.repo_hygiene
def test_rt24_the_briefing_buttons_leave_the_attribution_and_the_frame_its_room():
    """theatre-ux.e2e.ts (iteration 24 post-release, round 2): the buttons covered the map attribution
    at every size and the caveat at 800x600, where the footer ran off the screen. The attribution is
    placed beside or above the buttons (--brief-attrib-right / --brief-attrib-bottom), the footer
    clears both (--brief-foot-clear), and where the map is shorter than the frame needs, the page
    scrolls (data-brief-fit="scroll", --brief-min-map), all measured by Briefing.tsx."""
    css = _theatre_css()
    rules = _rules(css)
    frame = [decl for sels, decl in rules if 'html[data-briefing="on"] .briefing-frame' in sels]
    assert any(re.search(r"padding-bottom:\s*max\(54px,\s*var\(--brief-foot-clear", d) for d in frame), \
        "the briefing footer no longer clears the measured buttons and attribution"
    corner = [decl for sels, decl in rules if 'html[data-briefing="on"] .maplibregl-ctrl-bottom-right' in sels]
    assert any("var(--brief-attrib-right" in d and "var(--brief-attrib-bottom" in d for d in corner), \
        "the attribution stays in the corner under the briefing buttons"
    shell = [decl for sels, decl in rules if 'html[data-layout][data-brief-fit="scroll"] .shell' in sels]
    assert any(re.search(r"grid-template-rows:[^;]*minmax\(var\(--brief-min-map", d) for d in shell), \
        "a briefing frame taller than its map no longer makes the page scroll"
    tsx = (SRC / "components" / "Briefing.tsx").read_text(encoding="utf-8")
    for name in ("--brief-attrib-right", "--brief-attrib-bottom", "--brief-foot-clear", "--brief-min-map",
                 '"data-brief-fit"'):
        assert name in tsx, f"Briefing.tsx no longer sets {name}"
