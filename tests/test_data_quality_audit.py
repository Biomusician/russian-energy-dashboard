"""scripts/data_quality_audit.py: a deterministic work queue that reads only published data.

repo_hygiene: it audits the repository's corpora for the lead; the daily refresh never waits on it.
"""

import builtins
import importlib.util
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.repo_hygiene

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("data_quality_audit", ROOT / "scripts" / "data_quality_audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_the_same_data_gives_the_same_report():
    a = json.dumps(audit.build(), sort_keys=True, ensure_ascii=False)
    b = json.dumps(audit.build(), sort_keys=True, ensure_ascii=False)
    assert a == b


def test_the_reference_date_is_the_payloads_not_the_clock():
    report = audit.build()
    snap = json.loads((ROOT / "web" / "public" / "data" / "snapshot.json").read_text(encoding="utf-8"))
    assert report["as_of"] == snap["as_of"]
    assert audit.build(ref="2030-01-01")["as_of"] == "2030-01-01"


def test_it_never_opens_the_candidate_queue(monkeypatch):
    opened = []
    real_open = builtins.open

    def spy(path, *a, **kw):
        opened.append(str(path))
        return real_open(path, *a, **kw)

    monkeypatch.setattr(builtins, "open", spy)
    audit.build()
    assert opened, "the spy saw nothing; the test would pass vacuously"
    assert not [p for p in opened if "candidates" in p.replace("\\", "/").split("/")]


def _published_ids():
    ids = {i["incident_id"] for i in json.loads((ROOT / "data" / "processed" / "incidents.json").read_text(encoding="utf-8"))}
    for p in (ROOT / "data" / "curated" / "systems").glob("*/events.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        ids |= {e["event_id"] for e in (d["events"] if isinstance(d, dict) else d)}
    ids |= {r["impact_id"] for r in json.loads((ROOT / "data" / "curated" / "global_impacts" / "events.json").read_text(encoding="utf-8"))["records"]}
    return ids


def test_every_id_in_the_report_is_a_published_id():
    """No candidate id, held record or queue reference can reach the report."""
    published = _published_ids()
    found = []

    def walk(o, key=""):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                if key in ("ids", "records_only_discovery_aids") or key.startswith("records_with_figure_in_prose"):
                    found.append(v)
                else:
                    walk(v, key)

    walk(audit.build())
    assert found, "no id lists found; the test would pass vacuously"
    assert set(found) <= published, sorted(set(found) - published)[:5]


def test_there_is_no_score_total_or_ranking():
    text = json.dumps(audit.build()).lower()
    for word in ("score", "rank", "grade", "quality_index", "overall"):
        assert f'"{word}' not in text, word
    assert "no score" in audit.build()["note"].lower()


def test_absent_metadata_is_not_recorded_rather_than_zero():
    """The theatre's citations carry no date or role: that must read as not recorded, never as 0 undated."""
    theatre = audit.build()["theatre"]
    assert "citations_without_date" not in theatre
    assert theatre["per_citation_metadata"].startswith("not recorded")


def test_a_figure_in_prose_without_a_structured_figure_is_flagged():
    assert audit.FIGURE_IN_PROSE.search("about 120,000 customers lost power")
    assert audit.FIGURE_IN_PROSE.search("1,200 MW offline")
    assert not audit.FIGURE_IN_PROSE.search("a storm in 2024 caused outages")
    assert re.fullmatch(r"https?://[^/]+/?", "https://apnews.com/")
