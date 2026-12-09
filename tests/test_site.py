"""Tests for the Hey Genda public website: content rules and checks on the built HTML.

Organised by the readiness spec's verification matrix (AL1-SPEC-0013 §20) where a test can decide it automatically.

    python -I -m unittest discover -s tests -t .
"""

import copy
import html as html_lib
import datetime
import hashlib
import json
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import build
import resources
import sitegen

CONFIG = json.loads(build.CONFIG.read_text(encoding="utf-8"))
CONFIG.pop("$comment", None)
TODAY = datetime.date(2026, 11, 29)


def config(**changes):
    data = copy.deepcopy(CONFIG)
    for key, value in changes.items():
        data[key] = value
    return data


def loaded(environment="dev"):
    """A fully loaded configuration (with use cases, templates, features) for validation tests."""
    return build.load_config(env={}, environment=environment)


class Page(HTMLParser):
    """Collects ids, links, images, scripts, headings and the order of sections."""

    def __init__(self):
        super().__init__()
        self.ids, self.links, self.images, self.scripts, self.styles = set(), [], [], [], []
        self.order, self.buttons, self.meta, self.h1 = [], [], {}, 0
        self.title, self._in_title = "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "a":
            self.links.append(a)
        if tag == "img":
            self.images.append(a)
        if tag == "script":
            self.scripts.append(a)
        if tag == "link" and a.get("rel") == "stylesheet":
            self.styles.append(a)
        if tag == "button":
            self.buttons.append(a)
        if tag == "h1":
            self.h1 += 1
        if tag == "meta" and ("name" in a or "property" in a):
            self.meta[a.get("name") or a.get("property")] = a.get("content", "")
        if tag == "link" and a.get("rel") == "canonical":
            self.meta["canonical"] = a.get("href")
        if tag == "section":
            self.order.append(a.get("id") or a.get("class"))
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def parse(html):
    page = Page()
    page.feed(html)
    return page


# Operator details as they will look once the owner has filled in config/legal.json (test values only).
COMPLETE_LEGAL = {
    "operatorName": "Example Operator B.V.", "operatorAddress": "Example Street 1, 1011 AB Amsterdam, Netherlands",
    "kvkNumber": "00000000", "vatId": "NL000000000B01", "phone": "+31 600000000",
    "supportEmail": "support@example.com", "privacyEmail": "privacy@example.com", "helloEmail": "hello@example.com",
    "noreplyEmail": "noreply@example.com", "dataProtectionAuthority": "the Example Data Protection Authority",
    "governingLaw": "the Netherlands", "emailProvider": "Example Mail Service", "termsVersion": "1.0",
    "privacyVersion": "1.0", "effectiveDate": "1 January 2027", "legalReview": "reviewed",
}


def legal_file(data):
    path = Path(tempfile.mkdtemp(prefix="heygenda-legal-")) / "legal.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


_CACHE = {}


def built(env=None, environment=None, legal=None):
    key = (json.dumps(env or {}, sort_keys=True), environment, json.dumps(legal, sort_keys=True))
    if key not in _CACHE:
        out = Path(tempfile.mkdtemp(prefix="heygenda-www-")) / "dist"
        cfg = build.build(out, env=env or {}, year=2026, environment=environment, today=TODAY,
                          **({"legal_path": legal_file(legal)} if legal is not None else {}))
        _CACHE[key] = (out, cfg)
    out, cfg = _CACHE[key]
    html = (out / "index.html").read_text(encoding="utf-8")
    return out, cfg, html, parse(html)


def page_html(out, path):
    return (out / path.strip("/") / "index.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------
# T01 Routes and navigation
# ---------------------------------------------------------------------------------------------------------------

FOOTER_ITEMS = ["Features", "Plans & Pricing", "Downloads", "Try the demo", "What's new", "Articles", "Task templates",
                "Getting started", "Documentation", "FAQ", "Microsoft To Do alternatives", "Best to-do apps",
                "New to-do apps", "Open-source to-do apps", "About Hey Genda", "Contact", "Feedback", "Legal notice", "Privacy policy",
                "Terms of service", "Cookie policy"]


class RoutesAndNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")

    def footer(self, html):
        return html[html.index('<footer class="site-footer">'):html.index("</footer>")]

    def test_all_footer_items_resolve_on_dev(self):
        footer = self.footer(self.html)
        labels = [html_text for html_text in re.findall(r"<a [^>]*>([^<]+)</a>", footer) if html_text not in ("Hey Genda", "Test version: about this site")]
        labels = [label.replace("&#x27;", "'").replace("&amp;", "&") for label in labels]
        self.assertEqual(labels, FOOTER_ITEMS)
        for href in re.findall(r'href="([^"]+)"', footer):
            if href.startswith("/") and href != "/":
                self.assertTrue((self.out / href.strip("/") / "index.html").exists(), f"{href} has no page")
            else:
                self.assertTrue(href in ("/", "#top") or href.startswith("https://"), href)

    def test_every_page_has_the_same_chrome_and_one_h1(self):
        for path in self.cfg["routes"]:
            html = page_html(self.out, path)
            page = parse(html)
            self.assertIn('id="primary-nav"', html, path)
            self.assertIn('class="site-footer"', html, path)
            self.assertEqual(page.h1, 1, f"{path} needs exactly one h1")
            self.assertTrue(page.title.strip(), path)
            self.assertIn("description", page.meta, path)
            self.assertEqual(page.meta["canonical"], "https://heygenda.dev" + path, path)

    def test_no_placeholder_or_dead_internal_links(self):
        for path in self.cfg["routes"]:
            html = page_html(self.out, path)
            for href in re.findall(r'href="([^"]*)"', html):
                self.assertNotIn(href, ("#", ""), f"{path}: placeholder link")
                if href.startswith("/") and not href.startswith("//"):
                    target = href.split("#")[0]
                    if target.endswith("/"):
                        self.assertTrue((self.out / target.strip("/") / "index.html").exists() or target == "/",
                                        f"{path}: dead link {href}")
                    else:
                        self.assertTrue((self.out / target.lstrip("/")).exists(), f"{path}: dead link {href}")

    def test_no_dead_internal_links_in_any_environment(self):
        for env, legal in (("prod", None), ("prod", COMPLETE_LEGAL), ("dev", None)):
            out, cfg, *_ = built(environment=env, legal=legal)
            for path in cfg["routes"]:
                for href in re.findall(r'href="(/[^"#?]*)', page_html(out, path)):
                    target = out / href.strip("/") / "index.html" if href.endswith("/") else out / href.lstrip("/")
                    self.assertTrue(href == "/" or target.exists(), f"{env} {path}: dead link {href}")

    def test_content_links_to_pages_missing_here_become_text(self):
        out, *_ = built(environment="prod")
        faq = page_html(out, "/faq/")
        self.assertNotIn('href="/test-information/"', faq)
        self.assertNotIn('href="/privacy/"', faq)

    def test_header_without_resources_menu_and_one_sign_in(self):
        # §6: logo | Features | Plans & Pricing | Downloads | theme | Sign in | Get App; resources live in the footer.
        header = self.html[self.html.index('<header class="site-header"'):self.html.index("</header>")]
        nav = header[header.index('<ul class="nav-list">'):header.index("</ul>")]
        self.assertEqual(re.findall(r'href="([^"]+)"', nav), ["/features/", "/pricing/", "/downloads/"])
        self.assertNotIn("Resources", header)
        self.assertNotIn("resources-menu", header)
        actions = header[header.index('class="header-actions"'):]
        self.assertLess(actions.index("theme-switch"), actions.index(">Sign in</a>"))
        self.assertLess(actions.index(">Sign in</a>"), actions.index(">Get App</a>"))
        self.assertEqual(self.html.count(">Sign in</a>"), 2)  # desktop and the mobile menu: one control, two layouts
        self.assertNotIn(">Register<", self.html)
        self.assertNotIn(">Log in<", self.html)

    def test_current_page_is_marked(self):
        self.assertIn('href="/pricing/" aria-current="page"', page_html(self.out, "/pricing/"))
        self.assertIn('href="/downloads/" aria-current="page"', page_html(self.out, "/downloads/"))

    def test_breadcrumbs_on_nested_pages(self):
        html = page_html(self.out, "/articles/shared-trip-planning-checklist/")
        self.assertIn('aria-label="Breadcrumb"', html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertNotIn('aria-label="Breadcrumb"', self.html)

    def test_old_download_links_are_handed_over(self):
        main_js = (build.ROOT / "src" / "main.js").read_text(encoding="utf-8")
        self.assertIn('location.replace("/downloads/")', main_js)
        self.assertIn('href="/downloads/">See all downloads</a>', self.html)


# ---------------------------------------------------------------------------------------------------------------
# T02 Positioning
# ---------------------------------------------------------------------------------------------------------------

class Positioning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")

    def test_to_do_first_hero(self):
        self.assertIn("Your everyday tasks, <span class=\"nowrap\">simply organized.</span>", self.html)
        hero = self.html[self.html.index('class="hero"'):self.html.index("</section>")]
        for module in ("Mail", "Contacts", "Notes", "Calendar"):
            self.assertNotIn(module, hero, f"{module} belongs to the desktop extras, not the hero")
        self.assertIn("No account needed", hero)

    def test_home_section_order(self):
        # AL1-SPEC-0014 §7: hero, benefits, gallery, features, Plan for me, Friends & Family, platforms, pricing,
        # articles, FAQ, closing call to action.
        html = self.html
        marks = ['class="hero"', "benefits-section", 'id="use-cases"', 'id="features"', 'id="plan-for-me"',
                 'id="friends-family"', 'id="platforms"', 'id="pricing"', 'id="articles"', 'id="faq"', 'class="closing']
        positions = [html.index(m) for m in marks]
        self.assertEqual(positions, sorted(positions))

    def test_no_enterprise_or_business_anywhere(self):
        for path in self.cfg["routes"]:
            text = re.sub(r"<[^>]+>", " ", page_html(self.out, path))
            if path in ("/legal/", "/contact/"):
                continue  # the legal notice states the business address; Contact offers business enquiries (§11)
            self.assertIsNone(re.search(r"\b(Enterprise|startup|business)\b", text, re.I), path)

    def test_desktop_extras_are_secondary_and_labelled(self):
        self.assertIn("The Windows app also includes\n  Mail, Calendar, Notes and Contacts as extras", self.html)
        features = page_html(self.out, "/features/")
        self.assertIn('id="desktop-extras"', features)
        self.assertIn("Not part of the mobile and Web apps", features)

    def test_shared_lists_are_stated_truthfully(self):
        # Shared lists exist on Windows, Android and the Web (free with an account); the group plan is planned.
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.html))
        self.assertIn("Shared lists work in the test versions on Windows, Android and the Web, free with an account", text)
        self.assertIn("Friends & Family is a planned plan for five people", text.replace("&amp;", "&"))
        for path in ("/", "/pricing/", "/faq/"):
            page = page_html(self.out, path) if path != "/" else self.html
            self.assertNotRegex(page, r"[Ss]hared lists[^.]{0,40}\(coming\)")

    def test_apple_platforms_not_implied(self):
        dl = page_html(self.out, "/downloads/")
        self.assertIn("<strong>Mac</strong> In development. No download yet.", dl)
        self.assertNotRegex(dl, r'href="[^"]*(\.dmg|\.ipa|apps\.apple\.com)')
        manifest = {f["id"]: f for f in self.cfg["features"]}
        self.assertTrue(all(f["platforms"]["ios"] != "available" and f["platforms"]["macos"] != "available"
                            for f in manifest.values()))

    def test_feature_manifest_rules(self):
        bad = copy.deepcopy(self.cfg["features"])
        notes = next(f for f in bad if f["id"] == "notes")
        notes["platforms"]["android"] = "available"
        path = Path(tempfile.mkdtemp()) / "features.json"
        path.write_text(json.dumps({"features": bad}), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_features(path)


# ---------------------------------------------------------------------------------------------------------------
# T03 Pricing
# ---------------------------------------------------------------------------------------------------------------

class Pricing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")
        cls.pricing = page_html(cls.out, "/pricing/")

    def test_four_plans_at_the_approved_prices(self):
        self.assertEqual([p["id"] for p in self.cfg["plans"]], ["unregistered", "free", "personal", "family"])
        for pid, price in (("unregistered", "€0"), ("free", "€0")):
            card = self.pricing[self.pricing.index(f'data-plan="{pid}"'):]
            self.assertIn(f'<p class="plan-price">{price}', card[:600])
        for pid, year, month, per_month in (("personal", "€30", "€5", "€2.50"), ("family", "€60", "€10", "€5")):
            card = self.pricing[self.pricing.index(f'data-plan="{pid}"'):]
            card = card[:card.index("</article>")]
            self.assertIn(f'<p class="plan-price" data-cadence="year">{year}<span class="plan-period">per year</span>', card)
            self.assertIn(f'<p class="plan-price" data-cadence="month" hidden>{month}<span class="plan-period">per month</span>', card)
            self.assertIn(f"{per_month} a month, billed {year} once a year. Save 50% against monthly.", card)
            self.assertIn(f"Billed {month} every month.", card)
            self.assertIn('class="plan-for"', card)
        self.assertIn("5 included, you count as one", self.pricing)
        self.assertEqual(self.pricing.count("per year</span>"), 2)
        self.assertNotRegex(self.pricing, r"€10 a year|€25|introductory|€1\b", "no stale D-005 offer (AL1-SPEC-0023 §9)")

    def test_prices_come_from_the_backend_catalog(self):
        """AL1-SPEC-0023 §3: the four price variants are the billing catalog's (pricing_version 2026-12-08, D-026)."""
        catalog = json.loads((build.ROOT / "config" / "billing-catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["pricing_version"], "2026-12-08")
        self.assertEqual(catalog["plans"], {
            "personal": {"month": 500, "year": 3000, "included_seats": 1, "max_seats": 1},
            "family": {"month": 1000, "year": 6000, "included_seats": 5, "max_seats": 5}})
        self.assertEqual(build.PLAN_PRICES, {"unregistered": "€0", "free": "€0", "personal": "€30", "family": "€60"})
        self.assertEqual(build.PLAN_MONTHLY, {"personal": "€5", "family": "€10"})
        self.assertEqual(build._cents(499), "€4.99")

    def test_no_sale_while_the_catalog_has_no_checkout(self):
        self.assertFalse(build.CATALOG["checkout_available"])
        data = config()
        data["plans"][2]["availability"] = "Available now."
        with self.assertRaisesRegex(build.ConfigError, "checkout is not available"):
            build.validate_plans({**loaded(), "plans": data["plans"]})
        data = config()
        data["plans"][3]["extra"] = "6 people included, you count as one."
        with self.assertRaisesRegex(build.ConfigError, "people included"):
            build.validate_plans({**loaded(), "plans": data["plans"]})

    def test_catalog_check_reads_the_backend_answer(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("catalog_check", build.ROOT / "tools" / "catalog_check.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        live = {"checkout_available": False, "currency": "EUR", "policy_version": 4, "pricing_version": "2026-12-08",
                "plans": [{"code": "free", "currency": "EUR", "prices": []},
                          {"code": "personal", "currency": "EUR", "included_seats": 1, "max_seats": 1,
                           "prices": [{"interval": "month", "price_cents": 500}, {"interval": "year", "price_cents": 3000}]},
                          {"code": "family", "currency": "EUR", "included_seats": 5, "max_seats": 5,
                           "prices": [{"interval": "month", "price_cents": 1000}, {"interval": "year", "price_cents": 6000}]}]}
        snapshot = json.loads((build.ROOT / "config" / "billing-catalog.json").read_text(encoding="utf-8"))
        summary = tool.summarize(live)
        self.assertEqual(summary, {k: snapshot[k] for k in summary})

    def test_annual_is_the_default_with_a_monthly_toggle(self):
        for html in (self.html, self.pricing):
            toggle = html[html.index('class="cadence-toggle"'):]
            toggle = toggle[:toggle.index("</div>")]
            self.assertIn('data-cadence-choice="year" aria-pressed="true"', toggle)
            self.assertIn('data-cadence-choice="month" aria-pressed="false"', toggle)
            self.assertIn("save 50%", toggle)

    def test_saving_is_computed_from_the_displayed_prices(self):
        self.assertEqual(build.annual_saving_percent({"price": "€30", "monthlyPrice": "€5"}), 50)
        # A rounded store price never inflates the claim: 12 x 4.99 = 59.88 against 30.99 is 48.2 %, shown as 48 %.
        self.assertEqual(build.annual_saving_percent({"price": "€30.99", "monthlyPrice": "€4.99"}), 48)
        self.assertNotIn("Most popular", self.pricing)  # no unverifiable claims

    def test_no_checkout_and_no_disabled_buttons(self):
        for path in ("/", "/pricing/"):
            html = page_html(self.out, path) if path != "/" else self.html
            self.assertNotIn("disabled", re.sub(r'<input[^>]*>', "", html.split('class="plans')[-1].split("</section>")[0]))
            self.assertNotRegex(html, r"checkout|Buy now|Subscribe now|Upgrade to")
        actions = re.findall(r'data-cta="(plan-[a-z-]+)" data-plan="([a-z]+)"', self.pricing)
        self.assertEqual(dict((p, c) for c, p in actions),
                         {"unregistered": "plan-get-app", "free": "plan-sign-in", "personal": "plan-demo", "family": "plan-demo"})

    def test_planned_price_notice_and_unconfirmed_limits(self):
        for html in (self.html, self.pricing):
            self.assertIn("Payments are not open yet: in the test version nothing can be bought", html)
        self.assertIn("amount to be confirmed", self.pricing)
        self.assertIn("Monthly allowance, to be confirmed", self.pricing)
        self.assertNotRegex(self.pricing, r"\b\d+ ?GB\b", "no storage quota is promised before it is approved")
        self.assertNotRegex(self.pricing, r"(?i)buy now|checkout|subscribe now")

    def test_free_tiers_have_no_cloud_files_or_sync(self):
        rows = {r["id"]: r["cells"] for r in self.cfg["entitlements"]["rows"]}
        self.assertEqual(rows["cloud-files"][1][0], "no")  # T18: a Free account cannot add files to tasks
        self.assertEqual([c[0] for c in rows["sync"][:2]], ["no", "no"])
        bad = copy.deepcopy(self.cfg)
        bad["plans"][1]["includes"] = bad["plans"][1]["includes"] + ["Sync between your devices"]
        with self.assertRaises(build.ConfigError):
            build.validate_plans(bad)
        bad = copy.deepcopy(self.cfg)
        next(r for r in bad["entitlements"]["rows"] if r["id"] == "cloud-files")["cells"][1] = ["yes", "Yes"]
        with self.assertRaises(build.ConfigError):
            build.validate_plans(bad)

    def test_plan_rules_refuse_enterprise_and_other_prices(self):
        bad = copy.deepcopy(self.cfg)
        bad["plans"].append({"id": "enterprise", "name": "Enterprise", "price": "Contact us", "summary": "x",
                             "includes": ["x"], "ctaKind": "get-app"})
        with self.assertRaises(build.ConfigError):
            build.validate_plans(bad)
        bad = copy.deepcopy(self.cfg)
        bad["plans"][2]["price"] = "€5"
        with self.assertRaises(build.ConfigError):
            build.validate_plans(bad)
        bad = copy.deepcopy(self.cfg)
        bad["plans"][3]["ctaKind"] = "checkout"
        with self.assertRaises(build.ConfigError):
            build.validate_plans(bad)

    def test_mail_archive_is_not_the_headline(self):
        personal = next(p for p in self.cfg["plans"] if p["id"] == "personal")
        self.assertEqual(personal["includes"][-1], "Mail archive in the Windows app")


# ---------------------------------------------------------------------------------------------------------------
# T05/T06 Screenshots, platforms, downloads
# ---------------------------------------------------------------------------------------------------------------

class PlatformsAndDownloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")
        cls.dl = page_html(cls.out, "/downloads/")

    def test_screenshot_manifest_has_provenance_and_files(self):
        # AL1-SPEC-0014 §9: paired captures only; each theme entry carries its provenance and checksum.
        for sid, shot in self.cfg["screenshots"].items():
            self.assertEqual(sorted(shot["themes"]), ["dark", "light"], sid)
            for theme in shot["themes"].values():
                for key in build.SHOT_FIELDS:
                    self.assertTrue(theme[key], f"{sid}.{key}")
        bad = json.loads(build.SCREENSHOTS.read_text(encoding="utf-8"))
        bad["screenshots"]["web-myday"] = {"platform": "web", "screen": "My Day", "alt": "x", "themes": {"light": {}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(build.ConfigError):
                build.load_screenshots(path)
        self.assertNotIn('data-concept="mobile-ui"', self.html, "no mockup phone UI")

    def test_screenshots_are_not_from_before_the_rename(self):
        # AL1-SPEC-0017: product pictures show "Hey Genda" without a DEV badge. Entries captured before the rename, from
        # a former host or build name, or from a development flavor or environment fail the build.
        current = json.loads(build.SCREENSHOTS.read_text(encoding="utf-8"))
        for sid, shot in current["screenshots"].items():
            for theme, entry in shot["themes"].items():
                self.assertGreaterEqual(entry["captured"], build.REBRAND_DATE, f"{sid}.{theme}")
                build.check_current_brand(f"{sid}.{theme}", entry)
        stale = [
            {"captured": "2026-11-29", "source": "heygenda-web@0e0d4be on app.heygenda.dev", "command": "node x"},
            {"captured": "2026-12-07", "source": "heygenda-web@22aea1f (Dev, app.alondra1.dev)", "command": "node x"},
            {"captured": "2026-12-07", "source": "heygenda-android@306cccb (dev flavor)", "command": "./gradlew x"},
            {"captured": "2026-12-07", "source": "heygenda-android@306cccb",
             "command": "./gradlew testDevDebugUnitTest --tests MarketingCaptureTest"},
            {"captured": "2026-12-07", "source": "heygenda-web@7efd158 on app.heygenda.dev (Dev)", "command": "node x"},
            {"captured": "2026-12-07", "source": "Alondra1 Windows Debug build", "command": "node x"},
        ]
        for entry in stale:
            with self.subTest(entry=entry), self.assertRaises(build.ConfigError):
                build.check_current_brand("x", entry)
        bad = json.loads(build.SCREENSHOTS.read_text(encoding="utf-8"))
        bad["screenshots"]["android-myday"]["themes"]["dark"]["source"] = "heygenda-android@306cccb (dev flavor)"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(build.ConfigError):
                build.load_screenshots(path)
        build.check_current_brand("ok", {"captured": "2026-12-07", "command": "node tools/capture/web.cjs light <outdir>",
                                         "source": "heygenda-web@0e0d4be on app.heygenda.dev (prod runtime config)"})

    def test_images_have_alt_and_dimensions(self):
        for path in self.cfg["routes"]:
            for img in parse(page_html(self.out, path)).images:
                self.assertIn("alt", img, f"{path}: {img.get('src')}")
                self.assertTrue(img.get("width") and img.get("height"), f"{path}: {img.get('src')}")

    def test_downloads_page(self):
        for anchor in ("windows", "web", "android"):
            self.assertIn(f'id="{anchor}"', self.dl)
        self.assertEqual(self.dl.count(">SHA-256 checksum</a>"), 2)
        self.assertEqual(self.dl.count('data-testid="download-primary-action"'), 3)
        self.assertIn("not code-signed", self.dl)
        self.assertIn("Never turn off your security software", self.dl)
        self.assertIn('href="https://app.heygenda.dev/demo"', self.dl)
        self.assertIn("Windows 10 (version 2004 or later) or Windows 11, 64-bit", self.dl)
        self.assertIn("Android 10 or newer", self.dl)

    def test_platform_rules(self):
        self.assertEqual([p["id"] for p in CONFIG["platforms"]], ["windows", "macos", "android", "ios", "tablet", "web"])
        bad = loaded()
        bad["platforms"][2]["status"] = "available"
        bad["platforms"][2]["downloadUrl"] = ""
        with self.assertRaises(build.ConfigError):
            build.validate(bad)
        bad = loaded()
        bad["platforms"][0].pop("checksumUrl")
        with self.assertRaises(build.ConfigError):
            build.validate(bad)
        bad = loaded()
        bad["platforms"][2]["modules"] = ["Mail"]
        with self.assertRaises(build.ConfigError):
            build.validate(bad)
        for index in (2, 5):  # Android and Web: To-do only (D-001, D-014)
            bad = loaded()
            bad["platforms"][index]["modules"] = ["To-do", "Notes"]
            with self.assertRaises(build.ConfigError):
                build.validate(bad)

    def test_own_price_on_comparison_pages_matches_catalog(self):
        """Hey Genda's own row on the comparison pages uses the billing catalog's price (D-026), not a stale one."""
        records = resources.load_tools()
        build.check_publisher_prices(records)
        own = next(t for t in records["tools"].values() if t.get("publisher"))
        own["paid"][0]["price"] = "10"
        with self.assertRaises(build.ConfigError):
            build.check_publisher_prices(records)
        self.assertNotIn("Mail", " ".join(own["strengths"]))


# ---------------------------------------------------------------------------------------------------------------
# T07 Use cases and templates
# ---------------------------------------------------------------------------------------------------------------

class UseCasesAndTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")

    def test_use_cases(self):
        self.assertEqual(self.html.count('class="uc-card'), 14)
        self.assertEqual(len(re.findall(r'href="https://app\.heygenda\.dev/demo\?scenario=[a-z-]+"', self.html)), 14)
        self.assertIn("data-gallery-prev", self.html)
        self.assertIn("data-gallery-dots", self.html)

    def test_templates_library(self):
        idx = page_html(self.out, "/templates/")
        self.assertEqual(idx.count("data-template-card="), len(self.cfg["templates"]))
        self.assertIn("data-template-search", idx)
        self.assertIn('data-filter="travel"', idx)
        for t in self.cfg["templates"]:
            detail = page_html(self.out, f"/templates/{t['id']}/")
            self.assertIn(t["title"], detail)
            if t.get("demoScenario"):
                self.assertIn(f"/demo?scenario={t['demoScenario']}", detail)
            self.assertIn("data-copy-template", detail, "copy fallback")
            # AL1-SPEC-0021 step 4: the Web app's import preview, for every template.
            self.assertIn(f'href="https://app.heygenda.dev/todo/template/{t["id"]}"', detail)

    def test_template_rules(self):
        data = json.loads((build.ROOT / "config" / "templates.json").read_text(encoding="utf-8"))
        data["templates"][0]["tasks"][0]["completed"] = True
        path = Path(tempfile.mkdtemp()) / "t.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_templates(path)
        data["templates"][0]["tasks"][0].pop("completed")
        data["templates"][0]["description"] = "Plan your startup launch"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_templates(path)

    def test_demo_scenarios_are_allowlisted(self):
        for t in self.cfg["templates"]:
            if t.get("demoScenario"):
                self.assertIn(t["demoScenario"], build.USE_CASE_IDS)


# ---------------------------------------------------------------------------------------------------------------
# T08 Articles
# ---------------------------------------------------------------------------------------------------------------

class Articles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev_out, *_ = built(environment="dev")
        cls.prod_out, *_ = built(environment="prod", legal=COMPLETE_LEGAL)
        cls.ids = {t["id"] for t in sitegen.load_templates()}

    def test_dev_shows_review_articles_with_a_label_prod_does_not(self):
        dev = page_html(self.dev_out, "/articles/")
        self.assertEqual(dev.count("data-article="), 15)
        self.assertIn("In review", dev)
        prod = page_html(self.prod_out, "/articles/")
        self.assertEqual(prod.count("data-article="), 0)
        self.assertFalse((self.prod_out / "articles" / "shared-trip-planning-checklist").exists())
        self.assertNotIn("/articles/shared-trip-planning-checklist/", (self.prod_out / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertNotIn("<item>", (self.prod_out / "articles" / "feed.xml").read_text(encoding="utf-8"))

    def test_article_page_metadata(self):
        html = page_html(self.dev_out, "/articles/shared-trip-planning-checklist/")
        page = parse(html)
        self.assertEqual(page.meta["og:type"], "article")
        self.assertIn('"@type": "Article"', html)
        self.assertIn('"datePublished": "2026-11-29"', html)
        self.assertIn("On this page", html)
        self.assertIn('href="/templates/summer-vacation/"', html)
        self.assertIn("Related articles", html)

    def test_feed_search_index_and_categories(self):
        feed = (self.dev_out / "articles" / "feed.xml").read_text(encoding="utf-8")
        self.assertEqual(feed.count("<item>"), 15)
        self.assertIn("<link>https://heygenda.dev/articles/shared-trip-planning-checklist/</link>", feed)
        index = json.loads((self.dev_out / "articles" / "search-index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index), 15)
        self.assertTrue((self.dev_out / "articles" / "category" / "travel" / "index.html").exists())

    def test_drafts_and_future_articles_are_never_built(self):
        folder = Path(tempfile.mkdtemp())
        body = "\n\n## Part\n\n" + ("word " * 260)
        base = ("---\nid: {id}\nslug: {slug}\ntitle: T\ndescription: D\ncategory: lists\nstatus: {status}\n"
                "publishedAt: {date}\nupdatedAt: {date}\nauthor: Hey Genda\n---\n")
        for i, (status, date) in enumerate((("draft", "2026-11-01"), ("published", "2026-12-31"), ("published", "2026-11-01"))):
            (folder / f"{i}.md").write_text(base.format(id=f"x{i}", slug=f"s{i}", status=status, date=date) + body, encoding="utf-8")
        shown = sitegen.load_articles("prod", TODAY, set(), folder)
        self.assertEqual([a["slug"] for a in shown], ["s2"])

    def test_article_validation(self):
        folder = Path(tempfile.mkdtemp())
        text = ("---\nid: x\nslug: s\ntitle: T\ndescription: D\ncategory: lists\nstatus: published\n"
                "publishedAt: 2026-11-01\nupdatedAt: 2026-11-01\nauthor: Hey Genda\n---\n\nToo short.\n")
        (folder / "a.md").write_text(text, encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_articles("dev", TODAY, set(), folder)


class PromptIdeas(unittest.TestCase):
    """AL1-SPEC-0021 §5-§7: the prompt library and the prompt in articles (T01, T02, T05)."""

    @classmethod
    def setUpClass(cls):
        cls.dev_out, cls.cfg, *_ = built(environment="dev")
        cls.prod_out, *_ = built(environment="prod", legal=COMPLETE_LEGAL)

    def test_library_lists_every_prompt_with_its_exact_text_on_dev_only(self):
        html = page_html(self.dev_out, build.IDEAS_PATH)
        self.assertEqual(html.count("data-prompt-card="), len(self.cfg["prompts"]))
        for p in self.cfg["prompts"]:
            self.assertIn(build.esc(p["text"]), html)
        self.assertIn("Example prepared in advance. Your results may differ.", html)
        for p in self.cfg["prompts"]:
            self.assertIn(f'href="https://app.heygenda.dev/todo/plan/{p["id"]}"', html)
        self.assertFalse((self.prod_out / "plan-for-me").exists())
        self.assertNotIn("/ideas/", (self.prod_out / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertNotIn(build.IDEAS_PATH, page_html(self.prod_out, "/templates/"))

    def test_user_facing_name_is_plan_for_me(self):
        """GAP-102 (owner decision 2026-12-06): no page says "Magic List"; the old library address answers with a 301.
        Analytics event names (magic_list_cta_click) are internal and stay stable for reporting."""
        self.assertEqual(build.IDEAS_PATH, "/plan-for-me/ideas/")
        self.assertFalse((self.dev_out / "magic-list").exists())
        for out in (self.dev_out, self.prod_out):
            for page in out.rglob("*.html"):
                self.assertNotRegex(page.read_text(encoding="utf-8"), r"(?i)magic[ -]lists?", page)
        conf = (build.ROOT / "nginx" / "templates" / "default.conf.template").read_text(encoding="utf-8")
        rule = re.search(r"location ~ (\^/magic-list\S*) \{ return 301 (\S+); \}", conf)
        self.assertIsNotNone(rule)
        self.assertEqual(rule[2], build.IDEAS_PATH)
        for old in build.IDEAS_OLD_PATHS + tuple(p.rstrip("/") for p in build.IDEAS_OLD_PATHS):
            self.assertRegex(old, rule[1], old)
        self.assertNotRegex("/magic-list/ideas/x", rule[1])
        self.assertIn("magic_list_cta_click", (build.ROOT / "src" / "main.js").read_text(encoding="utf-8"))

    def test_article_places_its_prompt_where_the_marker_is(self):
        html = page_html(self.dev_out, "/articles/party-planning-checklist/")
        self.assertEqual(html.count('data-prompt-card="party-15-guests"'), 1)
        self.assertNotIn(sitegen.PROMPT_MARKER, html)
        self.assertLess(html.index('id="after-the-party"'), html.index("data-prompt-card"))
        self.assertLess(html.index("data-prompt-card"), html.index('id="turn-it-into-your-party-list-in-hey-genda"'))

    def test_prompt_rules(self):
        data = json.loads((build.ROOT / "config" / "prompts.json").read_text(encoding="utf-8"))
        templates = {t["id"] for t in sitegen.load_templates()}
        path = Path(tempfile.mkdtemp()) / "p.json"
        for change in ({"templateId": "nope"}, {"articleId": "nope"}, {"text": "short"}, {"category": "work"},
                       {"sample": ["one", "two"]}, {"text": "Plan the launch of my startup with investors and a budget."}):
            bad = copy.deepcopy(data)
            bad["prompts"][0].update(change)
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(sitegen.ContentError, msg=change):
                sitegen.load_prompts(templates, sitegen.article_ids(), path)
        bad = copy.deepcopy(data)
        bad["prompts"].append(bad["prompts"][0])
        path.write_text(json.dumps(bad), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_prompts(templates, sitegen.article_ids(), path)

    def test_article_prompt_marker_rules(self):
        folder = Path(tempfile.mkdtemp())
        head = ("---\nid: x\nslug: s\ntitle: T\ndescription: D\ncategory: lists\nstatus: published\n"
                "publishedAt: 2026-11-01\nupdatedAt: 2026-11-01\nauthor: Hey Genda\n{extra}---\n\nIntro.\n\n{marker}## Part\n\n" + "word " * 260)
        for extra, marker in (("promptId: party-15-guests\n", ""), ("", "@prompt\n\n"), ("promptId: nope\n", "@prompt\n\n")):
            (folder / "a.md").write_text(head.format(extra=extra, marker=marker), encoding="utf-8")
            with self.assertRaises(sitegen.ContentError, msg=(extra, marker)):
                sitegen.load_articles("dev", TODAY, set(), folder, prompt_ids={"party-15-guests"})
        (folder / "a.md").write_text(head.format(extra="promptId: party-15-guests\n", marker="@prompt\n\n"), encoding="utf-8")
        self.assertEqual(sitegen.load_articles("dev", TODAY, set(), folder, prompt_ids={"party-15-guests"})[0]["prompt"], "party-15-guests")


class ArticlesWaveOne(unittest.TestCase):
    """AL1-SPEC-0021 §3 (T01, T02): the new use-case articles, built on DEV once their date has come, never on prod."""

    WAVE = {"a16": ("moving-house-checklist", "moving-eight-weeks", "home"), "a17": ("yearly-goals-action-plan", "yearly-goals-2027", "goals"),
            "a18": ("personal-trainer-workout-planner", "beginner-workout-four-weeks", "fitness"),
            "a19": ("shared-homework-planner", "algebra-homework-week", "study")}

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="heygenda-www-wave-")) / "dist"
        build.build(cls.out, env={}, year=2026, environment="dev", today=datetime.date(2026, 12, 6))

    def test_each_article_has_its_prompt_category_and_links(self):
        for aid, (slug, prompt, category) in self.WAVE.items():
            html = page_html(self.out, f"/articles/{slug}/")
            self.assertEqual(html.count(f'data-prompt-card="{prompt}"'), 1, slug)
            self.assertIn(f'href="/articles/category/{category}/"', html, slug)
            self.assertIn("In review", html, slug)
            self.assertNotIn("Read the guide", html[html.index("data-prompt-card"):html.index("</article>", html.index("data-prompt-card"))], slug)
        ideas = page_html(self.out, build.IDEAS_PATH)
        for aid, (slug, *_ ) in self.WAVE.items():
            self.assertIn(f'href="/articles/{slug}/"', ideas)

    def test_articles_state_plan_rules_truthfully(self):
        for slug, *_ in self.WAVE.values():
            text = page_html(self.out, f"/articles/{slug}/")
            self.assertNotRegex(text, r"(?i)guarantee|automatically schedul|grades? (?:you|your)|medical advice")
            self.assertIn("needs a signed-in account with a plan that includes it", text, slug)


class ArticlesReworked(unittest.TestCase):
    """AL1-SPEC-0021 §3, §4 and §5 (T01-T03): the six overlapping articles on the §3 slugs and layout, old addresses
    answered with a 301, and the article's template next to its prompt."""

    REWORKED = {"a08": ("party-planning-checklist", "plan-a-birthday-party", "birthday-party"),
                "a04": ("shared-trip-planning-checklist", "plan-a-vacation", "summer-vacation"),
                "a06": ("shared-family-todo-list", "household-chores-list", "household-chores"),
                "a07": ("exam-study-plan", "exam-preparation-plan", "exam-preparation"),
                "a01": ("ai-daily-planner", "plan-your-day-with-a-to-do-list", "todays-priorities")}

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="heygenda-www-rework-")) / "dist"
        build.build(cls.out, env={}, year=2026, environment="dev", today=datetime.date(2026, 12, 6))
        cls.articles = sitegen.load_articles("dev", datetime.date(2100, 1, 1), {t["id"] for t in sitegen.load_templates()})

    def test_layout_prompt_then_template_with_both_ways_into_the_app(self):
        for aid, (slug, old, template) in self.REWORKED.items():
            html = page_html(self.out, f"/articles/{slug}/")
            self.assertFalse((self.out / "articles" / old).exists(), old)
            self.assertNotIn(sitegen.TEMPLATE_MARKER, html, slug)
            self.assertEqual(html.count(f'data-template-card="{template}"'), 1, slug)
            self.assertIn(f'data-template-import="{template}" data-template-article="{aid}"', html, slug)
            self.assertLess(html.index("data-prompt-card"), html.index("data-template-card"), slug)
            self.assertIn(f'/todo/plan/', html, slug)
            self.assertIn(f'/todo/template/{template}?from={aid}"', html, slug)
            self.assertRegex(html, rf'/todo/plan/[a-z0-9-]+\?from={aid}"', slug)
            self.assertIn("needs a signed-in account with a plan that includes it", html, slug)
            self.assertNotRegex(html, r"(?i)guarantee|automatically schedul|being built for Hey Genda|not available yet", slug)
            words = next(a["words"] for a in self.articles if a["id"] == aid)
            self.assertTrue(700 <= words <= 1200, (slug, words))

    def test_no_page_links_to_an_old_address(self):
        old = [v[1] for v in self.REWORKED.values()]
        for page in self.out.rglob("*.html"):
            text = page.read_text(encoding="utf-8")
            for slug in old:
                self.assertNotIn(f"/articles/{slug}/", text, page)

    def test_every_previous_slug_has_exactly_one_redirect_and_no_rule_is_stale(self):
        conf = (build.ROOT / "nginx" / "templates" / "default.conf.template").read_text(encoding="utf-8")
        rules = dict(re.findall(r"location ~ \^/articles/([a-z0-9-]+)/\?\$ \{ return 301 /articles/([a-z0-9-]+)/; \}", conf))
        wanted = {old: a["slug"] for a in self.articles for old in a["previous"]}
        self.assertEqual(rules, wanted)
        for _, (slug, old, _) in self.REWORKED.items():
            self.assertEqual(wanted[old], slug)

    def test_marker_and_previous_slug_rules(self):
        folder = Path(tempfile.mkdtemp())
        head = ("---\nid: x\nslug: s\ntitle: T\ndescription: D\ncategory: lists\nstatus: published\n"
                "publishedAt: 2026-11-01\nupdatedAt: 2026-11-01\nauthor: Hey Genda\n{extra}---\n\nIntro.\n\n{marker}## Part\n\n" + "word " * 260)
        for extra, marker in (("", "@template\n\n"), ("templateIds: [t1]\n", "@template\n\n@template\n\n"),
                              ("previousSlugs: [s]\n", ""), ("previousSlugs: [Bad Slug]\n", "")):
            (folder / "a.md").write_text(head.format(extra=extra, marker=marker), encoding="utf-8")
            with self.assertRaises(sitegen.ContentError, msg=(extra, marker)):
                sitegen.load_articles("dev", TODAY, {"t1"}, folder)
        (folder / "a.md").write_text(head.format(extra="templateIds: [t1]\npreviousSlugs: [old]\n", marker="@template\n\n"), encoding="utf-8")
        self.assertEqual(sitegen.load_articles("dev", TODAY, {"t1"}, folder)[0]["previous"], ["old"])
        (folder / "b.md").write_text(head.format(extra="", marker="").replace("id: x", "id: y").replace("slug: s", "slug: old"), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_articles("dev", TODAY, {"t1"}, folder)


class ArticleScreenshots(unittest.TestCase):
    """AL1-SPEC-0021 §4 item 1 and §9 (GAP-105): every article with a prompt shows real captures from the Web app, the
    prompt in Plan for me and the plan the AI returned, with the saved list as its hero; the template's import preview
    next to its card. Paired light and dark, sized, lazy below the fold, labelled as a real example; one generation each."""

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="heygenda-www-shots-")) / "dist"
        build.build(cls.out, env={}, year=2026, environment="dev", today=datetime.date(2026, 12, 6))
        cls.config = loaded("dev")
        cls.shots = cls.config["articleShots"]
        cls.articles = sitegen.load_articles("dev", datetime.date(2100, 1, 1), {t["id"] for t in cls.config["templates"]})

    def test_every_article_prompt_has_real_captures_with_provenance(self):
        prompted = {a["prompt"] for a in self.articles if a["prompt"]}
        self.assertTrue(prompted)
        self.assertEqual(prompted - set(self.shots["prompts"]), set(), "articles with a prompt but no real capture")
        texts = {p["id"]: p["text"] for p in self.config["prompts"]}
        for pid, entry in self.shots["prompts"].items():
            self.assertEqual(entry["prompt"], texts[pid], f"{pid}: captured with the website's exact prompt")
            self.assertEqual(entry["generateCalls"], 1, f"{pid}: one generation per prompt (AI budget)")
            self.assertIn("Dev", entry["source"])

    def test_article_shows_hero_prompt_and_result_labelled_and_paired(self):
        for a in self.articles:
            if a["prompt"] not in self.shots["prompts"]:
                continue
            html = page_html(self.out, f"/articles/{a['slug']}/")
            head = html[html.index('<header class="article-head">'):html.index("</header>", html.index('<header class="article-head">'))]
            self.assertIn('data-shot="plan-list"', head, a["slug"])
            self.assertEqual(html.count('data-shot="plan-prompt"'), 1, a["slug"])
            self.assertEqual(html.count('data-shot="plan-result"'), 1, a["slug"])
            self.assertLess(html.index("data-prompt-card"), html.index('data-shot="plan-prompt"'), a["slug"])
            self.assertIn(build.REAL_NOTE, html, a["slug"])
            for kind in ("prompt", "result", "list"):
                for theme in ("light", "dark"):
                    self.assertIn(f"plan-{a['prompt']}-{kind}-{theme}-1440.webp", html, (a["slug"], kind, theme))
            for img in re.findall(r'<img [^>]*data-theme-shot="[a-z]+"[^>]*>', html[html.index('data-shot="plan-prompt"'):]):
                if 'src="/images/articles/' in img or "articles/" in img:
                    self.assertIn('loading="lazy"', img)
            for img in re.findall(r'<img [^>]*/images/articles/[^>]*>', html):
                self.assertRegex(img, r'alt="[^"]{20,}"')
                self.assertRegex(img, r'width="\d+" height="\d+"')

    def test_template_import_preview_next_to_the_template_card(self):
        titles = {t["id"]: t["title"] for t in self.config["templates"]}
        seen = 0
        for a in self.articles:
            if not a["templates"] or a["templates"][0] not in self.shots["templates"]:
                continue
            html = page_html(self.out, f"/articles/{a['slug']}/")
            if '<div class="article-template">' not in html:
                continue  # no @template line: the template is only linked at the end
            block = html[html.index('<div class="article-template">'):]
            self.assertIn('data-shot="template-import"', block, a["slug"])
            self.assertIn(f"Adding the “{titles[a['templates'][0]]}” template", html_lib.unescape(html), a["slug"])
            seen += 1
        self.assertGreater(seen, 0)

    def test_manifest_rules(self):
        path = Path(tempfile.mkdtemp()) / "shots.json"
        good = json.loads(build.ARTICLE_SHOTS.read_text(encoding="utf-8"))
        pid = next(iter(good["prompts"]))
        for change in (lambda d: d["prompts"].update({"no-such-prompt": d["prompts"][pid]}),
                       lambda d: d["prompts"][pid].pop("provider"),
                       lambda d: d["prompts"][pid]["shots"].pop("result"),
                       lambda d: d["prompts"][pid]["shots"]["prompt"]["themes"].pop("dark"),
                       lambda d: d["prompts"][pid]["shots"]["list"].update({"alt": ""}),
                       # AL1-SPEC-0017: no capture from before the rename or from a build showing the DEV badge.
                       lambda d: d["prompts"][pid].update({"captured": "2026-12-04"}),
                       lambda d: d["prompts"][pid].update({"source": "heygenda-web@7efd158 on app.alondra1.dev (Dev)"}),
                       lambda d: next(iter(d["templates"].values())).update({"captured": "2026-11-30"})):
            data = json.loads(json.dumps(good))
            change(data)
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(build.ConfigError):
                build.load_article_shots({p["id"] for p in self.config["prompts"]}, {t["id"] for t in self.config["templates"]}, path)

    def test_prod_builds_no_article_captures_into_pages(self):
        out = Path(tempfile.mkdtemp(prefix="heygenda-www-shots-prod-")) / "dist"
        build.build(out, env={}, year=2026, environment="prod", today=datetime.date(2026, 12, 6))
        for page in out.rglob("*.html"):
            self.assertNotIn("/images/articles/", page.read_text(encoding="utf-8"), page)
class FreelancerArticle(unittest.TestCase):
    """AL1-SPEC-0021 ART-09 (T01-T03, T23): the freelancer guide, allowed as the one exception to the personal-topics
    rule (owner decision 2026-12-06, strategy GAP-103). DEV only while in review, with its prompt and its template."""

    SLUG, PROMPT, TEMPLATE = "freelancer-task-management", "freelance-client-onboarding", "client-onboarding"

    @classmethod
    def setUpClass(cls):
        day = datetime.date(2026, 12, 6)
        cls.out = Path(tempfile.mkdtemp(prefix="heygenda-www-art09-")) / "dist"
        build.build(cls.out, env={}, year=2026, environment="dev", today=day)
        cls.prod = Path(tempfile.mkdtemp(prefix="heygenda-www-art09-prod-")) / "dist"
        build.build(cls.prod, env={}, year=2026, environment="prod", today=day, legal_path=legal_file(COMPLETE_LEGAL))
        cls.article = next(a for a in sitegen.load_articles("dev", day, {t["id"] for t in sitegen.load_templates()}) if a["id"] == "a20")

    def test_layout_prompt_template_and_links_on_dev(self):
        html = page_html(self.out, f"/articles/{self.SLUG}/")
        self.assertIn("In review", html)
        self.assertIn('href="/articles/category/freelance/"', html)
        self.assertEqual(html.count(f'data-prompt-card="{self.PROMPT}"'), 1)
        self.assertEqual(html.count(f'data-template-card="{self.TEMPLATE}"'), 1)
        self.assertLess(html.index("data-prompt-card"), html.index("data-template-card"))
        self.assertIn(f"/todo/plan/{self.PROMPT}?from=a20\"", html)
        self.assertIn(f"/todo/template/{self.TEMPLATE}?from=a20\"", html)
        self.assertIn("needs a signed-in account with a plan that includes it", html)
        self.assertTrue(700 <= self.article["words"] <= 1200, self.article["words"])
        self.assertIn(f'href="/articles/{self.SLUG}/"', page_html(self.out, build.IDEAS_PATH))
        self.assertIn("In review", page_html(self.out, f"/templates/{self.TEMPLATE}/"))

    def test_claims_stay_inside_the_product(self):
        text = self.article["text"]
        # Not a CRM, invoicing or enterprise tool; no scheduling promise; saved plans land in personal lists (GAP-104).
        self.assertIn("not a CRM, an invoicing tool or enterprise project management software", text)
        self.assertIn("personal list cannot be shared later", text)
        self.assertIn("does not decide when you do it", text)
        self.assertNotRegex(text, r"(?i)guarantee|automatically schedul|time tracking|send(s)? (the |your )?invoices? for you")

    def test_review_content_is_not_built_on_prod(self):
        self.assertFalse((self.prod / "articles" / self.SLUG).exists())
        self.assertFalse((self.prod / "templates" / self.TEMPLATE).exists())
        self.assertFalse((self.prod / "articles" / "category" / "freelance").exists())
        for page in self.prod.rglob("*.html"):
            text = page.read_text(encoding="utf-8")
            self.assertNotIn(self.TEMPLATE, text, page)
            self.assertNotIn(self.SLUG, text, page)
        self.assertNotIn(self.TEMPLATE, (self.prod / "sitemap.xml").read_text(encoding="utf-8"))

    def test_topic_exception_is_one_article_and_a_few_words(self):
        self.assertEqual(set(sitegen.TOPIC_EXCEPTIONS), {"a20"})
        self.assertTrue(sitegen.TOPIC_EXCEPTIONS["a20"] <= {"business", "enterprise", "invoice", "invoices"})
        sitegen.check_topics("a20", "Not an invoicing tool or enterprise software; none of their business.", "a20")
        for article_id, text in (("a19", "none of their business"), ("", "enterprise software"), ("a01", "send the invoice"),
                                 ("a20", "a startup plan"), ("a20", "a project budget"), ("a20", "finance reports"),
                                 ("a20", "investors"), ("a20", "corporate clients")):
            with self.assertRaises(sitegen.ContentError, msg=(article_id, text)):
                sitegen.check_topics("x", text, article_id)
        # Prompts, templates and pages get no exception, even for the freelancer guide's own prompt and template.
        data = json.loads((build.ROOT / "config" / "prompts.json").read_text(encoding="utf-8"))
        bad = copy.deepcopy(data)
        next(p for p in bad["prompts"] if p["id"] == self.PROMPT)["text"] += " Add a task for the business invoice."
        path = Path(tempfile.mkdtemp()) / "p.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_prompts({t["id"] for t in sitegen.load_templates()}, sitegen.article_ids(), path)

    def test_template_status_and_prod_references(self):
        data = json.loads((build.ROOT / "config" / "templates.json").read_text(encoding="utf-8"))
        self.assertEqual(next(t for t in data["templates"] if t["id"] == self.TEMPLATE)["status"], "review")
        bad = copy.deepcopy(data)
        bad["templates"][0]["status"] = "draft"
        path = Path(tempfile.mkdtemp()) / "t.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            sitegen.load_templates(path)


# ---------------------------------------------------------------------------------------------------------------
# Markdown safety
# ---------------------------------------------------------------------------------------------------------------

class SharedListsPage(unittest.TestCase):
    """AL1-SPEC-0010 §4.1: /features/shared-lists/ claims only what the Web, Windows and Android apps ship (no Mac or
    iPhone), with a real capture; in review it is built on dev only, like an article in review."""

    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, *_ = built(environment="dev")
        cls.page = page_html(cls.out, "/features/shared-lists/")
        cls.text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", cls.page))

    def test_platforms_come_from_the_feature_manifest(self):
        f = next(x for x in self.cfg["features"] if x["id"] == "shared-lists")
        self.assertEqual(f["platforms"], {"windows": "available", "android": "available", "web": "available",
                                          "macos": "unavailable", "ios": "unavailable"})
        self.assertIn("Available in the test versions on Windows, Android and the Web.", self.text)
        self.assertIn("There are no Mac or iPhone apps yet.", self.text)
        self.assertNotRegex(self.text, r"(Mac|iPhone)[^.]{0,30}\b(available|works?)\b")

    def test_real_capture_in_both_themes(self):
        self.assertIn('data-shot="shared-together"', self.page)
        for theme in ("light", "dark"):
            self.assertIn(f"/images/features/shared-together-{theme}-720.png", self.page)
        shot = self.cfg["featureShots"]["shared-together"]
        self.assertGreaterEqual(shot["captured"], "2026-12-05")
        self.assertIn("app.heygenda.dev", shot["source"])

    def test_use_case_links_only_to_built_articles(self):
        links = re.findall(r'href="(/articles/[^"]+/)"', self.page)
        self.assertTrue(links)
        for link in links:
            self.assertTrue((self.out / link.strip("/") / "index.html").is_file(), link)

    def test_features_page_links_to_it_on_dev_only(self):
        self.assertIn('href="/features/shared-lists/"', page_html(self.out, "/features/"))
        out, *_ = built(environment="prod")
        self.assertFalse((out / "features" / "shared-lists" / "index.html").exists())
        self.assertNotIn("/features/shared-lists/", page_html(out, "/features/"))
        self.assertNotIn("/features/shared-lists/", (out / "sitemap.xml").read_text(encoding="utf-8"))

    def test_no_attachment_or_public_link_promise(self):
        self.assertIn("attachments are not part of shared lists", self.text)
        self.assertIn("No public links", self.text)


class MarkdownSafety(unittest.TestCase):
    def test_text_is_escaped_and_html_refused(self):
        html, _ = sitegen.markdown("A <b>bold</b> & claim")
        self.assertIn("A &lt;b&gt;bold&lt;/b&gt; &amp; claim", html)
        with self.assertRaises(sitegen.ContentError):
            sitegen.markdown("<script>alert(1)</script>")

    def test_only_safe_links_and_existing_images(self):
        for bad in ("[x](javascript:alert(1))", "[x](http://example.com)", "[x](//evil.example)", "![x](/images/nope.png)",
                    "![x](https://example.com/a.png)"):
            with self.assertRaises(sitegen.ContentError, msg=bad):
                sitegen.markdown(bad)
        html, _ = sitegen.markdown("[ok](/faq/) and [ext](https://example.com) **b** *i* `c`")
        self.assertIn('<a href="/faq/">ok</a>', html)
        self.assertIn("<strong>b</strong>", html)
        self.assertIn("<code>c</code>", html)

    def test_headings_tables_lists(self):
        html, headings = sitegen.markdown("## One\n\n- a\n- b\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n")
        self.assertEqual(headings, [(2, "one", "One")])
        self.assertIn("<ul><li>a</li><li>b</li></ul>", html)
        self.assertIn('<th scope="col">A</th>', html)


# ---------------------------------------------------------------------------------------------------------------
# T09 Docs, FAQ, company pages, legal
# ---------------------------------------------------------------------------------------------------------------

class ContentPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")

    def test_pages_have_real_content(self):
        for path in ("/getting-started/", "/docs/", "/faq/", "/about/", "/whats-new/", "/feedback/", "/demo/",
                     "/features/", "/test-information/"):
            text = re.sub(r"<[^>]+>", " ", page_html(self.out, path))
            main = text[text.index("Skip to content"):]
            self.assertGreater(len(main.split()), 120, f"{path} looks empty")

    def test_docs_cover_the_features(self):
        idx = page_html(self.out, "/docs/")
        for slug in ("tasks", "lists", "my-day-and-views", "dates-and-reminders", "steps-and-tags", "plan-for-me",
                     "sync-and-accounts", "attachments", "data-export-and-deletion", "troubleshooting"):
            self.assertIn(f'href="/docs/{slug}/"', idx)

    def test_faq_preview_links_the_faq(self):
        # §7.9: an accordion of buttons with aria-expanded; the full FAQ covers sharing and devices too.
        self.assertEqual(self.html.count('class="acc-button"'), 6)
        self.assertEqual(self.html.count('aria-expanded="false" aria-controls="faq-'), 6)
        self.assertNotIn("<details", self.html[self.html.index('id="faq"'):])
        self.assertIn('href="/faq/"', self.html)

    def test_feedback_warns_about_public_reports(self):
        html = page_html(self.out, "/feedback/")
        self.assertIn("Reports are public", html)
        self.assertIn("https://github.com/alondrauno/heygenda-www/issues/new/choose", html)

    def test_whats_new_uses_dated_entries_only(self):
        html = page_html(self.out, "/whats-new/")
        self.assertRegex(html, r'<h2 id="s-29-november-2026">29 November 2026</h2>')
        self.assertIn("There are no public releases yet", html)

    def test_privacy_does_not_overclaim_file_backups(self):
        html = page_html(self.out, "/privacy/")
        self.assertNotIn("backups of the database and stored files are kept for up to 35 days", html)
        self.assertIn("database are deleted after 35 days", html)
        self.assertIn("Backup copies of stored files (pictures and attached files) are deleted 90 days", html)
        self.assertNotIn("is being decided before launch", html)


class LegalPages(unittest.TestCase):
    """Privacy, Terms and Contact: drafts on dev; on prod only when complete, and analytics only with a privacy policy."""

    def test_committed_legal_file_is_valid(self):
        self.assertEqual(set(build.load_legal()), set(build.LEGAL_FIELDS))

    def test_dev_shows_drafts_with_notice(self):
        out, *_ = built(environment="dev")
        for slug in build.LEGAL_PAGES:
            text = page_html(out, f"/{slug}/")
            self.assertIn('class="legal-draft"', text)
            self.assertIn('content="noindex, nofollow"', text)

    def test_prod_with_placeholders_publishes_no_pages_and_no_analytics(self):
        legal = dict(COMPLETE_LEGAL, operatorName="[OPERATOR LEGAL NAME]")
        out, cfg, html, page = built(environment="prod", legal=legal)
        for slug in build.LEGAL_PAGES:
            self.assertFalse((out / slug).exists())
        self.assertNotIn("data-gtm-id", html)
        self.assertNotIn("/privacy/", (out / "sitemap.xml").read_text(encoding="utf-8"))

    def test_prod_complete_publishes_pages_and_consent_link(self):
        out, cfg, html, page = built(environment="prod", legal=COMPLETE_LEGAL)
        sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
        for slug in build.LEGAL_PAGES:
            self.assertIn(f"<loc>https://heygenda.com/{slug}/</loc>", sitemap)
            text = page_html(out, f"/{slug}/")
            self.assertNotIn("legal-draft", text)
            self.assertIsNone(build.PLACEHOLDER.search(text), f"{slug} still has a placeholder")
        self.assertIn('href="/privacy/"', html[html.index('id="consent"'):])

    def test_privacy_policy_names_what_the_product_does(self):
        out, *_ = built(environment="prod", legal=COMPLETE_LEGAL)
        text = page_html(out, "/privacy/")
        for fact in ("Google Analytics", "only with your consent", "Hetzner Online GmbH", "Cloudflare", "Example Mail Service",
                     "Azure OpenAI", "35 days", "30 days", "not end-to-end encrypted", "privacy@example.com",
                     "noreply@example.com", "the Example Data Protection Authority", "autoriteitpersoonsgegevens.nl",
                     "Version 1.0, effective 1 January 2027", "not appointed a data protection officer"):
            self.assertIn(fact, text)

    def test_values_are_escaped_and_emails_checked(self):
        out, *_ = built(environment="dev", legal=dict(COMPLETE_LEGAL, operatorName="A <b>&</b> Co"))
        self.assertIn("A &lt;b&gt;&amp;&lt;/b&gt; Co", page_html(out, "/contact/"))
        with self.assertRaises(build.ConfigError):
            built(environment="dev", legal=dict(COMPLETE_LEGAL, supportEmail="not an email"))

    def test_legal_notice_and_contact_carry_the_operator_details(self):
        out, *_ = built(environment="prod", legal=COMPLETE_LEGAL)
        notice = page_html(out, "/legal/")
        for fact in ("Example Operator B.V.", "Example Street 1, 1011 AB Amsterdam, Netherlands", "00000000",
                     "NL000000000B01", 'href="tel:+31600000000"', 'href="mailto:support@example.com"'):
            self.assertIn(fact, notice)
        self.assertNotRegex(notice, r"Represented by|supervisory", "no representative or supervisory authority (§11.3)")
        contact = page_html(out, "/contact/")
        for fact in ("mailto:support@example.com", "mailto:hello@example.com", "mailto:privacy@example.com", 'href="/legal/"'):
            self.assertIn(fact, contact)
        self.assertNotIn("mailto:noreply@", contact, "noreply is never a contact address (§11.7)")
        terms = page_html(out, "/terms/")
        terms = re.sub(r"\s+", " ", page_html(out, "/terms/"))
        for fact in ("€5 a month or €30 a year", "€10 a month or €60 a year", "within 14 days", "Version 1.0",
                     "renews automatically", "governed by the law of the Netherlands"):
            self.assertIn(fact, terms)
        self.assertIn("Last updated 1 January 2027", page_html(out, "/cookies/"))

    def test_footer_has_a_compact_legal_column_and_operator_copyright(self):
        out, _, html, _ = built(environment="prod", legal=COMPLETE_LEGAL)
        footer = html[html.index('class="site-footer"'):]
        self.assertIn('id="footer-legal"', footer)
        for slug in ("legal", "privacy", "terms", "cookies"):
            self.assertIn(f'href="/{slug}/"', footer)
        self.assertIn("Example Operator B.V. · Hey Genda", footer)
        self.assertNotIn("00000000", footer, "the company record is not repeated in the footer (§11.2)")

    def test_release_gate_fails_while_details_are_unconfirmed(self):
        self.assertTrue(build.legal_placeholders(build.load_legal()), "committed legal.json lacks the owner's address")
        self.assertEqual(build.legal_placeholders(COMPLETE_LEGAL), [])


# ---------------------------------------------------------------------------------------------------------------
# T13 Plan for me preview
# ---------------------------------------------------------------------------------------------------------------

class PlanForMe(unittest.TestCase):
    def test_fixed_example_without_completed_tasks_or_model_calls(self):
        out, cfg, html, page = built(environment="dev")
        section = html[html.index('id="plan-for-me"'):html.index("</section>", html.index('id="plan-for-me"'))]
        self.assertEqual(section.count('class="stage"'), 3)  # describe, review, edit and save (§7.4)
        self.assertIn("prepared in advance", section)
        self.assertIn("suggestions can be wrong", section)
        self.assertIn("Needs an account", section)
        self.assertNotIn("app-row--done", section)
        self.assertNotIn("/v1/planning", html)
        self.assertIn('href="/docs/plan-for-me/"', section)


# ---------------------------------------------------------------------------------------------------------------
# T14 SEO, environments, consent
# ---------------------------------------------------------------------------------------------------------------

class EnvironmentVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev_out, cls.dev_cfg, cls.dev, cls.dev_page = built(environment="dev")
        cls.prod_out, cls.prod_cfg, cls.prod, cls.prod_page = built(environment="prod", legal=COMPLETE_LEGAL)

    def test_dev_is_noindex_without_analytics(self):
        self.assertEqual(self.dev_page.meta.get("robots"), "noindex, nofollow")
        self.assertEqual((self.dev_out / "robots.txt").read_text(encoding="utf-8"), "User-agent: *\nDisallow: /\n")
        self.assertFalse((self.dev_out / "sitemap.xml").exists())
        self.assertNotIn("googletagmanager", self.dev)
        for path in self.dev_cfg["routes"]:
            self.assertIn('content="noindex, nofollow"', page_html(self.dev_out, path), path)

    def test_prod_sitemap_lists_every_public_page(self):
        sitemap = (self.prod_out / "sitemap.xml").read_text(encoding="utf-8")
        for path in self.prod_cfg["routes"]:
            self.assertIn(f"<loc>https://heygenda.com{path}</loc>", sitemap)
        self.assertNotIn("test-information", sitemap)
        self.assertIn("Sitemap: https://heygenda.com/sitemap.xml", (self.prod_out / "robots.txt").read_text(encoding="utf-8"))

    def test_prod_never_names_a_dev_host_and_has_no_test_notice(self):
        for path in self.prod_cfg["routes"]:
            html = page_html(self.prod_out, path)
            self.assertNotRegex(html, r"https://[a-z.]*alondra1\.dev", path)
            self.assertNotRegex(html, r"https://[a-z.]*heygenda\.dev", path)
            self.assertNotIn("env-banner", html, path)
        self.assertFalse((self.prod_out / "test-information").exists())

    def test_dev_has_no_test_banner_but_keeps_the_details_page(self):
        self.assertNotIn("env-banner", self.dev, "owner removed the test banner (2026-12-08)")
        self.assertNotIn('id="test-version"', self.dev, "no card grid on the home page")
        self.assertIn("backups are deleted after 35 days", page_html(self.dev_out, "/test-information/"))

    def test_try_the_demo_on_dev_only(self):
        self.assertIn('href="https://app.heygenda.dev/demo"', self.dev)
        self.assertNotIn("app.heygenda.com/demo", self.prod)
        self.assertIn("The demo is not available on this site yet", page_html(self.prod_out, "/demo/"))

    def test_demo_link_is_a_plain_path_on_the_web_origin(self):
        for bad in ("https://evil.example/demo", "//evil.example", "demo?next=https://evil.example", "../x"):
            cfg = copy.deepcopy(self.dev_cfg)
            cfg["demo"] = {**cfg["demo"], "path": bad}
            with self.assertRaises(build.ConfigError):
                build.validate(cfg)

    def test_prod_has_no_available_platforms_yet(self):
        self.assertTrue(all(p["status"] != "available" for p in self.prod_cfg["platforms"]))
        self.assertNotIn('class="hero-note"', self.prod)

    def test_cli_builds_both_variants(self):
        out = Path(tempfile.mkdtemp()) / "dist"
        self.assertEqual(build.main(["--out", str(out)]), 0)
        self.assertTrue((out / "dev" / "index.html").exists() and (out / "prod" / "index.html").exists())


class BrandLayout(unittest.TestCase):
    """AL1-SPEC-0026 BRAND-03/18 (D-029): text-only two-tone wordmark in the header, the approved bird in the hero,
    no reserved banner space, in both variants."""

    # D-027 generated/symbol/heygenda-symbol-256.png (heygenda-strategy 04-design/brand/generated/MANIFEST.json).
    SYMBOL_256_SHA256 = "a71a3a03685bc055202ca2663451be14be925cc378e61a515d2963665dfba49a"
    WORDMARK = '<span class="brand-hey">Hey</span> <span class="brand-genda">Genda</span>'

    @classmethod
    def setUpClass(cls):
        cls.dev_out, cls.dev_cfg, cls.dev, _ = built(environment="dev")
        cls.prod_out, cls.prod_cfg, cls.prod, _ = built(environment="prod", legal=COMPLETE_LEGAL)

    def variants(self):
        return ((self.dev_out, self.dev_cfg), (self.prod_out, self.prod_cfg))

    def test_header_is_a_text_wordmark_without_the_bird_on_every_page(self):
        for out, cfg in self.variants():
            for path in cfg["routes"]:
                html = page_html(out, path)
                header = html[html.index('<header class="site-header"'):html.index("</header>")]
                brand = re.search(r'<a class="brand" href="[^"]+" aria-label="Hey Genda home">(.*?)</a>', header)
                self.assertIsNotNone(brand, path)
                self.assertEqual(brand.group(1), self.WORDMARK, path)
                self.assertNotIn("<img", header, path)
                self.assertNotIn("<svg", header[:header.index('class="primary-nav"')], path)

    def test_header_is_the_first_thing_in_the_page(self):
        # No banner, spacer or wrapper above the header: only the skip link comes before it.
        for out, cfg in self.variants():
            for path in cfg["routes"]:
                html = page_html(out, path)
                body = html[html.index("<body"):]
                before = re.sub(r"<!--.*?-->", "", body[body.index(">") + 1:body.index('<header class="site-header"')], flags=re.S)
                self.assertRegex(before.strip(), r'^<a class="skip-link" href="#main">Skip to content</a>$', path)
                self.assertNotIn("env-banner", html, path)

    def test_footer_brand_is_the_wordmark(self):
        footer = self.dev[self.dev.index('<footer class="site-footer"'):]
        brand = re.search(r'<a class="brand brand--footer"[^>]*>(.*?)</a>', footer)
        self.assertEqual(brand.group(1), self.WORDMARK)

    def test_hero_shows_the_approved_bird_above_the_headline(self):
        for html in (self.dev, self.prod):
            copy_html = html[html.index('<div class="hero-copy">'):html.index("</h1>")]
            self.assertRegex(copy_html, r'<div class="hero-copy">\s*<img class="hero-bird" src="/images/heygenda-logo-256\.png(\?v=[0-9a-f]+)?" alt="" '
                                        r'width="256" height="256"[^>]*>\s*<h1 id="hero-title">')
        digest = hashlib.sha256((build.ROOT / "public" / "images" / "heygenda-logo-256.png").read_bytes()).hexdigest()
        self.assertEqual(digest, self.SYMBOL_256_SHA256, "the hero bird is the unchanged D-027 symbol")

    def test_wordmark_colors_are_the_text_and_link_tokens(self):
        css = (build.ROOT / "src" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".brand-hey { color: var(--text); }", css)
        self.assertIn(".brand-genda { color: var(--link); }", css)
        self.assertNotRegex(css, r"\.brand[^{]*\{[^}]*(box-shadow|text-shadow|border:|background)")

    def test_dev_footer_links_the_test_information_prod_does_not(self):
        self.assertIn('<p class="footer-env"><a href="/test-information/">Test version: about this site</a></p>', self.dev)
        self.assertNotIn("footer-env", self.prod)


class LinkRules(unittest.TestCase):
    def test_env_overrides_links(self):
        cfg = build.load_config(env={"LOGIN_URL": "https://app.example.com/login"})
        self.assertEqual(cfg["links"]["login"], "https://app.example.com/login")

    def test_plain_http_refused(self):
        with self.assertRaises(build.ConfigError):
            build.load_config(env={"LOGIN_URL": "http://app.example.com/login"})

    def test_site_url_must_be_https_origin(self):
        with self.assertRaises(build.ConfigError):
            build.load_config(env={"SITE_URL": "https://heygenda.com/"})


class Consent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out, _, cls.html, cls.page = built(environment="prod", legal=COMPLETE_LEGAL)
        consent = next(s for s in cls.page.scripts if "/consent." in s.get("src", ""))
        cls.consent_tag = consent
        cls.code = (cls.out / consent["src"].lstrip("/")).read_text(encoding="utf-8")

    def test_no_google_script_in_markup(self):
        self.assertNotIn("googletagmanager", self.html)
        self.assertTrue(all(s["src"].startswith("/assets/") for s in self.page.scripts if "src" in s))

    def test_consent_script_runs_first_and_carries_the_id(self):
        self.assertEqual(self.consent_tag["data-gtm-id"], "GTM-PWVSNPPG")
        self.assertNotIn("async", self.consent_tag)
        self.assertEqual(self.page.scripts[0], self.consent_tag)

    def test_consent_mode_v2_defaults_denied(self):
        default = self.code[self.code.index('gtag("consent", "default"'):]
        default = default[:default.index("});")]
        for signal in ("ad_storage", "ad_user_data", "ad_personalization", "analytics_storage"):
            self.assertRegex(default, signal + r': "denied"')

    def test_gtm_loads_only_on_grant(self):
        self.assertEqual(len(re.findall(r"(?<!function )loadGtm\(\)", self.code)), 1)
        grant = self.code[self.code.index("function grant()"):]
        grant = grant[:grant.index("\n  }")]
        self.assertIn("loadGtm();", grant)
        self.assertNotRegex(grant, r"ad_storage|ad_user_data|ad_personalization")

    def test_banner_is_balanced_and_after_main(self):
        banner = self.html[self.html.index('id="consent"'):]
        banner = banner[:banner.index("</section>")]
        buttons = re.findall(r'<button class="([^"]+)" type="button" data-consent="(granted|denied)">', banner)
        self.assertEqual(sorted(b[1] for b in buttons), ["denied", "granted"])
        self.assertEqual(len({b[0] for b in buttons}), 1)
        self.assertGreater(self.html.index('id="consent"'), self.html.index("</footer>"))

    def test_cookie_settings_in_footer(self):
        footer = self.html[self.html.index('<footer'):self.html.index('</footer>')]
        self.assertIn("data-consent-settings", footer)

    def test_csp_allows_gtm_hosts_and_no_inline_script(self):
        csp = (build.ROOT / "nginx" / "snippets" / "env-prod.inc").read_text(encoding="utf-8")
        self.assertIn("script-src 'self' https://*.googletagmanager.com", csp)
        self.assertNotIn("unsafe-inline", csp)
        # JSON-LD blocks are data, not script; no other inline <script> may exist.
        for m in re.finditer(r"<script(?![^>]*\bsrc=)([^>]*)>", self.html):
            self.assertIn('type="application/ld+json"', m.group(1))

    def test_fingerprinted_assets_exist(self):
        for path in [s["src"] for s in self.page.scripts if "src" in s] + [s["href"] for s in self.page.styles]:
            self.assertRegex(path, r"^/assets/[a-z]+\.[0-9a-f]{10}\.(css|js)$")
            self.assertTrue((self.out / path.lstrip("/")).exists())

    def test_404_page(self):
        self.assertIn("Page not found", (self.out / "404.html").read_text(encoding="utf-8"))


class AnalyticsProductionOnly(unittest.TestCase):
    """Google Tag Manager GTM-PWVSNPPG (Google Analytics) is a production-only switch (owner decision 2026-12-06): never
    on dev (alondra1.dev, heygenda.dev) or in a local build, whatever the environment variables say; the CSP allows
    Google's hosts only in the prod variant."""

    GOOGLE = re.compile(r"googletagmanager|google-analytics|GTM-[A-Z0-9]{4,12}|data-gtm-id|data-consent")

    def assert_no_google(self, out: Path):
        for path in out.rglob("*"):
            if path.is_file() and path.suffix in (".html", ".js", ".css", ".xml", ".json", ".txt"):
                self.assertIsNone(self.GOOGLE.search(path.read_text(encoding="utf-8")), path)
        self.assertEqual(list(out.glob("assets/consent.*")), [])

    def test_dev_build_has_no_gtm_snippet(self):
        for env in ({}, {"GTM_ID": "GTM-ABCD1234"}):
            out, cfg, *_ = built(env, environment="dev", legal=COMPLETE_LEGAL)
            self.assertEqual(cfg["gtmId"], "")
            self.assert_no_google(out)

    def test_local_build_has_no_gtm_snippet(self):
        out, cfg, *_ = built({"GTM_ID": "GTM-ABCD1234"}, legal=COMPLETE_LEGAL)
        self.assertEqual(cfg["gtmId"], "")
        self.assert_no_google(out)

    def test_gtm_configured_for_dev_is_refused(self):
        data = copy.deepcopy(json.loads(build.CONFIG.read_text(encoding="utf-8")))
        data["environments"]["dev"]["gtmId"] = "GTM-ABCD1234"
        path = Path(tempfile.mkdtemp()) / "site.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(build.ConfigError):
            build.load_config(path=path, env={}, environment="dev")

    def test_prod_carries_the_container_on_every_page_behind_consent(self):
        out, cfg, *_ = built(environment="prod", legal=COMPLETE_LEGAL)
        self.assertEqual(cfg["gtmId"], "GTM-PWVSNPPG")
        for path in cfg["routes"]:
            html = page_html(out, path)
            self.assertIn('data-gtm-id="GTM-PWVSNPPG"', html, path)
            self.assertNotIn("googletagmanager", html, path)  # only consent.js knows the URL, and loads it after Accept

    def test_csp_allows_google_only_in_prod(self):
        snippets = build.ROOT / "nginx" / "snippets"
        dev = (snippets / "env-dev.inc").read_text(encoding="utf-8")
        prod = (snippets / "env-prod.inc").read_text(encoding="utf-8")
        common = (snippets / "security-headers.inc").read_text(encoding="utf-8")
        self.assertNotIn("add_header Content-Security-Policy", common)
        for csp in (dev, prod):
            self.assertEqual(csp.count("add_header Content-Security-Policy"), 1)
            self.assertNotIn("unsafe-inline", csp)
            self.assertNotIn("unsafe-eval", csp)
        self.assertNotRegex(dev, r"google")
        self.assertIn("script-src 'self' https://*.googletagmanager.com;", prod)
        self.assertIn("connect-src 'self' https://api.heygenda.com https://*.google-analytics.com https://*.analytics.google.com https://*.googletagmanager.com;", prod)
        self.assertIn("connect-src 'self' https://api.heygenda.dev;", dev)  # cookieless visit counts only (D-031)

    def test_events_wait_for_the_consented_container(self):
        main_js = (build.ROOT / "src" / "main.js").read_text(encoding="utf-8")
        consent = (build.ROOT / "src" / "consent.js").read_text(encoding="utf-8")
        # Events only join an existing queue (created by consent.js, prod only); GTM, which reads the queue, is
        # requested from exactly one place, after Accept or a stored Accept.
        self.assertIn("if (!Array.isArray(window.dataLayer)) return;", main_js)
        self.assertNotIn("googletagmanager", main_js)
        self.assertEqual(consent.count("https://www.googletagmanager.com/gtm.js?id="), 1)
        load = consent[consent.index("function loadGtm()"):]
        self.assertIn("if (gtmLoaded || !GTM_ID) return;", load[:load.index("}")])

    def test_privacy_policy_explains_google_after_consent(self):
        out, *_ = built(environment="prod", legal=COMPLETE_LEGAL)
        text = re.sub(r"\s+", " ", page_html(out, "/privacy/"))
        for fact in ("Google Tag Manager", "processor", "_ga", "only with your consent", "article_view", "heygenda.dev"):
            self.assertIn(fact, text)


class AnalyticsEvents(unittest.TestCase):
    """config/analytics-events.json lists every event src/main.js sends, and analytics/gtm-container.json (the GTM
    import, tools/gtm_container.py) has one trigger and one consent-gated GA4 tag per event (D-022, AL1-SPEC-0021 §11,
    AL1-SPEC-0011 §4). No advertising tags, Google signals off."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("gtm_container", build.ROOT / "tools" / "gtm_container.py")
        cls.gtm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gtm)
        cls.spec = json.loads((build.ROOT / "config" / "analytics-events.json").read_text(encoding="utf-8"))
        cls.export = json.loads((build.ROOT / "analytics" / "gtm-container.json").read_text(encoding="utf-8"))["containerVersion"]

    def sent_by_main_js(self) -> set[str]:
        main_js = (build.ROOT / "src" / "main.js").read_text(encoding="utf-8")
        names = set()
        for first_arg in re.findall(r"\btrack\(([^,]+),", main_js):
            names |= {n for n in re.findall(r'"([a-z]+(?:_[a-z]+)+)"', first_arg)}
        return names

    def test_every_sent_event_is_listed_and_no_other(self):
        self.assertEqual(self.sent_by_main_js(), set(self.spec["events"]))

    def test_parameters_are_ids_sent_by_main_js(self):
        main_js = (build.ROOT / "src" / "main.js").read_text(encoding="utf-8")
        for event, info in self.spec["events"].items():
            for param in info["params"]:
                self.assertRegex(param, r"^[a-z]+(_[a-z]+)*$", event)
                self.assertIsNotNone(re.search(rf"\b{param}\s*:|\.{param}\s*=", main_js), f"{event}.{param} is not sent")

    def test_export_is_current(self):
        self.assertEqual((build.ROOT / "analytics" / "gtm-container.json").read_text(encoding="utf-8"), self.gtm.render(self.spec))

    def test_one_trigger_and_tag_per_event(self):
        triggers = {t["triggerId"]: t for t in self.export["trigger"]}
        tagged = {}
        for tag in self.export["tag"]:
            if tag["type"] != "gaawe":
                continue
            name = next(p["value"] for p in tag["parameter"] if p["key"] == "eventName")
            (trigger_id,) = tag["firingTriggerId"]
            arg1 = next(p["value"] for p in triggers[trigger_id]["customEventFilter"][0]["parameter"] if p["key"] == "arg1")
            self.assertEqual(arg1, name)
            tagged[name] = sorted(next(m["value"] for m in row["map"] if m["key"] == "parameter")
                                  for row in next(p for p in tag["parameter"] if p["key"] == "eventSettingsTable")["list"])
        self.assertEqual(tagged, {e: sorted(i["params"]) for e, i in self.spec["events"].items()})

    def test_every_tag_needs_analytics_consent_and_none_advertises(self):
        self.assertEqual(self.export["container"]["publicId"], "GTM-PWVSNPPG")
        for tag in self.export["tag"]:
            self.assertIn(tag["type"], ("googtag", "gaawe"), tag["name"])
            consent = tag["consentSettings"]
            self.assertEqual(consent["consentStatus"], "needed", tag["name"])
            self.assertEqual([c["value"] for c in consent["consentType"]["list"]], ["analytics_storage"], tag["name"])
        google_tag = next(t for t in self.export["tag"] if t["type"] == "googtag")
        settings = {m["map"][0]["value"]: m["map"][1]["value"]
                    for p in google_tag["parameter"] if p["key"] == "configSettingsTable" for m in p["list"]}
        self.assertEqual(settings, {"allow_google_signals": "false", "allow_ad_personalization_signals": "false"})


class ServingConfig(unittest.TestCase):
    """nginx serves the variant named by HEYGENDA_ENVIRONMENT; dev adds X-Robots-Tag in every location."""

    def test_template_selects_the_variant(self):
        template = (build.ROOT / "nginx" / "templates" / "default.conf.template").read_text(encoding="utf-8")
        self.assertIn("root /usr/share/nginx/html/${HEYGENDA_ENVIRONMENT};", template)
        self.assertEqual(template.count("env-${HEYGENDA_ENVIRONMENT}.inc"), template.count("security-headers.inc"))

    def test_dev_headers_noindex(self):
        dev = (build.ROOT / "nginx" / "snippets" / "env-dev.inc").read_text(encoding="utf-8")
        self.assertIn('X-Robots-Tag "noindex, nofollow" always', dev)
        self.assertNotIn("X-Robots-Tag", (build.ROOT / "nginx" / "snippets" / "env-prod.inc").read_text(encoding="utf-8"))

    def test_entrypoint_refuses_unknown_environment(self):
        script = (build.ROOT / "nginx" / "05-heygenda-environment.sh").read_text(encoding="utf-8")
        self.assertIn("dev|prod)", script)
        self.assertIn("exit 1", script)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------------------------------------------
# AL1-SPEC-0014: design tokens (T01, T02, L01, L15, L22)
# ---------------------------------------------------------------------------------------------------------------

import sys  # noqa: E402

sys.path.insert(0, str(build.ROOT / "tools"))
import design_lint  # noqa: E402


class DesignTokens(unittest.TestCase):
    colors = json.loads((build.DESIGN / "tokens" / "colors.json").read_text(encoding="utf-8"))

    def test_restored_palette_is_the_approved_windows_set(self):
        # T01 / D-015: the first landing's Windows tokens (www 8ac3c27, windows Themes/Light.xaml and Dark.xaml).
        c = self.colors["color"]
        expected = {"page": ("#F6F4FA", "#16151F"), "surface": ("#FFFFFF", "#1E1D2A"), "text": ("#2A2940", "#ECEBF5"),
                    "text-muted": ("#5F5E7A", "#A4A3BE"), "border": ("#E2DFEE", "#33324A"), "link": ("#55569E", "#BEBFF2"),
                    "brand": ("#6C6DB0", "#6C6DB0"), "brand-hover": ("#56579A", "#7E7FC2"), "warm": ("#F1C2AA", "#F4CDB9")}
        for name, (light, dark) in expected.items():
            self.assertEqual((c[name]["light"], c[name]["dark"]), (light, dark), name)
            self.assertEqual(c[name]["status"], "approved", name)
        self.assertNotIn("#55518F", json.dumps(self.colors), "the retired logo palette must not come back")

    def test_generated_css_carries_every_token_for_both_themes(self):
        css = build.token_css()
        for name, value in self.colors["color"].items():
            self.assertIn(f"--{name}: {value['light']};", css)
            self.assertIn(f"--{name}: {value['dark']};", css)
        self.assertIn('[data-theme="dark"]', css)
        self.assertIn("prefers-color-scheme: dark", css)

    def test_stylesheet_uses_tokens_only(self):
        self.assertEqual(design_lint.violations(build.STATIC.joinpath("styles.css").read_text(encoding="utf-8")), [])

    def test_unauthorized_color_gradient_or_font_is_rejected(self):
        # T02: a disposable fixture, never the real stylesheet.
        for bad in (".x { color: #55518F; }", ".x { background: linear-gradient(red, blue); }",
                    ".x { color: rgb(1 2 3); }", ".x { font-family: Inter; }", "@import url(x.css);", ".x { color: white; }"):
            self.assertTrue(design_lint.violations(bad), bad)
        self.assertEqual(design_lint.violations(".device { background: #1B1A24; } /* #000 in a comment */"), [])

    def test_contrast_in_both_themes(self):
        self.assertEqual(design_lint.contrast_problems(self.colors), [])
        broken = copy.deepcopy(self.colors)
        broken["color"]["text-muted"]["light"] = "#B0B0B0"
        self.assertTrue(design_lint.contrast_problems(broken))

    def test_pinned_version(self):
        self.assertEqual(design_lint.pinned_problems(), [])
        self.assertEqual(build.design_version(), self.colors["$version"])


# ---------------------------------------------------------------------------------------------------------------
# AL1-SPEC-0014 T35: the local gate refuses missing, stale, failed and mismatched reports
# ---------------------------------------------------------------------------------------------------------------

import quality_gate  # noqa: E402  (tools/ is on sys.path above)


class QualityGate(unittest.TestCase):
    good = {"tree": "a" * 40, "configHash": "c1", "designSystem": "1.0.0", "status": "passed",
            "checks": [{"name": "layout", "required": True, "status": "passed"},
                       {"name": "visual comparison", "required": False, "status": "not_run"}]}

    def test_a_matching_passing_report_is_accepted(self):
        self.assertEqual(quality_gate.problems_with(self.good, "a" * 40, "c1", "1.0.0"), [])

    def test_refusals(self):
        cases = {
            "missing": (None, "a" * 40, "c1", "1.0.0"),
            "stale tree": (self.good, "b" * 40, "c1", "1.0.0"),
            "changed test configuration": (self.good, "a" * 40, "c2", "1.0.0"),
            "changed design system": (self.good, "a" * 40, "c1", "1.1.0"),
            "failed": ({**self.good, "status": "failed"}, "a" * 40, "c1", "1.0.0"),
            "skipped required check": ({**self.good, "checks": [{"name": "a11y", "required": True, "status": "not_run"}]},
                                       "a" * 40, "c1", "1.0.0"),
        }
        for name, args in cases.items():
            self.assertTrue(quality_gate.problems_with(*args), name)

    def test_ui_paths_cover_styles_tokens_and_tests(self):
        for path in ("src/styles.css", "design/tokens/colors.json", "tests/ui/layout.spec.ts", "public/images/x.png",
                     "playwright.config.ts", "config/site.json"):
            self.assertTrue(path.startswith(quality_gate.UI_PATHS), path)


class ImageVersions(unittest.TestCase):
    """Every /images/ URL carries its content hash, so a changed image is never served from a week-old cache."""

    @classmethod
    def setUpClass(cls):
        cls.out, cls.cfg, cls.html, cls.page = built(environment="dev")

    def test_every_image_url_on_the_home_page_is_versioned_by_content(self):
        urls = re.findall(r"/images/[A-Za-z0-9._/-]+\.(?:png|webp|jpe?g|svg|gif|ico)(\?v=[0-9a-f]+)?", self.html)
        self.assertTrue(urls, "the home page has no image URLs")
        for m in re.finditer(r"(/images/[A-Za-z0-9._/-]+\.(?:png|webp|jpe?g|svg|gif|ico))(\?v=([0-9a-f]+))?", self.html):
            self.assertTrue(m.group(2), f"{m.group(1)} has no ?v= version")
            digest = hashlib.sha256((build.PUBLIC / m.group(1).lstrip("/")).read_bytes()).hexdigest()[:10]
            self.assertEqual(m.group(3), digest, m.group(1))

    def test_unknown_files_and_already_versioned_urls_are_left_alone(self):
        self.assertEqual(build.version_images("/images/does-not-exist.png"), "/images/does-not-exist.png")
        self.assertEqual(build.version_images("/images/og-image.png?v=abc"), "/images/og-image.png?v=abc")

class VisitCounts(unittest.TestCase):
    """Cookieless visit counts (D-031): on every page of both variants, to the matching API, storing nothing."""

    def test_every_page_counts_to_its_own_api(self):
        for environment, api in (("dev", "https://api.heygenda.dev/v1/web/visits"), ("prod", "https://api.heygenda.com/v1/web/visits")):
            out, *_ = built(environment=environment)
            for path in ("/", "/pricing/", "/features/"):
                html = page_html(out, path)
                self.assertRegex(html, r'<script src="/assets/visits\.[0-9a-f]+\.js" data-endpoint="' + re.escape(api) + '" defer></script>', f"{environment} {path}")

    def test_the_script_stores_nothing_and_respects_privacy_signals(self):
        js = (build.ROOT / "src" / "visits.js").read_text(encoding="utf-8")
        code = re.sub(r"//[^\n]*", "", js)  # the header comment names what is not used
        for forbidden in ("localStorage", "sessionStorage", "document.cookie", "indexedDB", "fingerprint", "canvas"):
            self.assertNotIn(forbidden, code)
        self.assertIn("navigator.sendBeacon", code)
        self.assertIn("globalPrivacyControl", code)
        self.assertIn("doNotTrack", code)
        self.assertIn('type: "text/plain"', code)  # no CORS preflight
        self.assertIn('location.hostname !== site', code)  # local previews and copies send nothing

    def test_a_wrong_endpoint_is_refused(self):
        cfg = build.load_config(environment="prod")
        cfg["visitsUrl"] = "https://api.heygenda.dev/v1/web/visits"
        with self.assertRaises(build.ConfigError):
            build.validate(cfg)
        cfg["visitsUrl"] = "https://tracker.example/collect"
        with self.assertRaises(build.ConfigError):
            build.validate(cfg)

    def test_privacy_and_cookie_policies_describe_it(self):
        out, *_ = built(environment="dev")
        privacy, cookies = page_html(out, "/privacy/"), page_html(out, "/cookies/")
        self.assertIn("Visitor counts without cookies", privacy)
        self.assertIn("deleted the next day", privacy)
        self.assertIn("13 months", privacy)
        self.assertIn("Visitor counts: no cookie, nothing stored", cookies)
