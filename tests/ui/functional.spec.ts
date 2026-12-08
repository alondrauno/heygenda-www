import { expect, test } from "@playwright/test";
import { THEMES, settle, useTheme } from "./helpers";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// Functional behavior in Chromium, Firefox and WebKit (AL1-SPEC-0014 §12).
const TOKENS = { light: { page: "rgb(246, 244, 250)", text: "rgb(42, 41, 64)" }, dark: { page: "rgb(22, 21, 31)", text: "rgb(236, 235, 245)" } };

test("T26 Light, Dark and System set the approved tokens", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  for (const [choice, expected] of [["dark", "dark"], ["light", "light"], ["system", "light"]] as const) {
    await page.locator(`.header-actions [data-theme-choice="${choice}"]`).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", expected);
    await expect(page.locator(`.header-actions [data-theme-choice="${choice}"]`)).toHaveAttribute("aria-pressed", "true");
    const css = await page.evaluate(() => ({ page: getComputedStyle(document.body).backgroundColor, text: getComputedStyle(document.body).color,
      scheme: getComputedStyle(document.documentElement).colorScheme }));
    expect(css.page).toBe(TOKENS[expected].page);
    expect(css.text).toBe(TOKENS[expected].text);
    expect(css.scheme).toContain(expected);
  }
});

test("T27 the choice persists across pages, reloads and new tabs, without an account", async ({ page, context }) => {
  await page.goto("/");
  await page.locator('.header-actions [data-theme-choice="dark"]').click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/pricing/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const other = await context.newPage();
  await other.goto("/downloads/");
  await expect(other.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(await page.evaluate(() => document.cookie)).toBe("");
});

test("T28 System follows the operating system; a manual choice does not", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.locator('.header-actions [data-theme-choice="light"]').click();
  await page.emulateMedia({ colorScheme: "light" });
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("T29 the theme is set before the body is painted, and blocked storage falls back to System", async ({ page }) => {
  await page.addInitScript(() => {
    (window as any).__themeAtBody = "unset";
    new MutationObserver((_m, obs) => {
      if (document.body) { (window as any).__themeAtBody = document.documentElement.getAttribute("data-theme"); obs.disconnect(); }
    }).observe(document, { childList: true, subtree: true });
    Object.defineProperty(window, "localStorage", { get() { throw new DOMException("blocked", "SecurityError"); } });
  });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  expect(await page.evaluate(() => (window as any).__themeAtBody)).toBe("dark");
  await page.locator('.header-actions [data-theme-choice="light"]').click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  expect(errors).toEqual([]);
});

test("T30 switching theme keeps the page, scroll position, gallery page and layout", async ({ page }) => {
  // Reduced motion: scrolling is instant, so "before" is a settled position (Firefox smooth-scrolls otherwise).
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.locator("[data-gallery-next]").click();
  await page.locator("[data-gallery-next]").click();
  const before = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, y: window.scrollY,
    first: document.querySelector(".uc-card:not([inert])")!.getAttribute("data-scenario") }));
  let navigations = 0;
  page.on("framenavigated", () => navigations++);
  // Click without the test runner scrolling anything (the header is sticky and always on screen).
  await page.evaluate(() => (document.querySelector('.header-actions [data-theme-choice="dark"]') as HTMLElement).click());
  const after = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, y: window.scrollY,
    first: document.querySelector(".uc-card:not([inert])")!.getAttribute("data-scenario") }));
  expect(after).toEqual(before);
  expect(navigations).toBe(0);
});

test("T31 only the active theme's screenshots are downloaded", async ({ page }) => {
  for (const theme of THEMES) {
    const requested: string[] = [];
    page.removeAllListeners("request");
    page.on("request", (r) => { if (r.url().includes("/images/") && /-(light|dark)-/.test(r.url())) requested.push(r.url()); });
    await useTheme(page, theme);
    await page.goto("/");
    await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 30)); } });
    await settle(page);
    const other = theme === "light" ? "-dark-" : "-light-";
    expect(requested.filter((u) => u.includes(other)), `${theme}: other theme downloaded`).toEqual([]);
  }
});

test("T09/T10 gallery: arrows, dots, keys and swipe; nothing moves by itself", async ({ page }) => {
  await page.goto("/");
  const first = () => page.locator(".uc-card:not([inert])").first().getAttribute("data-scenario");
  await expect(page.locator("[data-gallery-prev]")).toBeDisabled();
  const start = await first();
  await page.waitForTimeout(3000);
  expect(await first()).toBe(start); // no auto-rotation
  await page.locator(".gallery-viewport").focus();
  await page.keyboard.press("ArrowRight");
  expect(await first()).not.toBe(start);
  await page.keyboard.press("End");
  await expect(page.locator("[data-gallery-next]")).toBeDisabled();
  await page.keyboard.press("Home");
  expect(await first()).toBe(start);
  await page.locator(".gallery-dot").nth(2).click();
  await expect(page.locator(".gallery-dot").nth(2)).toHaveAttribute("aria-current", "true");
  // Swipe left with a touch pointer moves forward.
  const box = (await page.locator(".gallery-viewport").boundingBox())!;
  await page.locator(".gallery-viewport").dispatchEvent("pointerdown", { pointerType: "touch", clientX: box.x + 300, clientY: box.y + 100 });
  await page.locator(".gallery-viewport").dispatchEvent("pointerup", { pointerType: "touch", clientX: box.x + 100, clientY: box.y + 110 });
  await expect(page.locator(".gallery-dot").nth(3)).toHaveAttribute("aria-current", "true");
});

test("T10 reduced motion: pages change without animation", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const duration = await page.locator(".gallery-track").evaluate((e) => getComputedStyle(e).transitionDuration);
  expect(["0s", "0s, 0s"]).toContain(duration);
});

test("T11 ticks update progress and survive navigating away and back", async ({ page }) => {
  await page.goto("/");
  const card = page.locator('.uc-card[data-scenario="shopping"]');
  await card.getByText("Coffee beans").click();
  await expect(card.locator("[data-count]")).toHaveText("3 of 5 done");
  await page.goto("/pricing/");
  await page.goBack();
  await expect(card.locator("[data-count]")).toHaveText("3 of 5 done");
  await expect(card.locator('input[data-task]').nth(2)).toBeChecked();
});

test("T12 Try this list opens the matching demo list; the page makes no external or AI requests", async ({ page }) => {
  const external: string[] = [];
  page.on("request", (r) => { if (!r.url().startsWith("http://127.0.0.1:8091")) external.push(r.url()); });
  await page.goto("/", { waitUntil: "load" });
  await page.waitForTimeout(500);
  const links = await page.locator("[data-scenario-cta]").evaluateAll((a) => a.map((x) => [x.getAttribute("data-scenario-cta"), (x as HTMLAnchorElement).href]));
  expect(links).toHaveLength(14);
  for (const [id, href] of links) expect(href).toContain(`scenario=${id}`);
  await page.locator('.uc-card[data-scenario="shopping"]').getByText("Coffee beans").click();
  expect(external).toEqual([]);
});

test("T14 Plan for me example is prepared and marked as such; no request is made", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => { if (/planning|plan-for-me|\/v1\//.test(r.url())) calls.push(r.url()); });
  await page.goto("/#plan-for-me");
  const section = page.locator("#plan-for-me");
  await expect(section.locator(".stage")).toHaveCount(3);
  await expect(section).toContainText("prepared in advance");
  await expect(section).toContainText("Needs an account");
  await expect(section).toContainText("suggestions can be wrong");
  expect(calls).toEqual([]);
});

test("T15 Friends & Family: shared lists available, group plan planned, privacy stated", async ({ page }) => {
  await page.goto("/#friends-family");
  const section = page.locator("#friends-family");
  await expect(section).toContainText("Shared lists work in the test versions");
  await expect(section).toContainText("planned plan for five people at €25 a year");
  await expect(section).toContainText("never gives anyone access to another member's own tasks");
  await expect(section).toContainText("Payments are not open yet");
});

test("T19 no purchase path: plan buttons lead to the app, sign-in or the demo", async ({ page }) => {
  for (const route of ["/", "/pricing/"]) {
    await page.goto(route);
    const hrefs = await page.locator(".plans a").evaluateAll((a) => a.map((x) => (x as HTMLAnchorElement).href));
    expect(hrefs.length).toBe(4);
    for (const href of hrefs) expect(href).toMatch(/\/downloads\/$|\/auth$|\/demo/);
    await expect(page.locator("body")).not.toContainText(/buy now|checkout|subscribe now/i);
  }
});

test("T24 FAQ accordion works with pointer and keyboard", async ({ page }) => {
  await page.goto("/#faq");
  const button = page.locator("#faq .acc-button").first();
  const panel = page.locator("#" + (await button.getAttribute("aria-controls")));
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(panel).toBeHidden();
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  await expect(panel).toBeVisible();
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Space");
  await expect(panel).toBeVisible();
});

test("T25 closing call to action: Get App and Try the demo work", async ({ page }) => {
  await page.goto("/");
  const closing = page.locator(".closing");
  await expect(closing.getByRole("link", { name: "Get App" })).toHaveAttribute("href", "/downloads/");
  await expect(closing.getByRole("link", { name: "Try the demo" })).toHaveAttribute("href", /\/demo/);
});

test("T05 footer: 21 links in four groups (Legal last), each opens a page", async ({ page, request }) => {
  await page.goto("/");
  const groups = page.locator(".site-footer .footer-group");
  await expect(groups).toHaveCount(4);
  await expect(groups.last().getByRole("heading")).toHaveText("Legal");
  const hrefs = await page.locator(".site-footer .footer-group a").evaluateAll((a) => a.map((x) => x.getAttribute("href")!));
  expect(hrefs).toHaveLength(21);
  for (const href of hrefs) {
    if (!href.startsWith("/")) continue;
    expect((await request.get(href)).status(), href).toBe(200);
  }
});

test("T23 the home page promotes only published articles", async ({ page }) => {
  await page.goto("/");
  const cards = page.locator("#articles .article-card");
  const n = await cards.count();
  expect(n).toBeLessThanOrEqual(3);
  for (let i = 0; i < n; i++) {
    const href = await cards.nth(i).locator("a").first().getAttribute("href");
    await page.goto(href!);
    await expect(page.locator(".badge--review")).toHaveCount(0);
    await page.goBack();
  }
  if (n === 0) await expect(page.locator("#articles").getByRole("link", { name: /articles/i })).toBeVisible();
});

// AL1-SPEC-0021 T08, T13, T25: prompt ideas copy the exact text, filter accessibly, and never call an API or a model.
test.describe("Plan for me prompt ideas", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      const copied: string[] = [];
      (window as unknown as { copied: string[] }).copied = copied;
      Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: (t: string) => { copied.push(t); return Promise.resolve(); } } });
      (window as unknown as { dataLayer: unknown[] }).dataLayer = [];
    });
  });

  test("T08 T13 copy puts the exact prompt on the clipboard, reports it, and sends nothing", async ({ page }) => {
    const requests: string[] = [];
    page.on("request", (r) => { if (!r.url().startsWith("http://127.0.0.1") && !r.url().startsWith("http://localhost") && !r.url().startsWith("data:")) requests.push(r.url()); });
    const api: string[] = [];
    page.on("request", (r) => { if (!r.isNavigationRequest() && /\/v1\/|planning|plan-for-me/.test(new URL(r.url()).pathname)) api.push(r.url()); });
    await page.goto("/plan-for-me/ideas/");
    await settle(page);
    const card = page.locator('[data-prompt-card="party-15-guests"]');
    const text = (await card.locator("[data-prompt-text]").textContent())!;
    expect(text).toContain("birthday party for 15 friends");
    await card.getByRole("button", { name: "Copy prompt" }).click();
    await expect(card.getByRole("status")).toHaveText("Prompt copied. Paste it into Plan for me.");
    expect(await page.evaluate(() => (window as unknown as { copied: string[] }).copied)).toEqual([text]);
    const events = await page.evaluate(() => (window as unknown as { dataLayer: Record<string, string>[] }).dataLayer.filter((e) => e.event === "prompt_copy"));
    expect(events).toEqual([{ event: "prompt_copy", prompt_id: "party-15-guests", article_id: "a08" }]);
    expect(api).toEqual([]);
    expect(requests).toEqual([]);
  });

  test("T25 search and category filters, with an accessible empty state", async ({ page }) => {
    await page.goto("/plan-for-me/ideas/");
    await settle(page);
    const cards = page.locator("[data-prompt-card]");
    const total = await cards.count();
    expect(total).toBeGreaterThanOrEqual(9);
    await page.getByRole("button", { name: "Education" }).click();
    await expect(page.getByRole("button", { name: "Education" })).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("[data-prompt-card]:visible")).toHaveCount(2);
    await page.getByRole("button", { name: "All" }).click();
    await page.getByRole("searchbox", { name: "Search prompts" }).fill("moving");
    await expect(page.locator("[data-prompt-card]:visible")).toHaveCount(1);
    await page.getByRole("searchbox", { name: "Search prompts" }).fill("zzzz-nothing");
    await expect(page.locator("[data-prompt-card]:visible")).toHaveCount(0);
    await expect(page.getByText("No prompts match.")).toBeVisible();
  });

  test("an article shows its prompt with the example open and links to the template", async ({ page }) => {
    await page.goto("/articles/party-planning-checklist/");
    await settle(page);
    const card = page.locator('[data-prompt-card="party-15-guests"]');
    await expect(card.getByText("Try it with Plan for me")).toBeVisible();
    await expect(card.getByText("Example prepared in advance. Your results may differ.")).toBeVisible();
    await expect(card.getByRole("link", { name: /Template: / })).toHaveAttribute("href", "/templates/birthday-party/");
    await expect(card.getByRole("link", { name: /Read the guide/ })).toHaveCount(0);
  });

  test("template cards add to Hey Genda through the Web app's preview, and say so", async ({ page }) => {
    await page.goto("/templates/birthday-party/");
    await settle(page);
    const add = page.getByRole("link", { name: "Add to Hey Genda" });
    await expect(add).toHaveAttribute("href", /\/todo\/template\/birthday-party$/);
    await page.evaluate(() => document.addEventListener("click", (e) => e.preventDefault(), true));
    await add.click();
    const events = await page.evaluate(() => (window as unknown as { dataLayer: Record<string, string>[] }).dataLayer.filter((e) => e.event === "template_import_click"));
    expect(events).toEqual([{ event: "template_import_click", template_id: "birthday-party" }]);
  });

  test("an article's own template card adds to Hey Genda and names the article", async ({ page }) => {
    await page.goto("/articles/party-planning-checklist/");
    await settle(page);
    const card = page.locator('article [data-template-card="birthday-party"]');
    await expect(card).toBeVisible();
    await card.getByRole("checkbox").first().check();
    await expect(card.getByRole("checkbox").first()).toBeChecked();
    await page.evaluate(() => document.addEventListener("click", (e) => e.preventDefault(), true));
    await card.getByRole("link", { name: "Add to Hey Genda" }).click();
    const events = await page.evaluate(() => (window as unknown as { dataLayer: Record<string, string>[] }).dataLayer.filter((e) => e.event === "template_import_click"));
    expect(events).toEqual([{ event: "template_import_click", template_id: "birthday-party", article_id: "a08" }]);
  });
});

// T21 (AL1-SPEC-0021): Google Tag Manager GTM-PWVSNPPG exists only in the production variant, and only after consent.
// The prod variant is built with test operator details (tools/analytics_fixture.py) and served from a fake origin with
// the production CSP; Google's hosts are answered locally, so nothing leaves the machine.
test.describe("T21 production analytics wait for consent", () => {
  const ORIGIN = "https://heygenda.test";
  let dir = "";
  let csp = "";

  test.beforeAll(() => {
    dir = fs.mkdtempSync(path.join(os.tmpdir(), "heygenda-analytics-"));
    const gtm = execFileSync(process.env.PYTHON ?? "python", ["-I", "tools/analytics_fixture.py", dir], { encoding: "utf8" }).trim().split("\n").pop();
    expect(gtm).toBe("GTM-PWVSNPPG");
    const prod = fs.readFileSync("nginx/snippets/env-prod.inc", "utf8");
    csp = /Content-Security-Policy "([^"]+)"/.exec(prod)![1];
  });
  test.afterAll(() => { if (dir) fs.rmSync(dir, { recursive: true, force: true }); });

  type Seen = { google: string[] };
  async function serveProd(page: import("@playwright/test").Page): Promise<Seen> {
    const seen: Seen = { google: [] };
    await page.route(`${ORIGIN}/**`, async (route) => {
      let p = decodeURIComponent(new URL(route.request().url()).pathname);
      if (p.endsWith("/")) p += "index.html";
      const file = path.join(dir, p);
      const ok = file.startsWith(dir + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile();
      const types: Record<string, string> = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml" };
      await route.fulfill({ status: ok ? 200 : 404, body: fs.readFileSync(ok ? file : path.join(dir, "404.html")),
        headers: { "content-type": types[path.extname(ok ? file : "x.html")] ?? "application/octet-stream", "content-security-policy": csp } });
    });
    await page.route(/^https:\/\/([a-z0-9-]+\.)*(googletagmanager|google-analytics|analytics\.google)\.com\//, async (route) => {
      seen.google.push(route.request().url());
      await route.fulfill({ status: 200, contentType: "text/javascript", body: "window.__gtmLoaded = (window.__gtmLoaded || 0) + 1;" });
    });
    return seen;
  }
  const dataLayer = (page: import("@playwright/test").Page) =>
    page.evaluate(() => ((window as unknown as { dataLayer?: unknown[] }).dataLayer ?? []).map((e) => JSON.stringify(e)));

  test("before consent nothing goes to Google; Accept loads the container, which receives the events", async ({ page }) => {
    const seen = await serveProd(page);
    await page.goto(`${ORIGIN}/templates/`);
    const banner = page.getByRole("region", { name: "Cookie consent" });
    await expect(banner).toBeVisible();
    await page.locator('[data-template-card="weekly-groceries"] summary').click();
    expect((await dataLayer(page)).some((e) => e.includes('"event":"template_preview"'))).toBe(true);
    expect(seen.google).toEqual([]);
    expect(await page.context().cookies()).toEqual([]);

    await banner.getByRole("button", { name: "Accept" }).click();
    await expect.poll(() => seen.google.length).toBe(1);
    expect(seen.google[0]).toBe("https://www.googletagmanager.com/gtm.js?id=GTM-PWVSNPPG");
    await expect.poll(() => page.evaluate(() => (window as unknown as { __gtmLoaded?: number }).__gtmLoaded)).toBe(1);
    const layer = await dataLayer(page);
    // The event from before the choice is still in the queue the container reads; analytics only is granted.
    expect(layer.some((e) => e.includes('"event":"template_preview"'))).toBe(true);
    expect(layer.some((e) => e.includes('"event":"gtm.js"'))).toBe(true);
    expect(layer.some((e) => e.includes('"update"') && e.includes('"analytics_storage":"granted"'))).toBe(true);
    expect(layer.some((e) => e.includes('"ad_storage":"granted"'))).toBe(false);

    // A stored Accept loads the container on the next page without asking again.
    await page.goto(`${ORIGIN}/`);
    await expect(banner).toBeHidden();
    await expect.poll(() => seen.google.length).toBe(2);
  });

  test("Decline keeps Google out for the rest of the visit", async ({ page }) => {
    const seen = await serveProd(page);
    await page.goto(`${ORIGIN}/templates/`);
    await page.getByRole("region", { name: "Cookie consent" }).getByRole("button", { name: "Decline" }).click();
    await page.locator('[data-template-card="weekly-groceries"] summary').click();
    await page.goto(`${ORIGIN}/`);
    await expect(page.getByRole("region", { name: "Cookie consent" })).toBeHidden();
    expect(seen.google).toEqual([]);
  });

  test("the dev variant has no container, no banner and no event queue", async ({ page }) => {
    const google: string[] = [];
    page.on("request", (r) => { if (/google/.test(new URL(r.url()).hostname)) google.push(r.url()); });
    await page.goto("/templates/");
    await settle(page);
    await expect(page.locator("#consent")).toHaveCount(0);
    expect(await page.evaluate(() => typeof (window as unknown as { dataLayer?: unknown }).dataLayer)).toBe("undefined");
    expect(google).toEqual([]);
  });
});

test("AL1-SPEC-0023 pricing: annual by default, monthly on toggle without reload", async ({ page }) => {
  await page.goto("/pricing/");
  const personal = page.locator('.plan[data-plan="personal"]');
  await expect(personal.locator('.plan-price:not([hidden])')).toHaveText(/€30\s*per year/);
  await expect(personal.getByText("€2.50 a month, billed €30 once a year")).toBeVisible();
  const monthly = page.getByRole("button", { name: "Monthly" });
  await monthly.click();
  await expect(monthly).toHaveAttribute("aria-pressed", "true");
  await expect(personal.locator('.plan-price:not([hidden])')).toHaveText(/€5\s*per month/);
  await expect(page.locator('.plan[data-plan="family"] .plan-price:not([hidden])')).toHaveText(/€10\s*per month/);
  await page.getByRole("button", { name: /Annual/ }).click();
  await expect(page.locator('.plan[data-plan="family"] .plan-price:not([hidden])')).toHaveText(/€60\s*per year/);
});

test("AL1-SPEC-0023 legal pages open without sign-in from the footer", async ({ page, request }) => {
  for (const slug of ["legal", "privacy", "terms", "cookies", "contact"]) {
    expect((await request.get(`/${slug}/`)).status(), slug).toBe(200);
  }
  await page.goto("/");
  await page.locator(".site-footer").getByRole("link", { name: "Legal notice" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Legal notice");
  await expect(page.locator('a[href="tel:+31626271235"]')).toBeVisible();
});
