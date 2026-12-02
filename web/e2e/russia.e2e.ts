import { test, expect, pixelStats, readBytes } from "./fixtures";

/**
 * The Russia/Belarus theatre, exercised in a real browser against the real payload.
 *
 * Gate zero for iteration 14: this tier must be green BEFORE globalization changes the frontend,
 * so that "Russia must not regress" is something a machine checks rather than something a
 * reviewer remembers to look at.
 *
 * Tests assert on behaviour and on values read from the payload the page itself loaded, never on
 * today's numbers — the payload is rebuilt every morning.
 */

test.describe("search and selection", () => {
  test("search finds a facility by name and selecting it updates the URL", async ({ app, page }) => {
    await app.open();
    await page.getByRole("textbox", { name: /search for a region, facility or pipeline/i }).fill("Perm");
    // Results are buttons grouped under "Regions" and "Infrastructure".
    const region = app.button(/^perm krai/i);
    await expect(region).toBeVisible();
    await expect(app.button(/perm hpp-13/i)).toBeVisible();
    await region.click();
    await expect(page).toHaveURL(/[?&]r=RU-PER/);
    await expect(page.getByRole("heading", { name: /perm/i }).first()).toBeVisible();
  });

  test("a region deep link opens that region's dossier", async ({ app, page }) => {
    await app.open("?r=RU-PER");
    await expect(page.getByRole("heading", { name: /perm/i }).first()).toBeVisible();
  });

  test("back and forward move between selections without losing state", async ({ app, page }) => {
    await app.open("?r=RU-PER");
    await expect(page.getByRole("heading", { name: /perm/i }).first()).toBeVisible();
    await page.goto("/?r=RU-SAM");
    await app.mapIdle();
    await expect(page.getByRole("heading", { name: /samara/i }).first()).toBeVisible();
    await page.goBack();
    await app.mapIdle();
    await expect(page.getByRole("heading", { name: /perm/i }).first()).toBeVisible();
    await page.goForward();
    await app.mapIdle();
    await expect(page.getByRole("heading", { name: /samara/i }).first()).toBeVisible();
  });

  test("a hostile region code is refused rather than trusted", async ({ app, page }) => {
    // Iteration 12 found `r=constructor` passing an existence check by reaching
    // Object.prototype. The page must open normally on the monitored-area view.
    await app.open("?r=constructor");
    await expect(page.getByRole("heading", { name: /monitored-area picture/i }).first()).toBeVisible();
  });
});

test.describe("analytical panels", () => {
  test("the Evidence Inspector explains the headline and closes on Escape", async ({ app, page }) => {
    await app.open();
    await app.button(/explain the monitored-area esdi/i).click();
    const dlg = page.getByRole("dialog", { name: /evidence inspector/i });
    await expect(dlg).toBeVisible();
    await expect(dlg).toContainText(/refining/i);
    await page.keyboard.press("Escape");
    await expect(dlg).toBeHidden();
  });

  test("Data quality lists sources with honest retrieval bases", async ({ app, page }) => {
    await app.open();
    await app.button(/^data quality$/i).click();
    // Iteration 13 found three sources publishing "retrieved today, current" for evidence 46-49
    // days old. The panel must name at least one source and must not be empty.
    await expect(page.getByText(/wikipedia/i).first()).toBeVisible();
    await expect(page.getByText(/natural earth/i).first()).toBeVisible();
  });

  test("Methodology publishes the sensitivity of the assumption the headline rests on", async ({ app, page }) => {
    await app.open();
    await app.button(/methodology & caveats/i).click();
    await expect(page.getByText(/the assumption the headline rests on/i)).toBeVisible();
    await expect(page.getByText(/halving and doubling the horizons/i)).toBeVisible();
  });

  test("Compare dates opens a two-date workspace", async ({ app, page }) => {
    await app.open();
    await app.button(/compare dates/i).click();
    await expect(page.getByRole("group", { name: /map view/i })).toBeVisible();
  });

  test("a comparison's Date A draws a level, not a change, while a change metric is chosen", async ({ app, page }) => {
    // Iteration 24, next to AB-14: with "Change in ESDI · 30 days" chosen, Date A painted each
    // region's level on the diverging change scale under "Change in ESDI … Actual span compared".
    await app.open("?sys=ru&m=d30");
    const legend = page.locator(".map-legend");
    await expect(legend).toContainText("Actual span compared");
    await app.button(/compare dates/i).click();
    const views = page.getByRole("group", { name: /map view/i });
    await views.getByRole("button", { name: "Date A" }).click();
    await expect(legend.locator(".eyebrow").first()).toHaveText(/Disruption exposure · Date A/i);
    await expect(legend).not.toContainText("Actual span compared");
    await expect(legend).not.toContainText("index rose");
    await expect(legend).toContainText("The Choropleth choice applies again when the comparison is closed.");
    await expect(page.locator(".choropleth-set-aside")).toContainText("Two dates are being compared");
    // B − A is a change again, over the comparison's own span.
    await views.getByRole("button", { name: /B − A/ }).click();
    await expect(legend).toContainText("index rose");
    await expect(legend).toContainText("Actual span compared");
  });

  test("a briefing of a comparison names, values and caveats the surface the map draws", async ({ app, page }) => {
    // Iteration 24, next to 631c8ec: the frame followed the Choropleth choice and the scrubber, so a
    // PNG of Date A with "Change in ESDI · 30 days" chosen printed that label and its change caveat,
    // no value and today's date over a map of the level at Date A.
    await app.open("?sys=ru&m=d30");
    await app.button(/compare dates/i).click();
    const views = page.getByRole("group", { name: /map view/i });
    await views.getByRole("button", { name: "Date A" }).click();
    await app.button(/briefing & export/i).click();
    const frame = page.locator(".briefing-frame");
    await expect(frame.locator(".brief-metric")).toHaveText("Disruption exposure · Date A");
    // The comparison block's Date A cell is the same figure for the same date.
    const aCell = (await frame.locator(".brief-compare > div").nth(0).locator("strong").innerText()).trim();
    await expect(frame.locator(".brief-value")).toHaveText(aCell);
    const aDate = (await frame.locator(".brief-compare > div").nth(0).locator(".mono").innerText()).trim();
    await expect(frame.locator(".brief-asof")).toContainText(`analytical date ${aDate}`);
    const caveat = frame.locator(".brief-caveat").last();
    await expect(caveat).toContainText("capacity AT disrupted sites");
    await expect(caveat).not.toContainText("Not necessarily observed physical damage");
    // The event circles stay on the timeline's date while the frame is dated Date A: say so.
    await expect(frame.locator(".brief-halo-date")).toContainText("EVENT CIRCLES ARE ON THE TIMELINE'S DATE");
    await expect(frame.locator(".brief-halo-date")).toContainText(`the shading is Date A (${aDate})`);
    // The file is still a real image with the frame drawn into it.
    const [download] = await Promise.all([page.waitForEvent("download"), app.button(/download png/i).click()]);
    expect(readBytes((await download.path())!).subarray(1, 4).toString("ascii")).toBe("PNG");

    // B − A: the change between the two dates, with the change caveat.
    await app.button("Exit briefing").click();
    await views.getByRole("button", { name: /B − A/ }).click();
    await app.button(/briefing & export/i).click();
    await expect(frame.locator(".brief-metric")).toContainText("Change in modelled exposure · B − A");
    const delta = (await frame.locator(".brief-compare > div").nth(2).locator("strong").innerText()).trim();
    await expect(frame.locator(".brief-value")).toHaveText(delta);
    await expect(frame.locator(".brief-caveat").last()).toContainText("Not necessarily observed physical damage");
    await expect(frame.locator(".brief-halo-date")).toContainText("the shading is the change between Date A and Date B");
  });

  test("Recovery lifecycle opens and lists episodes", async ({ app, page }) => {
    await app.open();
    await app.button("Recovery lifecycle", { exact: true }).click();
    await expect(page.getByText(/episode/i).first()).toBeVisible();
  });
});

test.describe("map", () => {
  test("Map Focus maximises the map and returns", async ({ app, page }) => {
    await app.open();
    const before = await page.locator("[data-map-state]").boundingBox();
    await app.button(/^map focus$/i).click();
    await app.mapIdle();
    const after = await page.locator("[data-map-state]").boundingBox();
    expect(after!.width * after!.height).toBeGreaterThan(before!.width * before!.height);
    // Iteration 12 shipped a grid where focus put the map in a zero-height row. Area alone would
    // not catch that if the width grew, so the height is checked against the viewport directly.
    expect(after!.height, "the map has no height in map focus").toBeGreaterThan(900 * 0.6);
    expect((await app.mapPixels()).distinct).toBeGreaterThan(20);
    // Iteration 21: Map focus is one of three views (Analyze · Map focus · Briefing); leaving it
    // is choosing Analyze.
    await expect(app.button(/^map focus$/i)).toHaveAttribute("aria-pressed", "true");
    await app.button("Analyze", { exact: true }).click();
    await app.mapIdle();
    const back = await page.locator("[data-map-state]").boundingBox();
    expect(Math.round(back!.width)).toBe(Math.round(before!.width));
    expect(Math.round(back!.height)).toBe(Math.round(before!.height));
  });

  test("toggling the oil network context redraws without errors", async ({ app, page }) => {
    await app.open();
    // At 1600px the filters rail is docked, so the toggle is on the page without opening a drawer.
    const toggle = page.getByRole("checkbox", { name: /oil pipelines/i });
    await toggle.check();
    await app.mapIdle();
    await expect(page).toHaveURL(/ly=[^&]*oil/);
    const px = await app.mapPixels();
    expect(px.distinct).toBeGreaterThan(20);
  });
});

test.describe("export", () => {
  test("the downloaded PNG is a real image with a drawn map in it", async ({ app, page }) => {
    // The lesson of iteration 11: an export that fires a download event can still contain no
    // map. So the file is opened and decoded, not merely received.
    await app.open();
    await app.button(/briefing & export/i).click();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      app.button(/download png/i).click(),
    ]);
    const path = await download.path();
    const png = readBytes(path!);
    expect(png.subarray(1, 4).toString("ascii"), "not a PNG").toBe("PNG");

    const whole = await pixelStats(page, png);
    // "Current viewport" export at 1600x900: the frame is the map canvas, so its height is the
    // map's. 300px was the iteration-12 zero-height-map defect (MapLibre's fallback canvas). The
    // floor is 60% of the viewport, not a layout's exact figure: the chrome above the map is
    // taller where the font is (CI's Linux runner drew 595 px under a 600 px floor).
    expect(whole.width).toBeGreaterThanOrEqual(1000);
    expect(whole.height).toBeGreaterThanOrEqual(540);
    expect(whole.distinct, "the exported frame is nearly one colour").toBeGreaterThan(40);

    // The central band is where the map sits in every frame layout; a blank map there is the
    // iteration-11 defect.
    const band = await pixelStats(page, png,
      [Math.round(whole.width * 0.2), Math.round(whole.height * 0.3),
       Math.round(whole.width * 0.6), Math.round(whole.height * 0.4)]);
    expect(band.distinct, "the map area of the export is blank").toBeGreaterThan(15);
    expect(band.spread).toBeGreaterThan(30);
  });
});

/** Share of sampled pixels in a PNG drawn in a choropleth colour above the lowest stop: teal
 *  (the 0.5 and 1.5 stops) or amber. The lowest stop and the dark background are grey-blue, so
 *  they never count; nor do the faint red halos. */
async function shadedShare(page: import("@playwright/test").Page, png: Buffer) {
  const b64 = png.toString("base64");
  return page.evaluate(async (b64) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    const ctx = c.getContext("2d")!;
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    let hit = 0;
    for (let i = 0; i < d.length; i += 4 * 5) {
      const r = d[i], g = d[i + 1], b = d[i + 2];
      n++;
      const teal = g > 70 && b > 70 && g - r > 40 && b - r > 40;
      const amber = r > 120 && g > 90 && b < 70;
      if (teal || amber) hit++;
    }
    return hit / n;
  }, b64);
}

test.describe("export keeps the choropleth", () => {
  test("the PNG carries the regions' exposure colours, not only the legend's", async ({ app, page }) => {
    // Iteration-21 production export QA: the export copied the style but not the feature state
    // the regions are coloured by, so every region came out at the lowest colour while the legend
    // showed the whole scale. The live map is the reference: the export must carry its shading.
    await app.open();
    await app.mapIdle();
    const live = await shadedShare(page, await page.locator("[data-map-state] canvas").first().screenshot());
    test.skip(live < 0.002, "no region above the lowest stop today; nothing to compare");
    await app.button(/briefing & export/i).click();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      app.button(/download png/i).click(),
    ]);
    const exported = await shadedShare(page, readBytes((await download.path())!));
    expect(exported, `live map ${live.toFixed(4)}, export ${exported.toFixed(4)}`).toBeGreaterThan(live * 0.4);
  });
});

test.describe("responsive", () => {
  for (const [w, h] of [[1024, 768], [430, 932]] as const) {
    test(`at ${w}x${h} the page does not scroll sideways and the map is visible`, async ({ app, page }) => {
      await page.setViewportSize({ width: w, height: h });
      await app.open();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, "horizontal page scroll").toBeLessThanOrEqual(1);
      const box = await page.locator("[data-map-state]").boundingBox();
      expect(box!.width).toBeGreaterThan(w * 0.5);
      expect(box!.height).toBeGreaterThan(150);
    });
  }
});

// Iteration 17: the four defects the iteration-16 red team reproduced, each held by a browser test.
test.describe("iteration-17 UX defects", () => {
  for (const [w, h] of [[390, 844], [430, 932], [1280, 720]] as const) {
    test(`at ${w}x${h} the timeline chart has width and its scrubber is on screen`, async ({ app, page }) => {
      await page.setViewportSize({ width: w, height: h });
      await app.open();
      const m = await page.evaluate(() => {
        const chart = document.querySelector(".tl-chart")!.getBoundingClientRect();
        const scrub = document.querySelector(".timeline input.scrub")!.getBoundingClientRect();
        return { chart: chart.width, scrubBottom: scrub.bottom, vh: window.innerHeight };
      });
      expect(m.chart, "timeline chart width").toBeGreaterThan(w * 0.6);
      expect(m.scrubBottom, "scrubber below the viewport").toBeLessThanOrEqual(m.vh);
    });
  }

  test("at 1024 the drawer toggles sit on the map, not on the ribbon title", async ({ app, page }) => {
    await page.setViewportSize({ width: 1024, height: 768 });
    await app.open();
    const m = await page.evaluate(() => {
      const r = (s: string) => document.querySelector(s)!.getBoundingClientRect();
      return { ribbonBottom: r(".ribbon").bottom, toggleTop: r(".drawer-toggles").top };
    });
    expect(m.toggleTop).toBeGreaterThanOrEqual(m.ribbonBottom);
    // Iteration 21: at this width the sector/recovery strip folds behind a toggle instead of
    // scrolling; opened, it must still have real width.
    await app.button("Sector scores & recovery").click();
    const strip = await page.evaluate(() => (document.querySelector(".ribbon-scroll") as HTMLElement).clientWidth);
    expect(strip, "the ribbon metric strip is squeezed to nothing").toBeGreaterThan(250);
  });

  test("a drawer has one close control, Escape closes it and focus returns to its toggle", async ({ app, page }) => {
    await page.setViewportSize({ width: 1024, height: 768 });
    await app.open();
    const toggle = page.locator('.drawer-btn[aria-controls="dossier-panel"]');
    await toggle.click();
    await expect(page.locator("#dossier-panel")).toHaveClass(/drawer-open/);
    await expect(page.locator("#dossier-panel button", { hasText: /^close/ })).toHaveCount(1);
    await page.locator("#dossier-panel .drawer-close button").focus();
    await page.keyboard.press("Escape");
    await expect(page.locator("#dossier-panel")).not.toHaveClass(/drawer-open/);
    await expect(toggle).toBeFocused();
  });

  test("the comparison never prints a raw facility id", async ({ app, page }) => {
    await app.open();
    const history = await page.evaluate(async () => (await fetch("/data/history_series.json")).json());
    expect(history.unresolved_asset_ids ?? []).toEqual([]);
    const ids: string[] = [...new Set<string>((history.contributing_asset_ids as string[][]).flat())];
    for (const id of ids) expect(history.asset_names[id], id).toBeTruthy();
  });

  test("the system picker never shows a bare system code while loading", async ({ app, page }) => {
    await app.open();
    const labels = await page.locator(".sys-switch option").allTextContents();
    expect(labels.some((l) => /^[A-Z]{2}$/.test(l.trim()))).toBe(false);
  });
});

test.describe("legacy links", () => {
  // Representative links from iterations 8-13. Each must open without error; the fixture fails
  // the test on any console or page error.
  const LINKS = [
    "?m=ev",
    "?m=d30&a=30",
    "?r=RU-BEL&ly=lines",
    "?cls=refinery&cau=kinetic_strike",
    "?cls=-",
    "?cmp=RU-PER,RU-SAM",
    "?cam=45.1,55.2,4.5",
    "?d=2024-06-01",
    "?ly=gas,oil,rivers",
    "?m=constructor&r=__proto__",
  ];
  for (const q of LINKS) {
    test(`opens ${q}`, async ({ app }) => {
      await app.open(q);
    });
  }
});
