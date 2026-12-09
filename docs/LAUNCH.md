# Launch checklist and verification

Status of the public website against the readiness spec (AL1-SPEC-0013) and the earlier landing spec, what was verified and how, and what still needs a decision before or after launch. Nothing in the open items was invented on the page; each one is hidden, disabled, or labeled until it is confirmed.

## Open items (owner decisions)

| Item | Current page behavior | To publish |
| --- | --- | --- |
| Payments | Four plans at the approved prices with a "Planned prices. Payments are not open yet" notice; plan buttons lead to the app, sign-in or the demo; no checkout | Payment provider and billing (deferred). Then add a checkout action and remove the notice. |
| Introductory offer, group size, storage | Not shown as an offer; "maximum to be confirmed", "5 GB (to be confirmed)" | Owner decision; update `config/site.json` → `plans`, `planComparison`. |
| Articles | 15 articles in review: visible on dev with an "In review" label, not built on prod | Review each one, set `status: published`. |
| Download destinations | prod: "Coming soon"; dev: the dev-latest builds with checksums | Mark a platform `available` with its official URL and checksum. |
| Feedback on prod | `/feedback/` links the public issue form of this repository | Choose a support channel for prod if it should differ. |
| macOS, iPhone, tablet | "In development", no download | Release builds (Apple repos). |
| Legal notice, Privacy, Terms, Cookies, Contact (AL1-SPEC-0023 §11) | Operator Internal Sea B.V., KVK, VAT, telephone and the four addresses filled in; drafts on dev. **prod publishes neither these pages nor analytics, and `python build.py --release-gate` fails, while `operatorAddress`, `effectiveDate` or `legalReview` is a `[PLACEHOLDER]`** | Business address confirmed by the owner (2026-12-09); file backups kept 90 days after deletion (owner, 2026-12-09; the backup job must enforce it before prod publishes); privacy@ is the owner-confirmed privacy mailbox. The owner accepted the drafts in `src/legal/` as they are (2026-12-09, no external legal review). Left: set the effective date on publication; enforce the 90-day file backup retention; hello@ and support@ delivery tested. |
| Analytics consent | Done in code | Apply the GTM container settings (README) and check with Tag Assistant. |
| Shared lists | Described everywhere as not available yet | Backend and clients (AL1-SPEC-0010). |

## Verified locally (2026-11-29, readiness spec AL1-SPEC-0013)

| Check | Result |
| --- | --- |
| Unit and page tests | 72 passed |
| html-validate on every built page (dev and prod) | No errors |
| Playwright: 20 pages at 1440×900 and 390×844 | HTTP 200, no console errors, no horizontal overflow |
| Internal links on every page | All resolve (test-enforced) |

## Verified locally (2026-11-23)

| Check | Result |
| --- | --- |
| Unit and page tests (`python -m unittest discover -s tests -t .`) | 33 passed |
| Horizontal overflow at 320, 360, 375, 390, 768, 1024, 1440 px | None (measured in real viewports with a scrollbar, which is stricter than phones) |
| 200% zoom (1280 px window → 640 CSS px) and 320 CSS px reflow | No overflow, no clipped controls |
| Home page at 375, 768 and 1440 px | Screenshots in `screenshots/` (refreshed 2026-11-29) |
| Section order | Header, hero, to-do benefits, free apps, how it works, pricing, final CTA, platforms, footer (test-enforced) |
| Text contrast (WCAG AA) | Every text/background pair ≥ 4.5:1; lowest is muted text on lavender at 4.96:1 |
| Anchors, images | Every `#anchor` resolves; every image has alt text and width/height; below-the-fold images lazy-load |
| Third parties | Only the Google Tag Manager container `GTM-PWVSNPPG`, only in the prod variant and after consent (test-enforced); no other external scripts, styles, or fonts |

## Not verified yet (needs Docker, the server, or DNS)

- `docker build` and the container smoke test: run by the `ci` workflow (Docker is not installed on the development machine).
- `docker compose config` of `compose.yaml` and the first run on the dev landing server (heygenda-infra).
- HTTPS for `heygenda.com`, the `www` → apex redirect, and certificate issuance: after DNS points at the host.
- Container restart after a VM reboot: `restart: unless-stopped` is set; test once on the host.
- Rollback: documented in the README; test once on the host.
- Lighthouse (mobile): not run. Expected strong scores (static HTML, about 26 KB of CSS and JS before gzip, hero is HTML/CSS rather than an image; Google Tag Manager is the only third-party script and loads `async`). Known gap: images are PNG, not WebP/AVIF, because no converter was available; the largest is the 191 KB Windows screenshot, lazy-loaded below the fold.
- Consent flow in a real browser (local, GTM hosts blocked): first visit shows the banner, no Google request, all four v2 signals denied, no cookies; Accept injects GTM once and grants analytics only; a revisit loads GTM right away; Cookie settings reopens the banner with focus on it; Decline deletes `_ga` cookies and removes GTM; a choice older than 12 months is asked again. 21 of 21 checks passed (2026-11-23). The banner measures 351×92 px on a 390 px phone and is one 60 px row on desktop.
- Google Tag Manager in production: open `https://heygenda.com/` with GTM *Preview* or Tag Assistant and confirm the container loads and GA4 receives the page view, with no CSP errors in the browser console.
- Keyboard and screen reader pass on real devices (menu focus handling, Escape, and outside-click are implemented; html-validate runs in CI).

## Launch order

1. heygenda-infra provisions the dev landing server; a merge here deploys the dev variant; check `https://heygenda.dev/` (noindex, dev links, `/healthz`).
2. Approve the prod infrastructure and the prod release of the same digest in heygenda-infra (`promote.yml`).
3. The prod edge stack creates `heygenda.com` and `www.heygenda.com`; check `https://heygenda.com/`, `/healthz`, and `https://www.heygenda.com/` (→ permanent redirect to the apex).
4. Clean up the old Hey Genda entries in shared-landing (heygenda-infra `docs/operations/shared-landing-migration.md`). Until then a full shared-landing deploy may rebuild a now unused `heygenda-landing` container, which exits because it has no `HEYGENDA_ENVIRONMENT`; no DNS points there, and other sites are not affected (`docker compose stop heygenda-landing` silences it).
