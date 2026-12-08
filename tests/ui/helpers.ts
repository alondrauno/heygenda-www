import { expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

export const DIST = path.resolve("dist/dev");

/** Every public route of the built dev site (index.html files), plus the 404 page. */
export function routes(): string[] {
  const out: string[] = [];
  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.name === "index.html") out.push("/" + path.relative(DIST, dir).split(path.sep).join("/") + (dir === DIST ? "" : "/"));
    }
  };
  walk(DIST);
  return out.map((r) => r.replace(/^\/\/$/, "/")).sort();
}

export const KEY_ROUTES = ["/", "/features/", "/pricing/", "/downloads/", "/faq/", "/articles/", "/templates/", "/about/", "/legal/", "/cookies/", "/contact/"];
/** AL1-SPEC-0014 §12 viewport matrix (CSS px). */
export const VIEWPORTS: [number, number][] = [[320, 568], [360, 800], [390, 844], [430, 932], [768, 1024], [1024, 768],
  [1280, 720], [1440, 900], [1920, 1080], [2560, 1440]];
export const THEMES = ["light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

/** Choose a theme the way a visitor does: the stored choice is read by main.js before the first paint. */
export async function useTheme(page: Page, theme: Theme | "system") {
  await page.addInitScript((t) => {
    try { if (t === "system") localStorage.removeItem("a1.theme"); else localStorage.setItem("a1.theme", t); } catch { /* blocked */ }
  }, theme);
}

/** The page is ready to measure: loaded, fonts ready, every displayed image finished (network idle is not used: Firefox
 * may keep a connection open). */
export async function settle(page: Page) {
  await page.waitForLoadState("load");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => Array.from(document.images)
    .filter((img) => img.offsetParent !== null && img.loading !== "lazy" && !img.src.startsWith("data:"))
    .every((img) => img.complete));
}

export async function noHorizontalOverflow(page: Page) {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(extra, "horizontal document overflow (px)").toBeLessThanOrEqual(0);
}

/** Images that are displayed must have loaded (lazy ones are scrolled into view first). */
export async function noBrokenImages(page: Page) {
  const broken = await page.evaluate(async () => {
    const imgs = Array.from(document.images).filter((img) => img.offsetParent !== null);
    for (const img of imgs) { img.loading = "eager"; }
    await Promise.all(imgs.map((img) => img.complete ? null : new Promise((r) => { img.onload = img.onerror = r; })));
    return imgs.filter((img) => !img.naturalWidth).map((img) => img.currentSrc || img.src);
  });
  expect(broken, "broken images").toEqual([]);
}

export type Box = { x: number; y: number; width: number; height: number };
export async function boxes(page: Page, selector: string): Promise<Box[]> {
  return page.locator(selector).evaluateAll((nodes) => nodes.map((n) => {
    const r = n.getBoundingClientRect();
    return { x: r.x, y: r.y + window.scrollY, width: r.width, height: r.height };
  }));
}

export function spread(values: number[]) {
  return Math.max(...values) - Math.min(...values);
}
