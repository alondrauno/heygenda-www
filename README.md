<p align="center"><img src="public/images/heygenda-logo-256.png" alt="Hey Genda logo" width="96"></p>

# Hey Genda landing page

[![ci](https://github.com/alondrauno/heygenda-www/actions/workflows/ci.yml/badge.svg)](https://github.com/alondrauno/heygenda-www/actions/workflows/ci.yml)

The public website for **heygenda.com**: a personal to-do app first; Mail, Calendar, Notes and Contacts are secondary extras of the Windows app; paid plans add sync, files on tasks and Plan for me. Light, dark and system themes; colors come only from the pinned Hey Genda design system (`design/`). It is a static site built by a small standard-library Python script and served by unprivileged nginx in its own container. One image contains a `dev` and a `prod` variant; [heygenda-infra](https://github.com/alondrauno/heygenda-infra) deploys it on its own landing server per environment (alondra1.dev, heygenda.com) behind Cloudflare.

| Mobile (375 px) | Desktop (1440 px) |
| --- | --- |
| <img src="docs/screenshots/landing-375.png" alt="Landing page at 375 px" width="260"> | <img src="docs/screenshots/landing-1440.png" alt="Landing page at 1440 px" width="520"> |

Tablet: [docs/screenshots/landing-768.png](docs/screenshots/landing-768.png).

## Local development

You need Python 3.11 or newer. There are no packages to install.

```sh
python build.py                                   # -> dist/dev and dist/prod
python -m unittest discover -s tests -t .         # content rules and built-page checks
python -m http.server 8000 --directory dist/prod  # http://localhost:8000
```

Edit `src/` (page, styles, script), `config/site.json` (plans, platforms, links), or `public/` (images, favicons), then rebuild.

### With Docker (production-like)

```sh
docker build -t heygenda-landing:local .
docker run --rm -p 127.0.0.1:8080:8080 heygenda-landing:local
curl http://127.0.0.1:8080/healthz                # ok
```

The image build runs the tests first, so a page that breaks a content rule never becomes an image.

## UI quality gate (AL1-SPEC-0014)

Every UI-affecting change passes the gate on the staged snapshot before it is committed, and again in CI:

```sh
git config core.hooksPath .githooks     # once: pre-commit and pre-push refuse a missing or stale report
npm ci && npx playwright install chromium firefox webkit
python -I tools/quality_gate.py         # tests, build, design lint, HTML, layout/functional/a11y, other browsers
npm run ui:report                       # the last report (.ui-quality/report.md)
```

The `ui:*` scripts in `package.json` run the parts on their own (`ui:lint`, `ui:test`, `ui:accessibility`,
`ui:compare`, `ui:cross-browser`). Visual baselines live in `tests/ui/baselines/` and are created only in CI's pinned
Playwright container (manual run with `visual_candidates`), reviewed, then committed with the requirement ID. Product
screenshots are real paired captures: `tools/capture/web.cjs`, `tools/capture/windows.cjs` and the Android
`MarketingCaptureTest`, recorded with `tools/screenshots.cjs` in `config/screenshots.json`. Articles with a prompt show
real Plan for me captures from Dev (one generation per prompt, synthetic accounts): `tools/capture/plan.cjs`, recorded
with `tools/article_shots.cjs` in `config/article-shots.json`. The shared-lists feature page (`/features/shared-lists/`, dev only while its page is in review) shows a
real two-account capture: `tools/capture/shared.cjs` (no AI, free accounts), recorded with `tools/feature_shots.cjs` in
`config/feature-shots.json`. All of them show the product as customers get it: "Hey
Genda" without the DEV badge (the Web captures set the runtime environment to prod in the capture browser; Android uses
the prod flavor). The build refuses entries captured before the rename (2026-12-05) or from a former host or a
development build (`check_current_brand` in `build.py`). The Open Graph image is rendered by `tools/og_image.cjs`.
Agent rules: `AGENTS.md`.

## Layout

| Path | Contents |
| --- | --- |
| `config/site.json` | The single data source: plans `{id, name, priceLabel, periodLabel, description, features[], ctaLabel, ctaUrl, featured, enabled}`, platforms `{id, label, status, downloadUrl?, subtitle?}`, and links. |
| `src/index.html` | Page template with the copy, in the spec's section order. `{{NAME}}` placeholders are filled by `build.py`. |
| `src/styles.css`, `src/main.js`, `src/consent.js` | Design tokens and layout (including the cookie banner); mobile menu (focus, Escape, click outside), header state, footer year; cookie consent and Consent Mode v2 (only included in variants with a GTM container (prod)). Fingerprinted into `/assets/` at build time. |
| `src/404.html` | Not-found page. |
| `public/` | Logo sizes, favicon, Open Graph image, and the Windows To-do screenshot for the device showcase. Copied as-is. |
| `build.py` | Validates the config, renders the page, writes `robots.txt`, `sitemap.xml`, and `404.html`. |
| `tests/` | `unittest` suite: plan and platform rules, links, section order, images, consent banner and Consent Mode defaults, no other third-party requests. |
| `nginx/` | Server config template (variant chosen by `HEYGENDA_ENVIRONMENT`), port 8080, `/healthz`, security headers, a CSP per variant (Google's hosts only in prod), dev `X-Robots-Tag`, caching, start-up check. |
| `Dockerfile`, `compose.yaml` | Python build stage (both variants) → `nginxinc/nginx-unprivileged:stable-alpine` (pinned by digest); the Compose file heygenda-infra deploys. |
| `docs/` | [Feature map](docs/FEATURE-MAP.md) (every page feature with its file and test), [launch checklist and verification results](docs/LAUNCH.md), screenshots. |

## Configuration

Everything is in `config/site.json` and reviewed in pull requests; nothing here is secret.

| Setting | Effect |
| --- | --- |
| `environments.<env>.siteUrl` | Canonical URL, Open Graph URLs, sitemap (`https://heygenda.dev`, `https://heygenda.com`). The dev variant must use a dev hostname; the prod variant may not name one. |
| `environments.<env>.links` | `login`/`register`: the one **Sign in** control and **Start for free** (dev: the Web app's `/auth` page; prod: the backend account page until the prod Web app exists); `account`: account management for the dev notes (backend account page); the footer links Privacy, Terms, Contact (empty = the site's own `/privacy/`, `/terms/`, `/contact/` pages; an `https://` URL overrides). |
| `config/legal.json` | The one record of public operator details (Internal Sea B.V., KVK, VAT, telephone, the four email roles) for the Legal notice, Privacy, Terms, Cookie and Contact pages (`src/legal/*.html`) and the footer. While a `[PLACEHOLDER]` remains, the prod variant publishes neither the pages nor Google Analytics, `python build.py --release-gate` fails, and dev shows them as drafts. |
| `environments.<env>.noindex` | dev: `noindex` meta tag, `robots.txt` with `Disallow: /`, no sitemap, and `X-Robots-Tag` from nginx. |
| `environments.<env>.gtmId` | Google Tag Manager, prod only (`GTM-PWVSNPPG`), loaded only after consent. The build refuses it for any other environment and never takes it from an environment variable, so dev (alondra1.dev, heygenda.dev) and local builds have no Google code at all. |
| `environments.<env>.webAppUrl`, `webApp.enabled` | **Open Web App** button, shown only once the Web app is verified (`enabled: true`). |
| `plans`, `plansNote` | The four plans and the platform note under them. |
| `config/billing-catalog.json` | The backend's billing catalog (`GET /v1/billing/plans`): the monthly and annual price of Personal and Friends & Family in cents, the people included, `pricing_version` and whether checkout exists. The build takes the prices from it and refuses a paid plan that does not say nothing can be bought while `checkout_available` is false. `python tools/catalog_check.py` compares it with the live Dev catalog (`--write` takes the live values). |
| `platforms` | Platform cards, with the modules each one has (Mail and Contacts only on Windows). |

The container serves the variant named by `HEYGENDA_ENVIRONMENT` (`dev` or `prod`; it refuses to start otherwise). Links must be `https://`, `mailto:`, a `/path`, or an `#anchor`; the build fails otherwise. For a local experiment, the old variables (`SITE_URL`, `LOGIN_URL`, `REGISTER_URL`, `PRIVACY_URL`, `TERMS_URL`, `CONTACT_URL`) still override values when you run `build.py`; `GTM_ID` no longer does (analytics is a production-only switch).

### Content rules (enforced by the build and the tests)

- The free plan lists To-do, Mail, Calendar, Notes, and Contacts. Cloud sync and Archive appear only in paid plans, and paid plans never list the core apps.
- Four plans: Free, Personal, Friends & Family, Enterprise. Paid plans stay disabled until their prices are approved and billing exists.
- Only Windows may list Mail and Contacts; the note under the plans says so.
- A plan CTA is a link only when `enabled` with a valid `ctaUrl`; otherwise it renders as a disabled button with a note. A paid `priceLabel` may not contain a number until the plan is enabled.
- A platform shows **Download** only when `status` is `available` with an `https` `downloadUrl`; `comingSoon` shows a non-clickable status. An unreleased platform may not carry a URL.
- The only third-party script is the Google Tag Manager container, and only in the prod variant. No other third-party scripts, styles, or fonts.

### Publishing a release or a price

- **Download:** set the platform to `"status": "available", "downloadUrl": "https://…"` (an official installer or store listing), run the tests, merge.
- **Price:** change the backend catalog first (owner decision), then `python tools/catalog_check.py --write` and the plan texts in `config/site.json`; the build takes the prices from `config/billing-catalog.json`. Checkout stays off until payments exist (D-006).

## Analytics and cookie consent

Production uses Google Tag Manager container `GTM-PWVSNPPG` (Google Analytics 4 inside it) behind a cookie banner, with Google Consent Mode v2 in its **basic** form: nothing from Google loads until the visitor accepts. It is a production-only switch: only `environments.prod.gtmId` turns it on, and prod also needs a complete `config/legal.json` (a published privacy policy). Nothing is deployed to production without the owner's approval.

- `src/consent.js` loads first in `<head>` (with `data-gtm-id`). Before anything else it sets every consent signal to `denied`: `ad_storage`, `ad_user_data`, `ad_personalization`, `analytics_storage`, `functionality_storage`, and `personalization_storage` (`security_storage` stays granted). It also turns on `ads_data_redaction`.
- **Before consent:** no request to Google and no cookies. The banner shows on the first visit and again after 12 months.
- **Accept:** `gtag('consent','update',{analytics_storage:'granted'})`, then GTM is injected with the standard `gtm.js` start event. The advertising signals stay denied, because the banner only asks about analytics.
- **Decline:** nothing loads. Declining after accepting (footer → **Cookie settings**) sets consent back to denied, deletes `_ga*`/`_gid`/`_gat*`/`_gcl*` cookies, and reloads the page so the container stops.
- The choice is kept in `localStorage` (`alondra1-consent`), not in a cookie. **Accept** and **Decline** have the same style, so refusing is as easy as agreeing. The banner is a small non-modal card that doesn't block the page.
- Without a GTM container (dev variant, local builds) there is no banner, no Cookie settings link, no `dataLayer` and no Google code (test `AnalyticsProductionOnly`).
- **Events:** `src/main.js` pushes the site's first-party events (`article_view`, `prompt_copy`, `magic_list_cta_click`, `template_preview`, `template_import_click` and the CTA and download events) to `dataLayer` only where `consent.js` created it (prod). They carry ids and categories only. GTM reads the queue once it loads after Accept, including events from earlier in the same page view; after Decline they never leave the browser. The full list, with each event's parameters, is `config/analytics-events.json`; test `AnalyticsEvents` keeps it in step with `main.js`. The names are internal and stay stable for reporting even where the product name differs (`magic_list_cta_click` is the Plan for me button).
- Browser test (T21, `tests/ui/functional.spec.ts`): the prod variant built with test operator details (`tools/analytics_fixture.py`), served with the production CSP; no request to Google and no cookie before consent, exactly one `gtm.js?id=GTM-PWVSNPPG` after Accept, none after Decline.
- The CSP is per variant: prod allows Google's documented GTM and GA4 hosts (`nginx/snippets/env-prod.inc`); dev allows only the site itself (`env-dev.inc`). GTM *Custom HTML* tags, and tags that load scripts from other hosts, are blocked until you add those hosts to `env-prod.inc`.
- There is no `<noscript>` fallback, so visitors without JavaScript are never tracked.

### Settings inside the GTM container

The container's tags are kept here as an import file, `analytics/gtm-container.json`, generated from
`config/analytics-events.json` by `python tools/gtm_container.py` (test `AnalyticsEvents` fails when it is stale). It
holds one **Google tag** (GA4) on *Initialization - All Pages* and, for every website event, a **Custom Event** trigger
and a **GA4 event** tag that sends the event's id parameters from the data layer. Every tag requires `analytics_storage`
consent (a second safety net: the page loads GTM only after Accept). The Google tag turns off Google signals and ad
personalization; there are no advertising tags (Google Ads, Floodlight, remarketing), because the banner asks only about
analytics and `ad_storage`, `ad_user_data` and `ad_personalization` stay denied.

Acquisition (AL1-SPEC-0011 §4) needs nothing more: GA4 counts page views and reads campaign tags (`utm_source`,
`utm_medium`, `utm_campaign`) from the page address itself; download clicks are `download_acquisition_clicked` and
sign-in clicks `auth_started` (a click, not a completed install or account). These figures stay in GA4; nothing reaches
the Admin Center (D-022).

Owner steps in Google's web UI, once production analytics is allowed (a complete `config/legal.json` and a prod
release with the owner's word, D-024):

1. GA4: done (stream for heygenda.com, measurement ID `G-QG9TP5LFYK`). Keep **Google signals** off.
2. GTM `GTM-PWVSNPPG`: **Admin → Import container** → choose `analytics/gtm-container.json` → workspace **Default** →
   **Merge** → **Rename conflicting tags, triggers and variables** → **Confirm**.
3. **Variables → GA4 measurement ID**: check that it is `G-QG9TP5LFYK` (set in `config/analytics-events.json`,
   owner, 2026-12-09) → **Save**.
4. **Admin → Container settings → Enable consent overview** → **Save**.
5. **Preview** on `https://heygenda.com/`: before Accept, consent is *denied* and no tag fires; after Accept the Google
   tag and the page's events fire with `analytics_storage: granted`. Then **Submit → Publish**.
6. GA4: **Admin → Events → Mark as key event** for `download_acquisition_clicked` and `auth_started` (they appear after
   the first ones arrive).

## Deployment

This repository holds no deployment credentials. Every merge to `main` runs [`release`](.github/workflows/release.yml): the checks, then one image tagged with the commit (both variants), with SBOM and provenance, scanned, signed by digest, and handed to heygenda-infra, which verifies it and deploys **dev**. **prod** gets exactly that digest after approval in heygenda-infra (`promote.yml`). The deployed Compose file is [`compose.yaml`](compose.yaml) (read-only container, `127.0.0.1:8080`, the edge connector in front).

Roll back: heygenda-infra `scripts/rollback/rollback.py <env> www`, reviewed and (prod) approved like any release.

The landing no longer deploys through shared-landing (spec v1.1 §5.2); the cleanup there follows the cutover (heygenda-infra `docs/operations/shared-landing-migration.md`).

## CI

| Workflow | When | What |
| --- | --- | --- |
| [`ci`](.github/workflows/ci.yml) | push to `main`, pull requests | Tests, build of both variants, html-validate, offline link check, Docker build plus a read-only container smoke test of both variants (health, 404, headers, noindex in dev, caching, non-root, refuses a missing environment), gitleaks. |
| [`release`](.github/workflows/release.yml) | push to `main` | Runs `ci`, then builds, scans, signs and attests the image and asks heygenda-infra to record it for dev. |

All third-party actions are pinned to commit SHAs. Repository settings: the `dev` environment with variables `RELEASE_APP_ID`, `INFRA_REPOSITORY_OWNER` and secret `RELEASE_APP_PRIVATE_KEY`.

## Related repositories

[heygenda-infra](https://github.com/alondrauno/heygenda-infra) (hosting and releases) · [heygenda-windows](https://github.com/alondrauno/heygenda-windows) · [heygenda-backend](https://github.com/alondrauno/heygenda-backend) · [heygenda-android](https://github.com/alondrauno/heygenda-android) · [heygenda-ios](https://github.com/alondrauno/heygenda-ios) · [heygenda-macos](https://github.com/alondrauno/heygenda-macos)

## License

[MIT](LICENSE)
