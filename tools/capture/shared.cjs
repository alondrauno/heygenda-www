// Real captures of a shared list in the Hey Genda Web app on Dev for the shared-lists feature page (AL1-SPEC-0010 §4.1).
// Two fresh synthetic accounts (example.com, sign-in codes from the Dev Mailpit sink): the owner creates a "Together"
// list, adds the tasks and invites the second account by email; the second account opens the invitation link from
// that email, joins and ticks two tasks; the owner's view is then captured in light and dark. No AI, no paid plan:
// shared lists are free. Never against prod. The runtime config's environment is "prod" for this browser only, so the
// header shows Hey Genda without the DEV badge (checked).
//
//   ssh -N -L 8025:127.0.0.1:8025 deploy@<dev backend>     (Mailpit sink of Dev)
//   node tools/capture/shared.cjs <outdir> [--base https://app.heygenda.dev]
//
// Writes shared-together-{light,dark}.png at 1024×768 CSS px, device scale 2, and <outdir>/shared-run.json.
const path = require("node:path");
const fs = require("node:fs");
const { chromium, expect } = require("@playwright/test");

const args = process.argv.slice(2);
const baseAt = args.indexOf("--base");
const BASE = baseAt >= 0 ? args.splice(baseAt, 2)[1] : "https://app.heygenda.dev";
if (/heygenda\.com/.test(BASE)) throw new Error("never against prod");
const MAILPIT = process.env.MAILPIT_URL || "http://127.0.0.1:8025";
const [outdir] = args;
const LIST = "Weekend groceries";
const TASKS = ["Bread and butter", "Fresh vegetables", "Milk and eggs", "Coffee beans", "Something for Sunday breakfast"];
const TICKED = TASKS.slice(0, 2);

async function mail(email, since, pattern) {
  for (let i = 0; i < 120; i++) {
    const r = await (await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}&limit=10`)).json();
    for (const m of r.messages || []) {
      if (Date.parse(m.Created) + 20000 < since) continue;
      const msg = await (await fetch(`${MAILPIT}/api/v1/message/${m.ID}`)).json();
      const found = pattern.exec(`${msg.Subject} ${msg.Text}`);
      if (found) return found[1];
    }
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error(`no matching email for ${email} in Mailpit`);
}

async function account(browser, email) {
  const context = await browser.newContext({ viewport: { width: 1024, height: 768 }, deviceScaleFactor: 2, colorScheme: "light",
    locale: "en-US", timezoneId: "Europe/Berlin", reducedMotion: "reduce" });
  const live = await (await context.request.get(BASE + "/config.json")).json().catch(() => ({}));
  await context.route("**/config.json", (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify({ ...live, environment: "prod" }) }));
  const page = await context.newPage();
  page.on("dialog", (d) => void d.accept());
  await page.goto(BASE + "/auth?next=/account");
  await page.getByLabel("Email address").fill(email);
  const since = Date.now();
  await page.getByRole("button", { name: "Continue with email" }).click();
  await page.getByLabel("6-digit code").fill(await mail(email, since, /\b(\d{6})\b/));
  await page.getByRole("button", { name: "Verify and continue" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.getByLabel(/I agree to the/).check();
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "Create my personal space" }).click();
  await expect(page.getByRole("button", { name: /Turn on Cloud Sync/ })).toBeVisible();
  return { context, page };
}

async function dismissNotes(page) {
  const note = page.getByRole("note").getByRole("button", { name: "Dismiss" })
    .or(page.getByRole("complementary", { name: /kept in this browser/ }).getByRole("button", { name: "Got it" }));
  if (await note.first().isVisible().catch(() => false)) await note.first().click();
}

(async () => {
  if (!outdir) throw new Error("usage: node tools/capture/shared.cjs <outdir> [--base url]");
  fs.mkdirSync(outdir, { recursive: true });
  const stamp = Date.now().toString(36);
  const ownerEmail = `shots-shared-owner-${stamp}@example.com`;
  const friendEmail = `shots-shared-friend-${stamp}@example.com`;
  const run = { base: BASE, captured: new Date().toISOString(), accounts: "synthetic example.com addresses", list: LIST, tasks: TASKS, ticked: TICKED };
  const browser = await chromium.launch();
  try {
    const owner = await account(browser, ownerEmail);
    const page = owner.page;
    await page.goto(BASE + "/todo/myday");
    await expect(page.getByRole("banner")).toContainText("Hey Genda");
    await expect(page.getByRole("banner").getByText("DEV", { exact: true })).toHaveCount(0);
    await expect(page.locator("html")).toHaveAttribute("data-background", "on"); // the mountain picture (default)
    await dismissNotes(page);
    await page.getByRole("button", { name: "New shared list" }).click();
    const dialog = page.getByRole("dialog", { name: "New shared list" });
    await dialog.getByLabel("Name").fill(LIST);
    await expect(dialog.getByRole("radio", { name: /Together/ })).toBeChecked();
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page.getByRole("heading", { name: LIST })).toBeVisible();
    for (const t of TASKS) {
      await page.getByLabel("Add a shared task").fill(t);
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await expect(page.getByRole("checkbox", { name: `Mark done: ${t}` })).toBeVisible();
    }
    const listUrl = page.url();
    await page.getByLabel("Invite by email").fill(friendEmail);
    const invitedAt = Date.now();
    await page.getByRole("button", { name: "Invite" }).click();
    await expect(page.getByText(`Invitation sent to ${friendEmail}. It works for 7 days.`)).toBeVisible();
    const link = await mail(friendEmail, invitedAt, /(https:\/\/[^\s]+\/shared\/join#[A-Za-z0-9_.-]+)/);
    if (!link.startsWith(BASE + "/shared/join#")) throw new Error("the invitation link is not for " + BASE);

    const friend = await account(browser, friendEmail);
    await friend.page.goto(link);
    await expect(friend.page.getByText(LIST)).toBeVisible({ timeout: 15000 });
    await friend.page.getByRole("button", { name: "Join the list" }).click();
    await expect(friend.page.getByRole("heading", { name: LIST })).toBeVisible();
    for (const t of TICKED) {
      await friend.page.getByRole("checkbox", { name: `Mark done: ${t}` }).check();
      await expect(friend.page.getByRole("checkbox", { name: `Mark not done: ${t}` })).toBeChecked();
    }
    await friend.page.waitForTimeout(1500);
    await friend.context.close();

    await page.goto(listUrl);
    await expect(page.getByRole("heading", { name: LIST })).toBeVisible();
    await expect(page.getByText(`${TICKED.length} of ${TASKS.length} done`)).toBeVisible({ timeout: 30000 });
    await expect(page.getByText(/Shared with 1 person/)).toBeVisible();
    await dismissNotes(page);
    for (const theme of ["light", "dark"]) {
      await page.emulateMedia({ colorScheme: theme });
      await page.mouse.move(0, 0);
      await page.waitForTimeout(700);
      await page.screenshot({ path: path.join(outdir, `shared-together-${theme}.png`) });
    }
    await owner.context.close();
    run.ok = true;
  } catch (e) {
    run.error = String(e).slice(0, 400);
    process.exitCode = 1;
  } finally {
    fs.writeFileSync(path.join(outdir, "shared-run.json"), JSON.stringify(run, null, 2));
    await browser.close();
  }
  console.log(run.ok ? "ok" : "FAILED " + run.error);
})();
