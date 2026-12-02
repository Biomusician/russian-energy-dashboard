"""Extract facilities and strike incidents from the English Wikipedia strike tables.

Source: "Deep strike campaign", section "List of oil industry facilities in Russia
hit by Ukrainian strikes". Text is CC BY-SA 4.0; attribution is carried in
docs/SOURCES.md and in the app.

Two deliberate omissions:

  * The source table has a "Distance (km)" column giving the range from
    Ukrainian-controlled territory to each facility. It is not read. It describes
    reach rather than damage, contributes nothing to a degradation assessment, and
    is the one field in the table with obvious operational-planning value.

  * Where the source says a facility was hit "at least 16 times" without listing the
    dates, those strikes are NOT invented as individual events. The count is
    recorded as `unenumerated_events` so the UI can state that the true event count
    exceeds the number plotted.

Attribution is reported, never asserted. Every incident from this source carries
attribution_confidence="probable" because the source table's framing is media
reporting of Ukrainian responsibility, not independent confirmation.
"""

import datetime as dt
import re
from urllib.parse import urlsplit

from pipeline import ids, wikirev
from pipeline import wikitext as W
from pipeline.dates import parse_dates, parse_dates_grouped, unenumerated_count
from pipeline.regionmatch import resolve
from pipeline.util import log

API = "https://en.wikipedia.org/w/api.php"
PAGE = "Deep_strike_campaign"
SECTION_HEADING = "== List of oil industry facilities"
PAGE_URL = "https://en.wikipedia.org/wiki/Deep_strike_campaign"

_NAMED_REF = re.compile(r'<ref\s+name\s*=\s*["\']?([^"\'>/]+)["\']?\s*>(.*?)</ref>', re.S | re.I)
_REF_NAME_ONLY = re.compile(r'<ref\s+name\s*=\s*["\']?([^"\'>/]+)["\']?\s*/?>', re.I)
_URL = re.compile(r"\|\s*url\s*=\s*(\S+?)\s*(?:\||\}\}|$)", re.I | re.S)
# A ref whose whole body is a bracketed external link, with no cite template.
_BARE_LINK = re.compile(r"\[\s*(https?://\S+)")
_TITLE = re.compile(r"\|\s*title\s*=\s*([^|}]+)", re.I | re.S)
_WORK = re.compile(r"\|\s*(?:work|website|publisher|newspaper)\s*=\s*([^|}]+)", re.I | re.S)
_DATE = re.compile(r"\|\s*date\s*=\s*([^|}]+)", re.I | re.S)


def load_wikitext(as_of=None, max_age_hours=12):
    """(wikitext, revision): the article as it stood at the end of `as_of` when that is past."""
    return wikirev.load(PAGE, "wiki_deep_strike.json", as_of=as_of, max_age_hours=max_age_hours)


def build_named_refs(wt):
    """Map ref name -> ref body, so `<ref name="x"/>` back-references resolve."""
    return {name.strip(): body for name, body in _NAMED_REF.findall(wt)}


def parse_citation(ref_src, named_refs):
    """Pull (url, title, publisher, date) out of one <ref>, or None if it cannot be read.

    A ref is not always a cite template. Some rows cite with a bare external link --
    `<ref name=inkorr20260920>[https://inkorr.com/...]</ref>` -- which carries no `|url=` and
    was therefore discarded, silently, with no entry in parser_warnings. Two of the Moscow
    refinery row's citations vanished that way. The project's rule is that malformed source
    material gets flagged, never guessed at and never dropped quietly, so the bare form is now
    read and anything still unreadable is reported by the caller.
    """
    body = ref_src
    if "</ref>" not in ref_src.lower():
        m = _REF_NAME_ONLY.search(ref_src)
        if m:
            body = named_refs.get(m.group(1).strip(), "")
    if not body:
        return None
    url = _URL.search(body)
    if url:
        found = url.group(1).strip()
    else:
        bare = _BARE_LINK.search(body)
        if not bare:
            return None
        found = bare.group(1).strip()
    if _DISTANCE_IN_ADDRESS.search(found):
        # The record keeps the citation, so what the index reads is unchanged; only the part of the
        # address that states range goes. The reader is sent to the publisher, with no headline.
        parts = urlsplit(found)
        return {"url": f"{parts.scheme}://{parts.netloc}/", "title": None,
                "publisher": _clean_field(_WORK.search(body)), "date": _clean_field(_DATE.search(body))}
    return {
        "url": found,
        "title": safe_title(_clean_field(_TITLE.search(body))),
        "publisher": _clean_field(_WORK.search(body)),
        "date": _clean_field(_DATE.search(body)),
    }


# A headline is the publisher's words, and some carry exactly what this project never publishes:
# how far a strike reached ("1,300 km deep", "870 Miles Into Russia"), how air defence fared, or
# which facility matters most ("largest", "key hub"). The parser already refuses the strike
# table's "Distance (km)" column; the same figure must not arrive through a citation's title
# (iteration 17 safety red team). Such a title is dropped and the page shows the publisher's
# host name instead. The link itself is unchanged.
_UNSAFE_TITLE = re.compile(
    r"\d[\d,.]*\s*(?:km|kilomet\w*|miles?|mi)\b"
    r"|\b(?:deep|far)\s+(?:in|into|inside)\b|\binto russia\b|\bfrom the (?:border|front)\b|\brange\b"
    r"|air[- ]defen[cs]e|anti-drone|\bintercept\w*|\bblinded\b|\bevad\w*"
    r"|\b(?:largest|biggest|key|main|only|major|critical|vital|strategic|hub|top|"
    r"(?:second|third|fourth|fifth)-largest)\b",
    re.I)


# The same rule for an address: "...-1-500-kilometers-from-border" publishes range. The citation is
# reduced to the publisher's home page (iteration 18, final safety red team).
_DISTANCE_IN_ADDRESS = re.compile(r"\d[\d,.-]*[-_ ]?(?:km|kilomet\w*|miles?)(?=[-_/.]|$)", re.I)


def safe_title(title):
    if title and _UNSAFE_TITLE.search(title):
        return None
    return title


def _clean_field(match):
    if not match:
        return None
    return W.clean_cell(match.group(1))[:300] or None


# Facilities that move or store crude rather than refine it. `nps` is the Russian
# нефтеперекачивающая станция -- an oil PUMPING station -- and `lpds` its linear
# production-and-dispatching station. Matched on word boundaries: `nps` as a bare substring
# would also hit an unrelated name.
_NOT_A_REFINERY = re.compile(r"\b(nps|lpds|pumping|pipeline|terminal|depot|port)\b", re.I)


def classify(table_index, facility_name):
    """Which asset class a table row describes.

    WHY THE FIRST TABLE IS NO LONGER TRUSTED BLINDLY. This returned "refinery" for every row of
    table 0 without looking at the name, because table 0 is headed "Oil refineries". The
    upstream table files `NPS Samara, Prosvet` there -- Transneft's Samara LPDS, a trunk-line
    pumping, storage and blending station with no crude distillation at all. Wikipedia never
    calls it a refinery; it is simply in the wrong table.

    The consequence was not arithmetic. That facility has no capacity cell, so it scored exactly
    zero either way, and the project's own `refinery_registry.resolve()` already returned None
    for it and listed it under `incidents_unresolved_to_registry`. The consequence was that the
    dashboard presented a pumping station as a disrupted refinery, in the refining sector's live
    list, under a 0.35-weight heading -- the classifier and the registry disagreeing with
    nothing reconciling them.

    A row whose own name says it moves or stores crude is classed by that name regardless of
    which table it sits in. Anything else in table 0 is still a refinery: the table heading is
    evidence, it is just not conclusive against the facility's own name.
    """
    name = (facility_name or "").lower()
    # A name that says "refinery" settles it, even beside a logistics word. Some rows name two
    # facilities at once -- "Tuapse refinery / Tuapse oil terminal" is a single asset_id covering
    # a refinery AND a terminal -- and re-sectoring those on a keyword would move twelve
    # incidents and 12 MTPA out of refining on the strength of a regex rather than of evidence.
    # Conflated rows are a separate open problem, recorded in docs/ITERATION_13_REVIEW.md.
    if not re.search(r"\brefin", name):
        if re.search(r"\b(nps|lpds|pumping)\b", name) or "pipeline" in name:
            return "pipeline_oil"
        if table_index != 0 or _NOT_A_REFINERY.search(name):
            return "oil_terminal"
    if table_index == 0:
        return "refinery"
    return "oil_terminal"
    if table_index == 0:
        return "refinery"
    return "oil_terminal"


def _capacity(text):
    """First number in a capacity cell, in MTPA. Ranges take the low end.

    Cells like "(6,400 m3)" describe storage volume, not annual throughput, and are
    not comparable -- those return None rather than a wrong number.
    """
    if not text:
        return None
    if "m3" in text.lower() or "m<sup>3" in text.lower():
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", text.replace(",", ""))
    return float(m.group(1)) if m else None


def build(as_of=None):
    wt, revision = load_wikitext(as_of)
    named_refs = build_named_refs(wt)

    start = wt.find(SECTION_HEADING)
    if start < 0:
        raise RuntimeError(
            f"section {SECTION_HEADING!r} not found in {PAGE} -- the article has been "
            "restructured and this parser needs revisiting"
        )
    end = wt.find("\n== ", start + 5)
    section = wt[start : end if end > 0 else len(wt)]

    tables = W.find_tables(section)
    if len(tables) < 2:
        raise RuntimeError(f"expected 2 tables in {PAGE} section, found {len(tables)}")

    facilities = []
    incidents = []
    warnings = []

    for ti, table_src in enumerate(tables[:2]):
        headers, rows, spans = W.parse_table(table_src)
        cols = {W.clean_cell(h).lower(): i for i, h in enumerate(headers)}
        i_region = cols.get("region", 1)
        i_operator = cols.get("operator", 2)
        i_cap = cols.get("capacity by mtpa", cols.get("mtpa", 3))
        i_date = len(headers) - 1  # "Date of strike(s)" is always last

        for row in rows:
            ragged = len(row) != len(headers)
            # raw() keeps the ref/template placeholders, which is what citation
            # extraction needs; txt() is the human-readable value.
            raw = lambda i: row[i] if 0 <= i < len(row) else ""
            txt = lambda i: W.clean_cell(W.restore(raw(i), spans))

            name = txt(0)
            if not name:
                continue

            if ragged:
                # Do not guess at column positions in a malformed row. Facility is
                # reliably first; find the date column by content and take nothing
                # else that could be silently wrong.
                date_i = max(range(len(row)), key=lambda i: len(parse_dates(txt(i))))
                date_src = raw(date_i)
                region_src = txt(1)
                operator = txt(2) or None
                capacity = None
                warnings.append(
                    f"{name}: source row has {len(row)} cells, expected "
                    f"{len(headers)}; capacity not read"
                )
            else:
                date_src = raw(i_date)
                region_src = txt(i_region)
                operator = txt(i_operator) or None
                capacity = _capacity(txt(i_cap))

            kind, region = resolve(region_src)
            if kind == "unresolved":
                warnings.append(f"{name}: could not resolve region {region_src!r}")

            # in_aoi regions and the Crimea context unit both get a region_code so their
            # events are tracked. Crimea is flagged so the index excludes it from the
            # Russia+Belarus composite. Everything else stays region-less.
            tracked = kind in ("in_aoi", "context")
            region_code = region if tracked else None

            asset_class = classify(ti, name)
            asset_id = ids.slug(name)

            facilities.append(
                {
                    "asset_id": asset_id,
                    "name": name,
                    "asset_class": asset_class,
                    "region_code": region_code,
                    "region_text": region_src or None,
                    "in_aoi": kind == "in_aoi",
                    "context": kind == "context",
                    "out_of_aoi": kind == "out_of_aoi",
                    "operator": operator,
                    "capacity_mtpa": capacity,
                    "source_page": PAGE_URL,
                }
            )

            unenumerated = unenumerated_count(W.clean_cell(date_src))
            unreadable = []
            unseparated = []
            row_incidents = _incidents_for(
                asset_id, name, asset_class, region_code,
                date_src, spans, named_refs, unreadable, unseparated,
            )
            for _aid, snippet in unreadable:
                warnings.append(
                    f"{name}: a citation in the date cell could not be read and was dropped "
                    f"(no |url= and no bracketed link): {snippet!r}")
            for _aid, dates, n_cites in unseparated:
                warnings.append(
                    f"{name}: dates {', '.join(reader_date(d) for d in dates)} sit in one date-cell fragment with a "
                    f"citation between them and no comma, so each was given all {n_cites} of "
                    f"the fragment's citations; which citation documents which date is not "
                    f"guessed")
            if unenumerated is not None:
                for inc in row_incidents:
                    inc["part_of_unenumerated_series"] = True
                    # The MAGNITUDE, not just the fact. "At least 16 times" with three
                    # extractable dates is a known undercount of thirteen; a bare "series
                    # undercounted" tag tells a reader something is missing without telling
                    # them how much, which is the difference between a stated limitation and
                    # a shrug. The number was computed here and then read by nobody.
                    inc["unenumerated_series_total"] = unenumerated
                    inc["series_events_extracted"] = len(row_incidents)
                facilities[-1]["unenumerated_events"] = unenumerated
            for inc in row_incidents:
                warnings.extend(citation_warnings(name, inc))
            incidents.extend(row_incidents)

    log(f"wikipedia: {len(facilities)} facilities, {len(incidents)} incidents")
    for w in warnings:
        log(f"  WARN {w}")
    # Two different names on one id would merge two facilities' incidents into one scoring key.
    # Flag it rather than guess which was meant (iteration 14; see pipeline/ids.py).
    for aid, names in ids.collisions((f["asset_id"], f["name"]) for f in facilities).items():
        warnings.append(f"asset id {aid!r} is produced by {len(names)} different names: {names}")
    return facilities, incidents, warnings, revision


def _incidents_for(asset_id, name, asset_class, region, date_src, spans, named_refs,
                   unreadable=None, unseparated=None):
    """One incident per EPISODE, with citations attributed by proximity.

    An episode is one disruption event: a single date, or a contiguous day-range
    ("9-10 June") that the source describes as one strike. Discrete listed dates are
    separate episodes. This is the iteration-3 fix for multi-day strikes previously
    exploding into several independent incident rows.

    CITATION ALIGNMENT. The cell is NOT "date<ref>, date<ref>". The convention on the source
    page puts the comma BEFORE the citation:

        5 April 2026,<ref name="Moscow Times database"/> 20 May 2026,<ref .../> 24 June 2026,...

    so splitting on top-level commas puts each date's refs at the START of the next fragment.
    This function's docstring used to claim the split "keeps each date with the citation that
    follows it", and the code did the opposite of what the source means: the first date in a
    multi-date cell got no citation at all, every middle date got its PREDECESSOR's, and the
    last date got both its own and the previous one's.

    That was not only a provenance display defect. `_confidence` is a pure function of how many
    distinct hosts are cited, and confidence multiplies an incident's exposure by between 0.45
    and 1.0 in methodology/scoring.json — a 2.2x lever. The misalignment systematically starved
    the earliest date in each cell and over-credited the latest, and the latest incident at a
    facility is usually the one driving its live exposure. It also produced the duplicate-URL
    rows, because a named ref's definition and a later reuse of the same name landed in one
    fragment.

    Worse, it made the payload sensitive to harmless upstream edits. Appending one date and one
    comma to the Omsk cell moved a Kyiv Post citation off the 2026-07-06 strike and onto the
    2026-10-08 one, downgrading the first from `probable` to `possible` and upgrading the second
    to `confirmed`, in a single daily refresh.

    `_realign_fragments` hands each fragment's leading refs back to the date they belong to.
    Episode grouping within a fragment then merges a hyphen-range into one incident.

    MISSING SEPARATOR. Realignment relies on the comma. Where the source drops it --
    `{{dts|2026-06-18}}<ref/><ref/>{{dts|2026-09-20}}<ref/><ref/>` on the Moscow refinery row --
    both dates land in one fragment and each is given all four citations. The refs written
    between the dates probably belong to the first, but that is a guess about column-free
    markup, and the project's rule for malformed source material is to flag it, not guess. So
    the attribution is left exactly as it was and the fragment is reported through
    `unseparated` as (asset_id, [first date of each run], number of distinct readable citations
    each date was given) for parser_warnings.
    """
    out = []
    unreadable = unreadable if unreadable is not None else []
    unseparated = unseparated if unseparated is not None else []
    seen_episode_first = set()
    for fragment in _realign_fragments(_split_fragments(date_src), spans):
        runs = _dated_runs_between_citations(fragment, spans)
        restored = W.restore(fragment, spans)
        citations = []
        seen_urls = set()
        for raw in W.refs_in(fragment, spans):
            cite = parse_citation(raw, named_refs)
            if cite is None:
                # Report it rather than lose it. A citation the parser cannot read is a fact
                # about the source, and the project's rule is to flag malformed source material
                # instead of quietly dropping it.
                unreadable.append((asset_id, W.clean_cell(raw)[:160]))
                continue
            # One article cited twice is one source. The source page reuses a named ref for
            # adjacent dates and for sub-facilities on a shared row, which inflated the source
            # count shown beside an incident; `_confidence` already counts distinct hosts, so
            # only the displayed count was ever wrong.
            if cite["url"] in seen_urls:
                continue
            seen_urls.add(cite["url"])
            citations.append(cite)
        # Counted after de-duplication and after unreadable refs are dropped, so the warning's
        # "each was given all N" is what each incident actually carries, not the raw ref count.
        if len(runs) > 1:
            unseparated.append((asset_id, runs, len(citations)))
        # group -> ordered list of (iso, precision)
        episodes = {}
        for iso, precision, grp in parse_dates_grouped(W.clean_cell(restored, keep_templates=("dts",))):
            episodes.setdefault(grp, []).append((iso, precision))
        for _grp, dates in episodes.items():
            first_iso, precision = dates[0]
            last_iso = dates[-1][0]
            if first_iso in seen_episode_first:
                continue
            seen_episode_first.add(first_iso)
            incident_id = f"{asset_id}:{first_iso}"
            out.append(
                {
                    "incident_id": incident_id,
                    "episode_id": incident_id,
                    "asset_id": asset_id,
                    "asset_name": name,
                    "asset_class": asset_class,
                    "region_code": region,
                    "date": first_iso,
                    "date_start": first_iso,
                    "date_end": last_iso if last_iso != first_iso else None,
                    "date_precision": precision,
                    "cause": "kinetic_strike",
                    "attribution": "reported_ukrainian_strike",
                    # Reported, not independently confirmed. See module docstring.
                    "attribution_confidence": "probable",
                    "confidence": _confidence(citations),
                    "sources": citations,
                    "source_page": PAGE_URL,
                }
            )
    return out


def _dated_runs_between_citations(fragment, spans):
    """First date of each citation-separated run in a fragment that contains a date.

    One entry is the normal case. Two or more means a date follows another date's citation
    with no comma between them, so realignment could not separate them. "22–23 and 25 March
    2026<ref/>" stays one run: the source wrote that as one list under one citation. A run that
    repeats an earlier run's date is not counted -- the Sheskharis row writes "23 May 2026<ref/>
    <br />Grushovaya: 23 May 2026" for two sub-facilities, which is one incident either way.
    """
    runs = []
    for piece in W.split_at_citations(fragment, spans):
        dates = parse_dates_grouped(W.clean_cell(W.restore(piece, spans), keep_templates=("dts",)))
        if dates and dates[0][0] not in runs:
            runs.append(dates[0][0])
    return runs


def _realign_fragments(fragments, spans):
    """Move each fragment's leading citations back onto the date they document.

    The source writes `DATE,<ref>` -- comma first -- so a comma split leaves fragment i holding
    the refs for the date in fragment i-1. Walking the list once and handing the leading refs
    back restores the source's own meaning, and leaves a single-date cell (no comma, nothing
    leading) untouched.

    The final fragment is often nothing but the last date's refs, which is why an empty result
    is dropped rather than carried as a date-less incident.
    """
    out = list(fragments)
    for i in range(1, len(out)):
        refs, rest = W.leading_refs(out[i], spans)
        if not refs:
            continue
        out[i - 1] = out[i - 1] + "".join(refs)
        out[i] = rest
    return [f for f in out if f.strip()]


def _split_fragments(text):
    """Split a date cell on commas that are not inside a placeholder or bracket.

    See `_realign_fragments`: the fragments this returns are off by one against the source's
    citation convention and must be realigned before use.
    """
    parts = []
    buf = []
    depth = 0
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p for p in parts if p.strip()]


def _confidence(citations):
    """Occurrence confidence, from how many independent outlets are cited.

    This scores whether the event happened, not who did it; attribution confidence
    is a separate field and is never raised above "probable" from this source.
    """
    hosts = {_host(c["url"]) for c in citations if c.get("url")}
    if len(hosts) >= 2:
        return "confirmed"
    if len(hosts) == 1:
        return "probable"
    return "possible"


def _host(url):
    m = re.match(r"https?://([^/]+)", url or "")
    return m.group(1).lower().removeprefix("www.") if m else None


# A citation whose address is a site's front page names an outlet, not an article anyone can check.
_HOME_PAGE = re.compile(r"^https?://[^/?#]+/?$")
# A sole citation published this long after the event may describe a later attack or a summary;
# the same window as OQ-24-24(b)'s "more than 30 days after" citation kind.
LATE_SOLE_CITATION_DAYS = 30


def _cite_day(text):
    """A citation's date as a datetime.date at day precision, or None. No guess: a month or year
    alone, or anything unreadable, is None."""
    raw = str(text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        found = raw
    else:
        dates = parse_dates(raw)
        found = dates[0][0] if dates and dates[0][1] == "day" else None
    try:
        return dt.date.fromisoformat(found) if found else None
    except ValueError:
        return None


_MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def reader_date(iso):
    """A date as the pages print it ("18 Jun 2026"; a month-precision "2025-08" as "Aug 2025").
    parser_warnings are sentences a reader sees in the Methodology dialog, where ISO dates are not
    printed (iteration 24: the first warnings to carry dates printed them ISO, and the dialog's
    browser test caught it). Anything that is not an ISO day or month is returned unchanged."""
    s = str(iso or "")
    m = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", s)
    if not m or not 1 <= int(m.group(2)) <= 12:
        return s
    month = _MONTH_ABBR[int(m.group(2)) - 1]
    return f"{int(m.group(3))} {month} {m.group(1)}" if m.group(3) else f"{month} {m.group(1)}"


def citation_warnings(name, incident):
    """Strike-table citations a reader should know are weak, flagged into parser_warnings and
    never acted on (iteration 24 red team, PV-04). Nothing here changes `confidence`, a label or a
    weight: whether a home page counts as an outlet, and what a late sole citation is worth, are
    open owner questions, and until they are answered the flag is the whole response.

    1. A bare home-page citation. `_confidence` counts distinct hosts, so a home page can be the
       second host that makes an event "confirmed".
    2. An event whose only citation is dated more than LATE_SOLE_CITATION_DAYS after it: it may
       report a later attack rather than this one.
    """
    out = []
    label = f"{name} {reader_date(incident.get('date'))}"
    sources = incident.get("sources") or []
    for s in sources:
        if _HOME_PAGE.match(s.get("url") or ""):
            out.append(f"{label}: a citation is a publisher's home page ({_host(s['url'])}), not an article; "
                       "it is still counted as an outlet toward occurrence confidence")
    if len(sources) == 1:
        cited = _cite_day(sources[0].get("date"))
        end_raw = str(incident.get("date_end") or incident.get("date") or "")
        try:
            end = dt.date.fromisoformat(end_raw) if len(end_raw) == 10 else None
        except ValueError:
            end = None
        if cited and end and (cited - end).days > LATE_SOLE_CITATION_DAYS:
            out.append(f"{label}: the only citation is dated {reader_date(cited.isoformat())}, more than "
                       f"{LATE_SOLE_CITATION_DAYS} days after the event; it may report a later event")
    return out


if __name__ == "__main__":
    f, i, w = build()
    print(f"facilities={len(f)} incidents={len(i)} warnings={len(w)}")
