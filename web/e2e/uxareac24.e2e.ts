import { test, expect, mapPoint } from "./fixtures";
import { IMPACT_FILTERS_NOT_IN_LINK } from "../src/global/countryOverview";
import { TAB_LABEL } from "../src/global/countryTabs";
import type { ImpactRecord } from "../src/global/impacts/types";

/**
 * Iteration 24, UX area C, as the independent review found it in the built app: focus that fell to
 * the page body behind a sheet, a record's fragment that outlived its tab, a copied link that
 * silently dropped the impact tab's filters, the home map's zoom row over Alaska and Canada on a
 * phone, and country names spelled out at full length. Every record, name and label is read from the
 * payload or the module that renders it.
 */

type Page = import("@playwright/test").Page;
const PHONE = { width: 375, height: 812 };
const impactsOf = async (page: Page, systemId: string) => {
  const d = await page.evaluate(() => fetch("/data/global/impacts.json").then((r) => r.json()));
  return (d.records as ImpactRecord[]).filter((r) => r.system_id === systemId);
};
const WIDE_FONT = ":root { --sans: Verdana, 'DejaVu Sans', sans-serif !important; }";
const focusedTag = (page: Page) => page.evaluate(() => document.activeElement?.tagName ?? "");

test.describe("UX area C review fixes", () => {
  test("phone sheet: unticking the last country in the long list keeps the list open and focus on the box", async ({ page }) => {
    await page.setViewportSize(PHONE);
    await page.goto("/?view=impacts");
    await expect(page.getByRole("heading", { name: "Impact atlas", level: 1 })).toBeVisible();
    await expect(page.getByTestId("atlas-summary")).toBeVisible();
    await page.locator(".record-filters").getByRole("button", { name: /^Filters/ }).click();
    const sheet = page.getByRole("dialog");
    await expect(sheet).toBeFocused();
    const long = sheet.locator("details.rf-long");
    await expect(long).toHaveCount(1);
    await expect(long).not.toHaveAttribute("open", "");
    await long.locator("summary").click();
    const box = long.locator("input[type=checkbox]").first();
    await box.focus();
    await page.keyboard.press("Space");
    await expect(box).toBeChecked();
    await page.keyboard.press("Space");
    await expect(box).not.toBeChecked();
    // The list stays as the reader left it, and focus stays on the box inside the sheet.
    await expect(long).toHaveAttribute("open", "");
    await expect(box).toBeFocused();
    // A chosen value still opens the list when the sheet is opened again.
    await page.keyboard.press("Space");
    await sheet.getByRole("button", { name: "Done" }).click();
    await page.locator(".record-filters").getByRole("button", { name: /^Filters/ }).click();
    await expect(page.getByRole("dialog").locator("details.rf-long")).toHaveAttribute("open", "");
  });

  for (const phone of [true, false]) {
    test(`${phone ? "phone sheet" : "desktop menu"}: the Cause filter's pointer opens the impact tab and moves focus to it`, async ({ app, page }) => {
      if (phone) await page.setViewportSize(PHONE);
      await app.open("?sys=ca");
      const bar = page.locator(".record-filters");
      if (phone) await bar.getByRole("button", { name: /^Filters/ }).click();
      else await bar.getByRole("button", { name: /^Cause/ }).click();
      const scope = phone ? page.getByRole("dialog") : bar.getByRole("group", { name: "Cause filter" });
      await scope.getByRole("button", { name: TAB_LABEL.impacts }).click();
      await expect(page.locator("button[data-tab=impacts]")).toHaveAttribute("aria-pressed", "true");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      // Focus is on the tab panel the reader was sent to, never dropped to <body>.
      await expect(page.locator("#country-details")).toBeFocused();
      expect(await focusedTag(page)).not.toBe("BODY");
    });
  }

  test("leaving the impact tab drops the record's fragment, so the address reopens the tab on screen", async ({ app, page }) => {
    await app.open("?sys=ca");
    const [rec] = await impactsOf(page, "ca");
    expect(rec, "Canada has a published impact record").toBeTruthy();
    await page.goto("about:blank");
    await app.open(`?sys=ca#impact-${rec.impact_id}`);
    await expect(page.locator("button[data-tab=impacts]")).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator(`#impact-${rec.impact_id}`)).toBeVisible();
    await page.locator("button[data-tab=events]").click();
    await expect(page.locator("button[data-tab=events]")).toHaveAttribute("aria-pressed", "true");
    await expect.poll(() => page.evaluate(() => window.location.hash)).toBe("");
    expect(new URL(page.url()).searchParams.get("tab")).toBeNull();
    await page.reload();
    await expect(page.locator("button[data-tab=events]")).toHaveAttribute("aria-pressed", "true");
    // Staying on the record's own tab keeps its fragment: the link still points at the record.
    await page.goto("about:blank");
    await app.open(`?sys=ca#impact-${rec.impact_id}`);
    await page.locator("button[data-tab=impacts]").click();
    expect(await page.evaluate(() => window.location.hash)).toBe(`#impact-${rec.impact_id}`);
  });

  test("the impact tab says its filters are not in the address, and the address indeed carries none", async ({ app, page }) => {
    await app.open("?sys=ca&tab=impacts");
    const recs = await impactsOf(page, "ca");
    const panel = page.locator(".country-impacts");
    const bar = panel.locator(".record-filters");
    await expect(bar.getByText(IMPACT_FILTERS_NOT_IN_LINK)).toHaveCount(0);
    const menu = bar.locator(".rf-row > *").first().getByRole("button").first();
    await menu.click();
    const box = bar.getByRole("group").first().locator("input[type=checkbox]").first();
    await box.check();
    await expect(bar.locator(".rf-count")).not.toContainText(`Showing ${recs.length} of ${recs.length}`);
    await expect(bar.getByText(IMPACT_FILTERS_NOT_IN_LINK)).toBeVisible();
    expect([...new URL(page.url()).searchParams.keys()].filter((k) => k.startsWith("f."))).toEqual([]);
  });

  test.describe("phone home map", () => {
    test.use({ viewport: PHONE, hasTouch: true, isMobile: true });

    test("the world is framed below the zoom row: Alaska and Canada to 73°N clear it, and South America's tip stays in", async ({ app, page }) => {
      await app.open("");
      const tools = (await page.locator(".home-map-box .map-tools").boundingBox())!;
      const map = (await page.locator(".home-map-box [data-map-view]").boundingBox())!;
      const under = tools.y + tools.height;
      // Alaska's north coast (Utqiagvik, 71.3°N) and Banks Island (73°N) sat under the row before
      // (measured 2 to 9 px above its lower edge); the islands north of about 77°N still do, and
      // cannot be moved (SimpleMap `fitPadding`).
      for (const [lon, lat] of [[-165, 65], [-156.8, 71.3], [-121, 73], [-100, 60]]) {
        const p = await mapPoint(page, lon, lat);
        expect(p.y, `${lon},${lat} is under the zoom row`).toBeGreaterThan(under);
      }
      expect((await mapPoint(page, -68, -55)).y, "Tierra del Fuego is cut off the bottom").toBeLessThan(map.y + map.height);
      // A tapped Canada opens its sheet with the outline drawn; the row stays where it was.
      const c = await mapPoint(page, -100, 60);
      await page.touchscreen.tap(c.x, c.y);
      await expect(page.locator(".sel-sheet").getByRole("heading", { name: "Canada" })).toBeVisible();
    });

    for (const wide of [false, true]) {
      test(`the longest country name in the world layer fits the phone sheet${wide ? " in a wide font" : ""}`, async ({ app, page }) => {
        await app.open("");
        if (wide) await page.addStyleTag({ content: WIDE_FONT });
        const world = await page.evaluate(() => fetch("/data/global/world.geojson").then((r) => r.json()));
        const names = (world.features as { properties: { name: string | null; system_id: string | null } }[])
          .filter((f) => f.properties.name && !f.properties.system_id).map((f) => f.properties.name as string);
        const longest = names.reduce((a, b) => (b.length > a.length ? b : a));
        const box = page.getByRole("combobox", { name: /Search systems, regions and terms/ });
        await box.fill(longest);
        await expect(page.getByRole("listbox", { name: "Search results" }).getByRole("option").first()).toContainText(longest);
        await box.press("Enter");
        const sheet = page.locator(".sel-sheet");
        await expect(sheet.getByRole("heading", { name: longest })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "sideways scroll").toBeLessThanOrEqual(0);
        const head = (await sheet.getByRole("heading", { name: longest }).boundingBox())!;
        expect(head.x + head.width).toBeLessThanOrEqual(PHONE.width);
      });
    }
  });
});
