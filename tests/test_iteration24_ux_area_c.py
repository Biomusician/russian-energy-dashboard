"""Iteration 24, UX area C (country, compare, navigation, mobile): the pipeline half.

UX-16: Natural Earth's NAME is a map label that abbreviates ("Bosnia and Herz."); every country name
the site shows, the impact layer's and the national-context table's included, is read from the world
layer, so the world layer spells names out from NAME_LONG. The rule lives in one place
(`build_systems.world_name`); the national table used to keep its own copy.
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
def test_ux16_no_world_name_is_left_abbreviated():
    admin0 = json.loads(RAW_ADMIN0.read_text(encoding="utf-8"))
    world = {p["ADM0_A3"]: B.world_name(p) for p in (f["properties"] for f in admin0["features"])}
    assert world["BIH"] == "Bosnia and Herzegovina"
    assert world["DOM"] == "Dominican Republic"
    # Natural Earth's long names keep one abbreviation of their own ("Heard I. and McDonald Islands");
    # no name is left ending in a truncation.
    assert [a3 for a3, name in world.items() if name and name.endswith(".")] == []


@pytest.mark.skipif(not RAW_ADMIN0.exists(), reason="Natural Earth admin-0 is in data/raw, which is not committed")
def test_ux16_the_world_layer_and_the_national_table_name_every_country_alike():
    # The real builders, not a copy of their rule: build_world makes the layer the site reads names
    # from, and global_context.context_names makes the national table's names from that layer, with
    # no rule of its own. They agree, so a country is never called two things on one site.
    from pipeline import global_context as G
    admin0 = json.loads(RAW_ADMIN0.read_text(encoding="utf-8"))
    world = B.build_world({"features": []}, admin0)
    layer = {}
    for f in world["features"]:
        layer.setdefault(f["properties"]["a3"], f["properties"]["name"])
    assert layer["BIH"] == "Bosnia and Herzegovina"
    assert layer["SDS"] == "South Sudan"   # Natural Earth's own ADM0_A3 for South Sudan
    table = G.context_names(world)
    assert table == layer, sorted(a3 for a3 in layer if table.get(a3) != layer[a3])


def test_ux16_the_national_table_has_no_name_rule_of_its_own():
    # One rule, in one place: global_context reads names from the world layer and never from admin-0,
    # so the two cannot drift apart again.
    import inspect
    from pipeline import global_context as G
    src = inspect.getsource(G)
    assert "NAME_LONG" not in src and "ADM0_A3" not in src
    assert "admin0" not in inspect.signature(G.build).parameters
