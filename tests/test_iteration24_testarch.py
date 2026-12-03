"""Iteration 24, second red-team wave: the test architecture itself (TA-02, TA-03, TA-05).

Each test here guards a way the suite could go green while the thing it protects is broken: a
repository-only test that can freeze the daily publication, a served file no test compares, and a
skip that fires exactly when the payload regresses.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"


# ---------------------------------------------------------------------- TA-02
#
# refresh.yml commits the day's data only if `pytest -m "not repo_hygiene and not needs_raw_cache"`
# passes. A test that reads only this repository's own text (frontend source, scripts, docs,
# workflows, the mutation campaign) and never the payload cannot find anything wrong with the data,
# yet unmarked it can freeze publication: the two mutation-anchor tests did exactly that at a2def35.
# test_no_prose_lint_can_freeze_the_daily_publication looks only at test_pipeline.py and five
# helper names. This classifies every test in tests/ by what it reads.

# A string literal naming repository text that is not the payload.
REPO_TEXT = re.compile(
    r"web/src|^src$|\.tsx?$|\.css$|\.html$|\.md$|\.ya?ml$|\.github|^docs$|^docs/|/docs/|^e2e$|e2e/|"
    r"mutation_campaign|package(-lock)?\.json$|pyproject\.toml$|^scripts$|^scripts/|^workflows$|"
    r"^test_\*\.py$")
# A string literal naming the payload, in either tree, or the curated and methodology files the
# build reads: a test of those is a test of what is published.
PAYLOAD_TEXT = re.compile(r"processed|public/data|^public$|curated|^methodology$|^methodology/")
# Names that are the payload's location without a literal in this file (pipeline.config.PROCESSED,
# outputs.processed()).
PAYLOAD_NAMES = {"PROCESSED", "PROCESSED_DIR", "WEB_DATA", "processed", "CURATED", "SYSTEMS_CURATED"}


def _refresh_scripts():
    """Scripts the daily refresh runs. A test of one of them is about publication, so naming it
    does not make a test repository-only."""
    wf = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
    return set(re.findall(r"scripts/(\w+)\.py", wf))


def _strings_and_refs(node, skip_docstring):
    """String literals and referenced names under `node`, leaving out the prose about the test:
    its docstring, assertion messages and skip reasons are not files it reads."""
    import ast
    ignored = set()
    body = getattr(node, "body", None)
    if skip_docstring and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        ignored.add(id(body[0].value))
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assert) and sub.msg is not None:
            ignored |= {id(n) for n in ast.walk(sub.msg)}
        if isinstance(sub, ast.keyword) and sub.arg in ("reason", "msg"):
            ignored |= {id(n) for n in ast.walk(sub.value)}
        if isinstance(sub, ast.Call) and getattr(sub.func, "attr", "") in ("skip", "fail", "xfail"):
            ignored |= {id(n) for a in sub.args for n in ast.walk(a)}
    strings, refs, imports = set(), set(), {}
    for sub in ast.walk(node):
        if id(sub) in ignored:
            continue
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            strings.add(sub.value)
        elif isinstance(sub, ast.Name):
            refs.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            refs.add(sub.attr)
            if isinstance(sub.value, ast.Name):
                refs.add(f"{sub.value.id}.{sub.attr}")
        elif isinstance(sub, ast.ImportFrom) and (sub.module or "").startswith("tests"):
            for a in sub.names:
                if sub.module == "tests":
                    imports[a.asname or a.name] = (a.name, None)
                else:
                    imports[a.asname or a.name] = (sub.module.split(".")[-1], a.name)
    return strings, refs, imports


def _module_index():
    """Per test module: its module-level definitions (functions and assigned names), each with its
    strings and references, and the names it imports from other test modules."""
    import ast
    index = {}
    for path in sorted(TESTS.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defs, imports, tests, pytestmark = {}, {}, [], ""
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                strings, refs, imp = _strings_and_refs(node, skip_docstring=True)
                if re.search(r"Path\(__file__\)\.read_text", ast.unparse(node)):
                    strings.add("__file__")             # reads its own test file's source
                defs[node.name] = (strings, refs)
                imports.update(imp)
                if node.name.startswith("test_"):
                    tests.append(node)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                strings, refs, _ = _strings_and_refs(node, skip_docstring=False)
                refs.discard("__file__")                # ROOT = Path(__file__)...: a location, not a read
                for t in targets:
                    for name in [n.id for n in ast.walk(t) if isinstance(n, ast.Name)]:
                        defs[name] = (strings, refs)
                        if name == "pytestmark":
                            pytestmark = ast.unparse(node.value)
            elif isinstance(node, ast.ImportFrom):
                imports.update(_strings_and_refs(node, skip_docstring=False)[2])
        index[path.stem] = {"defs": defs, "imports": imports, "tests": tests, "pytestmark": pytestmark,
                            "source": path.read_text(encoding="utf-8").splitlines(keepends=True)}
    return index


def _closure_strings(index, module, strings, refs):
    """Every string a test can reach through module-level helpers and constants, its own module's
    and those it imports from other test modules."""
    seen, out, todo = set(), set(strings), [(module, r) for r in refs]
    while todo:
        mod, ref = todo.pop()
        if (mod, ref) in seen or mod not in index:
            continue
        seen.add((mod, ref))
        if ref in PAYLOAD_NAMES:
            out.add("<processed>")
        entry = index[mod]
        if "." in ref:                                  # T.helper, where T is an imported test module
            alias, attr = ref.split(".", 1)
            target = entry["imports"].get(alias)
            if target and target[1] is None:
                todo.append((target[0], attr))
            continue
        if ref in entry["defs"]:
            s, r = entry["defs"][ref]
            out |= s
            todo += [(mod, x) for x in r]
        elif ref in entry["imports"] and entry["imports"][ref][1] is not None:
            todo.append(entry["imports"][ref])
    return out


def classify_tests():
    """Every top-level test in tests/, with whether it reads repository text, the payload, or both,
    whether it is marked repo_hygiene, and whether it needs the frontend bundler."""
    index = _module_index()
    refresh = _refresh_scripts()
    script_stems = {p.stem for p in (ROOT / "scripts").glob("*.py")}
    out = []
    for module, entry in index.items():
        for node in entry["tests"]:
            lines = entry["source"]
            decorators = "".join("".join(lines[d.lineno - 1:d.end_lineno]) for d in node.decorator_list)
            strings, refs = entry["defs"][node.name]
            reach = _closure_strings(index, module, strings, refs)
            repo = {s for s in reach if (REPO_TEXT.search(s) and not s.startswith(("http://", "https://")))
                    or s == "__file__"}
            if repo and repo <= {"scripts"} | {s for s in repo if s.startswith("scripts/")}:
                named = {stem for stem in script_stems if any(stem in s for s in reach)}
                if named and named <= refresh:
                    repo = set()                         # tests a script the refresh itself runs
            out.append({
                "file": f"{module}.py", "name": node.name, "repo": bool(repo), "repo_tokens": repo,
                "payload": any(PAYLOAD_TEXT.search(s) for s in reach),
                "marked": "repo_hygiene" in decorators or "repo_hygiene" in entry["pytestmark"],
                "bundler": "needs_bundler" in decorators,
            })
    return out


# Unmarked tests the classifier calls repository-only, each with the reason it is not.
NOT_REPOSITORY_ONLY = {
    "test_pipeline.py::test_complete_means_every_declared_lane_was_executed":
        "'docs/x.md' is a synthetic argument to the coverage function; the test reads no document",
    "test_iteration24_hotfix.py::test_no_served_impact_record_matches_a_record_held_in_a_country_queue":
        "reconciles the curated impact corpus, the data being published, against the local country queues; "
        "it skips wherever the queue is absent (CI and the refresh runner)",
}
# Marked tests the classifier cannot see reading the repository, each with the reason the mark holds.
MARKED_WITHOUT_A_VISIBLE_READ = {
    "test_run_checks.py::test_the_ci_step_parser_reads_blocks_and_actions":
        "a unit test of the ci.yml parser the drift test uses; the module is tooling, marked as a whole",
}


def _key(r):
    return f"{r['file']}::{r['name']}"


@pytest.mark.repo_hygiene
def test_no_unmarked_test_reads_only_the_repository():
    """A test that reads this repository's own text and never the payload must carry repo_hygiene,
    or the daily refresh waits on it. Tests behind needs_bundler are exempt: they skip wherever
    node_modules is absent, and the refresh runner never installs it (asserted below)."""
    results = classify_tests()
    assert len(results) > 1000, "the classifier found almost no tests"
    offenders = [_key(r) for r in results
                 if r["repo"] and not r["payload"] and not r["marked"] and not r["bundler"]
                 and _key(r) not in NOT_REPOSITORY_ONLY]
    assert offenders == [], (
        f"{len(offenders)} tests read only repository text (frontend source, scripts, docs, workflows) "
        f"but are not marked repo_hygiene, so a non-data edit can freeze the daily publication: "
        f"{offenders[:15]}. Add @pytest.mark.repo_hygiene, or list the test in NOT_REPOSITORY_ONLY "
        f"with the reason.")
    refresh = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
    assert "npm ci" not in refresh and "npm install" not in refresh, (
        "the refresh now installs node_modules, so needs_bundler tests run there: drop their exemption")
    stale = [k for k in NOT_REPOSITORY_ONLY if k not in {_key(r) for r in results}]
    assert stale == [], f"allow-list entries for tests that no longer exist: {stale}"


@pytest.mark.repo_hygiene
def test_every_marked_test_reads_the_repository_in_any_file():
    """The other direction, across tests/ (it was checked in test_pipeline.py only): a marked test
    that reads no repository text is a data test moved out of the publication gate."""
    results = classify_tests()
    suspicious = [_key(r) for r in results if r["marked"] and not r["repo"]
                  and _key(r) not in MARKED_WITHOUT_A_VISIBLE_READ]
    assert suspicious == [], (
        f"marked repo_hygiene but reading no repository text, so removed from the publication gate "
        f"without a reason: {suspicious}")


def test_the_classifier_tells_a_source_lint_from_a_payload_test(tmp_path, monkeypatch):
    """The two lints above are only as good as classify_tests; pin what it decides."""
    sample = tmp_path / "tests"
    sample.mkdir()
    (sample / "test_sample.py").write_text(
        "import pytest\nfrom pathlib import Path\n"
        "ROOT = Path(__file__).resolve().parent.parent\n"
        "SRC = ROOT / 'web' / 'src'\nOUT = ROOT / 'data' / 'processed'\n"
        "def _load():\n    return (ROOT / 'scripts' / 'mutation_campaign.py').read_text()\n"
        "def test_reads_source():\n    assert (SRC / 'App.tsx').exists()\n"
        "def test_reads_campaign_through_a_helper():\n    assert _load()\n"
        "def test_reads_payload_and_source():\n    assert (OUT / 'x.json').exists() and (SRC / 'a.ts').exists()\n"
        "def test_message_is_not_a_read():\n    assert 1, 'see docs/METHODOLOGY.md'\n"
        "@pytest.mark.repo_hygiene\ndef test_marked():\n    assert (SRC / 'App.tsx').exists()\n",
        encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "refresh.yml").write_text("run: python scripts/verify_staged.py\n",
                                                                     encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "TESTS", sample)
    monkeypatch.setattr(here, "ROOT", tmp_path)
    got = {r["name"]: (r["repo"], r["payload"], r["marked"]) for r in classify_tests()}
    assert got == {
        "test_reads_source": (True, False, False),
        "test_reads_campaign_through_a_helper": (True, False, False),
        "test_reads_payload_and_source": (True, True, False),
        "test_message_is_not_a_read": (False, False, False),
        "test_marked": (True, False, True),
    }


# ---------------------------------------------------------------------- TA-08

def _campaign():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mutation_campaign", ROOT / "scripts" / "mutation_campaign.py")
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)
    return mc


@pytest.mark.repo_hygiene
def test_the_mutation_campaign_keeps_the_projects_addopts_and_names_what_failed():
    """`-o addopts=` dropped --strict-markers inside every mutant run, the defect the gate's own
    mutant forbids; and a kill was counted with no record of which test made it (TA-08)."""
    mc = _campaign()
    argv = mc._argv("some_key")
    assert not any("addopts" in a for a in argv) and "-o" not in argv
    assert "-rf" in argv and argv[-2:] == ["-k", "some_key"]
    stdout = ("..F.\n=========================== short test summary info ============================\n"
              "FAILED tests/test_x.py::test_a - AssertionError: no\n"
              "FAILED tests/test_y.py::test_b[ir] - assert 1 == 2\n1 failed, 3 passed in 1.2s\n")
    assert mc.failed_ids(stdout) == ["tests/test_x.py::test_a", "tests/test_y.py::test_b[ir]"]
    assert mc.classify(1, stdout.splitlines()[-1]) == "caught"


# ---------------------------------------------------------------------- TA-07

@pytest.mark.repo_hygiene
def test_every_test_file_is_one_the_mutation_campaign_runs():
    """Six test files, the 24-19 UX guards among them, were outside TEST_FILES, so no mutant could
    ever be caught by them (TA-07). A new test file is in the campaign unless listed here."""
    mc = _campaign()
    outside = sorted(p.relative_to(ROOT).as_posix() for p in TESTS.glob("test_*.py")
                     if p.relative_to(ROOT).as_posix() not in mc.TEST_FILES)
    assert outside == [], f"test files the mutation campaign never runs: {outside}"


@pytest.mark.repo_hygiene
def test_every_iteration24_red_team_guard_is_selected_by_a_mutant():
    """The 24-21 red-team files were in TEST_FILES, yet no mutant's -k key selected any of their tests,
    so "every mutant caught" said nothing about M-01, M-06, M-07, AB-13, RT-03 or SAFE-24-02 (TA-07).
    Each test function in the files below must be selected by at least one mutant's key (a payload
    test may be selected through the unit test beside it; such tests are listed with the reason)."""
    import ast
    from _pytest.mark.expression import Expression
    mc = _campaign()
    keys = [Expression.compile(k) for _name, _edits, k in mc.MUTATIONS]
    payload_only = {
        "test_served_full_reconstitutions_equal_the_curated_fully_reconstituted_episodes":
            "reads the committed payload, which a mutant of the code does not rebuild; M01 is guarded by the unit test",
        "test_no_served_restoration_row_belongs_to_a_partial_restart": "payload; M02's unit test is selected",
        "test_the_served_horizon_note_matches_its_own_counts": "payload; M06's unit and build tests are selected",
        "test_a_record_with_a_sourced_estimate_still_reads_estimated": "the unchanged half of M07, not a guard",
        "test_no_served_lifecycle_episode_contradicts_its_own_half_life_kind": "payload; M07's unit test is selected",
        "test_rt03_the_served_field_note_is_the_pipelines": "payload; RT03a's unit test is selected",
    }
    files = ("test_iteration24_redteam_recovery.py", "test_iteration24_redteam_wording.py",
             "test_iteration24_theatre.py", "test_iteration24_ux_area_c.py", "test_iteration24_absence_ts.py")
    unguarded = []
    for name in files:
        tree = ast.parse((TESTS / name).read_text(encoding="utf-8"))
        for node in tree.body:
            if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
                continue
            if node.name in payload_only:
                continue
            if any("skipif" in ast.unparse(d) and "RAW_ADMIN0" in ast.unparse(d) for d in node.decorator_list):
                continue                      # needs data/raw, which the campaign copies only when present
            if not any(k.evaluate(lambda s, n=node.name: s.lower() in n.lower()) for k in keys):
                unguarded.append(f"{name}::{node.name}")
    assert unguarded == [], f"no mutant selects these guards: {unguarded}"


# ---------------------------------------------------------------------- TA-05

@pytest.mark.repo_hygiene
def test_no_test_skips_because_the_payload_predates_a_fix():
    """A "payload predates the fix; the lead rebuilds after merging" skip is transitional by design.
    Once the rebuild lands it is dead code that can only turn a regression, or a stale committed
    payload, into a green skip; one was even keyed on the defect's own retired sentence. A payload
    that lacks a field is a failure. Eight such branches outlived their rebuild (TA-05)."""
    offenders = []
    for path in sorted(TESTS.glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"predates", line) and re.search(r"skip|PREDATES", line):
                offenders.append(f"{path.name}:{n}")
    assert offenders == [], (
        f"a test skips because the payload predates a fix: {offenders}. Rebuild the payload and "
        f"let a missing field fail.")


# ---------------------------------------------------------------------- TA-03

PROCESSED = ROOT / "data" / "processed"
SERVED = ROOT / "web" / "public" / "data"

# Files allowed to differ between the two trees, each with its reason. Empty: pipeline.run copies
# the whole tree and prunes what it no longer makes, so the browser's copy is the build's copy.
MIRROR_EXCEPTIONS: dict[str, str] = {}


def _tree(root):
    return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}


def test_the_committed_payload_is_present():
    """ci.yml's "the payload must be present, or the suite skipped most of itself" step, mirrored
    into the gate's pytest step (TA-10). About 136 tests skip when their artifact is missing, so a
    checkout without the committed payload would otherwise report green. Never skips."""
    assert (PROCESSED / "snapshot.json").is_file(), "data/processed/snapshot.json is missing"
    assert (SERVED / "snapshot.json").is_file(), "web/public/data/snapshot.json is missing"


@pytest.mark.skipif(not (PROCESSED / "snapshot.json").exists(), reason="no built payload")
def test_the_served_tree_is_the_built_tree_byte_for_byte():
    """The scope-boundary walks (no coordinate, no range-to-target field, no out-of-scope key) read
    data/processed; production serves web/public/data. Only the country and global files were ever
    byte-compared, so a coordinate in the served incidents.json, or a file present only in the
    served tree, passed every test (TA-03). The two trees must be the same set of files with the
    same bytes, apart from MIRROR_EXCEPTIONS."""
    built, served = _tree(PROCESSED), _tree(SERVED)
    only_built = sorted(set(built) - set(served) - set(MIRROR_EXCEPTIONS))
    only_served = sorted(set(served) - set(built) - set(MIRROR_EXCEPTIONS))
    assert only_served == [], f"served but never built, so no scope test read them: {only_served}"
    assert only_built == [], f"built but not served: {only_built}"
    different = sorted(n for n in set(built) & set(served) - set(MIRROR_EXCEPTIONS)
                       if built[n].read_bytes() != served[n].read_bytes())
    assert different == [], (
        f"the served copy differs from the build's, so the scope tests did not read what ships: "
        f"{different}. Rebuild with pipeline.run, which mirrors the tree; never hand-edit either copy.")
    assert len(built) > 50, "the comparison read almost nothing"
