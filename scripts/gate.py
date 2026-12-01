"""The release gate: every check CI runs, in CI's order, from one command.

usage:
    .venv\\Scripts\\python.exe scripts\\gate.py            full gate (about 26 minutes)
    .venv\\Scripts\\python.exe scripts\\gate.py --quick    pytest, typecheck, vitest
    .venv\\Scripts\\python.exe scripts\\gate.py --only build

Prints one PASS/FAIL line per step with its duration and the tool's own summary line, writes each
step's full output to web/.gate-logs/<step>.log (gitignored), and exits 0 only if every step passed.

WHY THESE COMMANDS. The gate is only worth trusting if a green here means a green in CI, so each
step is the command `.github/workflows/ci.yml` runs (via the npm script it names), and
tests/test_run_checks.py fails if the two drift apart. The gate that preceded this one, kept in a
session scratchpad, ran pytest with `-o addopts=""`; that silently dropped `--strict-markers`, so
it was weaker than CI. pytest here takes the project's addopts unchanged.

Node is found in tools/node (it is deliberately not on PATH, see CLAUDE.md), so this runs from a
plain PowerShell window. Each tool is run as `node <its entry script>`, the same program an npm
script would run, without needing a shell to resolve npm's .cmd shims.
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
LOG_DIR = WEB / ".gate-logs"
NODE_DIR = ROOT / "tools" / "node"
# Playwright reuses a server already listening on its port (outside CI), which could be a preview
# of an older build. The gate uses its own port and refuses to start e2e if anything holds it.
E2E_PORT = int(os.environ.get("E2E_PORT", "4190"))

QUICK = ("pytest", "typecheck", "vitest")


def find_node():
    for candidate in (NODE_DIR / "node.exe", NODE_DIR / "node"):
        if candidate.exists():
            return str(candidate)
    return shutil.which("node")


def steps_for(node):
    """Each step: name, argv, working directory, and the step it needs to have passed first.

    The npm script each mirrors is named beside it; tests/test_run_checks.py checks that
    web/package.json still defines that script as this command, and that ci.yml still runs it.
    """
    js = WEB / "node_modules"
    return [
        # ci.yml python job: `python -m pytest`. -X utf8 gives Windows the UTF-8 default CI's Linux has.
        {"name": "pytest", "cwd": ROOT, "needs": None,
         "argv": [sys.executable, "-X", "utf8", "-m", "pytest"]},
        # npm run typecheck = "tsc --noEmit"
        {"name": "typecheck", "cwd": WEB, "needs": None,
         "argv": [node, str(js / "typescript" / "bin" / "tsc"), "--noEmit"]},
        # npm run test = "vitest run"
        {"name": "vitest", "cwd": WEB, "needs": None,
         "argv": [node, str(js / "vitest" / "vitest.mjs"), "run"]},
        # npm run build = "tsc -b && vite build", split so a failure names its half
        {"name": "build-tsc", "cwd": WEB, "needs": None,
         "argv": [node, str(js / "typescript" / "bin" / "tsc"), "-b"]},
        {"name": "build", "cwd": WEB, "needs": "build-tsc",
         "argv": [node, str(js / "vite" / "bin" / "vite.js"), "build"]},
        # npm run e2e = "vite build && playwright test"; the build is the step above
        {"name": "e2e", "cwd": WEB, "needs": "build", "port": E2E_PORT,
         "argv": [node, str(js / "@playwright" / "test" / "cli.js"), "test", "--reporter=line"]},
    ]


def select(steps, quick=False, only=None):
    if only:
        return [s for s in steps if s["name"] == only]
    if quick:
        return [s for s in steps if s["name"] in QUICK]
    return list(steps)


def port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def summary_line(text):
    """The tool's own last verdict line, so the PASS/FAIL line says how many ran."""
    keys = ("passed", "failed", "error", "Tests ", "built in", "found ")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in reversed(lines):
        if any(k in line for k in keys):
            return line[:120]
    return lines[-1][:120] if lines else ""


def env_for_steps():
    env = dict(os.environ)
    if NODE_DIR.exists():
        # Playwright starts its preview server with `npm run preview`, which needs npm on PATH.
        env["PATH"] = str(NODE_DIR) + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    # As in CI: a missing bundler fails the ~200 tests that bundle shipped TypeScript, never skips them.
    env["EDM_REQUIRE_BUNDLER"] = "1"
    env["E2E_PORT"] = str(E2E_PORT)
    return env


def run_steps(steps, log_dir=LOG_DIR, env=None, out=print):
    """Run every step, even after a failure (a later verdict is still worth having), except a
    step whose prerequisite did not pass. Returns the exit code: 0 only if all passed."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    started = time.monotonic()
    for step in steps:
        name = step["name"]
        need = step.get("needs")
        if need in results and results[need] != "PASS":
            results[name] = "SKIP"
            out(f"SKIP  {name:<10} needs {need}, which did not pass")
            continue
        if step.get("port") and port_in_use(step["port"]):
            results[name] = "FAIL"
            out(f"FAIL  {name:<10} port {step['port']} is already in use; a server there would be "
                f"reused and could serve an old build (set E2E_PORT or stop it)")
            continue
        if any(a is None for a in step["argv"]):
            results[name] = "FAIL"
            out(f"FAIL  {name:<10} Node not found (expected tools/node, or node on PATH)")
            continue
        t0 = time.monotonic()
        log_path = log_dir / f"{name}.log"
        with open(log_path, "w", encoding="utf-8", errors="replace") as log:
            proc = subprocess.run(step["argv"], cwd=step["cwd"], env=env, stdout=log,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        took = time.monotonic() - t0
        verdict = "PASS" if proc.returncode == 0 else "FAIL"
        results[name] = verdict
        tail = summary_line(log_path.read_text(encoding="utf-8", errors="replace"))
        code = "" if verdict == "PASS" else f" (exit {proc.returncode}, log {log_path})"
        out(f"{verdict}  {name:<10} {_fmt(took):>7}  {tail}{code}")
    failed = [n for n, v in results.items() if v != "PASS"]
    total = _fmt(time.monotonic() - started)
    out(f"GATE {'FAIL' if failed else 'PASS'} in {total}" + (f": {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def _fmt(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s" if m else f"{s}s"


def main(argv=None):
    steps = steps_for(find_node())
    parser = argparse.ArgumentParser(description="Run every check CI runs, in CI's order.")
    parser.add_argument("--quick", action="store_true", help="pytest, typecheck and vitest only")
    parser.add_argument("--only", choices=[s["name"] for s in steps], help="run one step")
    args = parser.parse_args(argv)
    if args.quick and args.only:
        parser.error("--quick and --only cannot be combined")
    return run_steps(select(steps, args.quick, args.only), env=env_for_steps())


if __name__ == "__main__":
    # The console here is cp1252; served text and tool output are not.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
