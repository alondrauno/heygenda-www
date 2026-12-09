"""To-do discovery pages (AL1-SPEC-0018 §12): content records, routes, SEO, honesty rules and analytics hooks."""
from __future__ import annotations

import copy
import datetime
import json
import re
import tempfile
import unittest
from pathlib import Path

import build
import resources
import sitegen
from tests.test_site import COMPLETE_LEGAL, built, page_html, parse

ROUTES = ("/microsoft-to-do-alternatives/", "/best-todo-apps/", "/new-todo-apps/", "/open-source-todo-apps/")
RECORDS = resources.load_tools()


def text_of(html: str) -> str:
    body = html[html.index("<main"):html.index("</main>")]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).replace("&amp;", "&").replace("&#x27;", "'")


def write_tools(data: dict) -> Path:
    path = Path(tempfile.mkdtemp()) / "tools.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class Records(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(resources.TOOLS_FILE.read_text(encoding="utf-8"))

    def test_committed_records_are_valid_and_unique(self):
        ids = [t["id"] for t in self.raw["tools"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(RECORDS["tools"]), len(ids))

    def test_retirement_fact_matches_the_reviewed_source(self):
        fact = RECORDS["facts"]["msTodoRetirement"]
        self.assertEqual(fact["date"], "2027-06-30")
        self.assertEqual(fact["source"], "https://support.microsoft.com/en-us/planner/to-do-to-planner")
        self.assertEqual(fact["status"], "verified")
        joined = " ".join([fact["statement"]] + fact["details"])
        self.assertIn("not available for personal Microsoft accounts", joined)
        self.assertIn("does not itself schedule existing task data for deletion", joined)

    def test_retirement_tense_boundary(self):
        fact = RECORDS["facts"]["msTodoRetirement"]
        self.assertEqual(resources.retirement_phrase(fact, datetime.date(2027, 6, 29)),
                         "are scheduled to retire on June 30, 2027")
        self.assertEqual(resources.retirement_phrase(fact, datetime.date(2027, 6, 30)), "retired on June 30, 2027")

    def test_open_source_entries_carry_license_and_repository(self):
        for t in RECORDS["tools"].values():
            if t["category"] == "open-source":
                self.assertTrue(t["repository"].startswith("https://"), t["id"])
                self.assertRegex(t["license"], r"^(AGPL-3\.0|GPL-3\.0|MIT)$", t["id"])

    def test_hey_genda_is_disclosed_and_not_open_source(self):
        own = [t for t in RECORDS["tools"].values() if t.get("publisher")]
        self.assertEqual([t["id"] for t in own], ["heygenda"])
        self.assertIn("publisher of this site", own[0]["disclosure"])
        self.assertIn("Not open source", own[0]["license"])
        self.assertIn("Import from Microsoft To Do: not available", own[0]["importExport"])

    def test_validation_refuses_dishonest_records(self):
        cases = []
        bad = copy.deepcopy(self.raw); bad["tools"][1]["license"] = "Source-available"; bad["tools"][1]["repository"] = "https://example.com/x"
        cases.append(bad)
        bad = copy.deepcopy(self.raw); del bad["tools"][2]["sources"]
        cases.append(bad)
        bad = copy.deepcopy(self.raw); bad["tools"][2]["publisher"] = True
        cases.append(bad)
        bad = copy.deepcopy(self.raw); bad["tools"][0]["license"] = "Open source"
        cases.append(bad)
        bad = copy.deepcopy(self.raw); bad["tools"][3]["paid"] = [{"plan": "x", "price": "cheap", "currency": "USD", "period": "m", "region": "US"}]
        cases.append(bad)
        bad = copy.deepcopy(self.raw); bad["tools"].append(copy.deepcopy(bad["tools"][1]))
        cases.append(bad)
        bad = copy.deepcopy(self.raw)
        bad["tools"] = [t for t in bad["tools"] if t["id"] != "soonlane"] + [{**next(t for t in bad["tools"] if t["id"] == "soonlane"), "release": {}}]
        cases.append(bad)
        bad = copy.deepcopy(self.raw); bad["facts"]["msTodoRetirement"]["date"] = "July 2027"
        cases.append(bad)
        for i, data in enumerate(cases):
            with self.assertRaises(sitegen.ContentError, msg=f"case {i}"):
                resources.load_tools(write_tools(data))

    def test_unknown_is_shown_honestly(self):
        apple = RECORDS["tools"]["apple-reminders"]
        self.assertIn("not verified: Linux, Android, Watch", resources.platforms_text(apple))
        self.assertEqual(resources.OFFLINE_TEXT[RECORDS["tools"]["todoist"]["offline"]], "Not verified")

    def test_freshness_warning_flags_old_records(self):
        self.assertEqual(resources.stale(RECORDS, datetime.date(2026, 12, 5)), [])
        flagged = resources.stale(RECORDS, datetime.date(2027, 2, 1))
        self.assertIn("fact msTodoRetirement last verified 2026-12-05", flagged)


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev_out, cls.dev_cfg, _, _ = built(environment="dev")
        cls.prod_out, cls.prod_cfg, cls.prod_home, _ = built(environment="prod", legal=COMPLETE_LEGAL)

    def test_four_unique_routes_with_unique_metadata(self):
        titles, descriptions = set(), set()
        for path in ROUTES:
            self.assertIn(path, self.prod_cfg["routes"])
            page = parse(page_html(self.prod_out, path))
            self.assertEqual(page.h1, 1, path)
            titles.add(page.title)
            descriptions.add(page.meta["description"])
            html = page_html(self.prod_out, path)
            self.assertIn(f'<link rel="canonical" href="https://heygenda.com{path}">', html)
            self.assertIn(f'<meta property="og:url" content="https://heygenda.com{path}">', html)
            self.assertIn('property="og:image"', html)
            self.assertNotIn("noindex", html, path)
            self.assertNotRegex(html, r"20\d\d/", path)
            self.assertLessEqual(len(page.title), 70, path)
        self.assertEqual(len(titles), 4)
        self.assertEqual(len(descriptions), 4)

    def test_exact_titles_and_h1(self):
        expected = {
            "/microsoft-to-do-alternatives/": ("Microsoft To Do Is Retiring: Alternatives for Personal Users",
                                               "Microsoft To Do is retiring. What should personal users use instead?"),
            "/best-todo-apps/": ("5 Best Personal To-Do List Apps Compared | Hey Genda",
                                 "Five established to-do apps for personal productivity"),
            "/new-todo-apps/": ("New &amp; Emerging Personal To-Do Apps to Discover | Hey Genda",
                                "Discover the next generation of personal to-do apps"),
            "/open-source-todo-apps/": ("Best Open-Source To-Do List Apps for Personal Use | Hey Genda",
                                        "Open-source to-do apps: local, self-hosted and cloud options"),
        }
        for path, (title, h1) in expected.items():
            html = page_html(self.prod_out, path)
            self.assertIn(f"<title>{title}</title>", html)
            self.assertIn(f"<h1>{h1}</h1>", html)

    def test_meaningful_html_without_javascript(self):
        for path in ROUTES:
            text = text_of(page_html(self.prod_out, path))
            self.assertGreater(len(text.split()), 900, path)
            self.assertIn("Sources", text)

    def test_prod_sitemap_and_dev_noindex(self):
        sitemap = (self.prod_out / "sitemap.xml").read_text(encoding="utf-8")
        for path in ROUTES:
            self.assertIn(f"<loc>https://heygenda.com{path}</loc>", sitemap)
            self.assertIn('content="noindex, nofollow"', page_html(self.dev_out, path))

    def test_structured_data_matches_visible_content(self):
        for path in ROUTES:
            html = page_html(self.prod_out, path)
            blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html)]
            types = [b["@type"] for b in blocks]
            self.assertEqual(sorted(types), ["Article", "BreadcrumbList", "ItemList"], path)
            items = next(b for b in blocks if b["@type"] == "ItemList")["itemListElement"]
            for item in items:
                anchor = item["url"].split("#")[1]
                self.assertIn(f'id="{anchor}"', html, path)
            self.assertNotRegex(html, r'"@type": ?"(Review|AggregateRating|FAQPage)"')

    def test_cross_links_footer_and_home(self):
        for path in ROUTES:
            html = page_html(self.dev_out, path)
            others = [r for r in ROUTES if r != path]
            for other in others:
                self.assertIn(f'href="{other}"', html[html.index("<main"):html.index("</main>")], f"{path} -> {other}")
            footer = html[html.index('<footer class="site-footer">'):]
            for r in ROUTES:
                self.assertIn(f'href="{r}"', footer)
        self.assertIn('href="/microsoft-to-do-alternatives/"', self.prod_home)
        articles = page_html(self.dev_out, "/articles/")
        for r in ROUTES:
            self.assertIn(f'href="{r}"', articles)

    def test_retirement_page_facts(self):
        text = text_of(page_html(self.prod_out, "/microsoft-to-do-alternatives/"))
        self.assertIn("are scheduled to retire on June 30, 2027", text)
        self.assertIn("not available for personal Microsoft accounts", text)
        self.assertIn("not affiliated with or endorsed by Microsoft", text)
        self.assertIn("Hey Genda has no Microsoft To Do import", text)
        self.assertNotRegex(text, r"(?i)retire[sd]? (on|in) July|automatically delet|will be deleted")
        for name in ("Todoist", "TickTick", "Any.do", "Google Tasks", "Apple Reminders", "Super Productivity", "Vikunja"):
            self.assertIn(name, text)

    def test_best_page_is_unranked_and_keeps_hey_genda_separate(self):
        html = page_html(self.prod_out, "/best-todo-apps/")
        table = html[html.index('<section class="table-wrap comparison"'):]
        table = table[:table.index("</table>")]
        self.assertEqual(len(re.findall(r'<th scope="row">', table)), 5)
        self.assertNotIn("Hey Genda", table)
        self.assertIn("Our own product.", html)
        self.assertNotRegex(text_of(html), r"(?i)\b(#1|number one|rated \d|\d(\.\d)? stars?|million users)\b")

    def test_open_source_page_licenses_and_hey_genda_not_open_source(self):
        html = page_html(self.prod_out, "/open-source-todo-apps/")
        for t in RECORDS["tools"].values():
            if t["category"] == "open-source":
                self.assertIn(f'href="{t["repository"]}"', html, t["id"])
        self.assertIn("Hey Genda, our own app, is not open source", text_of(html))

    def test_new_page_shows_evidence_and_exclusions(self):
        text = text_of(page_html(self.prod_out, "/new-todo-apps/"))
        self.assertIn("first release, on 11 November 2026", text)
        self.assertIn("Superlist:", text)
        self.assertIn("Lunatask:", text)

    def test_ownership_disclosed_wherever_hey_genda_is_compared(self):
        for path in ROUTES:
            self.assertIn("made by the publisher of this site", text_of(page_html(self.prod_out, path)), path)

    def test_no_microsoft_sign_in_and_ctas_carry_page_ids(self):
        for path in ROUTES:
            html = page_html(self.dev_out, path)
            self.assertNotRegex(html, r"login\.microsoftonline|login\.live\.com")
            pid = path.strip("/")
            self.assertIn(f'data-resource="{pid}"', html)
            self.assertRegex(html, r'data-outbound-tool="[a-z0-9-]+"')
            self.assertNotRegex(html, r'href="/[^"]*\?(utm_|ref=)')

    def test_comparison_is_an_accessible_scroll_region(self):
        html = page_html(self.prod_out, "/microsoft-to-do-alternatives/")
        self.assertRegex(html, r'<section class="table-wrap comparison" aria-labelledby="cmp-[a-z-]+" tabindex="0">'
                               r'<table><caption id="cmp-')
        self.assertIn('<th scope="col">App</th>', html)

    def test_page_validation(self):
        folder = Path(tempfile.mkdtemp())
        src = (resources.PAGES_DIR / "best-todo-apps.md").read_text(encoding="utf-8")
        (folder / "a.md").write_text(src.replace("slug: best-todo-apps", "slug: best-todo-apps-2026"), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            resources.load_pages(RECORDS, datetime.date(2026, 12, 5), folder)
        (folder / "a.md").write_text(src.replace("toolIds: [todoist", "toolIds: [nonexistent"), encoding="utf-8")
        with self.assertRaises(sitegen.ContentError):
            resources.load_pages(RECORDS, datetime.date(2026, 12, 5), folder)
        (folder / "a.md").write_text(re.sub(r"related: .*\n", "", src.replace("@comparison", "@bogus")), encoding="utf-8")
        pages = resources.load_pages(RECORDS, datetime.date(2026, 12, 5), folder)
        with self.assertRaises(sitegen.ContentError):
            resources.render_body({**pages[0], "related": []}, RECORDS, pages, "", lambda p: "")


class Analytics(unittest.TestCase):
    def test_events_carry_ids_only(self):
        js = (build.ROOT / "src" / "main.js").read_text(encoding="utf-8")
        block = js[js.index('track("comparison_outbound_click"'):js.index('track("comparison_outbound_click"') + 260]
        self.assertIn("tool_id", block)
        self.assertNotIn("href", block)
        self.assertIn('track("resource_cta_clicked"', js)


if __name__ == "__main__":
    unittest.main()
