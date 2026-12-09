# Feature map: heygenda.com public website

Every capability and atomic feature of the public website (home page, product pages, resources and company pages; readiness spec AL1-SPEC-0013), with the file that implements it and the test that enforces it. Use it to plan a change without reading the source. Product features of the apps are mapped in their own repositories ([Windows](https://github.com/alondrauno/heygenda-windows/blob/main/docs/FEATURE-MAP.md), [Android](https://github.com/alondrauno/heygenda-android/blob/main/docs/FEATURE-MAP.md), [backend and parity table](https://github.com/alondrauno/heygenda-backend/blob/main/docs/FEATURE-MAP.md)).

**Status:** **Done**: implemented and tested. **Waiting**: built, but hidden or disabled until the owner sets a value ([LAUNCH.md](LAUNCH.md)). **Gap**: not built.

Tests are in `tests/` (`python -m unittest discover -s tests -t .`), run by CI and by the Docker build.

## Capability overview

| # | Capability | Main files |
| --- | --- | --- |
| 1 | [Home page](#1-home-page-page) | `src/index.html`, `config/site.json`, `build.py` |
| 2 | [Plans and pricing](#2-plans-and-pricing-plan) | `config/site.json` → `plans`, `planComparison` |
| 3 | [Downloads, platforms and features](#3-downloads-platforms-and-features-dl) | `config/site.json` → `platforms`, `config/features.json`, `config/screenshots.json` |
| 4 | [Navigation, resources and company pages](#4-navigation-resources-and-company-pages-nav) | `src/page.html`, `src/partials/`, `sitegen.py`, `content/`, `config/templates.json` |
| 5 | [Analytics and consent](#5-analytics-and-consent-gtm) | `src/consent.js`, `nginx/snippets/security-headers.inc` |
| 6 | [Look and accessibility](#6-look-and-accessibility-look) | `src/styles.css`, `public/` |
| 7 | [Build, serving and deployment](#7-build-serving-and-deployment-ops) | `build.py`, `nginx/`, `Dockerfile`, `.github/workflows` |

## 1. Home page (`PAGE`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| PAGE-SEC-01 | Sections in order: hero, benefits, everyday use cases (`#use-cases`), features (`#features`), Plan for me example (`#plan-for-me`), Friends & Family (`#friends-family`), platforms (`#download`, kept for old links), plans preview (`#pricing`), FAQ preview (`#faq`), final call to action | Done | Test-enforced (`Positioning.test_home_section_order`). |
| PAGE-HERO-03 | To-do-first hero "Your everyday tasks, simply organized."; the lede names only platforms available in the environment; real Android screenshot in a device frame; no Mail, Calendar, Contacts or Notes in the hero | Done | D-001, D-014. |
| PAGE-FEAT-01 | Feature rows with genuine Windows and Web captures from `config/screenshots.json` (build, date, fixture, viewport recorded); desktop extras named once as Windows-only | Done | No mockup phone UI (`data-concept` is refused). |
| PAGE-UC-01 | 14 everyday use cases from `config/use-cases.json` with a real checklist (nothing sent), position indicator, Previous/Next, no autoplay | Done | |
| PAGE-UC-02 | Try this list opens `/demo?scenario=<id>` (allowlisted ids) | Done | dev only, where the demo runs. |
| PAGE-AI-01 | Plan for me with a fixed example labelled "Example, prepared in advance"; no model call from the site | Done | |
| PAGE-FF-01 | Friends & Family: private accounts per member; shared lists labelled "not available yet" | Done | |
| PAGE-FAQ-01 | Four FAQ items on the home page, linking the full FAQ | Done | |
| PAGE-ENV-01 | One image with a dev and a prod variant, chosen by `HEYGENDA_ENVIRONMENT`; refuses to start otherwise | Done | Container smoke test in CI. |
| PAGE-ENV-02 | dev: compact "Test version" notice linking `/test-information/`, `noindex` on every page, `robots.txt` Disallow, no sitemap, `X-Robots-Tag`, no analytics | Done | |
| PAGE-ENV-03 | prod never links a dev host and has no test notice or test page | Done | Test-enforced. |
| PAGE-SEO-02 | Canonical URL, Open Graph, breadcrumbs with `BreadcrumbList` JSON-LD on nested pages, `Article` JSON-LD, sitemap of every public route (prod) | Done | JSON-LD is data, not script; CSP stays without `unsafe-inline`. |
| PAGE-SHARED-01 | `/features/shared-lists/` (AL1-SPEC-0010 §4.1): modes, roles, invitations, comments, emails, offline, limits; platforms from `config/features.json` (Windows, Android, Web; not Mac or iPhone); real capture; guides linked only where built; status review = dev only | Waiting | `SharedListsPage`. Owner's editorial review before prod (`status: published` in `content/pages/shared-lists.md`). |
| PAGE-AN-01 | Privacy-aware events (ids and categories only), pushed only to an existing GTM queue (prod, after consent): CTA clicks, template_preview, template_copied, template_use, article_view | Done | |
| PAGE-404-01 | Not-found page | Done | |

## 2. Plans and pricing (`PLAN`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| PLAN-CFG-02 | Four consumer plans in `config/site.json`: Unregistered €0, Free €0, Personal €5/month or €30/year, Friends & Family €10/month or €60/year (5 people incl. the owner, no extra seats) (D-026) | Done | Approved prices, no intro offer, enforced by `validate_plans`. |
| PLAN-CAD-01 | Annual/monthly toggle (annual default, no reload), billed amount and frequency beside the monthly equivalent, saving computed from the displayed pair and rounded down (AL1-SPEC-0023 §3.1) | Done | `cadence_toggle`, `price_html`; Playwright pricing test. |
| PLAN-CAT-01 | Prices from the backend billing catalog snapshot (`pricing_version` 2026-12-08, D-026); no sale claimed while `checkout_available` is false; Friends & Family seats from the catalog | Done | `config/billing-catalog.json`, `tools/catalog_check.py`; `Pricing.test_prices_come_from_the_backend_catalog`. |
| PLAN-RULE-03 | No Enterprise, business or team plan; free tiers never list sync or cloud files; paid plans say "per year" | Done | Build fails otherwise. |
| PLAN-CTA-02 | Plan actions are always working links (Get the app, Sign in, Try the demo); no checkout and no disabled buttons | Done | |
| PLAN-NOTE-02 | "Planned prices. Payments are not open yet" notice on the home page and `/pricing/`; unconfirmed limits say "to be confirmed" | Done | |
| PLAN-CMP-01 | Comparison table (11 rows) on `/pricing/` | Done | |
| PLAN-PAY-01 | Checkout and the introductory offer | Gap | Payments are deferred (no provider decided). |

## 3. Downloads, platforms and features (`DL`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| PAGE-DL-01 | `/downloads/` with `#windows`, `#web`, `#android`; every Get App leads there; old `/download` paths redirect; `/#download` is handed over by `main.js` | Done | |
| PAGE-DL-02 | Requirements (Windows 10 or 11, 64-bit; Android 10 or newer), SHA-256 file per direct download, "not code-signed" warning and "never turn off your security software" on dev; Mac and iPhone "In development" | Done | A direct download without a checksum is refused at build. |
| DL-PLAT-01 | Platform cards: Windows, macOS, Android, iOS, Tablet, Web; only Windows may list Mail or Contacts | Done | |
| DL-RULE-01 | Download only for `available` platforms with an `https` URL | Done | |
| DL-PUB-01 | Published production downloads | Waiting | prod shows "Coming soon". |
| FEAT-MAN-01 | `/features/` availability tables from `config/features.json` (23 features × 6 platforms: available, partial, planned, unavailable, blocked, not-offered) | Done | Desktop modules can't be marked available on Android, iOS or Web. |

## 4. Navigation, resources and company pages (`NAV`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| NAV-HDR-02 | Header: Features, Plans & Pricing, Downloads, Resources menu (Articles, Task templates, Getting started, Documentation, FAQ, What's new), one Sign in, Get App; current page marked | Done | Menu is a disclosure button (`aria-expanded`), Escape and outside click close it. |
| NAV-FOOT-02 | Footer: brand column plus Product (5), Resources (5), Company (5) groups; every item resolves to a page | Done | Test-enforced (`RoutesAndNavigation`). |
| NAV-MENU-01 | Mobile menu focus handling | Done | |
| RES-TPL-01 | `/templates/` (18 templates, search, category chips, copy checklist) and `/templates/<id>/`; templates with a demo scenario open it | Done | Content rules in `sitegen.load_templates`. |
| RES-ART-01 | `/articles/` with categories, search (`search-index.json`), RSS (`feed.xml`), article pages with contents, related articles and templates | Done | 20 articles in review: shown on dev with an "In review" label, never on prod until `published`. |
| RES-ART-02 | Real app captures in articles with a prompt (AL1-SPEC-0021 §4 item 1, §9): the saved list as hero, the prompt in Plan for me and the returned plan after the prompt card, the template import preview after the template card; light and dark, WebP 720/1440 with a PNG fallback, lazy below the fold, "Example from Hey Genda; your results may differ." | Done | `config/article-shots.json` records source build, provider, date and one generation per prompt; `ArticleScreenshots` tests. |
| RES-IDEAS-01 | `/plan-for-me/ideas/`: Plan for me prompt library (search, categories, copy, Open in Plan for me), dev and local only; the old `/magic-list/ideas/` answers with a 301 | Done | The user-facing name is Plan for me (GAP-102). Event names such as `magic_list_cta_click` are internal and stay stable for reporting. `PromptIdeas`. |
| RES-ART-09 | Freelancer guide (`freelancer-task-management`, category Freelance) with its prompt and the `client-onboarding` template, both in review (dev only) | Done | The one exception to the personal-topics rule (owner decision 2026-12-06, GAP-103): `sitegen.TOPIC_EXCEPTIONS`, a few words for article `a20` only. `FreelancerArticle`. |
| RES-DOC-01 | `/getting-started/`, `/docs/` (10 pages with previous/next), `/faq/`, `/whats-new/` | Done | Markdown in `content/`. |
| CO-PAGE-01 | `/about/`, `/feedback/` (public issue form, with a warning that reports are public), `/demo/` (prod: "not available on this site yet") | Done | |
| CO-TEST-01 | `/test-information/` on dev only (what is test data, backups, how to report) | Done | |
| SAFE-MD-01 | Markdown subset: text escaped, raw HTML refused, links only `https://`, `mailto:`, `/path`, `#anchor`; images must exist under `/images/` | Done | `MarkdownSafety` tests. |
| LEGAL-01 | Legal notice, Privacy, Terms, Cookie policy and Contact (`src/legal/`, `config/legal.json`), Legal footer column, `© <year> Internal Sea B.V. · Hey Genda` (AL1-SPEC-0023 §11) | Waiting | Drafts on dev; prod publishes them only when complete; `build.py --release-gate` fails without the owner's address, effective date and legal review. |
| LEGAL-02 | No analytics without a published privacy policy | Done | |
| NAV-LINK-01 | Only `https://`, `mailto:`, `/path` or `#anchor` links | Done | |

## 5. Analytics and consent (`GTM`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| GTM-LOAD-01 | Google Tag Manager only in the prod variant (`GTM-PWVSNPPG`), after consent; refused for dev and never read from the environment | Done | `AnalyticsProductionOnly`; browser test T21. Not deployed: there is no prod yet. |
| GTM-CONS-01 | Consent Mode v2 basic: every signal denied before consent; nothing from Google loads | Done | |
| GTM-CONS-02 | Banner with equal Accept and Decline; shown on first visit and after 12 months | Done | Choice in `localStorage`. |
| GTM-CONS-03 | Accept grants `analytics_storage` only, then loads GTM | Done | |
| GTM-CONS-04 | Footer **Cookie settings**; declining later deletes GA cookies and reloads | Done | |
| GTM-CSP-01 | CSP per variant: prod allows only Google's GTM and GA4 hosts; dev allows none | Done | `env-prod.inc`, `env-dev.inc`. |
| GTM-TAGS-01 | Container tags as an import file: Google tag plus one Custom Event trigger and GA4 event tag per website event, each requiring `analytics_storage`; no advertising tags, Google signals off (D-022, AL1-SPEC-0021 §11, AL1-SPEC-0011 §4) | Waiting | `analytics/gtm-container.json` from `config/analytics-events.json` (`tools/gtm_container.py`); `AnalyticsEvents`. Imported in GTM by the owner (README); prod analytics stays off while `config/legal.json` has placeholders. |

## 6. Look and accessibility (`LOOK`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| LOOK-RESP-01 | No horizontal overflow from 320 px to 1440 px; 200 % zoom reflow | Done | Verified in [LAUNCH.md](LAUNCH.md). |
| LOOK-CONT-01 | Text contrast WCAG AA (≥ 4.5:1) | Done | |
| LOOK-BRAND-01 | Logo sizes, favicons, Apple touch icon | Done | `public/`. |
| LOOK-BRAND-02 | Text-only two-tone wordmark in header and footer (`Hey` text token, `Genda` link token), approved bird (D-027 symbol, unchanged) above the home headline: 112 px visible on desktop, 96 px tablet, 80 px phone, 24 px to the headline; header flush at the top, 65 px | Done | D-029, AL1-SPEC-0026 BRAND-03/18. Test-enforced (`BrandLayout`, `BRAND-18` in `tests/ui/layout.spec.ts`). |
| LOOK-3P-01 | No third-party scripts, styles or fonts other than GTM | Done | Test-enforced. |

## 7. Build, serving and deployment (`OPS`)

| ID | Atomic feature | Status | Notes |
| --- | --- | --- | --- |
| OPS-BUILD-01 | Standard-library Python build: validates config, renders, fingerprints assets into `/assets/` | Done | |
| OPS-SRV-01 | Unprivileged nginx on port 8080, `/healthz`, security headers, caching | Done | |
| OPS-IMG-01 | Docker image runs the tests before it builds | Done | |
| OPS-CI-01 | CI: tests, build, html-validate, link check, container smoke test, gitleaks | Done | |
| OPS-DEP-01 | Release on push to `main`: image by commit, SBOM, provenance, Trivy, cosign; dispatched to heygenda-infra (dev automatic, prod approved) | Done | `release.yml`; no deployment credentials here. |
| OPS-DEP-02 | Deployed Compose file: read-only, non-root, no capabilities, `127.0.0.1:8080` behind the edge connector | Done | `compose.yaml`. |
| OPS-DEP-03 | No shared-landing deployment | Done | Cleanup there after cutover (heygenda-infra). |

## Recipes

- **Publish an article:** set `status: published` and a `publishedAt` on or before the build date in its front matter; the build adds it to the index, RSS, search index and sitemap.
- **Place a prompt or template in an article:** `promptId` plus a line holding only `@prompt`; the first of
  `templateIds` plus a line holding only `@template` (AL1-SPEC-0021 §4).
- **Rename an article:** change `slug`, list the old one under `previousSlugs`, and add the matching 301 rule in
  `nginx/templates/default.conf.template` (a test fails until the two agree).
- **Add a template:** add it to `config/templates.json` (a `demoScenario` only for allowlisted ids); no finance or business topics.
  `"status": "review"` keeps it to dev and local builds, like an article in review. Mirror the id in heygenda-web
  `src/domain/templates.ts` and heygenda-backend `internal/analytics/content.go` (prompts: `src/domain/promptIdeas.ts`).
- **Add a docs page:** Markdown in `content/docs/` with front matter (`title`, `description`, `order`).
- **Change a feature's availability:** `config/features.json`; the build refuses desktop modules on mobile or Web.
- **Publish a download:** set the platform's `status` to `available`, its `downloadUrl` and `checksumUrl` in `config/site.json`.
- **Change a plan:** `config/site.json` → `plans`; prices come from `config/billing-catalog.json` (the backend catalog, `tools/catalog_check.py`) and change only with an owner decision.
- **Add a third-party host:** only with a privacy review; add it to `nginx/snippets/env-prod.inc` (prod) and the tests.
