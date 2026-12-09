// Marketing captures of the Web app (AL1-SPEC-0014 §9): the real app, a fresh guest profile (data stays in that
// throwaway browser profile), the shared synthetic dataset entered through the app's own controls, the default
// mountain background, English locale, a fixed date and the system theme following the requested color scheme.
//
//   node tools/capture/web.cjs <light|dark> <outdir> [baseUrl=https://app.heygenda.dev]
//
// Writes web-myday-<theme>.png and web-lists-<theme>.png at 1024×640 CSS px, device scale 2 (2048×1280).
//
// The website shows the product as customers get it: the build of app.heygenda.dev, with the runtime config's
// environment set to "prod" for this browser only (the same build serves Hey Genda prod), so the header carries
// no DEV badge. The capture checks the header reads "Hey Genda" without "DEV" before taking any picture.
const path = require("node:path");
const fs = require("node:fs");
const { chromium, expect } = require("@playwright/test");

const [theme, outdir, base = "https://app.heygenda.dev"] = process.argv.slice(2);
const dataset = JSON.parse(fs.readFileSync(path.join(__dirname, "../../config/screenshot-dataset.json"), "utf8"));
const TODAY = new Date("2026-11-30T10:00:00+01:00");
const iso = (days) => new Date(TODAY.getTime() + days * 86400000).toISOString().slice(0, 10);

(async () => {
  fs.mkdirSync(outdir, { recursive: true });
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1024, height: 640 }, deviceScaleFactor: 2, colorScheme: theme,
    locale: dataset.locale, timezoneId: "Europe/Berlin", reducedMotion: "reduce" });
  const live = await (await context.request.get(base + "/config.json")).json().catch(() => ({}));
  await context.route("**/config.json", (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify({ ...live, environment: "prod" }) }));
  const page = await context.newPage();
  await page.clock.setFixedTime(TODAY);
  page.on("dialog", (d) => void d.accept());
  await page.goto(base + "/todo/myday");
  await expect(page.getByRole("heading", { name: "My Day" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-background", "on"); // the mountain picture (default)
  await expect(page.getByRole("banner")).toContainText("Hey Genda");
  await expect(page.getByRole("banner").getByText("DEV", { exact: true })).toHaveCount(0);
  // The one-time note about browser storage is dismissed as a visitor would (it does not change the app).
  const note = page.getByRole("note").getByRole("button", { name: "Dismiss" })
    .or(page.getByRole("complementary", { name: /kept in this browser/ }).getByRole("button", { name: "Got it" }));
  if (await note.isVisible().catch(() => false)) await note.click();

  const details = page.getByRole("complementary", { name: "Task details" });
  const esc = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rowOf = (title) => page.locator("li.task").filter({ has: page.getByRole("checkbox", { name: `Complete ${title}`, exact: true }) }).first();
  let tick = 0;
  async function addTask(task, inMyDay) {
    // One second per task keeps the creation order (and so the sort order) the same in every run.
    await page.clock.setFixedTime(new Date(TODAY.getTime() + 1000 * ++tick));
    await page.getByLabel("Add a task").fill(task.title);
    await page.getByLabel("Add a task").press("Enter");
    await expect(rowOf(task.title)).toBeVisible();
    const needsDetails = task.due !== undefined || task.steps || task.repeat || (inMyDay && task.list);
    if (needsDetails) {
      await rowOf(task.title).getByRole("button", { name: new RegExp("^" + esc(task.title)) }).first().click(); // nosemgrep: javascript.lang.security.audit.detect-non-literal-regexp.detect-non-literal-regexp -- esc() escapes the fixed screenshot data
      if (task.due !== undefined) await details.getByRole("textbox", { name: "Due date" }).fill(iso(task.due));
      for (const step of task.steps || []) {
        await details.getByLabel("Add a step").fill(step);
        await details.getByLabel("Add a step").press("Enter");
        await expect(details.getByText(step, { exact: true })).toBeVisible();
      }
      if (task.repeat === "weekly") await details.getByLabel("Repeat").selectOption("Weekly");
      if (inMyDay) await details.getByRole("button", { name: "Add to My Day" }).click();
      await details.getByRole("button", { name: "Close details" }).click();
    }
    const row = rowOf(task.title);
    if (task.important) await row.getByRole("button", { name: "Mark important" }).click();
    if (task.done) await row.getByRole("checkbox").click();
  }

  async function openList(name) {
    await page.getByRole("link", { name: new RegExp("^" + esc(name) + "( \\d+)?$") }).first().click(); // nosemgrep: javascript.lang.security.audit.detect-non-literal-regexp.detect-non-literal-regexp -- esc() escapes the fixed screenshot data
    await expect(page.getByRole("heading", { name })).toBeVisible();
  }

  process.on("unhandledRejection", () => {});
  globalThis.__page = page;
  try {
  for (const list of dataset.lists) {
    // The sidebar shows the name field after "Add a list" (the + next to My lists, AL1-SPEC-0024 §4).
    if (!(await page.getByLabel("New list").isVisible().catch(() => false))) await page.getByRole("button", { name: "Add a list" }).click();
    await page.getByLabel("New list").fill(list.name);
    await page.getByLabel("New list").press("Enter");
    await expect(page.getByRole("heading", { name: list.name })).toBeVisible();
    for (const task of list.tasks) await addTask(task, false);
  }
  // My Day: tasks that belong to a list are created there and added to My Day.
  for (const task of dataset.myDay.filter((t) => t.list)) {
    await openList(task.list);
    await addTask(task, true);
  }
  } catch (e) { await page.screenshot({ path: path.join(outdir, "failure.png") }); throw e; }
  await page.goto(base + "/todo/myday");
  for (const task of dataset.myDay.filter((t) => !t.list)) await addTask(task, false);
  async function quiet() {
    // Close the Undo message after completing a task, as a visitor would; move the pointer away.
    const toast = page.getByRole("status").getByRole("button", { name: /dismiss|close/i });
    if (await toast.count()) await toast.first().click().catch(() => {});
    await page.mouse.move(0, 0);
    await page.waitForTimeout(800);
  }
  await quiet();
  await page.screenshot({ path: path.join(outdir, `web-myday-${theme}.png`) });

  await openList("Summer vacation");
  await quiet();
  await page.screenshot({ path: path.join(outdir, `web-lists-${theme}.png`) });
  console.log(JSON.stringify({ theme, version: live.version || "unknown" }));
  await browser.close();
})().catch(async (e) => { console.error(e); process.exit(1); });
