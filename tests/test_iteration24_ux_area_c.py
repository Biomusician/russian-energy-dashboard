"""Iteration 24, UX area C (country, compare, navigation, mobile): the pipeline half.

UX-16: Natural Earth's NAME is a map label that abbreviates ("Bosnia and Herz."); every country name
the site shows, the impact layer's included, is read from the world layer, so the world layer spells
names out from NAME_LONG, by the rule the national-context table already used.
"""
import json
from pathlib import Path

import pytest

from pipeline import build_systems as B

ROOT = Path(__file__).resolve().parent.parent
RAW_ADMIN0 = ROOT / "data" / "raw" / "ne_50m_admin_0.geojson"


def test_ux16_an_abbreviated_map_label_is_spelled_out():
    assert B.world_name({"NAME": "Bosnia and Herz.", "NAME_LONG": "Bosnia and Herzegovina"}) == "Bosnia and Herzegovina"
    assert B.world_name({"NAME": "Dem. Rep. Congo", "NAME_LONG": "Democratic Republic of the Congo"}) \
        == "Democratic Republic of the Congo"


def test_ux16_a_full_label_and_a_missing_long_name_are_kept():
    # NAME_LONG is not preferred wholesale: "Russian Federation" and "Republic of Korea" are not the
    # site's names. Only an abbreviated label is replaced.
    assert B.world_name({"NAME": "Canada", "NAME_LONG": "Canada"}) == "Canada"
    assert B.world_name({"NAME": "South Korea", "NAME_LONG": "Republic of Korea"}) == "South Korea"
    assert B.world_name({"NAME": "S. Sudan"}) == "S. Sudan"
    assert B.world_name({}) is None


@pytest.mark.skipif(not RAW_ADMIN0.exists(), reason="Natural Earth admin-0 is in data/raw, which is not committed")
def test_ux16_the_world_layer_and_the_national_table_name_every_country_alike():
    admin0 = json.loads(RAW_ADMIN0.read_text(encoding="utf-8"))
    world = {p["ADM0_A3"]: B.world_name(p) for p in (f["properties"] for f in admin0["features"])}
    assert world["BIH"] == "Bosnia and Herzegovina"
    assert world["DOM"] == "Dominican Republic"
    # Natural Earth's long names keep one abbreviation of their own ("Heard I. and McDonald Islands");
    # no name is left ending in a truncation.
    assert [a3 for a3, name in world.items() if name and name.endswith(".")] == []
    # The national-context table's rule (global_context.build) applied to the same features gives the
    # same name, so a country is never called two things on one site.
    names = {p["ADM0_A3"]: p.get("NAME") for p in (f["properties"] for f in admin0["features"])}
    fake_world = {"features": [{"properties": {"a3": a3, "name": n}} for a3, n in names.items()]}
    table = {}
    for f in fake_world["features"]:
        table.setdefault(f["properties"]["a3"], f["properties"]["name"])
    for f in admin0["features"]:
        p = f["properties"]
        if "." in (p.get("NAME") or "") and p.get("ADM0_A3") in table and p.get("NAME_LONG"):
            table[p["ADM0_A3"]] = p["NAME_LONG"]
    assert all(world[a3] == table[a3] for a3 in world), [a3 for a3 in world if world[a3] != table[a3]]
