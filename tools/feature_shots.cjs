// Adds a real capture pair (light and dark) from tools/capture/*.cjs to a feature page (AL1-SPEC-0010 §4.1).
//
//   node tools/feature_shots.cjs <capture dir> <name> --source "<repo@commit on host>" --alt "<alt text>"
//
// Reads <capture dir>/<name>-{light,dark}.png and <capture dir>/shared-run.json (capture date). The captures are never
// edited: each is resized by Chromium's canvas at its aspect ratio to WebP at 720 and 1440 px and to a 720 px PNG
// fallback, in public/images/features/. config/feature-shots.json records the files, size, the original's checksum,
// the capture date, the source build, the command and the alt text. Run it again after a new capture.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { chromium } = require("@playwright/test");

const root = path.resolve(__dirname, "..");
const [dir, name, ...rest] = process.argv.slice(2);
const opts = {};
for (let i = 0; i < rest.length; i += 2) opts[rest[i].replace(/^--/, "")] = rest[i + 1];
if (!dir || !/^[a-z0-9-]+$/.test(name || "") || !opts.source || !opts.alt) {
  console.error('usage: node tools/feature_shots.cjs <capture dir> <name> --source "repo@commit on host" --alt "..."');
  process.exit(2);
}
const run = JSON.parse(fs.readFileSync(path.join(dir, "shared-run.json"), "utf8"));
if (!run.ok) throw new Error("the capture run did not finish");
const outDir = path.join(root, "public/images/features");
fs.mkdirSync(outDir, { recursive: true });
const manifestPath = path.join(root, "config/feature-shots.json");
const manifest = fs.existsSync(manifestPath) ? JSON.parse(fs.readFileSync(manifestPath, "utf8")) : { shots: {} };
manifest.$comment = "Real captures of the Hey Genda apps on Dev for the feature pages (tools/capture/shared.cjs, " +
  "tools/feature_shots.cjs): synthetic example.com accounts, light and dark of the same state. AL1-SPEC-0010 §4.1.";
const sha = (buf) => crypto.createHash("sha256").update(buf).digest("hex");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const themes = {};
  for (const theme of ["light", "dark"]) {
    const original = fs.readFileSync(path.join(dir, `${name}-${theme}.png`));
    const files = {}, webp = {};
    let height;
    for (const w of [720, 1440]) {
      const out = await page.evaluate(async ({ b64, w }) => {
        const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
        const h = Math.round(img.naturalHeight * w / img.naturalWidth);
        const c = document.createElement("canvas"); c.width = w; c.height = h;
        const ctx = c.getContext("2d"); ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
        ctx.drawImage(img, 0, 0, w, h);
        return { png: c.toDataURL("image/png").split(",")[1], webp: c.toDataURL("image/webp", 0.86).split(",")[1], h };
      }, { b64: original.toString("base64"), w });
      const file = `${name}-${theme}-${w}`;
      fs.writeFileSync(path.join(outDir, file + ".webp"), Buffer.from(out.webp, "base64"));
      webp[String(w)] = `features/${file}.webp`;
      if (w === 720) {
        fs.writeFileSync(path.join(outDir, file + ".png"), Buffer.from(out.png, "base64"));
        files[String(w)] = `features/${file}.png`;
      }
      height = out.h;
    }
    themes[theme] = { files, webp, width: 1440, height, captureSha256: sha(original), wallpaper: "mountains" };
  }
  await browser.close();
  manifest.shots[name] = { captured: run.captured.slice(0, 10), source: opts.source,
    viewport: "1024×768 CSS px, device scale 2, en-US, Europe/Berlin", command: "node tools/capture/shared.cjs <dir>",
    alt: opts.alt, themes };
  const ordered = { $comment: manifest.$comment, shots: manifest.shots };
  fs.writeFileSync(manifestPath, JSON.stringify(ordered, null, 2) + "\n");
  console.log("added", name);
})().catch((e) => { console.error(e); process.exit(1); });
