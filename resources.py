"""To-do discovery pages (AL1-SPEC-0018): validated tool records and the components that render them.

Standard library only; used by build.py. The canonical facts live in config/tools.json (one record per tool, reused by
every page); the editorial text lives in content/resources/*.md. A page body is the safe Markdown subset of sitegen
plus component lines that stand alone in a paragraph:

    @retirement-facts      Microsoft's announcement, as recorded in facts.msTodoRetirement, with its source
    @comparison            table of the page's tools (columns from the page's front matter)
    @profiles              one profile per tool of the page, with strengths, limitations and sources
    @heygenda              the publisher's own product, clearly labelled
    @excluded              candidates considered for this page and why they are not listed
    @cta <placement>       calls to action (demo, downloads, pricing)
    @related               links to the other discovery pages
    @sources               every source behind the page, with the date it was read

and inline tokens: {{retire}} (tense follows the build date), {{retirementDate}}, {{verified}}.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
from pathlib import Path

import sitegen
from sitegen import ContentError

ROOT = Path(__file__).resolve().parent
TOOLS_FILE = ROOT / "config" / "tools.json"
PAGES_DIR = sitegen.CONTENT / "resources"

CATEGORIES = ("publisher", "established", "emerging", "open-source")
STATUSES = ("available", "beta", "unknown", "planned", "unavailable")
FACT_STATUSES = ("verified", "unknown", "planned", "unavailable")
PLATFORMS = (("windows", "Windows"), ("macos", "macOS"), ("linux", "Linux"), ("ios", "iPhone"), ("android", "Android"),
             ("web", "Web"), ("terminal", "Terminal"), ("selfhost", "Your own server"), ("watch", "Watch"))
# Platform values: what is shown next to the platform name (None: not listed as supported).
PLATFORM_VALUES = {"yes": "", "beta": "test version", "testing": "in testing", "alpha": "alpha", "browser": "in a browser",
                   "wsl": "through WSL", "caldav": "through CalDAV apps", "selfhost": "self-hosted",
                   "planned": None, "no": None, "unknown": None}
YES_NO = ("yes", "no", "limited", "unknown")
COLUMNS = {
    "platforms": "Platforms", "account": "Account", "free": "Free option", "paid": "Paid personal plan",
    "offline": "Offline", "license": "License", "release": "Release", "sync": "Sync",
}
REQUIRED = ("id", "name", "url", "category", "status", "platforms", "account", "offline", "sync", "collaboration",
            "recurring", "reminders", "importExport", "freeTier", "paid", "strengths", "limitations", "verification",
            "sources", "lastVerified")
PAGE_KEYS = ("id", "slug", "navTitle", "titleTag", "h1", "description", "eyebrow", "publishedAt", "updatedAt", "toolIds",
             "columns", "lede")
OUTBOUND = re.compile(r"^https://[a-z0-9.-]+\.[a-z]{2,}(/[^\s\"<>]*)?$")
LOCAL = re.compile(r"^/[a-z0-9/._-]*$")


def esc(value: str) -> str:
    return html.escape(str(value), quote=True)


def _date(value, where: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ContentError(f"{where}: must be a date YYYY-MM-DD") from None


def _url(value: str, where: str, local_ok: bool = True) -> None:
    if not (OUTBOUND.match(value) or (local_ok and LOCAL.match(value))):
        raise ContentError(f"{where}: not an https or site URL: {value!r}")


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def load_tools(path: Path | None = None) -> dict:
    """Validated records. Raises ContentError on anything a page could misstate."""
    data = json.loads((path or TOOLS_FILE).read_text(encoding="utf-8"))
    if data.get("schemaVersion") != 1:
        raise ContentError("tools.json: schemaVersion must be 1")
    facts = data.get("facts", {})
    for key, fact in facts.items():
        for field in ("id", "date", "statement", "source", "sourceTitle", "lastVerified", "status"):
            if not fact.get(field):
                raise ContentError(f"tools.json facts.{key}: {field} is required")
        if fact["id"] != key or fact["status"] not in FACT_STATUSES:
            raise ContentError(f"tools.json facts.{key}: id must match and status be one of {FACT_STATUSES}")
        _date(fact["date"], f"facts.{key}.date")
        _date(fact["lastVerified"], f"facts.{key}.lastVerified")
        _url(fact["source"], f"facts.{key}.source", local_ok=False)
    tools, ids, publishers = {}, set(), 0
    for i, t in enumerate(data.get("tools", [])):
        where = f"tools.json tool {t.get('id', i)}"
        missing = [k for k in REQUIRED if k not in t or t[k] in ("", None)]
        if missing:
            raise ContentError(f"{where}: missing {', '.join(missing)}")
        if not re.fullmatch(r"[a-z0-9-]+", t["id"]) or t["id"] in ids:
            raise ContentError(f"{where}: id must be a unique lowercase slug")
        ids.add(t["id"])
        if t["category"] not in CATEGORIES:
            raise ContentError(f"{where}: category must be one of {CATEGORIES}")
        if t["status"] not in STATUSES:
            raise ContentError(f"{where}: status must be one of {STATUSES}")
        if t["offline"] not in YES_NO or t["recurring"] not in YES_NO or t["reminders"] not in YES_NO:
            raise ContentError(f"{where}: offline, recurring and reminders must be one of {YES_NO}")
        for pid, value in t["platforms"].items():
            if pid not in dict(PLATFORMS) or value not in PLATFORM_VALUES:
                raise ContentError(f"{where}: unknown platform {pid!r} or value {value!r}")
        if not any(PLATFORM_VALUES[v] is not None for v in t["platforms"].values()):
            raise ContentError(f"{where}: at least one supported platform is required")
        _url(t["url"], f"{where}.url")
        if not t["sources"]:
            raise ContentError(f"{where}: sources are required")
        for s in t["sources"]:
            _url(s, f"{where}.sources")
        _date(t["lastVerified"], f"{where}.lastVerified")
        for p in t["paid"]:
            for field in ("plan", "price", "currency", "period", "region"):
                if not p.get(field):
                    raise ContentError(f"{where}: paid plan needs {field}")
            if not re.fullmatch(r"\d+(\.\d{2})?", p["price"]) or p["currency"] not in ("USD", "EUR"):
                raise ContentError(f"{where}: price must be a number and currency USD or EUR")
        if len(t["strengths"]) < 2 or len(t["limitations"]) < 2:
            raise ContentError(f"{where}: at least two strengths and two limitations (consistent depth)")
        if t["category"] == "publisher":
            publishers += 1
            if not t.get("publisher") or not t.get("disclosure"):
                raise ContentError(f"{where}: the publisher's own product needs publisher: true and a disclosure")
            if "open source" in t.get("license", "").lower() and "not open source" not in t["license"].lower():
                raise ContentError(f"{where}: Hey Genda is not described as open source")
        elif t.get("publisher"):
            raise ContentError(f"{where}: only the publisher's own product may set publisher")
        if t["category"] == "open-source" or t.get("repository"):
            if not t.get("repository") or not t.get("license"):
                raise ContentError(f"{where}: open-source entries need repository and license")
            _url(t["repository"], f"{where}.repository", local_ok=False)
            if not re.fullmatch(r"(AGPL|GPL|LGPL)-[23]\.0|MIT|Apache-2\.0|BSD-[23]-Clause|MPL-2\.0", t["license"]):
                raise ContentError(f"{where}: license must be an OSI-approved SPDX id, got {t['license']!r}")
        if t["category"] == "emerging":
            rel = t.get("release") or {}
            if not rel.get("text") or not rel.get("url"):
                raise ContentError(f"{where}: emerging entries need release evidence (text and url)")
            if rel.get("date"):
                _date(rel["date"], f"{where}.release.date")
            _url(rel["url"], f"{where}.release.url")
        sitegen.check_topics(where, " ".join(_strings(t)))
        tools[t["id"]] = t
    if publishers != 1:
        raise ContentError("tools.json: exactly one record is the publisher's own product")
    for e in data.get("excluded", []):
        if not e.get("name") or not e.get("reason") or not e.get("page"):
            raise ContentError("tools.json excluded: name, page and reason are required")
    return {"facts": facts, "tools": tools, "excluded": data.get("excluded", []),
            "cadence": data.get("reviewCadenceDays", {})}


def stale(records: dict, today: _dt.date) -> list[str]:
    """Records past their review cadence (a CI warning, never an automatic update)."""
    out = []
    for key, fact in records["facts"].items():
        if (today - _date(fact["lastVerified"], key)).days > records["cadence"].get("facts", 7):
            out.append(f"fact {key} last verified {fact['lastVerified']}")
    for tid, t in records["tools"].items():
        if (today - _date(t["lastVerified"], tid)).days > records["cadence"].get("tools", 31):
            out.append(f"tool {tid} last verified {t['lastVerified']}")
    return out


def human_date(d: _dt.date) -> str:
    return f"{d.day} {d.strftime('%B %Y')}"


def us_date(d: _dt.date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def retirement_phrase(fact: dict, today: _dt.date) -> str:
    """Tense follows the build date: before the date the apps 'are scheduled to retire', from it on they 'retired'."""
    date = _dt.date.fromisoformat(fact["date"])
    return f"are scheduled to retire on {us_date(date)}" if today < date else f"retired on {us_date(date)}"


def load_pages(records: dict, today: _dt.date, folder: Path | None = None) -> list[dict]:
    folder = folder or PAGES_DIR
    fact = records["facts"]["msTodoRetirement"]
    tokens = {"{{retire}}": retirement_phrase(fact, today),
              "{{retirementDate}}": us_date(_dt.date.fromisoformat(fact["date"])),
              "{{verified}}": human_date(_dt.date.fromisoformat(fact["lastVerified"]))}
    pages, ids, slugs = [], set(), set()
    for path in sorted(folder.glob("*.md")):
        meta, body = sitegen.split_front_matter(path.read_text(encoding="utf-8"), path.name)
        name = path.name
        for key in PAGE_KEYS:
            if not meta.get(key):
                raise ContentError(f"{name}: {key} is required")
        if not re.fullmatch(r"[a-z0-9-]+", meta["slug"]) or meta["slug"] in slugs or meta["id"] in ids:
            raise ContentError(f"{name}: id and slug must be unique lowercase slugs")
        if re.search(r"\b20\d\d\b", meta["slug"]):
            raise ContentError(f"{name}: stable URLs carry no year")
        for tid in meta["toolIds"]:
            if tid not in records["tools"]:
                raise ContentError(f"{name}: unknown tool {tid!r}")
        for col in meta["columns"]:
            if col not in COLUMNS:
                raise ContentError(f"{name}: unknown column {col!r}")
        published, updated = _date(meta["publishedAt"], f"{name} publishedAt"), _date(meta["updatedAt"], f"{name} updatedAt")
        if updated < published:
            raise ContentError(f"{name}: updatedAt is before publishedAt")
        for token, value in tokens.items():
            body = body.replace(token, value)
            meta = {k: (v.replace(token, value) if isinstance(v, str) else v) for k, v in meta.items()}
        if len(meta["description"]) > 170 or len(meta["titleTag"]) > 70:
            raise ContentError(f"{name}: description over 170 or title over 70 characters")
        if "{{" in body:
            raise ContentError(f"{name}: unknown token {re.search(r'{{[^}]*}}', body)[0]}")
        sitegen.check_topics(name, body + meta["titleTag"] + meta["description"])
        html_body, headings = sitegen.markdown(body)
        words = len(sitegen.plain(body).split())
        if words < 600:
            raise ContentError(f"{name}: a discovery page needs full content (at least 600 words of text, has {words})")
        ids.add(meta["id"])
        slugs.add(meta["slug"])
        pages.append({**meta, "published": published, "updated": updated, "html": html_body, "headings": headings,
                      "related": meta.get("related", [])})
    for p in pages:
        for rid in p["related"]:
            if rid not in ids:
                raise ContentError(f"{p['slug']}: unknown related page {rid!r}")
    return pages


# ---------------------------------------------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------------------------------------------

def _ext(url: str, label: str, tool: str, section: str, page: str) -> str:
    """An outbound link to a tool, labelled as such and counted as a comparison click (no tracking parameters)."""
    if url.startswith("/"):
        return f'<a href="{esc(url)}">{label}</a>'
    return (f'<a href="{esc(url)}" rel="noopener" data-outbound-tool="{esc(tool)}" data-section="{esc(section)}" '
            f'data-resource="{esc(page)}">{label}<span class="visually-hidden"> (external site)</span></a>')


def platforms_text(t: dict) -> str:
    parts = []
    for pid, label in PLATFORMS:
        value = t["platforms"].get(pid)
        if value is None or PLATFORM_VALUES[value] is None:
            continue
        note = PLATFORM_VALUES[value]
        parts.append(f"{label} ({note})" if note else label)
    unknown = [label for pid, label in PLATFORMS if t["platforms"].get(pid) == "unknown"]
    text = ", ".join(parts)
    if any(t["platforms"].get(pid) == "planned" for pid, _ in PLATFORMS):
        text += "; planned: " + ", ".join(label for pid, label in PLATFORMS if t["platforms"].get(pid) == "planned")
    if unknown:
        text += "; not verified: " + ", ".join(unknown)
    return text


def price_text(p: dict) -> str:
    symbol = {"USD": "$", "EUR": "€"}[p["currency"]]
    return f"{p['plan']}: {symbol}{p['price']} per {p['period']} ({p['region']})"


def paid_text(t: dict) -> str:
    if t["paid"]:
        return "; ".join(price_text(p) for p in t["paid"])
    return t.get("pricingNote") or "No paid personal plan listed on the pages reviewed."


OFFLINE_TEXT = {"yes": "Yes", "no": "No", "limited": "Limited", "unknown": "Not verified"}


def release_text(t: dict) -> str:
    rel = t.get("release")
    return rel["text"] if rel else ""


def cell(t: dict, col: str) -> str:
    return {
        "platforms": lambda: esc(platforms_text(t)),
        "account": lambda: esc(t["account"]),
        "free": lambda: esc(t["freeTier"]),
        "paid": lambda: esc(paid_text(t)),
        "offline": lambda: OFFLINE_TEXT[t["offline"]],
        "license": lambda: esc(t.get("license", "Not stated")),
        "release": lambda: esc(release_text(t) or "Not stated"),
        "sync": lambda: esc(t["sync"]),
    }[col]()


def comparison(page: dict, records: dict) -> str:
    tools = [records["tools"][tid] for tid in page["toolIds"]]
    cid = f"cmp-{page['id']}"
    head = '<th scope="col">App</th>' + "".join(f'<th scope="col">{COLUMNS[c]}</th>' for c in page["columns"])
    rows = []
    for t in tools:
        own = ' <span class="tool-own">our app</span>' if t.get("publisher") else ""
        rows.append(f'<tr><th scope="row"><a href="#tool-{esc(t["id"])}">{esc(t["name"])}</a>{own}</th>'
                    + "".join(f"<td>{cell(t, c)}</td>" for c in page["columns"]) + "</tr>")
    return (f'<section class="table-wrap comparison" aria-labelledby="{cid}" tabindex="0">'
            f'<table><caption id="{cid}">{esc(page["comparisonCaption"] if page.get("comparisonCaption") else "Comparison at a glance")}'
            f' (from official pages, checked {human_date(max(_dt.date.fromisoformat(t["lastVerified"]) for t in tools))})</caption>'
            f'<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></section>'
            '<p class="fine-print">Scroll the table sideways on small screens. Unknown means the official pages we read do not '
            'say; it does not mean the feature is missing.</p>')


def profile(t: dict, page: dict, heading: str = "h3") -> str:
    tid = esc(t["id"])
    facts = [("Platforms", esc(platforms_text(t))), ("Account", esc(t["account"])),
             ("Free option", esc(t["freeTier"])), ("Paid personal plan", esc(paid_text(t))),
             ("Offline", OFFLINE_TEXT[t["offline"]]), ("Sync", esc(t["sync"])),
             ("Sharing", esc(t["collaboration"])),
             ("Repeats and reminders", f'Repeating tasks: {OFFLINE_TEXT[t["recurring"]].lower()}; reminders: {OFFLINE_TEXT[t["reminders"]].lower()}'),
             ("Import and export", esc(t["importExport"]))]
    if t.get("release"):
        facts.insert(0, ("Release", esc(t["release"]["text"])))
    if t.get("license") and not t.get("publisher"):
        lic = esc(t["license"])
        if t.get("latestRelease"):
            lic += f" · latest release {esc(t['latestRelease'])}"
        facts.append(("License", lic))
    if t.get("setup"):
        facts.append(("Setup", esc(t["setup"])))
    dl = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)
    links = [_ext(t["url"], "Official site" if not t.get("publisher") else "Hey Genda home", t["id"], "profile", page["id"])]
    if t.get("repository"):
        links.append(_ext(t["repository"], "Source code", t["id"], "profile", page["id"]))
    if t.get("release", {}).get("url") and t["release"]["url"] not in (t["url"], t.get("repository")):
        links.append(_ext(t["release"]["url"], "Release history", t["id"], "profile", page["id"]))
    badge = (f'<p class="tool-disclosure"><strong>Our own product.</strong> {esc(t["disclosure"])}</p>'
             if t.get("publisher") else "")
    sub = "h4" if heading == "h3" else "h3"
    pros = "".join(f"<li>{esc(s)}</li>" for s in t["strengths"])
    cons = "".join(f"<li>{esc(s)}</li>" for s in t["limitations"])
    checked = human_date(_dt.date.fromisoformat(t["lastVerified"]))
    return f"""<article class="tool-profile card{' tool-profile--own' if t.get('publisher') else ''}" id="tool-{tid}" aria-labelledby="tool-{tid}-name" data-tool="{tid}">
  <{heading} class="tool-name" id="tool-{tid}-name">{esc(t["name"])}</{heading}>
  {badge}
  <dl class="tool-facts">{dl}</dl>
  <div class="tool-columns">
    <div><{sub} class="tool-sub">Strengths</{sub}><ul>{pros}</ul></div>
    <div><{sub} class="tool-sub">Limitations</{sub}><ul>{cons}</ul></div>
  </div>
  <p class="tool-links">{" · ".join(links)}</p>
  <p class="fine-print">Checked {checked}. {esc(t["verification"])}</p>
</article>"""


def profiles(page: dict, records: dict) -> str:
    return "".join(profile(records["tools"][tid], page) for tid in page["toolIds"]
                   if not records["tools"][tid].get("publisher"))


def retirement_facts(records: dict) -> str:
    f = records["facts"]["msTodoRetirement"]
    items = "".join(f"<li>{esc(d)}</li>" for d in [f["statement"]] + f.get("details", []))
    return (f'<div class="fact-box card"><ul>{items}</ul><p class="fine-print">Source: '
            f'<a href="{esc(f["source"])}" rel="noopener">{esc(f["sourceTitle"])}<span class="visually-hidden"> (external site)</span></a>, '
            f'last checked <time datetime="{esc(f["lastVerified"])}">{human_date(_dt.date.fromisoformat(f["lastVerified"]))}</time>. '
            'Hey Genda is not affiliated with or endorsed by Microsoft.</p></div>')


def excluded(page: dict, records: dict) -> str:
    items = [e for e in records["excluded"] if e["page"] == page["id"]]
    if not items:
        return ""
    lis = "".join(f"<li><strong>{esc(e['name'])}:</strong> {esc(e['reason'])}</li>" for e in items)
    return f'<ul class="excluded-list">{lis}</ul>'


def sources(page: dict, records: dict) -> str:
    seen, lis = set(), []
    if page["id"] == "microsoft-to-do-alternatives":
        f = records["facts"]["msTodoRetirement"]
        seen.add(f["source"])
        lis.append(f'<li><a href="{esc(f["source"])}" rel="noopener">{esc(f["sourceTitle"])}</a> · checked {human_date(_dt.date.fromisoformat(f["lastVerified"]))}</li>')
    for tid in page["toolIds"]:
        t = records["tools"][tid]
        for s in t["sources"]:
            if s in seen:
                continue
            seen.add(s)
            label = s if s.startswith("https://") else "heygenda.com" + s
            rel = ' rel="noopener"' if s.startswith("https://") else ""
            lis.append(f'<li>{esc(t["name"])}: <a href="{esc(s)}"{rel}>{esc(label)}</a> · checked '
                       f'{human_date(_dt.date.fromisoformat(t["lastVerified"]))}</li>')
    return f'<ul class="source-list">{"".join(lis)}</ul>'


def related(page: dict, pages: list[dict]) -> str:
    by_id = {p["id"]: p for p in pages}
    lis = "".join(f'<li><a href="/{esc(by_id[r]["slug"])}/">{esc(by_id[r]["navTitle"])}</a>: {esc(by_id[r]["description"])}</li>'
                  for r in page["related"])
    return f'<ul class="related-guides">{lis}</ul>'


def render_body(page: dict, records: dict, pages: list[dict], heygenda_html: str, cta_html) -> str:
    """Replace the component paragraphs; anything unknown fails the build."""
    def component(m: re.Match) -> str:
        name, arg = m[1], (m[2] or "").strip()
        if name == "comparison":
            return comparison(page, records)
        if name == "profiles":
            return profiles(page, records)
        if name == "heygenda":
            return heygenda_html
        if name == "retirement-facts":
            return retirement_facts(records)
        if name == "excluded":
            return excluded(page, records)
        if name == "sources":
            return sources(page, records)
        if name == "related":
            return related(page, pages)
        if name == "cta":
            return cta_html(arg or "inline")
        raise ContentError(f"{page['slug']}: unknown component @{name}")
    out = re.sub(r"<p>@([a-z-]+)( [a-z-]+)?</p>", component, page["html"])
    if re.search(r"<p>@[a-z]", out):
        raise ContentError(f"{page['slug']}: component line not replaced")
    return out


def item_list_ld(page: dict, records: dict, site: str) -> dict:
    """ItemList of the tools shown on the page (an unranked list; no ratings or reviews)."""
    tools = [records["tools"][tid] for tid in page["toolIds"]]
    return {"@context": "https://schema.org", "@type": "ItemList", "name": page["h1"], "itemListOrder": "https://schema.org/ItemListUnordered",
            "numberOfItems": len(tools),
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": t["name"],
                                 "url": f"{site}/{page['slug']}/#tool-{t['id']}"} for i, t in enumerate(tools)]}
