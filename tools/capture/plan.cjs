// Real Plan for me captures for the articles (AL1-SPEC-0021 §4 item 1, §9): the website's exact prompt entered in Plan
// for me, the plan the live AI provider returned for it, the saved list, and the article's template import preview.
// Each prompt gets a fresh synthetic account (example.com, sign-in code from the Dev Mailpit sink) and exactly one
// generation; nothing is retried automatically, so the AI spend stays at one call per prompt. Light and dark are the
// same state: the theme follows the system color scheme, switched between the two captures. Never against prod.
// The pictures show the product as customers get it: the runtime config's environment is "prod" for this browser only
// (the same build serves Hey Genda prod; the API stays Dev's), so the header carries no DEV badge, which is checked.
//
//   ssh -L 8025:127.0.0.1:8025 deploy@<dev backend>     (Mailpit sink of Dev)
//   GRANT_COMMAND='ssh … plan grant -tenant {tenant} …' node tools/capture/plan.cjs <outdir> <promptId>[:<templateId>] ... [--base https://app.heygenda.dev]
//
// Writes plan-<promptId>-{prompt,result,list}-{light,dark}.png and template-<templateId>-{light,dark}.png at
// 1024×768 CSS px, device scale 2, and <outdir>/run.json (accounts are synthetic; generate calls counted per prompt).
const path = require("node:path");
const fs = require("node:fs");
const { execSync } = require("node:child_process");
const { chromium, expect } = require("@playwright/test");

const args = process.argv.slice(2);
const baseAt = args.indexOf("--base");
const BASE = baseAt >= 0 ? args.splice(baseAt, 2)[1] : "https://app.heygenda.dev";
if (/heygenda\.com/.test(BASE)) throw new Error("never against prod");
const MAILPIT = process.env.MAILPIT_URL || "http://127.0.0.1:8025";
// ssh deploy@<dev backend> sudo docker compose --project-directory <backend directory on the host> exec -T api /api plan grant
//   -tenant {tenant} -plan personal -reason dev-screenshots -days 1
const GRANT = process.env.GRANT_COMMAND || "";
// --prompts config/prompts.json: check the filled-in text against the website's, and type it when the app lacks the id.
const promptsAt = args.indexOf("--prompts");
const TEXTS = promptsAt >= 0
  ? Object.fromEntries(JSON.parse(fs.readFileSync(args.splice(promptsAt, 2)[1], "utf8")).prompts.map((p) => [p.id, p.text])) : {};

const [outdir, ...jobs] = args;

async function appKnows(page, id) {
  await page.goto(BASE + "/todo/plan/" + id);
  const topic = page.getByRole("dialog", { name: "Plan for me" }).getByLabel("What do you want to plan?");
  await expect(topic).toBeVisible();
  await page.waitForTimeout(500);
  return (await topic.inputValue()) !== "";
}

async function codeFor(email, since) {
  for (let i = 0; i < 120; i++) {
    const r = await (await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}&limit=5`)).json();
    for (const m of r.messages || []) {
      if (Date.parse(m.Created) + 20000 < since) continue;
      const msg = await (await fetch(`${MAILPIT}/api/v1/message/${m.ID}`)).json();
      const found = /\b(\d{6})\b/.exec(`${msg.Text} ${msg.Subject}`);
      if (found) return found[1];
    }
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error("no sign-in code in Mailpit");
}

async function shoot(page, file) {
  for (const theme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme: theme });
    await page.mouse.move(0, 0);
    await page.waitForTimeout(700);
    await page.screenshot({ path: path.join(outdir, `${file}-${theme}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function dismissNotes(page) {
  const note = page.getByRole("note").getByRole("button", { name: "Dismiss" });
  if (await note.isVisible().catch(() => false)) await note.click();
  const banner = page.locator("[role=status], [role=alert], .banner").getByRole("button", { name: /dismiss|close|×/i });
  for (const b of await banner.all()) await b.click().catch(() => {});
}

(async () => {
  fs.mkdirSync(outdir, { recursive: true });
  const runFile = path.join(outdir, "run.json");
  const run = fs.existsSync(runFile) ? JSON.parse(fs.readFileSync(runFile, "utf8")) : { base: BASE, prompts: {} };
  const browser = await chromium.launch();
  for (const job of jobs) {
    const [promptId, templateId] = job.split(":");
    const email = `shots-${promptId.slice(0, 20)}-${Date.now().toString(36)}@example.com`;
    const context = await browser.newContext({ viewport: { width: 1024, height: 768 }, deviceScaleFactor: 2, colorScheme: "light",
      locale: "en-US", timezoneId: "Europe/Berlin", reducedMotion: "reduce" });
    const live = await (await context.request.get(BASE + "/config.json")).json().catch(() => ({}));
    await context.route("**/config.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify({ ...live, environment: "prod" }) }));
    const page = await context.newPage();
    let calls = 0;
    page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/v1/planning/generate")) calls++; });
    const record = { account: "synthetic example.com address", captured: new Date().toISOString(), generateCalls: 0 };
    try {
      await page.goto(BASE + "/auth?next=/account");
      await page.getByLabel("Email address").fill(email);
      const since = Date.now();
      await page.getByRole("button", { name: "Continue with email" }).click();
      await page.getByLabel("6-digit code").fill(await codeFor(email, since));
      await page.getByRole("button", { name: "Verify and continue" }).click();
      await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
      await page.getByLabel(/I agree to the/).check();
      await page.getByRole("button", { name: "Create account" }).click();
      await page.getByRole("button", { name: "Create my personal space" }).click();
      await expect(page.getByRole("button", { name: /Turn on Cloud Sync/ })).toBeVisible();
      // Cloud Sync is a paid feature: the synthetic space gets a one-day Personal grant on Dev (as the live tests do).
      const session = await page.evaluate(async () => (await fetch("/api/v1/browser/session",
        { headers: { "X-HeyGenda-Browser": "1", Accept: "application/json" }, credentials: "same-origin" })).json());
      const tenant = session.memberships.find((m) => m.type === "personal").id;
      if (!/^[0-9a-f-]{36}$/.test(tenant) || !GRANT) throw new Error("no space id or GRANT_COMMAND");
      execSync(GRANT.replace("{tenant}", tenant), { stdio: "ignore" });
      await page.getByRole("button", { name: /Turn on Cloud Sync/ }).click();
      await page.getByRole("button", { name: "Turn on", exact: true }).click();
      await page.waitForTimeout(2000);
      await page.goto(BASE + "/todo/myday");
      await expect(page.getByRole("heading", { name: "My Day" })).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-background", "on"); // the mountain picture (default)
      await expect(page.getByRole("link", { name: /^Synced$/ })).toBeVisible({ timeout: 30000 });
      await expect(page.getByRole("banner")).toContainText("Hey Genda");
      await expect(page.getByRole("banner").getByText("DEV", { exact: true })).toHaveCount(0);
      await dismissNotes(page);

      const dialog = page.getByRole("dialog", { name: "Plan for me" });
      const topic = dialog.getByLabel("What do you want to plan?");
      if (TEXTS[promptId] && !(await appKnows(page, promptId))) {
        // A prompt the deployed app does not list yet: Plan for me opened as usual, the website's exact text typed in.
        await page.goto(BASE + "/todo/myday");
        await page.getByRole("button", { name: "Plan for me" }).click();
        await topic.fill(TEXTS[promptId]);
        record.typed = true;
      } else {
        await page.goto(BASE + "/todo/plan/" + promptId);
      }
      await expect(topic).not.toHaveValue("");
      if (TEXTS[promptId]) await expect(topic).toHaveValue(TEXTS[promptId]);
      record.prompt = await topic.inputValue();
      await expect(dialog.getByRole("button", { name: "Create my plan" })).toBeEnabled();
      await shoot(page, `plan-${promptId}-prompt`);

      await dialog.getByRole("button", { name: "Create my plan" }).click();
      const preview = page.getByRole("dialog", { name: "Your plan" });
      await expect(preview.getByLabel("List name")).toBeVisible({ timeout: 90000 });
      record.title = await preview.getByLabel("List name").inputValue();
      record.tasks = [];
      for (let i = 1; i <= 40; i++) {
        const t = preview.getByLabel(`Task ${i}`, { exact: true });
        if (!(await t.count())) break;
        record.tasks.push(await t.inputValue());
      }
      await shoot(page, `plan-${promptId}-result`);

      await preview.getByRole("button", { name: "Save as a list" }).click();
      await expect(page).toHaveURL(/\/todo\/list\//);
      await expect(page.getByText(/Plan saved/)).toBeVisible();
      await expect(page.getByText(/Plan saved/)).toBeHidden({ timeout: 30000 }).catch(async () => {
        const close = page.getByRole("status").getByRole("button", { name: /dismiss|close/i });
        if (await close.count()) await close.first().click();
      });
      await shoot(page, `plan-${promptId}-list`);

      if (templateId) {
        await page.goto(BASE + "/todo/template/" + templateId);
        await expect(page.getByRole("button", { name: "Add as a new list" })).toBeVisible();
        await shoot(page, `template-${templateId}`);
        record.template = templateId;
      }
    } catch (e) {
      await page.screenshot({ path: path.join(outdir, `failure-${promptId}.png`) }).catch(() => {});
      record.error = String(e).slice(0, 400);
    }
    record.generateCalls = calls;
    run.prompts[promptId] = record;
    fs.writeFileSync(runFile, JSON.stringify(run, null, 2));
    console.log(promptId, record.error ? "FAILED " + record.error : `ok, ${record.tasks.length} tasks`, `calls=${calls}`);
    await context.close();
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
