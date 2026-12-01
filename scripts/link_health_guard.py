"""Guards for the weekly link-health run (.github/workflows/link-health.yml).

    python scripts/link_health_guard.py preflight    refuse to start if a corpus outgrew the request cap
    python scripts/link_health_guard.py validate     refuse to commit a file the daily build would refuse
    python scripts/link_health_guard.py summary [--impact-summary PATH]
                                                     counts for the job summary: states only, no address

WHY PREFLIGHT. scripts/check_source_links.py stops asking once it reaches EDM_LINK_MAX_REQUESTS and
marks the rest `unchecked`. The country and impact writers then leave those addresses out of the
public file, so a capped run would silently ERASE states an earlier run had recorded, and the
theatre file would carry `unchecked` for them. The cap is a runaway guard, not a sampling knob:
if any corpus has more addresses than the cap, the run must not start.

WHY VALIDATE. The daily refresh's build refuses a link-health file that names a citation no
published record carries (build_systems.link_health_problems, global_impacts.link_problems), and its
test gate checks the same thing. A bad file committed here would therefore stop the DAILY
PUBLICATION, the failure CLAUDE.md and ci.yml exist to prevent. The impact build goes further: it
refuses an attack record whose short or redirecting citation the check no longer reaches at that
address, so a changed STATE alone can stop the build (impact_gate_problems). So the scheduled run
checks the files with the build's own functions before it commits, and again after rebasing onto
any commit that landed meanwhile (a record withdrawn mid-run is exactly the case those checks were
written for).

Reads the committed records and the three public files. Never edits either.
"""

import importlib.util
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import build_systems as B  # noqa: E402
from pipeline import global_impacts as GI  # noqa: E402
from pipeline import systems  # noqa: E402

PUBLIC_FILES = ("data/curated/systems/source_link_health.json",
                "data/curated/global_impacts/link_health.json",
                "data/curated/theatre_link_health.json")
IMPACT_KEYS = {"checked", "note", "link_states"}


def checker():
    """scripts/check_source_links.py as a module. It reads EDM_LINK_MAX_REQUESTS at import, so the
    cap seen here is the cap the run will use."""
    spec = importlib.util.spec_from_file_location("check_source_links", ROOT / "scripts" / "check_source_links.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# --- preflight ------------------------------------------------------------------------------------

def address_counts(lc):
    return {"country_systems": len(lc.cited_urls()),
            "impact_layer": len({c[3] for c in lc.impact_citations()}),
            "theatre": len(lc.theatre_urls())}


def preflight_problems(counts, cap):
    return [f"{corpus}: {n} addresses but the request cap is {cap}; a capped run would drop known states. "
            "Raise EDM_LINK_MAX_REQUESTS in link-health.yml deliberately."
            for corpus, n in sorted(counts.items()) if n > cap]


# --- validate -------------------------------------------------------------------------------------

def theatre_problems(doc, cited, vocabulary):
    """The theatre file speaks only of served theatre citations, in the impact vocabulary, and
    never carries `unchecked` (a capped run's mark, which would read as a check that happened)."""
    out = []
    states = doc.get("link_states") or {}
    out += [f"theatre_link_health: {u} is not a citation of any served theatre event" for u in sorted(set(states) - set(cited))]
    out += [f"theatre_link_health: {u} has state {s!r}" for u, s in sorted(states.items())
            if s not in vocabulary or s in ("unchecked", "archived_copy")]
    return out


def impact_gate_problems():
    """The impact build's whole gate, with the link states as they now stand on disk.

    A link state is not only displayed there. An abstracted (attack) record may cite a short or
    redirecting address only while the check reached it at that address (`reachable`), because where
    it lands may name what the record withholds (global_impacts.alias_unresolved). So a re-check
    that finds such an address refused or redirected makes the build REFUSE the record, and the
    daily refresh would stop. Running the gate here turns that into a failed link-health run, which
    an analyst fixes by replacing the citation, instead of a frozen publication. The gate's other
    checks already pass on the committed records, so only a link-state change can fail it."""
    ctx = GI.load_context()  # reads both public link-health files fresh, as the build does
    return GI.gate(*GI.load_curated(), ctx)


def validate_problems(root=ROOT, lc=None, impact_gate=impact_gate_problems):
    lc = lc or checker()
    out = []
    country = root / PUBLIC_FILES[0]
    if country.exists():
        curated = {sid: (None, load(B.SYSTEMS_CURATED / sid / "events.json")["events"], None)
                   for sid in systems.COUNTRY_SYSTEMS}
        out += B.link_health_problems(load(country), curated)
    impact = root / PUBLIC_FILES[1]
    if impact.exists():
        doc = load(impact)
        if set(doc) != IMPACT_KEYS:
            out.append(f"global_impacts/link_health.json: keys {sorted(doc)}, expected {sorted(IMPACT_KEYS)}")
        events, context, _ = GI.load_curated()
        out += GI.link_problems(doc.get("link_states") or {}, events, context)
        out += [f"global_impacts/link_health.json: {u} is unchecked" for u, s in (doc.get("link_states") or {}).items()
                if s in ("unchecked", "archived_copy")]
    if impact_gate:
        out += impact_gate()
    theatre = root / PUBLIC_FILES[2]
    if theatre.exists():
        out += theatre_problems(load(theatre), lc.theatre_urls(), lc.impact_states())
    return out


# --- summary --------------------------------------------------------------------------------------

def summary_lines(root=ROOT, impact_summary=None):
    """Markdown for $GITHUB_STEP_SUMMARY: each file's date and counts by state. No address, no
    record id: a public run log is not the place to point at one citation."""
    lines = ["## Link health", "", "| File | Checked | States |", "|---|---|---|"]
    for rel in PUBLIC_FILES:
        path = root / rel
        if not path.exists():
            lines.append(f"| `{rel}` | not recorded | |")
            continue
        doc = load(path)
        counts = dict(sorted(Counter((doc.get("link_states") or {}).values()).items()))
        lines.append(f"| `{rel}` | {doc.get('checked')} | {counts} |")
    if impact_summary and Path(impact_summary).exists():
        # The redirect-safety findings stay on the runner and vanish with it; only their number is
        # reported, so a maintainer knows to re-run --impacts locally and read them there.
        hits = len(load(impact_summary).get("safety_hits") or [])
        lines += ["", f"Impact-layer redirect-safety hits: {hits}"
                  + (" (re-run `check_source_links.py --impacts` locally to read them)" if hits else "")]
    return lines


def main(argv):
    if not argv or argv[0] not in ("preflight", "validate", "summary"):
        print(__doc__)
        return 2
    if argv[0] == "preflight":
        lc = checker()
        counts = address_counts(lc)
        problems = preflight_problems(counts, lc.MAX_REQUESTS)
        print(f"addresses per corpus {counts}; request cap per run {lc.MAX_REQUESTS}")
    elif argv[0] == "validate":
        problems = validate_problems()
        if problems and os.environ.get("GITHUB_ACTIONS") == "true":
            # A problem names the address of a citation no published record carries: typically a
            # record withdrawn or held mid-run, whose address can name the facility. A public run
            # log must not print it; the count is enough to stop the commit.
            problems = [f"{len(problems)} link-health problem(s): a file names a citation no published record "
                        "carries, or a state the build refuses. Run `scripts/link_health_guard.py validate` "
                        "locally to read them; addresses are not printed in a public log."]
    else:
        path = argv[argv.index("--impact-summary") + 1] if "--impact-summary" in argv else None
        print("\n".join(summary_lines(impact_summary=path)))
        return 0
    for p in problems:
        print(f"::error::{p}")
    if not problems:
        print(f"{argv[0]}: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
