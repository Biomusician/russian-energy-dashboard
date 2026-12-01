"""Iteration 24: data fidelity. Tests for behaviour added this iteration, grouped by area."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LC = _load("check_source_links")


# --------------------------------------------------------------------------
# Theatre link health (its citations had never been checked)
# --------------------------------------------------------------------------

def test_the_theatre_check_covers_every_published_theatre_citation():
    incidents = json.loads((ROOT / "data" / "processed" / "incidents.json").read_text(encoding="utf-8"))
    cited = {s["url"] for i in incidents for s in (i.get("sources") or []) if s.get("url")}
    assert set(LC.theatre_urls()) == cited and cited


def test_the_theatre_public_file_carries_states_only_in_the_impact_vocabulary():
    urls = ["https://a.example/1", "https://b.example/2", "https://c.example/3", "https://d.example/4"]
    results = {
        urls[0]: {"state": "reachable", "title": "SECRET TITLE", "hash": "abc", "final_url": "https://x"},
        urls[1]: {"state": "blocked"},
        urls[2]: {"state": "deleted"},
        "https://not-cited.example/": {"state": "dead"},
    }
    public = LC.theatre_public(results, urls)
    assert set(public) == {"checked", "note", "counts", "link_states"}
    assert public["link_states"] == {urls[0]: "reachable", urls[1]: "blocked", urls[2]: "deleted"}
    assert "https://not-cited.example/" not in public["link_states"]   # only published citations
    assert urls[3] not in public["link_states"]                        # never visited is absent, not a state
    text = json.dumps(public)
    assert "SECRET TITLE" not in text and "final_url" not in text and "abc" not in text
    assert set(public["link_states"].values()) <= set(LC.impact_states())
    assert "not that the page is gone" in public["note"]   # blocked is not dead
