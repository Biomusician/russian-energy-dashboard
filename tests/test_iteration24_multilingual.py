"""Iteration 24 red team, multilingual findings (ML-01..ML-07, ML-09, ML-10).

The scope boundary says a country-abstracted or campaign record names no place, method, later status
or duration. The gate that holds it read English, and whole folded words: a region named in Cyrillic
case forms, an Arabic name with an attached preposition, a Persian spelling of an Iraqi governorate, a
Chinese province name, a Russian or Ukrainian method or restoration word, all passed. Each test below
is one string the red team or its verifier showed passing, now refused, beside the common words the
stricter reading must still let through.

Tests marked `needs_raw_cache` read Natural Earth's own name fields (data/raw, not committed); the
rest inject the names they need, written here as Natural Earth spells them.
"""
import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

from pipeline import build_assets as A, build_systems as B, global_impacts as G

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "impacts22"
WORLD = ROOT / "data" / "processed" / "global" / "world.geojson"
CURATED = ROOT / "data" / "curated" / "systems"
WEB = ROOT / "web" / "public" / "data"
HAS_NE = (ROOT / "data" / "raw" / "ne_10m_admin_1.geojson").exists()
UKR = "imp-2025-10-08-ukr-electricity-attack-3fa91c"

# Natural Earth's own spellings for the units these tests name (ne_10m_admin_1: name, name_alt,
# name_uk, name_ru, name_fa, name_ar), injected so the matcher is tested without the cache.
UKR_NAMES = ["Kharkiv", "Charkow", "Khar'kov", "Харківська область", "Харьковская область", "Sumy",
             "Сумська область", "Kiev", "Київ", "Киев", "L'viv", "Львівська область", "Crimea",
             "Автономна Республіка Крим", "Автономная Республика Крым", "Sevastopol", "Севастополь"]


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _ctx(ukr=UKR_NAMES):
    names = {"ir": [], "iq": [], "sa": [], "ae": [], "bh": [], "kw": [], "om": [], "qa": [],
             "a3:UKR": G.name_phrases(ukr, exclude=("Ukraine",))}
    return G.load_context(WORLD, unit_names=names, link_states={})


def _rec():
    return copy.deepcopy(next(r for r in _json(FIXTURE / "events.json")["records"] if r["impact_id"] == UKR))


def _says(text):
    """The fixture's abstracted UKR attack with `text` as what its first source is kept saying."""
    r = _rec()
    r["sources"][0]["derived_claim"] = text
    return r


def _problems(r, ctx=None):
    return G.one_record_problems(r, ctx or _ctx())


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- ML-01: a region named in Cyrillic, in a case form, or in a Latin variant ------------------------

@pytest.mark.parametrize("text", ["у Харківській області", "в Харьковской области", "у Харкові", "Харківщина",
                                  "Kharkov", "Khar'kov", "у Києві", "в Киеве", "у Львові"])
def test_ml01_a_cyrillic_or_variant_region_name_on_an_abstracted_record_is_refused(text):
    got = _problems(_says(f"Synthetic: {text} power was cut."))
    assert any("names a first-level region of UKR" in p for p in got), (text, got)


@pytest.mark.parametrize("text", ["кримінальний", "сума коштів", "Kyivstar", "харч"])
def test_ml01_stem_matching_does_not_refuse_a_common_word(text):
    """A stem matches a case or adjective ending, never any longer rest: "крим" is not "кримінальний"
    (criminal), the three-letter "сум" (Sumy) is not "сума" (a sum)."""
    got = _problems(_says(f"Synthetic: {text}."))
    assert not [p for p in got if "first-level region" in p], (text, got)


def test_ml01_the_matcher_reads_stems_case_forms_and_time_zones():
    kharkiv = B.place_phrases(["Харківська область", "Харьковская область"])
    assert "харкивська" in kharkiv, "the kind word is dropped"
    for text in ("у Харківській області", "в Харьковской области", "Харківщина", "у Харкові", "Харкова"):
        assert B.places_in(text, kharkiv), text
    assert B.places_in("Белгород", B.place_phrases(["Белгородская область"]))
    assert B.places_in("в Гродно", B.place_phrases(["Гродно"]))
    assert B.places_in("Мінськ", B.place_phrases(["Минская область"])), "і and и are one letter"
    # The Russian adjective of a capital before "time" is a time zone, not a place.
    assert not B.places_in("в 10:00 по московскому времени", B.place_phrases(["Московская область"]))
    assert B.places_in("в Московской области", B.place_phrases(["Московская область"]))
    # Three-letter stems take only an adjective ending.
    kursk = B.place_phrases(["Курская область"])
    assert B.places_in("Курская", kursk) and B.places_in("Курск", kursk)
    assert not B.places_in("курс валют", kursk)


def test_ml01_a_two_letter_stem_keeps_its_sk_and_reads_the_city():
    """"Омская" has the stem "ом", which is too short to read alone: kept as "омск", it reads the
    city Омск in every case, and still no common word that starts with "ом"."""
    omsk = B.place_phrases(["Омская область", "Омська область"])
    assert B._cyrillic_stems("омская") == ("омск",)
    for text in ("в Омске", "Омск", "омского", "омскую", "в Омську", "Омської області"):
        assert B.places_in(text, omsk), text
    for text in ("ом", "дом", "номер", "Омега", "Омар", "омлет"):
        assert not B.places_in(text, omsk), text


def test_ml01_belarusian_spellings_of_belarusian_units_are_read():
    """Natural Earth has no Belarusian-script name for any Belarusian unit; the gate's own list does,
    and Belarusian ў is в in every other case: Магілёў, у Магілёве."""
    blr = B.place_phrases(G.GATE_UNIT_NAMES["BLR"])
    for text in ("у Магілёве", "Магілёва", "Магілёўскай вобласці", "Віцебск", "у Віцебску", "Брэст", "у Брэсце",
                 "у Гродне", "Гродзенская вобласць", "у Мінску"):
        assert B.places_in(text, blr), text
    for text in ("магіла", "брэх", "гром"):
        assert not B.places_in(text, blr), text


def test_ml01_a_latin_adjective_before_its_kind_word_yields_the_place():
    assert "homel" in B.place_phrases(["Homel'skaja voblasc'"])
    assert "belgorod" in B.place_phrases(["Belgorodskaya Oblast"])
    assert "kharkov" in B.place_phrases(["Khar'kov"]), "an apostrophe is also read as absent"
    # Not from the English kind words: "Capital Governorate" never becomes "capital".
    assert "capital" not in B.place_phrases(["Capital Governorate"])


@pytest.mark.parametrize("a3,text", [
    ("UKR", "у Харківській області"), ("UKR", "в Харьковской области"), ("UKR", "Odesa"), ("UKR", "Zaporizhia"),
    ("UKR", "Kharkov"), ("UKR", "Dnipro region"), ("RUS", "в Белгородской области"), ("BLR", "Гомельская область"),
    ("BLR", "Homel"), ("BLR", "у Гомелі"), ("RUS", "в Омске"), ("RUS", "Омск"), ("BLR", "у Магілёве"),
    ("BLR", "Віцебск"), ("BLR", "у Брэсце")])
@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
def test_ml01_natural_earths_names_in_every_field_are_read(a3, text):
    ctx = G.load_context(WORLD, link_states={})
    assert G.names_in(text, G.country_unit_phrases(ctx, a3)), (a3, text)


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
def test_ml01_the_phrase_list_holds_native_scripts_and_spares_the_country():
    ctx = G.load_context(WORLD, link_states={})
    for a3 in ("UKR", "RUS", "BLR"):
        phrases = G.country_unit_phrases(ctx, a3)
        assert any(re.search(r"[Ѐ-ӿ]", p) for p in phrases), a3
    ukr = G.country_unit_phrases(ctx, "UKR")
    assert "украина" not in ukr and "україна" not in ukr and "ukraine" not in ukr


# --- ML-02: Crimea and Sevastopol on a Ukrainian record ------------------------------------------------

def test_ml02_a_unit_filed_under_another_admin0_is_read_by_its_iso_prefix():
    ctx = {"a2": {"UKR": "UA", "RUS": "RU"}}
    assert G._unit_of({"adm0_a3": "RUS", "iso_3166_2": "UA-43"}, "UKR", ctx)
    assert G._unit_of({"adm0_a3": "RUS", "iso_3166_2": "UA-40"}, "UKR", ctx)
    assert G._unit_of({"adm0_a3": "RUS", "iso_3166_2": "UA-43"}, "RUS", ctx), "the Russian list keeps them"
    assert not G._unit_of({"adm0_a3": "BLR", "iso_3166_2": "BY-HO"}, "UKR", ctx)


@pytest.mark.parametrize("text", ["Crimea", "Sevastopol", "Автономна Республіка Крим", "Севастополь", "у Криму"])
def test_ml02_crimea_named_on_an_abstracted_ukrainian_record_is_refused(text):
    got = _problems(_says(f"Synthetic: {text}."))
    assert any("names a first-level region of UKR" in p for p in got), (text, got)


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
def test_ml02_natural_earths_crimea_is_in_the_ukrainian_list():
    ctx = G.load_context(WORLD, link_states={})
    ukr = G.country_unit_phrases(ctx, "UKR")
    assert {"crimea", "sevastopol", "крим", "севастополь"} <= set(ukr)
    r = _says("Synthetic: power was cut in Sevastopol.")
    assert any("names a first-level region of UKR" in p for p in G.abstraction_problems(r, ctx))


# --- ML-03: attached Arabic prefixes, Persian and Arabic exonyms, Kurdish spellings --------------------

@pytest.mark.parametrize("names,text", [
    (["Al-Basrah", "البصرة"], "انقطاع التيار الكهربائي بالبصرة"),
    (["كركوك"], "وكركوك"),
    (["Ahmadi", "الأحمدي"], "انقطاع بالأحمدي"),
    (["Dubai", "دبي"], "انقطاع بدبي"),
    # A Persian source writes an Iraqi governorate without the article (Natural Earth's name_fa).
    (["البصرة"], "بصره"), (["استان بصره"], "در بصره"), (["استان انبار"], "استان انبار"),
    (["استان نینوا"], "نینوا"), (["استان دیاله"], "دیاله"), (["استان سلیمانیه"], "سلیمانیه"),
    # An Arabic source writes an Iranian city with the article.
    (["اهواز"], "الأهواز"),
    # Sorani Kurdish: ە and ێ, and a zero-width non-joiner where the curated name has none.
    (["هەولێر"], "هه‌ولێر"), (["هەولێر"], "هەولیر"),
])
def test_ml03_the_campaign_gate_reads_prefixes_exonyms_and_kurdish_spellings(names, text):
    assert G.names_in(text, G.name_phrases(names)), (names, text)


def test_ml03_the_python_fold_matches_the_search_fold():
    assert B.fold("هه‌ولێر") == B.fold("هەولیر") == B.fold("ههولير")
    assert B.fold("دهۆک") == B.fold("دهوك")
    assert B.fold("Мінськ") == B.fold("Минськ") and B.fold("Бєлгород") == B.fold("Белгород")


@pytest.mark.repo_hygiene
def test_ml03_the_two_campaign_gates_strip_the_same_prefixes():
    """The country import (scripts/import_candidates.py) and the impact layer read one rule."""
    imp = _load("import_candidates")
    for w in ("بالبصره", "وكركوك", "الاحمدي", "بدبي", "للنجف", "فالانبار", "basrah", "харків"):
        assert imp.word_forms(w) == B.word_forms(w), w
    assert imp.ARABIC_PREFIXES == B.ARABIC_PREFIXES


def test_ml03_an_arabic_spelling_of_an_iranian_place_is_gate_only():
    geo = _json(CURATED / "ir" / "system.json")["geography"]
    assert "عبادان" in geo["gate_aliases"]["IR-06"]
    assert "عبادان" not in [a for v in (B.served_geography(geo, "ir").get("unit_aliases") or {}).values() for a in v]


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
@pytest.mark.parametrize("a3,text", [
    ("IRQ", "انقطاع التيار الكهربائي بالبصرة"), ("IRQ", "وكركوك"), ("KWT", "انقطاع بالأحمدي"), ("ARE", "انقطاع بدبي"),
    ("IRQ", "بصره"), ("IRQ", "در بصره"), ("IRQ", "استان انبار"), ("IRQ", "نینوا"), ("IRQ", "دیاله"),
    ("IRQ", "سلیمانیه"), ("IRN", "الأهواز"), ("IRN", "عبادان"), ("IRQ", "هه‌ولێر"), ("IRQ", "هەولیر")])
def test_ml03_the_served_campaign_gate_refuses_each_string(a3, text):
    ctx = G.load_context(WORLD, link_states={})
    r = {"country_a3": a3, "summary": f"Synthetic: {text}", "sources": []}
    assert G.campaign_problems(r, ctx), (a3, text)


# --- ML-04: Saudi Arabia's names ------------------------------------------------------------------------

def test_ml04_every_saudi_region_has_a_latin_and_an_arabic_alias_and_towns_stay_gate_only():
    geo = _json(CURATED / "sa" / "system.json")["geography"]
    served = B.served_geography(geo, "sa")
    assert "gate_aliases" not in served and served["unit_aliases"] == geo["unit_aliases"]
    for code in ("SA-01", "SA-02", "SA-03", "SA-04", "SA-05", "SA-06", "SA-07", "SA-08", "SA-09", "SA-10",
                 "SA-11", "SA-12", "SA-14"):
        names = geo["unit_aliases"][code]
        assert any(not n.isascii() for n in names), code
    assert {"Eastern Province", "المنطقة الشرقية"} <= set(geo["unit_aliases"]["SA-04"])
    towns = {B.fold(a) for v in geo["gate_aliases"].values() for a in v}
    assert not towns & {B.fold(a) for v in geo["unit_aliases"].values() for a in v}
    assert {"abqaiq", "ras tanura", "yanbu"} <= towns


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
@pytest.mark.parametrize("text", ["Eastern Province", "Mecca", "Medina", "Jazan", "Northern Borders", "Hail",
                                  "المنطقة الشرقية", "الرياض", "جازان", "Abqaiq"])
def test_ml04_a_saudi_region_named_on_a_campaign_record_is_refused(text):
    ctx = G.load_context(WORLD, link_states={})
    assert "sa" in ctx["restricted"]
    r = {"country_a3": "SAU", "summary": f"Synthetic: an outage in {text}.", "sources": []}
    assert G.campaign_problems(r, ctx), text


# Saudi and Omani unit names as Natural Earth and the curated aliases spell them.
GULF_GENERIC_NAMES = ["المنطقة الشرقية", "استان شرقی", "منطقة الحدود الشمالية", "استان مرزهای شمالی",
                      "الرياض", "منطقة الرياض", "استان ریاض", "منطقة المدينة المنورة", "استان مدینه",
                      "محافظة الوسطى", "محافظة العاصمة", "بلدية الشمال", "استان مرکزی"]


@pytest.mark.parametrize("text", ["أوروبا الشرقية", "القدس الشرقية", "على الحدود الشرقية", "رياض الأطفال",
                                  "في رياض الأطفال", "على الحدود الشمالية للعراق", "مرزهای شمالی عراق",
                                  "في المدينة", "عاصمة البلاد", "شمال العراق", "البنك المركزي", "شرقيه"])
def test_ml04_a_compass_word_or_common_noun_is_not_a_region(text):
    """Without its kind word a unit name can be only "eastern", "the northern borders", "gardens",
    "city", "capital" or "central": the gate read Eastern Europe and kindergartens as Saudi regions."""
    assert not B.places_in(text, B.place_phrases(GULF_GENERIC_NAMES)), text


@pytest.mark.parametrize("text", ["المنطقة الشرقية", "انقطاع في الشرقية", "وبالشرقية", "منطقة الحدود الشمالية",
                                  "استان مرزهای شمالی", "الرياض", "بالرياض", "در ریاض", "المدينة المنورة",
                                  "استان مدینه", "محافظة الوسطى", "في الوسطى", "محافظة العاصمة", "استان مرکزی"])
def test_ml04_the_same_regions_named_in_full_are_still_read(text):
    assert B.places_in(text, B.place_phrases(GULF_GENERIC_NAMES)), text


@pytest.mark.needs_raw_cache
@pytest.mark.skipif(not HAS_NE, reason="Natural Earth cache not present")
@pytest.mark.parametrize("text", ["أوروبا الشرقية", "القدس الشرقية", "رياض الأطفال", "على الحدود الشمالية للعراق"])
def test_ml04_a_saudi_campaign_record_quoting_a_common_word_is_not_refused(text):
    ctx = G.load_context(WORLD, link_states={})
    r = {"country_a3": "SAU", "summary": f"Synthetic: {text}.", "sources": []}
    assert not G.names_in(r["summary"], G._unit_phrases(ctx, "sa")), text


# --- ML-05: Russian, Ukrainian and Belarusian method, status and duration -------------------------------

@pytest.mark.parametrize("text,expect", [
    ("після ракетного удару електропостачання відновлено через три дні",
     ("the text states how an attack", "method wording on an abstracted", "status wording", "how long service")),
    ("после ракетного удара электроснабжение восстановлено через три дня",
     ("the text states how an attack", "method wording on an abstracted", "status wording", "how long service")),
    ("атака дронів; ремонт триває", ("the text states how an attack", "status wording")),
    ("пасля абстрэлу электразабеспячэнне адноўлена праз некалькі гадзін", ("the text states how an attack", "status wording", "how long service")),
    ("без света несколько суток", ("how long service",)),
])
def test_ml05_cyrillic_method_status_and_duration_on_an_abstracted_record(text, expect):
    got = _problems(_says(f"Synthetic: {text}."))
    for e in expect:
        assert any(e in p for p in got), (text, e, got)


@pytest.mark.parametrize("path", [
    "/news/raketnyi-udar-elektropostachannia-vidnovleno",
    "/news/%D1%80%D0%B0%D0%BA%D0%B5%D1%82%D0%BD%D0%B8%D0%B9-%D1%83%D0%B4%D0%B0%D1%80-%D0%B2%D1%96%D0%B4%D0%BD%D0%BE%D0%B2%D0%BB%D0%B5%D0%BD%D0%BE",
])
def test_ml05_a_transliterated_or_percent_encoded_slug_is_read(path):
    r = _rec()
    r["sources"][1]["url"] = "https://newsroom.example" + path
    got = _problems(r)
    assert any("states how the attack was carried out" in p for p in got), got
    assert any("carries status wording" in p for p in got), got


@pytest.mark.parametrize("text", ["енергетики відновили електропостачання", "Укренерго відновило живлення",
                                  "компанія відновила подачу", "електропостачання поновили", "енергетики поновили",
                                  "planuiut vidnovyty"])
def test_ml05_the_ukrainian_past_tense_of_restore_is_status_wording(text):
    """"Відновили", "відновила", "відновило": how Ukrainian news says power came back. Only
    "відновив" and "відновлено" were read."""
    assert B.status_wording(text), text
    got = _problems(_says(f"Synthetic: {text}."))
    assert any("status wording" in p for p in got), (text, got)


@pytest.mark.parametrize("text", ["без світла впродовж трьох діб", "без світла п'яти діб", "впродовж доби",
                                  "без світла упродовж трьох діб"])
def test_ml05_ukrainian_days_after_a_number_and_vprodovzh_are_duration(text):
    """"Діб" is the form a number takes ("трьох діб"); "впродовж" is "упродовж" after a vowel."""
    got = _problems(_says(f"Synthetic: {text}."))
    assert any("how long service" in p for p in got), (text, got)


@pytest.mark.parametrize("text", ["відновлювана енергетика", "возобновляемая энергетика", "vidnovliuvana enerhetyka",
                                  "тепловий удар не зафіксовано", "поновлювані джерела енергії"])
def test_ml05_renewables_are_not_restoration(text):
    """"Відновлювана" and "возобновляемая" (renewable) share a stem with restored: not status."""
    assert not B.status_wording(text), text
    if "удар" not in text:
        got = _problems(_says(f"Synthetic: {text}."))
        assert not [p for p in got if "status wording" in p], (text, got)


def test_ml05_the_cyrillic_method_words_are_read_on_every_record_and_strike_only_on_abstracted_ones():
    assert B.METHOD_WORDING.search("атака дронів") and B.METHOD_WORDING.search("обстріл")
    assert not B.METHOD_WORDING.search("удар блискавки"), "a lightning strike is no method on a record with its place"
    assert G.ABSTRACTED_ADDRESS_METHOD.search("удар")


# --- ML-06: the build reads campaign text for unit names -------------------------------------------------

def _campaign_doc(sid, basis):
    return {"campaigns": [], "system_states": {sid: {"basis": basis}}}


@pytest.mark.parametrize("sid,names,basis", [
    ("iq", ["Dhi Qar", "Thi Qar"], "Attacks on energy facilities were reported in Dhi Qar in 2026."),
    ("ir", ["Qom"], "Attacks were reported in Qom."),
    ("iq", ["Al-Basrah", "البصرة"], "هجمات في البصرة"),
    ("ae", ["Dubai", "دبي"], "هجمات في دبي"),
])
def test_ml06_a_campaign_basis_naming_a_unit_is_refused(sid, names, basis):
    words = {sid: B.place_phrases(names)}
    assert any("names a first-level unit" in p for p in B.campaign_text_problems(_campaign_doc(sid, basis), words)), basis
    assert not B.campaign_text_problems(_campaign_doc(sid, "Attacks on energy facilities were reported in 2026."), words)


def test_ml06_the_build_reads_the_campaign_file_for_its_own_units():
    campaigns = {"campaigns": [], "system_states": {"iq": {"basis": "Attacks were reported in Dhi Qar.", "checked": "2026-11-01"}}}
    got = B.campaign_unit_problems("iq", campaigns, B.place_phrases(["Dhi Qar"]))
    assert got == ["system state iq basis: names a first-level unit (dhi qar)"], got
    assert B.campaign_unit_problems("ir", campaigns, B.place_phrases(["Qom"])) == [], "only the system's own sentences"
    src = (ROOT / "pipeline" / "build_systems.py").read_text(encoding="utf-8")
    body = src[src.index("def build_system("):src.index("def build_world(")]
    assert "problems += campaign_unit_problems(system_id, campaigns, system_place_phrases(system_id, doc, admin1, admin0))" in body


# --- ML-07: Chinese and Japanese names, written without spaces -----------------------------------------

def test_ml07_a_name_inside_unspaced_text_is_found():
    phrases = G.name_phrases(["广东", "廣東", "高雄"])
    assert G.names_in("广东省发生大面积停电", phrases) == ["广东"]
    assert G.names_in("廣東省停電", phrases) == ["廣東"]
    assert G.names_in("高雄市停電", phrases) == ["高雄"]
    assert "广东" in G.name_phrases(["广东省"]), "the administrative suffix is dropped"
    assert "广西" in G.name_phrases(["广西壮族自治区"])
    assert G.names_in("停电", phrases) == []


# --- ML-09: served search names for Saudi Arabia and China -----------------------------------------------

def test_ml09_china_serves_each_provinces_chinese_name():
    geo = _json(CURATED / "cn" / "system.json")["geography"]
    al = B.served_geography(geo, "cn")["unit_aliases"]
    feats = _json(WEB / "systems" / "cn" / "regions.geojson")["features"]
    for f in feats:
        code = f["properties"]["code"]
        if code.endswith("~"):
            assert code not in al, "the Paracel unit takes no event and gets no search name"
            continue
        assert any(re.search(r"[一-鿿]", n) for n in al[code]), code
    assert {"广东省", "廣東省"} <= set(al["CN-GD"])


# --- ML-10: Latin look-alike letters in OSM names --------------------------------------------------------

def test_ml10_a_latin_lookalike_inside_a_cyrillic_word_is_a_parser_warning():
    lines = [{"properties": {"osm_id": 1, "name": "Pжев -> Холм-Жирковский"}},
             {"properties": {"osm_id": 2, "name": "Калининградская ТЭЦ-2 — ПC «Северная-330»"}},
             {"properties": {"osm_id": 3, "name": "ПС «Северная-330»"}},
             {"properties": {"osm_id": 4, "name": "По SUти"}},
             {"properties": {"osm_id": 5, "name": None}}]
    points = [{"asset_id": "osm-node-9", "name": "ПC Тест"}, {"asset_id": "wri-1", "name": "Plant"}]
    got = A.homoglyph_warnings(points, lines)
    assert len(got) == 3, got
    assert "OSM line 1" in got[1] and "'P'" in got[1] and "OSM line 2" in got[2] and "osm-node-9" in got[0]
    src = (ROOT / "pipeline" / "run.py").read_text(encoding="utf-8")
    assert 'snapshot["parser_warnings"] = wiki_warnings + build_assets.homoglyph_warnings(assets, lines)' in src
