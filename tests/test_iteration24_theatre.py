"""Iteration 24 production UX red team, the theatre page (UX-06 theatre part, UX-07, UX-09, UX-10).

UX-07: on a phone the peak lost "(reconstructed)" and its date, and its explanation and the
headline's main assumption lived only in title attributes, out of reach of touch.
UX-09: an index fall was drawn green, which reads as improvement.
UX-10: the recovery-horizon assumption could not be found by search, and "150 days for a refinery"
read as a repair time, while the decay the index applies is a half-life derived from it.
UX-06: the theatre had no "Copy view link", and an open "Why this number?" was not in the address.

The browser-level proof (390 px in a wide font, the tap, the copy, the reopened panel) is in
web/e2e/theatre-ux.e2e.ts; these read the shipped code and the payload so the mutation campaign can
see a regression.
"""
import re

import pytest

from tests.test_iteration21_testarch import needs_bundler, run_ts
from tests.test_iteration23_theatre import RENDER_RIBBON, SRC, THEATRE, WEB, _payload, _read, _text

needs_web = pytest.mark.skipif(not (WEB / "snapshot.json").exists(), reason="no mirrored payload")


def _css(rel):
    return (SRC / rel).read_text(encoding="utf-8")


# ---------------- UX-10: the half-life is served beside the horizon ----------------

class _FakeIndex:
    """Stands in for build_index: the headline grows with the modelled refinery horizon, as the
    real model's does, so the sweep has something monotonic to measure."""
    @staticmethod
    def build(**_kwargs):
        from pipeline import recovery
        return [{"esdi": [round(recovery.FALLBACK["refinery"] / 30, 2)]}]


def test_ux10_the_horizon_block_serves_the_half_life_the_decay_applies():
    from pipeline import horizon_sensitivity, recovery
    block = horizon_sensitivity.build(_FakeIndex, {}, {"recovery_stats": {"evidence_kind_counts": {"modelled": 3}}})
    horizon = block["declared_refinery_horizon_days"]
    applied, kind = recovery.effective_half_life("refinery", None)
    assert kind == "modelled"
    # The figure the decay uses, not a second calculation of it.
    assert block["declared_refinery_half_life_days"] == round(applied, 1)
    assert block["declared_refinery_half_life_days"] < horizon, "the half-life is not the horizon"
    assert block["reconstitution_residual"] == recovery.RESIDUAL
    # At the horizon only the residual is left: that is what makes it a horizon.
    assert 0.5 ** (horizon / applied) == pytest.approx(recovery.RESIDUAL, abs=1e-3)
    note = block["note"]
    assert "half-life" in note and f"halves every {block['declared_refinery_half_life_days']:g} days" in note
    assert "ASSUMPTION" in note and "tuning knob" in note


@needs_web
def test_ux10_a_served_half_life_matches_the_horizon_it_comes_from():
    """Holds on any payload: an older one serves no half-life and the page then names none."""
    from pipeline import recovery
    h = _read(WEB / "snapshot.json").get("recovery_horizon_sensitivity") or {}
    if "declared_refinery_half_life_days" not in h:
        pytest.skip("this payload predates the served half-life; the next build serves it")
    assert h["declared_refinery_half_life_days"] == round(h["declared_refinery_horizon_days"] / recovery.FACTOR, 1)


def test_ux10_the_assumption_is_found_by_search_and_named_in_the_glossary():
    gl = (SRC / "global" / "help" / "glossary.ts").read_text(encoding="utf-8")
    entry = re.search(r'id: "recovery-horizon",(.*?)\n  \},', gl, re.S)
    assert entry, "the glossary has no entry for the recovery horizon"
    body = entry.group(1)
    for word in ('"recovery horizon"', '"horizon"', '"half-life"'):
        assert word in body, f"search for {word} finds nothing"
    assert "not a reported repair time" in body
    assert not re.search(r"\d", re.search(r'plain: "([^"]*)"', body).group(1)), "a live figure typed into the glossary"
    detail = (SRC / "global" / "help" / "glossaryDetail.ts").read_text(encoding="utf-8")
    assert '"recovery-horizon": {' in detail
    # Help serves the sensitivity note as the build wrote it; a payload from before the half-life was
    # served names none, so the glossary may only promise what every payload carries (review of
    # iteration 24): the assumption and the halved/doubled range.
    entry_detail = re.search(r'"recovery-horizon": \{\s*detail: "([^"]*)"', detail).group(1)
    assert "half-life this build uses" not in entry_detail and "shows the horizon" not in entry_detail
    assert "halved or doubled" in entry_detail


def _code(rel):
    """Source without comments: the comments quote the old wording on purpose."""
    text = (SRC / rel).read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    return re.sub(r"\{/\*.*?\*/\}", "", text, flags=re.S)


def test_ux10_no_reader_text_calls_the_horizon_a_repair_time():
    for rel in ("indexText.ts", "components/Ribbon.tsx", "components/Inspector.tsx", "components/Methodology.tsx"):
        text = _code(rel)
        assert not re.search(r"days for a refinery\)", text), rel
        assert not re.search(r"recover\w* in [^.;]{0,40}days", text), rel


# ---------------- UX-09: an index movement is neutral ----------------

@pytest.mark.repo_hygiene
def test_ux09_no_index_movement_is_coloured_as_improvement_or_damage():
    css = _css("theme.css") + _css("styles/theatre.css")
    assert not re.search(r"\.(down|up)\b[^{]*\{[^}]*var\(--(green|red)\)", css), "a fall drawn green or a rise red again"
    for rel in ("components/Ribbon.tsx", "components/Inspector.tsx", "components/Comparison.tsx"):
        code = (SRC / rel).read_text(encoding="utf-8")
        assert not re.search(r'esdi_?[dD]elta[^\n]*\? "up"', code), f"{rel} colours the index movement by its sign"
    # The dossier's "90-day change" and "Change over the window" and the comparison tray's
    # "90-day change" coloured a rise orange and a fall blue (review of iteration 24): any change
    # or delta that picks a colour by comparing itself with a number is the same mistake.
    sign_colour = re.compile(r'\b\w*(?:[cC]hange|[dD]elta)\w*\s*[<>]=?\s*-?\d[^\n;]*\?\s*"(?:#|var\(--)')
    for path in sorted((SRC / "components").glob("*.tsx")) + sorted((SRC / "global").rglob("*.tsx")):
        hit = sign_colour.search(_code(path.relative_to(SRC).as_posix()))
        assert not hit, f"{path.name} colours a change by its sign: {hit.group(0)}"


# ---------------- UX-07: the qualifier and the explanations reach a phone ----------------

@pytest.mark.repo_hygiene
def test_ux07_the_phone_keeps_the_peaks_qualifier_and_date():
    css = _css("styles/theatre.css")
    phone = re.search(r"/\* ---------- phones ---------- \*/\n@media \(max-width: 640px\) \{(.*?)\n\}", css, re.S).group(1)
    assert ".peak-long { display: none" not in phone and ".peak-date { display: none" not in phone


@needs_bundler
@needs_web
def test_ux07_the_peak_and_the_assumption_open_as_text_not_tooltips(tmp_path_factory):
    payload = _payload()
    html = run_ts(tmp_path_factory, THEATRE, RENDER_RIBBON, payload)
    peak = re.search(r'<button[^>]*class="peak-btn"[^>]*>(.*?)</button>', html, re.S)
    assert peak, "the peak is not a control"
    assert re.search(r"weekly peak.*\(reconstructed\).*\(\d{1,2} \w{3} \d{4}\)", _text(peak.group(1)))
    assert 'aria-controls="hl-note"' in peak.group(0) and 'aria-expanded="false"' in peak.group(0)
    value = re.search(r'<button[^>]*class="esdi-value-btn"[^>]*>', html)
    assert value and 'aria-controls="hl-note"' in value.group(0)
    assert re.search(r'id="hl-note"[^>]*hidden', html), "the note slot must exist, closed, for aria-controls"
    # No title-only peak explanation remains.
    assert not re.search(r'title="[^"]*not a value the site published', html)


# ---------------- UX-06: the theatre's copy-link control and the inspector in the address ----------------

def test_ux06_the_theatre_has_copy_view_link_and_keeps_the_inspector_in_the_address():
    bar = (SRC / "components" / "TheatreBar.tsx").read_text(encoding="utf-8")
    # Floating: an inline confirmation wrapped the bar at 1536-1900 px and resized the map.
    assert "<CopyLinkButton floating />" in bar
    assert re.search(r"\.copy-link\.floating \.copy-link-msg \{[^}]*position: absolute", _css("styles/copylink.css"))
    # The panel is modal, so the bar's control is out of reach while it is open: the panel carries
    # its own, offered only when the address actually holds the panel.
    insp = _code("components/Inspector.tsx")
    assert "const linkable = inspectorLink(target) !== null;" in insp
    assert re.search(r"\{linkable && \(\s*<CopyLinkButton floating", insp), "an open panel cannot be shared"
    help_text = (SRC / "global" / "help" / "content.ts").read_text(encoding="utf-8")
    assert "so “Copy view link” shares it too" not in help_text, "Help promises a copy the modal panel blocks"
    assert "the panel's own “copy link” button" in help_text
    app = (SRC / "App.tsx").read_text(encoding="utf-8")
    assert "why: inspectorLink(inspect)," in app
    assert re.search(r"\}, \[bundle, filters, selected, step, camera, compareRegions, inspect\]\);", app), \
        "the address is not rewritten when the inspector opens or closes"
    assert "inspectorFromLink(initial.why, b, openStep)" in app
