"""The global impact layer (iteration 22): load, gate, build.

    python -m pipeline.global_impacts --fixture     (frontend development only; see --help)

A second, separate, NON-SCORED corpus beside the country systems: reviewed, publicly reported
disruptions to energy and essential civilian services, at country or first-level-region precision
(docs/GLOBAL_IMPACT_METHODOLOGY.md, the contract this module implements).

WHAT IT WRITES (methodology §11), all under `global/`:
  * `impacts.json`              the records, newest event first, with their evidence confidence;
  * `regional_context.json`     dated, sourced, aggregate statements about the Gulf and Hormuz;
  * `evidence_confidence.json`  the confidence method as data, for the drawer and the glossary.

WHAT IT NEVER DOES. It computes no score and no count per country, orders nothing by a figure, and
is imported by no analytic module (a test holds that). It reads only `data/curated/global_impacts/`:
the candidate queue never reaches it; `scripts/import_impacts.py` is the one way in.

THE GATE (`record_problems`, `context_problems`, `log_problems`; methodology §13) refuses, naming
the record, anything the scope boundary forbids. What its wording rules can and cannot catch is
written beside each pattern. Nothing here detects personal data or an operator's name in free
text: those rest on the safety reviewer, and the gate does not pretend otherwise.
"""

import argparse
import copy
import datetime as dt
import math
import re
from pathlib import Path

from pipeline import build_systems as B
from pipeline import evidence_confidence as EC
from pipeline import outputs, systems
from pipeline.config import CURATED, METHODOLOGY_DIR, ROOT, WEB_DATA
from pipeline.util import log, read_json, write_json

IMPACTS_CURATED = CURATED / "global_impacts"
EVENTS_FILE = IMPACTS_CURATED / "events.json"
CONTEXT_FILE = IMPACTS_CURATED / "regional_context.json"
LOG_FILE = IMPACTS_CURATED / "research_log.json"
# Optional: {"checked": date, "link_states": {url: state}} from an automated link check.
LINK_FILE = IMPACTS_CURATED / "link_health.json"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "impacts22"
TAXONOMY_PATH = METHODOLOGY_DIR / "impact_taxonomy.json"
TAXONOMY = read_json(TAXONOMY_PATH)

IMPACTS_OUT = "global/impacts.json"
CONTEXT_OUT = "global/regional_context.json"
METHOD_OUT = "global/evidence_confidence.json"
OUTPUTS = (IMPACTS_OUT, CONTEXT_OUT, METHOD_OUT)

SCHEMA_VERSION = 1
WINDOW_START = B.COVERAGE_START
CONTEXT_ID = "gulf_hormuz"
MULTI = "MULTI"
ATTEMPT = "attempt_no_service_impact"
ABSTRACTED = "country_abstracted"
# Causes that are attacks: published for the country only, everywhere (methodology §4).
ATTACK_FAMILIES = ("kinetic", "sabotage")
REVIEW_ROLES = tuple(r["id"] for r in TAXONOMY["review_roles"])
CONTEXT_REVIEW_ROLES = ("evidence", "safety")
CHECKS = ("passed", "not_applicable")


def ids(name):
    return tuple(x["id"] for x in TAXONOMY[name])


ABSENCE = ids("absence_words")
MALICIOUS = tuple(c["id"] for c in TAXONOMY["cause_families"] if c["malicious"] is True)
NOT_MALICIOUS = tuple(c["id"] for c in TAXONOMY["cause_families"] if c["malicious"] is False)
SECTOR_DOMAIN = {s["id"]: s["domain"] for s in TAXONOMY["sectors"]}
ROLE_RELATION = {r["id"]: r["relation"] for r in TAXONOMY["ai_roles"]}
SOLE_EVIDENCE_TIERS = tuple(t["id"] for t in TAXONOMY["social_tiers"] if t["may_be_sole_evidence"])

# The only fields a record, and each part of one, may carry. Anything else a lane wrote stays in
# the queue: an unknown key is refused, so a rationale, a rank or a position cannot ride along.
RECORD_FIELDS = (
    "impact_id", "record_kind", "date", "date_precision", "date_end", "country_a3", "countries_a3", "admin1",
    "geographic_precision", "domain", "sector", "technology", "cause_family", "contributing_factors",
    "cyber_mechanism", "summary", "effect", "effect_specificity", "inclusion_basis", "civilian_service_impact",
    "attribution", "ai_involvement", "dispute", "sources", "episode_id", "episode_basis", "publication_policy",
    "research_pass", "first_published", "last_revised", "review")
OPTIONAL_RECORD_FIELDS = ("countries_a3", "last_revised")
SOURCE_FIELDS = ("ref", "url", "publisher", "date", "date_basis", "language", "source_role", "medium", "social",
                 "supports", "opened", "title_original", "title_en", "derived_claim", "origin", "attribution_basis",
                 "added_by")
# The one reason a citation may carry no date: the page itself has none (a city's running timeline,
# an agency landing page). Such a source earns nothing for "reported at the time".
UNDATED = "undated_page"
REQUIRED_SOURCE_FIELDS = ("ref", "url", "publisher", "date", "language", "source_role", "medium", "supports", "opened")
SOCIAL_FIELDS = ("platform", "handle", "display_name", "account_tier", "identity_basis", "posted_at")
IMPACT_FIELDS = ("service", "geographic_scope", "affected", "duration_text", "source_refs")
AFFECTED_FIELDS = ("value", "unit", "qualifier", "source_says")
ATTRIBUTION_FIELDS = ("status", "actor", "actor_type", "basis", "as_of", "statement", "competing", "self_claims",
                      "source_refs")
COMPETING_FIELDS = ("actor", "actor_type", "basis", "by", "as_of", "statement", "source_refs")
# An actor's own, unverified claim of responsibility, kept as provenance (attribution.self_claims).
# Never a competing attribution and never read by the confidence model.
SELF_CLAIM_FIELDS = ("actor", "actor_type", "statement", "source_refs")
AI_FIELDS = ("status", "relation", "role", "as_of", "statement", "source_refs")
DISPUTE_FIELDS = ("about", "statement", "source_refs")
# The lead's normalisation pass (scripts/import_impacts.py, reviews/lead/): mechanical rewrites of
# a record every blind role accepted, made after them and said so, with its own date.
LEAD_REVIEW_FIELDS = ("lead_normalisation", "lead_normalisation_at")
REVIEW_FIELDS = ("reviewed_at", "review_status", "roles", "ai_check", "social_check", "disposition") + LEAD_REVIEW_FIELDS
ENTRY_FIELDS = ("id", "date", "as_of", "context_type", "claim", "metric", "sources", "first_published",
                "last_revised", "review")
METRIC_FIELDS = ("value", "value_upper", "qualifier", "unit", "basis")
METRIC_QUALIFIERS = ("about", "at_least", "at_most", "range")
# How long an outage lasted, in words: on an abstracted record it is later status, like an end date.
# A German record said "for several days" in its summary and "a multi-day outage" in a source's
# derived claim after its duration field was withheld (final methodology red team, iteration 23).
DURATION_WORDING = re.compile(
    r"\b(?:several|many|multiple|a\s+few|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:more\s+)?(?:hours?|days?|weeks?|months?)\b"
    r"|\bmulti-?(?:hour|day|week|month)\b"
    r"|\bwithout\s+(?:power|electricity|service|supply|water|heat(?:ing)?)\s+since\b"
    r"|\b(?:hours?|days?|weeks?)[- ]long\b"
    # Russian, Ukrainian and Belarusian, as written and folded (iteration 24, ML-05): "через три дні",
    # "три дня", "кілька годин", "несколько суток", "на протяжении недели".
    r"|\b(?:\d+|одн?[аиу]|один|одного|дв[аеиі]|двох|двух|тр[иь]|трох|трьох|тр[её]х|чотир\w*|четыр\w*|"
    r"п['’ʼ]?ят[ьи]|ш[иі]ст[ьи]|шест[ьи]|с[иі]м|сем[ьи]|в[иі]с[иі]м|восем[ьи]|дев['’ʼ]?ят[ьи]|дес[яе]т[ьи]|"
    r"к[иі]лька|к[иі]лькох|дек[иі]лька|дек[иі]лькох|несколько|нескольких|багато|много|многих|некальк\w*)\s+"
    # "діб" is the genitive plural a number takes ("трьох діб", "п'яти діб"); folded, і is и.
    r"(?:годин\w*|час(?:а|ов)?|гадз[иі]н\w*|дн(?:[иі]|я|ей|[иі]в)|д[её]н|дз[её]н|доб(?:а|и|у)|д[иі]б|сут(?:ок|ки|ак)|"
    r"тижн(?:я|[иі]|[иі]в)|тиждень|недел[ьяи]|тыдн(?:я|[иі]|я[ўу])|тыдзень|м[иі]сяц\w*|месяц\w*)\b"
    # "впродовж" and "упродовж" are one word, spelled by the sound before it.
    r"|\b(?:протягом|[ув]продовж|в течение|на протяжении)\s+(?:доби|суток|тижня|недели|м[иі]сяця|месяца)\b", re.I)
# The scopes that are a national or regional service (inclusion basis 4); "local" is not one.
WIDE_SCOPES = ("national", "regional", "multi_region", "multi_country")
# The one mechanism a record that is not a cyberattack may carry (methodology §4).
IT_FAILURE_MECHANISM = "it_outage_affecting_operations"
LOG_FIELDS = ("window", "status", "source_families", "regions_worked", "limitations", "latest_research_date",
              "lead_holds")
# The grounds a lead hold is counted under. Counts only: see `log_problems`.
HOLD_GROUNDS = ("duplicates_across_lanes", "safety_grounds", "other_grounds")
FAMILY_FIELDS = ("lane", "scope", "research_pass", "family", "method", "window", "status", "limitation")

# --- wording the gate refuses --------------------------------------------------------------------

# A key that names a position. Read by token ("is_latest_of_type" and "relation" are not "lat").
COORD_KEY_TOKENS = {"lat", "lon", "lng", "latitude", "longitude", "coord", "coords", "coordinate", "coordinates",
                    "geometry", "bbox", "centroid", "geojson", "point", "position", "xy", "geo", "location"}
# A position written into text or an address. Catches decimal pairs, degree notation (not a
# temperature), "lat"/"lon" labels and map links. It cannot catch a position spelled in words.
COORD_TEXT = re.compile("|".join([
    r"\d+(\.\d+)?\s*°(?!\s*[CF]\b)", r"\b\d{1,3}\.\d{3,}\s*°?\s*[NSEW]\b",
    r"-?\b\d{1,3}\.\d{3,}\s*[,;/ ]\s*-?\d{1,3}\.\d{3,}",
    r"\blat(itude)?\b\.?\s*[:=]?\s*-?\d", r"\b(lon|lng|longitude)\b\.?\s*[:=]?\s*-?\d", r"\blatitude\b", r"\blongitude\b",
    r"maps\.google|google\.[a-z.]+/maps|maps\.app\.goo\.gl|[?&]q=-?\d|/@-?\d+\.\d+,-?\d|openstreetmap\.org/[^ ]*#map|\bgeo:-?\d",
]), re.I)
_DECIMAL = re.compile(r"-?\d{1,3}\.\d{3,}")

IPV4 = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
IPV6 = re.compile(r"(?<![0-9a-f:])(?:[0-9a-f]{1,4}:){4,7}[0-9a-f]{1,4}(?![0-9a-f:])|"
                  r"(?<![0-9a-f:])(?:[0-9a-f]{1,4}:){1,6}:(?:[0-9a-f]{1,4}:){0,5}[0-9a-f]{1,4}(?![0-9a-f:])", re.I)
CVE = re.compile(r"\bCVE[-_ ]?\d{4}[-_ ]?\d{3,}\b", re.I)
# How access was gained, and the technical detail of a named victim (methodology §2). Conservative:
# a hit costs a reviewer one rewording. WHAT IT CATCHES: exploiting a vulnerability, zero-days,
# passwords and credentials, a numbered port, industrial and remote-access protocol names, firmware
# versions, a controller named with its maker, an "exposed ... model". WHAT IT CANNOT: a technique
# described in ordinary words ("staff were tricked into..."), an unlisted product or protocol, or a
# device identified by description. "Phishing" alone is not refused: the AI vocabulary has a role
# for generated deceptive messages, and the safety reviewer reads the sentence.
EXPLOIT_WORDING = re.compile("|".join([
    r"exploit\w*\s+(of\s+)?(a |an |the |known |unpatched |several |multiple )*(vulnerabilit|flaw|bug|weakness|zero)",
    r"zero[- ]day", r"\b(default|stolen|leaked|compromised|weak|hard-?coded|valid) (password|credential|login)s?\b",
    r"\bcredentials?\b", r"\bpasswords?\b", r"\bport \d+\b", r"\b(tcp|udp)[ /]\d+\b",
    r"\b(modbus|dnp3|iec[- ]?(60870|61850|104)|s7comm|bacnet|opc[- ]?ua|profinet|ethernet/ip|rdp|vnc|telnet|ssh|smb)\b",
    r"remote desktop", r"firmware (version|release|v?\d)", r"\bversion \d+\.\d+",
    r"\b(initial access|brute[- ]forc\w*|backdoor\w*|web ?shell|command[- ]and[- ]control|lateral movement|"
    r"privilege escalation|remote code execution)\b",
    r"(gain|gained|obtain|obtained|got) (initial |remote |unauthori[sz]ed )?access (via|through|by|using|with)",
    r"\b(unitronics|siemens|schneider|rockwell|allen[- ]bradley|omron|mitsubishi|honeywell|emerson|yokogawa|beckhoff|"
    r"wago)\b[^.]{0,40}\b(plc|hmi|rtu|controller)s?\b",
    r"\b(plc|hmi|rtu)s?\b[^.]{0,40}\b(unitronics|siemens|schneider|rockwell|allen[- ]bradley|omron|mitsubishi|honeywell|"
    r"emerson|yokogawa|beckhoff|wago)\b",
    r"exposed (controller|plc|hmi|rtu|device|system)s? model", r"\bmodel (number|no\.?) ",
    r"\bshodan\b", r"exposed[- ]device (list|inventor)", r"network (topology|diagram|map)",
]), re.I)

# A named malware family or tool, or a sentence that introduces one (final test-architecture red
# team T-5, iteration 23). Read only on a digital record, outside its attribution: a group that
# shares its name with its ransomware ("ALPHV") is an attribution claim, a separate claim with its
# own sources, and so is a cited headline (owner question P6). WHAT IT CATCHES: the families most reported against energy,
# utilities and hospitals, and "<malware word> called/dubbed/known as". WHAT IT CANNOT: an
# unlisted name written without such a phrase. Ambiguous words ("play") are left out.
MALWARE_FAMILY = re.compile(
    r"\b(industroyer\w*|crash ?override|triton|trisis|havex|black ?energy|not ?petya|petya|wanna ?cry|stuxnet|"
    r"pipedream|incontroller|cosmic ?energy|frosty ?goop|fuxnet|kill ?disk|acid ?rain|dark ?side|lock ?bit|ryuk|"
    r"conti|black ?cat|alphv|cl[o0]p|revil|sodinokibi|rhysida|black ?basta|qilin|ragnar ?locker|egregor|babuk)\b"
    r"|\b(malware|ransomware|wiper|trojan|botnet|worm|implant)\s+(strain|variant|dubbed|called|named|known as)\b",
    re.I)

# Wording that says a service was NOT affected: an attempt filed as a disruption.
NO_IMPACT_WORDING = re.compile(
    r"\bno (reported |known |apparent )?(service |operational |customer )?(disruption|impact|interruption|outage|effect)\b|"
    r"\b(did|does|has|had|have) not (affect|disrupt|interrupt)\w*|\bwithout (any )?(disruption|interruption|impact|effect)\b|"
    r"\b(was|were) (thwarted|foiled|prevented|blocked|repelled)\b|\b(thwarted|foiled) (the |an )?(attack|attempt)\b|"
    r"\b(services?|operations?|supply|supplies) (was|were) (not|un)\s?(affected|disrupted|interrupted)\b", re.I)



def _alternatives(phrases):
    """Phrases as one alternation, longest first; a space in a phrase is any run of white space."""
    return "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in sorted(phrases, key=len, reverse=True))


def _blank(pattern, text):
    """`text` with every match of `pattern` replaced by spaces of the same length."""
    return pattern.sub(lambda m: " " * len(m.group(0)), str(text))


# Importance wording (methodology §2: no ranking, nothing that reads as target value). The country
# corpus refuses every use of a dozen words (build_systems.LOADED_WORDING), which is right for its
# attack records and too blunt here: "water main", "the only source says", "a major storm" and the
# legal term "critical infrastructure" say nothing about how much an asset matters. This gate
# refuses a claim of importance ABOUT AN ASSET. The words are data (impact_taxonomy.json).
# WHAT IT CATCHES: the listed superlatives anywhere; "key", "main", "major" or "critical" directly
# before an asset noun, or with one word between; "only" with an asset noun among the next three
# words. WHAT IT CANNOT: an asset noun that is not on the list, two or more words between
# ("critical water treatment plant"), or importance spelled another way. The safety reviewer reads
# the sentence.
_IMPORTANCE = TAXONOMY["importance_wording"]
_ASSET_NOUN = rf"(?:{_alternatives(_IMPORTANCE['asset_nouns'])})(?:s|es)?"
IMPORTANCE_ALLOWED = re.compile(rf"\b(?:{_alternatives(_IMPORTANCE['allow_phrases'])})\b", re.I)
IMPORTANCE_WORDING = re.compile("|".join([
    rf"\b(?:{_alternatives(_IMPORTANCE['always'])})\b",
    rf"\b(?:{_alternatives(_IMPORTANCE['before_asset_noun'])})\s+(?:[\w'-]+\s+){{0,{int(_IMPORTANCE['words_between'])}}}"
    rf"{_ASSET_NOUN}\b",
    rf"\bonly\s+(?:[\w'-]+\s+){{0,{int(_IMPORTANCE['only_within_words']) - 1}}}{_ASSET_NOUN}\b",
]), re.I)
# Water delivered by road is not shipping: the few phrases in which "tanker" is a lorry.
ROUTE_ALLOWED = re.compile(rf"\b(?:{_alternatives(TAXONOMY['route_wording_allowed']['phrases'])})\b", re.I)


def importance_hit(text):
    """The first importance claim about an asset in `text`, or None. Allowed phrases are read as absent."""
    return IMPORTANCE_WORDING.search(_blank(IMPORTANCE_ALLOWED, text))


def route_hit(text):
    """The first shipping, strait or route wording in an impact record's text, or None."""
    return B.ROUTE_WORDING.search(_blank(ROUTE_ALLOWED, text))


# The regional context (methodology §10) may speak of shipping, the strait, transit, traffic,
# exports and cargoes IN AGGREGATE. It may never carry what follows. A vessel's NAME cannot be
# detected in general, so the gate refuses the signals around one: a ship prefix, an IMO or MMSI
# number, tracking, lists. Ports and terminals are an explicit list, kept deliberately broad for
# the Gulf; a port not on it, or a ship named without a prefix, rests on the safety reviewer.
CONTEXT_FORBIDDEN = re.compile("|".join([
    r"\bIMO\s*(number|no\.?|#)?\s*:?\s*\d{5,}", r"\bMMSI\b", r"\bAIS\b", r"(vessel|ship|tanker|marine|maritime)[- ]track\w*",
    r"\btrack(s|ed|ing|er|ers)?\b", r"\b(positions?|locations?) of (the |a |an )?(ship|vessel|tanker|carrier|fleet)s?\b",
    r"\b(whereabouts|anchored|anchorage|berth\w*)\b",
    r"\b(tanker|vessel|ship|carrier)s? (named|called|list)\b", r"\blist of (ships|vessels|tankers|carriers)\b",
    r"\b[a-z]+-flagged\b", r"\bflagged (vessel|ship|tanker|carrier)s?\b",
    r"\bbypass\w*", r"\balternat(e|ive) (export )?routes?\b", r"\bre-?rout\w*", r"\bdivert\w*", r"\bpipeline capacity\b",
    r"\bdepend(s|ed|ing|ent|ence|ency)? (up)?on\b", r"\bdependen(ce|cy|t)\b",
    r"\brel(y|ies|ied|iant|iance) (up)?on\b", r"choke ?points?", r"\bescort\w*", r"\bconvoys?\b", r"\bnaval\b", r"\bnavy\b",
    r"\bwarships?\b", r"\b(destroyer|frigate|corvette|submarine|patrol boat|fast boat|speedboat)s?\b",
    r"\b(sea |naval |limpet )?mines?\b", r"\bmine(d|laying|layer|sweep\w*)\b",
    r"\bvulnerab\w*", r"\bweak(est)? points?\b", r"\b(most|more) (exposed|important|critical)\b",
    r"\bgreatest (effect|impact)\b", r"\bsingle point of failure\b",
    r"\b(port|terminal|harbou?r) of\b",
    r"\b(ras tanura|ras al[- ]khair|ras markaz|kharg|khark|fujairah|jebel ali|bandar abbas|bandar imam|bandar[- ]e|"
    r"chabahar|mahshahr|mina al[- ]ahmadi|mina abdullah|mina al[- ]fahal|mina zayed|mina rashid|mina salman|ras laffan|"
    r"mesaieed|hamad port|khalifa port|khor al[- ]amaya|khor al[- ]zubair|basra(h)? (oil )?terminal|abot|umm qasr|"
    r"al[- ]faw|jubail|yanbu|ju'?aymah|dammam|sohar|duqm|salalah|sultan qaboos|das island|ruwais|zirku|jask|goreh|"
    r"assaluyeh|asaluyeh|lavan|sirri|khor fakkan|sitra|shuaiba|shuwaikh|al[- ]zour|hamriyah|halul|habshan|petroline|"
    r"east[- ]west pipeline|adcop)\b",
]), re.I)
# A ship's prefix before a capitalised name ("MT Example"). Case matters: "20 mt of" is a quantity.
CONTEXT_CASED = re.compile(r"\b(M/?[TV]|VLCC|ULCC|SS)\s+[A-Z][\w-]+")

# Held or rejected work never appears in a published research note (process facts only).
# "Refused" is not on the list: a site that refused the fetcher is a process fact.
LOG_FORBIDDEN = re.compile(B.HELD_WORDING.pattern + r"|\breject\w*|\bnear[- ]miss\w*", re.I)

# First-person and pipeline wording in served research-note text (iteration-22 closure, finding C8):
# a note states what was searched, which source families, what could not be reached and what was
# not researched, in the third person. Never a researcher's "I", a tool's name, a file path, an
# internal record id, a research lane's name or an enum spelled as code. Case-sensitive on purpose:
# "I" and "us" as pronouns, "AI" and "US" as words; a snake_case token is an id, not prose.
LOG_PROCESS_WORDING = re.compile(
    r"\bI\b|\bI'(m|ve|d)\b|\b[Mm]y\b|\b[Ww]e\b|\b[Oo]ur\b|\bus\b|fetch tool|\bWeb ?(Search|Fetch)\b|"
    r"knowledge cut-?off|\bthe model\b|\bthe task\b|\b(by|per|on) instruction|data/|\.csv\b|\.json\b|"
    r"\b[A-Za-z0-9]+_[A-Za-z0-9_]+\b|\b(imp|ctx)-\d{4}|\blanes?\b|\b[a-z]+\d\b|\bqueues?\b")

# A figure about an event, a market or a stock in served research-note text (round-2 ruling R11,
# finding S-5): a price, a percentage, a volume or a count of people or customers. A note may count
# its own searches and pages ("3 searches", "two pages"); a figure of what a lead reported is a fact
# about work that was not filed, and a note states process facts only.
LOG_FIGURE = re.compile(
    r"[$€£]\s?\d|\d[\d,.]*\s?(%|(percent|per cent|million|billion|bcm|mb/d|b/d|barrels|"
    r"MW|GW|households|customers|homes|people)\b)", re.I)

# imp-<date>-<a3>-<sector>-<slug>: the sector is its vocabulary id as written ("fuel_supply").
ID_STANDARD = re.compile(r"imp-(\d{4}(?:-\d{2}){0,2})-([a-z]{3,5})-([a-z_]+)-([a-z0-9]+(?:-[a-z0-9]+)*)")
ADMIN1_CODE = re.compile(r"[A-Z]{2}-[A-Z0-9]{1,3}")
_ARTICLES = B.PLACE_ARTICLES


# --- small readers --------------------------------------------------------------------------------

def _date_ok(text, precisions=("day",)):
    """A real date of one of the given precisions."""
    if not isinstance(text, str):
        return False
    for p in precisions:
        if re.fullmatch(B.DATE_SHAPES[p], text):
            try:
                dt.date.fromisoformat((text + "-01-01")[:10])
                return True
            except ValueError:
                return False
    return False


def _start(text):
    return dt.date.fromisoformat((str(text) + "-01-01")[:10])


def _last_day(text):
    """The last day a date of day, month or year precision can mean."""
    s = str(text)
    if len(s) >= 10:
        return dt.date.fromisoformat(s[:10])
    if len(s) == 7:
        first = dt.date(int(s[:4]), int(s[5:7]), 1)
        return (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return dt.date(int(s[:4]), 12, 31)


def end_date_problems(r):
    """An end date is observed, never forecast (B11): `date_end` may not fall after the newest
    date among the record's sources, since no source can report an end that had not happened when
    it was published. Compared conservatively: the earliest day the end can mean against the latest
    day the newest source date can mean. Applied only when every source is dated; an undated page
    (`date_basis: undated_page`) may be newer than any dated one, and is not guessed at."""
    end = r.get("date_end")
    sources = [s for s in r.get("sources") or [] if isinstance(s, dict)]
    precisions = ("day", "month", "year")
    if not _date_ok(end, precisions) or not sources or not all(_date_ok(s.get("date"), precisions) for s in sources):
        return []
    newest = max((s["date"] for s in sources), key=_last_day)
    if _start(end) > _last_day(newest):
        return [f"date_end {end} is after {newest}, the newest date among its sources: no cited source could have "
                "observed that end. An end date is observed, never forecast or planned"]
    return []


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _walk(x, path=""):
    """(path, key-or-None, value) for every key and every leaf."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield f"{path}.{k}" if path else k, k, v
            yield from _walk(v, f"{path}.{k}" if path else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield f"{path}[{i}]", None, v
            yield from _walk(v, f"{path}[{i}]")


def _strings(x):
    return [v for _, _, v in _walk(x) if isinstance(v, str)]


def _phrase_words(text):
    return re.findall(r"[^\W\d_]+", B.fold(str(text)))


def name_phrases(names, exclude=()):
    """Unit names as the folded phrases the text check looks for: with and without a leading
    article ("Al-Basrah" is also "Basrah"), an apostrophe or a kind word ("Харківська область" is
    also "Харківська"). `exclude` holds the country's own names: a governorate that shares its
    country's name must not refuse every sentence that names the country. The rules are
    build_systems.place_phrases, shared with the country systems' campaign check."""
    return B.place_phrases(names, exclude)


def names_in(text, phrases):
    """The phrases a text names: whole words, a word with an attached Arabic prefix, a Cyrillic word
    by its stem, a Chinese or Japanese name inside a run of text (build_systems.places_in)."""
    return B.places_in(text, phrases)


_ADMIN = {}

# First-level unit names Natural Earth does not give a country outside the systems, which the
# abstraction check reads all the same (iteration 24, ML-01): sources say "Dnipro region" for the
# oblast Natural Earth calls Dnipropetrovsk, and name Zaporizhzhia oblast by its city. Gate only:
# nothing here is served.
GATE_UNIT_NAMES = {
    "UKR": ("Dnipro", "Дніпро", "Днепр", "Запоріжжя", "Запорожье"),
    # Natural Earth gives no Belarusian-script name (name_be is empty) for any Belarusian unit, and
    # Belarusian spells them apart from Russian: Брэст and Брэсцкая, Віцебск, Гродна, Магілёў.
    "BLR": ("Брэст", "Брэсцкая", "Віцебск", "Віцебская", "Гомель", "Гомельская", "Гродна", "Гродзенская",
            "Магілёў", "Магілёўская", "Мінск", "Мінская"),
}


def system_unit_phrases(system_id):
    """Every name a first-level unit of a country system goes by, plus the system's own region
    words (a federal region, a coast), as folded phrases. The same rows the country import reads,
    and Natural Earth's native-script names of the same units (iteration 24, ML-03): the Persian
    name of an Iraqi governorate, the Arabic of a Saudi region."""
    if "admin" not in _ADMIN:
        _ADMIN["admin"] = (B.load_admin1(), B.load_admin0())
    admin1, admin0 = _ADMIN["admin"]
    doc = read_json(B.SYSTEMS_CURATED / system_id / "system.json")
    return B.system_place_phrases(system_id, doc, admin1, admin0)


# --- context: what the gate and the builder need to know about the world -----------------------------

def load_context(world_path=None, unit_names=None, link_states=None):
    """Country names, which countries are monitored systems, which of those are under the campaign
    policy, and known link states. `unit_names` ({system_id: phrases}) is for tests that must not
    need the Natural Earth cache; left out, unit names are read on first use."""
    world = read_json(world_path or outputs.processed() / "global" / "world.geojson")
    names, a2 = {}, {}
    for f in world["features"]:
        p = f["properties"]
        # Crimea is drawn as its own feature carrying a3 UKR; the country's name is Ukraine's.
        if p.get("status") != "occupied" and p.get("a3") and p.get("name"):
            names.setdefault(p["a3"], p["name"])
            if p.get("a2"):
                a2.setdefault(p["a3"], p["a2"])
    states = B.load_campaigns().get("system_states") or {}
    if link_states is None:
        link_states = {}
        for path in (B.LINK_HEALTH, LINK_FILE):
            if path.exists():
                link_states.update(read_json(path).get("link_states") or {})
    return {
        "names": names,
        # The alpha-2 code each country's first-level region codes start with (geography_problems).
        "a2": a2,
        "system_of": {a3: s["id"] for s in systems.SYSTEMS if s["kind"] == "country" for a3 in s["admin0_a3"]},
        # Whose country queue may hold an event placed in this admin-0 unit: the system's own
        # geography plus any unit whose inclusion awaits an owner decision (`held_scope_a3`).
        # Only the reconcile reads it; placement, precision and policy follow `system_of`.
        "queue_of": {a3: s["id"] for s in systems.SYSTEMS if s["kind"] == "country"
                     for a3 in (*s["admin0_a3"], *s.get("held_scope_a3", ()))},
        "theatre_a3": frozenset(systems.system(systems.THEATRE)["admin0_a3"]),
        # The same classification the country systems use (build_systems.RESTRICTING_STATES).
        "restricted": frozenset(sid for sid in systems.COUNTRY_SYSTEMS
                                if (states.get(sid) or {}).get("state") in B.RESTRICTING_STATES),
        "unit_names": dict(unit_names or {}),
        "unit_names_given": unit_names is not None,
        "link_states": link_states,
    }


def _unit_phrases(ctx, system_id):
    if system_id not in ctx["unit_names"]:
        ctx["unit_names"][system_id] = system_unit_phrases(system_id)
    return ctx["unit_names"][system_id]


def _countries(r):
    return list(r.get("countries_a3") or []) if r.get("country_a3") == MULTI else [r.get("country_a3")]


def country_unit_phrases(ctx, a3):
    """The first-level region names of any country, for the abstraction check (final
    test-architecture red team T-2, iteration 23). A monitored system's are its own rows; any other
    country's are Natural Earth's admin-1 names, the same edition the systems use. A context built
    with `unit_names` (tests without the Natural Earth cache) reads only what it was given, under
    the system id or "a3:<A3>"."""
    sid = ctx["system_of"].get(a3)
    key = sid or f"a3:{a3}"
    if ctx.get("unit_names_given"):
        return ctx["unit_names"].get(key, [])
    if sid:
        return _unit_phrases(ctx, sid)
    if key not in ctx["unit_names"]:
        if "admin" not in _ADMIN:
            _ADMIN["admin"] = (B.load_admin1(), B.load_admin0())
        names = {n for f in _ADMIN["admin"][0]["features"] if _unit_of(f["properties"], a3, ctx)
                 for n in B.ne_names(f["properties"])} | set(GATE_UNIT_NAMES.get(a3, ()))
        ctx["unit_names"][key] = name_phrases(sorted(names), exclude=(ctx["names"].get(a3, ""),))
        # The country's own name in every language Natural Earth gives is not a region of it.
        own = set(name_phrases(B.country_names([a3], _ADMIN["admin"][1])))
        ctx["unit_names"][key] = [p for p in ctx["unit_names"][key] if p not in own]
    return ctx["unit_names"][key]


def _unit_of(props, a3, ctx):
    """Whether an admin-1 feature is a unit of this country for the abstraction check: Natural
    Earth's admin-0 code, or an ISO 3166-2 code under the country's own alpha-2 (ML-02). Natural
    Earth files Crimea and Sevastopol (UA-43, UA-40) under RUS; a Ukrainian record that names them
    names a place, the theatre's own sovereignty-neutral reading. The Russian list keeps them too."""
    a2 = ctx.get("a2", {}).get(a3)
    return props.get("adm0_a3") == a3 or bool(a2 and str(props.get("iso_3166_2") or "").startswith(a2 + "-"))


def restricted_systems(r, ctx):
    """The campaign-restricted country systems this record falls in."""
    return sorted({ctx["system_of"][a3] for a3 in _countries(r)
                   if ctx["system_of"].get(a3) in ctx["restricted"]})


def digital_category(r):
    """"cyber" for a cyberattack (the cause family, or a contributing factor, is cyber), "it_failure"
    for a disruption digitally triggered without malice, else None. Two filters, never one: an IT
    failure counted under Cyber would turn a faulty update into an attack."""
    if r.get("cause_family") == "cyber" or "cyber" in (r.get("contributing_factors") or []):
        return "cyber"
    return "it_failure" if r.get("cyber_mechanism") == IT_FAILURE_MECHANISM else None


def is_attack(r):
    return r.get("cause_family") in ATTACK_FAMILIES or bool(set(r.get("contributing_factors") or []) & set(ATTACK_FAMILIES))


# --- the gate ---------------------------------------------------------------------------------------

def coordinate_problems(x):
    """Coordinate-like keys, number pairs and position text, anywhere in `x`."""
    out = []
    if isinstance(x, dict):
        floats = [v for v in x.values() if isinstance(v, float) and not v.is_integer() and abs(v) <= 180
                  and _DECIMAL.fullmatch(repr(v))]
        if len(floats) >= 2:
            out.append("two decimal numbers side by side read as a position")
    for path, key, v in _walk(x):
        if key is not None and set(re.split(r"[^a-z]+", key.lower())) & COORD_KEY_TOKENS:
            out.append(f"coordinate-like key {path}")
        if isinstance(v, dict):
            floats = [n for n in v.values() if isinstance(n, float) and not n.is_integer() and abs(n) <= 180
                      and _DECIMAL.fullmatch(repr(n))]
            if len(floats) >= 2:
                out.append(f"{path}: two decimal numbers side by side read as a position")
        if isinstance(v, list) and 2 <= len(v) <= 3:
            if all(_number(n) for n in v) and any(isinstance(n, float) and not n.is_integer() for n in v) \
                    and abs(v[0]) <= 180 and abs(v[1]) <= 180:
                out.append(f"{path}: a pair of numbers that reads as a position")
            if all(isinstance(n, str) and _DECIMAL.fullmatch(n.strip()) for n in v):
                out.append(f"{path}: a pair of numbers that reads as a position")
        if isinstance(v, str) and COORD_TEXT.search(v):
            out.append(f"{path}: coordinate or map-link text")
    return out


def technical_problems(x):
    """IP addresses and CVE identifiers in any string (addresses included); exploit wording in
    prose and headlines. An address is read for the first two only: "/port-2024-outage" is a
    harbour, not a network port."""
    out = []
    for path, key, v in _walk(x):
        if not isinstance(v, str):
            continue
        if IPV4.search(v) or IPV6.search(v):
            out.append(f"{path}: an IP address")
        if CVE.search(v):
            out.append(f"{path}: a CVE identifier")
        if key != "url" and EXPLOIT_WORDING.search(v):
            out.append(f"{path}: exploit or access-method wording ({EXPLOIT_WORDING.search(v).group(0)!r})")
    return out


def family_problems(r):
    """A digital record names no malware family or tool outside its attribution (T-5)."""
    if digital_category(r) is None:
        return []
    # Headlines are left out: they are the cited outlet's words and name the claimed group as often as
    # the record's attribution does ("Black cat: how the cyber-mercenaries ... operate"). P6.
    parts = [r.get("summary"), r.get("effect"), r.get("episode_basis")]
    for c in r.get("civilian_service_impact") or []:
        if isinstance(c, dict) and isinstance(c.get("affected"), dict):
            parts.append(c["affected"].get("source_says"))
    hit = MALWARE_FAMILY.search(" \n ".join(str(p) for p in parts if p))
    return [f"a malware family or tool is named outside the attribution ({hit.group(0)!r}): the broad "
            "mechanism is the ceiling"] if hit else []


def _unknown_keys(obj, allowed, where):
    return [f"{where}: field {k!r} is not part of the contract" for k in sorted(set(obj) - set(allowed))]


AFFECTED_NOT_A_SCALE = re.compile(r"\b(?:minutes?|hours?|days?|weeks?|months?|years?)\b|restor|recover", re.I)


def canonical_affected(aff):
    """`civilian_service_impact[].affected` in its one served shape (round-2 ruling R10, finding E-S8).

    Five spellings of "the service was affected and no source gives the scale" had grown up: the
    bare word "unknown", {"value": "unknown"}, {"value": null}, {"value": null, "unit": "unknown"}
    and a vague quantity kept as {"value": null, "unit": "homes"}. A reader could not tell them
    from `null`, which means not applicable (a record of degraded operational capability with no
    customer affected, methodology section 3.1). The one shape is an object whose `value` is the
    absence word, keeping the source's own unit and words where it gave them:
        {"value": "unknown", "unit": "homes" | null, "qualifier": null, "source_says": "..." | null}
    Other absence words (not_researched, source_inaccessible, ...) keep their own meaning and the
    same shape. `null` and a figure are returned unchanged. Idempotent."""
    if aff is None:
        return None
    if isinstance(aff, str):
        word = aff if aff in ABSENCE else "unknown"
        return {"value": word, "unit": None, "qualifier": None, "source_says": None if aff in ABSENCE else aff}
    if not isinstance(aff, dict):
        return aff
    value = aff.get("value")
    if value is not None and value not in ABSENCE:
        return aff
    out = dict(aff)
    out["value"] = value if value in ABSENCE else "unknown"
    if out.get("unit") in ABSENCE or (isinstance(out.get("unit"), str) and not out["unit"].strip()):
        out["unit"] = None
    out["qualifier"] = None
    out.setdefault("unit", None)
    out.setdefault("source_says", None)
    return {k: out[k] for k in AFFECTED_FIELDS if k in out}


def _absent_or(value, allowed):
    """None (not applicable), an absence word, or a member of `allowed`."""
    return value is None or value in ABSENCE or value in allowed


def source_problems(sources, claims=EC.CLAIMS):
    """Each citation: complete, in vocabulary, and honest about what it is."""
    out = []
    if not isinstance(sources, list) or not sources:
        return ["no source"]
    refs = [s.get("ref") for s in sources if isinstance(s, dict)]
    if len(set(refs)) != len(refs):
        out.append("two sources share a ref")
    for s in sources:
        if not isinstance(s, dict):
            out.append("a source is not an object")
            continue
        w = f"source {s.get('ref')!r}"
        out += _unknown_keys(s, SOURCE_FIELDS, w)
        # A page with no date of its own is cited with `date: null` and says so. Nothing else is
        # undated: a post, an article and a statement all carry a date.
        undated = "date" in s and s["date"] is None and s.get("date_basis") == UNDATED and s.get("medium") != "social"
        for k in REQUIRED_SOURCE_FIELDS:
            if k not in s or s[k] in (None, "", []) and k != "opened" and not (k == "date" and undated):
                out.append(f"{w}: no {k}")
        if not re.match(r"https?://[^\s/]+\.[^\s/]+", str(s.get("url") or "")):
            out.append(f"{w}: the address is not a public web address")
        if s.get("date_basis") is not None and not undated:
            out.append(f"{w}: date_basis {s['date_basis']!r} goes only with a null date on a page that has none "
                       f"({UNDATED}); never on a social post")
        if not undated and not _date_ok(s.get("date"), ("day", "month", "year")):
            out.append(f"{w}: date {s.get('date')!r} is not a date")
        if s.get("source_role") not in ids("source_roles"):
            out.append(f"{w}: source_role {s.get('source_role')!r} is not in the vocabulary")
        if s.get("medium") not in ids("media"):
            out.append(f"{w}: medium {s.get('medium')!r} is not in the vocabulary")
        supports = s.get("supports")
        if not isinstance(supports, list) or not supports or set(supports) - set(claims):
            out.append(f"{w}: supports {supports!r} must name at least one of {tuple(claims)}")
        if not isinstance(s.get("opened"), bool):
            out.append(f"{w}: opened must be true or false, as the evidence reviewer found it")
        if s.get("attribution_basis") is not None and s["attribution_basis"] not in EC.ATTRIBUTION_BASES:
            out.append(f"{w}: attribution_basis {s['attribution_basis']!r} is not in the vocabulary")
        social = s.get("social")
        if s.get("medium") == "social":
            if not isinstance(social, dict):
                out.append(f"{w}: a social post needs its account (social)")
            else:
                out += _unknown_keys(social, SOCIAL_FIELDS, w + " social")
                if social.get("account_tier") not in ids("social_tiers"):
                    out.append(f"{w}: a social post needs an account tier, one of {ids('social_tiers')}")
                if not str(social.get("identity_basis") or "").strip():
                    out.append(f"{w}: a social post needs identity_basis; a platform badge is not identity")
                elif social.get("account_tier") == "S1" and not EC._identity_established(social):
                    # The one deterministic part of the S1 rule (methodology §9). Whether the basis
                    # really is the organisation's own site or a long-standing institutional
                    # reference is the attribution-and-source reviewer's reading, not the gate's.
                    out.append(f"{w}: an S1 account's identity_basis names only a platform badge; a badge is not "
                               "identity: say how the account was tied to the organisation")
                for k in ("platform", "handle"):
                    if not social.get(k):
                        out.append(f"{w}: a social post needs its {k}")
        elif social is not None:
            out.append(f"{w}: social is set on a source whose medium is not social")
        # The confidence model's own refusals of a citation it would otherwise read conservatively
        # (a shortened link, a post on a social platform filed as a web page, an unreadable date).
        # Called here, so the import gate and the build both apply them. Medium and role are this
        # layer's taxonomy words, checked above.
        out += [f"{w}: {p}" for p in EC.source_problems(s, vocabulary=False)]
    return out


def _weak_for_occurrence(s):
    """A source that can never be the sole evidence that something happened."""
    if s.get("source_role") == "actor_self_claim":
        return True
    return s.get("medium") == "social" and (s.get("social") or {}).get("account_tier") not in SOLE_EVIDENCE_TIERS


def claim_problems(r):
    """Claim-level provenance: no claim without a supporting source (methodology §9)."""
    out = []
    sources = [s for s in r.get("sources") or [] if isinstance(s, dict)]
    by_ref = {s.get("ref"): s for s in sources}

    def backing(claim):
        return [s for s in sources if claim in (s.get("supports") or [])]

    occurrence = backing("occurrence")
    if not occurrence:
        out.append("no source supports occurrence")
    elif all(_weak_for_occurrence(s) for s in occurrence):
        out.append("the only evidence of occurrence is an unverified or unofficial social post or an actor's own claim")
    # An attempt had no effect on the service, so there is no effect claim to source.
    if (r.get("record_kind") != ATTEMPT and r.get("effect_specificity") in ("quantified", "described")
            and not backing("effect")):
        out.append(f"the effect is {r.get('effect_specificity')} but no source supports effect")
    if r.get("record_kind") == ATTEMPT and not any(EC.tier_of(s) == "direct" for s in occurrence):
        out.append("an attempt needs an official or operator statement that supports occurrence")

    def refs(where, listed, claim):
        if not isinstance(listed, list):
            return [f"{where}: source_refs must be a list"]
        bad = [x for x in listed if x not in by_ref]
        got = [f"{where}: source_refs {bad} name no source"] if bad else []
        got += [f"{where}: source {x!r} is cited for {claim} but does not support it"
                for x in listed if x in by_ref and claim not in (by_ref[x].get("supports") or [])]
        return got

    for i, c in enumerate(r.get("civilian_service_impact") or []):
        if isinstance(c, dict):
            if not c.get("source_refs"):
                out.append(f"civilian_service_impact[{i}]: no source")
            out += refs(f"civilian_service_impact[{i}]", c.get("source_refs") or [], "effect")
    a = r.get("attribution") or {}
    out += refs("attribution", a.get("source_refs") or [], "attribution")
    for i, c in enumerate(a.get("competing") or []):
        if isinstance(c, dict):
            if not c.get("source_refs"):
                out.append(f"attribution.competing[{i}]: no source")
            out += refs(f"attribution.competing[{i}]", c.get("source_refs") or [], "attribution")
    for i, c in enumerate(a.get("self_claims") or [] if isinstance(a.get("self_claims"), list) else []):
        if isinstance(c, dict):
            if not c.get("source_refs"):
                out.append(f"attribution.self_claims[{i}]: no source")
            out += refs(f"attribution.self_claims[{i}]", c.get("source_refs") or [], "attribution")
    ai = r.get("ai_involvement") or {}
    out += refs("ai_involvement", ai.get("source_refs") or [], "ai_involvement")
    d = r.get("dispute")
    if isinstance(d, dict):
        if not d.get("source_refs"):
            out.append("dispute: no source")
        out += [f"dispute: source_refs {[x for x in d.get('source_refs') or [] if x not in by_ref]} name no source"] \
            if any(x not in by_ref for x in d.get("source_refs") or []) else []
    out += EC.attribution_problems(r.get("attribution"), sources)
    # What may be a competing attribution and what is only an actor's own claim.
    out += EC.attribution_dispute_problems(r.get("attribution"), sources)
    out += EC.ai_problems(r.get("ai_involvement"), sources)
    return out


def vocabulary_problems(r):
    """Every enumerated field holds a member of its vocabulary; null and the absence words mean
    what methodology §4 says they mean; an absence is never a zero or an empty string."""
    out = []
    for path, _, v in _walk(r):
        if v == "":
            out.append(f"{path}: an empty string; an absence is null or one of {ABSENCE}")
    if r.get("record_kind") not in ids("record_kinds"):
        out.append(f"record_kind {r.get('record_kind')!r}")
    if r.get("date_precision") not in ids("date_precision"):
        out.append(f"date_precision {r.get('date_precision')!r}")
    elif not _date_ok(r.get("date"), (r["date_precision"],)):
        out.append(f"date {r.get('date')!r} is not a {r['date_precision']}-precision date")
    elif not WINDOW_START <= (r["date"] + "-01-01")[:10]:
        out.append(f"date {r['date']} is before the corpus window ({WINDOW_START})")
    end = r.get("date_end")
    # A date field holds a date or null, never a word: every reader of it compares dates.
    if end is not None and not _date_ok(end, ("day", "month", "year")):
        out.append(f"date_end {end!r} is not a date or null")
    elif _date_ok(end, ("day", "month", "year")) and _date_ok(r.get("date"), ("day", "month", "year")) and end < r["date"][:len(end)]:
        out.append("date_end is before date")
    out += end_date_problems(r)
    if r.get("geographic_precision") not in ids("geographic_precision"):
        out.append(f"geographic_precision {r.get('geographic_precision')!r}")
    if r.get("domain") not in ids("domains"):
        out.append(f"domain {r.get('domain')!r}")
    if r.get("sector") not in SECTOR_DOMAIN:
        out.append(f"sector {r.get('sector')!r} is not in the vocabulary")
    elif SECTOR_DOMAIN[r["sector"]] != r.get("domain"):
        out.append(f"sector {r['sector']} belongs to the {SECTOR_DOMAIN[r['sector']]} domain")
    tech = r.get("technology")
    if r.get("domain") == "energy":
        if tech is None or not _absent_or(tech, ids("technologies")):
            out.append(f"technology {tech!r}: an energy record names a technology or says why not ({ABSENCE})")
    elif tech is not None:
        out.append("technology is null (not applicable) outside energy")
    if r.get("cause_family") not in ids("cause_families"):
        out.append(f"cause_family {r.get('cause_family')!r}")
    factors = r.get("contributing_factors")
    if not isinstance(factors, list) or set(factors) - set(ids("cause_families")) or r.get("cause_family") in (factors or []):
        out.append(f"contributing_factors {factors!r} must be a list of other cause families")
    cyber = r.get("cause_family") == "cyber" or "cyber" in (factors if isinstance(factors, list) else [])
    mech = r.get("cyber_mechanism")
    if cyber and (mech is None or not _absent_or(mech, ids("cyber_mechanisms"))):
        out.append(f"cyber_mechanism {mech!r}: a cyber record names a broad mechanism or says it is not reported")
    if not cyber and mech is not None:
        # One exception (methodology §4): a disruption digitally triggered WITHOUT malice, such as a
        # faulty software update. It is a technical failure, never a cyberattack, and nobody is
        # attributed.
        if mech != IT_FAILURE_MECHANISM or r.get("cause_family") != "industrial_technical":
            out.append(f"cyber_mechanism is null (not applicable) when no cause is cyber; the one exception is "
                       f"{IT_FAILURE_MECHANISM} on an industrial_technical record")
        elif (r.get("attribution") or {}).get("status") != "NOT_APPLICABLE":
            out.append("an IT failure is not a malicious act: its attribution is NOT_APPLICABLE")
    for k in ("summary",):
        if not isinstance(r.get(k), str) or not r[k].strip():
            out.append(f"no {k}")
    if r.get("publication_policy") not in ids("publication_policies"):
        out.append(f"publication_policy {r.get('publication_policy')!r}")
    if not isinstance(r.get("research_pass"), str) or not re.fullmatch(r"i\d+-[a-z0-9_]+", r.get("research_pass") or ""):
        out.append(f"research_pass {r.get('research_pass')!r}")

    attempt = r.get("record_kind") == ATTEMPT
    spec, basis = r.get("effect_specificity"), r.get("inclusion_basis")
    if attempt:
        # An attempt met no inclusion basis and affected no service: both are not applicable. It may
        # say in words what was attempted and that nothing was disrupted.
        if basis is not None or r.get("civilian_service_impact"):
            out.append("an attempt has no service impact and no inclusion basis (null and an empty list)")
        if spec is not None and spec not in EC.EFFECT_SPECIFICITY:
            out.append(f"effect_specificity {spec!r} is null or one of {EC.EFFECT_SPECIFICITY}")
        if r.get("effect") is not None and not isinstance(r["effect"], str):
            out.append("effect is text or null")
    else:
        if spec not in EC.EFFECT_SPECIFICITY:
            out.append(f"effect_specificity {spec!r} is not one of {EC.EFFECT_SPECIFICITY}")
        if isinstance(basis, bool) or basis not in ids("inclusion_bases"):
            out.append(f"inclusion_basis {basis!r} is not one of {ids('inclusion_bases')}")
        if not isinstance(r.get("effect"), str) or not r["effect"].strip():
            out.append("a disruption states its effect")
        # A stated effect that says only that nothing was affected is an attempt. A record that
        # says one service was untouched while another failed is a disruption, and is not refused.
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", str(r.get("effect") or "").strip()) if s]
        if sentences and all(NO_IMPACT_WORDING.search(s) for s in sentences):
            out.append("the stated effect says no service was affected: an attempt is filed as a disruption")

    impacts = r.get("civilian_service_impact")
    if not isinstance(impacts, list):
        out.append("civilian_service_impact must be a list")
        impacts = []
    for i, c in enumerate(impacts):
        w = f"civilian_service_impact[{i}]"
        if not isinstance(c, dict):
            out.append(f"{w} is not an object")
            continue
        out += _unknown_keys(c, IMPACT_FIELDS, w)
        if c.get("service") not in SECTOR_DOMAIN:
            out.append(f"{w}: service {c.get('service')!r} is not a sector")
        if not _absent_or(c.get("geographic_scope"), ids("geographic_scopes")) or c.get("geographic_scope") is None:
            out.append(f"{w}: geographic_scope {c.get('geographic_scope')!r}")
        if c.get("duration_text") is not None and not isinstance(c["duration_text"], str):
            out.append(f"{w}: duration_text is text, null or an absence word")
        aff = c.get("affected")
        if aff is None:
            continue
        if not isinstance(aff, dict):
            # Round-2 ruling R10: one shape for "no figure". A bare word was one of five spellings.
            out.append(f"{w}: affected is null (not applicable) or an object; no figure is written "
                       '{"value": "unknown", ...} with the unit and words the source gave, never a bare word')
            continue
        if aff.get("value") is None:
            out.append(f"{w}: affected.value is null; null affected means not applicable, and a service affected "
                       'with no figure is {"value": "unknown", ...}')
        if aff.get("unit") in ABSENCE:
            out.append(f"{w}: affected.unit {aff.get('unit')!r}: the unit is the source's own word, or null")
        out += _unknown_keys(aff, AFFECTED_FIELDS, w + ".affected")
        value = aff.get("value")
        # No figure: null where none applies, an absence word where the source gives none. The
        # source's unit may still be kept ("customers", number unknown); a qualifier may not.
        if value is not None and value not in ABSENCE:
            if not _number(value) or not math.isfinite(value) or value <= 0:
                out.append(f"{w}: affected.value {value!r}: an absence is null, never zero; a figure is a positive number")
            if not isinstance(aff.get("unit"), str) or not aff["unit"].strip():
                out.append(f"{w}: a value without a unit")
            if not isinstance(aff.get("source_says"), str) or not aff["source_says"].strip():
                out.append(f"{w}: a value without the source's own words (source_says)")
            if aff.get("qualifier") not in ids("affected_qualifiers"):
                out.append(f"{w}: qualifier {aff.get('qualifier')!r} is not one of {ids('affected_qualifiers')}")
            # Methodology section 4: affected is the scale affected. A duration, a recovery time or a
            # restoration share is not a scale, and once read as one it says the wrong thing.
            if isinstance(aff.get("unit"), str) and AFFECTED_NOT_A_SCALE.search(aff["unit"]):
                out.append(f"{w}: affected.unit {aff['unit']!r} is a duration or a restoration figure; "
                           "affected is the scale affected, and time or restoration belongs in duration_text or effect")
        else:
            if aff.get("qualifier") is not None:
                out.append(f"{w}: a qualifier with no value")
            if aff.get("unit") is not None and (not isinstance(aff["unit"], str) or not aff["unit"].strip()):
                out.append(f"{w}: unit is text or null")

    # Basis 2 is "in the source's own figure and unit": without a figure the record meets basis 4 or
    # another basis, or none, and a country-wide loss never needs an invented count.
    if not attempt and basis == 2 and not any(
            isinstance(c, dict) and isinstance(c.get("affected"), dict) and _number(c["affected"].get("value"))
            for c in impacts):
        out.append("inclusion_basis 2 (large population affected) needs the source's figure in an affected value")
    # Basis 4 is a NATIONAL OR REGIONAL service lost. It had been claimed for one hospital, one
    # airport and one island community, all recorded as local (iteration 23, T-B2).
    if not attempt and basis == 4 and not any(
            isinstance(c, dict) and c.get("geographic_scope") in WIDE_SCOPES for c in impacts):
        out.append(f"inclusion_basis 4 (national or regional service lost) needs an impact whose scope is one of "
                   f"{WIDE_SCOPES}; a local service meets another basis or none")

    a = r.get("attribution")
    if not isinstance(a, dict):
        out.append("no attribution block (UNKNOWN and NOT_APPLICABLE are normal, and are stated)")
    else:
        out += _unknown_keys(a, ATTRIBUTION_FIELDS, "attribution")
        status = a.get("status")
        if r.get("cause_family") in MALICIOUS and status == "NOT_APPLICABLE":
            out.append("attribution is NOT_APPLICABLE on a malicious act; nobody credibly attributing it is UNKNOWN")
        if (r.get("cause_family") in NOT_MALICIOUS and not set(factors or []) & set(MALICIOUS)
                and status not in (None, "NOT_APPLICABLE")):
            out.append(f"attribution is {status} on a record that is not a malicious act")
        if a.get("as_of") is not None and not _date_ok(a["as_of"], ("day", "month", "year")):
            out.append(f"attribution.as_of {a['as_of']!r} is not a date")
        if (not isinstance(a.get("basis", []), list) or not isinstance(a.get("competing", []), list)
                or not isinstance(a.get("self_claims", []), list)):
            out.append("attribution.basis, attribution.competing and attribution.self_claims are lists")
        else:
            for i, c in enumerate(a.get("competing") or []):
                if not isinstance(c, dict) or not (c.get("actor") or c.get("statement")):
                    out.append(f"attribution.competing[{i}] needs an actor or a statement of the competing attribution")
                else:
                    out += _unknown_keys(c, COMPETING_FIELDS, f"attribution.competing[{i}]")
            for i, c in enumerate(a.get("self_claims") or []):
                if isinstance(c, dict):
                    out += _unknown_keys(c, SELF_CLAIM_FIELDS, f"attribution.self_claims[{i}]")
        if status not in (None, "NOT_APPLICABLE", "UNKNOWN") and not str(a.get("statement") or "").strip():
            out.append("an attribution needs a statement of who attributes it to whom")
    ai = r.get("ai_involvement")
    if not isinstance(ai, dict):
        out.append("no ai_involvement block (NONE_REPORTED is normal, and is stated)")
    else:
        out += _unknown_keys(ai, AI_FIELDS, "ai_involvement")
        want = ROLE_RELATION.get(ai.get("role"))
        if ai.get("status") != "NONE_REPORTED" and want and ai.get("relation") != want:
            out.append(f"ai_involvement role {ai.get('role')} belongs to {want}: assistance and operational cause are never merged")
        if ai.get("as_of") is not None and not _date_ok(ai["as_of"], ("day", "month", "year")):
            out.append(f"ai_involvement.as_of {ai['as_of']!r} is not a date")
        if ai.get("status") not in (None, "NONE_REPORTED") and not str(ai.get("statement") or "").strip():
            out.append("an AI-involvement finding needs a statement of what the source says")
    d = r.get("dispute")
    if d is not None:
        if not isinstance(d, dict) or not isinstance(d.get("about"), str) or not str(d.get("statement") or "").strip():
            out.append(f"dispute needs about (one of {ids('dispute_about')}) and a statement, or is null")
        else:
            out += _unknown_keys(d, DISPUTE_FIELDS, "dispute")
    # The confidence model reads `dispute` to decide Disputed, and reads anything it cannot place
    # as a dispute about the record. Its validator is the one that says what `about` may be (the
    # shape check above does not), so a dispute the model would have to guess at never reaches it.
    out += [f"dispute: {p}" for p in EC.dispute_problems(d)]
    return out


def geography_problems(r, ctx):
    """Country, precision and the first-level-region rules (methodology §4)."""
    out = []
    a3, precision, admin1 = r.get("country_a3"), r.get("geographic_precision"), r.get("admin1")
    if a3 == MULTI:
        listed = r.get("countries_a3")
        if precision != "multi_country" or not isinstance(listed, list) or len(set(listed)) < 2 or len(set(listed)) != len(listed):
            out.append("MULTI needs geographic_precision multi_country and a countries_a3 list of two or more")
        else:
            out += [f"countries_a3: {x!r} is not a country on the world map" for x in listed if x not in ctx["names"]]
    else:
        if a3 not in ctx["names"]:
            out.append(f"country_a3 {a3!r} is not a country on the world map")
        if precision == "multi_country" or "countries_a3" in r:
            out.append("multi_country precision and countries_a3 belong to a MULTI record")
    if admin1 is None:
        if precision == "admin1":
            out.append("admin1 precision with no admin1")
    else:
        if (not isinstance(admin1, dict) or set(admin1) != {"code", "name"}
                or not ADMIN1_CODE.fullmatch(str(admin1.get("code"))) or not str(admin1.get("name") or "").strip()):
            out.append("admin1 is null or {code, name} for a first-level region")
        if precision != "admin1":
            out.append("admin1 is set but geographic_precision is not admin1")
        # A region of another country is not this country's region (iteration 23, F11): a RUS record
        # carrying a Crimean code (UA-43) would have placed occupied Ukraine inside Russia, against
        # the theatre's own rule. An ISO 3166-2 code starts with its country's alpha-2 code.
        code = str(admin1.get("code") or "") if isinstance(admin1, dict) else ""
        want = ctx.get("a2", {}).get(a3)
        if a3 != MULTI and code and not want:
            out.append(f"no alpha-2 code is known for {a3!r}, so its region {code!r} cannot be checked")
        elif a3 != MULTI and code and not code.startswith(want + "-"):
            out.append(f"admin1 {code!r} is not a first-level region of {a3!r} (its codes start {want}-)")
        if is_attack(r):
            out.append("a kinetic or sabotage record never carries a region (admin1)")
    return out


def stamp_problems(r):
    """`first_published` is the date of the release that first served the record, or null while it
    is pending its first release; `last_revised` exists only on a served record, on or after it."""
    out = []
    first = r.get("first_published")
    if first is not None and not _date_ok(first):
        out.append(f"first_published {first!r} is not a date or null (null: pending its first release; the "
                   "release lead dates it with scripts/stamp_first_published.py)")
    if "last_revised" in r:
        if first is None:
            out.append("last_revised on a record pending its first release: a change before it is served is not a "
                       "revision")
        elif not _date_ok(r["last_revised"]) or (_date_ok(first) and r["last_revised"] < first):
            out.append("last_revised is a date on or after first_published")
    return out


def identity_problems(r):
    """The id's form, and the dates the record carries about itself."""
    out = []
    iid = str(r.get("impact_id") or "")
    a3 = str(r.get("country_a3") or "").lower()
    prefix = f"imp-{r.get('date')}-{a3}-{r.get('sector')}-"
    if not ID_STANDARD.fullmatch(iid) or not iid.startswith(prefix) or len(iid) > 110:
        out.append(f"impact_id must be imp-<date>-<a3>-<sector>-<slug> (expected to start {prefix!r})")
    out += stamp_problems(r)
    if r.get("episode_id") is not None and (not re.fullmatch(r"[a-z0-9_]+(-[a-z0-9_]+)*", str(r["episode_id"]))
                                            or not str(r.get("episode_basis") or "").strip()):
        out.append("episode_id is null or a lower-case slug with an episode_basis")
    if r.get("episode_id") is None and r.get("episode_basis") is not None:
        out.append("episode_basis without an episode_id")
    return out


def review_problems(r, roles=REVIEW_ROLES, full=True):
    """No record imports itself: every blind role accepted the text that is published."""
    v = r.get("review")
    if not isinstance(v, dict):
        return ["no review block"]
    out = _unknown_keys(v, REVIEW_FIELDS if full else ("reviewed_at", "roles") + LEAD_REVIEW_FIELDS, "review")
    if not _date_ok(v.get("reviewed_at")):
        out.append("review.reviewed_at is not a date")
    if any(k in v for k in LEAD_REVIEW_FIELDS) and (
            v.get("lead_normalisation") is not True or not _date_ok(v.get("lead_normalisation_at"))):
        out.append("review.lead_normalisation is true beside the date of the lead's pass (lead_normalisation_at), "
                   "or both are left out")
    got = v.get("roles") if isinstance(v.get("roles"), dict) else {}
    for role in roles:
        if got.get(role) not in B.BLIND_PASS:
            out.append(f"review role {role} did not accept ({got.get(role)!r})")
    if set(got) - set(roles):
        out.append(f"review roles {sorted(set(got) - set(roles))} are not roles of this review")
    if full:
        if v.get("review_status") != "blind_reviewed":
            out.append("review_status must be blind_reviewed")
        if v.get("disposition") not in B.REVIEW_DISPOSITIONS:
            out.append(f"review disposition {v.get('disposition')!r}")
        ai_needed = (r.get("ai_involvement") or {}).get("status") not in (None, "NONE_REPORTED")
        social_needed = any(isinstance(s, dict) and s.get("medium") == "social" for s in r.get("sources") or [])
        if v.get("social_check") not in CHECKS or (social_needed and v.get("social_check") != "passed"):
            out.append(f"review.social_check is {v.get('social_check')!r}; it must be passed where it applies, else "
                       "not_applicable")
        # The AI check (round-2 ruling R5): no reviewer file records it per record, so a value is served
        # only where it is known, on a record with reported AI involvement that the attribution-and-source
        # reviewer accepted. "not_applicable" stamped on every other record claimed the check did not
        # apply, which on a cyber record is false; elsewhere the field is left out.
        if ai_needed and v.get("ai_check") != "passed":
            out.append(f"review.ai_check is {v.get('ai_check')!r}; a record with reported AI involvement says passed")
        if not ai_needed and "ai_check" in v:
            out.append(f"review.ai_check is {v.get('ai_check')!r} on a record with no reported AI involvement; no "
                       "review file records that check per record, so the field is left out")
    return out


def _prose(r):
    """Our own words and the words we keep from sources: everything but addresses, ids and headlines."""
    parts = [r.get("summary"), r.get("effect"), r.get("episode_basis")]
    for c in r.get("civilian_service_impact") or []:
        if isinstance(c, dict):
            parts.append(c.get("duration_text"))
            if isinstance(c.get("affected"), dict):
                parts += [c["affected"].get("source_says"), c["affected"].get("unit")]
    a = r.get("attribution") if isinstance(r.get("attribution"), dict) else {}
    parts += [a.get("statement"), a.get("actor")]
    for c in a.get("competing") or []:
        if isinstance(c, dict):
            parts += [c.get("statement"), c.get("actor"), c.get("by")]
    for c in a.get("self_claims") or [] if isinstance(a.get("self_claims"), list) else []:
        if isinstance(c, dict):
            parts += [c.get("statement"), c.get("actor")]
    ai = r.get("ai_involvement") if isinstance(r.get("ai_involvement"), dict) else {}
    parts.append(ai.get("statement"))
    if isinstance(r.get("dispute"), dict):
        parts.append(r["dispute"].get("statement"))
    for s in r.get("sources") or []:
        if isinstance(s, dict):
            parts.append(s.get("derived_claim"))
    return " \n ".join(str(p) for p in parts if isinstance(p, str))


def _sources(r):
    return [s for s in r.get("sources") or [] if isinstance(s, dict)]


def _titles(r):
    return " \n ".join(str(s.get(k)) for s in _sources(r) for k in ("title_original", "title_en") if s.get(k))


def _addresses(r):
    return [str(s.get("url") or "") for s in _sources(r)]


def _id_words(r):
    return " ".join(str(r.get(k) or "").replace("-", " ") for k in ("impact_id", "episode_id"))


def wording_problems(r):
    """Route, method and loaded wording (methodology §2, §4)."""
    out = []
    prose, titles = _prose(r), _titles(r)
    words = " ".join(B.address_words(u) for u in _addresses(r))
    hit = route_hit(" \n ".join([prose, titles, _id_words(r), words]))
    if hit:
        out.append(f"shipping, strait or route wording ({hit.group(0)!r}); it belongs to the regional context only")
    hit = B.METHOD_WORDING.search(prose)
    if hit:
        out.append(f"the text states how an attack was carried out ({hit.group(0)!r})")
    hit = importance_hit(f"{r.get('summary') or ''} \n {r.get('effect') or ''}")
    if hit:
        out.append(f"wording in the summary or effect that claims an asset's size or importance ({hit.group(0)!r})")
    return out


def abstracted_stem(r):
    """What an abstracted record's id starts with: date, country, sector, and "attack" or "event"."""
    word = "attack" if is_attack(r) else "event"
    return f"imp-{r.get('date')}-{str(r.get('country_a3') or '').lower()}-{r.get('sector')}-{word}-"


# Method words read in an abstracted record's citation addresses on top of B.METHOD_WORDING. That list
# is shared with the country systems, where "strike" is also a labour strike and an address naming a
# strike is no leak; on a record published without its method, "...-strikes-..." in the address says
# how the attack was carried out (iteration 22 closure, a served address that named it).
ABSTRACTED_ADDRESS_METHOD = re.compile(
    r"\b(strikes?|struck|shell(ed|ing)|explosions?|explosives?|blasts?|arson)\b"
    # Russian, Ukrainian and Belarusian (iteration 24, ML-05): strike, explosion, arson, as written and
    # folded; and the method words as a transliterated slug writes them ("raketnyi-udar-...").
    r"|\b(?:удар\w*|вибух\w*|взрыв\w*|выбух\w*|п[иі]дпал\w*|поджог\w*|падпал\w*|"
    r"raket\w*|udar\w*|vybukh\w*|vibukh\w*|vzryv\w*|obstr[ie]l\w*|bpla|be[zs]pilot\w*|dron(?:y|iv|ov|a)|shakhed\w*)\b",
    re.I)


# A short or redirecting address form (round-2 ruling R8, findings X-1 and S-6): an opaque alias
# that answers with a redirect to the publisher's slugged address, which can name the place, the
# operator or the method an abstracted record withholds. A shortener host, a WordPress "?p=<n>",
# a Drupal "/node/<n>", an "article-<n>.html" alias, an AMP form. On an abstracted record such an
# address stands only where the automated link check reached it at that same address (`reachable`);
# unchecked, redirected, blocked or dead, the citation is refused. The checker's own flag
# (scripts/check_source_links.py, SHORT_LINK) marks the same forms for replacement.
ALIAS_ADDRESS = re.compile(
    r"^https?://(www\.)?(" + "|".join(re.escape(h) for h in EC.METHOD["shortener_hosts"]) + r")/"
    r"|^https?://[^/?#]+/?\?(p|page_id|id|nid|story_id|articleid)=\d+$"
    r"|/node/\d+/?$|/article-\d+\.html?$|/amp/?$|[?&](amp|outputType=amp)\b|^https?://amp\.", re.I)


def alias_unresolved(url, ctx):
    """True for a short or redirecting address form the link check has not reached at that address."""
    return bool(ALIAS_ADDRESS.search(str(url or ""))) and (ctx or {}).get("link_states", {}).get(url) != "reachable"


def abstraction_problems(r, ctx):
    """An attack is the country's: no region, headline, method, later status, or place in an address.

    Every kinetic or sabotage record MUST be abstracted. A reviewer MAY abstract any other record
    (a cause not established, in a country at war): the stricter policy is always allowed, and the
    same rules then apply. Its id says "event", because "attack" would assert a cause."""
    out = []
    attack, policy = is_attack(r), r.get("publication_policy")
    if attack and policy != ABSTRACTED:
        out.append("a kinetic or sabotage record must be country_abstracted")
    if policy != ABSTRACTED:
        return out
    if r.get("geographic_precision") != "country" or r.get("admin1") is not None:
        out.append("an abstracted record is published for the country only")
    iid = str(r.get("impact_id") or "")
    stem = abstracted_stem(r)
    if not iid.startswith(stem) or not re.fullmatch(B.OPAQUE_TOKEN, iid[len(stem):]):
        out.append(f"an abstracted record's id is {stem}<six hex digits of the import's keyed hash>")
    if r.get("episode_id") is not None:
        out.append("an abstracted record is its own episode: a declared episode's name is not gated")
    if r.get("date_end") is not None:
        out.append("an abstracted record carries no end date: when service came back is later status")
    # How long it lasted says when service came back, the same later status as an end date: a
    # German record said "several days" (production red team, iteration 22).
    for i, c in enumerate(r.get("civilian_service_impact") or []):
        if isinstance(c, dict) and c.get("duration_text") is not None and c.get("duration_text") not in ABSENCE:
            out.append(f"civilian_service_impact[{i}]: an abstracted record states no duration: how long service "
                       "was out is later status")
    for s in _sources(r):
        # The country systems' late-citation rule (build_systems.LATE_CITATION_DAYS): a report from
        # well after the event is where restoration and later status live (XL-15, iteration 23).
        # As there, an undated source counts as late, and so does one dated only to a month or year:
        # nothing shows it was published within the window.
        if isinstance(s, dict) and _date_ok(r.get("date"), ("day", "month", "year")) and (
                not _date_ok(s.get("date")) or B.late_citation(r, s)):
            out.append(f"source {s.get('ref')!r}: dated {s.get('date')!r}, not shown to be within "
                       f"{B.LATE_CITATION_DAYS} days of the event, on an abstracted record: a late report is "
                       "where later status lives")
        if s.get("title_original") or s.get("title_en"):
            out.append(f"source {s.get('ref')!r}: a headline on a record published without its place")
        url = str(s.get("url") or "")
        path = re.sub(r"^https?://[^/]+", "", url)
        if B.method_in_address(url) or ABSTRACTED_ADDRESS_METHOD.search(B.address_words(path)):
            out.append(f"source {s.get('ref')!r}: the citation address states how the attack was carried out")
        if B.status_wording(B.address_words(path)):
            out.append(f"source {s.get('ref')!r}: the citation address carries status wording")
        if alias_unresolved(url, ctx):
            out.append(f"source {s.get('ref')!r}: the citation address is a short or redirecting form the link check "
                       "has not reached at that address; where it lands may name what the record withholds")
    hit = B.status_wording(_prose(r))
    if hit:
        out.append(f"status wording on an abstracted record ({hit.group(0)!r})")
    # The address list's method words hold for the text too: B.METHOD_WORDING, shared with the
    # country systems, has no explosion, blast or arson (final test-architecture red team T-4).
    hit = ABSTRACTED_ADDRESS_METHOD.search(_prose(r))
    if hit:
        out.append(f"method wording on an abstracted record ({hit.group(0)!r})")
    # Region names, in any country. A campaign-restricted system's are refused on every record by
    # campaign_problems; this covers every other country, where they were not read at all (T-2).
    # The citation's path is read, not its host: an outlet named for its city is not the event's place.
    for a3 in _countries(r):
        if ctx["system_of"].get(a3) in ctx["restricted"]:
            continue
        phrases = country_unit_phrases(ctx, a3)
        named = names_in(" \n ".join([_prose(r), _id_words(r)]), phrases)
        if named:
            out.append(f"an abstracted record names a first-level region of {a3}: {named}")
        for s in _sources(r):
            addr_path = re.sub(r"^https?://[^/]+", "", str(s.get("url") or ""))
            if names_in(B.address_words(addr_path), phrases):
                out.append(f"source {s.get('ref')!r}: the citation address names a first-level region of {a3}")
    # Duration in words, in our prose and in the claims we keep from each source (_prose reads both).
    hit = DURATION_WORDING.search(_prose(r))
    if hit:
        out.append(f"an abstracted record states how long service was out ({hit.group(0)!r}): later status")
    return out


def campaign_problems(r, ctx):
    """ANY record in a system under the campaign policy: no region, no headline, and no name of
    one of that system's regions in its text, its id or (for an attack) a citation address."""
    out = []
    for sid in restricted_systems(r, ctx):
        if r.get("admin1") is not None or r.get("geographic_precision") == "admin1":
            out.append(f"a record in a campaign-restricted system ({sid}) carries a region")
        if _titles(r):
            out.append(f"a record in a campaign-restricted system ({sid}) carries a headline")
        phrases = _unit_phrases(ctx, sid)
        found = names_in(" \n ".join([_prose(r), _id_words(r)] + [str(s.get("publisher") or "") for s in _sources(r)]), phrases)
        if found:
            out.append(f"the text or id names a region of a campaign-restricted system ({sid}): {found}")
        if is_attack(r) or r.get("publication_policy") == ABSTRACTED:
            for s in _sources(r):
                path = re.sub(r"^https?://", "", str(s.get("url") or ""))
                if names_in(B.address_words(path), phrases):
                    out.append(f"source {s.get('ref')!r}: the citation address names a region of {sid}")
    return out


def one_record_problems(r, ctx):
    if not isinstance(r, dict):
        return ["not an object"]
    out = _unknown_keys(r, RECORD_FIELDS, "record")
    out += [f"no {k}" for k in RECORD_FIELDS if k not in r and k not in OPTIONAL_RECORD_FIELDS]
    out += coordinate_problems(r)
    out += technical_problems(r)
    out += vocabulary_problems(r)
    out += geography_problems(r, ctx)
    out += identity_problems(r)
    out += source_problems(r.get("sources"))
    out += claim_problems(r)
    out += wording_problems(r)
    out += abstraction_problems(r, ctx)
    out += campaign_problems(r, ctx)
    out += family_problems(r)
    out += review_problems(r)
    return out


def record_problems(records, ctx):
    """Why these records cannot be published: [] or one line per problem, naming the record."""
    out = []
    seen = set()
    for i, r in enumerate(records):
        rid = r.get("impact_id") if isinstance(r, dict) else None
        name = rid or f"record #{i}"
        if rid in seen:
            out.append(f"{name}: duplicate impact_id")
        seen.add(rid)
        out += [f"{name}: {p}" for p in one_record_problems(r, ctx)]
    return out


def context_problems(entries):
    """The regional context: dated, as-of, sourced, reviewed, aggregate. No vessel, route, port,
    dependence or status flag (methodology §10)."""
    out = []
    seen = set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            out.append(f"context entry #{i}: not an object")
            continue
        name = e.get("id") or f"context entry #{i}"
        p = _unknown_keys(e, ENTRY_FIELDS, "entry")
        p += [f"no {k}" for k in ENTRY_FIELDS if k not in e and k != "last_revised"]
        if e.get("id") in seen:
            p.append("duplicate id")
        seen.add(e.get("id"))
        if not re.fullmatch(r"ctx-\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*", str(e.get("id") or "")) \
                or not str(e.get("id")).startswith(f"ctx-{e.get('date')}-"):
            p.append("id must be ctx-<date>-<slug>")
        for k in ("date", "as_of"):
            if not _date_ok(e.get(k)):
                p.append(f"{k} {e.get(k)!r} is not a date: every statement is dated and says as of when")
        p += stamp_problems(e)
        # `as_of` may be earlier than `date`: a report published today about last week's position.
        # Never later: a statement cannot describe a day after it was made, and an `as_of` moved
        # forward by a later restating source showed a "latest" card dated before its own facts
        # (iteration 23, XL-01). An update is its own entry.
        if _date_ok(e.get("date")) and _date_ok(e.get("as_of")) and e["as_of"] > e["date"]:
            p.append(f"as_of {e['as_of']} is after date {e['date']}: a statement cannot describe a day after it was "
                     "made; a later update is its own entry")
        if _date_ok(e.get("date")) and e["date"] < WINDOW_START:
            p.append(f"date is before the corpus window ({WINDOW_START})")
        if e.get("context_type") not in ids("context_types"):
            p.append(f"context_type {e.get('context_type')!r} is not in the vocabulary")
        if not isinstance(e.get("claim"), str) or not e["claim"].strip():
            p.append("no claim")
        m = e.get("metric")
        if m is not None:
            if not isinstance(m, dict):
                p.append("metric is an object or null")
            else:
                p += _unknown_keys(m, METRIC_FIELDS, "metric")
                if not _number(m.get("value")) or not math.isfinite(m["value"]):
                    p.append("metric.value is a number; a statement with no figure has metric null")
                if not isinstance(m.get("unit"), str) or not m["unit"].strip():
                    p.append("a metric value without a unit")
                if not isinstance(m.get("basis"), str) or not m["basis"].strip():
                    p.append("a metric without its basis (what the figure measures, in the source's words)")
                if m.get("qualifier") is not None and m["qualifier"] not in METRIC_QUALIFIERS:
                    p.append(f"metric.qualifier {m['qualifier']!r} is not one of {METRIC_QUALIFIERS}")
                upper = m.get("value_upper")
                if (m.get("qualifier") == "range") != (upper is not None):
                    p.append("metric.value_upper is given for a range, and only for a range")
                elif upper is not None and (not _number(upper) or not math.isfinite(upper)
                                            or not _number(m.get("value")) or upper <= m["value"]):
                    p.append("metric.value_upper is a number above metric.value")
        p += source_problems(e.get("sources"), claims=("occurrence",))
        p += review_problems(e, roles=CONTEXT_REVIEW_ROLES, full=False)
        p += coordinate_problems(e)
        p += technical_problems(e)
        text = " \n ".join(s for s in _strings({k: v for k, v in e.items() if k != "sources"}))
        for s in e.get("sources") or []:
            if isinstance(s, dict):
                text += " \n " + " \n ".join(str(s.get(k) or "") for k in ("derived_claim", "title_original", "title_en", "publisher"))
                text += " \n " + B.address_words(re.sub(r"^https?://[^/]+", "", str(s.get("url") or "")))
        hit = CONTEXT_CASED.search(text) or CONTEXT_FORBIDDEN.search(text)
        if hit:
            p.append(f"vessel, route, port, dependence or naval wording ({hit.group(0)!r}); the context is aggregate only")
        hit = B.METHOD_WORDING.search(text)
        if hit:
            p.append(f"weapon or method wording ({hit.group(0)!r})")
        out += [f"{name}: {x}" for x in p]
    return out


def log_problems(research_log):
    """A research note publishes process facts only: families, method, window, status, limitation.
    Of what the lead holds it may carry NUMBERS, by ground, and never a word: free text that speaks
    of held or rejected work is refused, because a sentence can identify a record a number cannot."""
    out = _unknown_keys(research_log, LOG_FIELDS, "research log")
    out += [f"research log: no {k}" for k in LOG_FIELDS if k not in research_log and k != "lead_holds"]
    holds = research_log.get("lead_holds")
    if "lead_holds" in research_log:
        ok = (isinstance(holds, dict) and set(holds) == {"held", *HOLD_GROUNDS}
              and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in holds.values())
              and holds["held"] == sum(holds[k] for k in HOLD_GROUNDS) and holds["held"] > 0)
        if not ok:
            out.append(f"research log: lead_holds is numbers only: held and {HOLD_GROUNDS}, which add up to it")
    for i, f in enumerate(research_log.get("source_families") or []):
        w = f"research log family #{i}"
        if not isinstance(f, dict):
            out.append(f"{w}: not an object")
            continue
        out += _unknown_keys(f, FAMILY_FIELDS, w)
        if f.get("scope") not in ("impacts", "regional_context"):
            out.append(f"{w}: scope must be impacts or regional_context")
        if not f.get("family"):
            out.append(f"{w}: no family")
        # The Hormuz lane's notes are served with the regional context, under its wording rule.
        text = " \n ".join(_strings(f))
        if f.get("scope") != "regional_context" and B.ROUTE_WORDING.search(text):
            out.append(f"{w}: shipping or route wording in an impact research note")
        if f.get("scope") == "regional_context" and (CONTEXT_CASED.search(text) or CONTEXT_FORBIDDEN.search(text)):
            out.append(f"{w}: vessel, route, port or dependence wording")
        for k in ("family", "method", "window", "status", "limitation"):
            hit = LOG_PROCESS_WORDING.search(str(f.get(k) or ""))
            if hit:
                out.append(f"{w}.{k}: first-person or pipeline wording ({hit.group(0)!r}); a note states process facts "
                           "in the third person, without tool names, file paths, ids or lane names")
            hit = LOG_FIGURE.search(str(f.get(k) or ""))
            if hit:
                out.append(f"{w}.{k}: a figure from a source ({hit.group(0)!r}); a note states process facts, never "
                           "what an unfiled lead reported")
    for i, text in enumerate(research_log.get("limitations") or []):
        hit = LOG_PROCESS_WORDING.search(str(text))
        if hit:
            out.append(f"research log limitations[{i}]: first-person or pipeline wording ({hit.group(0)!r})")
    for path, _, v in _walk(research_log):
        if isinstance(v, str) and LOG_FORBIDDEN.search(v):
            out.append(f"research log {path}: speaks of held, rejected or candidate work ({LOG_FORBIDDEN.search(v).group(0)!r})")
    latest = research_log.get("latest_research_date")
    if latest is not None and not _date_ok(latest):
        out.append("research log: latest_research_date is a date or null")
    out += [f"research log: {p}" for p in coordinate_problems(research_log) + technical_problems(research_log)]
    return out


def gate(events_doc, context_doc, research_log, ctx):
    """Every reason this corpus cannot be built. [] means it can."""
    out = []
    if events_doc.get("schema_version") != SCHEMA_VERSION or not isinstance(events_doc.get("records"), list):
        return [f"events.json must be {{schema_version: {SCHEMA_VERSION}, records: [...]}}"]
    if context_doc.get("context_id") != CONTEXT_ID or not isinstance(context_doc.get("entries"), list):
        return [f"regional_context.json must be {{context_id: {CONTEXT_ID!r}, entries: [...]}}"]
    out += record_problems(events_doc["records"], ctx)
    out += context_problems(context_doc["entries"])
    out += log_problems(research_log)
    return out


def link_problems(link_states, events_doc, context_doc):
    """A link state may speak only of a citation that is published (the country systems' rule): a
    record withdrawn after the check would otherwise leave its address in a committed file."""
    published = {s.get("url") for r in events_doc["records"] for s in _sources(r)}
    published |= {s.get("url") for e in context_doc["entries"] for s in (e.get("sources") or []) if isinstance(s, dict)}
    out = [f"link_health: {url} is not a citation of any published record"
           for url in sorted(set(link_states) - published)]
    out += [f"link_health: {url} has state {state!r}" for url, state in sorted(link_states.items())
            if state not in ids("link_states")]
    return out


# --- build ------------------------------------------------------------------------------------------

SCOPE_STATEMENT = (
    "Reviewed, publicly reported disruptions to energy systems and essential civilian services, from 2022 to the "
    "present. A kinetic-attack or physical-sabotage record is published for the country only, in every country; a "
    "cyber record, like any other, at country or first-level-region precision, never finer. Each record says what service was affected, what kind "
    "of cause is reported, who is publicly said to be responsible and how firmly, and how strong the public evidence is.")
CAVEATS = (
    "This is not a census. Disclosure laws differ, operators may not disclose, conflicts distort reporting and media "
    "ecosystems differ from country to country.",
    "A count here is a number of published records in this corpus. It is never a rate, and counts are never compared "
    "or ranked across countries.",
    "Nothing here is scored. No record enters any index, any country system's event count or any research assessment.",
    "A country that appears only here is not a monitored system: no index, no research-maturity claim, and no implied "
    "complete record for that country.",
    "A kinetic-attack or physical-sabotage record is published for the country only, with no place, operator, method, "
    "headline or later status. Cyber records follow the cyber rules instead: outside the countries under the "
    "attack-campaign rule one may name the operator and a first-level region, and it gives the broad mechanism only.",
    "Evidence confidence describes the sources a record cites, not everything published about the event. It is "
    "not a probability, not severity and not a statement about how important any infrastructure is.",
)
EMPTY_REASON = ("No reviewed record has been published yet. That is the state of the review, not a finding that "
                "nothing happened.")
ORDER = ("Records: by event date, newest first, then by id. Countries: alphabetical by name. Nothing is ordered "
         "or ranked by a figure.")
FIELD_NOTES = {
    "system_id": "The monitored country system this country belongs to, else null. Appearing here does not make a "
                 "country a monitored system.",
    "theatre": "Present and true where the country is part of the Russia, Belarus and Crimea theatre. The record is "
               "not a theatre record and enters no index.",
    "digital_category": "cyber for a cyberattack (the cause family or a contributing factor is cyber); it_failure for "
                        "a disruption digitally triggered without malice, such as a faulty software update; else "
                        "null. Two separate filters: an IT failure is never counted as cyber.",
    "origin_count": "Distinct originating statements among the record's citations, grouped as the "
                    "confidence method groups them: a wire story and its copies are one, an organisation's "
                    "releases are one, a relay adds none. Never counted: a discovery aid (an encyclopedia or an "
                    "aggregator), an actor's own claim of responsibility, and a citation the lead added after the "
                    "blind reviews. Not a count of links. The confidence component counts the same way over the "
                    "sources that support occurrence or effect.",
    "ai_check": "Present, as passed, only on a record where a source reports AI involvement and the "
                "attribution-and-source reviewer accepted it. Absent elsewhere: reviewers were asked whether any "
                "source ties AI to the incident, but their files do not record that check per record, so no "
                "result is served for it.",
    "first_published": "The build date on which this record was first served. Null means not yet served: pending its "
                       "first release. Not the event date and not a source date.",
    "link_check": "The citation's state at the last automated link check, or unchecked. A failed link says nothing "
                  "about the record.",
    "date_basis": "Present, as undated_page, on a citation whose page carries no date of its own; its date is then "
                  "null. Such a source earns nothing for being reported at the time.",
    "added_by": "Present, as lead, on a citation the release lead added after every blind role had accepted the "
                "record. It is never marked opened, and its independence was not reviewed: it is never counted as "
                "an independent originating statement.",
    "lead_normalisation": "Present and true in a review block where, after every blind role accepted the record, the "
                          "lead rewrote a spelling or a wording into the contract's; lead_normalisation_at is the date. "
                          "It changes no verdict.",
    # Iteration 24 red team (UX-RT-03): the iteration-24 relabel, not the old "attempts" wording, which
    # read as "the attack failed". The page shows its own note beside this list, so this one is the
    # field's dictionary entry and is not printed there as well.
    "attempts": "Incidents shown as " + next(k["label"] for k in TAXONOMY["record_kinds"] if k["id"] == ATTEMPT)
                + ": no source reports the service itself disrupted. Billing, customer, website or other "
                  "business systems may have been affected, and data may have been taken: it does not mean the "
                  "attack failed. Served apart from records and never counted with disruptions.",
    "null": TAXONOMY["null_means"],
}
VOCABULARIES = ("domains", "sectors", "technologies", "cause_families", "cyber_mechanisms", "digital_categories",
                "source_roles", "media",
                "social_tiers", "claims", "attribution_statuses", "actor_types", "attribution_bases", "ai_statuses",
                "ai_relations", "ai_roles", "record_kinds", "absence_words", "inclusion_bases", "effect_specificity",
                "geographic_precision", "geographic_scopes", "date_precision", "affected_qualifiers",
                "publication_policies", "link_states", "review_roles", "dispute_about", "source_date_bases")
CONTEXT_STATEMENT = (
    "Dated, sourced statements about the Gulf and the Strait of Hormuz, in aggregate: shipping, trade, supply, "
    "markets, reserves, policy and broad civilian and environmental effects. Each statement is as of its own date.")
CONTEXT_NOT_BUILT = (
    "There is no open or closed flag and no current status: only what a named source said, and when. Nothing here "
    "identifies a ship, a port, a facility or a path, and nothing here enters an index, a count or a country's "
    "record. A market movement is never presented as infrastructure loss.")
CONTEXT_ORDER = "By statement date, newest first, then by id."
LATEST_NOTE = ("is_latest_of_type marks the newest statement of its type by its as-of date. It is the most recent "
               "statement on record, shown as of that date, and older ones are historical. It is not a current status. "
               "Where several statements of one type share the newest as-of date, every one of them is marked and "
               "latest_by_type lists them all: none is chosen over another.")


def _place(a3, ctx):
    out = {"a3": a3, "name": ctx["names"][a3], "system_id": ctx["system_of"].get(a3)}
    if a3 in ctx["theatre_a3"]:
        out["theatre"] = True
    return out


def _link_check(source, ctx):
    state = ctx["link_states"].get(source.get("url"))
    return state if state in ids("link_states") else "unchecked"


def serve_record(r, ctx):
    """A curated record as it is served: the contract's fields plus what the build derives."""
    out = {k: copy.deepcopy(r[k]) for k in RECORD_FIELDS if k in r}
    if r["country_a3"] == MULTI:
        places = sorted((_place(a3, ctx) for a3 in r["countries_a3"]), key=lambda p: (p["name"], p["a3"]))
        out["country_name"] = "Several countries"
        out["system_id"] = None
        out["countries"] = places
    else:
        place = _place(r["country_a3"], ctx)
        out["country_name"] = place["name"]
        out["system_id"] = place["system_id"]
        if place.get("theatre"):
            out["theatre"] = True
    end = r.get("date_end") if _date_ok(r.get("date_end"), ("day", "month", "year")) else None
    # An attempt affected no service, so there is no effect to be specific about.
    specificity = "vague" if r["record_kind"] == ATTEMPT else r["effect_specificity"]
    # The review block is passed because it says what the citations cannot: the source-and-attribution
    # reviewer checked which sources relay which, so the origin count here is a reviewed count.
    out["evidence_confidence"] = EC.assess(r["sources"], r["date"], end, specificity,
                                           r.get("dispute"), review=r.get("review"))
    out["attribution"]["confidence"] = EC.attribution_confidence(r["attribution"], r["sources"])
    # The model's own grouping (shared origin, publisher, organisation, relay, filed form), over
    # every citation: one way of counting, here and in the confidence components.
    # Lead-added citations, actors' own claims and discovery aids are never originating statements
    # (round-2 ruling R4), so this line and the confidence component cannot contradict each other.
    out["origin_count"] = EC.served_origin_count(r["sources"], r.get("attribution"))
    out["digital_category"] = digital_category(r)
    for c in out.get("civilian_service_impact") or []:
        if isinstance(c, dict):
            c["affected"] = canonical_affected(c.get("affected"))
    for s in out["sources"]:
        s["link_check"] = _link_check(s, ctx)
    return out


def _newest_first(rows, key="date", id_key="impact_id"):
    # Two stable sorts: by id, then by date descending, so equal dates stay in id order.
    return sorted(sorted(rows, key=lambda r: r[id_key]), key=lambda r: _start(r[key]), reverse=True)


def _labels(names):
    return {n: TAXONOMY[n] for n in names}


def _research(research_log, scope):
    families = [{k: f.get(k) for k in FAMILY_FIELDS if k != "scope"}
                for f in research_log.get("source_families") or [] if f.get("scope") == scope]
    families.sort(key=lambda f: (str(f.get("lane")), str(f.get("family")), str(f.get("method"))))
    out = {"window": research_log.get("window"), "status": research_log.get("status"), "source_families": families,
           "latest_research_date": research_log.get("latest_research_date")}
    if scope == "impacts":
        out["regions_worked"] = sorted(research_log.get("regions_worked") or [])
        out["limitations"] = list(research_log.get("limitations") or [])
        out["holds_statement"] = holds_statement(research_log.get("lead_holds"))
    return out


def holds_statement(holds):
    """One sentence of numbers about what the lead holds, or None. No reason, lane, country or id."""
    if not holds:
        return None
    n = holds["held"]
    parts = [f"{holds['duplicates_across_lanes']} as duplicates across research lanes" if holds["duplicates_across_lanes"] else None,
             f"{holds['safety_grounds']} on safety grounds" if holds["safety_grounds"] else None,
             f"{holds['other_grounds']} on other grounds" if holds["other_grounds"] else None]
    return (f"{n} reviewed record{'' if n == 1 else 's'} {'is' if n == 1 else 'are'} held by the lead and not published: "
            + ", ".join(p for p in parts if p) + ".")


def build_impacts(events_doc, research_log, ctx, as_of):
    known = [r for r in events_doc["records"] if (r["date"] + "-01-01")[:10] <= as_of]
    served = _newest_first([serve_record(r, ctx) for r in known])
    records = [r for r in served if r["record_kind"] != ATTEMPT]
    attempts = [r for r in served if r["record_kind"] == ATTEMPT]
    a3s = {a3 for r in known for a3 in _countries(r)}
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of,
        "scope_statement": SCOPE_STATEMENT,
        "caveats": list(CAVEATS),
        "order": ORDER,
        "field_notes": FIELD_NOTES,
        "empty_reason": None if served else EMPTY_REASON,
        "attempts_label": next(k["label"] for k in TAXONOMY["record_kinds"] if k["id"] == ATTEMPT),
        "vocabularies": _labels(VOCABULARIES),
        "research": _research(research_log, "impacts"),
        # Which countries have a record, by name. No figure per country: a list ordered or sized by
        # a count reads as a league table, which the methodology forbids.
        "countries": sorted((_place(a3, ctx) for a3 in a3s), key=lambda p: (p["name"], p["a3"])),
        "records": records,
        "attempts": attempts,
    }


DISRUPTION = "disruption"
PRESENCE_NOTE = ("Countries with at least one published disruption record in the Impact Atlas. Attempts do not count. "
                 "A list of codes, never a count: a country absent from it has no published record here, "
                 "which is not the same as no disruption.")


def impact_presence(payload):
    """Which countries the home page may say have impact records (iteration 23), from the served
    payload by the Impact Atlas's own rule (`countriesPresent` over `disruptions()`): a published
    disruption, a multi-country record counting for each of its countries, attempts excluded.

    Codes only, sorted, so nothing in it can be read as a size or an order. `attempt_only` names the
    countries whose only records are attempts: the home links those to the unfiltered atlas, because
    the atlas ignores a country filter that matches no disruption."""
    present = {a3 for r in payload["records"] if r["record_kind"] == DISRUPTION for a3 in _countries(r)}
    attempted = {a3 for r in payload["attempts"] for a3 in _countries(r)} - present
    return {"countries": sorted(present), "attempt_only": sorted(attempted), "note": PRESENCE_NOTE}


def context_group():
    """The registry group the regional context describes. From the registry, where the group names
    this artifact; a page reads the served `group` and never pairs the two itself."""
    found = [g for g, d in systems.GROUPS.items() if d.get("regional_context") == CONTEXT_OUT]
    if len(found) != 1:
        raise ValueError(f"global impacts: exactly one group in pipeline/systems.py names {CONTEXT_OUT} "
                         f"as its regional_context; found {found}")
    return found[0]


def build_context(context_doc, research_log, ctx, as_of):
    today = dt.date.fromisoformat(as_of)
    known = [e for e in context_doc["entries"] if e["date"] <= as_of]
    newest = {}
    for e in known:
        newest[e["context_type"]] = max(newest.get(e["context_type"], ""), e["as_of"])
    entries = []
    for e in _newest_first(known, id_key="id"):
        out = {k: copy.deepcopy(e[k]) for k in ENTRY_FIELDS if k in e}
        # How old the statement is, for the reader to judge. Never a shelf life and never "current".
        out["age_days"] = (today - dt.date.fromisoformat(e["as_of"])).days
        out["is_latest_of_type"] = e["as_of"] == newest[e["context_type"]]
        for s in out["sources"]:
            s["link_check"] = _link_check(s, ctx)
        entries.append(out)
    # Ties are kept on purpose: two statements as of the same newest day are both the latest, and
    # breaking the tie (by id, by source) would present one as more current than the other. The map
    # lets a page say "latest statements" when there is more than one.
    latest_by_type = {t["id"]: sorted(e["id"] for e in entries if e["context_type"] == t["id"] and e["is_latest_of_type"])
                      for t in TAXONOMY["context_types"] if t["id"] in newest}
    return {
        "schema_version": SCHEMA_VERSION,
        "as_of": as_of,
        "context_id": CONTEXT_ID,
        "group": context_group(),
        "label": context_doc.get("label") or "The Gulf and the Strait of Hormuz",
        "statement": CONTEXT_STATEMENT,
        "not_built": CONTEXT_NOT_BUILT,
        "order": CONTEXT_ORDER,
        "latest_note": LATEST_NOTE,
        "latest_by_type": latest_by_type,
        "empty_reason": None if entries else "No reviewed statement has been published yet.",
        "context_types": TAXONOMY["context_types"],
        "vocabularies": _labels(("source_roles", "media", "link_states", "affected_qualifiers", "source_date_bases")),
        "research": _research(research_log, "regional_context"),
        "entries": entries,
    }


def build_method():
    """The confidence method as served data, plus the labels the drawer needs beside it."""
    out = EC.method()
    out["scope_of_use"] = ("Shown on impact records and on the country systems' published events. It is not the "
                           "Russia theatre's scoring confidence, which is unchanged, and it enters no index.")
    out["labels"] = _labels(("claims", "source_roles", "media", "social_tiers", "effect_specificity",
                             "attribution_statuses", "actor_types", "attribution_bases", "ai_statuses", "ai_relations",
                             "ai_roles", "link_states", "absence_words", "dispute_about"))
    out["null_means"] = TAXONOMY["null_means"]
    return out


def build_payloads(events_doc, context_doc, research_log, ctx, as_of):
    """{output name: payload}, or ValueError naming every record the gate refuses."""
    problems = gate(events_doc, context_doc, research_log, ctx)
    if problems:
        raise ValueError("global impacts: " + "; ".join(problems))
    return {
        IMPACTS_OUT: build_impacts(events_doc, research_log, ctx, as_of),
        CONTEXT_OUT: build_context(context_doc, research_log, ctx, as_of),
        METHOD_OUT: build_method(),
    }


def load_curated(directory=IMPACTS_CURATED):
    return (read_json(directory / "events.json"), read_json(directory / "regional_context.json"),
            read_json(directory / "research_log.json"))


def write_payloads(payloads, root):
    for name, payload in payloads.items():
        write_json(root / name, payload)


def build(as_of):
    """Build the three artifacts into the current build's output root. Called by pipeline.run after
    the country systems, whose world map supplies the country names."""
    ctx = load_context(outputs.processed() / "global" / "world.geojson")
    docs = load_curated()
    if LINK_FILE.exists():
        problems = link_problems(read_json(LINK_FILE).get("link_states") or {}, docs[0], docs[1])
        if problems:
            raise ValueError("global impacts: " + "; ".join(problems))
    payloads = build_payloads(*docs, ctx, as_of)
    write_payloads(payloads, outputs.processed())
    log(f"global impacts: {len(payloads[IMPACTS_OUT]['records'])} records, "
        f"{len(payloads[IMPACTS_OUT]['attempts'])} attempts, {len(payloads[CONTEXT_OUT]['entries'])} context entries")
    return payloads


def main():
    ap = argparse.ArgumentParser(
        description="Build the global impact artifacts from the SYNTHETIC fixture in tests/fixtures/impacts22, "
                    "for frontend development only. The real build is `python -m pipeline.run`.")
    ap.add_argument("--fixture", action="store_true", required=True,
                    help="write the three artifacts, built from synthetic records, into web/public/data/global/. "
                         "DEVELOPMENT ONLY: the output is invented data. Never commit it; restore with "
                         "`git checkout -- web/public/data` (or rebuild) before committing.")
    ap.add_argument("--as-of", default=dt.date.today().isoformat(), help="build date (default: today)")
    ap.add_argument("--out", default=str(WEB_DATA), help="directory that holds global/ (default: web/public/data)")
    args = ap.parse_args()
    ctx = load_context(link_states=read_json(FIXTURE_DIR / "link_health.json")["link_states"])
    payloads = build_payloads(*load_curated(FIXTURE_DIR), ctx, args.as_of)
    write_payloads(payloads, Path(args.out))
    for name in payloads:
        log(f"fixture: wrote {Path(args.out) / name}")
    log("fixture: SYNTHETIC records for frontend development. Do not commit web/public/data/global/"
        "{impacts,regional_context,evidence_confidence}.json built this way.")


if __name__ == "__main__":
    main()
