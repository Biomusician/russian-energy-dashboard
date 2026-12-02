"""The run checks: scripts/gate.py, scripts/verify_production.py, scripts/safety_scan.py.

These are the commands a run uses to prove its own work (CLAUDE.md, "Commands"). A gate that
cannot fail, or that is weaker than CI, is worse than none: it turns "I could not check" into "it
passed". So the tests below make the gate fail on purpose, and hold its commands to CI's.

repo_hygiene: they test the repository's tooling, not the payload, so the daily refresh never
waits on them (pyproject.toml, markers).
"""

import importlib.util
import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.repo_hygiene

ROOT = Path(__file__).resolve().parent.parent


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gate = _script("gate")
verify = _script("verify_production")
scan = _script("safety_scan")

PY = sys.executable


def _step(name, code, needs=None):
    return {"name": name, "cwd": ROOT, "needs": needs, "argv": [PY, "-c", code]}


# --------------------------------------------------------------------------
# gate.py fails when it should
# --------------------------------------------------------------------------

def test_a_failing_step_makes_the_gate_exit_non_zero(tmp_path):
    lines = []
    code = gate.run_steps([_step("ok", "print('1 passed')"),
                           _step("bad", "import sys; print('1 failed'); sys.exit(3)"),
                           _step("later", "print('2 passed')")], log_dir=tmp_path, out=lines.append)
    assert code == 1
    assert any(ln.startswith("FAIL  bad") and "exit 3" in ln for ln in lines), lines
    # A failure does not hide later verdicts: the step after it still ran and reported.
    assert any(ln.startswith("PASS  later") for ln in lines), lines
    assert lines[-1].startswith("GATE FAIL") and "bad" in lines[-1]
    assert "1 failed" in (tmp_path / "bad.log").read_text(encoding="utf-8")


def test_the_gate_passes_only_when_every_step_passes(tmp_path):
    lines = []
    assert gate.run_steps([_step("a", "pass"), _step("b", "pass")], log_dir=tmp_path, out=lines.append) == 0
    assert lines[-1].startswith("GATE PASS")


def test_a_step_whose_prerequisite_failed_is_skipped_and_counts_as_failure(tmp_path):
    lines = []
    code = gate.run_steps([_step("build", "raise SystemExit(1)"),
                           _step("e2e", "print('never runs')", needs="build")], log_dir=tmp_path, out=lines.append)
    assert code == 1
    assert any(ln.startswith("SKIP  e2e") for ln in lines), lines
    assert not (tmp_path / "e2e.log").exists()
    assert "e2e" in lines[-1]


def test_e2e_refuses_a_port_something_else_holds(tmp_path):
    """Outside CI, Playwright reuses a server already on its port, which may serve an old build."""
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        port = held.getsockname()[1]
        step = dict(_step("e2e", "print('would run')"), port=port)
        lines = []
        assert gate.run_steps([step], log_dir=tmp_path, out=lines.append) == 1
    assert "already in use" in lines[0]


def test_a_missing_node_fails_rather_than_skips(tmp_path):
    steps = gate.steps_for(None)
    lines = []
    assert gate.run_steps(gate.select(steps, only="typecheck"), log_dir=tmp_path, out=lines.append) == 1
    assert "Node not found" in lines[0]


def test_quick_and_only_choose_the_right_steps():
    steps = gate.steps_for("node")
    assert [s["name"] for s in gate.select(steps, quick=True)] == ["pytest", "typecheck", "vitest"]
    assert [s["name"] for s in gate.select(steps, only="build")] == ["build"]
    assert [s["name"] for s in gate.select(steps)] == ["pytest", "typecheck", "vitest", "build-tsc", "build", "e2e"]


def test_the_gate_command_line_rejects_quick_with_only():
    proc = subprocess.run([PY, str(ROOT / "scripts" / "gate.py"), "--quick", "--only", "build"],
                          capture_output=True, text=True)
    assert proc.returncode == 2


# --------------------------------------------------------------------------
# gate.py is no weaker than CI
# --------------------------------------------------------------------------

def test_the_gate_runs_what_ci_runs():
    """Every check ci.yml runs has a gate step running the same program with the same arguments.
    If a package script or the workflow changes, this fails until the gate follows."""
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    runs = [m.strip() for m in re.findall(r"^\s+run: (.+)$", ci, flags=re.M)]
    for needed in ("python -m pytest", "npm run typecheck", "npm run test", "npm run build"):
        assert needed in runs, f"ci.yml no longer runs {needed!r}; update scripts/gate.py and this test"
    assert any(r.startswith("npm run e2e") for r in runs)
    assert re.search(r'EDM_REQUIRE_BUNDLER: "1"', ci)

    scripts = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert scripts["typecheck"] == "tsc --noEmit"
    assert scripts["test"] == "vitest run"
    assert scripts["build"] == "tsc -b && vite build"
    assert scripts["e2e"] == "vite build && playwright test"

    steps = {s["name"]: s for s in gate.steps_for("node")}
    tail = lambda name, n: [Path(a).name if i == 0 else a for i, a in enumerate(steps[name]["argv"][1:][-n:])]  # noqa: E731
    assert tail("typecheck", 2) == ["tsc", "--noEmit"]
    assert tail("vitest", 2) == ["vitest.mjs", "run"]
    assert tail("build-tsc", 2) == ["tsc", "-b"]
    assert tail("build", 2) == ["vite.js", "build"]
    assert steps["e2e"]["argv"][2] == "test" and Path(steps["e2e"]["argv"][1]).parts[-2:] == ("test", "cli.js")
    assert steps["e2e"]["needs"] == "build"
    assert gate.env_for_steps()["EDM_REQUIRE_BUNDLER"] == "1"


# The reverse direction. Every step ci.yml takes is either mirrored by a gate step (named here) or
# is CI-only, with the reason the gate does not need it. A new ci.yml step is in neither until
# someone decides which, so it cannot pass unmirrored (TA-10).
CI_MIRRORED = {
    "python -m pytest": "pytest",
    "npm run typecheck": "typecheck",
    "npm run test": "vitest",
    "npm run build": "build",
    "npm run e2e": "e2e",
    # ci.yml's "the payload must be present" block. The gate's pytest step runs
    # tests/test_iteration24_testarch.py::test_the_committed_payload_is_present, which asserts it.
    "test -f data/processed/snapshot.json; test -f web/public/data/snapshot.json": "pytest",
}
CI_ONLY = {
    "npm ci": "installs node_modules on a fresh runner; the gate uses the checkout's installed tree",
    "pip install pytest": "installs pytest on a fresh runner; the gate runs the project's .venv",
    "npx playwright install --with-deps chromium": "installs the browser on a fresh runner; the gate "
                                                    "uses the one Playwright already installed here",
    "actions/checkout@v4": "the gate runs in the checkout it is started from",
    "actions/setup-python@v5": "the gate runs the project's .venv Python",
    "actions/setup-node@v4": "the gate finds node in tools/node (scripts/gate.py find_node)",
    "actions/upload-artifact@v4": "keeps a failed run's report; the gate writes web/.gate-logs instead",
}


def _ci_steps(text):
    """Each `run:` command (a block joined with '; ') and each `uses:` action in a workflow."""
    lines, out, i = text.splitlines(), [], 0
    while i < len(lines):
        m = re.match(r"^(\s*)(?:- )?(run|uses): ?(.*)$", lines[i])
        i += 1
        if not m:
            continue
        indent, kind, value = len(m.group(1)), m.group(2), m.group(3).strip()
        if kind == "run" and value in ("|", ">"):
            block = []
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                if lines[i].strip() and not lines[i].strip().startswith("#"):
                    block.append(lines[i].strip())
                i += 1
            value = "; ".join(block)
        out.append(value)
    return out


def test_every_ci_step_is_mirrored_by_the_gate_or_declared_ci_only():
    """test_the_gate_runs_what_ci_runs checks that four named commands are still in ci.yml; nothing
    checked the reverse, so ci.yml's payload-presence step had no gate counterpart and a new CI step
    would have passed unmirrored (TA-10)."""
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    steps = _ci_steps(ci)
    assert len(steps) > 10, "the workflow parse found almost nothing"
    gate_steps = {s["name"] for s in gate.steps_for("node")}
    unmatched = []
    for step in steps:
        key = "npm run e2e" if step.startswith("npm run e2e") else step
        if key in CI_ONLY:
            continue
        if key not in CI_MIRRORED:
            unmatched.append(step)
            continue
        assert CI_MIRRORED[key] in gate_steps, f"{step!r} is mirrored by a gate step that no longer exists"
    assert unmatched == [], (
        f"ci.yml runs {unmatched} with no gate counterpart. Add a gate step and name it in "
        f"CI_MIRRORED, or add it to CI_ONLY with the reason the gate does not need it.")
    # Neither list may name a step ci.yml stopped taking: an allow-list entry outlives its reason.
    seen = {("npm run e2e" if s.startswith("npm run e2e") else s) for s in steps}
    assert set(CI_MIRRORED) | set(CI_ONLY) <= seen, sorted(set(CI_MIRRORED) | set(CI_ONLY) - seen)
    presence = (ROOT / "tests" / "test_iteration24_testarch.py").read_text(encoding="utf-8")
    assert "def test_the_committed_payload_is_present(" in presence


def test_the_ci_step_parser_reads_blocks_and_actions():
    text = ("    steps:\n      - uses: actions/checkout@v4\n        with:\n          ref: x\n"
            "      - name: a\n        run: |\n          test -f a\n          # note\n          test -f b\n\n"
            "      - name: b\n        run: npm ci\n")
    assert _ci_steps(text) == ["actions/checkout@v4", "test -f a; test -f b", "npm ci"]


def test_pytest_in_the_gate_keeps_the_projects_addopts():
    """The scratchpad gate this replaced passed -o addopts="", which drops --strict-markers."""
    argv = gate.steps_for("node")[0]["argv"]
    assert argv[-2:] == ["-m", "pytest"]
    assert not any("addopts" in a or a == "-o" for a in argv)
    assert "--strict-markers" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# verify_production.py
# --------------------------------------------------------------------------

SECRET = b"CONTENT-THAT-MUST-NEVER-BE-PRINTED"


def test_a_served_file_that_differs_fails_and_its_contents_are_never_printed(monkeypatch, tmp_path):
    # A throwaway repository, so this runs anywhere (the mutation sandbox is not a git checkout).
    run = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], capture_output=True, check=True)  # noqa: E731
    run("init", "-q")
    run("config", "user.email", "t@example.org")
    run("config", "user.name", "T")
    data = tmp_path / "web" / "public" / "data"
    (data / "global").mkdir(parents=True)
    for name in ("snapshot.json", "global/manifest.json", "global/impacts.json"):
        (data / name).write_text(json.dumps({"file": name}), encoding="utf-8")
    run("add", "-A")
    run("commit", "-qm", "payload")
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    sha = verify.git("rev-parse", "HEAD").strip()
    paths = verify.git("ls-tree", "-r", "--name-only", sha, "web/public/data").split()
    assert len(paths) == 3
    bad = paths[0][len("web/public/"):]

    def fake_fetch(url):
        rel = url.split("vercel.app/", 1)[1]
        if rel == bad:
            return 200, SECRET
        return 200, verify.git("show", f"{sha}:web/public/{rel}", binary=True)

    monkeypatch.setattr(verify, "fetch", fake_fetch)
    lines = []
    assert verify.check_data(sha, verify.BASE, lines.append) is False
    assert any("MISMATCH" in ln and bad in ln for ln in lines)
    assert lines[-1].startswith("FAIL") and f"{len(paths) - 1} of {len(paths)}" in lines[-1]
    assert not any(SECRET.decode() in ln for ln in lines)


def test_a_private_path_that_is_served_fails_without_printing_it(monkeypatch):
    monkeypatch.setattr(verify, "fetch", lambda url: (200, SECRET) if url.endswith("opaque_id.key") else (404, b""))
    lines = []
    assert verify.check_private(verify.BASE, lines.append) is False
    assert "opaque_id.key (HTTP 200)" in lines[0]
    assert SECRET.decode() not in lines[0]
    monkeypatch.setattr(verify, "fetch", lambda url: (404, b""))
    assert verify.check_private(verify.BASE, lines.append) is True


def test_verify_production_takes_a_sha_or_live_but_not_both():
    script = str(ROOT / "scripts" / "verify_production.py")
    assert subprocess.run([PY, script], capture_output=True).returncode == 2
    assert subprocess.run([PY, script, "HEAD", "--live"], capture_output=True).returncode == 2


# --------------------------------------------------------------------------
# safety_scan.py
# --------------------------------------------------------------------------

def test_the_safety_scan_runs_on_the_committed_payload_and_reports_every_probe():
    lines = []
    assert scan.main(out=lines.append) == 0
    for probe in scan.PROBES:
        assert any(ln.startswith(f"=== {probe}: ") for ln in lines), probe
    assert any(ln.startswith("records: ") for ln in lines)
    assert "it does not decide" in lines[-1]


def _record(**over):
    rec = {"impact_id": "imp-2026-01-01-sau-electricity-attack", "country_a3": "SAU", "admin1": None,
           "publication_policy": "full", "cause_family": "kinetic", "summary": "", "effect": "",
           "sources": [{"url": "https://example.org/a"}], "ai_involvement": {"status": "NONE_REPORTED"}}
    rec.update(over)
    return rec


def test_each_probe_fires_on_a_record_built_to_trip_it():
    """A probe that never fires on today's payload must still be able to fire."""
    impacts = {"records": [
        _record(summary="Outage near Riyadh, the largest in years; repaired later",
                effect="CVE-2024-0001 on 10.0.0.1", ai_involvement={"status": "REPORTED"},
                sources=[{"url": "https://example.org/x", "title_en": "A headline"}]),
    ], "attempts": []}
    context = {"entries": [{"id": "ctx-1", "summary": "The strait remains open to tanker traffic",
                            "sources": [{"url": "https://example.org/tanker-route"}], "open_flag": True}]}
    found = scan.scan(impacts, context, {})
    for probe in scan.PROBES:
        assert found[probe], f"{probe} did not fire"
    abstracted = " ".join(w for _, _, w in found["abstracted"])
    for expected in ("not abstracted", "headline", "status wording", "keyed form"):
        assert expected in abstracted
