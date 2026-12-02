"""Iteration 24, AB-14 (24-24): the theatre map's no-value fill and the rankings, run as shipped.

AB-14 was guarded only by vitest (web/src/nullIndex.test.tsx), which the mutation campaign cannot
see, so a release-time "every mutant caught" said nothing about it (TA-07). These bundle the shipped
palette.ts and components/tabs.tsx with esbuild, as tests/test_iteration21_testarch.py does, and
evaluate the fill expression with MapLibre's own expression engine, as the map evaluates it.

  - A region with no value on the surface takes NO_VALUE_FILL, never the ramp's lowest colour,
    which reads "measured, nothing disrupted"; a measured 0 stays on the ramp.
  - Only a region WITH a value is ranked; one with recorded events and no value is named apart,
    unranked, in either sort order.
"""
import json

from tests.test_iteration21_testarch import NODE_MODULES, needs_bundler, run_ts

MODULES = {"palette": "palette.ts", "tabs": "components/tabs.tsx"}


def _style_spec_uri():
    return (NODE_MODULES / "@maplibre" / "maplibre-gl-style-spec" / "dist" / "index.mjs").as_uri()


@needs_bundler
def test_ab14_a_region_with_no_value_is_painted_the_no_value_fill(tmp_path_factory):
    body = f"""
const ss = await import({json.dumps(_style_spec_uri())});
const parsed = ss.createExpression(palette.choroplethFill(palette.SEVERITY_STOPS), ss.latest.paint_fill["fill-color"]);
if (parsed.result !== "success") throw new Error(JSON.stringify(parsed.value));
const fill = (state) => parsed.value.evaluate({{ zoom: 4 }}, {{ type: 2, properties: {{}} }}, state).toString();
const colour = (hex) => ss.Color.parse(hex).toString();
const stops = palette.SEVERITY_STOPS;
return {{
  nullValue: fill({{ value: null }}), unset: fill({{}}), zero: fill({{ value: 0 }}), top: fill({{ value: 12 }}),
  three: fill({{ value: 3 }}), noValue: colour(palette.NO_VALUE_FILL), lowest: colour(stops[0][1]),
  highest: colour(stops[stops.length - 1][1]), third: colour(stops[3][1]),
  rampHasNoValueColour: stops.some(([, c]) => c === palette.NO_VALUE_FILL),
}};
"""
    out = run_ts(tmp_path_factory, MODULES, body)
    assert out["nullValue"] == out["noValue"] and out["unset"] == out["noValue"], out
    assert out["nullValue"] != out["lowest"], "no value is drawn as the ramp's lowest colour: 'nothing disrupted'"
    assert out["zero"] == out["lowest"], "a measured 0 must stay on the ramp"
    assert out["top"] == out["highest"] and out["three"] == out["third"]
    assert out["rampHasNoValueColour"] is False


REGIONS = {
    "RU-NUL": {"code": "RU-NUL", "name": "Nullsk", "regional_intensity": {"composite": None}},
    "RU-VAL": {"code": "RU-VAL", "name": "Valued", "regional_intensity": {"composite": 2.5}},
    "RU-QUI": {"code": "RU-QUI", "name": "Quietsk", "regional_intensity": {"composite": None}},
}
SERIES = {"RU-NUL": {"esdi": [0.7, None, 0.5]}, "RU-VAL": {"esdi": [0.4, 0.4, 0.4]}, "RU-QUI": {"esdi": [None, None, None]}}


@needs_bundler
def test_ab14_only_a_region_with_a_value_is_ranked_and_the_rest_are_named_apart(tmp_path_factory):
    body = """
const ctx = { bundle: { snapshot: { regions: input.regions }, regional: { regions: input.series } }, step: 1,
              incidentsByRegion: new Map([["RU-NUL", [{}]], ["RU-VAL", [{}]]]), currentDate: "2026-09-01" };
const view = (key, desc) => {
  const { rows, unranked } = tabs.rankRegions(key, ctx, desc);
  return { rows: rows.map((x) => [x.r.code, x.value]), unranked: unranked.map((r) => r.code) };
};
return { exposure: view("exposure", true), ascending: view("exposure", false), intensity: view("intensity", true) };
"""
    out = run_ts(tmp_path_factory, MODULES, body, {"regions": REGIONS, "series": SERIES})
    # Nullsk has a recorded event and no value at step 1; Quietsk has neither, so it is in no list.
    assert out["exposure"] == {"rows": [["RU-VAL", 0.4]], "unranked": ["RU-NUL"]}, out
    assert out["ascending"]["rows"] == [["RU-VAL", 0.4]], "no value is not the lowest value"
    assert out["intensity"] == {"rows": [["RU-VAL", 2.5]], "unranked": ["RU-NUL"]}, out
