"""Check that production serves exactly what a commit contains (read-only).

usage:
    .venv\\Scripts\\python.exe scripts\\verify_production.py <sha>
    .venv\\Scripts\\python.exe scripts\\verify_production.py --live     the SHA GitHub says is deployed

Four checks, each with GET requests only, one at a time, no retries:
  1. every file under web/public/data at <sha> is served byte-for-byte (compared by SHA-256);
  2. index.html and every file in web/dist/assets are served byte-for-byte. web/dist must be built
     from a tree whose web/ matches <sha> (the gate's build step does this); if the working tree's
     web/ differs from <sha>, this check is reported as not run rather than guessed;
  3. paths that must never be public return 404: the candidate queue, its key, data/raw, .git;
  4. the served build is a RELEASE build: build_changes.json's lineage mode is "production" (built
     on main, not a development copy that tells readers so; RT24-P3), and no impact record, attempt
     or context entry it serves has first_published null ("pending its first release" on something
     already served; RT24-P4). Counts only, never an id.

Never prints a file's contents, only paths, sizes, counts and verdicts. Exit 0 only if all four pass.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://russian-energy-dashboard.vercel.app"
DIST = ROOT / "web" / "dist"
MUST_404 = ("data/candidates/", "data/candidates/opaque_id.key", "data/raw/", ".git/HEAD", ".git/config")
HEADERS = {"User-Agent": "release-verification", "Cache-Control": "no-cache"}


def git(*args, binary=False):
    proc = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True)
    return proc.stdout if binary else proc.stdout.decode("utf-8")


def fetch(url):
    """(status, bytes). A 4xx/5xx is a status, not an exception; a network failure raises."""
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def digest(b):
    return hashlib.sha256(b).hexdigest()


def live_sha():
    """The SHA of the newest successful Production deployment, from GitHub's public API."""
    remote = git("remote", "get-url", "origin").strip()
    m = re.search(r"github\.com[:/](.+?)(\.git)?$", remote)
    if not m:
        sys.exit("cannot read a GitHub repository from the origin remote")
    api = f"https://api.github.com/repos/{m.group(1)}"
    _, body = fetch(f"{api}/deployments?environment=Production&per_page=5")
    for d in json.loads(body or b"[]"):
        _, sb = fetch(d["statuses_url"])
        states = [s["state"] for s in json.loads(sb or b"[]")]
        if states and states[0] == "success":
            return d["sha"]
    sys.exit("no successful Production deployment found")


def check_data(sha, base, out):
    paths = git("ls-tree", "-r", "--name-only", sha, "web/public/data").split()
    bad = 0
    for p in paths:
        want = git("show", f"{sha}:{p}", binary=True)
        try:
            status, got = fetch(f"{base}/{p[len('web/public/'):]}")
        except OSError as e:
            bad += 1
            out(f"  FETCH-FAIL {p}: {type(e).__name__}")
            continue
        if status != 200 or digest(got) != digest(want):
            bad += 1
            out(f"  MISMATCH {p}: HTTP {status}, served {len(got)} B, committed {len(want)} B")
    out(f"{'PASS' if bad == 0 and paths else 'FAIL'}  data     {len(paths) - bad} of {len(paths)} files identical to {sha[:7]}")
    return bad == 0 and bool(paths)


def check_assets(sha, base, out):
    # Every web/ file except the data (checked above) must match <sha>, or the local build is not
    # a build of what production should serve.
    changed = git("diff", "--name-only", sha, "--", "web", ":(exclude)web/public/data").split()
    if changed:
        out(f"SKIP  assets   not compared: the working tree's web/ differs from {sha[:7]} in {len(changed)} file(s)")
        return None
    if not (DIST / "index.html").exists():
        out("SKIP  assets   not compared: web/dist has no build (run scripts/gate.py --only build)")
        return None
    files = [("", DIST / "index.html")] + [(f"assets/{f.name}", f) for f in sorted((DIST / "assets").iterdir())]
    bad = 0
    for rel, local in files:
        try:
            status, got = fetch(f"{base}/{rel}")
        except OSError as e:
            bad += 1
            out(f"  FETCH-FAIL /{rel}: {type(e).__name__}")
            continue
        if status != 200 or digest(got) != digest(local.read_bytes()):
            bad += 1
            out(f"  MISMATCH /{rel or 'index.html'}: HTTP {status}")
    out(f"{'PASS' if bad == 0 else 'FAIL'}  assets   {len(files) - bad} of {len(files)} (index.html and assets) identical to the local build")
    return bad == 0


def check_private(base, out):
    served = []
    for p in MUST_404:
        try:
            status, _ = fetch(f"{base}/{p}")
        except OSError as e:
            served.append(f"{p} ({type(e).__name__})")
            continue
        if status != 404:
            served.append(f"{p} (HTTP {status})")
    if served:
        out(f"FAIL  private  expected 404: {', '.join(served)}")
    else:
        out(f"PASS  private  {len(MUST_404)} of {len(MUST_404)} private paths return 404")
    return not served


# (served path, the lists in it that carry first_published)
FIRST_PUBLISHED = (("data/global/impacts.json", ("records", "attempts")),
                   ("data/global/regional_context.json", ("entries",)))


def release_problems(build_changes, impact_docs):
    """Why the served payload is not a release build: [problem, ...]. `impact_docs` is
    {served path: parsed file}. Counts only."""
    problems = []
    lineage = (build_changes or {}).get("lineage") or {}
    mode = lineage.get("mode")
    if mode != "production":
        problems.append(f"build_changes.json lineage mode is {mode!r}, not 'production' "
                        f"(built on {lineage.get('current_branch')!r}): readers are told this is a development copy")
    for path, keys in FIRST_PUBLISHED:
        doc = impact_docs.get(path)
        if doc is None:
            continue
        for key in keys:
            pending = sum(1 for row in doc.get(key) or [] if isinstance(row, dict) and row.get("first_published") is None)
            if pending:
                problems.append(f"{path}: {pending} served {key} with first_published null "
                                "(run scripts/stamp_first_published.py --date <release build date>, then rebuild)")
    return problems


def check_release(base, out):
    docs = {}
    for path in ("data/build_changes.json", *(p for p, _ in FIRST_PUBLISHED)):
        try:
            status, body = fetch(f"{base}/{path}")
        except OSError as e:
            out(f"FAIL  release  {path} not fetched: {type(e).__name__}")
            return False
        if status != 200:
            # A missing impact file is no first_published problem; a missing ledger is no release.
            if path == "data/build_changes.json":
                out(f"FAIL  release  {path}: HTTP {status}")
                return False
            continue
        try:
            docs[path] = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            out(f"FAIL  release  {path} is not JSON")
            return False
    problems = release_problems(docs.pop("data/build_changes.json"), docs)
    for p in problems:
        out(f"  NOT-RELEASE {p}")
    out(f"{'PASS' if not problems else 'FAIL'}  release  "
        + ("built on the production branch; every served impact item carries first_published" if not problems
           else f"{len(problems)} problem(s)"))
    return not problems


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description="Check production serves exactly what a commit contains.")
    parser.add_argument("sha", nargs="?", help="commit to compare with")
    parser.add_argument("--live", action="store_true", help="use the SHA GitHub reports as deployed")
    parser.add_argument("--base", default=BASE, help="site to check")
    args = parser.parse_args(argv)
    if bool(args.sha) == args.live:
        parser.error("give a SHA or --live, not both and not neither")
    sha = git("rev-parse", live_sha() if args.live else args.sha).strip()
    out(f"production {args.base} against {sha}")
    results = [check_data(sha, args.base, out), check_assets(sha, args.base, out), check_private(args.base, out),
               check_release(args.base, out)]
    ok = all(r is not False for r in results)
    out(f"VERIFY {'PASS' if ok else 'FAIL'}" + (" (assets not compared)" if results[1] is None else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    # The console here is cp1252; served text and tool output are not.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
