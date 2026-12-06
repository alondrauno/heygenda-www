// Adds the real Plan for me captures of tools/capture/plan.cjs to the articles (AL1-SPEC-0021 §4 item 1, §9).
//
//   node tools/article_shots.cjs <capture dir> --source "<repo@commit>" --provider "<provider and model>"
//
// The captures are never edited: each is resized by Chromium's canvas at its aspect ratio to WebP at 720 and 1440 px
// and to a 720 px PNG fallback, in public/images/articles/. config/article-shots.json records, per prompt and template,
// the files, size, checksum of the original, the capture date, the source build, the provider, the number of AI
// generations made for it and the plan's text (for the alt text). Run it again after a new capture: it replaces entries.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { chromium } = require("@playwright/test");

const root = path.resolve(__dirname, "..");
const [dir, ...rest] = process.argv.slice(2);
const opts = {};
for (let i = 0; i < rest.length; i += 2) opts[rest[i].replace(/^--/, "")] = rest[i + 1];
if (!dir || !opts.source || !opts.provider) {
  console.error('usage: node tools/article_shots.cjs <capture dir> --source repo@commit --provider "..."');
  process.exit(2);
}
const run = JSON.parse(fs.readFileSync(path.join(dir, "run.json"), "utf8"));
const outDir = path.join(root, "public/images/articles");
fs.mkdirSync(outDir, { recursive: true });
const manifestPath = path.join(root, "config/article-shots.json");
const manifest = fs.existsSync(manifestPath) ? JSON.parse(fs.readFileSync(manifestPath, "utf8"))
  : { $comment: "", prompts: {}, templates: {} };
manifest.$comment = "Real captures of the Hey Genda Web app on Dev (tools/capture/plan.cjs, tools/article_shots.cjs): the " +
  "website's prompt in Plan for me, the plan the live AI provider returned, the saved list, and the template import " +
  "preview. Synthetic accounts, one generation per prompt. AL1-SPEC-0021 §4 item 1, §9.";
const sha = (buf) => crypto.createHash("sha256").update(buf).digest("hex");
const list = (items) => items.length > 1 ? items.slice(0, -1).join(", ") + " and " + items[items.length - 1] : items.join("");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  async function derive(base) {
    const themes = {};
    for (const theme of ["light", "dark"]) {
      const original = fs.readFileSync(path.join(dir, `${base}-${theme}.png`));
      const files = {}, webp = {};
      let size;
      for (const w of [720, 1440]) {
        const out = await page.evaluate(async ({ b64, w }) => {
          const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
          const h = Math.round(img.naturalHeight * w / img.naturalWidth);
          const c = document.createElement("canvas"); c.width = w; c.height = h;
          const ctx = c.getContext("2d"); ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
          ctx.drawImage(img, 0, 0, w, h);
          return { png: c.toDataURL("image/png").split(",")[1], webp: c.toDataURL("image/webp", 0.86).split(",")[1], h,
            ow: img.naturalWidth, oh: img.naturalHeight };
        }, { b64: original.toString("base64"), w });
        const name = `${base}-${theme}-${w}`;
        fs.writeFileSync(path.join(outDir, name + ".webp"), Buffer.from(out.webp, "base64"));
        webp[String(w)] = `articles/${name}.webp`;
        if (w === 720) {
          fs.writeFileSync(path.join(outDir, name + ".png"), Buffer.from(out.png, "base64"));
          files[String(w)] = `articles/${name}.png`;
        }
        size = { width: out.ow, height: out.oh, w1440: [w, out.h] };
      }
      themes[theme] = { files, webp, width: 1440, height: size.w1440[1], captureSha256: sha(original),
        wallpaper: "mountains" };
    }
    return themes;
  }
  const common = (r) => ({ captured: r.captured.slice(0, 10), source: opts.source, viewport: "1024×768 CSS px, device scale 2, en-US, Europe/Berlin",
    command: "node tools/capture/plan.cjs <dir> <promptId>[:<templateId>]" });
  for (const [id, r] of Object.entries(run.prompts)) {
    if (r.error || !r.tasks || !r.tasks.length) { console.error("skipped", id, r.error || "no tasks"); continue; }
    const tasks = r.tasks.slice(0, 4);
    manifest.prompts[id] = {
      ...common(r), provider: opts.provider, generateCalls: r.generateCalls, prompt: r.prompt, title: r.title, tasks: r.tasks,
      shots: {
        prompt: { alt: `Plan for me in the Hey Genda Web app with the prompt filled in: “${r.prompt}”`,
                  themes: await derive(`plan-${id}-prompt`) },
        result: { alt: `The plan Hey Genda suggested, before saving: “${r.title}” with ${r.tasks.length} tasks, starting with ${list(tasks)}.`,
                  themes: await derive(`plan-${id}-result`) },
        list: { alt: `The saved list “${r.title}” in the Hey Genda Web app, with ${r.tasks.length} tasks.`,
                themes: await derive(`plan-${id}-list`) },
      },
    };
    if (r.template) {
      // The alt text is written at build time from the template's title and tasks (config/templates.json).
      manifest.templates[r.template] = { ...common(r), themes: await derive(`template-${r.template}`) };
    }
    console.log("added", id, r.template || "");
  }
  await browser.close();
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + "\n");
})().catch((e) => { console.error(e); process.exit(1); });
