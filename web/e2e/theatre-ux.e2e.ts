import { test, expect, headerCap, type App } from "./fixtures";
import type { Page } from "@playwright/test";

/**
 * The theatre's first-viewport UX (iteration 21), in a real browser at desktop and phone sizes.
 *
 * Values are read from the payload the page itself loaded, never hardcoded: the payload is
 * rebuilt every morning.
 */

const DESKTOP = { width: 1600, height: 900 };
const PHONE = { width: 390, height: 844 };
const SIZES = [["desktop", DESKTOP], ["phone", PHONE]] as const;

async function payload(page: Page, file: string) {
  return page.evaluate(async (f) => (await fetch(`/data/${f}`)).json(), file);
}

function within(box: { x: number; y: number; width: number; height: number } | null, vw: number, vh: number) {
  expect(box, "element has no box").not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(-1);
  expect(box!.y).toBeGreaterThanOrEqual(-1);
  expect(box!.x + box!.width).toBeLessThanOrEqual(vw + 1);
  expect(box!.y + box!.height).toBeLessThanOrEqual(vh + 1);
}

function overlap(a: { x: number; y: number; width: number; height: number }, b: typeof a) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** Every URL parameter except the camera. Resizing the map (which map focus does) makes MapLibre
 *  report a camera, and the URL mirrors it — that was so before the view switch existed. What
 *  must never change is the selection, metric, layers, filters, date and comparison tray. */
function shareable(url: string): Record<string, string> {
  const p = Object.fromEntries(new URL(url).searchParams);
  delete p.cam;
  return p;
}

/** Set the reader's clock to the day the committed payload was built, plus `daysAfter`. Call before
 *  `app.open`. A build more than a day old leads the briefing footer with a staleness notice (and the
 *  page with a banner), and CI tests whatever payload is committed on whatever day it runs: the
 *  1136acb run failed only because the daily refresh had missed a day. The layout tests below test
 *  a build on its own day; the stale footer has a test of its own. */
async function clockAt(page: Page, daysAfter = 0) {
  const snap = await (await page.request.get("/data/snapshot.json")).json();
  const d = new Date(`${snap.as_of}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + daysAfter);
  await page.clock.setFixedTime(d);
}

/** Whether any rendered line of `sel`'s text lies under the briefing legend. Not the element's box:
 *  a paragraph's box spans its whole 72ch column, so a legend beside a short last line overlaps the
 *  box and covers no character. */
async function legendOnText(page: Page, sel: string) {
  return page.evaluate((s) => {
    const el = document.querySelector(s);
    const lg = document.querySelector(".map-legend");
    if (!el || !lg) return false;
    const l = lg.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(el);
    return Array.from(range.getClientRects()).some((q) => q.width > 0 && q.x < l.x + l.width && l.x < q.x + q.width
      && q.y < l.y + l.height && l.y < q.y + q.height);
  }, sel);
}

/** What draws on top of an element, sampled across its box: [] when nothing does. toBeVisible()
 *  ignores what covers an element, which is how the briefing buttons sat on the map attribution
 *  through a green suite (iteration 24 post-release). Hit-testing skips `pointer-events: none`, which
 *  the whole briefing frame has, so it is switched on for the sample; the frame's own box has no
 *  background and is not a cover. `text` picks the element of `sel` whose text contains it. */
async function coveredBy(page: Page, sel: string, text = "") {
  return page.evaluate(([s, t]) => {
    const el = Array.from(document.querySelectorAll(s)).find((e) => (e.textContent ?? "").includes(t));
    if (!el) return ["(absent)"];
    const style = document.createElement("style");
    style.textContent = "* { pointer-events: auto !important; }";
    document.head.appendChild(style);
    const r = el.getBoundingClientRect();
    const out = new Set<string>();
    for (const fx of [0.03, 0.25, 0.5, 0.75, 0.97]) {
      for (const fy of [0.3, 0.7]) {
        const x = r.x + r.width * fx;
        const y = r.y + r.height * fy;
        if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) { out.add("(off-screen)"); continue; }
        const hit = document.elementFromPoint(x, y);
        if (hit && !el.contains(hit) && !hit.classList.contains("briefing-frame")) out.add(String(hit.className).split(" ")[0] || hit.tagName);
      }
    }
    style.remove();
    return [...out];
  }, [sel, text] as const);
}

// The attribution as MapLibre draws it: the (i) button on a narrow map, the text strip otherwise.
const ATTRIB = ".maplibregl-ctrl-attrib.maplibregl-compact, .maplibregl-ctrl-attrib-inner";

/** Where the screen is shorter than the briefing frame needs, the page scrolls (Briefing.tsx,
 *  fitMap); bring the frame's foot into view as a presenter would. A no-op where it fits. */
async function showBriefingFoot(page: Page) {
  await page.evaluate(() => {
    if (document.documentElement.getAttribute("data-brief-fit") !== "scroll") return;
    const b = document.querySelector(".briefing-frame")!.getBoundingClientRect();
    window.scrollTo(0, b.bottom + window.scrollY - window.innerHeight);
  });
}

async function openTools(app: App, page: Page) {
  const toggle = page.locator(".tb-tools-toggle");
  if (await toggle.isVisible()) await toggle.click();
}

test.describe("where am I, and the way home", () => {
  for (const [name, size] of SIZES) {
    test(`${name}: the header names the theatre as the manifest does and Home returns to the overview`, async ({ app, page }) => {
      await page.setViewportSize(size);
      await app.open();
      const manifest = await payload(page, "global/manifest.json");
      const theatre = manifest.systems.find((s: { kind: string }) => s.kind === "theatre");
      const crumbs = page.getByRole("navigation", { name: "Breadcrumb" });
      await expect(crumbs).toBeVisible();
      await expect(crumbs.locator('[aria-current="page"]')).toHaveText(theatre.name);
      await expect(page).toHaveTitle(`Energy Disruption Monitor — ${theatre.name}`);
      await crumbs.getByRole("link", { name: "Home" }).click();
      await expect(page.getByRole("heading", { name: "Where to explore" })).toBeVisible();
      await expect(page).not.toHaveURL(/sys=/);
      await page.goBack();
      await app.mapIdle();
      await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toBeVisible();
    });
  }
});

test.describe("the headline and what it means", () => {
  for (const [name, size] of SIZES) {
    test(`${name}: "Why this number?" sits on the headline and opens the Evidence Inspector`, async ({ app, page }) => {
      await page.setViewportSize(size);
      await app.open();
      const snap = await payload(page, "snapshot.json");
      const headline = page.getByRole("region", { name: "Headline" });
      await expect(headline).toContainText(Number(snap.esdi).toFixed(1));
      await expect(headline).toContainText("0–100 exposure index");
      await expect(headline).toContainText("not measured loss");
      // AN-09: the peak is the weekly reconstruction's, and says so; at every width since UX-07.
      await expect(headline).toContainText(/weekly peak \(reconstructed\) \d+\.\d \(\d{1,2} \w{3} \d{4}\)/);
      const why = headline.getByRole("button", { name: /why this number/i });
      within(await why.boundingBox(), size.width, size.height);
      await why.click();
      const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
      await expect(dlg).toBeVisible();
      await expect(dlg).toContainText(/refining/i);
      // One precision for the headline: the Inspector says it is published to one decimal.
      await expect(dlg).toContainText(`The headline reads ${Number(snap.esdi).toFixed(1)}`);
    });
  }

  test("scrubbed to a past date, \"Why this number?\" opens that date's decomposition", async ({ app, page }) => {
    await app.open("?sys=ru&d=2024-06-01");
    await page.getByRole("region", { name: "Headline" }).getByRole("button", { name: /why this number/i }).click();
    await expect(page.getByRole("dialog", { name: /evidence inspector/i })).toContainText(/historical date/i);
  });

  for (const [w, h] of [[1600, 900], [1440, 900], [1024, 768], [390, 844]] as const) {
    test(`at ${w}x${h} both coverage ratios are on screen, at one size, and the header never scrolls sideways`, async ({ app, page }) => {
      await page.setViewportSize({ width: w, height: h });
      await app.open();
      const snap = await payload(page, "snapshot.json");
      const known = page.getByRole("region", { name: "How much is known" });
      within(await known.boundingBox(), w, h);
      await expect(known).toContainText(`${snap.coverage.enumerated_in_this_dataset} / ${snap.coverage.reported_total_strikes}`);
      await expect(known).toContainText(`${snap.incidents_with_quantified_capacity} of ${snap.incident_total}`);
      const sizes = await known.locator(".known-num").evaluateAll((els) => els.map((e) => getComputedStyle(e).fontSize));
      // Iteration 24 red team (AN-03): a third figure, the share of today's headline resting on
      // events after the benchmark's window, stands at the ratios' weight, at every width (a
      // phone gives it a row of its own; the fix round found it hidden there).
      const after = snap.coverage.headline_after_window;
      expect(sizes.length).toBe(after ? 3 : 2);
      expect(new Set(sizes).size, "the ratios are at different weights").toBe(1);
      if (after) {
        await expect(known.locator(".known-unbenchmarked .known-num")).toHaveText(`${Math.round(after.share * 100)}%`);
      }
      // F-4: the ratios stand at the headline's weight: same typeface and weight, at least 2/3 its size.
      const head = await page.locator(".theatre-ribbon .esdi-value").evaluate((e) => {
        const c = getComputedStyle(e); return { size: parseFloat(c.fontSize), weight: c.fontWeight, family: c.fontFamily };
      });
      const ratio = await known.locator(".known-num").first().evaluate((e) => {
        const c = getComputedStyle(e); return { size: parseFloat(c.fontSize), weight: c.fontWeight, family: c.fontFamily };
      });
      expect(ratio.weight, "the ratios are lighter than the headline").toBe(head.weight);
      expect(ratio.family, "the ratios use another typeface than the headline").toBe(head.family);
      expect(ratio.size, "the ratios are footnote-sized beside the headline").toBeGreaterThanOrEqual(head.size * 0.66);
      const m = await page.evaluate(() => {
        const r = document.querySelector(".theatre-ribbon") as HTMLElement;
        const clipped = [...r.querySelectorAll<HTMLElement>("*")].filter((e) =>
          e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== "visible"
          && e.tagName !== "SELECT" && e.clientWidth > 1).map((e) => e.className);
        return { clipped, height: r.getBoundingClientRect().height, page: document.documentElement.scrollWidth - innerWidth };
      });
      expect(m.clipped, "an element in the header scrolls or clips sideways").toEqual([]);
      expect(m.page).toBeLessThanOrEqual(1);
      // The map keeps the screen: the header stays well under a third of the viewport, plus on a
      // phone the two lines the red team requires there (fixtures.ts, headerCap).
      expect(m.height).toBeLessThan(await headerCap(page, h));
    });
  }

  test("every scored sector is visible with its value and a plain-language basis; narrow screens fold it behind a toggle", async ({ app, page }) => {
    await app.open();
    const snap = await payload(page, "snapshot.json");
    const strip = page.getByRole("group", { name: "Sector scores in the index" });
    const cells = strip.locator(".sector-cell.as-button");
    await expect(cells).toHaveCount(snap.sectors_covered.length);
    expect(snap.sectors_covered.length).toBeGreaterThan(0);
    for (let i = 0; i < snap.sectors_covered.length; i++) {
      const box = await cells.nth(i).boundingBox();
      expect(box!.width, "a sector cell is squeezed to nothing").toBeGreaterThan(80);
      within(box, DESKTOP.width, DESKTOP.height);
    }
    await expect(strip.getByText("event-burden proxy")).toHaveCount(
      Object.values(snap.explanations.sectors as Record<string, { basis: string }>)
        .filter((e) => e.basis === "event_burden").length);
    await expect(strip).toContainText("excluded, not zero");
    // A scored sector with a live value never reads "0.0" (electric generation sits at 0.03).
    for (let i = 0; i < snap.sectors_covered.length; i++) {
      const v: number = snap.sectors[snap.sectors_covered[i]];
      if (v > 0) await expect(cells.nth(i).locator(".sc-value")).not.toHaveText("0.0");
    }
    // The scale line says what METHODOLOGY §1 says: a weighted share, not measured loss.
    await expect(page.locator(".hl-scale")).toContainText("weighted by evidence, cause and elapsed time");
    await expect(page.locator(".hl-scale")).toContainText("not measured loss");

    await page.setViewportSize({ width: 1024, height: 768 });
    await expect(strip).toBeHidden();
    await page.getByRole("button", { name: "Sector scores & recovery" }).click();
    await expect(strip).toBeVisible();
    // Not "latest build" (iteration 21): repeated on every recovery figure it read as "these
    // facilities, now". What the marker means is that the counts do not follow the scrubber.
    await expect(page.locator(".recovery-group")).toContainText("not timeline-linked");
    await expect(page.locator(".recovery-group")).not.toContainText("latest build");
  });
});

test.describe("the view switch: Analyze · Map focus · Briefing", () => {
  for (const [name, size] of SIZES) {
    test(`${name}: switching views never changes the shareable URL or the selection`, async ({ app, page }) => {
      await page.setViewportSize(size);
      await app.open("?sys=ru&r=RU-PER&m=ev&ly=lines,oil&cmp=RU-SAM");
      const url = page.url();
      expect(url).toMatch(/r=RU-PER/);
      // On a phone the linked region's dossier opens as a drawer over the page; close it first.
      if (await page.locator("#dossier-panel.drawer-open").count()) await page.keyboard.press("Escape");
      const view = page.getByRole("group", { name: "View" });
      const analyze = view.getByRole("button", { name: "Analyze" });
      const focus = view.getByRole("button", { name: "Map focus" });
      const brief = view.getByRole("button", { name: "Briefing & export" });
      await expect(analyze).toHaveAttribute("aria-pressed", "true");
      const before = (await page.locator("[data-map-state]").boundingBox())!;

      await focus.click();
      await app.mapIdle();
      await expect(focus).toHaveAttribute("aria-pressed", "true");
      expect(shareable(page.url())).toEqual(shareable(url));
      const focused = (await page.locator("[data-map-state]").boundingBox())!;
      expect(focused.width * focused.height).toBeGreaterThanOrEqual(before.width * before.height);

      await brief.click();
      await expect(brief).toHaveAttribute("aria-pressed", "true");
      await expect(page.locator(".briefing-frame")).toBeVisible();
      expect(shareable(page.url())).toEqual(shareable(url));

      await analyze.click();
      await app.mapIdle();
      await expect(page.locator(".briefing-frame")).toHaveCount(0);
      await expect(analyze).toHaveAttribute("aria-pressed", "true");
      expect(shareable(page.url())).toEqual(shareable(url));
      const back = (await page.locator("[data-map-state]").boundingBox())!;
      expect(Math.round(back.width)).toBe(Math.round(before.width));
      expect(Math.round(back.height)).toBe(Math.round(before.height));
      // The selection survives (its dossier may be a closed drawer, so read the DOM, not roles).
      await expect(page.locator("#dossier-panel h2").first()).toHaveText(/perm/i);
    });
  }

  for (const [name, size] of SIZES) {
    test(`${name}: the tools lead to Compare, as home and the country pages do`, async ({ app, page }) => {
      await page.setViewportSize(size);
      await app.open();
      await openTools(app, page);
      const link = page.locator("#theatre-tools").getByRole("link", { name: "Compare systems" });
      await expect(link).toBeVisible();
      await expect(link).toHaveAttribute("href", "?compare=");
      await link.click();
      await expect(page).toHaveURL(/\?compare=$/);
      await expect(page.getByRole("heading", { name: "Compare systems" })).toBeVisible();
      await page.goBack();
      await expect(page.locator(".theatre-bar")).toBeVisible();
    });
  }

  test("phone: the tools fold behind one toggle and still open their panels", async ({ app, page }) => {
    await page.setViewportSize(PHONE);
    await app.open();
    const toggle = page.locator(".tb-tools-toggle");
    await expect(toggle).toBeVisible();
    await expect(app.button(/^data quality$/i)).toBeHidden();
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await app.button(/^data quality$/i).click();
    await expect(page.getByRole("dialog", { name: /evidence inspector/i })).toBeVisible();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  for (const [name, size] of SIZES) {
    test(`${name}: in briefing the frame is not drawn over map controls, the legend or the scrubber`, async ({ app, page }) => {
      await page.setViewportSize(size);
      await clockAt(page);
      await app.open();
      const snap = await payload(page, "snapshot.json");
      await openTools(app, page);
      await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Briefing & export" }).click();
      await expect(page.locator(".briefing-frame")).toBeVisible();
      await expect(page.locator(".brief-value")).toHaveText(Number(snap.esdi).toFixed(1));
      await expect(page.locator(".camera-controls")).toBeHidden();
      await expect(page.locator(".drawer-toggles").first()).toBeHidden();
      // The frame shows the scope note, so the map's duplicate is hidden — but every caveat stays.
      await expect(page.locator(".map-scope-note")).toBeHidden();
      // Not the first caveat: a build more than a day old leads the footer with its staleness
      // notice, and this check failed on CI whenever the daily refresh had missed a day (1136acb).
      await expect(page.locator(".brief-caveat").filter({ hasText: "not measured capacity loss" })).toBeVisible();
      await expect(page.locator(".brief-foot")).toContainText("Crimea is internationally recognised");
      const legend = (await page.locator(".map-legend").boundingBox())!;
      const foot = (await page.locator(".brief-foot").boundingBox())!;
      expect(overlap(legend, foot), "the footer caveats sit on the legend").toBe(false);
      const controls = (await page.locator(".brief-controls").boundingBox())!;
      const scrub = (await page.locator(".timeline input.scrub").boundingBox())!;
      expect(overlap(controls, scrub), "the briefing controls cover the scrubber").toBe(false);
      // Untick the scope note: the map's own scope note (with the Crimea statement) comes back.
      await app.button("Export options").click();
      await page.getByRole("checkbox", { name: "Scope note" }).uncheck();
      await expect(page.locator(".map-scope-note")).toBeVisible();
    });
  }

  // Iteration 24 red team (AN-04): the headline left the ribbon without either honesty ratio. The
  // frame now carries both beside the value, and the zoom buttons move below the line, in the
  // wide fallback font too.
  for (const wide of [false, true]) {
    test(`desktop${wide ? ", wide font" : ""}: the briefing frame carries both honesty ratios beside the value, clear of the zoom buttons`, async ({ app, page }) => {
      await page.setViewportSize(DESKTOP);
      await app.open();
      if (wide) await page.addStyleTag({ content: WIDE_FONT });
      const snap = await payload(page, "snapshot.json");
      const c = snap.coverage;
      const ratio = `${c.enumerated_in_this_dataset} / ${c.reported_total_strikes} (${Math.round(c.coverage_ratio * 100)}%)`;
      const quantified = `${snap.incidents_with_quantified_capacity} of ${snap.incident_total} events`;
      await openTools(app, page);
      await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Briefing & export" }).click();
      const known = page.locator(".brief-head .brief-known");
      await expect(known).toContainText(ratio);
      await expect(known).toContainText(quantified);
      const zoom = (await page.locator(".maplibregl-ctrl-group").first().boundingBox())!;
      expect(overlap(zoom, (await known.boundingBox())!), "the zoom buttons sit on the coverage line").toBe(false);
      // Not an Include option: with the title off the line stays.
      await app.button("Export options").click();
      await page.getByRole("checkbox", { name: "Title and headline" }).uncheck();
      await expect(page.locator(".brief-known-solo")).toContainText(ratio);
      await expect(page.locator(".brief-known-solo")).toContainText(quantified);
    });
  }

  // The legend sat at a fixed 72 px at the top right; the coverage line runs to 72ch from the left,
  // and between about 640 and 820 px (font-dependent) the legend covered its end: the after-window
  // count and capacity quantified, the clause no Include switch may drop. 1600 is the control.
  // The iteration-24 release then failed on CI at 700x900 (CI's own font is the wide one) and at
  // 1024x768 in the wide font: the footer caveats sat on the legend. Each size now runs in both
  // fonts, from a phone to the widest desktop, and the legend must still be there: stepping aside
  // is its last resort for a map with no room left, never the way a common size passes.
  // The post-release red team then found it stepped aside at the commonest laptop viewports, all
  // shorter than any size here (1366x657, 1536x730, 1280x593), and at 800x600 the footer ran off the
  // screen under the buttons, which also sat on the map attribution at every size. Those sizes are
  // here now, the page may scroll where the frame needs more map than the screen has, and nothing
  // may draw on the attribution or the caveat.
  const BRIEF_SIZES = [[390, 844], [641, 900], [700, 900], [768, 1024], [800, 600], [820, 900], [1024, 768],
    [1280, 593], [1280, 800], [1366, 657], [1536, 730], [1600, 900]] as const;
  for (const [w, h] of BRIEF_SIZES) {
    for (const wide of [false, true]) {
      test(`${w}x${h}${wide ? ", wide font" : ""}: the briefing legend sits clear of the coverage line and the footer, title on and off`, async ({ app, page }) => {
        await page.setViewportSize({ width: w, height: h });
        await clockAt(page);
        await app.open();
        if (wide) await page.addStyleTag({ content: WIDE_FONT });
        await openTools(app, page);
        await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Briefing & export" }).click();
        const legend = page.locator(".map-legend");
        const foot = page.locator(".brief-foot");
        for (const sel of [".brief-head .brief-known", ".brief-known-solo"]) {
          if (sel === ".brief-known-solo") {
            await app.button("Export options").click();
            await page.getByRole("checkbox", { name: "Title and headline" }).uncheck();
            await app.button("Export options").click();
          }
          await expect(legend).toBeVisible();
          // On a phone the coverage line is hidden by design (the ribbon right above shows both ratios).
          if (w > 640) {
            const known = page.locator(sel);
            await expect(known).toBeVisible();
            // The variable is set from a ResizeObserver, a frame after the line lays out. Its text, not
            // its box: the legend may sit beside a short last line, under the headline value.
            await expect.poll(async () => legendOnText(page, sel), { message: `the legend sits on ${sel}` }).toBe(false);
          }
          await expect.poll(async () => overlap((await legend.boundingBox())!, (await foot.boundingBox())!),
            { message: "the footer caveats sit on the legend" }).toBe(false);
          // Nothing the frame must carry gave way to make room.
          await showBriefingFoot(page);
          await expect(foot.locator(".brief-caveat").filter({ hasText: "not measured capacity loss" })).toBeVisible();
          await expect(foot).toContainText("Crimea is internationally recognised");
          await expect(foot.locator(".brief-sources")).toBeVisible();
          await expect(page.locator(".maplibregl-ctrl-attrib")).toBeVisible();
          const f = (await foot.boundingBox())!;
          expect(f.y + f.height, "the footer runs off the screen").toBeLessThanOrEqual(h + 1);
          const frame = (await page.locator(".briefing-frame").boundingBox())!;
          expect(frame.height, "the frame is taller than the screen").toBeLessThanOrEqual(h);
          // Visible is not uncovered: the buttons sat on the attribution at every size, and on the
          // caveat at 800x600, while toBeVisible() passed.
          await expect.poll(async () => coveredBy(page, ATTRIB), { message: "something draws on the map attribution" }).toEqual([]);
          await expect.poll(async () => coveredBy(page, ".brief-caveat", "not measured capacity loss"),
            { message: "something draws on the caveat" }).toEqual([]);
          await expect.poll(async () => coveredBy(page, ".brief-sources"), { message: "something draws on the source line" }).toEqual([]);
          // Briefing trims the header's gloss and peak row; the change chip, one long line, then ran
          // through the ratios' text beside it until it was allowed to wrap.
          const chip = await page.locator(".theatre-ribbon .build-delta").boundingBox();
          if (chip) expect(overlap(chip, (await page.locator(".theatre-ribbon .known-block").boundingBox())!),
            "the change chip runs into the coverage ratios").toBe(false);
        }
      });
    }
  }

  // A build three days old: the page gains its NOT CURRENT banner and the footer leads with the
  // same notice, two lines more at 1024 px. Where that leaves too little map for the legend's colour
  // scale, the page scrolls (it used to make the legend step aside): the legend stays, never under
  // the caveats, and nothing in the footer gives way to it.
  for (const [w, h] of [[390, 844], [700, 900], [1024, 768], [1366, 657]] as const) {
    test(`${w}x${h}, wide font, a stale build: the footer leads with the notice and the legend never sits on it`, async ({ app, page }) => {
      await page.setViewportSize({ width: w, height: h });
      await clockAt(page, 3);
      await app.open();
      await page.addStyleTag({ content: WIDE_FONT });
      await openTools(app, page);
      await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Briefing & export" }).click();
      const foot = page.locator(".brief-foot");
      await expect(foot.locator(".brief-caveat").first()).toContainText("NOT CURRENT");
      const legend = page.locator(".map-legend");
      await expect.poll(async () => {
        const l = await legend.boundingBox();
        return l === null ? "stepped aside" : overlap(l, (await foot.boundingBox())!) ? "on the caveats" : "clear";
      }, { message: "the footer caveats sit on the legend, or the legend stepped aside" }).toBe("clear");
      await showBriefingFoot(page);
      await expect(foot.locator(".brief-caveat").filter({ hasText: "not measured capacity loss" })).toBeVisible();
      await expect(foot.locator(".brief-sources")).toBeVisible();
      await expect.poll(async () => coveredBy(page, ".brief-caveat", "NOT CURRENT"),
        { message: "something draws on the staleness notice" }).toEqual([]);
      await expect.poll(async () => coveredBy(page, ".brief-caveat", "not measured capacity loss"),
        { message: "something draws on the caveat" }).toEqual([]);
    });
  }
});

// The release of iteration 21 passed every layout cap here and failed three of them on CI, whose
// Linux runner has none of the stack's fonts and falls back to a wider one (DejaVu Sans). Verdana
// has DejaVu's widths and is on Windows; where it is absent the rule falls back to the system sans,
// which on Linux is DejaVu itself. Either way the header is measured in a wide font.
// The monospace stack falls back too, to DejaVu Sans Mono, whose characters are 0.6 em wide against
// Consolas's 0.55: the header's figures and eyebrows grew by 21 px at 1024x768, enough to put the
// footer caveats on the legend on CI and nowhere here (iteration-24 release). Courier New has DejaVu
// Sans Mono's advance and is on Windows, so the mono stack is widened the same way.
const WIDE_FONT = ":root { --sans: Verdana, 'DejaVu Sans', sans-serif !important;"
  + " --mono: 'DejaVu Sans Mono', 'Courier New', monospace !important; }";

test.describe("the layout holds in a wide fallback font", () => {
  for (const [w, h] of [[1024, 768], [390, 844]] as const) {
    test(`at ${w}x${h} the header stays under its cap`, async ({ app, page }) => {
      await page.setViewportSize({ width: w, height: h });
      await app.open();
      await page.addStyleTag({ content: WIDE_FONT });
      const height = await page.evaluate(() => document.querySelector(".theatre-ribbon")!.getBoundingClientRect().height);
      expect(height).toBeLessThan(await headerCap(page, h));
    });
  }

  test("phone briefing keeps the footer caveats off the legend", async ({ app, page }) => {
    await page.setViewportSize(PHONE);
    await clockAt(page);
    await app.open();
    await page.addStyleTag({ content: WIDE_FONT });
    await openTools(app, page);
    await page.getByRole("group", { name: "View" }).getByRole("button", { name: "Briefing & export" }).click();
    await expect(page.locator(".briefing-frame")).toBeVisible();
    await expect(page.locator(".brief-foot")).toContainText("Crimea is internationally recognised");
    const legend = (await page.locator(".map-legend").boundingBox())!;
    const foot = (await page.locator(".brief-foot").boundingBox())!;
    expect(overlap(legend, foot), "the footer caveats sit on the legend").toBe(false);
  });
});

test.describe("phone map overlays", () => {
  test("the legend and the attribution no longer cover each other, and both open on demand", async ({ app, page }) => {
    await page.setViewportSize(PHONE);
    await app.open();
    const attrib = page.locator(".maplibregl-ctrl-attrib");
    await expect(attrib).not.toHaveClass(/maplibregl-compact-show/);
    const legend = (await page.locator(".map-legend").boundingBox())!;
    const attribBox = (await attrib.boundingBox())!;
    expect(overlap(legend, attribBox)).toBe(false);
    await expect(page.locator(".map-legend")).toContainText("Crimea");
    await page.getByRole("button", { name: "All keys" }).click();
    await expect(page.locator(".map-legend")).toContainText("Recorded events");
    await page.locator(".maplibregl-ctrl-attrib-button").click();
    await expect(attrib).toContainText("Natural Earth");
    // The presets and the scope note no longer sit on each other.
    const presets = (await page.locator(".camera-controls").boundingBox())!;
    const scope = (await page.locator(".map-scope-note").boundingBox())!;
    expect(overlap(presets, scope)).toBe(false);
  });
});

test.describe("dossier tabs at 1440 (production report)", () => {
  test("clicking each tab switches it and never slides the app sideways", async ({ app, page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await app.open();
    // The mechanism: a scroll into the CLOSED drawer used to move #root ~400px left, hiding the
    // filters rail and the system picker. Forced here directly, before any click.
    const forced = await page.evaluate(() => {
      document.querySelector("#dossier-panel [role=tab]:last-child")!.scrollIntoView();
      (document.getElementById("root") as HTMLElement).scrollLeft = 400;
      return [...document.querySelectorAll("html, body, #root, .shell")].map((e) => e.scrollLeft);
    });
    expect(forced).toEqual([0, 0, 0, 0]);
    await expect(page.locator("#dossier-panel")).toHaveCSS("visibility", "hidden");

    await page.locator('.drawer-btn[aria-controls="dossier-panel"]').click();
    await expect(page.locator("#dossier-panel")).toHaveClass(/drawer-open/);
    const tabs = page.locator("#dossier-panel [role=tab]");
    const n = await tabs.count();
    let clicked = 0;
    for (let i = 0; i < n; i++) {
      const tab = tabs.nth(i);
      await tab.scrollIntoViewIfNeeded();
      const b = (await tab.boundingBox())!;
      await page.mouse.click(b.x + Math.min(10, b.width / 2), b.y + b.height / 2);
      await expect(tab).toHaveAttribute("aria-selected", "true");
      const s = await page.evaluate(() => ({
        lefts: [...document.querySelectorAll("html, body, #root, .shell")].map((e) => e.scrollLeft),
        select: document.querySelector(".sys-switch select")!.getBoundingClientRect().left,
      }));
      expect(s.lefts).toEqual([0, 0, 0, 0]);
      expect(s.select).toBeGreaterThanOrEqual(0);
      clicked++;
    }
    expect(clicked).toBeGreaterThan(3);
  });
});

test.describe("withheld facility status (active campaign)", () => {
  test("a withheld row says only \"Status withheld\" — no modelled status chip, age or horizon", async ({ app, page }) => {
    await app.open();
    type Live = { asset_id: string; region_code: string | null; recovery: { publication_note?: string } };
    type Inc = { asset_id: string; region_code: string | null; date: string };
    const snap = await payload(page, "snapshot.json");
    const incidents: Inc[] = await payload(page, "incidents.json");
    const isWithheld = (d: Live) => (d.recovery.publication_note ?? "").startsWith("Current facility status withheld");
    const withheld: Live[] = snap.live_disruptions.filter(isWithheld);
    expect(withheld.length, "the build carries no withheld record to test against").toBeGreaterThan(0);

    // Open the region of a withheld facility, so its Recent list must contain withheld rows,
    // and work out from the payload exactly how many (the list is that region's ten latest).
    const region = withheld[0].region_code!;
    const byAsset = new Map<string, Live>(snap.live_disruptions.map((d: Live) => [d.asset_id, d]));
    const expected = incidents
      .filter((i) => i.region_code === region && i.date <= snap.as_of)
      .sort((a, b) => b.date.localeCompare(a.date)).slice(0, 10)
      .filter((i) => { const d = byAsset.get(i.asset_id); return d && isWithheld(d); }).length;
    expect(expected).toBeGreaterThan(0);

    await app.open(`?sys=ru&r=${region}`);
    await page.locator("#dossier-panel").getByRole("tab", { name: /recent/i }).click();
    const rows = page.locator("#dossier-panel .rc").filter({ has: page.locator(".withheld-status") });
    await expect(rows).toHaveCount(expected);
    for (let i = 0; i < expected; i++) {
      const row = rows.nth(i);
      await expect(row.locator(".withheld-status summary")).toHaveText("Status withheld");
      await expect(row.locator(".rc-recovery .ev")).toHaveCount(0);
      await expect(row).not.toContainText(/impaired \d+ d|modelled horizon|est\. ~|Impaired/);
    }
    // The plain meaning is one tap away.
    await rows.first().locator("summary").click();
    await expect(rows.first()).toContainText("does not publish the current condition");
  });

  test("Recent summaries read as sentences: \"an oil refinery\", never \"a oil\" or \"pipeline oil\"", async ({ app, page }) => {
    await app.open();
    await page.locator("#dossier-panel").getByRole("tab", { name: /recent/i }).click();
    const summaries = await page.locator("#dossier-panel .rc-summary").allTextContents();
    expect(summaries.length).toBeGreaterThan(0);
    for (const s of summaries) {
      expect(s).not.toMatch(/\ba [aeiou]/i);
      expect(s).not.toMatch(/pipeline oil|pipeline gas/i);
    }
  });
});

test.describe("recovery figures say what is known, and whose they are", () => {
  type Live = {
    asset_id: string; name: string; region_code: string | null;
    recovery: { scoring_evidence_kind: string; resolved: boolean; recovery_status: string; estimate_days: unknown };
  };
  // Any released recovery report, whatever drives the scoring (iteration 24 red team, RE-06): a
  // substantially restored facility scored on the modelled horizon used to be left off.
  const withEvidence = (d: Live) => d.recovery.scoring_evidence_kind !== "modelled" || d.recovery.resolved
    || d.recovery.estimate_days != null
    || (d.recovery.recovery_status != null && d.recovery.recovery_status !== "impaired" && d.recovery.recovery_status !== "unknown");

  test("a selected region's Recovery tab labels the pooled figures as area-wide and lists only that region's facilities", async ({ app, page }) => {
    await app.open();
    const snap = await payload(page, "snapshot.json");
    const live: Live[] = snap.live_disruptions;
    const listed = live.filter(withEvidence);
    // The defect needs facilities from more than one region in the area-wide list to show.
    const regionsListed = new Set(listed.map((d) => d.region_code));
    expect(regionsListed.size, "the build lists recovery evidence from one region only").toBeGreaterThan(1);
    // Samara, the region the first-time-user review used, when it has a reported disruption;
    // otherwise any region with one.
    const regions = Object.values(snap.regions) as { code: string; name: string; unresolved_count: number }[];
    const region = regions.find((r) => r.code === "RU-SAM" && r.unresolved_count > 0)
      ?? regions.find((r) => r.unresolved_count > 0)!;
    expect(region).toBeTruthy();
    const mine = listed.filter((d) => d.region_code === region.code).slice(0, 20);
    const other = listed.find((d) => d.region_code !== region.code)!;

    await app.open(`?sys=ru&r=${region.code}`);
    const panel = page.locator("#dossier-panel");
    await expect(panel.locator(".section-head h2").first()).toHaveText(region.name);
    // The tab's count is the whole area's, so it is not shown beside a region's own counts.
    await expect(panel.getByRole("tab", { name: /recovery/i }).locator(".badge")).toHaveCount(0);
    await panel.getByRole("tab", { name: /recovery/i }).click();
    const scope = panel.locator(".recovery-scope");
    await expect(scope).toContainText("whole monitored area");
    await expect(scope).toContainText(`not filtered to ${region.name}`);
    await expect(panel).toContainText(`Only the facility list at the end is limited to ${region.name}`);

    const rows = panel.locator(".recovery-facilities .event");
    await expect(rows).toHaveCount(mine.length);
    for (let i = 0; i < mine.length; i++) await expect(rows.nth(i)).toContainText(region.name);
    // The facility that the old, unfiltered list showed under this region's header.
    await expect(panel.locator(".recovery-facilities")).not.toContainText(other.name);
    if (mine.length === 0) {
      await expect(panel.locator(".recovery-facilities")).toContainText(`No facility in ${region.name} has published recovery evidence`);
    }

    // Clearing the selection brings back the area-wide list, with no region caveat.
    await panel.getByRole("button", { name: "clear selection" }).click();
    await panel.getByRole("tab", { name: /recovery/i }).click();
    await expect(panel.locator(".recovery-scope")).not.toContainText("not filtered");
    await expect(panel.locator(".recovery-facilities .event")).toHaveCount(Math.min(20, listed.length));
  });

  test("no recovery figure reads as a facility that is down now; the delay comes from the payload", async ({ app, page }) => {
    await app.open();
    const snap = await payload(page, "snapshot.json");
    const days: number = snap.campaign_policy.evidence_embargo_days;
    expect(days).toBeGreaterThan(0);
    const panel = page.locator("#dossier-panel");
    const banned = /awaiting reconstitution|Median impairment age|latest build|Counted, never named|ready · no figures yet|Unresolved disruptions/;

    await panel.getByRole("tab", { name: /recovery/i }).click();
    await expect(panel).toContainText("Still in the index, no full-restoration report by the cut-off");
    await expect(panel).toContainText(`only once it is ${days} days old`);
    await expect(panel).toContainText("not a list of facilities that are down now");
    await expect(panel).not.toContainText(banned);

    await panel.getByRole("tab", { name: /repair burden/i }).click();
    await expect(panel).toContainText("Median days since disruption, no report");
    await expect(panel).toContainText("Economic figures not yet available");
    await expect(panel).toContainText("no sourced figure yet");
    await expect(panel).not.toContainText(banned);

    await panel.getByRole("tab", { name: /rankings/i }).click();
    await expect(panel).not.toContainText(/impaired, but no capacity figure/);
    await panel.locator(".ranking-picker select").selectOption({ label: "Still in the index, no full-restoration report by the cut-off" });
    await expect(panel.locator(".ranking-desc")).toContainText(`only once it is ${days} days old`);
    await panel.getByRole("button", { name: "Time since disruption ›" }).click();
    await expect(panel.locator(".burden-table")).toContainText("Days since, median");
    await expect(panel).not.toContainText(banned);

    await panel.getByRole("tab", { name: /recent/i }).click();
    await expect(panel).not.toContainText("generated deterministically");
    await expect(page.getByRole("button", { name: "Whole area" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Full AOI" })).toHaveCount(0);
  });
});

test.describe("methodology reads cleanly", () => {
  test("a five-line summary comes first, and the spliced sentence is gone", async ({ app, page }) => {
    await app.open();
    await app.button(/methodology & caveats/i).click();
    const dlg = page.getByRole("dialog", { name: /methodology and caveats/i });
    const summary = dlg.locator(".method-summary li");
    await expect(summary).toHaveCount(5);
    await expect(dlg).not.toContainText(".,");
    await expect(dlg).not.toContainText(/\d{4}-\d{2}-\d{2}/);
  });
});

// ---------------- Iteration 24 production UX red team (UX-06 theatre part, UX-07, UX-09, UX-10) ----------------

test.describe("the headline's qualifiers reach a phone (UX-07)", () => {
  for (const wide of [false, true]) {
    test(`390 px${wide ? " in a wide font" : ""}: the peak keeps "(reconstructed)" and its date, and the header stays under its cap`, async ({ app, page }) => {
      await page.setViewportSize(PHONE);
      await app.open();
      if (wide) await page.addStyleTag({ content: WIDE_FONT });
      const peak = page.locator(".peak-btn");
      await expect(peak).toBeVisible();
      await expect(peak).toHaveText(/^weekly peak \(reconstructed\) \d+\.\d \(\d{1,2} \w{3} \d{4}\)$/);
      within(await peak.boundingBox(), PHONE.width, PHONE.height);
      const height = await page.evaluate(() => document.querySelector(".theatre-ribbon")!.getBoundingClientRect().height);
      expect(height).toBeLessThan(await headerCap(page, PHONE.height));
    });
  }

  test("phone: a tap opens the peak's explanation and the headline's assumption as text", async ({ app, page }) => {
    await page.setViewportSize(PHONE);
    await app.open();
    const note = page.locator("#hl-note");
    await expect(note).toBeHidden();
    const peak = page.locator(".peak-btn");
    await peak.click();
    await expect(peak).toHaveAttribute("aria-expanded", "true");
    await expect(note).toBeVisible();
    await expect(note).toContainText("not a value the site published on that date");
    within(await note.boundingBox(), PHONE.width, PHONE.height);
    // The value opens the assumption in the same place; one note at a time.
    const value = page.getByRole("button", { name: /key assumption behind the index/i });
    await value.click();
    await expect(peak).toHaveAttribute("aria-expanded", "false");
    await expect(value).toHaveAttribute("aria-expanded", "true");
    await expect(note).toContainText("modelled half-life");
    await expect(note).toContainText("not a reported repair time");
    await expect(note).not.toContainText("not a value the site published");
    await expect(note.getByRole("link", { name: /learn more/i })).toHaveAttribute("href", "?view=help#g-recovery-horizon");
    await value.click();
    await expect(note).toBeHidden();
  });
});

/** The served ledger and coverage the AN-01 and AN-03 findings describe, staged over whatever this
 *  build serves: 47 citation corrections beside a moved index, and a headline resting 95% on events
 *  after the benchmark's window. The committed payload may predate those fields. */
async function stageAn01An03(page: Page) {
  await page.route("**/data/snapshot.json", async (r) => {
    const res = await r.fetch();
    const j = await res.json();
    j.coverage = {
      ...j.coverage,
      headline_after_window: { share: 0.95, window_end: "2026-06-30", index_points_after: 4.68,
        index_points_within: 0.23, index_points_unmatched: 0 },
      newest_event_date: "2026-10-10",
    };
    await r.fulfill({ response: res, json: j });
  });
  await page.route("**/data/build_changes.json", async (r) => {
    const res = await r.fetch();
    const j = await res.json();
    Object.assign(j, { time_progression_only: false, change_count: 47, esdi_before: 5.0, esdi_after: 4.92,
      esdi_delta: -0.08, changes_enter_index: false });
    await r.fulfill({ response: res, json: j });
  });
}

test.describe("a phone's first screen says what the desktop's does (iteration 24 red team, AN-01 and AN-03 fix round)", () => {
  for (const wide of [false, true]) {
    test(`390 px${wide ? " in a wide font" : ""}: the chip says the changes do not enter the index, the unbenchmarked share is on screen, and the header stays under its cap`, async ({ app, page }) => {
      await page.setViewportSize(PHONE);
      await stageAn01An03(page);
      await app.open();
      if (wide) await page.addStyleTag({ content: WIDE_FONT });
      // AN-01: the visible chip, not only its accessible name, says none of the changes enters the
      // index and the movement is not separated from time decay.
      const chip = page.locator(".build-delta");
      await expect(chip).toBeVisible();
      const chipText = (await chip.innerText()).toLowerCase();
      expect(chipText).toContain("47 changes");
      expect(chipText).toContain("none entering the index");
      expect(chipText).toContain("not separated from time decay");
      await expect(chip.locator(".bd-qualifier")).toBeVisible();
      within(await chip.boundingBox(), PHONE.width, PHONE.height);
      // AN-03: the share, the window's end and the newest event are on the first screen, the share
      // at the coverage ratios' weight.
      const known = page.getByRole("region", { name: "How much is known" });
      const third = known.locator(".known-unbenchmarked");
      await expect(third.locator(".known-num")).toBeVisible();
      await expect(third.locator(".known-num")).toHaveText("95%");
      const label = third.locator(".known-label");
      await expect(label).toBeVisible();
      await expect(label).toContainText("after 30 Jun 2026");
      await expect(label).toContainText("not benchmarked");
      await expect(label).toContainText("newest event 10 Oct 2026");
      within(await third.boundingBox(), PHONE.width, PHONE.height);
      const sizes = await known.locator(".known-num").evaluateAll((els) => els.map((e) => getComputedStyle(e).fontSize));
      expect(new Set(sizes).size, "the share is at another weight than the ratios").toBe(1);
      // Both ratios keep their figures.
      await expect(known.locator(".known-num").first()).toBeVisible();
      await expect(known.locator(".known-num").last()).toBeVisible();
      const m = await page.evaluate(() => {
        const r = document.querySelector(".theatre-ribbon") as HTMLElement;
        const clipped = [...r.querySelectorAll<HTMLElement>("*")].filter((e) =>
          e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== "visible"
          && e.tagName !== "SELECT" && e.clientWidth > 1).map((e) => e.className);
        return { clipped, height: r.getBoundingClientRect().height, page: document.documentElement.scrollWidth - innerWidth };
      });
      expect(m.clipped, "an element in the header scrolls or clips sideways").toEqual([]);
      expect(m.page).toBeLessThanOrEqual(1);
      // Both lines are on screen here, so the cap carries both allowances; each is bounded there.
      const cap = await headerCap(page, PHONE.height);
      expect(cap).toBeGreaterThan(PHONE.height * 0.31);
      expect(m.height).toBeLessThan(cap);
    });
  }
});

test.describe("an index movement is not coloured as good or bad news (UX-09)", () => {
  test("the change since the last build is drawn in the neutral text colour", async ({ app, page }) => {
    await app.open();
    const delta = page.locator(".build-delta .delta-value");
    test.skip(await delta.count() === 0, "this build has no previous build to compare with");
    const [deltaColor, textColor] = await page.evaluate(() => [
      getComputedStyle(document.querySelector(".build-delta .delta-value")!).color,
      getComputedStyle(document.querySelector(".tb-here")!).color,
    ]);
    expect(deltaColor).toBe(textColor);
    expect(deltaColor).not.toBe("rgb(62, 207, 142)");
    // The ledger it opens says the same thing the same way.
    await page.locator(".build-delta").click();
    const ledger = page.getByRole("dialog", { name: /evidence inspector/i }).locator(".ledger-head .delta");
    expect(await ledger.evaluate((e) => getComputedStyle(e).color)).toBe(textColor);
  });
});

test.describe("the recovery assumption can be found and says what it is (UX-10)", () => {
  for (const q of ["recovery horizon", "half-life", "horizon"]) {
    test(`site search for "${q}" finds the glossary entry`, async ({ app, page }) => {
      await app.open("");
      const box = page.getByRole("combobox", { name: /Search systems/ }).first();
      await box.fill(q);
      const option = page.getByRole("option", { name: /Recovery horizon and half-life/ });
      await expect(option).toBeVisible();
      await option.click();
      await expect(page).toHaveURL(/\?view=help#g-recovery-horizon$/);
      await expect(page.locator(".help-term").filter({ has: page.locator("#g-recovery-horizon") }))
        .toContainText("not a reported repair time");
    });
  }

  test("\"Why this number?\" names a half-life, never a repair time", async ({ app, page }) => {
    await app.open();
    await page.getByRole("region", { name: "Headline" }).getByRole("button", { name: /why this number/i }).click();
    const block = page.getByRole("dialog", { name: /evidence inspector/i }).locator(".horizon-sensitivity");
    await expect(block).toContainText("modelled half-life");
    await expect(block).toContainText("not a reported repair time");
    await expect(block).not.toContainText(/days for a refinery\)/);
  });
});

test.describe("sharing the theatre (UX-06)", () => {
  test("desktop: the open panel's own copy link copies an address that reopens \"Why this number?\"", async ({ app, page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await app.open();
    expect(new URL(page.url()).searchParams.get("why")).toBeNull();
    const why = page.getByRole("region", { name: "Headline" }).getByRole("button", { name: /why this number/i });
    await why.click();
    const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
    await expect(dlg).toBeVisible();
    await expect.poll(() => new URL(page.url()).searchParams.get("why")).toBe("index");

    // The panel is modal: the bar's Copy view link is behind its scrim, so the panel carries its own.
    const copy = dlg.getByRole("button", { name: "Copy link to this panel" });
    await expect(copy).toBeVisible();
    await copy.click();
    await expect(dlg.getByRole("status")).toHaveText("Link to this panel copied.");
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(new URL(copied).searchParams.get("why")).toBe("index");
    expect(shareable(copied)).toEqual(shareable(page.url()));
    // The confirmation floats: the panel's head does not grow and the breadcrumb is not squeezed.
    const msg = (await dlg.getByRole("status").boundingBox())!;
    within(msg, 1600, 900);

    // Drilling in keeps the address at the place the panel was opened from, and the copy says so.
    await dlg.locator(".contrib-row").first().click();
    expect(new URL(page.url()).searchParams.get("why")).toBe("index");
    await copy.click();
    await expect(dlg.getByRole("status")).toHaveText("Link copied. It reopens this panel at its first step.");
    expect(new URL(await page.evaluate(() => navigator.clipboard.readText())).searchParams.get("why")).toBe("index");
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    await expect(dlg).toBeHidden();
    await expect.poll(() => new URL(page.url()).searchParams.get("why")).toBeNull();

    // The copied address, opened fresh, reopens the panel on the headline.
    await page.goto(copied.replace(/^https?:\/\/[^/]+/, ""));
    await app.mapIdle();
    await expect(page.getByRole("dialog", { name: /evidence inspector/i })).toContainText(/The headline reads \d+\.\d/);
  });

  test("desktop: Copy view link in the bar copies the view behind the panel, and the bar does not wrap", async ({ app, page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    // 1600 px: the tools sit inline and the bar only just fits on one row (theatre.css, 1700 px rule).
    await app.open();
    const bar = page.locator(".theatre-bar");
    const ribbon = page.locator(".theatre-ribbon");
    const [barBefore, ribbonBefore] = [(await bar.boundingBox())!.height, (await ribbon.boundingBox())!.height];
    const copy = page.locator("#theatre-tools").getByRole("button", { name: "Copy view link" });
    await expect(copy).toBeVisible();
    await copy.click();
    const status = page.locator("#theatre-tools").getByRole("status");
    await expect(status).toHaveText("Link to this view copied.");
    // An inline confirmation wrapped the bar to a second row for five seconds (39 -> 70 px) and
    // resized the map twice per copy (review of iteration 24).
    expect((await bar.boundingBox())!.height).toBe(barBefore);
    expect((await ribbon.boundingBox())!.height).toBe(ribbonBefore);
    within(await status.boundingBox(), 1600, 900);
    // The camera can reach the address a moment after the map settles (shareable() says why), so
    // it is left out of the comparison; everything else must be the address bar's.
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(shareable(copied)).toEqual(shareable(page.url()));
    expect(new URL(copied).searchParams.get("why")).toBeNull();
    // Opening the panel while the confirmation shows puts the panel over it, not under it.
    const at = (await status.boundingBox())!;
    await page.getByRole("region", { name: "Headline" }).getByRole("button", { name: /why this number/i }).click();
    await expect(page.getByRole("dialog", { name: /evidence inspector/i })).toBeVisible();
    await expect(status).toHaveText("Link to this view copied.");
    const top = await page.evaluate(([x, y]) => {
      const el = document.elementFromPoint(x, y);
      return el ? (el.closest(".inspector, .inspector-scrim, .copy-link-msg")?.className ?? el.className) : null;
    }, [at.x + at.width / 2, at.y + at.height / 2]);
    expect(top).toMatch(/inspector/);
  });

  for (const width of [1440, 1536, 1600]) {
    test(`${width} px: the bar's Copy view link costs the bar no row, at rest or while it confirms`, async ({ app, page, context }) => {
      await context.grantPermissions(["clipboard-read", "clipboard-write"]);
      await page.setViewportSize({ width, height: 900 });
      await app.open();
      const barHeight = async () => (await page.locator(".theatre-bar").boundingBox())!.height;
      const atRest = await barHeight();
      await page.locator("#theatre-tools").getByRole("button", { name: "Copy view link" }).click();
      await expect(page.locator("#theatre-tools").getByRole("status")).toHaveText("Link to this view copied.");
      expect(await barHeight(), "the confirmation moved the bar").toBe(atRest);
      // Without the control the bar is no shorter: it took a second row at 1440-1535 px when added.
      await page.addStyleTag({ content: ".theatre-bar .copy-link { display: none !important; }" });
      expect(await barHeight(), "the control itself wraps the bar").toBe(atRest);
    });
  }

  // A panel opened straight on a facility or an event offers none (the address cannot hold it):
  // inspectorLink.test.ts covers that half, which no single click on this page reaches.
  test("a panel the address holds offers its own copy link: the headline and data quality", async ({ app, page }) => {
    await app.open("?sys=ru&why=index");
    const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
    await expect(dlg.getByRole("button", { name: "Copy link to this panel" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dlg).toBeHidden();
    // Data quality is carried; it is the second root the address can hold.
    await app.open("?sys=ru&why=quality");
    await expect(dlg.getByRole("button", { name: "Copy link to this panel" })).toBeVisible();
  });

  test("a link opens a past date's decomposition, a sector, and nothing for a name the build lacks", async ({ app, page }) => {
    await app.open("?sys=ru&d=2024-06-01&why=index");
    const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
    await expect(dlg).toContainText(/historical date/i);
    await page.keyboard.press("Escape");
    await expect.poll(() => new URL(page.url()).searchParams.get("why")).toBeNull();
    expect(new URL(page.url()).searchParams.get("d")).toBe("2024-06-01");

    await app.open("?sys=ru&why=sector:refining");
    await expect(dlg.locator(".inspector-crumb")).toContainText(/refining/i);
    await page.keyboard.press("Escape");

    await app.open("?sys=ru&why=sector:constructor");
    await expect(dlg).toHaveCount(0);
    expect(new URL(page.url()).searchParams.get("why")).toBeNull();
  });

  test("phone: Copy view link is in Tools, at the touch size, and announces the copy", async ({ app, page }) => {
    await page.setViewportSize(PHONE);
    await app.open();
    await openTools(app, page);
    const copy = page.locator("#theatre-tools").getByRole("button", { name: "Copy view link" });
    await expect(copy).toBeVisible();
    expect((await copy.boundingBox())!.height).toBeGreaterThanOrEqual(43.5);
    await copy.click();
    await expect(page.getByRole("status").filter({ hasText: /Link to this view copied|address bar/ })).toBeVisible();
  });

  for (const wide of [false, true]) {
    test(`phone${wide ? " in a wide font" : ""}: an open "Why this number?" can be shared from the panel itself`, async ({ app, page, context }) => {
      await context.grantPermissions(["clipboard-read", "clipboard-write"]);
      await page.setViewportSize(PHONE);
      await app.open();
      if (wide) await page.addStyleTag({ content: WIDE_FONT });
      await page.getByRole("region", { name: "Headline" }).getByRole("button", { name: /why this number/i }).click();
      const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
      const copy = dlg.getByRole("button", { name: "Copy link to this panel" });
      await expect(copy).toBeVisible();
      within(await copy.boundingBox(), PHONE.width, PHONE.height);
      await copy.click();
      const status = dlg.getByRole("status");
      await expect(status).toHaveText(/Link to this panel copied|address bar/);
      within(await status.boundingBox(), PHONE.width, PHONE.height);
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      expect(new URL(copied).searchParams.get("why")).toBe("index");
      // The head's controls stay on the screen beside the breadcrumb, at the touch size.
      for (const b of [copy, dlg.getByRole("button", { name: "close", exact: true })]) {
        const box = (await b.boundingBox())!;
        within(box, PHONE.width, PHONE.height);
        expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(43.5);
      }
    });
  }
});

test.describe("index movements are printed at the headline's one decimal (iteration 24 red team, UX-RT-06)", () => {
  // One decimal, or a movement too small for it said in words. Never "−0.08" or "−2.52".
  const ONE_DECIMAL = /^(?:[+−]\d+\.\d|±0\.0|(?:up|down) <0\.1)$/;

  test("the ribbon chip, the ledger and the dossier's changes", async ({ app, page }) => {
    await app.open();
    const chip = page.locator(".build-delta .delta-value");
    if (await chip.count()) {
      expect((await chip.innerText()).trim()).toMatch(ONE_DECIMAL);
      await page.locator(".build-delta").click();
      const ledger = page.getByRole("dialog", { name: /evidence inspector/i }).locator(".ledger-head .delta");
      expect((await ledger.innerText()).trim()).toMatch(ONE_DECIMAL);
      await page.keyboard.press("Escape");
    }
    const regional = await payload(page, "index_regional.json");
    const pick = (Object.entries(regional.regions) as [string, { esdi: number[] }][])
      .sort((a, b) => b[1].esdi[b[1].esdi.length - 1] - a[1].esdi[a[1].esdi.length - 1])[0][0];
    await app.open(`?sys=ru&r=${pick}`);
    const spark = page.locator(".dossier").getByText("90-day change").locator(".num");
    await expect(spark).toBeVisible();
    expect((await spark.innerText()).trim()).toMatch(ONE_DECIMAL);
    await page.locator(".dossier").getByRole("tab", { name: /what changed/i }).click();
    const windowChange = page.locator(".dossier .kv").filter({ hasText: "Change over the window" }).locator(".num");
    expect((await windowChange.innerText()).trim()).toMatch(ONE_DECIMAL);
  });
});

test.describe("a region's index change is not coloured as good or bad news (UX-09, dossier and tray)", () => {
  test("the dossier's 90-day change, its change over the window and the tray's 90-day change use the text colour", async ({ app, page }) => {
    await app.open();
    const regional = await payload(page, "index_regional.json");
    // The two regions whose index moved most over the last 13 weekly steps, so a sign colour
    // (orange for a rise, blue for a fall) would show if it came back. The tray needs two.
    const n = regional.dates.length;
    const moved = (Object.entries(regional.regions) as [string, { esdi: number[] }][])
      .map(([code, r]) => [code, r.esdi[n - 1] - r.esdi[Math.max(0, n - 14)]] as const)
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    test.skip(Math.abs(moved[1][1]) < 0.1, "fewer than two regions' indices moved in this build");
    const [pick, other] = [moved[0][0], moved[1][0]];
    await app.open(`?sys=ru&r=${pick}&cmp=${pick},${other}`);
    const text = await page.evaluate(() => getComputedStyle(document.querySelector(".tb-here")!).color);
    const spark = page.locator(".dossier").getByText("90-day change").locator(".num");
    await expect(spark).toBeVisible();
    expect(await spark.evaluate((e) => getComputedStyle(e).color)).toBe(text);
    const tray = page.locator(".compare-kv").filter({ hasText: "90-day change" }).locator(".num");
    await expect(tray).toHaveCount(2);
    for (const cell of await tray.all()) expect(await cell.evaluate((e) => getComputedStyle(e).color)).toBe(text);
    await page.locator(".dossier").getByRole("tab", { name: /what changed/i }).click();
    const windowChange = page.locator(".dossier .kv").filter({ hasText: "Change over the window" }).locator(".num");
    await expect(windowChange).toBeVisible();
    expect(await windowChange.evaluate((e) => getComputedStyle(e).color)).toBe(text);
  });
});
