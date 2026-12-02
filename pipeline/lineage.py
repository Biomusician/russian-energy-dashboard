"""Where the change ledger's "previous build" comes from (addendum §2, §3, §19).

THE PROBLEM WITH THE OBVIOUS ANSWER. `web/public/data/` still holds the last build's payload
until the mirror overwrites it, so reading it there is easy — and wrong. That directory is a
mutable worktree artefact. It can hold a frozen `--as-of` comparison run, a local experiment, a
half-finished build that was interrupted, files left over from another branch, or something
copied in by hand. A ledger built on it would answer "what changed since whatever happened to be
in this folder", and would say so with the same confidence as a real answer.

The question the ledger must actually answer is:

    WHAT CHANGED SINCE THE PREVIOUS COMMITTED PRODUCTION BUILD?

So the baseline is read out of git — an immutable, named commit — and never off disk. If that
cannot be done, the ledger says its lineage is invalid rather than quietly substituting the
worktree.

WHICH COMMIT. In order: an explicit `PRODUCTION_REF`, then `origin/main`, then `main`. On the
daily refresh runner, `origin/main` is HEAD before the bot commits — precisely the previous
committed production state, which is what §3 asks us to use deliberately.

VALID vs DEVELOPMENT. A baseline that is a genuine ancestor of HEAD proves lineage. Building on
the production branch makes it the production story; building on a feature branch makes it a
development comparison — a real answer to "what would change if this branch shipped", but not
the daily one. The distinction is published so a branch/testing mistake is visible rather than
inferred, and the UI badges it.
"""

import json
import os
import subprocess
from pathlib import Path

PRODUCTION_BRANCH = "main"
PAYLOAD_DIR = "web/public/data"
# Shared with production_history: what Vercel deployed, and who the daily refresh commits as.
DEPLOYMENT_LEDGER = "data/curated/production_deployments.json"
BOT_AUTHOR = "dataset-refresh[bot]"

# Baseline payloads read from the commit, not from disk.
BASELINE_FILES = ("snapshot.json", "incidents.json", "assets.json")


def _git(root, *args, binary=False):
    """Run git, returning None on any failure. Absent git is a degraded mode, not a crash."""
    try:
        r = subprocess.run(["git", *args], cwd=str(root), capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout if binary else r.stdout.decode("utf-8", "replace").strip()


def _resolve_baseline_ref(root):
    """The commit whose committed payload is the production baseline."""
    explicit = os.environ.get("PRODUCTION_REF")
    candidates = [explicit] if explicit else []
    candidates += [f"origin/{PRODUCTION_BRANCH}", PRODUCTION_BRANCH]
    for ref in candidates:
        if not ref:
            continue
        sha = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if sha:
            return ref, sha
    return None, None


def _show_json(root, sha, relpath):
    raw = _git(root, "show", f"{sha}:{relpath}", binary=True)
    if raw is None:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return None


def resolve(root, current_as_of, baseline_sha=None):
    """Find the baseline build. Returns (payloads, lineage) — payloads is None when invalid.

    `lineage` is always returned, and always says why: a ledger that cannot prove what it is
    comparing against must be able to display that fact rather than a plausible delta.

    `baseline_sha` names the commit to compare against instead of the production ref's tip. The
    change ledger passes `previous_dated_build`'s answer, so every build of one day compares with
    the same predecessor (see that function). It must be reachable from the production ref; the
    ancestry check below still applies to it.
    """
    lineage = {
        "source": "git",
        "production_branch": PRODUCTION_BRANCH,
        "baseline_ref": None,
        "previous_commit": None,
        "previous_commit_subject": None,
        "previous_commit_date": None,
        "current_branch": None,
        "current_commit": None,
        "worktree_dirty": None,
        "on_production_branch": False,
        "previous_is_ancestor": False,
        "valid": False,
        "mode": "invalid",
        "reason": None,
        "worktree_payload_differs_from_baseline": None,
    }

    if _git(root, "rev-parse", "--git-dir") is None:
        lineage.update(source="none", reason="not a git repository, or git is unavailable")
        return None, lineage

    lineage["current_branch"] = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    lineage["current_commit"] = _git(root, "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain")
    lineage["worktree_dirty"] = bool(status)

    ref, sha = _resolve_baseline_ref(root)
    if not sha:
        lineage["reason"] = (
            f"no production baseline: neither PRODUCTION_REF, origin/{PRODUCTION_BRANCH} "
            f"nor {PRODUCTION_BRANCH} resolves to a commit")
        return None, lineage
    if baseline_sha:
        sha = baseline_sha

    lineage["baseline_ref"] = ref
    lineage["previous_commit"] = sha
    lineage["previous_commit_subject"] = _git(root, "log", "-1", "--format=%s", sha)
    lineage["previous_commit_date"] = _git(root, "log", "-1", "--format=%cI", sha)
    lineage["on_production_branch"] = lineage["current_branch"] == PRODUCTION_BRANCH

    # Ancestry is what proves the two builds are on one lineage. A baseline on a diverged branch
    # is not a predecessor of this build and must not be presented as one.
    is_ancestor = _git(root, "merge-base", "--is-ancestor", sha, "HEAD") is not None
    lineage["previous_is_ancestor"] = is_ancestor
    if not is_ancestor:
        lineage["reason"] = (
            f"baseline {sha[:8]} is not an ancestor of HEAD; these builds are on diverged "
            "histories and one is not the predecessor of the other")
        return None, lineage

    payloads = {}
    for name in BASELINE_FILES:
        doc = _show_json(root, sha, f"{PAYLOAD_DIR}/{name}")
        if doc is None:
            lineage["reason"] = f"commit {sha[:8]} carries no readable {PAYLOAD_DIR}/{name}"
            return None, lineage
        payloads[name] = doc

    prev_as_of = (payloads["snapshot.json"] or {}).get("as_of")
    if prev_as_of and current_as_of and prev_as_of > current_as_of:
        # A production "since last build" story never runs backwards. This happens when a
        # current build is deliberately evaluated at an earlier date, which belongs in testing.
        lineage["reason"] = (
            f"baseline is evaluated at {prev_as_of}, later than this build's {current_as_of}; "
            "a production comparison never runs backwards")
        lineage["mode"] = "backward"
        return payloads, lineage

    lineage["valid"] = True
    lineage["mode"] = "production" if lineage["on_production_branch"] else "development"
    if lineage["mode"] == "development":
        lineage["reason"] = (
            f"building on branch '{lineage['current_branch']}', not {PRODUCTION_BRANCH}: this "
            "compares against the last production build, which answers what would change if "
            "this branch shipped — not the daily production story")
    return payloads, lineage


def served_builds(root, tip):
    """Commits whose payload readers were actually served, as far as git and the deployment ledger
    can tell, or None when there is no ledger to say so.

    WHY. A push of several commits deploys only its tip. After a release of many commits is pushed,
    every one of them is an ancestor of `origin/main`, and a walk back to "the last build dated
    before today" lands on an intermediate commit nobody was ever served (production red team,
    iteration 23: the baseline became a development merge from the release's own branch).

    Served means: the ledger records a deploy of it (a failed one does not count); it is a
    daily-refresh commit (each pushes alone, and every push to main deploys); it is the parent of a
    refresh commit (the refresh builds on the tip that was live); or it is the production ref's tip
    (live now). A release tip later replaced the same day, before any refresh, is missed: the walk
    then falls back to an older served build, which lists more changes against an older date that
    the panel states. Too much against a stated date is honest; a build nobody saw is not.
    """
    ledger_path = Path(root) / DEPLOYMENT_LEDGER
    try:
        with open(ledger_path, encoding="utf-8") as fh:
            ledger = json.load(fh)
    except (OSError, ValueError):
        return None
    served = {tip}
    for d in ledger.get("deployments") or []:
        if d.get("sha") and d.get("state") in (None, "success"):
            served.add(d["sha"])
    # --fixed-strings: "[bot]" is otherwise a regex character class (see production_history).
    out = _git(root, "log", "--fixed-strings", f"--author={BOT_AUTHOR}", "--format=%H %P", tip)
    for line in (out or "").splitlines():
        parts = line.split()
        served.update(parts[:2])  # the refresh commit and its first parent
    return served


def previous_dated_build(root, current_as_of, max_commits=60):
    """The last committed production build evaluated BEFORE `current_as_of`: (sha, lineage).

    WHY NOT SIMPLY THE PREVIOUS COMMIT, as `resolve` does for the theatre's ledger. A second build
    on the same day — a rerun, or a human commit followed by the bot — would compare against the
    morning's build, report "nothing changed", and overwrite the useful "since yesterday" story
    with an empty one. It would also make every same-day rerun look substantive to the refresh's
    change detector, because the comparison itself moved. The last build dated before today is
    the same answer however many times today is rebuilt.

    `sha` is None when no such build can be proven; `lineage["reason"]` then says why.
    """
    lineage = {"source": "git", "production_branch": PRODUCTION_BRANCH, "baseline_ref": None,
               "previous_commit": None, "previous_as_of": None, "on_production_branch": False,
               "valid": False, "mode": "invalid", "reason": None}
    if _git(root, "rev-parse", "--git-dir") is None:
        lineage.update(source="none", reason="not a git repository, or git is unavailable")
        return None, lineage
    lineage["on_production_branch"] = _git(root, "rev-parse", "--abbrev-ref", "HEAD") == PRODUCTION_BRANCH
    ref, sha = _resolve_baseline_ref(root)
    if not sha:
        lineage["reason"] = f"no production baseline: origin/{PRODUCTION_BRANCH} and {PRODUCTION_BRANCH} do not resolve"
        return None, lineage
    lineage["baseline_ref"] = ref
    if _git(root, "merge-base", "--is-ancestor", sha, "HEAD") is None:
        lineage["reason"] = (f"baseline {sha[:8]} is not an ancestor of HEAD; these builds are on "
                             "diverged histories")
        return None, lineage
    served = served_builds(root, sha)
    if served is None:
        # No ledger: nothing can say what was served, so every committed build counts (labelled).
        lineage["served_basis"] = "unverified: no deployment ledger, every committed build counted"
        log = _git(root, "log", f"-n{max_commits}", "--format=%H", sha, "--", f"{PAYLOAD_DIR}/snapshot.json")
        candidates = (log or "").split()
    else:
        lineage["served_basis"] = "served builds only: deployment ledger, daily refreshes and the live tip"
        # Every commit, not only those touching the payload: a served tip often changed docs only,
        # and serves the payload committed before it.
        log = _git(root, "log", "--format=%H", sha)
        candidates = [c for c in (log or "").split() if c in served][:max_commits]
    for candidate in candidates:
        snap = _show_json(root, candidate, f"{PAYLOAD_DIR}/snapshot.json") or {}
        as_of = snap.get("as_of")
        # ISO calendar days compare correctly as text; both sides are full dates here.
        if as_of and current_as_of and as_of < current_as_of:
            lineage.update(previous_commit=candidate, previous_as_of=as_of, valid=True,
                           mode="production" if lineage["on_production_branch"] else "development")
            return candidate, lineage
    lineage["reason"] = (f"no committed build dated before {current_as_of} in the last "
                         f"{max_commits} payload commits")
    return None, lineage


def served_builds_before(root, sha, max_commits=60):
    """Builds readers were served that are ancestors of `sha` (itself excluded), newest first.

    What's New uses it to tell a record that was shown before, held and published again from one
    published for the first time (iteration 24 red team, AN-02). With no deployment ledger nothing
    can say what was served, so the answer is empty: no "shown before" claim without evidence."""
    _ref, tip = _resolve_baseline_ref(root)
    if not tip:
        return []
    served = served_builds(root, tip)
    if not served:
        return []
    log = _git(root, "log", "--format=%H", sha)
    return [c for c in (log or "").split()[1:] if c in served][:max_commits]


def show_json(root, sha, relpath):
    """One committed JSON file at `sha`, or None when it is absent or unreadable."""
    return _show_json(root, sha, relpath)


def worktree_differs(root, baseline_snapshot):
    """Whether the on-disk payload is a build nobody committed: it disagrees with the committed
    baseline AND with the payload committed at HEAD.

    Reported, never acted on. It is the signal that someone has a frozen or experimental build
    sitting in the worktree — exactly the artefact that must not become a baseline.

    WHY HEAD AS WELL. With the dated baseline the ledger's predecessor can be older than HEAD: a
    second build on one day compares with yesterday's build while the disk still holds this
    morning's committed one. That is not an experiment, and flagging it would print "the payload
    in this working tree differs" on a clean refresh runner — and make the rerun's ledger differ
    from the morning's, which is the empty-commit problem the dated baseline exists to remove.
    """
    path = root / PAYLOAD_DIR / "snapshot.json"
    if not path.is_file() or not baseline_snapshot:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            disk = json.load(fh)
    except (OSError, ValueError):
        return None
    stamp = lambda s: (s.get("as_of"), s.get("build_time"))  # noqa: E731
    if stamp(disk) == stamp(baseline_snapshot):
        return False
    head = _show_json(root, "HEAD", f"{PAYLOAD_DIR}/snapshot.json")
    return not (head and stamp(disk) == stamp(head))
