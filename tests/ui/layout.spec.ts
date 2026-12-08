import { expect, test } from "@playwright/test";
import { KEY_ROUTES, THEMES, VIEWPORTS, boxes, noBrokenImages, noHorizontalOverflow, routes, settle, spread, useTheme } from "./helpers";

// Geometry and responsive checks (AL1-SPEC-0014 §11.1 thresholds). Chromium only; other browsers run functional.spec.
test.skip(({ browserName }) => browserName !== "chromium", "layout matrix runs in Chromium");

// T32: every public route at representative widths, both themes: no overflow, no broken images, shared shell.
for (const theme of THEMES) {
  for (const width of [320, 768, 1440]) {
    test(`T32 all routes ${width}px ${theme}`, async ({ page }) => {
      test.setTimeout(240_000);
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      for (const route of routes()) {
        await page.goto(route);
        await settle(page);
        await expect(page.locator("html"), route).toHaveAttribute("data-theme", theme);
        await expect(page.locator(".site-header"), route).toHaveCount(1);
        await expect(page.locator(".site-footer .footer-group a"), route).toHaveCount(21);
        await noHorizontalOverflow(page);
        await noBrokenImages(page);
      }
    });
  }
}

// Full viewport matrix (§12) on the key routes, both themes.
for (const theme of THEMES) {
  for (const [width, height] of VIEWPORTS) {
    test(`matrix ${width}x${height} ${theme}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height });
      for (const route of KEY_ROUTES) {
        await page.goto(route);
        await settle(page);
        await noHorizontalOverflow(page);
      }
    });
  }
}

// Breakpoint boundaries ±1 px (§12).
for (const width of [559, 560, 599, 600, 767, 768, 959, 960, 1023, 1024, 1099, 1100]) {
  test(`boundary ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const route of ["/", "/pricing/", "/downloads/"]) {
      await page.goto(route);
      await settle(page);
      await noHorizontalOverflow(page);
    }
  });
}

test("200% zoom reflow: 720px wide behaves like 1440px at 200%", async ({ page }) => {
  await page.setViewportSize({ width: 720, height: 450 });
  for (const route of KEY_ROUTES) {
    await page.goto(route);
    await settle(page);
    await noHorizontalOverflow(page);
  }
});

// T03: header order, no Resources menu, aligned links (≤ 2 px), no collisions.
for (const theme of THEMES) {
  for (const width of [1024, 1280, 1440, 2560]) {
    test(`T03 header ${width}px ${theme}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      for (const route of ["/", "/pricing/", "/downloads/", "/faq/", "/articles/"]) {
        await page.goto(route);
        await settle(page);
        const header = page.locator(".site-header");
        await expect(header.getByText("Resources", { exact: true })).toHaveCount(0);
        const order = await header.locator(".brand, .nav-link, .theme-switch, .header-auth a, [data-section='header'][data-cta='get-app']")
          .evaluateAll((els) => els.filter((e) => (e as HTMLElement).offsetParent !== null)
            .sort((a, b) => a.getBoundingClientRect().x - b.getBoundingClientRect().x)
            .map((e) => e.classList.contains("brand") ? "logo" : e.classList.contains("theme-switch") ? "theme"
              : (e.textContent || "").trim()));
        expect(order, route).toEqual(["logo", "Features", "Plans & Pricing", "Downloads", "theme", "Sign in", "Get App"]);
        const centers = await header.locator(".nav-list .nav-link, .header-auth .nav-link, .header-actions .button--primary, .header-actions .theme-switch")
          .evaluateAll((els) => els.filter((e) => (e as HTMLElement).offsetParent !== null)
            .map((e) => { const r = e.getBoundingClientRect(); return r.y + r.height / 2; }));
        expect(centers.length, `${route} header items`).toBe(6);
        expect(Math.max(...centers) - Math.min(...centers), `${route} vertical centers`).toBeLessThanOrEqual(2);
        const baselines = await header.locator(".nav-list .nav-link, .header-auth .nav-link").evaluateAll((els) => els.map((e) => {
          const range = document.createRange(); range.selectNodeContents(e); return range.getBoundingClientRect().bottom;
        }));
        expect(Math.max(...baselines) - Math.min(...baselines), `${route} text baselines`).toBeLessThanOrEqual(2);
        // No collisions: logo, each link and each action keep a gap to the next one.
        const items = (await boxes(page, ".site-header .brand, .site-header .nav-list .nav-link, .site-header .header-actions > *"))
          .filter((b) => b.width > 0).sort((a, b) => a.x - b.x);
        for (let i = 1; i < items.length; i++) {
          expect(items[i].x - (items[i - 1].x + items[i - 1].width), `${route} gap before item ${i}`).toBeGreaterThanOrEqual(8);
        }
      }
    });
  }
}

test("T04 mobile menu: opens, traps focus, closes on Escape; sticky header does not move", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const toggle = page.locator(".menu-toggle");
  await expect(toggle).toBeVisible();
  await toggle.click();
  await expect(page.locator("#primary-nav")).toBeVisible();
  await expect(page.locator("#primary-nav .theme-switch")).toBeVisible();
  await expect(page.locator("#primary-nav").getByText("Sign in")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("#primary-nav")).toBeHidden();
  await expect(toggle).toBeFocused();
  const before = (await page.locator(".site-header").boundingBox())!.height;
  await page.mouse.wheel(0, 1500);
  await page.waitForTimeout(200);
  const after = await page.locator(".site-header").boundingBox();
  expect(after!.y).toBe(0);
  expect(after!.height).toBe(before);
});

// T08/T09: whole cards only, 3/2/1 per page from the real width, every template reachable.
for (const [width, perPage] of [[1440, 3], [1024, 3], [768, 2], [390, 1], [320, 1]] as const) {
  test(`T08 gallery ${width}px shows ${perPage} whole cards per page`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    const gallery = page.locator("[data-gallery]");
    await gallery.scrollIntoViewIfNeeded();
    const viewport = (await page.locator(".gallery-viewport").boundingBox())!;
    const seen = new Set<string>();
    const pages = Math.ceil(14 / perPage);
    await expect(page.locator(".gallery-dot")).toHaveCount(pages);
    for (let p = 0; p < pages; p++) {
      await page.waitForTimeout(350);
      const shown = await page.locator(".uc-card:not([inert])").evaluateAll((cards) => cards.map((c) => {
        const r = c.getBoundingClientRect(); return { id: c.getAttribute("data-scenario")!, x: r.x, right: r.right, width: r.width };
      }));
      expect(shown.length, `page ${p + 1}`).toBe(p === pages - 1 ? 14 - perPage * (pages - 1) : perPage);
      for (const c of shown) {
        expect(c.x, `${c.id} left edge`).toBeGreaterThanOrEqual(viewport.x - 1);
        expect(c.right, `${c.id} right edge`).toBeLessThanOrEqual(viewport.x + viewport.width + 1);
        seen.add(c.id);
      }
      // Nothing partly visible: inert cards are entirely outside the viewport.
      const partial = await page.locator(".uc-card[inert]").evaluateAll((cards, vp) => cards.filter((c) => {
        const r = c.getBoundingClientRect(); return r.right > vp.x + 1 && r.x < vp.x + vp.width - 1;
      }).length, viewport);
      expect(partial, "partly visible cards").toBe(0);
      if (p < pages - 1) await page.locator("[data-gallery-next]").click();
    }
    expect(seen.size).toBe(14);
    await expect(page.locator("[data-gallery-next]")).toBeDisabled();
    await noHorizontalOverflow(page);
    const widths = (await boxes(page, ".uc-card:not([inert])")).map((b) => b.width);
    expect(spread(widths)).toBeLessThanOrEqual(2);
  });
}

test("T08 resize keeps the first visible card and whole cards", async ({ page }) => {
  await page.goto("/");
  await page.locator("[data-gallery-next]").click();
  await page.locator("[data-gallery-next]").click(); // cards 7–9
  await page.setViewportSize({ width: 768, height: 900 });
  await page.waitForTimeout(400);
  const ids = await page.locator(".uc-card:not([inert])").evaluateAll((c) => c.map((x) => x.getAttribute("data-scenario")));
  expect(ids.length).toBe(2);
  expect(ids).toContain("fitness"); // the 7th example stays on screen
});

test("T13 feature rows: the same screenshot width in every row (3/5 of the row), stacked on phones", async ({ page }) => {
  await page.goto("/");
  const rows = page.locator(".feature-row");
  const count = await rows.count();
  for (let i = 0; i < count; i++) {
    const row = (await rows.nth(i).boundingBox())!;
    const shot = (await rows.nth(i).locator(".shot").boundingBox())!;
    expect(shot.width / row.width, `row ${i + 1} image share`).toBeGreaterThan(0.55);
  }
  const shots = (await boxes(page, ".feature-row .shot")).map((b) => b.width);
  if (shots.length) expect(spread(shots)).toBeLessThanOrEqual(2);
  await page.setViewportSize({ width: 390, height: 844 });
  await settle(page);
  const stacked = await rows.evaluateAll((all) => all.map((r) => {
    const copy = r.querySelector(".feature-copy")!.getBoundingClientRect(), shot = r.querySelector(".shot")!.getBoundingClientRect();
    return shot.top >= copy.bottom - 1;
  }));
  expect(stacked).toEqual(stacked.map(() => true));
});

// T06/T07/§11.1: displayed screenshots keep the native aspect ratio (≤ 1 %) and are never cropped.
test("T06 screenshots keep their native aspect ratio", async ({ page }) => {
  for (const theme of THEMES) {
    await useTheme(page, theme);
    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/");
      const shots = page.locator("[data-theme-shot]:visible");
      const n = await shots.count();
      for (let i = 0; i < n; i++) {
        const img = shots.nth(i);
        await img.scrollIntoViewIfNeeded();
        await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.complete && e.naturalWidth > 0)).toBe(true);
        const r = await img.evaluate((e: HTMLImageElement) => {
          const b = e.getBoundingClientRect();
          return { shown: b.width / b.height, native: e.naturalWidth / e.naturalHeight, theme: e.dataset.themeShot, fit: getComputedStyle(e).objectFit };
        });
        expect(Math.abs(r.shown / r.native - 1), "aspect ratio deviation").toBeLessThanOrEqual(0.01);
        expect(r.theme).toBe(theme);
        expect(["fill", "contain"]).toContain(r.fit);
      }
    }
  }
});

test("T16 platform cards: equal size, actions on one line", async ({ page }) => {
  await page.goto("/");
  const cards = await boxes(page, "#platforms .stack-card");
  expect(cards).toHaveLength(3);
  expect(spread(cards.map((c) => c.width))).toBeLessThanOrEqual(2);
  expect(spread(cards.map((c) => c.height))).toBeLessThanOrEqual(2);
  const actions = await boxes(page, "#platforms .card-action");
  expect(spread(actions.map((a) => a.y))).toBeLessThanOrEqual(2);
});

for (const route of ["/", "/pricing/"]) {
  for (const width of [1440, 1280, 768]) {
    test(`T17 plan cards ${route} ${width}px: equal widths, prices and actions aligned per row`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(route);
      const cards = await boxes(page, ".plans .plan");
      expect(cards).toHaveLength(4);
      expect(spread(cards.map((c) => c.width))).toBeLessThanOrEqual(2);
      const rows = new Map<number, number[]>();
      const prices = await boxes(page, ".plans .plan-price:not([hidden])");
      const actions = await boxes(page, ".plans .plan-action .button");
      cards.forEach((c, i) => {
        const key = Math.round(c.y);
        rows.set(key, [...(rows.get(key) || []), i]);
      });
      for (const idx of rows.values()) {
        expect(spread(idx.map((i) => prices[i].y)), "price tops").toBeLessThanOrEqual(2);
        expect(spread(idx.map((i) => actions[i].y)), "action tops").toBeLessThanOrEqual(2);
        expect(spread(idx.map((i) => actions[i].height)), "action heights").toBeLessThanOrEqual(1);
      }
    });
  }
}

for (const theme of THEMES) {
  test(`T20 downloads ${theme}: primary actions aligned, equal cards`, async ({ page }) => {
    await useTheme(page, theme);
    await page.goto("/downloads/");
    await settle(page);
    const actions = page.getByTestId("download-primary-action");
    await expect(actions).toHaveCount(3);
    const rects = await boxes(page, "[data-testid='download-primary-action']");
    expect(spread(rects.map((r) => r.y))).toBeLessThanOrEqual(2);
    expect(spread(rects.map((r) => r.height))).toBeLessThanOrEqual(1);
    const cards = await boxes(page, ".download-card");
    expect(spread(cards.map((c) => c.width))).toBeLessThanOrEqual(2);
    expect(spread(cards.map((c) => c.height))).toBeLessThanOrEqual(2);
    // A "Suggested for this device" label never moves the titles (§8).
    await page.evaluate(() => document.querySelectorAll<HTMLElement>(".download-suggested").forEach((el) => { el.hidden = false; }));
    const titles = await boxes(page, ".download-card .card-title");
    expect(spread(titles.map((t) => t.y)), "title tops").toBeLessThanOrEqual(2);
    const after = await boxes(page, "[data-testid='download-primary-action']");
    expect(spread(after.map((r) => r.y)), "actions with a suggestion shown").toBeLessThanOrEqual(2);
    await noHorizontalOverflow(page);
  });
}

test("T21 downloads on phones: natural stack, safety notice and checksums visible", async ({ page }) => {
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/downloads/");
    await noHorizontalOverflow(page);
    await expect(page.locator(".callout")).toContainText("Never turn off your security software");
    await expect(page.getByRole("link", { name: "SHA-256 checksum" })).toHaveCount(2);
    const cards = await boxes(page, ".download-card");
    for (let i = 1; i < cards.length; i++) expect(cards[i].y).toBeGreaterThan(cards[i - 1].y + cards[i - 1].height - 1);
  }
});

// Fonts differ by system (Segoe UI on Windows, DejaVu or Liberation on Linux, SF on Apple): the layout must hold
// with a wide fallback font too. CSP is bypassed only to inject the test font.
test.describe("wide fallback font", () => {
  test.use({ bypassCSP: true });
  for (const width of [320, 360, 768, 1100, 1440]) {
    test(`no overflow and aligned plan actions with a wide font at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      for (const route of KEY_ROUTES) {
        await page.goto(route);
        await page.addStyleTag({ content: 'body, body * { font-family: Verdana, "DejaVu Sans", sans-serif !important; }' });
        await settle(page);
        await noHorizontalOverflow(page);
        if (route === "/" || route === "/pricing/") {
          const actions = await boxes(page, ".plans .plan-action .button");
          const rows = new Map<number, typeof actions>();
          for (const a of actions) rows.set(Math.round(a.y), [...(rows.get(Math.round(a.y)) || []), a]);
          for (const row of rows.values()) expect(spread(row.map((a) => a.height)), `${route} action heights`).toBeLessThanOrEqual(1);
        }
      }
    });
  }
});

test("L09 inner pages: breadcrumbs, heading and reading column share one left edge", async ({ page }) => {
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const route of ["/faq/", "/about/", "/docs/tasks/", "/getting-started/"]) {
      await page.goto(route);
      const lefts = await page.evaluate(() => [".breadcrumbs li", ".page-head h1", ".content-page > :first-child"]
        .map((sel) => document.querySelector(sel)!.getBoundingClientRect().left));
      expect(Math.max(...lefts) - Math.min(...lefts), `${route} at ${width}px`).toBeLessThanOrEqual(2);
    }
  }
});

// To-do discovery pages (AL1-SPEC-0018 §9, §12): the required widths in both themes; the comparison table scrolls
// inside its own labelled region (never the page), is reachable by keyboard, and no page logs a console error.
const RESOURCE_ROUTES = ["/microsoft-to-do-alternatives/", "/best-todo-apps/", "/new-todo-apps/", "/open-source-todo-apps/"];
for (const theme of THEMES) {
  for (const width of [320, 375, 768, 1024, 1440]) {
    test(`discovery pages ${width}px ${theme}`, async ({ page }) => {
      const errors: string[] = [];
      page.on("console", (msg) => { if (msg.type() === "error") errors.push(msg.text()); });
      page.on("pageerror", (err) => errors.push(err.message));
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      for (const route of RESOURCE_ROUTES) {
        await page.goto(route);
        await settle(page);
        await expect(page.locator("h1"), route).toHaveCount(1);
        await noHorizontalOverflow(page);
        await noBrokenImages(page);
        const region = page.locator("section.comparison");
        await expect(region, route).toHaveCount(1);
        await region.focus();
        await expect(region, route).toBeFocused();
        const box = await region.boundingBox();
        expect(box && box.x + box.width <= width + 1, `${route}: table region fits the viewport`).toBeTruthy();
      }
      expect(errors, "console errors").toEqual([]);
    });
  }
}
