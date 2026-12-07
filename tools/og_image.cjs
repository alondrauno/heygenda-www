// The Open Graph image (public/images/og-image.png, 1200×630) rendered by Chromium from the logo and the brand name, so a
// rename never leaves the old name in link previews (AL1-SPEC-0017). Same composition as the approved image: the bird
// on the left, the name, the tagline in the link color and the line below, on the soft lavender-to-peach background.
//
//   node tools/og_image.cjs
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("@playwright/test");

const root = path.resolve(__dirname, "..");
const colors = JSON.parse(fs.readFileSync(path.join(root, "design/tokens/colors.json"), "utf8")).color;
const fonts = JSON.parse(fs.readFileSync(path.join(root, "design/tokens/typography.json"), "utf8")).family.sans;
const logo = fs.readFileSync(path.join(root, "public/images/heygenda-logo-256.png")).toString("base64");
const NAME = "Hey Genda";

const html = `<!doctype html><html><head><style>
  html, body { margin: 0; }
  body { width: 1200px; height: 630px; display: flex; align-items: center; font-family: ${fonts};
    background: linear-gradient(110deg, #FBF9FE 0%, #F7EEF5 60%, #F3E6EE 100%); color: ${colors.text.light}; }
  img { width: 340px; height: 340px; margin: 0 56px 0 90px; }
  h1 { font-size: 104px; font-weight: 600; line-height: 1.05; margin: 0 0 18px; letter-spacing: -0.5px; }
  .tag { font-size: 40px; color: ${colors.link.light}; margin: 0 0 14px; }
  .sub { font-size: 33px; margin: 0; }
</style></head><body>
  <img src="data:image/png;base64,${logo}" alt="">
  <div><h1>${NAME}</h1><p class="tag">Your personal to-do companion</p><p class="sub">Organize your day. Simplify your life.</p></div>
</body></html>`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  const out = path.join(root, "public/images/og-image.png");
  await page.screenshot({ path: out });
  await browser.close();
  console.log(`og-image.png: 1200x630, ${NAME}`);
})().catch((e) => { console.error(e); process.exit(1); });
