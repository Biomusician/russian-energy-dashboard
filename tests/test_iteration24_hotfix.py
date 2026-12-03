"""Iteration 24 post-release hotfix (branch fix/24h-data): the red team's RT24-P2, P3, P4 and P6.

- RT24-P2: events a country system holds reappeared as served fuel-supply impact records, because the
  reconcile compared a country class's own sector (oil and gas) with the impact record's (fuel
  supply). A class now matches where its loss reaches users too, and every import reconciles the
  whole served corpus, not only what it imports. Synthetic ids and dates throughout: no held country
  record is named or described in a committed file.
- RT24-P2, round 2: the real-corpus guard skipped wherever the queue was absent, the worktree the fix
  was made in included, and a third match stayed served. It now reads the main checkout's queues
  from a git worktree of it.
- RT24-P3 / P4: production served a development-copy build, and twelve impact items with
  first_published null. scripts/verify_production.py now fails on both, and so does the full suite
  on a production build of the payload; the daily refresh does not wait on that check (round 2).
- RT24-P6: Help's hand-typed recovery factor is pinned to methodology/scoring.json.
"""

import json
import math
import re
import sys
from pathlib import Path

import pytest

from tests import test_iteration22_impacts as T22

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
I = T22.I
verify = T22._script("verify_production")

FUEL = {"domain": "energy", "sector": "fuel_supply", "technology": "fuel_storage_or_distribution"}


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# RT24-P2: the reconcile's class matching
# --------------------------------------------------------------------------

@pytest.mark.repo_hygiene
def test_an_oil_or_gas_class_matches_the_fuel_supply_sector_its_loss_reaches():
    for asset_class in ("pipeline_gas", "pipeline_oil", "oil_terminal", "gas_processing",
                        "lng_terminal", "upstream_production"):
        assert I._class_matches(asset_class, FUEL), asset_class
        assert I._class_matches(asset_class, {**FUEL, "technology": "other_energy"}), asset_class
    # A refinery's loss reaches users as fuel supply with technology "refinery": matched by technology.
    assert I._class_matches("refinery", {**FUEL, "technology": "refinery"})
    # A combined heat-and-power plant's loss reaches users as district heat.
    assert I._class_matches("power_plant_thermal", {"domain": "energy", "sector": "district_energy",
                                                    "technology": "other_energy"})


@pytest.mark.repo_hygiene
def test_the_widening_stops_where_no_supply_link_exists():
    assert not I._class_matches("substation", FUEL)
    assert not I._class_matches("power_plant_hydro", {"domain": "energy", "sector": "district_energy",
                                                      "technology": "other_energy"})
    assert not I._class_matches("coal_mine", {"domain": "energy", "sector": "oil_gas", "technology": "refinery"})
    # A refinery against a station payment outage stays a class apart (test_iteration22_impacts).
    assert not I._class_matches("refinery", FUEL)
    assert not I._class_matches("pipeline_gas", {"domain": "civilian_service", "sector": "water", "technology": None})


def _held_gas_pipeline(prefix, date):
    """A synthetic held country record: a gas pipeline class, cause unknown."""
    return T22._country_row(f"{prefix}-{date}-synthetic-held-gas-pipeline", date=date,
                            asset_class="pipeline_gas", cause="unknown")


def test_a_fuel_supply_impact_record_two_days_after_a_held_gas_pipeline_is_refused(tmp_path):
    """The RT24-P2 shape: a held gas-pipeline record on day 0, a fuel-supply impact record (storage or
    distribution) on day 2. The old matching compared oil_gas with fuel_supply and let it through."""
    held = _held_gas_pipeline("us", "2026-02-12")
    paths = T22.make_queue(tmp_path, {"na": [T22.candidate(T22.USA)], "europe": [T22.candidate(T22.FRA)]},
                           country={"us": [held]})
    report = T22.run(paths)
    assert set(T22.curated_records(paths)) == {T22.FRA}
    assert "reconcile with us" in T22.reasons(report, T22.USA)
    assert report["reconcile"][0]["country_candidate_id"] == held["candidate_id"]


def test_the_same_pair_in_a_campaign_system_is_refused(tmp_path):
    # Arbitrary dates: a real held record's date, class and cause together would describe it.
    held = _held_gas_pipeline("ir", "2026-05-04")
    irn = T22.candidate(T22.IRN, impact_id="imp-2026-05-06-irn-fuel_supply-synthetic-supply-cuts",
                        date="2026-05-06", date_precision="day", **FUEL)
    paths = T22.make_queue(tmp_path, {"iran_power": [irn]}, country={"ir": [held]})
    report = T22.run(paths)
    assert T22.curated_records(paths) == {}
    assert "reconcile with ir" in T22.reasons(report, irn["impact_id"])


# --------------------------------------------------------------------------
# RT24-P2: the whole served corpus is reconciled, not only what an import brings
# --------------------------------------------------------------------------

def _served_from_elsewhere(paths, record_id):
    """Put a served record in the curated file that no lane of the queue filed (an earlier pass)."""
    rec = T22.rec(record_id)
    (paths["curated"] / "events.json").write_text(json.dumps({"schema_version": 1, "records": [rec]}),
                                                  encoding="utf-8")
    return rec


def test_a_served_record_no_lane_filed_is_withdrawn_when_it_matches_a_held_country_record(tmp_path):
    held = _held_gas_pipeline("us", "2026-02-12")
    paths = T22.make_queue(tmp_path, {"europe": [T22.candidate(T22.FRA)]}, country={"us": [held]})
    _served_from_elsewhere(paths, T22.USA)
    # The check reports it and writes nothing.
    assert I.served_stale(date=T22.DAY1, ctx=T22.ctx(), key=T22.KEY, **paths) == [T22.USA]
    assert set(T22.curated_records(paths)) == {T22.USA}
    report = T22.run(paths)
    assert report["withdrawn"] == [T22.USA]
    assert set(T22.curated_records(paths)) == {T22.FRA}
    entry = next(x for x in report["reconcile"] if x["candidate_id"] == T22.USA)
    assert entry["lane"] is None and entry["outcome"].startswith("refused")
    assert I.served_stale(date=T22.DAY1, ctx=T22.ctx(), key=T22.KEY, **paths) == []


def test_a_served_record_ruled_a_different_event_with_a_reason_is_kept_and_one_without_is_not(tmp_path):
    held = _held_gas_pipeline("us", "2026-02-12")
    for reason, kept in (("Different event: synthetic, the record's sources name another cause.", True), ("", False)):
        root = tmp_path / ("kept" if kept else "dropped")
        paths = T22.make_queue(root, {"europe": [T22.candidate(T22.FRA)]}, country={"us": [held]}, extra_files={
            "reconcile_distinct.json": {f"old_lane/{T22.USA}": [{"country_candidate_id": held["candidate_id"],
                                                                 "reason": reason}]}})
        _served_from_elsewhere(paths, T22.USA)
        report = T22.run(paths)
        assert (T22.USA in T22.curated_records(paths)) is kept, reason
        assert (report["withdrawn"] == []) is kept


@pytest.mark.repo_hygiene
def test_no_queue_means_nothing_to_reconcile(tmp_path):
    assert I.served_stale(queue=tmp_path / "absent") == []


@pytest.mark.repo_hygiene
def test_the_check_flag_fails_on_a_served_record_the_import_would_withdraw(monkeypatch, capsys):
    monkeypatch.setattr(I, "served_stale", lambda **kw: ["imp-2026-02-14-usa-fuel_supply-synthetic"])
    monkeypatch.setattr(sys, "argv", ["import_impacts.py", "--check"])
    with pytest.raises(SystemExit) as err:
        I.main()
    assert "1 served record(s) would be withdrawn" in str(err.value)
    monkeypatch.setattr(I, "served_stale", lambda **kw: [])
    I.main()
    assert "every served record still passes" in capsys.readouterr().out


def lead_candidates(root=ROOT):
    """The research queues this checkout reconciles against: its own data/candidates, or, in a git
    worktree without them, the main checkout's. None where there are none (CI, the refresh runner).

    The queues are local and gitignored, so a worktree starts without them, and the guard below
    skipped in the very worktree the RT24-P2 fix was made in: a third match stayed served, and the
    gate that was run never saw it (iteration 24 post-release, round 2). A worktree's `.git` is a
    file, "gitdir: <main>/.git/worktrees/<name>"."""
    own = Path(root) / "data" / "candidates"
    if (own / "impacts22").is_dir():
        return own
    git = Path(root) / ".git"
    if git.is_file():
        line = git.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir:"):
            gitdir = Path(line.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (Path(root) / gitdir).resolve()
            main = gitdir.parent.parent.parent / "data" / "candidates"
            if gitdir.parent.name == "worktrees" and (main / "impacts22").is_dir():
                return main
    return None


CANDIDATES = lead_candidates()


def test_a_worktree_reconciles_against_the_main_checkouts_queues(tmp_path):
    main, wt = tmp_path / "main", tmp_path / "main" / ".claude" / "worktrees" / "wt-1"
    (main / ".git" / "worktrees" / "wt-1").mkdir(parents=True)
    wt.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'wt-1'}\n", encoding="utf-8")
    assert lead_candidates(wt) is None                       # the main checkout has no queue either (CI)
    (main / "data" / "candidates" / "impacts22").mkdir(parents=True)
    assert lead_candidates(wt) == main / "data" / "candidates"
    (wt / "data" / "candidates" / "impacts22").mkdir(parents=True)
    assert lead_candidates(wt) == wt / "data" / "candidates"  # its own copy wins
    assert lead_candidates(main) == main / "data" / "candidates"
    assert lead_candidates(tmp_path / "elsewhere") is None


@pytest.mark.skipif(CANDIDATES is None, reason="the research queues are local and gitignored: not in CI")
def test_no_served_impact_record_matches_a_record_held_in_a_country_queue():
    """The real corpus against the real queues, where they exist (the lead's machine, and any worktree
    of its checkout). A failure names served records only: the import would withdraw them, or the
    lead rules a false match in reconcile_distinct.json."""
    key_file = CANDIDATES / "opaque_id.key"
    # The queues' own key: a worktree without one would otherwise mint a new key of its own.
    key = key_file.read_bytes().strip() if key_file.is_file() else None
    assert I.served_stale(queue=CANDIDATES / "impacts22", country_queues=CANDIDATES, key=key) == []


# --------------------------------------------------------------------------
# RT24-P4: first_published in a production build
# --------------------------------------------------------------------------

def _pending(payload_dir):
    out = {}
    for path, keys in verify.FIRST_PUBLISHED:
        doc = _json(Path(payload_dir) / path[len("data/"):])
        for key in keys:
            n = sum(1 for row in doc.get(key) or [] if row.get("first_published") is None)
            if n:
                out[f"{path}:{key}"] = n
    return out


@pytest.mark.repo_hygiene
def test_a_production_build_serves_no_impact_item_pending_its_first_release():
    """The stamp convention (scripts/stamp_first_published.py): the import writes null, a build on a
    branch serves it as "pending its first release", and the release lead stamps the release build's
    date in the release commit, which is built on main. So a null is allowed in a development build,
    and never in a production one: a daily refresh after a release finds every item dated.

    Marked repo_hygiene, so the daily refresh's gating step does not run it (round 2). The refresh
    always builds on main, in production mode, so with a stamp missed this test failed there and
    withheld every day's data until someone stamped it. A missed stamp mislabels What's New and the
    CSV; it is no reason to withhold a payload (refresh.yml). The full suite in CI and
    scripts/verify_production.py still fail on it, loudly, without stopping the data."""
    mode = (_json(PROCESSED / "build_changes.json").get("lineage") or {}).get("mode")
    pending = _pending(PROCESSED)
    assert not (pending and mode == "production"), \
        f"a production build serves impact items pending their first release: {pending}"


def _refresh_selection():
    """The -m expression refresh.yml's gating Test step runs, read from the workflow."""
    text = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
    found = re.findall(r'python -m pytest -m "([^"]+)"', text)
    assert len(found) == 1, f"refresh.yml's Test step no longer selects with one -m expression: {found}"
    return found[0]


@pytest.mark.repo_hygiene
def test_the_daily_refresh_never_waits_on_the_first_published_stamp():
    """The round-2 finding: refresh.yml gates its data commit on its pytest step, and a missed stamp
    in a production build is not a reason to withhold the payload. Evaluated as pytest evaluates the
    workflow's own -m expression against this test's marks."""
    from _pytest.mark.expression import Expression
    selection = Expression.compile(_refresh_selection())
    marks = {m.name for m in getattr(test_a_production_build_serves_no_impact_item_pending_its_first_release,
                                     "pytestmark", [])}
    assert not selection.evaluate(lambda name: name in marks), \
        "the daily refresh's gating step runs the first_published check, so a missed stamp freezes the data"


# --------------------------------------------------------------------------
# RT24-P3 / P4: verify_production's release check
# --------------------------------------------------------------------------

def _ledger(mode, branch):
    return {"lineage": {"mode": mode, "current_branch": branch}}


def _docs(records_pending=0, attempts_pending=0, entries_pending=0):
    rows = lambda n: [{"first_published": None}] * n + [{"first_published": "2026-11-20"}]  # noqa: E731
    return {"data/global/impacts.json": {"records": rows(records_pending), "attempts": rows(attempts_pending)},
            "data/global/regional_context.json": {"entries": rows(entries_pending)}}


@pytest.mark.repo_hygiene
def test_verify_production_fails_a_development_copy_and_pending_first_published():
    assert verify.release_problems(_ledger("production", "main"), _docs()) == []
    dev = verify.release_problems(_ledger("development", "iteration-24"), _docs())
    assert len(dev) == 1 and "'development'" in dev[0] and "iteration-24" in dev[0]
    for mode in ("backward", "invalid", None):
        assert verify.release_problems(_ledger(mode, "main"), _docs()), mode
    pending = verify.release_problems(_ledger("production", "main"), _docs(11, 1, 0))
    assert len(pending) == 2
    assert any("11 served records" in p for p in pending) and any("1 served attempts" in p for p in pending)
    assert verify.release_problems(_ledger("production", "main"), _docs(0, 0, 2))


@pytest.mark.repo_hygiene
def test_verify_production_runs_the_release_check_on_the_served_files(monkeypatch):
    served = {"data/build_changes.json": _ledger("development", "iteration-24"), **_docs(11, 1)}
    monkeypatch.setattr(verify, "fetch", lambda url: (200, json.dumps(served[url.split("vercel.app/", 1)[1]]).encode("utf-8")))
    lines = []
    assert verify.check_release(verify.BASE, lines.append) is False
    assert lines[-1].startswith("FAIL  release") and len([x for x in lines if "NOT-RELEASE" in x]) == 3
    assert not any("imp-" in x for x in lines), "the check prints counts, never an id"
    served.update({"data/build_changes.json": _ledger("production", "main"), **_docs()})
    lines = []
    assert verify.check_release(verify.BASE, lines.append) is True and lines[-1].startswith("PASS  release")
    monkeypatch.setattr(verify, "fetch", lambda url: (404, b""))
    assert verify.check_release(verify.BASE, lines.append) is False
    src = (ROOT / "scripts" / "verify_production.py").read_text(encoding="utf-8")
    assert "check_release(args.base, out)" in src.split("def main(")[1]


# --------------------------------------------------------------------------
# RT24-P6: Help's recovery factor
# --------------------------------------------------------------------------

@pytest.mark.repo_hygiene
def test_help_quotes_the_horizon_to_half_life_factor_scoring_json_uses():
    recovery = _json(ROOT / "methodology" / "scoring.json")["recovery"]
    content = (ROOT / "web" / "src" / "global" / "help" / "content.ts").read_text(encoding="utf-8")
    quoted = re.findall(r"half-life = horizon ÷ ([0-9.]+)", content)
    assert quoted == [str(recovery["horizon_to_halflife_factor"])]
    # And the factor is the one that leaves "only the small residual" at the horizon.
    assert math.isclose(recovery["horizon_to_halflife_factor"], math.log2(1 / recovery["reconstitution_residual"]),
                        abs_tol=5e-5)


# --------------------------------------------------------------------------
# The 3 December 2026 refresh: the determinism test's rebuild refetched what the build could not
# --------------------------------------------------------------------------

def test_a_cache_only_fetch_reads_a_stale_cache_and_never_the_network(tmp_path, monkeypatch):
    from pipeline import util

    def no_network(*a, **k):
        raise AssertionError("a cache-only build reached the network")

    monkeypatch.setattr(util, "RAW", tmp_path)
    monkeypatch.setattr(util.urllib.request, "urlopen", no_network)
    stale = tmp_path / "osm_layer.json"
    stale.write_bytes(b'{"from": "the build under test"}')
    import os
    old = os.path.getmtime(stale) - 1000 * 3600
    os.utime(stale, (old, old))

    monkeypatch.setenv("EDM_FETCH_CACHE_ONLY", "1")
    assert util.fetch("https://example.invalid/x", "osm_layer.json", max_age_hours=24) == \
        b'{"from": "the build under test"}'
    with pytest.raises(RuntimeError, match="cache-only"):
        util.fetch("https://example.invalid/y", "never_cached.json")


def test_the_determinism_rebuilds_fetch_nothing():
    src = (ROOT / "tests" / "test_pipeline.py").read_text(encoding="utf-8")
    body = src.split("def test_processed_output_is_deterministic", 1)[1].split("\ndef ", 1)[0]
    assert 'EDM_FETCH_CACHE_ONLY="1"' in body
    assert "env=cache_only)" in body and "env=cache_only if i == 2 else None)" in body
