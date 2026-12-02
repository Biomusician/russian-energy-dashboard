"""Build input fingerprints (addendum §4).

WHY. The change ledger has to distinguish an asset-inventory change from a denominator change
from a source refresh from a methodology change. Those categories cannot be established from the
emitted snapshot, incidents and assets alone: two builds can differ in the scoring constants and
produce identical incidents, or refresh a vendor snapshot and produce an identical score. Without
a fingerprint of what went IN, the ledger can only report that nothing it looked at changed.

So each build stamps a hash of the logical inputs it was built from, grouped by the kind of
change each group would represent. The next build compares fingerprints and knows what class of
thing moved even when the outputs look similar.

WHAT IS DELIBERATELY NOT HASHED. Not the whole repository — a README edit is not a data change
and a ledger that said so would be noise. Only the analytical and data-contract inputs whose
change would alter what the dashboard asserts.

A missing file is recorded as missing rather than skipped. `data/raw/` is gitignored and
regenerable, so a fresh clone legitimately has none of it; recording the absence keeps a build
with no raw cache from silently looking identical to one with a full cache.

LIVE SOURCES ARE HASHED BY WHAT THE BUILD READ FROM THEM (iteration 24, UX-01). The three
Wikipedia caches are whole MediaWiki responses: any edit anywhere on the article gives a new
revision and new bytes, even when the tables this build parses are untouched. Hashing the bytes
made almost every daily refresh report "incident corpus changed" with every published record
identical, and that row stopped the ledger from calling a pure time-decay day what it was. A
build therefore passes `extracted`: a digest of what it parsed out of those pages. The raw files
still count toward `missing_inputs`. `basis` records which way the group was hashed, and two
fingerprints made different ways are not comparable (`compare`), so the switch itself is never
reported as a change.

THE SCORING CODE IS AN INPUT TOO (iteration 24, M-09). A change to how decay or facility weighting
is computed moves every number exactly as a change to `scoring.json` does, but no file above holds
it, so a code-only change was served as "No input to this build changed ... the same methodology.
Only the evaluation date moved". The `scoring_code` group fingerprints the modules the index is
computed by: `pipeline/build_index.py` and every pipeline module it imports, followed through their
own imports, so a new scoring module is covered without anyone remembering to list it. Each module
is hashed by its syntax tree with docstrings dropped, so a comment or docstring edit is not a
methodology change; the tree's shape belongs to the Python version, which is therefore part of the
group's `basis`. The first build with this group, or with another Python, is not comparable with
the build before it (`compare`), so the switch is never reported as a methodology change.
"""

import ast
import hashlib
import json
import sys
from pathlib import Path

from pipeline.config import SCHEMA_VERSION

# Logical input groups. The group name IS the change category the ledger reports, so adding a
# file to the wrong group would mislabel real changes.
INPUT_GROUPS = {
    # What events we assert happened.
    "incident_corpus": [
        "data/curated/incidents.csv",
        "data/raw/wiki_deep_strike.json",
        "data/raw/wiki_refineries.json",
        "data/raw/wiki_fuel_crisis.json",
    ],
    # What we know about repair and restoration.
    "recovery_corpus": [
        "data/curated/recovery.csv",
        "data/curated/effects.csv",
    ],
    # What infrastructure exists.
    "asset_inventory": [
        "data/curated/assets_supplement.csv",
        "data/curated/refineries_supplement.csv",
    ],
    # What the index divides by.
    "denominator_inputs": [
        "data/curated/refineries_canonical.csv",
        "data/curated/region_context.csv",
    ],
    # How the index is computed. A change here moves every number at once.
    "methodology": [
        "methodology/scoring.json",
        # Whether a campaign is active decides whether the recovery embargo applies (iteration 17).
        "data/curated/systems/conflict_campaigns.json",
    ],
    # Canonical pipeline identity, aliases, temporal status and topology.
    "pipeline_registry": [
        "data/curated/pipeline_registry.csv",
        "data/curated/pipeline_aliases.csv",
        "data/curated/pipeline_status.csv",
        "data/curated/pipeline_topology.csv",
        "data/curated/pipeline_source_map.csv",
        "data/curated/network_nodes.csv",
    ],
    # Third-party snapshots and their vintages. Changing one is a SOURCE_REFRESH even when the
    # score does not move.
    "source_snapshots": [
        "data/curated/sources.csv",
        "data/curated/crea_snapshots.csv",
        "data/vendor/gem",
        "data/vendor/entsog",
    ],
}


# Text inputs are hashed with line endings normalised: a Windows checkout holds CRLF copies of
# files git stores as LF, so the same commit fingerprinted differently on this machine and on the
# runner (iteration 17, operations red team). Binary inputs are hashed as they are.
_TEXT_SUFFIXES = {".csv", ".json", ".geojson", ".md", ".txt", ".py", ".toml", ".yml", ".yaml"}


def _hash_file(path):
    h = hashlib.sha256()
    if Path(path).suffix.lower() in _TEXT_SUFFIXES:
        h.update(Path(path).read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_dir(path):
    """Directory fingerprint over sorted (relative name, content) pairs.

    Sorted so filesystem ordering cannot change the hash, and names included so a rename is a
    change — for a vendor snapshot directory the filename usually carries the release date.
    """
    h = hashlib.sha256()
    files = sorted(p for p in path.rglob("*") if p.is_file())
    for p in files:
        h.update(p.relative_to(path).as_posix().encode("utf-8"))
        h.update(_hash_file(p).encode("ascii"))
    return h.hexdigest(), len(files)


# Live third-party pages whose bytes change with every edit to the article. With `extracted`, a
# group's members listed here are replaced by the digest of what the build parsed from them.
LIVE_SOURCES = {
    "incident_corpus": (
        "data/raw/wiki_deep_strike.json",
        "data/raw/wiki_refineries.json",
        "data/raw/wiki_fuel_crisis.json",
    ),
}
EXTRACTED_BASIS = "extracted-v1"


def extract_digest(*parts):
    """A stable digest of what a build parsed from its live sources.

    Called on the parser outputs as soon as they exist, before later steps annotate them in place
    (region codes, warnings appended for other reasons)."""
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# The scoring path starts here; everything it imports from `pipeline` is followed (scoring_modules).
SCORING_CODE_ROOTS = ("pipeline/build_index.py",)
CODE_BASIS = f"ast-v1-py{sys.version_info[0]}.{sys.version_info[1]}"


def _pipeline_imports(tree):
    """The `pipeline.*` modules one parsed module imports, anywhere in it (a function-level
    import counts: build_index imports explain, lifecycle and history that way)."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module == "pipeline":
                out.update(f"pipeline.{a.name}" for a in node.names)
            elif node.module.startswith("pipeline."):
                out.add(node.module)
        elif isinstance(node, ast.Import):
            out.update(a.name for a in node.names if a.name.startswith("pipeline."))
    return out


def scoring_modules(root):
    """Every module on the scoring path, as repository-relative paths, sorted."""
    seen, todo = set(), list(SCORING_CODE_ROOTS)
    while todo:
        rel = todo.pop()
        if rel in seen or not (root / rel).is_file():
            continue
        seen.add(rel)
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        for name in _pipeline_imports(tree):
            todo.append(name.replace(".", "/") + ".py")
    return sorted(seen)


def _strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def _hash_code(path):
    """A module's code without its comments and docstrings. Line numbers are not part of the
    dump, so moving code around without changing it is not a change either."""
    tree = _strip_docstrings(ast.parse(Path(path).read_text(encoding="utf-8")))
    return hashlib.sha256(ast.dump(tree).encode("utf-8")).hexdigest()


def _code_fingerprint(root):
    h = hashlib.sha256()
    modules = scoring_modules(root)
    for rel in modules:
        h.update(rel.encode("utf-8"))
        h.update(_hash_code(root / rel).encode("ascii"))
    return h.hexdigest()[:16], len(modules)


def fingerprint(root, extracted=None):
    """Per-group input fingerprints for one build, plus what was missing when it ran.

    `extracted` maps a group in LIVE_SOURCES to `extract_digest(...)` of what the build parsed
    from that group's live pages. Without it the pages are hashed as bytes, as before."""
    extracted = extracted or {}
    groups = {}
    missing = []
    basis = {}
    for group, members in INPUT_GROUPS.items():
        h = hashlib.sha256()
        present = 0
        live = LIVE_SOURCES.get(group, ()) if group in extracted else ()
        if live:
            basis[group] = EXTRACTED_BASIS
            h.update(b"__EXTRACTED__")
            h.update(extracted[group].encode("ascii"))
        for rel in members:
            path = root / rel
            if rel in live:
                # Read through the digest above; only its presence is recorded here.
                if path.is_file():
                    present += 1
                else:
                    missing.append(rel)
                    h.update(rel.encode("utf-8"))
                    h.update(b"__ABSENT__")
                continue
            if path.is_dir():
                digest, n = _hash_dir(path)
                h.update(rel.encode("utf-8"))
                h.update(digest.encode("ascii"))
                present += n
            elif path.is_file():
                h.update(rel.encode("utf-8"))
                h.update(_hash_file(path).encode("ascii"))
                present += 1
            else:
                missing.append(rel)
                # Recorded in the hash: a build with the file absent must not fingerprint the
                # same as one with it present but empty.
                h.update(rel.encode("utf-8"))
                h.update(b"__ABSENT__")
        groups[group] = h.hexdigest()[:16]
        groups[group + "_files"] = present

    groups["scoring_code"], groups["scoring_code_files"] = _code_fingerprint(root)
    basis["scoring_code"] = CODE_BASIS
    groups["schema_version"] = SCHEMA_VERSION
    out = {
        "groups": {k: v for k, v in groups.items() if not k.endswith("_files")},
        "file_counts": {k[:-6]: v for k, v in groups.items() if k.endswith("_files")},
        "missing_inputs": missing,
        "schema_version": SCHEMA_VERSION,
    }
    if basis:
        out["basis"] = basis
    return out


def output_fingerprint(payloads):
    """Fingerprint of the analytic OUTPUT, so a build can be identified by what it produced.

    Deliberately excludes `snapshot.json` — it carries this value, so hashing it would be
    circular — and excludes build_time everywhere, since a rebuild of identical inputs must
    fingerprint identically or the ledger would report a change on every rerun.
    """
    h = hashlib.sha256()
    for name in sorted(payloads):
        h.update(name.encode("utf-8"))
        h.update(json.dumps(payloads[name], sort_keys=True, ensure_ascii=False,
                            default=str).encode("utf-8"))
    return h.hexdigest()[:16]


def compare(prev, curr):
    """Which input groups moved between two builds.

    Returns (changed_groups, comparable). `comparable` is False when either side carries no
    fingerprint — an older payload predates this file, and reporting "nothing changed" for it
    would be an assertion we cannot support. It is also False when a group was hashed one way in
    one build and another way in the other (`basis`): the hashes then differ whatever happened;
    and when one build fingerprints a group the other does not (the first `scoring_code` build).
    """
    if not prev or not curr:
        return [], False
    if (prev.get("basis") or {}) != (curr.get("basis") or {}):
        return [], False
    pg = (prev or {}).get("groups") or {}
    cg = (curr or {}).get("groups") or {}
    if not pg or not cg:
        return [], False
    # A group one build has and the other lacks was added (or retired) in between: the build
    # without it says nothing about it either way, so its "change" is unknown, not a change.
    if set(pg) != set(cg):
        return [], False
    return sorted(k for k in set(pg) | set(cg) if pg.get(k) != cg.get(k)), True
