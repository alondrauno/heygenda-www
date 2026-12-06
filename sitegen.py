"""Content for the Hey Genda public site: a safe Markdown subset, front matter, and validated content loaders.

Standard library only. Used by build.py. Nothing here executes content: every character of Markdown text is
HTML-escaped, raw HTML is never passed through, links are limited to https, mailto, site paths and anchors, and
images to /images/... files that exist.
"""

from __future__ import annotations

import datetime as _dt
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
PUBLIC = ROOT / "public"

ARTICLE_CATEGORIES = {
    "daily-planning": "Daily planning",
    "lists": "Everyday lists",
    "travel": "Travel",
    "home": "Home and family",
    "study": "Study",
    "events": "Events and celebrations",
    "goals": "Goals and habits",
    "fitness": "Fitness",
    "freelance": "Freelance",
    "using-heygenda": "Using Hey Genda",
}
ARTICLE_STATUSES = ("draft", "review", "published")
TEMPLATE_CATEGORIES = {
    "shopping": "Shopping", "travel": "Travel", "study": "Study", "my-day": "My Day", "household": "Household",
    "home-projects": "Home projects", "meals": "Meal planning", "routines": "Routines", "hobbies": "Hobbies",
    "events": "Events", "moving": "Moving", "group-trips": "Group trips", "parties": "Parties",
    "shared-errands": "Shared errands", "freelance": "Freelance",
}
# A template in review is built on DEV and local builds only, like an article in review (AL1-SPEC-0021 ART-09).
TEMPLATE_STATUSES = ("review", "published")
# Plan for me prompt ideas (AL1-SPEC-0021 §5): the library's categories, in display order.
PROMPT_CATEGORIES = {
    "family": "Family", "travel": "Travel", "fitness": "Fitness", "education": "Education", "events": "Events",
    "personal-goals": "Personal goals", "home": "Home", "everyday-life": "Everyday life", "freelance": "Freelance",
}
# An article places its prompt with a line holding only this marker (front matter promptId names the prompt).
PROMPT_MARKER = "@prompt"
# An article may place the card of its first template (front matter templateIds) with a line holding only this marker.
TEMPLATE_MARKER = "@template"
# No finance, startup, business or work topics anywhere in public content (Landing V4 §5.2, readiness spec §9, §11).
FORBIDDEN_TOPICS = re.compile(r"\b(financ\w*|budget\w*|invest\w*|startup\w*|business\w*|corporate|enterprise|invoice\w*)\b", re.I)
# The one exception (owner decision 2026-12-06, strategy GAP-103): the freelancer guide (AL1-SPEC-0021 ART-09) may use
# these words, and only these, so it can say what Hey Genda is not (no invoicing, no enterprise project management).
# Keyed by article id; every other article, prompt, template and page keeps the full rule.
TOPIC_EXCEPTIONS: dict[str, frozenset[str]] = {
    "a20": frozenset({"business", "enterprise", "invoice", "invoices"}),
}
# not-offered: present in some builds but not part of the product promise there (To-do-only scope, D-001/P-001).
AVAILABILITY = ("available", "partial", "planned", "unavailable", "blocked", "not-offered")
FEATURE_PLATFORMS = ("windows", "macos", "android", "ios", "web")


class ContentError(ValueError):
    pass


def esc(value: str) -> str:
    return html.escape(value, quote=True)


# ---------------------------------------------------------------------------------------------------------------
# Front matter
# ---------------------------------------------------------------------------------------------------------------

def split_front_matter(text: str, name: str) -> tuple[dict, str]:
    """`---` YAML-like front matter with `key: value` and `key: [a, b]` lines only."""
    if not text.startswith("---\n"):
        raise ContentError(f"{name}: missing front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ContentError(f"{name}: unterminated front matter")
    meta: dict = {}
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*):\s*(.*)", line)
        if not m:
            raise ContentError(f"{name}: bad front matter line {line!r}")
        key, value = m[1], m[2].strip()
        if value.startswith("[") and value.endswith("]"):
            meta[key] = [v.strip().strip('"') for v in value[1:-1].split(",") if v.strip()]
        else:
            meta[key] = value.strip('"')
    return meta, text[end + 5:]


# ---------------------------------------------------------------------------------------------------------------
# Markdown (safe subset)
# ---------------------------------------------------------------------------------------------------------------

LINK_OK = re.compile(r"^(https://|mailto:|/(?!/)|#[a-z0-9-]+$)")


def slugify(text: str) -> str:
    """A URL fragment that is also a valid HTML id: it always starts with a letter."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug if slug[:1].isalpha() else f"s-{slug}"


def inline(text: str) -> str:
    """Escape, then apply code spans, images, links, bold and italic."""
    out, pos = [], 0
    for m in re.finditer(r"`([^`]+)`", text):
        out.append(_inline_plain(text[pos:m.start()]))
        out.append(f"<code>{esc(m[1])}</code>")
        pos = m.end()
    out.append(_inline_plain(text[pos:]))
    return "".join(out)


def _inline_plain(text: str) -> str:
    parts, pos = [], 0
    pattern = re.compile(r"(!?)\[([^\]]+)\]\(([^)\s]+)\)")
    for m in pattern.finditer(text):
        parts.append(_emphasis(esc(text[pos:m.start()])))
        is_image, label, url = m[1] == "!", m[2], m[3]
        if is_image:
            if not re.fullmatch(r"/images/[A-Za-z0-9._/-]+", url) or not (PUBLIC / url.lstrip("/")).is_file():
                raise ContentError(f"image must be an existing /images/ file: {url}")
            parts.append(f'<img src="{esc(url)}" alt="{esc(label)}" loading="lazy" decoding="async">')
        else:
            if not LINK_OK.match(url):
                raise ContentError(f"unsafe or unsupported link: {url}")
            parts.append(f'<a href="{esc(url)}">{_emphasis(esc(label))}</a>')
        pos = m.end()
    parts.append(_emphasis(esc(text[pos:])))
    return "".join(parts)


def _emphasis(escaped: str) -> str:
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", escaped)


def markdown(text: str) -> tuple[str, list[tuple[int, str, str]]]:
    """Render the subset; returns (html, headings as (level, id, text)) for a table of contents."""
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    headings: list[tuple[int, str, str]] = []
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            out.append(f"<p>{inline(' '.join(s.strip() for s in para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            flush()
            j = i + 1
            code = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                code.append(lines[j])
                j += 1
            out.append(f"<pre><code>{esc(chr(10).join(code))}</code></pre>")
            i = j + 1
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        if line.lstrip().startswith("<"):
            raise ContentError(f"raw HTML is not allowed: {line.strip()[:40]}")
        m = re.match(r"^(#{2,4})\s+(.*)$", line)
        if m:
            flush()
            level, title = len(m[1]), m[2].strip()
            hid = slugify(title)
            headings.append((level, hid, title))
            out.append(f'<h{level} id="{hid}">{inline(title)}</h{level}>')
            i += 1
            continue
        if line.startswith("# "):
            raise ContentError("use the front matter title; body headings start at ##")
        if re.match(r"^(-{3,}|\*{3,})$", line.strip()):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if line.startswith(">"):
            flush()
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i][1:].strip())
                i += 1
            out.append(f"<blockquote><p>{inline(' '.join(quote))}</p></blockquote>")
            continue
        if line.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            if len(rows) < 2 or not all(re.fullmatch(r":?-{3,}:?", c) for c in rows[1]):
                raise ContentError("a table needs a header row and a --- separator row")
            head = "".join(f'<th scope="col">{inline(c)}</th>' for c in rows[0])
            body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows[2:])
            out.append(f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            flush()
            ordered = m[2][0].isdigit()
            items = []
            while i < len(lines):
                mm = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", lines[i])
                if not mm:
                    if lines[i].startswith("  ") and items and lines[i].strip():
                        items[-1] += " " + lines[i].strip()
                        i += 1
                        continue
                    break
                items.append(mm[3])
                i += 1
            tag = "ol" if ordered else "ul"
            lis = []
            for item in items:
                box = re.match(r"^\[( |x)\]\s+(.*)$", item)
                if box:
                    checked = " checked" if box[1] == "x" else ""
                    lis.append(f'<li class="check-item"><input type="checkbox" disabled{checked} aria-hidden="true"> '
                               f"{inline(box[2])}</li>")
                else:
                    lis.append(f"<li>{inline(item)}</li>")
            out.append(f"<{tag}>{''.join(lis)}</{tag}>")
            continue
        para.append(line)
        i += 1
    flush()
    return "\n".join(out), headings


def plain(text: str) -> str:
    """Markdown to plain text (search index, excerpts)."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#>*`|_-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def check_topics(name: str, text: str, article_id: str = "") -> None:
    allowed = TOPIC_EXCEPTIONS.get(article_id, frozenset())
    for hit in FORBIDDEN_TOPICS.finditer(text):
        if hit[0].lower() not in allowed:
            raise ContentError(f"{name}: personal topics only (found {hit[0]!r})")


# ---------------------------------------------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------------------------------------------

def _date(value: str, name: str, key: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ContentError(f"{name}: {key} must be YYYY-MM-DD") from None


def load_articles(environment: str, today: _dt.date, template_ids: set[str], folder: Path | None = None,
                  prompt_ids: set[str] | None = None) -> list[dict]:
    """All articles validated; returns only those visible in this environment, newest first.

    prod: status published and publishedAt <= today. dev and local: also status review (shown with a label).
    Drafts and future-dated articles are never built, listed, searched, fed or put in the sitemap.
    """
    folder = folder or CONTENT / "articles"
    articles, ids, slugs, previous = [], set(), set(), set()
    for path in sorted(folder.glob("*.md")):
        meta, body = split_front_matter(path.read_text(encoding="utf-8"), path.name)
        name = path.name
        for key in ("id", "slug", "title", "description", "category", "status", "publishedAt", "updatedAt", "author"):
            if not meta.get(key):
                raise ContentError(f"{name}: {key} is required")
        if not re.fullmatch(r"[a-z0-9-]+", meta["slug"]) or meta["slug"] in slugs:
            raise ContentError(f"{name}: slug must be a unique lowercase slug")
        if meta["id"] in ids:
            raise ContentError(f"{name}: duplicate id {meta['id']}")
        if meta["category"] not in ARTICLE_CATEGORIES:
            raise ContentError(f"{name}: unknown category {meta['category']!r}")
        if meta["status"] not in ARTICLE_STATUSES:
            raise ContentError(f"{name}: status must be one of {ARTICLE_STATUSES}")
        published = _date(meta["publishedAt"], name, "publishedAt")
        updated = _date(meta["updatedAt"], name, "updatedAt")
        if updated < published:
            raise ContentError(f"{name}: updatedAt is before publishedAt")
        if len(meta["description"]) > 170:
            raise ContentError(f"{name}: description is longer than 170 characters")
        for tid in meta.get("templateIds", []):
            if tid not in template_ids:
                raise ContentError(f"{name}: unknown template {tid!r}")
        if meta.get("cover") and not meta.get("coverAlt"):
            raise ContentError(f"{name}: a cover image needs coverAlt")
        check_topics(name, meta["title"] + " " + meta["description"] + " " + body, meta["id"])
        markers = sum(1 for line in body.splitlines() if line.strip() == PROMPT_MARKER)
        if meta.get("promptId"):
            if prompt_ids is not None and meta["promptId"] not in prompt_ids:
                raise ContentError(f"{name}: unknown prompt {meta['promptId']!r}")
            if markers != 1:
                raise ContentError(f"{name}: promptId needs exactly one {PROMPT_MARKER} line where the prompt goes")
        elif markers:
            raise ContentError(f"{name}: {PROMPT_MARKER} without a promptId")
        tmarkers = sum(1 for line in body.splitlines() if line.strip() == TEMPLATE_MARKER)
        if tmarkers > 1 or (tmarkers and not meta.get("templateIds")):
            raise ContentError(f"{name}: at most one {TEMPLATE_MARKER} line, and only with templateIds")
        # Old addresses of a renamed article: nginx answers them with a 301 (nginx/templates/default.conf.template).
        for old in meta.get("previousSlugs", []):
            if not re.fullmatch(r"[a-z0-9-]+", str(old)) or old in previous or old == meta["slug"]:
                raise ContentError(f"{name}: previousSlugs must be unique lowercase slugs other than the slug")
            previous.add(old)
        html_body, headings = markdown(body)
        words = len(plain(body).split())
        if words < 250:
            raise ContentError(f"{name}: an article needs real content (at least 250 words, has {words})")
        ids.add(meta["id"])
        slugs.add(meta["slug"])
        articles.append({**meta, "published": published, "updated": updated, "html": html_body, "headings": headings,
                         "text": plain(body), "words": words, "tags": meta.get("tags", []),
                         "related": meta.get("relatedArticleIds", []), "templates": meta.get("templateIds", []),
                         "prompt": meta.get("promptId", ""), "previous": meta.get("previousSlugs", [])})
    if previous & slugs:
        raise ContentError(f"previousSlugs reuse a current slug: {', '.join(sorted(previous & slugs))}")
    for a in articles:
        for rid in a["related"]:
            if rid not in ids:
                raise ContentError(f"{a['slug']}: unknown related article {rid!r}")
    visible = ("published",) if environment == "prod" else ("published", "review")
    shown = [a for a in articles if a["status"] in visible and a["published"] <= today]
    return sorted(shown, key=lambda a: (a["published"], a["slug"]), reverse=True)


def article_ids(folder: Path | None = None) -> set[str]:
    """Ids of every article file, whatever its status (references are checked against all of them)."""
    return {split_front_matter(p.read_text(encoding="utf-8"), p.name)[0].get("id", "")
            for p in sorted((folder or CONTENT / "articles").glob("*.md"))}


def load_prompts(template_ids: set[str], all_article_ids: set[str], path: Path | None = None) -> list[dict]:
    """Plan for me prompt ideas (AL1-SPEC-0021 §6-§7): exact text, an example prepared in advance, links to an
    article and a template. The website only shows and copies them; it never sends them anywhere."""
    data = json.loads((path or ROOT / "config" / "prompts.json").read_text(encoding="utf-8"))["prompts"]
    ids = set()
    for p in data:
        pid = p.get("id", "")
        if not re.fullmatch(r"[a-z0-9-]{3,64}", pid) or pid in ids:
            raise ContentError(f"prompt {pid!r}: id must be a unique slug")
        ids.add(pid)
        for key in ("category", "title", "text", "sampleTitle"):
            if not isinstance(p.get(key), str) or not p[key].strip():
                raise ContentError(f"prompt {pid}: {key} is required")
        if p["category"] not in PROMPT_CATEGORIES:
            raise ContentError(f"prompt {pid}: unknown category {p['category']!r}")
        if not 20 <= len(p["text"]) <= 500:
            raise ContentError(f"prompt {pid}: text must be 20 to 500 characters (an editorial limit; Plan for me accepts 2,000)")
        if not isinstance(p.get("sample"), list) or not 3 <= len(p["sample"]) <= 12 or not all(
                isinstance(s, str) and 0 < len(s) <= 120 for s in p["sample"]):
            raise ContentError(f"prompt {pid}: sample needs 3 to 12 tasks of at most 120 characters")
        if p.get("templateId") and p["templateId"] not in template_ids:
            raise ContentError(f"prompt {pid}: unknown template {p['templateId']!r}")
        if p.get("articleId") and p["articleId"] not in all_article_ids:
            raise ContentError(f"prompt {pid}: unknown article {p['articleId']!r}")
        check_topics(f"prompt {pid}", json.dumps(p))
    return data


def load_pages(folder: Path) -> dict[str, dict]:
    """Content pages: front matter title, description; optional nav (breadcrumb label) and order."""
    pages = {}
    for path in sorted(folder.glob("*.md")):
        meta, body = split_front_matter(path.read_text(encoding="utf-8"), path.name)
        for key in ("title", "description"):
            if not meta.get(key):
                raise ContentError(f"{path.name}: {key} is required")
        check_topics(path.name, body)
        html_body, headings = markdown(body)
        pages[path.stem] = {**meta, "slug": path.stem, "html": html_body, "headings": headings, "text": plain(body)}
    return pages


def load_templates(path: Path | None = None) -> list[dict]:
    data = json.loads((path or ROOT / "config" / "templates.json").read_text(encoding="utf-8"))["templates"]
    ids = set()
    for t in data:
        tid = t.get("id", "")
        if not re.fullmatch(r"[a-z0-9-]+", tid) or tid in ids:
            raise ContentError(f"template {tid!r}: id must be a unique slug")
        ids.add(tid)
        for key in ("title", "description", "category", "version"):
            if not t.get(key):
                raise ContentError(f"template {tid}: {key} is required")
        if t["category"] not in TEMPLATE_CATEGORIES:
            raise ContentError(f"template {tid}: unknown category {t['category']!r}")
        if t.get("status", "published") not in TEMPLATE_STATUSES:
            raise ContentError(f"template {tid}: status must be one of {TEMPLATE_STATUSES}")
        if not isinstance(t.get("tasks"), list) or not 3 <= len(t["tasks"]) <= 20:
            raise ContentError(f"template {tid}: 3 to 20 tasks")
        for task in t["tasks"]:
            if not task.get("title"):
                raise ContentError(f"template {tid}: every task needs a title")
            if task.get("completed"):
                raise ContentError(f"template {tid}: templates start with open tasks")
        check_topics(f"template {tid}", json.dumps(t))
    return data


def load_features(path: Path | None = None) -> list[dict]:
    """Feature and platform availability manifest (readiness spec POS-03). Single source for the Features page."""
    data = json.loads((path or ROOT / "config" / "features.json").read_text(encoding="utf-8"))["features"]
    ids = set()
    for f in data:
        if f.get("id") in ids or not re.fullmatch(r"[a-z0-9-]+", f.get("id", "")):
            raise ContentError(f"feature {f.get('id')!r}: unique slug id required")
        ids.add(f["id"])
        for key in ("name", "group", "summary", "platforms"):
            if not f.get(key):
                raise ContentError(f"feature {f['id']}: {key} is required")
        if f["group"] not in ("todo", "account", "desktop"):
            raise ContentError(f"feature {f['id']}: group must be todo, account or desktop")
        if set(f["platforms"]) != set(FEATURE_PLATFORMS):
            raise ContentError(f"feature {f['id']}: give a state for each of {FEATURE_PLATFORMS}")
        for state in f["platforms"].values():
            if state not in AVAILABILITY:
                raise ContentError(f"feature {f['id']}: unknown state {state!r}")
        if f["group"] == "desktop":
            for p in ("android", "ios", "web"):
                if f["platforms"][p] not in ("unavailable", "not-offered"):
                    raise ContentError(f"feature {f['id']}: desktop extras are not offered on {p} (To-do-only scope)")
    return data
