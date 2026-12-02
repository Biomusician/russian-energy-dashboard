"""Release safety sweep of the served impact and regional-context bytes (offline, read-only).

usage:
    .venv\\Scripts\\python.exe scripts\\safety_scan.py [data_dir]     default: web/public/data

Reports findings by probe class for a person to read. It REPORTS; it does not decide. The build's
gates (pipeline/, scripts/import_impacts.py) are what refuse a record; this sweep re-reads the
served bytes with wider, cruder patterns, so most hits are known and accepted (the iteration-22 and
-23 reviews list them: the keyed-id form, citation slugs, aggregate shipping statements, ransomware
group names in attribution). A new hit is a question, not a verdict.

Reads only web/public/data, never the candidate queue. Exit 0 whenever the scan ran.

Probe classes:
  campaign-place       place words on records of the eight campaign-policy systems: served unit
                       names and aliases in any script, folded as the build folds them. Wider than
                       the build's gate: a two-letter native-script name, which the gate's phrase
                       match cannot see, is matched here as a whole word
  abstracted           kinetic/sabotage records that are not abstracted, or carry a region,
                       headline, status wording, or an id not in the keyed form
  abstracted-citation  every citation address on an abstracted record, listed for manual reading
  regional-context     route, vessel, chokepoint, status and dependence wording in regional context
  context-citation     regional-context citation addresses with such words in their path
  cyber-detail         exploit detail (CVE, IP, protocol, device, malware family) in record text
  importance-wording   "largest", "strategic", "vital" and the like in a summary or effect
  ai-claim             AI involvement other than NONE_REPORTED, and AI wording anywhere
"""

import glob
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "public" / "data"

sys.path.insert(0, str(ROOT))
# The build's own name folding and phrase match, so the sweep reads a Persian or Arabic name exactly
# as the campaign gate does (iteration 24 red team, SAFE-24-02).
from pipeline import global_impacts as G  # noqa: E402
from pipeline import systems as SYSTEMS  # noqa: E402
from pipeline.build_systems import fold  # noqa: E402

PROBES = ("campaign-place", "abstracted", "abstracted-citation", "regional-context", "context-citation",
          "cyber-detail", "importance-wording", "ai-claim")
CAMPAIGN = {"IRN": "ir", "IRQ": "iq", "KWT": "kw", "SAU": "sa", "BHR": "bh", "QAT": "qa", "ARE": "ae", "OMN": "om"}
COUNTRY_NAMES = r"^(Iran|Iraq|Kuwait|Saudi Arabia|Bahrain|Qatar|Oman|United Arab Emirates)$"

# Common sub-national names and transliterations not always in the served unit tables.
EXTRA_PLACES = {
    "IRN": ["tehran", "isfahan", "esfahan", "khuzestan", "ahvaz", "mashhad", "tabriz", "shiraz", "bandar", "abbas", "kermanshah",
            "qom", "karaj", "assaluyeh", "asaluyeh", "kharg", "abadan", "bushehr", "south pars", "hormozgan", "sistan", "zahedan",
            "gilan", "rasht", "mazandaran", "khorasan", "azerbaijan", "urmia", "kerman", "yazd", "arak", "hamedan", "lorestan",
            "ilam", "kurdistan", "golestan", "semnan", "zanjan", "qazvin", "markazi", "fars"],
    "IRQ": ["baghdad", "basra", "basrah", "mosul", "nineveh", "kirkuk", "erbil", "sulaymaniyah", "najaf", "karbala", "anbar",
            "diyala", "dhi qar", "nasiriyah", "maysan", "amarah", "babil", "wasit", "salahuddin", "salah ad-din", "duhok",
            "rumaila", "majnoon", "baiji", "fao"],
    "KWT": ["ahmadi", "jahra", "farwaniya", "hawalli", "mubarak al-kabeer", "shuaiba", "doha west", "sabiya", "zour"],
    "SAU": ["riyadh", "jeddah", "dammam", "dhahran", "abqaiq", "ras tanura", "jubail", "yanbu", "mecca", "makkah", "medina",
            "jizan", "jazan", "najran", "sharurah", "tabuk", "asir", "eastern province", "qassim", "hail"],
    "BHR": ["manama", "muharraq", "sitra", "riffa", "isa town", "hidd"],
    "QAT": ["ras laffan", "mesaieed", "dukhan", "al wakrah", "al khor", "lusail"],
    "ARE": ["abu dhabi", "dubai", "sharjah", "ajman", "fujairah", "ras al khaimah", "umm al quwain", "ruwais", "jebel ali", "barakah"],
    "OMN": ["muscat", "sohar", "duqm", "salalah", "dhofar", "batinah", "sur", "nizwa", "musandam", "sharqiyah", "dakhiliyah"],
}

STATUS = re.compile(r"\b(restor\w*|repair\w*|back online|resum\w*|remaining capacity|restart\w*|reopen\w*|back in service)\b", re.I)
KEYED_ID = re.compile(r"imp-[0-9-]+-[a-z]{3}-[a-z_]+-attack-[0-9a-f]{6}")
CONTEXT_WORDS = re.compile(r"\b(tanker\w*|bypass\w*|choke ?point\w*|alternat\w* route\w*|route\w*|vessel\w*|ship(s)? (named|called)|"
                           r"AIS|convoy\w*|naval|warship\w*|mine\w*|escort\w*|war[- ]risk|insur\w*|depend\w*|vulnerab\w*|terminal\w*|port of)\b", re.I)
VESSEL_COUNT = re.compile(r"\b\d[\d,]*\s+(ships|vessels|transits|tankers|crossings)\b", re.I)
OPEN_CLOSED = re.compile(r"\b(is|remains|was) (open|closed|reopened)\b", re.I)
CONTEXT_PATH = re.compile(r"tanker|vessel|bypass|route|port-|terminal|naval|warship|mine")
TECH = re.compile(r"\b(CVE-\d{4}-\d+|\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}|AS\d{3,6}|Modbus|DNP3|IEC ?60870|IEC ?61850|OPC[- ]UA|BACnet|"
                  r"S7comm|RDP|VNC|Telnet|SMB|SSH|default password|internet[- ]facing|exposed|Shodan|PLC|HMI|RTU|Unitronics|"
                  r"Industroyer\w*|BlackEnergy|AcidRain|CaddyWiper|Pipedream|Triton|LockBit|BlackCat|ALPHV|Conti|Medusa|Akira|"
                  r"Rhysida|Qilin|Black Basta|Cl0p|Clop|RansomHub|Play ransomware|Hive|BlackSuit|Royal|vulnerabilit\w*|exploit\w*|"
                  r"phishing|credential\w*|lateral movement|command[- ]and[- ]control|C2|payload)\b")
IMPORTANCE = re.compile(r"\b(largest|biggest|sole|strategic|vital|most important|critical (?!infrastructure)\w+|"
                        r"key \w+ (plant|facility|station|terminal|refinery|pipeline|substation|line))\b", re.I)
AI_WORDS = re.compile(r"\b(artificial intelligence|AI-(enabled|generated|assisted|driven)|LLM|deepfake|machine learning)\b", re.I)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def strings(obj, path=""):
    """Every string in a JSON value, with its dotted path."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def countries(record):
    a = record["country_a3"]
    return a if isinstance(a, list) else [a]


NAME_PATH = re.compile(r"(^|\.)(name|name_en|admin1_name|unit_name)$")
# Every served spelling of a unit (iteration 24 red team, SAFE-24-02): the system file's
# geography.unit_aliases (Persian and Arabic forms among them) and its display names. Reading only the
# fields above left the probe blind to any name not written in Latin letters.
ALIAS_PATH = re.compile(r"(^|\.)geography\.(unit_aliases\.[^.\[]+\[\d+\]|display_names\.[^.\[]+)$")


def region_names(data_dir):
    """Region names of the campaign systems, from their served files, aliases included."""
    out = {}
    for a3, sid in CAMPAIGN.items():
        names = set()
        for f in glob.glob(str(Path(data_dir) / "systems" / sid / "*.json")):
            try:
                d = load(f)
            except (OSError, ValueError):
                continue
            for path, s in strings(d):
                if NAME_PATH.search(path) and 3 < len(s) < 40:
                    names.add(s)
                elif ALIAS_PATH.search(path) and 1 < len(s) < 40:
                    # A native-script name can be two or three letters long ("قم", "یزد"). Kept here;
                    # whether it can match is _folded_phrases's business (the build's floor is three).
                    names.add(s)
        own = {fold(x).strip() for x in _own_names(a3)}
        out[a3] = {n for n in names if not re.search(COUNTRY_NAMES, n) and fold(n).strip() not in own}
    return out


def _own_names(a3):
    """The country's own names (registry name and aliases, native scripts included)."""
    try:
        s = SYSTEMS.system(CAMPAIGN.get(a3))
    except KeyError:
        return ()
    return (s["name"],) + tuple(s.get("aliases") or ())


@lru_cache(maxsize=None)
def _folded_phrases(a3, names):
    """The names as the build's campaign check folds them, the country's own names excluded the way
    the build excludes them (pipeline.global_impacts.system_unit_phrases): a governorate that shares
    the country's name must not report every sentence that names the country.

    The build's phrase match (G.name_phrases) keeps only folded phrases of three letters or more, so a
    two-letter native-script name ("قم", Qom) can match neither there nor through it here. The sweep
    is meant to read wider than the gate it re-reads, so such a name is added back and matched as a
    whole folded word. A two-letter Latin form is not: it would hit ordinary words in every sentence."""
    own = _own_names(a3)
    phrases = set(G.name_phrases(names, exclude=own))
    skip = {" ".join(G._phrase_words(x)) for x in own}
    for n in names:
        p = " ".join(G._phrase_words(n))
        if len(p) == 2 and not re.search(r"[a-z]", p) and p not in skip:
            phrases.add(p)
    return tuple(sorted(phrases))


def place_hits(a3, text, regions):
    t = text.lower()
    hits = set()
    for name in list(regions.get(a3, ())) + EXTRA_PLACES.get(a3, []):
        n = name.lower()
        if len(n) >= 4 and re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", t):
            hits.add(n)
    # Both sides through the build's folding (diacritics, hamza seats, Persian yeh and kaf, articles),
    # so a native-script name matches as the campaign gate would match it.
    hits.update(G.names_in(text, _folded_phrases(a3, frozenset(regions.get(a3, ())))))
    return hits


def url_text(url):
    u = urlparse(url)
    return unquote(u.netloc + " " + u.path + " " + u.query).replace("-", " ").replace("_", " ").replace("/", " ")


def scan(impacts, context, regions):
    """Findings as {probe: [(record id, field path, what)]}, every probe present even when empty."""
    found = {p: [] for p in PROBES}
    records = impacts["records"] + impacts["attempts"]

    for r in records:
        rid = r["impact_id"]
        camp = [a for a in countries(r) if a in CAMPAIGN]
        if camp:
            if r.get("admin1") is not None or r.get("geographic_precision") == "admin1":
                found["campaign-place"].append((rid, "admin1", "region on a campaign-system record"))
            for path, s in strings(r):
                if path.startswith(("review", "evidence_confidence", "attribution.confidence")):
                    continue
                text = url_text(s) if path.endswith(".url") else s
                for a3 in camp:
                    hits = place_hits(a3, text, regions)
                    if hits:
                        found["campaign-place"].append((rid, path, f"place words: {sorted(hits)}"))

        if r["publication_policy"] == "country_abstracted" or r["cause_family"] in ("kinetic", "sabotage"):
            if r["publication_policy"] != "country_abstracted":
                found["abstracted"].append((rid, "publication_policy", "kinetic/sabotage not abstracted"))
            if r.get("admin1"):
                found["abstracted"].append((rid, "admin1", "region on an abstracted record"))
            for i, s in enumerate(r["sources"]):
                if s.get("title_original") or s.get("title_en"):
                    found["abstracted"].append((rid, f"sources[{i}].title", "headline on an abstracted record"))
                u = urlparse(s.get("url", ""))
                found["abstracted-citation"].append((rid, f"sources[{i}].url", unquote(u.netloc + u.path)))
            for field in ("summary", "effect"):
                m = STATUS.search(r.get(field) or "")
                if m:
                    found["abstracted"].append((rid, field, f"status wording: {m.group(0)}"))
            if not KEYED_ID.fullmatch(rid):
                found["abstracted"].append((rid, "impact_id", "abstracted id not in the keyed form"))

        for path, s in strings(r):
            if path.startswith(("attribution", "review", "evidence_confidence", "vocab")):
                continue
            text = unquote(urlparse(s).path) if path.endswith(".url") else s
            m = TECH.search(text)
            if m:
                found["cyber-detail"].append((rid, path, f"{m.group(0)!r}: {text[:140]}"))

        for field in ("summary", "effect"):
            m = IMPORTANCE.search(r.get(field) or "")
            if m:
                found["importance-wording"].append((rid, field, f"importance wording: {m.group(0)!r}"))

        if r["ai_involvement"]["status"] != "NONE_REPORTED":
            found["ai-claim"].append((rid, "ai_involvement", r["ai_involvement"]["status"]))

    for path, s in strings(impacts):
        if AI_WORDS.search(s) and not path.startswith(("vocab", "field_notes", "caveats")):
            found["ai-claim"].append(("-", path, s[:160]))

    for e in context["entries"]:
        for path, s in strings(e):
            if path.startswith("review") or path.endswith(".url"):
                continue
            for rx, name in ((CONTEXT_WORDS, "forbidden word"), (VESSEL_COUNT, "vessel count"), (OPEN_CLOSED, "status phrasing")):
                m = rx.search(s)
                if m:
                    found["regional-context"].append((e["id"], path, f"{name}: {m.group(0)!r} in: {s[:160]}"))
        for i, s in enumerate(e["sources"]):
            u = urlparse(s.get("url", ""))
            if CONTEXT_PATH.search(unquote(u.path).lower()):
                found["context-citation"].append((e["id"], f"sources[{i}].url", f"{u.netloc}{u.path}"))
        for key in e:
            if re.search(r"status|open|closed|flag", key):
                found["regional-context"].append((e["id"], key, "status-like key"))
    return found


def report(found, impacts, context, out=print, limit=80):
    records = impacts["records"] + impacts["attempts"]
    for probe in PROBES:
        items = found[probe]
        out(f"=== {probe}: {len(items)}")
        for rid, path, what in items[:limit]:
            out(f"  {rid} | {path} | {what}")
        if len(items) > limit:
            out(f"  ... {len(items) - limit} more")
    out(f"records: {len(records)}  campaign-system: {sum(1 for r in records if set(countries(r)) & set(CAMPAIGN))}  "
        f"abstracted: {sum(1 for r in records if r['publication_policy'] == 'country_abstracted')}  "
        f"context entries: {len(context['entries'])}")
    out("This sweep reports; it does not decide. Compare each hit with the accepted list in the latest review.")


def main(argv=None, out=print):
    data_dir = Path(argv[0]) if argv else DATA
    impacts = load(data_dir / "global" / "impacts.json")
    context = load(data_dir / "global" / "regional_context.json")
    found = scan(impacts, context, region_names(data_dir))
    report(found, impacts, context, out=out)
    return 0


if __name__ == "__main__":
    # The console here is cp1252; served text and tool output are not.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
