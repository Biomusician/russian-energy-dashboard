/** Briefing Mode and PNG export (iteration 11 P8).
 *
 *  BRIEFING MODE IS A PRODUCT STATE, not screenshot CSS. Map Focus strips chrome so someone can
 *  explore; Briefing Mode strips chrome AND adds the framing an audience needs — what the metric
 *  is, what date it describes, what scope it covers, and what it must not be read as. It stays
 *  fully interactive before export, and leaving it restores the panel state the reader had.
 *
 *  EVERY EXPORT CARRIES ITS OWN CONTEXT. The frame drawn here is the frame that gets captured, so
 *  the caveat, scope note and provenance footer are in the pixels rather than in a tooltip the
 *  image leaves behind.
 */

import { useEffect, useRef, useState } from "react";
import type { BriefingContext, BriefingOptions } from "../briefing";
import { briefingFilename } from "../briefing";
import { fmtDate } from "../data";
import { LearnMore } from "../global/help/LearnMore";

export default function Briefing({
  ctx, options, onOptions, onExit, onExport, busy, error, lastResult,
}: {
  ctx: BriefingContext;
  options: BriefingOptions;
  onOptions: (o: BriefingOptions) => void;
  onExit: () => void;
  onExport: (size: ExportSize) => void;
  busy: boolean;
  error: string | null;
  lastResult: string | null;
}) {
  const [panelOpen, setPanelOpen] = useState(false);
  // The map's zoom buttons sit under the frame's top-left text. That text used to be two short
  // lines and a fixed offset cleared it; the coverage line (AN-04) wraps differently at every width
  // and font, so its measured bottom moves the buttons, and the legend at the top right, instead
  // (theatre.css reads the variable).
  //
  // The legend then has to stop above the footer caveats, whose top moves with the font, the width
  // and the lines the build adds (a staleness notice). A fixed rule held on this machine and failed
  // on CI's wider Linux font at 700 and 1024 px (iteration 24 release). So the room between the two
  // is measured too, and the legend gives way rather than the caveats: it drops its detail rows
  // (the event-circle and route keys, as on a phone) when the full key does not fit, and steps aside
  // altogether only when not even its colour scale fits, which leaves almost no map to key. The
  // exported image draws its own legend from the frame's data (briefingFrame.ts) either way.
  //
  // Hotfix round 2 (iteration 24): the legend stepped aside at the commonest laptop sizes (1366x657,
  // 1536x730), because its top was the coverage line's bottom even where that line ends far to its
  // left. Its top is now the bottom of the header text IN ITS OWN COLUMN, line by line, so on a wide
  // map it sits beside the coverage line, under the headline value. And the buttons below sat on the
  // map attribution at every size (and on the caveat at 800x600): the attribution now sits beside
  // the buttons where it fits and above them where it does not, and the footer clears both.
  const frameRef = useRef<HTMLDivElement>(null);
  const knownRef = useRef<HTMLParagraphElement>(null);
  const footRef = useRef<HTMLElement>(null);
  const ctrlsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const frame = frameRef.current;
    const foot = footRef.current;
    const root = document.documentElement;
    if (!frame || !foot || typeof ResizeObserver === "undefined") return;
    let raf = 0;
    const update = () => {
      raf = 0;
      for (const v of VARS) root.style.removeProperty(v);
      root.removeAttribute("data-brief-legend");
      const box = frame.getBoundingClientRect();
      const known = knownRef.current?.getBoundingClientRect();
      if (known && known.height > 0) root.style.setProperty("--brief-known-bottom", `${Math.ceil(known.bottom - box.top + 8)}px`);
      placeAttribution(root, ctrlsRef.current);
      const legend = document.querySelector<HTMLElement>(".map-legend");
      let legendNeed = 0;
      if (legend) {
        // The legend's column: from its left edge (with the full key, the widest it gets) to the
        // frame's right. Only header text that reaches into that column pushes it down.
        const colLeft = box.right - 12 - legend.offsetWidth - 8;
        let top = 12;
        for (const el of frame.querySelectorAll<HTMLElement>(".brief-head h1, .brief-metric, .brief-known, .brief-dates")) {
          for (const r of textRects(el)) {
            if (r.height > 0 && r.right > colLeft) top = Math.max(top, Math.ceil(r.bottom - box.top + 8));
          }
        }
        root.style.setProperty("--brief-legend-top", `${top}px`);
        // The map height at which the key keeps at least its colour scale (the compact form).
        root.setAttribute("data-brief-legend", "compact");
        legendNeed = top + legend.offsetHeight + 8 + footBlock(frame, foot);
        root.removeAttribute("data-brief-legend");
      }
      fitMap(root, frame, foot, legendNeed);
      if (!legend) return;
      // Measured with the full key first; the attribute is set again before the frame is painted.
      const room = foot.getBoundingClientRect().top - 8 - legend.getBoundingClientRect().top;
      if (legend.offsetHeight <= room) return;
      root.setAttribute("data-brief-legend", "compact");
      if (legend.offsetHeight > room) root.setAttribute("data-brief-legend", "none");
    };
    // In the next frame, not inside the observer's callback: the legend's own size changes here,
    // and a change made during the callback is reported as a ResizeObserver loop error.
    const schedule = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    const ro = new ResizeObserver(schedule);
    ro.observe(frame);
    ro.observe(foot);
    if (knownRef.current) ro.observe(knownRef.current);
    if (ctrlsRef.current) ro.observe(ctrlsRef.current);
    for (const sel of [".map-legend", ".maplibregl-ctrl-attrib"]) {
      const el = document.querySelector(sel);
      if (el) ro.observe(el);
    }
    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      for (const v of VARS) root.style.removeProperty(v);
      root.style.removeProperty("--brief-min-map");
      root.removeAttribute("data-brief-legend");
      root.removeAttribute("data-brief-fit");
    };
  }, [options.title]);

  return (
    <>
      {/* The presentation frame. This is what the export captures, so everything a detached
          reader needs is here rather than in the surrounding application. */}
      <div ref={frameRef} className="briefing-frame" aria-hidden={false}>
        {/* AN-04: the two honesty ratios travel beside the value, as on the ribbon, which is in
            neither the exported image nor a printout. Not an Include option: with the title off
            they stay, on their own. */}
        {!options.title && <p ref={knownRef} className="brief-known brief-known-solo">{ctx.knownNote}</p>}
        {options.title && (
          <header className="brief-head">
            <div>
              <h1>{ctx.title}</h1>
              <p className="brief-metric">{ctx.metricLabel}</p>
              <p ref={knownRef} className="brief-known">{ctx.knownNote}</p>
            </div>
            <div className="brief-dates">
              {ctx.metricValue && <span className="brief-value">{ctx.metricValue}</span>}
              <span className="brief-asof">
                {ctx.analyticalDate
                  ? <>analytical date {fmtDate(ctx.analyticalDate)}<br />
                      <span className="dim">data as of {fmtDate(ctx.asOf)}</span></>
                  : <>as of {fmtDate(ctx.asOf)}</>}
              </span>
            </div>
          </header>
        )}

        {options.comparisonSummary && ctx.comparison && (
          <div className="brief-compare">
            {/* Which history these figures are, on screen exactly as in the exported image. */}
            <p className="brief-history-heading">{ctx.comparison.heading}</p>
            <div><span className="eyebrow">Date A</span>
              <span className="mono">{fmtDate(ctx.comparison.aResolved)}</span>
              <strong>{ctx.comparison.aValue}</strong></div>
            <div><span className="eyebrow">Date B</span>
              <span className="mono">{fmtDate(ctx.comparison.bResolved)}</span>
              <strong>{ctx.comparison.bValue}</strong></div>
            <div><span className="eyebrow">Δ = B − A</span>
              <span className="mono">&nbsp;</span>
              <strong>{ctx.comparison.delta}</strong></div>
            {ctx.comparison.resolvedNote && (
              <p className="brief-resolved">{ctx.comparison.resolvedNote}</p>
            )}
          </div>
        )}

        {ctx.episode && (
          <div className="brief-episode">
            <span className="eyebrow">Recovery episode</span>
            <strong>{ctx.episode.facility}</strong>
            <span className="dim">
              {ctx.episode.assetClass ? `${ctx.episode.assetClass} · ` : ""}
              disrupted {fmtDate(ctx.episode.disruptionDate)}
            </span>
            <span>{ctx.episode.familyLabel} — {ctx.episode.outcome}</span>
          </div>
        )}

        {options.selectionLabel && ctx.selection && (
          <div className="brief-selection">{ctx.selection}</div>
        )}

        <footer ref={footRef} className="brief-foot">
          {/* P2: leads the footer, and like the caveat is never droppable by an Include toggle.
              Briefing Mode hides the ribbon, so without this a reader who entered briefing on a
              frozen build would have removed the only remaining date context. */}
          {ctx.stalenessNote && <p className="brief-caveat">{ctx.stalenessNote}</p>}
          {ctx.filterNote && <p className="brief-caveat">{ctx.filterNote}</p>}
          {ctx.haloNote && <p className="brief-caveat brief-halo-date">{ctx.haloNote}</p>}
          <p className="brief-caveat">{ctx.caveat}</p>
          {options.scopeNote && <p className="brief-scope">{ctx.scopeNote}</p>}
          {options.scopeNote && ctx.crimeaNote && <p>{ctx.crimeaNote}</p>}
          {/* §16: only present when lineage is provable. Absence is silent, never "no prior
              build" — that is a fact about a git repository, not an analytical finding. */}
          {ctx.buildDelta && (
            <p>
              Since last build ({fmtDate(ctx.buildDelta.previousAsOf)} →{" "}
              {fmtDate(ctx.buildDelta.currentAsOf)}): {ctx.buildDelta.delta}
            </p>
          )}
          {options.sourceFooter && <p className="brief-sources">{ctx.sourceFooter}</p>}
        </footer>
      </div>

      {/* Controls. Excluded from the capture and from print. */}
      <div ref={ctrlsRef} className="brief-controls" data-export-exclude="true">
        <button className="drawer-btn" onClick={onExit}>Exit briefing</button>
        <button className="drawer-btn" aria-pressed={panelOpen}
                onClick={() => setPanelOpen((v) => !v)}>
          Export options
        </button>
        <button className="drawer-btn primary" disabled={busy}
                onClick={() => onExport("viewport")}>
          {busy ? "Rendering…" : "Download PNG"}
        </button>
      </div>

      {panelOpen && (
        <div className="brief-panel" data-export-exclude="true">
          <div className="section-head">
            <h2 style={{ fontSize: 12 }}>Export options</h2>
            <button className="ghost" onClick={() => setPanelOpen(false)}>close</button>
          </div>
          <div className="brief-panel-body">
            <span className="eyebrow">Size</span>
            <div className="cmp-modes">
              {(["viewport", "1920x1080", "2560x1440"] as ExportSize[]).map((s) => (
                <button key={s} className="seg" disabled={busy} onClick={() => onExport(s)}>
                  {s === "viewport" ? "Current viewport" : s.replace("x", " × ")}
                </button>
              ))}
            </div>

            <span className="eyebrow">Include</span>
            {(Object.keys(options) as (keyof BriefingOptions)[]).map((k) => (
              <label key={k} className="brief-opt">
                <input type="checkbox" checked={options[k]}
                       onChange={(e) => onOptions({ ...options, [k]: e.target.checked })} />
                {OPTION_LABEL[k]}
              </label>
            ))}

            <p className="small"><LearnMore anchor="exports" label="What every export carries" /></p>
            <p className="small">
              Filename: <span className="mono">{briefingFilename(ctx)}</span>
            </p>
            {error && <p className="small warn-text">{error}</p>}
            {lastResult && <p className="small">{lastResult}</p>}
          </div>
        </div>
      )}
    </>
  );
}

// The layout variables the frame sets on <html> (theatre.css reads them), all cleared on exit.
const VARS = ["--brief-known-bottom", "--brief-legend-top", "--brief-attrib-right", "--brief-attrib-bottom",
  "--brief-foot-clear"];

/** The boxes of an element's rendered text lines. An element's own box spans its whole column
 *  (a block runs to 72ch however short its last line), which would push the legend down for text
 *  that never reaches it. Hidden text (the coverage line on a phone) has none. */
function textRects(el: HTMLElement): DOMRect[] {
  const range = document.createRange();
  range.selectNodeContents(el);
  return Array.from(range.getClientRects());
}

// Narrower than this, the attribution beside the buttons would be a tall column of one or two words a
// line; it goes above them instead.
const MIN_ATTRIB_BESIDE = 200;

/** Put the map attribution where the briefing buttons do not cover it, and tell the frame how much
 *  room the two take at the foot of the map (`--brief-foot-clear`, the footer's bottom padding).
 *  MapLibre anchors the attribution at the map's bottom right, exactly where the buttons are: they
 *  covered part of it at every size (iteration 24 post-release red team). Beside the buttons where
 *  the map leaves room for it at a readable width (or for the (i) button of its compact form), above
 *  them otherwise. */
function placeAttribution(root: HTMLElement, ctrlsEl: HTMLElement | null) {
  const attrib = document.querySelector<HTMLElement>(".maplibregl-ctrl-attrib");
  const map = attrib?.closest<HTMLElement>(".maplibregl-map")?.getBoundingClientRect();
  if (!ctrlsEl || !attrib || !map) return;
  const ctrls = ctrlsEl.getBoundingClientRect();
  if (ctrls.height === 0) return;
  // MapLibre gives the control a 10 px margin from the corner; the offsets below include it.
  const margin = 10;
  const gap = 6;
  const need = attrib.classList.contains("maplibregl-compact") ? attrib.offsetWidth : MIN_ATTRIB_BESIDE;
  if (ctrls.left - gap - margin - map.left >= need) {
    root.style.setProperty("--brief-attrib-right", `${Math.ceil(map.right - ctrls.left + gap - margin)}px`);
  } else {
    root.style.setProperty("--brief-attrib-bottom", `${Math.ceil(map.bottom - ctrls.top + gap - margin)}px`);
  }
  // The buttons draw above the footer, so its bottom padding may run behind them (the 54 px the
  // frame always kept). The attribution draws below the footer, whose dark ground would cover it:
  // the footer's box, which runs FOOT_OVERHANG past the frame's padding, stops above it.
  const a = attrib.getBoundingClientRect();
  const clear = Math.max(map.bottom - ctrls.top + margin, a.height > 0 ? map.bottom - a.top + FOOT_OVERHANG + gap : 0);
  root.style.setProperty("--brief-foot-clear", `${Math.ceil(clear)}px`);
}

// .brief-foot's negative bottom margin (theme.css).
const FOOT_OVERHANG = 16;

/** How far the footer's top sits above the frame's bottom: its box less the overhang, plus the
 *  frame's bottom padding (which clears the buttons and the attribution). */
function footBlock(frame: HTMLElement, foot: HTMLElement): number {
  return foot.getBoundingClientRect().height - FOOT_OVERHANG + parseFloat(getComputedStyle(frame).paddingBottom);
}

/** Give the map the height the frame needs, scrolling the page when the screen does not have it.
 *
 *  At 800x600 the header and ribbon left the map about 180 px; the frame's title, coverage line and
 *  caveats need twice that, so the footer ran off the screen and the buttons sat on the caveat
 *  (iteration 24 post-release red team). The frame is the product here: rather than drop a caveat
 *  or the key, the map row is given the frame's packed height (and room for the key's colour scale)
 *  and the page scrolls, as it already does below 520 px tall (theatre.css).
 *
 *  `natural` is the map height without the scroll: in scroll mode, the screen less everything else
 *  in the shell. Deciding from it, not from the map's current height, keeps the decision stable:
 *  turning the scroll on never by itself turns it off again. */
function fitMap(root: HTMLElement, frame: HTMLElement, foot: HTMLElement, legendNeed: number) {
  const shell = frame.closest<HTMLElement>(".shell");
  if (!shell) return;
  const box = frame.getBoundingClientRect();
  const scrolling = root.getAttribute("data-brief-fit") === "scroll";
  const natural = scrolling ? window.innerHeight - (shell.getBoundingClientRect().height - box.height) : box.height;
  const cs = getComputedStyle(frame);
  let packed = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
  for (const child of Array.from(frame.children) as HTMLElement[]) {
    const r = child.getBoundingClientRect();
    if (r.height === 0) continue;
    const s = getComputedStyle(child);
    // The footer's top margin is `auto` after a lone coverage line: free space, not need.
    packed += r.height + parseFloat(s.marginBottom) + (child === foot ? 0 : parseFloat(s.marginTop));
  }
  const need = Math.ceil(Math.max(packed, legendNeed));
  if (need > natural + 1) {
    root.style.setProperty("--brief-min-map", `${need}px`);
    root.setAttribute("data-brief-fit", "scroll");
  } else {
    root.style.removeProperty("--brief-min-map");
    root.removeAttribute("data-brief-fit");
  }
}

export type ExportSize = "viewport" | "1920x1080" | "2560x1440";

const OPTION_LABEL: Record<keyof BriefingOptions, string> = {
  title: "Title and headline",
  selectionLabel: "Selected-item label",
  scopeNote: "Scope note",
  legend: "Legend",
  sourceFooter: "Source footer",
  comparisonSummary: "Comparison summary",
};
