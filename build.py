"""Build the Hey Genda public website into static folders, one per environment.

Standard library only. Content data: config/site.json (plans, platforms, links, per-environment overlays),
config/use-cases.json, config/templates.json, config/features.json (availability manifest), config/screenshots.json,
config/legal.json, and Markdown in content/ (articles, pages, docs; see sitegen.py). One image carries both variants
and nginx serves the one named by HEYGENDA_ENVIRONMENT, so prod runs exactly the image that passed in dev.
Environment variables (SITE_URL, LOGIN_URL, REGISTER_URL, PRIVACY_URL, TERMS_URL, CONTACT_URL) still override values for
local builds. Google Tag Manager is never taken from the environment: only the prod variant carries it (config/site.json).

    python build.py                    # -> dist/dev and dist/prod
    python build.py --env prod         # -> dist/ (one variant)
    python build.py --out /dist        # Docker build stage
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
from email.utils import format_datetime
from pathlib import Path

# `python -I build.py` (CI, Dockerfile) leaves the script's folder off sys.path; the sibling module is part of this build.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sitegen  # noqa: E402
import resources  # noqa: E402
from sitegen import ContentError

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "site.json"
LEGAL = ROOT / "config" / "legal.json"
USE_CASES = ROOT / "config" / "use-cases.json"
SCREENSHOTS = ROOT / "config" / "screenshots.json"
ARTICLE_SHOTS = ROOT / "config" / "article-shots.json"
FEATURE_SHOTS = ROOT / "config" / "feature-shots.json"
# Feature pages beyond /features/ (AL1-SPEC-0010 §4.1): path -> content/pages/<slug>.md. A page with status review is
# built on dev only, like an article in review, until the owner publishes it.
FEATURE_PAGES = {"/features/shared-lists/": "shared-lists"}
LEGAL_DIR = ROOT / "src" / "legal"
# slug -> (page title, meta description). Each is built to /<slug>/index.html from src/legal/<slug>.html.
# Routes and contents follow AL1-SPEC-0023 §11.2; existing URLs (/privacy/, /terms/, /contact/) are kept.
LEGAL_PAGES = {
    "legal": ("Legal notice", "Who operates Hey Genda: Internal Sea B.V., its address, registration and contact details."),
    "privacy": ("Privacy policy", "What personal data Hey Genda processes, why, where, for how long, and your rights."),
    "terms": ("Terms of service", "The terms for using the Hey Genda apps, website and cloud, and for paid plans."),
    "cookies": ("Cookie policy", "Which cookies and similar technologies the Hey Genda website and Web app use, and your choices."),
    "contact": ("Contact", "How to reach Hey Genda support, business enquiries and the privacy contact."),
}
# One version-controlled record of the public operator details (§11.6). A value with a [PLACEHOLDER] keeps the prod
# variant from publishing the legal pages and analytics, and fails the release gate (python build.py --release-gate).
LEGAL_FIELDS = ("operatorName", "operatorAddress", "kvkNumber", "vatId", "phone", "supportEmail", "privacyEmail",
                "helloEmail", "noreplyEmail", "dataProtectionAuthority", "governingLaw", "emailProvider",
                "termsVersion", "privacyVersion", "effectiveDate", "legalReview")
PLACEHOLDER = re.compile(r"\[[A-Z][^\]]*\]")
TEMPLATE = ROOT / "src" / "index.html"
PAGE_TEMPLATE = ROOT / "src" / "page.html"
PARTIALS = ROOT / "src" / "partials"
STATIC = ROOT / "src"  # styles.css, main.js
PUBLIC = ROOT / "public"  # copied as-is
# Pinned copy of the design-system tokens (heygenda-strategy design-system/tokens, AL1-SPEC-0014 §4.2).
DESIGN = ROOT / "design"
DATASET = ROOT / "config" / "screenshot-dataset.json"

# The four consumer plans (readiness spec §8, decision D-014). Approved planned prices (D-026, AL1-SPEC-0023 §3) come
# from the backend's billing catalog (config/billing-catalog.json, checked by tools/catalog_check.py): PLAN_PRICES is
# the annual price, PLAN_MONTHLY the monthly one; Enterprise is never public.
PLAN_IDS = ("unregistered", "free", "personal", "family")
PAID_PLAN_IDS = ("personal", "family")
CATALOG = json.loads((ROOT / "config" / "billing-catalog.json").read_text(encoding="utf-8"))


def _cents(value: int) -> str:
    return f"€{value // 100}" if value % 100 == 0 else f"€{value / 100:.2f}"


if CATALOG.get("currency") != "EUR" or set(CATALOG.get("plans", {})) != set(PAID_PLAN_IDS):
    raise SystemExit("config/billing-catalog.json: EUR prices for exactly the paid plans personal and family")
PLAN_PRICES = {"unregistered": "€0", "free": "€0", **{p: _cents(CATALOG["plans"][p]["year"]) for p in PAID_PLAN_IDS}}
PLAN_MONTHLY = {p: _cents(CATALOG["plans"][p]["month"]) for p in PAID_PLAN_IDS}
# Payments are deferred (D-006): while the catalog says checkout is unavailable, every paid plan says so.
NOT_FOR_SALE = re.compile(r"nothing can be bought|payments are not open", re.I)
PAID_ONLY_WORDS = re.compile(r"\b(sync|cloud files?|files? in the cloud|cloud storage)\b", re.I)
PLATFORM_IDS = ("windows", "macos", "android", "ios", "tablet", "web")
ENVIRONMENTS = ("dev", "prod")
# Mail and Contacts exist only in the Windows app; no other platform may claim them (spec v1.1 section 9).
WINDOWS_ONLY_MODULES = ("Mail", "Contacts")
# D-001/D-014: To-do is the only product on phones, tablets and the Web; Mail, Calendar, Notes and Contacts are desktop
# extras (Windows, macOS), so the other platforms may list To-do and nothing else.
DESKTOP_PLATFORM_IDS = ("windows", "macos")
PLATFORM_STATUSES = ("available", "comingSoon", "notSupported")
# The Downloads page (Landing V4 §3.1) shows the three supported platforms, each with its own anchor (#windows, ...).
DOWNLOAD_PLATFORMS = ("windows", "web", "android")
LINK_ENV = {
    "login": "LOGIN_URL",
    "register": "REGISTER_URL",
    "privacy": "PRIVACY_URL",
    "terms": "TERMS_URL",
    "contact": "CONTACT_URL",
    "legal": "LEGAL_URL",
    "cookies": "COOKIES_URL",
    "account": "ACCOUNT_URL",  # account management (devices, deletion); sign-in itself is "login"
}


class ConfigError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------------------------

def load_config(path: Path = CONFIG, env: dict[str, str] | None = None, environment: str | None = None) -> dict:
    env = os.environ if env is None else env
    config = json.loads(path.read_text(encoding="utf-8"))
    config.pop("$comment", None)
    environments = config.pop("environments", {})
    config["environment"] = environment or "local"
    config["noindex"] = False
    config["webAppUrl"] = ""
    config["feedbackUrl"] = ""
    gtm_default = ""
    if environment is not None:
        if environment not in ENVIRONMENTS or environment not in environments:
            raise ConfigError(f"unknown environment {environment!r}")
        overlay = environments[environment]
        config["siteUrl"] = overlay["siteUrl"]
        config["links"] = dict(overlay["links"])
        config["noindex"] = bool(overlay["noindex"])
        config["webAppUrl"] = overlay.get("webAppUrl", "")
        # Where testers report problems and ideas (dev: the public GitHub issues of this repository).
        config["feedbackUrl"] = overlay.get("feedbackUrl", "")
        gtm_default = overlay.get("gtmId", "")
        # Cookieless visit counts (D-031): the API endpoint of this environment; every variant may count.
        config["visitsUrl"] = overlay.get("visitsUrl", "")
        # Per-environment facts: the Web app button and platform availability (a download verified on dev is not
        # thereby available in prod).
        if "webApp" in overlay:
            config["webApp"] = {**config.get("webApp", {}), **overlay["webApp"]}
        if "demo" in overlay:
            config["demo"] = {**config.get("demo", {}), **overlay["demo"]}
        for platform in config["platforms"]:
            change = overlay.get("platforms", {}).get(platform["id"])
            if change:
                unknown = set(change) - {"status", "downloadUrl", "subtitle", "note", "channel", "checksumUrl", "releaseUrl"}
                if unknown:
                    raise ConfigError(f"environments.{environment}.platforms.{platform['id']}: unknown fields {sorted(unknown)}")
                platform.update(change)
    if env.get("SITE_URL"):
        config["siteUrl"] = env["SITE_URL"]
    for key, var in LINK_ENV.items():
        if env.get(var) is not None and env.get(var) != "":
            config["links"][key] = env[var].strip()
    # Google Tag Manager (and with it Google Analytics) is a production-only switch: environments.prod.gtmId. Dev
    # (alondra1.dev, heygenda.dev), local builds and any noindex variant never carry it, whatever the environment
    # variables say; a container id configured for another environment is refused rather than ignored.
    if gtm_default and environment != "prod":
        raise ConfigError(f"environments.{environment}.gtmId: Google Tag Manager is for the prod variant only")
    config["gtmId"] = gtm_default.strip() if environment == "prod" and not config["noindex"] else ""
    config["useCases"] = load_use_cases()
    config["screenshots"] = load_screenshots()
    config["entitlements"] = json.loads(ENTITLEMENTS.read_text(encoding="utf-8"))
    try:
        config["templates"] = sitegen.load_templates()
        config["features"] = sitegen.load_features()
        config["prompts"] = sitegen.load_prompts({t["id"] for t in config["templates"]}, sitegen.article_ids())
    except ContentError as error:
        raise ConfigError(str(error)) from None
    config["articleShots"] = load_article_shots({p["id"] for p in config["prompts"]}, {t["id"] for t in config["templates"]})
    config["featureShots"] = load_feature_shots()
    # References are checked against every template; prod builds only the published ones (a template in review goes
    # with its article in review).
    config["templateIds"] = {t["id"] for t in config["templates"]}
    if environment == "prod":
        config["templates"] = [t for t in config["templates"] if t.get("status", "published") == "published"]
    validate(config)
    return config


# Landing V4 §5.2: exactly these scenarios, in this order; no finance, startup or work examples.
USE_CASE_IDS = ("shopping", "travel", "study", "my-day", "home", "family", "celebrations", "fitness", "home-improvement",
                "meal-planning", "personal-goals", "pet-care", "moving-home", "hobbies")
ONE_DONE = ("study", "family", "pet-care")
ACCENTS = ("mint", "sky", "lavender", "butter", "peach", "rose", "lilac")
FORBIDDEN_TOPICS = re.compile(r"\b(financ\w*|budget\w*|invest\w*|startup\w*|business|corporate|client\w*|invoice\w*|work)\b", re.I)


def load_use_cases(path: Path | None = None) -> list[dict]:
    data = json.loads((path or USE_CASES).read_text(encoding="utf-8"))
    cases = data["useCases"]
    if tuple(c.get("id") for c in cases) != USE_CASE_IDS:
        raise ConfigError(f"use cases must be exactly {list(USE_CASE_IDS)} in this order")
    task_ids = set()
    for case in cases:
        for key in ("label", "icon", "accent", "headline", "description", "listTitle"):
            if not isinstance(case.get(key), str) or not case[key].strip():
                raise ConfigError(f"use case {case['id']!r}: {key} is required")
        if case["icon"] not in ICONS:
            raise ConfigError(f"use case {case['id']!r}: unknown icon {case['icon']!r}")
        if case["accent"] not in ACCENTS:
            raise ConfigError(f"use case {case['id']!r}: accent must be one of {list(ACCENTS)}")
        tasks = case.get("tasks", [])
        if len(tasks) != 5:
            raise ConfigError(f"use case {case['id']!r} needs exactly five tasks")
        done = 1 if case["id"] in ONE_DONE else 2
        if [t.get("completed") for t in tasks] != [i < done for i in range(5)]:
            raise ConfigError(f"use case {case['id']!r}: the first {done} task(s) start completed, the rest open")
        for task in tasks:
            if not re.fullmatch(r"[a-z0-9-]+", task.get("id", "")) or task["id"] in task_ids:
                raise ConfigError(f"use case {case['id']!r}: task ids must be unique slugs")
            task_ids.add(task["id"])
        text = " ".join([case["label"], case["headline"], case["description"], case["listTitle"]] + [t["title"] for t in tasks])
        if FORBIDDEN_TOPICS.search(text):
            raise ConfigError(f"use case {case['id']!r}: personal use only (no finance, business or work)")
    return cases


# Paired marketing captures (AL1-SPEC-0014 §9): every screen in a light and a dark capture of the same state and data,
# with the approved mountain wallpaper. id -> (platform, screen).
SCREENSHOT_IDS = {"android-myday": ("android", "My Day"), "android-lists": ("android", "Lists"),
                  "windows-myday": ("windows", "My Day"), "windows-lists": ("windows", "Lists"),
                  "web-myday": ("web", "My Day"), "web-lists": ("web", "Lists")}
THEMES = ("light", "dark")
SHOT_FIELDS = ("files", "webp", "width", "height", "sha256", "wallpaper", "wallpaperSha256", "locale", "captured",
               "source", "command", "viewport")


# Product pictures show the product as customers get it (AL1-SPEC-0017): "Hey Genda", never the former name or a
# development build's DEV badge. A capture recorded before the rename, from a former host or build name, or from a
# development flavor or environment is refused, so stale pictures fail the build instead of reaching the website.
REBRAND_DATE = "2026-12-05"
PRE_REBRAND_SOURCE = re.compile(r"alondra1\.dev|(?<![.\w])alondra1(?![.\w])|\bdev flavor\b|testDev\w*|HeyGendaEnvironment=dev|\(Dev\b",
                                re.IGNORECASE)  # the Android package name com.alondra1.app is not a brand


def check_current_brand(where: str, entry: dict) -> None:
    """Refuses a capture made before the rename or from a pre-rename or development build (see REBRAND_DATE)."""
    captured = str(entry.get("captured", ""))
    if captured < REBRAND_DATE:
        raise ConfigError(f"{where}: captured {captured or '?'} is before the rename to Hey Genda ({REBRAND_DATE}); "
                          "recapture it from a current build")
    found = PRE_REBRAND_SOURCE.search(f"{entry.get('source', '')} {entry.get('command', '')}")
    if found:
        raise ConfigError(f"{where}: source names {found.group(0)!r} (a former name or a development build with the "
                          "DEV badge); recapture it as customers see Hey Genda")


def design_tokens() -> dict:
    return {name: json.loads((DESIGN / "tokens" / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("colors", "typography", "spacing", "components")}


def design_version() -> str:
    return (DESIGN / "DESIGN_SYSTEM_VERSION").read_text(encoding="utf-8").strip()


def load_screenshots(path: Path | None = None) -> dict:
    """The manifest of paired captures. Each theme entry records where it came from (§9 manifest fields); the files
    must exist with the recorded checksum and size, and light and dark must match in size."""
    data = json.loads((path or SCREENSHOTS).read_text(encoding="utf-8"))
    shots = data["screenshots"]
    wallpaper = design_tokens()["colors"]["wallpaper"]["mountains"]["sha256"]
    for sid, shot in shots.items():
        if sid not in SCREENSHOT_IDS:
            raise ConfigError(f"screenshots: unknown id {sid!r}")
        if (shot.get("platform"), shot.get("screen")) != SCREENSHOT_IDS[sid] or not shot.get("alt"):
            raise ConfigError(f"screenshots.{sid}: platform, screen and alt are required")
        themes = shot.get("themes", {})
        if tuple(sorted(themes)) != tuple(sorted(THEMES)):
            raise ConfigError(f"screenshots.{sid}: needs exactly a light and a dark capture (paired, §9)")
        for theme, entry in themes.items():
            for key in SHOT_FIELDS:
                if not entry.get(key):
                    raise ConfigError(f"screenshots.{sid}.{theme}: {key} is required (manifest, §9)")
            if entry["wallpaper"] != "mountains" or entry["wallpaperSha256"] != wallpaper:
                raise ConfigError(f"screenshots.{sid}.{theme}: the approved mountain wallpaper is required")
            check_current_brand(f"screenshots.{sid}.{theme}", entry)
            for name in list(entry["files"].values()) + list(entry["webp"].values()):
                if not (PUBLIC / "images" / name).is_file():
                    raise ConfigError(f"screenshots.{sid}.{theme}: missing public/images/{name}")
            widest = entry["files"][max(entry["files"], key=int)]
            if hashlib.sha256((PUBLIC / "images" / widest).read_bytes()).hexdigest() != entry["sha256"]:
                raise ConfigError(f"screenshots.{sid}.{theme}: {widest} does not match its recorded sha256")
        if (themes["light"]["width"], themes["light"]["height"]) != (themes["dark"]["width"], themes["dark"]["height"]):
            raise ConfigError(f"screenshots.{sid}: light and dark captures must have the same size")
    return shots


ARTICLE_SHOT_KINDS = ("prompt", "result", "list")
ARTICLE_SHOT_FIELDS = ("captured", "source", "viewport", "command")


def _check_article_shot(where: str, shot: dict, alt: bool = True, folder: str = "articles") -> None:
    if alt and not shot.get("alt"):
        raise ConfigError(f"{where}: alt is required")
    themes = shot.get("themes", {})
    if tuple(sorted(themes)) != tuple(sorted(THEMES)):
        raise ConfigError(f"{where}: needs exactly a light and a dark capture (paired, §9)")
    for theme, entry in themes.items():
        if entry.get("wallpaper") != "mountains" or not entry.get("captureSha256"):
            raise ConfigError(f"{where}.{theme}: the mountain wallpaper and the original's sha256 are required")
        if not entry.get("files") or not entry.get("webp") or not entry.get("width") or not entry.get("height"):
            raise ConfigError(f"{where}.{theme}: files, webp, width and height are required")
        for name in list(entry["files"].values()) + list(entry["webp"].values()):
            if not re.fullmatch(rf"{folder}/[a-z0-9-]+\.(png|webp)", name) or not (PUBLIC / "images" / name).is_file():
                raise ConfigError(f"{where}.{theme}: missing or misnamed public/images/{name}")
    if (themes["light"]["width"], themes["light"]["height"]) != (themes["dark"]["width"], themes["dark"]["height"]):
        raise ConfigError(f"{where}: light and dark captures must have the same size")


def load_article_shots(prompt_ids: set[str], template_ids: set[str], path: Path | None = None) -> dict:
    """Real captures of a website prompt in Plan for me, the plan the AI returned and the saved list, plus template
    import previews (AL1-SPEC-0021 §9). Only for known prompts and templates, with their provenance and AI call count."""
    path = path or ARTICLE_SHOTS
    if not path.is_file():
        return {"prompts": {}, "templates": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    for pid, entry in data.get("prompts", {}).items():
        where = f"article-shots.prompts.{pid}"
        if pid not in prompt_ids:
            raise ConfigError(f"{where}: unknown prompt")
        for key in ARTICLE_SHOT_FIELDS + ("provider", "prompt", "title"):
            if not entry.get(key):
                raise ConfigError(f"{where}: {key} is required (provenance)")
        check_current_brand(where, entry)
        if not isinstance(entry.get("generateCalls"), int) or not entry.get("tasks"):
            raise ConfigError(f"{where}: generateCalls and the returned tasks are required")
        if tuple(sorted(entry.get("shots", {}))) != tuple(sorted(ARTICLE_SHOT_KINDS)):
            raise ConfigError(f"{where}: needs the {', '.join(ARTICLE_SHOT_KINDS)} captures")
        for kind in ARTICLE_SHOT_KINDS:
            _check_article_shot(f"{where}.{kind}", entry["shots"][kind])
    for tid, entry in data.get("templates", {}).items():
        where = f"article-shots.templates.{tid}"
        if tid not in template_ids:
            raise ConfigError(f"{where}: unknown template")
        for key in ARTICLE_SHOT_FIELDS:
            if not entry.get(key):
                raise ConfigError(f"{where}: {key} is required (provenance)")
        check_current_brand(where, entry)
        _check_article_shot(where, entry, alt=False)
    return {"prompts": data.get("prompts", {}), "templates": data.get("templates", {})}


def load_feature_shots(path: Path | None = None) -> dict:
    """Real captures for the feature pages (AL1-SPEC-0010 §4.1), with their provenance, in light and dark."""
    path = path or FEATURE_SHOTS
    if not path.is_file():
        return {}
    shots = json.loads(path.read_text(encoding="utf-8"))["shots"]
    for sid, entry in shots.items():
        where = f"feature-shots.{sid}"
        for key in ARTICLE_SHOT_FIELDS + ("alt",):
            if not entry.get(key):
                raise ConfigError(f"{where}: {key} is required (provenance)")
        check_current_brand(where, entry)
        _check_article_shot(where, entry, folder="features")
    return shots


def is_external_url(value: str) -> bool:
    return value.startswith("https://") or value.startswith("mailto:")


def is_valid_link(value: str) -> bool:
    """A link may be an https/mailto URL, a site path, or an on-page anchor. Plain http is refused."""
    return is_external_url(value) or value.startswith("/") or bool(re.fullmatch(r"#[a-z][a-z0-9-]*", value))


def validate(config: dict) -> None:
    feedback = config.get("feedbackUrl", "")
    if feedback and not feedback.startswith("https://"):
        raise ConfigError(f"feedbackUrl must be an https URL, got {feedback!r}")
    site = config.get("siteUrl", "")
    if not re.fullmatch(r"https://[a-z0-9.-]+", site):
        raise ConfigError(f"siteUrl must be an https origin without a trailing slash, got {site!r}")

    for key, value in config["links"].items():
        if key not in LINK_ENV:
            raise ConfigError(f"unknown link {key!r}")
        if value and not is_valid_link(value):
            raise ConfigError(f"links.{key} must be https://, mailto:, /path or #anchor, got {value!r}")

    environment = config.get("environment", "local")
    web = config.get("webApp", {"enabled": False})
    if web.get("enabled") and environment != "local" and not config.get("webAppUrl", "").startswith("https://"):
        raise ConfigError("webApp.enabled needs an https webAppUrl for the environment")
    demo = config.get("demo", {"enabled": False})
    if demo.get("enabled"):
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", demo.get("path", "")):
            raise ConfigError("demo.path must be a plain path segment (no scheme, host or query: never an open redirect)")
        if environment != "local" and not config.get("webAppUrl", "").startswith("https://"):
            raise ConfigError("demo.enabled needs an https webAppUrl for the environment")
    if environment == "dev" and not config["siteUrl"].endswith("heygenda.dev"):
        raise ConfigError("the dev variant must use a dev hostname")

    def is_dev_name(value: str) -> bool:
        return any(n in value for n in ("heygenda.dev", "alondra1.dev", "dev.heygenda.com"))  # dev zone, former dev names

    if environment == "prod" and (
            is_dev_name(config["siteUrl"]) or is_dev_name(config.get("webAppUrl", ""))
            or any(is_dev_name(value) for value in config["links"].values())):
        raise ConfigError("the prod variant must not contain a dev hostname")
    visits = config.get("visitsUrl", "")
    if visits and not re.fullmatch(r"https://api\.heygenda\.(dev|com)/v1/web/visits", visits):
        raise ConfigError(f"visitsUrl must be the API's /v1/web/visits on heygenda.dev or heygenda.com, got {visits!r}")
    if environment == "prod" and is_dev_name(visits):
        raise ConfigError("the prod variant must not count visits on a dev API")
    if config.get("gtmId") and not re.fullmatch(r"GTM-[A-Z0-9]{4,12}", config["gtmId"]):
        raise ConfigError(f"environments.prod.gtmId must look like GTM-XXXXXXX, got {config['gtmId']!r}")

    validate_plans(config)

    platforms = config["platforms"]
    if [p.get("id") for p in platforms] != list(PLATFORM_IDS):
        raise ConfigError(f"platforms must be exactly {list(PLATFORM_IDS)} in this order")
    for platform in platforms:
        status = platform.get("status")
        if status not in PLATFORM_STATUSES:
            raise ConfigError(f"platform {platform['id']!r} has invalid status {status!r}")
        if platform["id"] != "windows":
            for module in WINDOWS_ONLY_MODULES:
                if module in platform.get("modules", []):
                    raise ConfigError(f"platform {platform['id']!r} must not list {module} (Windows only)")
        if platform["id"] not in DESKTOP_PLATFORM_IDS and set(platform.get("modules", [])) - {"To-do"}:
            raise ConfigError(f"platform {platform['id']!r} may list only To-do "
                              "(desktop extras are Windows and macOS only)")
        url = platform.get("downloadUrl", "")
        if status == "available":
            if not url.startswith("https://"):
                raise ConfigError(f"platform {platform['id']!r} is available but has no https downloadUrl")
        elif url:
            raise ConfigError(f"platform {platform['id']!r} is {status}; remove its downloadUrl")
        for key in ("checksumUrl", "releaseUrl"):
            if platform.get(key) and not platform[key].startswith("https://"):
                raise ConfigError(f"platform {platform['id']!r}: {key} must be https")
        # Landing V4 §3.1: a direct installer download is offered only with its published SHA-256 checksum.
        if status == "available" and platform["id"] != "web" and not platform.get("checksumUrl"):
            raise ConfigError(f"platform {platform['id']!r}: a direct download needs its checksumUrl")


def validate_plans(config: dict) -> None:
    """Readiness spec §8: exactly the four consumer plans at the approved planned prices, no Enterprise, no free
    sync or cloud files, no checkout: every plan action is a real, available destination."""
    plans = config["plans"]
    if [p.get("id") for p in plans] != list(PLAN_IDS):
        raise ConfigError(f"plans must be exactly {list(PLAN_IDS)} in this order (no Enterprise on the public site)")
    for plan in plans:
        for key in ("name", "price", "summary", "includes", "ctaKind"):
            if not plan.get(key):
                raise ConfigError(f"plan {plan['id']!r}: {key} is required")
        if plan["price"] != PLAN_PRICES[plan["id"]]:
            raise ConfigError(f"plan {plan['id']!r}: price must be the approved {PLAN_PRICES[plan['id']]}")
        if plan["id"] in PAID_PLAN_IDS and plan.get("period") != "per year":
            raise ConfigError(f"plan {plan['id']!r}: price is the annual price, period 'per year'")
        if plan["id"] in PAID_PLAN_IDS and plan.get("monthlyPrice") != PLAN_MONTHLY[plan["id"]]:
            raise ConfigError(f"plan {plan['id']!r}: monthlyPrice must be the approved {PLAN_MONTHLY[plan['id']]}")
        if plan["id"] not in PAID_PLAN_IDS and plan.get("monthlyPrice"):
            raise ConfigError(f"plan {plan['id']!r}: only paid plans have a monthly price")
        if plan["id"] in PAID_PLAN_IDS and not CATALOG["checkout_available"] and not NOT_FOR_SALE.search(plan.get("availability", "")):
            raise ConfigError(f"plan {plan['id']!r}: checkout is not available (billing catalog), say nothing can be bought yet")
        if plan["id"] == "family" and f"{CATALOG['plans']['family']['included_seats']} people included" not in plan.get("extra", ""):
            raise ConfigError("plan 'family': the people included must match the billing catalog")
        if re.search(r"introductory|€1\b|trial", json.dumps(plan, ensure_ascii=False), re.I):
            raise ConfigError(f"plan {plan['id']!r}: no introductory offer or trial is authorized (D-026)")
        if plan["ctaKind"] not in ("get-app", "sign-in", "demo"):
            raise ConfigError(f"plan {plan['id']!r}: ctaKind must be get-app, sign-in or demo (never a checkout)")
        if plan["id"] not in PAID_PLAN_IDS:
            for item in plan["includes"]:
                if PAID_ONLY_WORDS.search(item):
                    raise ConfigError(f"plan {plan['id']!r} must not include sync or cloud files: {item!r}")
        if re.search(r"enterprise|business|team", json.dumps(plan), re.I):
            raise ConfigError(f"plan {plan['id']!r}: no business or team positioning")
    ent = config["entitlements"]
    if ent.get("plans") != list(PLAN_IDS):
        raise ConfigError("config/entitlements.json: plans must be the four consumer plans in order")
    for row in ent["rows"]:
        if not row.get("label") or len(row.get("cells", [])) != len(PLAN_IDS):
            raise ConfigError(f"entitlements row {row.get('id')!r}: one cell per plan")
        for status, _text in row["cells"]:
            if status not in ENTITLEMENT_STATUSES:
                raise ConfigError(f"entitlements row {row['id']!r}: status must be one of {ENTITLEMENT_STATUSES}")
    rows = {r["id"]: r["cells"] for r in ent["rows"]}
    # Free accounts never get files on tasks; without an account they stay on the device (shared lists spec §3.9).
    if rows.get("cloud-files", [[""]] * 4)[1][0] != "no" or rows["cloud-files"][0][0] not in ("no", "partial"):
        raise ConfigError("entitlements: no files on tasks for Free, device-only at most without an account (T18)")
    if [cell[1] for cell in rows.get("price", [])] != [price_pair_text(p) for p in PLAN_IDS]:
        raise ConfigError("entitlements: the price row must match the approved prices")
    if "intro" in rows:
        raise ConfigError("entitlements: no introductory offer is authorized (D-026)")
    for plan in plans:
        for key in ("for", "excludes", "availability"):
            if not plan.get(key):
                raise ConfigError(f"plan {plan['id']!r}: {key} is required (who it is for, exclusions, availability; §7.7)")


ENTITLEMENT_STATUSES = ("yes", "no", "partial", "tbc")
ENTITLEMENTS = ROOT / "config" / "entitlements.json"


# ---------------------------------------------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------------------------------------------

def esc(value: str) -> str:
    return html.escape(value, quote=True)


# Line icons in one style (24 x 24, 1.75 stroke, round caps), drawn for this site.
ICONS = {
    "zap": '<path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    "target": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "todo": '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="m7.5 10 1.8 1.8 3.2-3.3M14.5 10.5h3M7.5 15.5h10"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M8 14h.01M12 14h.01M16 14h.01M8 17.5h.01M12 17.5h.01"/>',
    "notes": '<path d="M14 3H7a2.5 2.5 0 0 0-2.5 2.5v13A2.5 2.5 0 0 0 7 21h10a2.5 2.5 0 0 0 2.5-2.5V8.5L14 3Z"/><path d="M14 3v5.5h5.5M8.5 13h7M8.5 16.5h5"/>',
    "contacts": '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12.5" rx="2"/><path d="M8.5 20.5h7M12 16.5v4"/>',
    "laptop": '<rect x="4.5" y="5" width="15" height="10.5" rx="1.5"/><path d="M2.5 19h19"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "tablet": '<rect x="4" y="2.5" width="16" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "star": '<path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9L12 3.5Z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/>',
    "shield": '<path d="M12 3 5 6v5.5c0 4.4 3 8.2 7 9.5 4-1.3 7-5.1 7-9.5V6l-7-3Z"/><path d="m9 12 2 2 4-4"/>',
    "sync": '<path d="M20 12a8 8 0 0 1-14.3 4.9M4 12a8 8 0 0 1 14.3-4.9"/><path d="M18.5 3.5v4h-4M5.5 20.5v-4h4"/>',
    "offline": '<path d="M2.5 8.5a14 14 0 0 1 19 0M6 12a9 9 0 0 1 12 0M9.5 15.5a4 4 0 0 1 5 0"/><circle cx="12" cy="19" r="1"/>',
    "chevron_left": '<path d="m15 6-6 6 6 6"/>',
    "chevron_right": '<path d="m9 6 6 6-6 6"/>',
    "chevron_down": '<path d="m6 9 6 6 6-6"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v9A1.5 1.5 0 0 0 5.5 16H8"/>',
    "cart": '<circle cx="9" cy="20" r="1.3"/><circle cx="18" cy="20" r="1.3"/><path d="M2.5 3.5h2.6l2.4 11.2a1.5 1.5 0 0 0 1.5 1.2h8.3a1.5 1.5 0 0 0 1.5-1.1l1.7-6.8H6.2"/>',
    "plane": '<path d="M17.8 19.2 16 11l3.5-3.5c1.5-1.5 2-3.5 1.3-4.3-.8-.7-2.8-.2-4.3 1.3L13 8 4.8 6.2a.6.6 0 0 0-.6.2l-.9.9a.5.5 0 0 0 .1.8L9 11l-3 3H3.5l-1 1 3 2 2 3 1-1V16.5l3-3 2.9 5.6a.5.5 0 0 0 .8.1l.9-.9a.6.6 0 0 0 .2-.6Z"/>',
    "graduation": '<path d="M22 9.5 12 4.5 2 9.5l10 5 10-5Z"/><path d="M6 11.5v5c0 1.4 2.7 3 6 3s6-1.6 6-3v-5M22 9.5v6"/>',
    "house": '<path d="M3.5 10.5 12 3.5l8.5 7"/><path d="M5.5 9v11h13V9"/><path d="M10 20v-6h4v6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18.5 14.2A6.5 6.5 0 0 1 21.5 20"/>',
    "cake": '<path d="M4 21h16M5 21v-7.5a1.5 1.5 0 0 1 1.5-1.5h11a1.5 1.5 0 0 1 1.5 1.5V21"/><path d="M5 16.5c1.2 0 1.8-1 3-1s1.8 1 3 1 1.8-1 3-1 1.8 1 3 1 1.8-1 2-1"/><path d="M12 12V8.5M12 6.5c-.8-.7-.8-1.8 0-3 .8 1.2.8 2.3 0 3Z"/>',
    "activity": '<path d="M21 12h-3.5l-2.5 7.5L9 4.5 6.5 12H3"/>',
    "hammer": '<path d="m14.5 12.5-8.6 8.6a2 2 0 0 1-2.8-2.8l8.6-8.6"/><path d="m17.6 15 4.4-4.4-2-2-1.4.4-2.6-2.6.4-1.4-2.4-2.4c-2-1.2-4.5-1-6.5.6L11 6.5l-1 2.5 5 5 2.6 1Z"/>',
    "utensils": '<path d="M4 2.5v6.5a2.5 2.5 0 0 0 2.5 2.5h0A2.5 2.5 0 0 0 9 9V2.5M6.5 2.5v19"/><path d="M19 15V2.5a4.5 4.5 0 0 0-4.5 4.5v6a2 2 0 0 0 2 2H19Zm0 0v6.5"/>',
    "paw": '<circle cx="6" cy="10" r="2"/><circle cx="10" cy="5.5" r="2"/><circle cx="15" cy="5.5" r="2"/><circle cx="19" cy="10" r="2"/><path d="M12.5 11.5c-2.8 0-6 3.5-6 6.2 0 1.7 1.4 2.8 3 2.8 1.2 0 2-.6 3-.6s1.8.6 3 .6c1.6 0 3-1.1 3-2.8 0-2.7-3.2-6.2-6-6.2Z"/>',
    "box": '<path d="M21 8 12 3 3 8v8l9 5 9-5V8Z"/><path d="m3 8 9 5 9-5M12 13v8M7.5 5.5l9 5"/>',
    "camera": '<path d="M14.5 4.5h-5L7.5 7H4.5A2 2 0 0 0 2.5 9v9a2 2 0 0 0 2 2h15a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2-2.5Z"/><circle cx="12" cy="13" r="3.5"/>',
    "sparkles": '<path d="M12 3.5 13.6 8.4 18.5 10l-4.9 1.6L12 16.5l-1.6-4.9L5.5 10l4.9-1.6L12 3.5Z"/><path d="M19 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2ZM5 3.5l.5 1.5 1.5.5-1.5.5L5 7.5 4.5 6 3 5.5 4.5 5 5 3.5Z"/>',
    "play": '<circle cx="12" cy="12" r="9"/><path d="m10 8.5 5.5 3.5-5.5 3.5v-7Z"/>',
    "book": '<path d="M4 4.5A1.5 1.5 0 0 1 5.5 3H19v15H5.5A1.5 1.5 0 0 0 4 19.5v-15Z"/><path d="M4 19.5A1.5 1.5 0 0 0 5.5 21H19v-3"/>',
}


def icon(name: str, cls: str = "icon", size: int = 24) -> str:
    return (f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            f'focusable="false">{ICONS[name]}</svg>')


def link_attrs(url: str) -> str:
    """External links open in the same tab; mail links and paths stay plain."""
    return f'href="{esc(url)}"'


def fill(template: str, values: dict[str, str]) -> str:
    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"template placeholder {{{{{key}}}}} has no value")
        return values[key]

    return re.sub(r"\{\{\s*([A-Z0-9_]+)\s*\}\}", replace, template)


def tidy(page: str) -> str:
    # Empty placeholders leave indentation behind: no trailing whitespace in the output.
    return re.sub(r"[ \t]+$", "", page, flags=re.MULTILINE)


# ---------------------------------------------------------------------------------------------------------------
# Calls to action and environment facts
# ---------------------------------------------------------------------------------------------------------------

def login_url(config: dict) -> str:
    return config["links"]["login"] or config["links"]["register"]


def auth_links(config: dict, where: str) -> str:
    """One Sign in control (Landing V4 §7.1): the same passwordless flow signs people in and creates accounts.
    Shown only when a verified destination is configured (no dead buttons)."""
    url = login_url(config)
    if not url:
        return ""
    return f'<a class="nav-link {where}-signin" {link_attrs(url)} data-cta="sign-in" data-section="header">Sign in</a>'


def demo_url(config: dict) -> str:
    """The Web app's demo entry on this environment's own Web origin; empty when the demo is off."""
    demo = config.get("demo", {})
    if not demo.get("enabled") or not config.get("webAppUrl"):
        return ""
    return config["webAppUrl"].rstrip("/") + "/" + demo.get("path", "demo")


def demo_cta(config: dict, where: str) -> str:
    url = demo_url(config)
    if not url:
        return ""
    label = esc(config["demo"].get("label", "Try the demo"))
    return (f'<a class="button button--secondary button--lg" {link_attrs(url)} data-demo-cta="{where}" data-cta="demo" '
            f'data-section="{where}">{label}</a>')


def scenario_url(config: dict, scenario: str) -> str:
    """The demo entry with an allowlisted scenario id (only once the demo supports scenarios)."""
    base = demo_url(config)
    if not base or not config["demo"].get("scenarios"):
        return ""
    if scenario not in USE_CASE_IDS:
        raise ConfigError(f"unknown demo scenario {scenario!r}")
    return f"{base}?scenario={scenario}"


def available(config: dict) -> list[str]:
    by_id = {p["id"]: p for p in config["platforms"]}
    return [pid for pid in DOWNLOAD_PLATFORMS if by_id[pid]["status"] == "available"]


PLATFORM_NAMES = {"windows": "Windows", "web": "the Web", "android": "Android"}


def listing(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def hero_lede(config: dict) -> str:
    """Readiness spec POS-01/HOME-01: personal tasks first, naming only platforms verified in this environment."""
    base = "Plan your day and organize your lists: groceries, trips, chores and everything in between"
    ready = available(config)
    if not ready:
        return base + "."
    suffix = " (test versions)" if config.get("environment") == "dev" else ""
    return f"{base}, on {listing([PLATFORM_NAMES[p] for p in ready])}{suffix}."


def hero_note(config: dict) -> str:
    if not available(config):
        return ""
    return (f'<p class="hero-note">{icon("check")} No account needed: start right away; your tasks are saved on the '
            'device you use.</p>')


def hero_shot(config: dict) -> str:
    """The real Android My Day capture in a phone frame; the frame adapts to the capture, never the reverse."""
    if "android-myday" not in config["screenshots"]:
        return ""
    return (f'<figure class="device" data-shot="android-myday">{shot_pair(config, "android-myday", SHOT_SIZES["android"])}'
            f'<figcaption class="visually-hidden">The Hey Genda Android app, My Day (test version)</figcaption></figure>')


def _srcset(files: dict) -> str:
    return ", ".join(f"/images/{esc(name)} {int(w)}w" for w, name in sorted(files.items(), key=lambda kv: int(kv[0])))


PLACEHOLDER_IMG = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=="


def shot_pair(config: dict, sid: str, sizes: str) -> str:
    """The light and the dark capture of one screen. Only the effective theme's set is downloaded (T31): the real
    sources sit in data- attributes and main.js loads the active set (and the other one when the visitor switches);
    without JavaScript the light capture is shown. width/height reserve the space, so nothing shifts."""
    return shot_pictures(config["screenshots"][sid], sizes)


def shot_pictures(shot: dict, sizes: str, alt: str = "", lazy: bool = False) -> str:
    """shot_pair for any manifest entry with themes (light/dark: files, webp, width, height) and an alt text."""
    if alt:
        shot = {**shot, "alt": alt}
    lazy_attr = ' loading="lazy"' if lazy else ""
    out = []
    for theme in THEMES:
        entry = shot["themes"][theme]
        files = entry["files"]
        widest = files[max(files, key=int)]
        img = (f'<img src="{PLACEHOLDER_IMG}" data-src="/images/{esc(widest)}" data-srcset="{_srcset(files)}" sizes="{sizes}" '
               f'alt="{esc(shot["alt"])}" width="{entry["width"]}" height="{entry["height"]}" decoding="async"{lazy_attr} '
               f'data-theme-shot="{theme}">')
        out.append(f'<picture class="shot--{theme}"><source type="image/webp" data-srcset="{_srcset(entry["webp"])}" '
                   f'sizes="{sizes}">{img}</picture>')
    light = shot["themes"]["light"]
    fallback = (f'<noscript><img src="/images/{esc(light["files"][max(light["files"], key=int)])}" alt="{esc(shot["alt"])}" '
                f'width="{light["width"]}" height="{light["height"]}" loading="lazy"></noscript>')
    return "".join(out) + fallback


SHOT_SIZES = {"android": "(min-width: 1024px) 300px, 70vw", "windows": "(min-width: 1024px) 700px, 92vw",
              "web": "(min-width: 1024px) 700px, 92vw"}
STATUS_TEXT = {"available": "Available", "comingSoon": "Coming soon", "notSupported": "Not available"}
PLATFORM_ICON = {"windows": "monitor", "macos": "laptop", "android": "phone", "ios": "phone", "tablet": "tablet",
                 "web": "globe"}

# ---------------------------------------------------------------------------------------------------------------
# Home sections
# ---------------------------------------------------------------------------------------------------------------

BENEFITS = (
    ("offline", "No account needed",
     "Start right away on Windows, Android or the Web. Your tasks are saved on the device you use and the apps work offline."),
    ("shield", "Private by design",
     "No ads. Your tasks leave your device only when you turn on sync or ask Plan for me for a suggestion."),
    ("sync", "Sync when you want it",
     "Sign in with an email code. With Personal or Friends & Family, your tasks follow you to every device."),
)


def benefits_html() -> str:
    return "\n".join(f'<li class="benefit card"><span class="benefit-icon">{icon(i, "icon", 22)}</span>'
                     f'<div><h3>{esc(t)}</h3><p>{esc(d)}</p></div></li>' for i, t, d in BENEFITS)


def use_cases_html(config: dict) -> str:
    """The 14 example lists as gallery cards. Each checklist is real HTML: visitors can tick tasks; nothing is sent.
    The page remembers ticks for this browser session only (sessionStorage), never on a server."""
    cards = []
    for case in config["useCases"]:
        cid = esc(case["id"])
        done = sum(1 for t in case["tasks"] if t["completed"])
        rows = "".join(
            f'<li><label class="uc-task"><input type="checkbox" data-task="{esc(t["id"])}"'
            f'{" checked" if t["completed"] else ""}><span class="uc-box" aria-hidden="true">{icon("check", "uc-tick", 14)}'
            f'</span><span class="uc-task-title">{esc(t["title"])}</span></label></li>'
            for t in case["tasks"])
        url = scenario_url(config, case["id"])
        cta = ""
        if url:
            cta = (f'<a class="uc-try" {link_attrs(url)} data-scenario-cta="{cid}" data-cta="demo-scenario" '
                   f'data-section="use-cases">Try this list in the demo<span class="visually-hidden">: {esc(case["listTitle"])}</span>'
                   f'{icon("chevron_right", "icon icon--sm", 16)}</a>')
        cards.append(f"""<li class="uc-card card uc--{esc(case["accent"])}" data-scenario="{cid}">
  <p class="uc-label"><span class="uc-icon">{icon(case["icon"], "icon", 22)}</span>{esc(case["label"])}</p>
  <h3 class="uc-headline">{esc(case["headline"])}</h3>
  <p class="uc-desc">{esc(case["description"])}</p>
  <div class="uc-list" role="group" aria-labelledby="uc-{cid}-title">
    <div class="uc-list-head"><p class="uc-list-title" id="uc-{cid}-title">{esc(case["listTitle"])}</p>
      <span class="uc-count" data-count aria-live="polite">{done} of 5 done</span></div>
    <progress class="uc-progress" max="5" value="{done}" aria-hidden="true"></progress>
    <ul class="uc-tasks">{rows}</ul>
  </div>
  {cta}
</li>""")
    return "\n".join(cards)


# Core features (§7.3): one capture per row, each a different screen; claims limited to what the apps do today.
FEATURE_ROWS = (
    ("web-myday", "Plan today, not everything",
     "My Day is your list for today and starts fresh every morning. Planned, Upcoming and Overdue keep everything with "
     "a date in view.",
     ["My Day, Planned, Upcoming and Overdue", "Due dates, times and repeating tasks", "Reminders on your devices"],
     "Hey Genda on the Web (test version), My Day."),
    ("windows-lists", "A list for every part of life",
     "Groceries, trips, the household: lists with emoji and colors, grouped the way you think, with steps for bigger jobs.",
     ["Lists and groups", "Steps with progress", "Tags across lists", "Files on tasks (Personal and Friends & Family)"],
     "Hey Genda for Windows (test version), a list."),
    ("android-lists", "Your lists in your pocket",
     "The same lists on your phone: tick things off in the shop, add an idea on the way, check what is due.",
     ["Quick add from My Day", "Important tasks marked with a star", "Works offline"],
     "Hey Genda for Android (test version), a list."),
)


def feature_rows(config: dict) -> str:
    out = []
    for i, (sid, title, text, points, caption) in enumerate(FEATURE_ROWS):
        if sid not in config["screenshots"]:
            continue
        platform = SCREENSHOT_IDS[sid][0]
        items = "".join(f'<li>{icon("check", "icon", 20)}<span>{esc(p)}</span></li>' for p in points)
        side = " feature-row--flip" if i % 2 else ""
        frame = "device" if platform == "android" else "screen"
        out.append(f"""<div class="feature-row{side}">
  <div class="feature-copy">
    <h3>{esc(title)}</h3>
    <p>{esc(text)}</p>
    <ul class="check-list">{items}</ul>
  </div>
  <figure class="shot" data-shot="{esc(sid)}"><div class="{frame}">{shot_pair(config, sid, SHOT_SIZES[platform])}</div>
    <figcaption class="shot-caption">{esc(caption)}</figcaption></figure>
</div>""")
    out.append(f"""<p class="desktop-extras">{icon("monitor", "icon icon--sm", 18)}<span>The Windows app also includes
  Mail, Calendar, Notes and Contacts as extras. They are not part of the Web and mobile apps.
  <a href="/features/#desktop-extras">Desktop extras</a></span></p>""")
    return "\n".join(out)


MAGIC_EXAMPLE = ("Help me prepare for a week-long summer vacation.",
                 ["Check passports", "Book accommodation", "Plan the airport transfer", "Make a packing list",
                  "Ask a neighbor to water the plants"])


def app_row(title: str, done: bool = False, extra: str = "") -> str:
    tick = icon("check", "icon", 12) if done else ""
    cls = " app-row--done" if done else ""
    return (f'<li class="app-row{cls}"><span class="app-check" aria-hidden="true">{tick}</span>'
            f'<span class="app-row-title">{esc(title)}</span>{extra}</li>')


def magic_lists(config: dict) -> str:
    """Plan for me in three stages with a fixed example prepared in advance (§7.4). No model call from the website."""
    prompt, tasks = MAGIC_EXAMPLE
    suggested = "".join(app_row(t) for t in tasks)
    edited = "".join(app_row(t) for t in tasks[:4]) + app_row("Pay the travel insurance")
    return f"""<section class="section section--alt" id="plan-for-me" aria-labelledby="magic-title">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow eyebrow--icon">{icon("sparkles", "icon icon--sm", 18)} Plan for me</p>
          <h2 id="magic-title">From an idea to a list you can edit.</h2>
          <p class="section-intro">Describe what you want to get done. Plan for me suggests a list; you review it, change
            it and only then save it.</p>
        </div>
        <h3 class="visually-hidden">How Plan for me works, with an example prepared in advance</h3>
        <ol class="stages">
          <li class="stage"><p class="stage-label">Describe your goal</p>
            <div class="app-panel card"><p class="app-panel-title">Plan for me</p>
              <p class="app-field app-field--spaced">“{esc(prompt)}”</p>
              <div class="app-actions"><span class="app-chip app-chip--primary">Suggest a list</span></div></div></li>
          <li class="stage"><p class="stage-label">Review the suggestion</p>
            <div class="app-panel card"><div class="app-panel-head"><p class="app-panel-title">Summer vacation</p>
              <span class="example-tag">Suggested</span></div><ul class="app-rows">{suggested}</ul></div></li>
          <li class="stage"><p class="stage-label">Edit, then save</p>
            <div class="app-panel card"><div class="app-panel-head"><p class="app-panel-title">Summer vacation</p>
              <span class="example-tag">Edited</span></div><ul class="app-rows">{edited}</ul>
              <div class="app-actions"><span class="app-chip">Discard</span><span class="app-chip app-chip--primary">Save list</span></div></div></li>
        </ol>
        <ul class="facts">
          <li class="fact">{icon("users", "icon", 20)}<span><strong>Needs an account.</strong> Included in Personal and
            Friends &amp; Family; each plan has a monthly allowance (final limits to be confirmed).</span></li>
          <li class="fact">{icon("check", "icon", 20)}<span><strong>You decide.</strong> Nothing is added until you save,
            and suggestions can be wrong, so check them.</span></li>
          <li class="fact">{icon("shield", "icon", 20)}<span><strong>Only what you ask.</strong> Your request is sent for the
            suggestion; your other tasks are not. This example was prepared in advance.</span></li>
        </ul>
        <p class="section-more"><a href="/docs/plan-for-me/">How Plan for me works</a></p>
      </div>
    </section>"""


FAMILY_TILES = (("cart", "Shared shopping", "One grocery list the household adds to."),
                ("plane", "Trips", "Bookings with an owner each, packing lists for all."),
                ("cake", "Parties", "Who brings what, and nothing forgotten."),
                ("house", "Household chores", "Weekly jobs, shared fairly."))
PARTY = (("Send the invitations", "AN", True), ("Order the cake", "BO", True), ("Buy decorations", "AN", False),
         ("Make a playlist", "CH", False), ("Clean up on Sunday", "BO", False))


def friends_family(config: dict) -> str:
    """Shared lists exist today (free with an account); the Friends & Family plan is a planned subscription (§7.5)."""
    rows = "".join(app_row(t, d, f'<span class="avatar" title="Assigned">{who}</span>') for t, who, d in PARTY)
    done = sum(1 for _t, _w, d in PARTY if d)
    tiles = "".join(f'<li class="tile card"><span class="tile-icon">{icon(i, "icon", 20)}</span>'
                    f'<div><h3>{esc(t)}</h3><p>{esc(d)}</p></div></li>' for i, t, d in FAMILY_TILES)
    return f"""<section class="section" id="friends-family" aria-labelledby="ff-title">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow">Friends &amp; Family</p>
          <h2 id="ff-title">Plans are better together.</h2>
          <p class="section-intro">Share a list, assign tasks and see progress together. Shared lists work in the test
            versions on Windows, Android and the Web, free with an account.</p>
        </div>
        <div class="ff-layout">
          <figure class="app-panel card ff-example">
            <div class="app-panel-head"><p class="app-panel-title">Weekend party</p><span class="example-tag">Example · shared with 3 people</span></div>
            <p class="example-tag">{done} of {len(PARTY)} done</p>
            <progress class="app-progress" max="{len(PARTY)}" value="{done}" aria-hidden="true"></progress>
            <ul class="app-rows">{rows}</ul>
            <figcaption class="visually-hidden">An example shared list with assigned tasks and progress</figcaption>
          </figure>
          <div>
            <ul class="tiles">{tiles}</ul>
            <p class="fact ff-note">{icon("lock", "icon", 20)}<span><strong>Private accounts, planned
              group plan.</strong> Friends &amp; Family is a planned plan for five people at €25 a year. Everyone keeps a
              private account: paying for the group never gives anyone access to another member's own tasks. Payments are
              not open yet.</span></p>
          </div>
        </div>
      </div>
    </section>"""


SHOWCASE = {
    "windows": ("Windows", "monitor", "At your desk, with keyboard shortcuts.", "Get the Windows app"),
    "web": ("Web", "globe", "In any current browser. Nothing to install.", "Open the Web app"),
    "android": ("Android", "phone", "My Day, Planned and your lists on your phone.", "Get the Android app"),
}


def platform_previews(config: dict) -> str:
    """Three equal cards with platform icons (no repeated screenshots) and one aligned action each (§7.6)."""
    by_id = {p["id"]: p for p in config["platforms"]}
    out = []
    for pid in DOWNLOAD_PLATFORMS:
        p = by_id[pid]
        label, icon_name, benefit, cta_label = SHOWCASE[pid]
        if p["status"] == "available":
            href = p["downloadUrl"] if pid == "web" else f"/downloads/#{pid}"
            attrs = link_attrs(href) if pid == "web" else f'href="{href}"'
            action = (f'<a class="button button--secondary card-action" {attrs} data-platform-cta="{esc(pid)}" '
                      f'data-cta="platform" data-section="platforms">{esc(cta_label)}</a>')
            status = '<span class="status status--available">Test version</span>' if config.get("environment") == "dev" else ""
        else:
            action = f'<span class="status card-action">{STATUS_TEXT[p["status"]]}</span>'
            status = ""
        out.append(f"""<li class="stack-card card" data-preview="{esc(pid)}">
  <h3 class="card-title"><span class="tile-icon">{icon(icon_name, "icon", 22)}</span>{esc(label)}</h3>
  <p class="card-text">{esc(benefit)}</p>
  {status}
  {action}
</li>""")
    return "\n".join(out)


def plan_action(config: dict, plan: dict) -> str:
    """Every plan button leads somewhere that works today: never a checkout or a fake purchase (§7.7, T19)."""
    kind = plan["ctaKind"]
    pid = esc(plan["id"])
    if kind == "sign-in" and login_url(config):
        button = f'<a class="button button--secondary button--block" {link_attrs(login_url(config))} data-cta="plan-sign-in" data-plan="{pid}">Create a free account</a>'
    elif kind == "demo" and demo_url(config):
        button = f'<a class="button button--secondary button--block" {link_attrs(demo_url(config))} data-cta="plan-demo" data-plan="{pid}">Try the demo</a>'
    else:
        button = f'<a class="button button--primary button--block" href="/downloads/" data-cta="plan-get-app" data-plan="{pid}">Get App</a>'
    note = f'<p>{esc(plan["availability"])}</p>' if plan.get("availability") else ""
    return f'<div class="plan-action">{button}{note}</div>'


def euros(text: str) -> float:
    return float(text.lstrip("€").replace(",", "."))


def money(value: float) -> str:
    return f"€{value:.0f}" if value == int(value) else f"€{value:.2f}"


def price_pair_text(plan_id: str) -> str:
    """The compare-table price cell: annual and monthly for paid plans."""
    if plan_id not in PAID_PLAN_IDS:
        return PLAN_PRICES[plan_id]
    return f"{PLAN_PRICES[plan_id]} a year or {PLAN_MONTHLY[plan_id]} a month"


def annual_saving_percent(plan: dict) -> int:
    """Saving of the annual price against twelve monthly payments, from the displayed prices; rounded down, so the
    site never claims more than the real saving (AL1-SPEC-0023 §3.1)."""
    twelve = euros(plan["monthlyPrice"]) * 12
    return int((twelve - euros(plan["price"])) * 100 // twelve)


def price_html(plan: dict) -> str:
    """Annual by default; the monthly variant is revealed by the cadence toggle (main.js). The actual amount billed and
    its frequency are always shown next to a monthly equivalent."""
    if not plan.get("monthlyPrice"):
        period = f'<span class="plan-period">{esc(plan["period"])}</span>' if plan.get("period") else ""
        return f'<p class="plan-price">{esc(plan["price"])}{period}</p>'
    annual, monthly = plan["price"], plan["monthlyPrice"]
    equivalent = money(euros(annual) / 12)
    saving = annual_saving_percent(plan)
    return (f'<div class="plan-prices">'
            f'<p class="plan-price" data-cadence="year">{esc(annual)}<span class="plan-period">per year</span></p>'
            f'<p class="plan-billing" data-cadence="year">{esc(equivalent)} a month, billed {esc(annual)} once a year. '
            f'Save {saving}% against monthly.</p>'
            f'<p class="plan-price" data-cadence="month" hidden>{esc(monthly)}<span class="plan-period">per month</span></p>'
            f'<p class="plan-billing" data-cadence="month" hidden>Billed {esc(monthly)} every month. '
            f'{esc(money(euros(monthly) * 12))} over a year.</p></div>')


def cadence_toggle(config: dict) -> str:
    """Annual / monthly switch for the plan cards. Without JavaScript the annual prices stay visible."""
    paid = [p for p in config["plans"] if p.get("monthlyPrice")]
    saving = min(annual_saving_percent(p) for p in paid) if paid else 0
    return (f'<div class="cadence-toggle" role="group" aria-label="Billing period">'
            f'<button type="button" data-cadence-choice="year" aria-pressed="true">Annual'
            f'<span class="cadence-save">save {saving}%</span></button>'
            f'<button type="button" data-cadence-choice="month" aria-pressed="false">Monthly</button></div>')


def plan_cards(config: dict, heading: str = "h3") -> str:
    """Four equal plan cards: who it is for, what it includes, what it does not, availability and an honest action."""
    out = []
    sub = f"h{int(heading[1]) + 1}"  # the hidden list headings sit one level below the plan name (WCAG heading order)
    for p in config["plans"]:
        inc = "".join(f'<li>{icon("check", "icon", 20)}<span>{esc(x)}</span></li>' for x in p["includes"])
        exc = "".join(f'<li>{icon("close", "icon", 20)}<span>{esc(x)}</span></li>' for x in p.get("excludes", []))
        exc_html = f'<div><{sub} class="visually-hidden">Not included</{sub}><ul class="check-list check-list--no">{exc}</ul></div>' if exc else ""
        featured = " plan--featured" if p.get("featured") else ""
        extra = f'<span class="status">{esc(p["badge"])}</span>' if p.get("badge") else ""
        out.append(f"""<li><article class="plan card{featured}" data-plan="{esc(p["id"])}">
  <{heading} class="plan-name">{esc(p["name"])}{extra}</{heading}>
  {price_html(p)}
  <p class="plan-for">{esc(p["for"])}</p>
  <div class="plan-lists"><div><{sub} class="visually-hidden">Included</{sub}><ul class="check-list">{inc}</ul></div>{exc_html}</div>
  {plan_action(config, p)}
</article></li>""")
    return "\n".join(out)


def price_notice(config: dict) -> str:
    return (f'<p class="price-notice" role="note">{icon("clock", "icon icon--sm", 18)}<span>{esc(config["priceNotice"])}</span></p>')


def retirement_callout() -> str:
    """The homepage's contextual link to the Microsoft To Do retirement guide (AL1-SPEC-0018 §2)."""
    return """<section class="section section--compact" aria-labelledby="todo-retire-title">
      <div class="container"><div class="callout callout--resource">
        <h2 class="callout-title" id="todo-retire-title">Using Microsoft To Do?</h2>
        <p>Microsoft To Do is retiring, also for personal accounts. <a href="/microsoft-to-do-alternatives/" data-cta="resource" data-section="home-retirement">Compare alternatives for personal users</a>.</p>
      </div></div>
    </section>"""


def articles_preview(articles: list[dict]) -> str:
    """Up to three published articles, newest first (§7.8). Articles still in review are never promoted here."""
    published = [a for a in articles if a["status"] == "published"][:3]
    if not published:
        if not articles:
            return ""
        return """<section class="section section--compact" id="articles" aria-labelledby="articles-title">
      <div class="container"><div class="section-head">
        <h2 id="articles-title">Ideas for everyday planning</h2>
        <p class="section-intro">Short guides on lists, routines and getting things done.</p></div>
        <p class="section-more"><a href="/articles/">Browse the articles</a></p></div></section>"""
    cards = "".join(f"""<li><article class="article-card card" data-article="{esc(a["slug"])}">
  <p class="article-meta">{esc(sitegen.ARTICLE_CATEGORIES[a["category"]])} · <time datetime="{a["published"].isoformat()}">{human_date(a["published"])}</time></p>
  <h3 class="article-title"><a href="/articles/{esc(a["slug"])}/">{esc(a["title"])}</a></h3>
  <p class="article-excerpt">{esc(a["description"])}</p>
</article></li>""" for a in published)
    return f"""<section class="section" id="articles" aria-labelledby="articles-title">
      <div class="container">
        <div class="section-head">
          <h2 id="articles-title">Ideas for everyday planning</h2>
          <p class="section-intro">Short guides on lists, routines and getting things done.</p>
        </div>
        <ul class="card-grid card-grid--3">{cards}</ul>
        <p class="section-more"><a href="/articles/">Browse all articles</a></p>
      </div>
    </section>"""


def accordion(items: list[tuple[str, str]], prefix: str) -> str:
    """FAQ accordion: real buttons with aria-expanded controlling a region; without JavaScript every answer is open."""
    out = []
    for i, (question, answer) in enumerate(items):
        qid = f"{prefix}-{i + 1}"
        out.append(f"""<div class="acc-item"><h3><button class="acc-button" type="button" aria-expanded="false" aria-controls="{qid}-panel" id="{qid}-button">
  <span>{esc(question)}</span><span class="acc-sign" aria-hidden="true"></span></button></h3>
  <section class="acc-panel" id="{qid}-panel" aria-labelledby="{qid}-button" hidden>{answer}</section></div>""")
    return f'<div class="accordion" data-accordion>{"".join(out)}</div>'


FAQ_HOME = ("Do I need an account?", "Does Hey Genda work offline?", "What do the plans cost?", "What is Plan for me?",
            "Can I share lists?", "Which devices can I use?")


def faq_items(pages: dict, keep: tuple[str, ...] | None = None) -> list[tuple[str, str]]:
    faq = pages["faq"]
    items = []
    for _level, hid, title in faq["headings"]:
        if keep is None or title in keep:
            answer = faq["html"].split(f'id="{hid}">', 1)[1].split("</h2>", 1)[1].split("<h2", 1)[0]
            items.append((title, answer.strip()))
    return items


def faq_preview(pages: dict) -> str:
    return accordion(faq_items(pages, FAQ_HOME), "faq")


# ---------------------------------------------------------------------------------------------------------------
# Chrome: header, footer, banners, analytics
# ---------------------------------------------------------------------------------------------------------------

# The to-do discovery pages (AL1-SPEC-0018), in the footer's Resources group and the articles index.
RESOURCE_NAV = (("microsoft-to-do-alternatives", "Microsoft To Do alternatives"), ("best-todo-apps", "Best to-do apps"),
                ("new-todo-apps", "New to-do apps"), ("open-source-todo-apps", "Open-source to-do apps"))


def footer_groups(config: dict) -> str:
    links = config["links"]
    product = [("/features/", "Features"), ("/pricing/", "Plans & Pricing"), ("/downloads/", "Downloads"),
               ("/demo/", "Try the demo"), ("/whats-new/", "What's new")]
    resources = [("/articles/", "Articles"), ("/templates/", "Task templates"), ("/getting-started/", "Getting started"),
                 ("/docs/", "Documentation"), ("/faq/", "FAQ")] + [(f"/{slug}/", label) for slug, label in RESOURCE_NAV]
    company = [("/about/", "About Hey Genda")]
    if links["contact"]:
        company.append((links["contact"], "Contact"))
    company.append(("/feedback/", "Feedback"))
    # Compact Legal column on every public page (AL1-SPEC-0023 §11.2); links appear once the pages are published.
    legal = [(links[key], label) for key, label in (("legal", "Legal notice"), ("privacy", "Privacy policy"),
                                                    ("terms", "Terms of service"), ("cookies", "Cookie policy"))
             if links.get(key)]
    groups = [("product", "Product", product), ("resources", "Resources", resources), ("company", "Company", company)]
    if legal:
        groups.append(("legal", "Legal", legal))
    out = []
    for gid, title, items in groups:
        lis = "".join(f'<li><a {link_attrs(url)}>{esc(label)}</a></li>' for url, label in items)
        out.append(f'<nav class="footer-group" aria-labelledby="footer-{gid}"><h2 class="footer-title" id="footer-{gid}">'
                   f'{title}</h2><ul>{lis}</ul></nav>')
    return "\n      ".join(out)


THEME_SWITCH = (("system", "monitor", "Use the system theme"), ("light", "sun", "Light theme"), ("dark", "moon", "Dark theme"))


def theme_switch(where: str) -> str:
    """Compact System / Light / Dark selector (THEME-GUIDELINES). main.js marks the current choice; without
    JavaScript it is hidden and the operating system's theme applies."""
    buttons = "".join(f'<button type="button" data-theme-choice="{value}" aria-pressed="false" aria-label="{label}" '
                      f'title="{label}">{icon(ico, "icon", 18)}</button>' for value, ico, label in THEME_SWITCH)
    return f'<div class="theme-switch" role="group" aria-label="Theme" data-theme-switch="{where}">{buttons}</div>'


def chrome(config: dict, page: str, year: int) -> dict[str, str]:
    """The shared header and footer for every public page."""
    home = page == "home"
    current = {k: (' aria-current="page"' if page == k else "") for k in ("features", "pricing", "downloads")}
    values = {
        "BRAND_HREF": "#top" if home else "/",
        "BRAND_FOOTER_LABEL": "Hey Genda, back to top" if home else "Hey Genda home",
        "CURRENT_FEATURES": current["features"],
        "CURRENT_PRICING": current["pricing"],
        "CURRENT_DOWNLOADS": current["downloads"],
        "THEME_SWITCH": theme_switch("header"),
        "THEME_SWITCH_MENU": theme_switch("menu"),
        "AUTH_DESKTOP": auth_links(config, "header"),
        "AUTH_MENU": auth_links(config, "menu"),
        "FOOTER_GROUPS": footer_groups(config),
        "COOKIE_SETTINGS": cookie_settings(config),
        "ENV_NOTE": env_note(config),
        "YEAR": str(year),
        "COPYRIGHT_OWNER": f'{esc(config["operatorName"])} · Hey Genda' if config.get("operatorName") else "Hey Genda",
        "ICON_MENU": icon("menu"),
        "ICON_CLOSE": icon("close"),
    }
    return {"HEADER": fill((PARTIALS / "header.html").read_text(encoding="utf-8"), values).strip(),
            "FOOTER": fill((PARTIALS / "footer.html").read_text(encoding="utf-8"), values).strip()}


def token_css() -> str:
    """Custom properties for both themes, generated from the pinned design tokens (never typed by hand).

    The theme script in <head> sets data-theme to light or dark before the first paint; without JavaScript the
    operating system's preference applies (THEME-GUIDELINES)."""
    tokens = design_tokens()["colors"]

    def block(theme: str) -> str:
        lines = [f"--{name}: {value[theme]};" for name, value in tokens["color"].items()]
        lines += [f"--shadow-{name}: {value[theme]};" for name, value in tokens["shadow"].items()]
        for name, value in tokens["category"].items():
            if name.startswith("$"):
                continue
            lines += [f"--cat-{name}-fill: {value[theme]['fill']};", f"--cat-{name}-strong: {value[theme]['strong']};"]
        lines.append(f"color-scheme: {theme};")
        return " ".join(lines)

    cats = " ".join(f".uc--{n} {{ --cat-fill: var(--cat-{n}-fill); --cat-strong: var(--cat-{n}-strong); }}"
                    for n in tokens["category"] if not n.startswith("$"))
    return (f"/* design system {design_version()} (generated by build.py from design/tokens/colors.json) */\n"
            f":root, [data-theme=\"light\"] {{ {block('light')} }}\n"
            f"[data-theme=\"dark\"] {{ {block('dark')} }}\n"
            f"@media (prefers-color-scheme: dark) {{ html:not([data-theme]) {{ {block('dark')} }} }}\n{cats}\n")


def fingerprint(src: Path, out_dir: Path, prefix: str = "") -> str:
    data = prefix.encode("utf-8") + src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()[:10]
    name = f"{src.stem}.{digest}{src.suffix}"
    (out_dir / "assets").mkdir(parents=True, exist_ok=True)
    (out_dir / "assets" / name).write_bytes(data)
    return f"/assets/{name}"


def analytics_tags(config: dict, out_dir: Path) -> str:
    """The consent script (Consent Mode v2 defaults, then GTM only after the visitor accepts).

    Empty when no container id is configured: no banner, no Google code at all.
    """
    gtm = config.get("gtmId")
    if not gtm:
        return ""
    src = fingerprint(STATIC / "consent.js", out_dir)
    return f'<script src="{src}" data-gtm-id="{esc(gtm)}"></script>'


def visits_tag(config: dict, out_dir: Path) -> str:
    """Cookieless visit counts (D-031): every visitor, no consent needed, nothing stored on the device. Empty without
    visitsUrl."""
    url = config.get("visitsUrl")
    if not url:
        return ""
    src = fingerprint(STATIC / "visits.js", out_dir)
    return f'<script src="{src}" data-endpoint="{esc(url)}" defer></script>'


def consent_banner(config: dict) -> str:
    """Small, non-blocking banner. Accept and Decline look the same: refusing is as easy as agreeing."""
    if not config.get("gtmId"):
        return ""
    privacy = config["links"]["privacy"]
    more = f' <a {link_attrs(privacy)}>Privacy</a>' if privacy else ""
    return f"""<section class="consent" id="consent" aria-label="Cookie consent" hidden>
    <p class="consent-text">We use analytics cookies only if you agree.{more}</p>
    <div class="consent-actions">
      <button class="consent-btn" type="button" data-consent="denied">Decline</button>
      <button class="consent-btn" type="button" data-consent="granted">Accept</button>
    </div>
  </section>"""


def cookie_settings(config: dict) -> str:
    """Footer control to change the choice later (shown by consent.js; hidden without JavaScript)."""
    if not config.get("gtmId"):
        return ""
    return '<button class="footer-button" type="button" data-consent-settings hidden>Cookie settings</button>'


def env_note(config: dict) -> str:
    """Dev only: a small footer link to the test-version details (the top banner was removed, AL1-SPEC-0026 §2)."""
    if config.get("environment") != "dev":
        return ""
    return '<p class="footer-env"><a href="/test-information/">Test version: about this site</a></p>'


def robots_meta(config: dict) -> str:
    return '<meta name="robots" content="noindex, nofollow">' if config.get("noindex") else ""


def page_values(config: dict, assets: dict, year: int, page: str) -> dict[str, str]:
    values = {
        "ANALYTICS": assets["analytics"],
        "SITE_URL": esc(config["siteUrl"]),
        "CSS": assets["css"],
        "JS": assets["js"],
        "YEAR": str(year),
        "ROBOTS_META": robots_meta(config),
        "CONSENT_BANNER": consent_banner(config),
        **chrome(config, page, year),
    }
    values.update({f"ICON_{name.upper()}": icon(name) for name in ICONS})
    return values


def breadcrumbs(trail: list[tuple[str, str]]) -> str:
    """Visible breadcrumbs on nested pages ([(label, url), ...]; the last item is the current page)."""
    if len(trail) < 2:
        return ""
    parts = []
    for i, (label, url) in enumerate(trail):
        if i == len(trail) - 1:
            parts.append(f'<li><span aria-current="page">{esc(label)}</span></li>')
        else:
            parts.append(f'<li><a href="{esc(url)}">{esc(label)}</a></li>')
    return f'<nav class="breadcrumbs container" aria-label="Breadcrumb"><ol>{"".join(parts)}</ol></nav>'


def breadcrumb_ld(config: dict, trail: list[tuple[str, str]]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": label,
                                 "item": config["siteUrl"] + url} for i, (label, url) in enumerate(trail)]}


def json_ld_text(data: dict) -> str:
    """JSON for a script element: '</' is escaped so the data cannot close the element."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def shell(config: dict, assets: dict, year: int, *, path: str, title: str, description: str, body: str, page: str,
          trail: list[tuple[str, str]] | None = None, og_type: str = "website", json_ld: list[dict] | None = None,
          page_class: str = "", suffix: bool = True) -> str:
    trail = trail or []
    ld = list(json_ld or [])
    if len(trail) >= 2:
        ld.append(breadcrumb_ld(config, trail))
    ld_html = "".join('<script type="application/ld+json">' + json_ld_text(x) + "</script>" for x in ld)
    values = page_values(config, assets, year, page)
    values.update({
        "TITLE": esc(f"{title} | Hey Genda" if suffix else title), "OG_TITLE": esc(title), "DESCRIPTION": esc(description),
        "PATH": esc(path), "OG_TYPE": og_type, "JSON_LD": ld_html, "BREADCRUMBS": breadcrumbs(trail),
        "BODY": body, "PAGE_ID": esc(page), "PAGE_CLASS": esc(("page " + page_class).strip()),
    })
    return tidy(fill(PAGE_TEMPLATE.read_text(encoding="utf-8"), values))


def page_head(eyebrow: str, title: str, intro: str = "") -> str:
    eb = f'<p class="eyebrow">{esc(eyebrow)}</p>' if eyebrow else ""
    lead = f'<p class="section-intro">{intro}</p>' if intro else ""
    return f'<header class="page-head container">{eb}<h1>{esc(title)}</h1>{lead}</header>'


def toc(headings: list[tuple[int, str, str]]) -> str:
    items = [h for h in headings if h[0] == 2]
    if len(items) < 4:
        return ""
    lis = "".join(f'<li><a href="#{esc(hid)}">{esc(t)}</a></li>' for _l, hid, t in items)
    return f'<nav class="toc" aria-labelledby="toc-title"><h2 class="toc-title" id="toc-title">On this page</h2><ol>{lis}</ol></nav>'


# ---------------------------------------------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------------------------------------------

def check_publisher_prices(records: dict) -> None:
    """The comparison pages describe Hey Genda's own paid plan: its price must be the billing catalog's (D-026)."""
    names = {"Personal (planned)": "personal", "Friends & Family (planned)": "family"}
    for tool in records["tools"].values():
        if not tool.get("publisher"):
            continue
        for paid in tool["paid"]:
            plan = names.get(paid["plan"])
            if plan is None:
                raise ConfigError(f"tools.json {tool['id']}: unknown own plan {paid['plan']!r}")
            yearly = paid["period"].split(",")[0] == "year"
            if paid["currency"] != "EUR" or f"€{paid['price']}" != PLAN_PRICES[plan] or not yearly:
                raise ConfigError(f"tools.json {tool['id']}: {paid['plan']} must be {PLAN_PRICES[plan]} per year "
                                  "(config/billing-catalog.json)")
            monthly = PLAN_MONTHLY[plan]
            if monthly not in paid["period"]:
                raise ConfigError(f"tools.json {tool['id']}: {paid['plan']} must also name the monthly {monthly}")


def render_home(config: dict, assets: dict, year: int, pages: dict, articles: list[dict]) -> str:
    values = page_values(config, assets, year, "home")
    values.update({
        "DEMO_CTA_HERO": demo_cta(config, "hero"),
        "DEMO_CTA_FINAL": demo_cta(config, "final"),
        "HERO_LEDE": esc(hero_lede(config)),
        "HERO_NOTE": hero_note(config),
        "HERO_SHOT": hero_shot(config),
        "BENEFITS": benefits_html(),
        "PLATFORM_PREVIEWS": platform_previews(config),
        "UC_COUNT": str(len(config["useCases"])),
        "USE_CASES": use_cases_html(config),
        "FEATURE_ROWS": feature_rows(config),
        "MAGIC_LISTS": magic_lists(config),
        "FRIENDS_FAMILY": friends_family(config),
        "PLAN_CARDS": plan_cards(config),
        "CADENCE_TOGGLE": cadence_toggle(config),
        "PRICE_NOTICE": price_notice(config),
        "ARTICLES": articles_preview(articles),
        "RETIREMENT_CALLOUT": retirement_callout(),
        "FAQ_PREVIEW": faq_preview(pages),
    })
    return tidy(fill(TEMPLATE.read_text(encoding="utf-8"), values))


DOWNLOAD_COPY = {
    "windows": ("Download for Windows", "Your tasks on your PC. Mail, Calendar, Notes and Contacts come along as extras."),
    "web": ("Open Web App", "No installation. Your lists in any browser, wherever you are."),
    "android": ("Get Android App", "My Day, Planned and your lists on your phone."),
}
DOWNLOAD_FACTS = {
    "windows": "Windows 10 (version 2004 or later) or Windows 11, 64-bit. Installs for your user; no administrator rights.",
    "web": "A current browser. Tasks are kept in the browser on this device until you sign in and sync.",
    "android": "Android 10 or newer. Installed from the APK file.",
}


def platforms_html(config: dict, ids: tuple[str, ...] = DOWNLOAD_PLATFORMS) -> str:
    """Downloads page cards in six aligned rows (title, text, facts, status, action, links); each is the target of its
    own deep link (/downloads/#windows). Only verified destinations get an action; the rest show their status."""
    by_id = {p["id"]: p for p in config["platforms"]}
    demo = demo_url(config)
    cards = []
    for pid in ids:
        p = by_id[pid]
        status = p["status"]
        action_label, benefit = DOWNLOAD_COPY[pid]
        facts = [f"<li>{esc(DOWNLOAD_FACTS[pid])}</li>"]
        if p.get("note"):
            facts.append(f"<li>{esc(p['note'])}</li>")
        links = []
        if pid == "web" and status == "available" and demo:
            links.append(f'<a {link_attrs(demo)} data-acquire="web" data-action="demo" data-cta="demo" data-section="downloads">'
                         f'{esc(config["demo"].get("label", "Try the demo"))}</a>')
        if status == "available" and p.get("releaseUrl"):
            links.append(f'<a {link_attrs(p["releaseUrl"])}>Release notes</a>')
        if status == "available" and p.get("checksumUrl"):
            links.append(f'<a {link_attrs(p["checksumUrl"])}>SHA-256 checksum</a>')
        if status == "available":
            kind = "web" if pid == "web" else "download"
            action = (f'<a class="button button--primary button--block" {link_attrs(p["downloadUrl"])} data-acquire="{esc(pid)}" '
                      f'data-action="{kind}" data-cta="download" data-section="downloads" data-testid="download-primary-action">'
                      f'{esc(action_label)}</a>')
        else:
            action = f'<span class="status">{STATUS_TEXT[status]}</span>'
        channel = f'<p class="download-channel">{esc(p["channel"])}</p>' if p.get("channel") else ""
        cards.append(f"""<li class="download-card card" id="{esc(pid)}" data-platform="{esc(pid)}" data-status="{esc(status)}">
  <div class="download-head"><h2 class="card-title"><span class="tile-icon">{icon(PLATFORM_ICON[pid], "icon", 24)}</span>{esc(p["label"])}</h2></div>
  <p class="download-text">{esc(benefit)}</p>
  <ul class="download-facts">{"".join(facts)}</ul>
  <div class="download-meta">{channel}<span class="download-suggested" hidden>Suggested for this device</span></div>
  <div class="download-actions">{action}</div>
  <p class="download-links">{" · ".join(links)}</p>
</li>""")
    return "\n".join(cards)


def render_downloads(config: dict, assets: dict, year: int) -> str:
    dev = config.get("environment") == "dev"
    warning = ('<p class="callout" role="note"><strong>These are test versions.</strong> The Windows installer is not '
               'code-signed yet, so Windows may ask you to confirm; Android asks you to allow installing from your browser. '
               'Download only from this page and compare the SHA-256 checksum. Never turn off your security software.</p>'
               if dev else "")
    planned = ('<ul class="platform-planned"><li><span class="platform-icon">' + icon("laptop", "icon", 20) +
               '</span><span><strong>Mac</strong> In development. No download yet.</span></li><li><span class="platform-icon">'
               + icon("phone", "icon", 20) + '</span><span><strong>iPhone</strong> In development. No download yet.</span></li></ul>')
    body = f"""{page_head("Downloads", "Your plans. On every device.", "Choose how you want to use Hey Genda.")}
    <section class="section section--flush" aria-label="Platforms">
      <div class="container">
        {warning}
        <ul class="download-grid">
          {platforms_html(config)}
        </ul>
        {planned}
        <p class="fine-print">{icon("lock", "icon icon--sm", 18)} Each device keeps its own tasks. Sync between devices is part of the paid plans.</p>
      </div>
    </section>"""
    return shell(config, assets, year, path="/downloads/", title="Download Hey Genda for Windows and Android",
                 description="Get Hey Genda for Windows and Android, or open it in your browser.", body=body,
                 page="downloads", trail=[("Home", "/"), ("Downloads", "/downloads/")], page_class="downloads-page")


AVAIL_TEXT = {"available": "Available", "partial": "Partly", "planned": "Planned", "unavailable": "—",
              "blocked": "Blocked", "not-offered": "—"}
FEATURE_GROUPS = (("todo", "To-do", "The heart of Hey Genda, on every platform."),
                  ("account", "With an account", "Sign in for sync, Plan for me and shared lists."),
                  ("desktop-extras", "Desktop extras", "Included in the Windows app for people who want everything in one window. Not part of the mobile and Web apps."))


def render_features(config: dict, assets: dict, year: int, more: dict[str, str] | None = None) -> str:
    """more: feature id -> path of its own page, when that page is built in this variant."""
    more = more or {}
    plats = (("windows", "Windows"), ("android", "Android"), ("web", "Web"), ("macos", "Mac"), ("ios", "iPhone"))
    sections = []
    for gid, title, intro in FEATURE_GROUPS:
        key = "desktop" if gid == "desktop-extras" else gid
        rows = []
        for f in (x for x in config["features"] if x["group"] == key):
            cells = "".join(f'<td class="avail avail--{f["platforms"][p]}">{AVAIL_TEXT[f["platforms"][p]]}</td>' for p, _ in plats)
            note = f'<span class="feature-note">{esc(f["note"])}</span>' if f.get("note") else ""
            if f["id"] in more:
                note += f'<span class="feature-note"><a href="{esc(more[f["id"]])}">More about shared lists</a></span>'
            rows.append(f'<tr id="feature-{esc(f["id"])}"><th scope="row"><strong>{esc(f["name"])}</strong>'
                        f'<span class="feature-summary">{esc(f["summary"])}</span>{note}</th>{cells}</tr>')
        head = "".join(f'<th scope="col">{label}</th>' for _p, label in plats)
        sections.append(f"""<section class="section section--compact" id="{gid}" aria-labelledby="{gid}-title">
      <div class="container">
        <h2 id="{gid}-title">{esc(title)}</h2>
        <p class="section-intro section-intro--left">{esc(intro)}</p>
        <div class="table-wrap"><table class="availability">
          <thead><tr><th scope="col">Feature</th>{head}</tr></thead>
          <tbody>{"".join(rows)}</tbody>
        </table></div>
      </div>
    </section>""")
    legend = ('<p class="legend"><strong>Available</strong> in the versions you can install or open today (test versions). '
              '<strong>Partly</strong>: with the limit noted. <strong>Planned</strong>: being built or tested, not yet '
              'available to install. <strong>Blocked</strong>: waiting for a decision. Mac and iPhone apps are in development.</p>')
    body = (page_head("Features", "Everything for your everyday tasks",
                      "What Hey Genda does, and on which platforms it works today.")
            + f'<div class="container">{legend}</div>' + "\n".join(sections))
    return shell(config, assets, year, path="/features/", title="Features",
                 description="My Day, lists, repeating tasks, reminders, tags and Plan for me, with availability per platform.",
                 body=body, page="features", trail=[("Home", "/"), ("Features", "/features/")])


ENT_CLASS = {"yes": "ent-yes", "no": "ent-no", "partial": "ent-planned", "tbc": "ent-planned"}


def render_pricing(config: dict, assets: dict, year: int) -> str:
    ent = config["entitlements"]
    head = "".join(f'<th scope="col">{esc(p["name"])}</th>' for p in config["plans"])
    rows = "".join(f'<tr id="compare-{esc(r["id"])}"><th scope="row">{esc(r["label"])}</th>'
                   + "".join(f'<td class="{ENT_CLASS[st]}">{esc(text)}</td>' for st, text in r["cells"]) + "</tr>"
                   for r in ent["rows"])
    body = f"""{page_head("Plans & Pricing", "Plan your day. See your month. Get things done together.",
                          "Four simple plans. Pay monthly or yearly; prices include VAT.")}
    <section class="section section--flush" aria-label="Plans">
      <div class="container">
        {cadence_toggle(config)}
        <ul class="card-grid card-grid--4 plans">{plan_cards(config, "h2")}</ul>
        {price_notice(config)}
      </div>
    </section>
    <section class="section section--compact" aria-labelledby="compare-title">
      <div class="container">
        <h2 id="compare-title" class="section-title">Compare plans</h2>
        <div class="table-wrap"><table class="compare">
          <thead><tr><th scope="col">What you get</th>{head}</tr></thead>
          <tbody>{rows}</tbody>
        </table></div>
        <p class="fine-print">"To be confirmed" means the amount is not final yet. Desktop extras (Mail, Calendar, Notes,
          Contacts) are free in the Windows app on every plan. Paying for Friends &amp; Family never gives anyone access to
          another member's own tasks.</p>
        <h2 class="subhead">Without an account or with a free one?</h2>
        <p class="prose-p">Without an account, Hey Genda keeps your tasks on the device you use; nothing is sent anywhere.
          A free account (sign in with an email code, no password) adds shared lists with family and friends. Your own
          tasks still stay on each device until you choose a plan with sync.</p>
        <h2 class="subhead">Cancelling and your data</h2>
        <p class="prose-p">Everything on your devices stays there and keeps working whatever your plan. When a paid plan
          ends, your synced data first stays fully usable for a short grace period, then becomes read-only so you can
          export it. The exact periods will be part of the terms when payments open. See the <a href="/faq/">FAQ</a>.</p>
      </div>
    </section>"""
    return shell(config, assets, year, path="/pricing/", title="Plans and pricing",
                 description="Unregistered and Free at €0, Personal at €5 a month or €30 a year, Friends & Family at €10 a month or €60 a year for five people.",
                 body=body, page="pricing", trail=[("Home", "/"), ("Plans & Pricing", "/pricing/")])


def template_card(config: dict, t: dict, detail: bool = False, article_id: str = "", level: str = "h3") -> str:
    cat = sitegen.TEMPLATE_CATEGORIES[t["category"]]
    tasks = []
    for task in t["tasks"]:
        subs = "".join(f"<li>{esc(s)}</li>" for s in task.get("subtasks", []))
        subs_html = f'<ul class="tpl-subtasks">{subs}</ul>' if subs else ""
        tasks.append(f'<li><label class="uc-task"><input type="checkbox"><span class="uc-box" aria-hidden="true">'
                     f'{icon("check", "uc-tick", 14)}</span><span class="uc-task-title">{esc(task["title"])}</span></label>{subs_html}</li>')
    scenario = t.get("demoScenario")
    url = scenario_url(config, scenario) if scenario else ""
    # The Web app previews the template and adds it as a new private list only after confirmation (heygenda-web
    # src/ui/TemplateImport.tsx); no AI and nothing shared.
    app = config.get("webAppUrl", "")
    # ?from=<article id>: the Web app remembers which article it came from, only with usage statistics on (§11).
    add_url = (f"{app.rstrip('/')}/todo/template/{t['id']}" + (f"?from={article_id}" if article_id else "")) if app else ""
    article_attr = f' data-template-article="{esc(article_id)}"' if article_id else ""
    add = (f'<a class="button button--primary button--sm" {link_attrs(add_url)} data-template-import="{esc(t["id"])}"{article_attr}>'
           f'Add to Hey Genda</a>') if add_url else ""
    use = (f'<a class="button button--secondary button--sm" {link_attrs(url)} data-cta="template-use" data-template="{esc(t["id"])}">'
           f'Try it in the demo</a>') if url else ""
    copy = (f'<button class="button button--secondary button--sm" type="button" data-copy-template="{esc(t["id"])}" hidden>'
            f'{icon("copy", "icon icon--sm", 16)}Copy checklist</button>')
    reset = '<button class="button button--ghost button--sm" type="button" data-template-reset hidden>Reset</button>'
    review = ' <span class="badge badge--review">In review</span>' if t.get("status") == "review" else ""
    title_tag = "h1" if detail else level
    title = esc(t["title"]) if detail else f'<a href="/templates/{esc(t["id"])}/">{esc(t["title"])}</a>'
    plain = esc("\n".join(["- [ ] " + x["title"] for x in t["tasks"]]))
    return f"""<article class="tpl-card" data-template-card="{esc(t["id"])}" data-category="{esc(t["category"])}" data-search="{esc((t["title"] + " " + t["description"] + " " + cat + " " + " ".join(x["title"] for x in t["tasks"])).lower())}">
  <p class="tpl-category">{esc(cat)}{review}</p>
  <{title_tag} class="tpl-title">{title}</{title_tag}>
  <p class="tpl-desc">{esc(t["description"])}</p>
  <details class="tpl-preview"{" open" if detail or article_id else ""}><summary>Preview {len(t["tasks"])} tasks</summary>
    <ul class="uc-tasks tpl-tasks">{"".join(tasks)}</ul>
  </details>
  <div class="tpl-actions">{add}{use}{copy}{reset}</div>
  <pre class="visually-hidden" data-template-text>{plain}</pre>
</article>"""


def render_templates(config: dict, assets: dict, year: int) -> list[tuple[str, str]]:
    cats = sorted({t["category"] for t in config["templates"]}, key=list(sitegen.TEMPLATE_CATEGORIES).index)
    chips = "".join(f'<button class="chip" type="button" data-filter="{esc(c)}" aria-pressed="false">'
                    f'{esc(sitegen.TEMPLATE_CATEGORIES[c])}</button>' for c in cats)
    cards = "".join(f"<li>{template_card(config, t, level='h2')}</li>" for t in config["templates"])
    ideas_link = (f' Prefer to describe your own plan? <a href="{IDEAS_PATH}">See the Plan for me ideas</a>.'
                  if ideas_built(config) else "")
    fallback = ("Add a template to Hey Genda as a new list that only you can see: you check the tasks and confirm first. "
                "You can also try some in the demo, or copy the checklist. Nothing is added without your confirmation.")
    body = f"""{page_head("Resources", "Task templates", "Ready-made checklists for everyday plans. Preview them, tick a few tasks, and use them as a starting point.")}
    <section class="section section--flush" aria-label="Templates">
      <div class="container">
        <div class="filter-bar" hidden data-template-filters>
          <label class="search-field">{icon("search", "icon icon--sm", 18)}<span class="visually-hidden">Search templates</span>
            <input type="search" placeholder="Search templates" data-template-search></label>
          <div class="chips" role="group" aria-label="Filter by category"><button class="chip" type="button" data-filter="" aria-pressed="true">All</button>{chips}</div>
        </div>
        <p class="results-count" aria-live="polite" data-template-count></p>
        <ul class="tpl-grid">{cards}</ul>
        <p class="fine-print">{esc(fallback)}{ideas_link}</p>
      </div>
    </section>"""
    pages = [("/templates/", shell(config, assets, year, path="/templates/", title="Task templates",
                                   description="Free checklists for groceries, trips, chores, parties, study and more.",
                                   body=body, page="templates", trail=[("Home", "/"), ("Task templates", "/templates/")]))]
    for t in config["templates"]:
        path = f"/templates/{t['id']}/"
        body = f"""<div class="container container--narrow tpl-detail">{template_card(config, t, detail=True)}
        <p class="fine-print">{esc(fallback)}</p></div>"""
        pages.append((path, shell(config, assets, year, path=path, title=f"{t['title']} checklist", description=t["description"],
                                  body=body, page="templates",
                                  trail=[("Home", "/"), ("Task templates", "/templates/"), (t["title"], path)])))
    return pages


# The prompt library. Its old address (/magic-list/ideas/) answers with a 301 from nginx: the user-facing name is "Plan
# for me" (owner decision 2026-12-06, GAP-102). Analytics event names such as magic_list_cta_click stay as they are.
IDEAS_PATH = "/plan-for-me/ideas/"
IDEAS_OLD_PATHS = ("/magic-list/ideas/", "/magic-list/")


def ideas_built(config: dict) -> bool:
    """The prompt library is on DEV and local builds only until the owner approves publication (AL1-SPEC-0021)."""
    return config.get("environment") != "prod"
IDEAS_NOTE = "Example prepared in advance. Your results may differ."


def prompt_card(config: dict, p: dict, articles: list[dict], in_article: str = "") -> str:
    """One Plan for me prompt (AL1-SPEC-0021 §6): the exact text to copy, an example result prepared in advance, and a
    way into the app. Opening the page or the app never generates anything; the visitor pastes and asks."""
    cat = sitegen.PROMPT_CATEGORIES[p["category"]]
    by_id = {a["id"]: a for a in articles}
    templates = {t["id"]: t for t in config["templates"]}
    links = []
    article = by_id.get(p.get("articleId", ""))
    if article and article["slug"] != in_article:
        links.append(f'<a href="/articles/{esc(article["slug"])}/">Read the guide: {esc(article["title"])}</a>')
    if p.get("templateId"):
        links.append(f'<a href="/templates/{esc(p["templateId"])}/">Template: {esc(templates[p["templateId"]]["title"])}</a>')
    links_html = f'<ul class="prompt-links">{"".join(f"<li>{x}</li>" for x in links)}</ul>' if links else ""
    article_id = by_id[p["articleId"]]["id"] if article else ""
    # The Web app opens Plan for me with this allow-listed id's text filled in (heygenda-web src/domain/promptIdeas.ts);
    # it never generates on opening, and sign-in returns to the same idea.
    app = config.get("webAppUrl", "")
    host = next((a["id"] for a in articles if a["slug"] == in_article), "") if in_article else ""
    url = (f"{app.rstrip('/')}/todo/plan/{p['id']}" + (f"?from={host}" if host else "")) if app else ""
    cta = (f'<a class="button button--primary button--sm" {link_attrs(url)} data-prompt-cta>Open in Plan for me</a>') if url else ""
    hint = ('<p class="prompt-hint">Opens <strong>Plan for me</strong> in Hey Genda with this prompt filled in. Change the '
            'details, then ask: nothing is generated until you do, and nothing is saved until you choose.</p>') if url and in_article else ""
    sample = "".join(f"<li>{esc(s)}</li>" for s in p["sample"])
    head = (f'<p class="prompt-label">{icon("sparkles", "icon icon--sm", 16)} Try it with Plan for me</p>' if in_article
            else f'<p class="tpl-category">{esc(cat)}</p><h2 class="tpl-title">{esc(p["title"])}</h2>')
    search = (p["title"] + " " + p["text"] + " " + cat + " " + " ".join(p["sample"])).lower()
    return f"""<article class="tpl-card prompt-card" data-prompt-card="{esc(p["id"])}" data-prompt-article="{esc(article_id)}" data-category="{esc(p["category"])}" data-search="{esc(search)}">
  {head}
  <blockquote class="prompt-text"><p data-prompt-text>{esc(p["text"])}</p></blockquote>
  <div class="tpl-actions"><button class="button button--secondary button--sm" type="button" data-copy-prompt hidden>{icon("copy", "icon icon--sm", 16)}Copy prompt</button>{cta}</div>
  <p class="prompt-status" role="status" aria-live="polite" data-prompt-status></p>
  {hint}
  <details class="tpl-preview"{" open" if in_article else ""}><summary>Example result</summary>
    <p class="prompt-example-note">{IDEAS_NOTE}</p>
    <p class="prompt-sample-title">{esc(p["sampleTitle"])}</p>
    <ul class="prompt-sample">{sample}</ul>
  </details>
  {links_html}
</article>"""


REAL_NOTE = "Example from Hey Genda; your results may differ."
ARTICLE_SHOT_SIZES = "(min-width: 900px) 820px, 92vw"


def article_hero(real: dict | None) -> str:
    """§4 item 1: the article's hero is the list Plan for me really made from the article's prompt (real capture)."""
    if not real:
        return ""
    shot = real["shots"]["list"]
    return (f'<figure class="shot article-shot article-hero" data-shot="plan-list"><div class="screen">'
            f'{shot_pictures(shot, ARTICLE_SHOT_SIZES)}</div>'
            f'<figcaption class="shot-caption">The list Plan for me made from the prompt in this guide, saved in the Web '
            f'app. {REAL_NOTE}</figcaption></figure>')


def article_steps(real: dict | None) -> str:
    """§9: the prompt entered in Plan for me and the plan it returned, captured from the real app (one generation)."""
    if not real:
        return ""
    steps = (("prompt", "1. The prompt above, opened in Plan for me."),
             ("result", f"2. The plan it suggested: {len(real['tasks'])} tasks to edit, untick or reorder before saving."))
    figs = "".join(f'<figure class="shot article-shot" data-shot="plan-{kind}"><div class="screen">'
                   f'{shot_pictures(real["shots"][kind], ARTICLE_SHOT_SIZES, lazy=True)}</div>'
                   f'<figcaption class="shot-caption">{esc(caption)}</figcaption></figure>' for kind, caption in steps)
    return (f'<section class="article-shots" aria-label="This prompt in Hey Genda"><p class="prompt-example-note">'
            f'{REAL_NOTE} Captured in the Web app (test version) on {human_date(_dt.date.fromisoformat(real["captured"]))}.'
            f'</p>{figs}</section>')


def template_shot(config: dict, t: dict) -> str:
    """The template's import preview in the Web app (real capture), when one exists."""
    shot = config["articleShots"]["templates"].get(t["id"])
    if not shot:
        return ""
    alt = (f"Adding the “{t['title']}” template in the Hey Genda Web app: the list name and its "
           f"{len(t['tasks'])} tasks, before anything is saved.")
    return (f'<figure class="shot article-shot" data-shot="template-import"><div class="screen">'
            f'{shot_pictures(shot, ARTICLE_SHOT_SIZES, alt=alt, lazy=True)}</div>'
            f'<figcaption class="shot-caption">“Add to Hey Genda” opens this preview in the Web app; nothing is saved '
            f'until you choose Add as a new list.</figcaption></figure>')


def render_prompt_library(config: dict, assets: dict, year: int, articles: list[dict]) -> str:
    cats = [c for c in sitegen.PROMPT_CATEGORIES if any(p["category"] == c for p in config["prompts"])]
    chips = "".join(f'<button class="chip" type="button" data-filter="{esc(c)}" aria-pressed="false">'
                    f'{esc(sitegen.PROMPT_CATEGORIES[c])}</button>' for c in cats)
    cards = "".join(f"<li>{prompt_card(config, p, articles)}</li>" for p in config["prompts"])
    body = f"""{page_head("Resources", "Plan for me ideas", "Tell Hey Genda what you want to achieve and get a list you can edit. Open a prompt in Plan for me, or copy it, change the details and ask. Nothing is generated until you do.")}
    <section class="section section--flush" aria-label="Prompt ideas">
      <div class="container">
        <div class="filter-bar" hidden data-prompt-filters>
          <label class="search-field">{icon("search", "icon icon--sm", 18)}<span class="visually-hidden">Search prompts</span>
            <input type="search" placeholder="Search prompts" data-prompt-search></label>
          <div class="chips" role="group" aria-label="Filter by category"><button class="chip" type="button" data-filter="" aria-pressed="true">All</button>{chips}</div>
        </div>
        <p class="results-count" aria-live="polite" data-prompt-count></p>
        <p class="empty-state" hidden data-prompt-empty>No prompts match. Try another word or <a href="/templates/">browse the templates</a>.</p>
        <ul class="tpl-grid">{cards}</ul>
        <p class="fine-print">Plan for me needs a signed-in account with a plan that includes it. The examples were prepared in
          advance: this page never sends your text anywhere. Prefer a ready list? <a href="/templates/">Use a template</a>.</p>
      </div>
    </section>"""
    return shell(config, assets, year, path=IDEAS_PATH, title="Plan for me ideas: prompts you can copy",
                 description="Copyable prompts for parties, trips, family weeks, exams, moving and goals, with example lists.",
                 body=body, page="ideas", trail=[("Home", "/"), ("Plan for me ideas", IDEAS_PATH)])


def article_card(a: dict) -> str:
    badge = '<span class="badge badge--review">In review</span>' if a["status"] == "review" else ""
    return f"""<article class="article-card" data-article="{esc(a["slug"])}" data-category="{esc(a["category"])}" data-search="{esc((a["title"] + " " + a["description"] + " " + " ".join(a["tags"])).lower())}">
  <p class="article-meta"><a href="/articles/category/{esc(a["category"])}/">{esc(sitegen.ARTICLE_CATEGORIES[a["category"]])}</a> · <time datetime="{a["published"].isoformat()}">{human_date(a["published"])}</time>{badge}</p>
  <h3 class="article-title"><a href="/articles/{esc(a["slug"])}/">{esc(a["title"])}</a></h3>
  <p class="article-excerpt">{esc(a["description"])}</p>
</article>"""


def human_date(d: _dt.date) -> str:
    return f"{d.day} {d.strftime('%B %Y')}"


def render_articles(config: dict, assets: dict, year: int, articles: list[dict]) -> list[tuple[str, str]]:
    card = article_card
    review_note = ('<p class="callout" role="note">Articles marked <strong>In review</strong> are shown in the test version '
                   'only, until they are approved for publication.</p>') if any(a["status"] == "review" for a in articles) else ""
    cats = [c for c in sitegen.ARTICLE_CATEGORIES if any(a["category"] == c for a in articles)]
    cat_links = "".join(f'<li><a class="chip" href="/articles/category/{esc(c)}/">{esc(sitegen.ARTICLE_CATEGORIES[c])}</a></li>'
                        for c in cats)
    ideas_link = f'<a href="{IDEAS_PATH}">Plan for me ideas: prompts you can copy</a> · ' if ideas_built(config) else ""
    cat_nav = f'<nav aria-label="Article categories"><ul class="chips chips--links">{cat_links}</ul></nav>' if cats else ""
    listing_html = "".join(f"<li>{card(a)}</li>" for a in articles) or '<li class="empty">No articles yet.</li>'
    search = (f'<div class="filter-bar" hidden data-article-filters><label class="search-field">{icon("search", "icon icon--sm", 18)}'
              '<span class="visually-hidden">Search articles</span><input type="search" placeholder="Search articles" '
              'data-article-search></label></div><p class="results-count" aria-live="polite" data-article-count></p>')
    body = f"""{page_head("Resources", "Articles", "Practical guides for everyday planning: lists, trips, home, study and getting more from Hey Genda.")}
    <section class="section section--flush" aria-label="Articles">
      <div class="container">
        {review_note}
        {cat_nav}
        {search}
        <ul class="article-grid">{listing_html}</ul>
        <p class="fine-print">{ideas_link}<a href="/articles/feed.xml">RSS feed</a></p>
        <h2 class="resource-index-title" id="compare-apps">Compare to-do apps</h2>
        <ul class="related-guides">{"".join(f'<li><a href="/{s}/">{esc(label)}</a></li>' for s, label in RESOURCE_NAV)}</ul>
      </div>
    </section>"""
    out = [("/articles/", shell(config, assets, year, path="/articles/", title="Articles",
                                description="Guides for daily planning, everyday lists, trips, home and study.", body=body,
                                page="articles", trail=[("Home", "/"), ("Articles", "/articles/")]))]
    for c in cats:
        path = f"/articles/category/{c}/"
        name = sitegen.ARTICLE_CATEGORIES[c]
        items = "".join(f"<li>{card(a)}</li>" for a in articles if a["category"] == c)
        body = f"""{page_head("Articles", name)}
    <section class="section section--flush"><div class="container"><ul class="article-grid">{items}</ul>
    <p class="section-more"><a href="/articles/">All articles</a></p></div></section>"""
        out.append((path, shell(config, assets, year, path=path, title=f"{name} articles", description=f"Hey Genda articles about {name.lower()}.",
                                body=body, page="articles", trail=[("Home", "/"), ("Articles", "/articles/"), (name, path)])))
    by_id = {a["id"]: a for a in articles}
    templates = {t["id"]: t for t in config["templates"]}
    prompts = {p["id"]: p for p in config["prompts"]}
    for a in articles:
        path = f"/articles/{a['slug']}/"
        related = [by_id[r] for r in a["related"] if r in by_id]
        rel_html = ("<aside class=\"related\" aria-labelledby=\"related-title\"><h2 id=\"related-title\">Related articles</h2><ul>"
                    + "".join(f'<li><a href="/articles/{esc(r["slug"])}/">{esc(r["title"])}</a></li>' for r in related)
                    + "</ul></aside>") if related else ""
        tpl_html = ("<aside class=\"related\" aria-labelledby=\"tpl-title\"><h2 id=\"tpl-title\">Templates for this</h2><ul>"
                    + "".join(f'<li><a href="/templates/{esc(t)}/">{esc(templates[t]["title"])}</a></li>' for t in a["templates"])
                    + "</ul></aside>") if a["templates"] else ""
        badge = ('<p class="callout" role="note"><strong>In review.</strong> This article is shown in the test version only '
                 'until it is approved for publication.</p>') if a["status"] == "review" else ""
        updated = (f' · Updated <time datetime="{a["updated"].isoformat()}">{human_date(a["updated"])}</time>'
                   if a["updated"] != a["published"] else "")
        cat = sitegen.ARTICLE_CATEGORIES[a["category"]]
        prose = a["html"]
        real = config["articleShots"]["prompts"].get(a["prompt"]) if a["prompt"] else None
        if a["prompt"]:
            card = prompt_card(config, prompts[a["prompt"]], articles, in_article=a["slug"])
            prose = prose.replace(f"<p>{sitegen.PROMPT_MARKER}</p>", f'</div>{card}{article_steps(real)}<div class="prose">', 1)
        if a["templates"]:
            # §4 items 6 and 9: the ready-made checklist next to the personalised prompt, addable as it is.
            first = templates[a["templates"][0]]
            tpl = template_card(config, first, article_id=a["id"]) + template_shot(config, first)
            prose = prose.replace(f"<p>{sitegen.TEMPLATE_MARKER}</p>", f'</div><div class="article-template">{tpl}</div><div class="prose">', 1)
        body = f"""<article class="prose-article container container--narrow" data-article-view="{esc(a["slug"])}">
      <header class="article-head">
        <p class="article-meta"><a href="/articles/category/{esc(a["category"])}/">{esc(cat)}</a> · <time datetime="{a["published"].isoformat()}">{human_date(a["published"])}</time>{updated} · {max(1, round(a["words"] / 220))} min read</p>
        <h1>{esc(a["title"])}</h1>
        <p class="lede">{esc(a["description"])}</p>
        {badge}
        {article_hero(real)}
      </header>
      {toc(a["headings"])}
      <div class="prose">{prose}</div>
      <footer class="article-foot">{tpl_html}{rel_html}</footer>
    </article>"""
        ld = {"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "description": a["description"],
              "datePublished": a["published"].isoformat(), "dateModified": a["updated"].isoformat(),
              "author": {"@type": "Organization", "name": a["author"]},
              "publisher": {"@type": "Organization", "name": "Hey Genda", "logo": {"@type": "ImageObject", "url": config["siteUrl"] + "/images/heygenda-logo-256.png"}},
              "mainEntityOfPage": config["siteUrl"] + path}
        out.append((path, shell(config, assets, year, path=path, title=a["title"], description=a["description"], body=body,
                                page="articles", og_type="article", json_ld=[ld],
                                trail=[("Home", "/"), ("Articles", "/articles/"), (cat, f"/articles/category/{a['category']}/"), (a["title"], path)])))
    return out


def feed_xml(config: dict, articles: list[dict]) -> str:
    site = config["siteUrl"]
    items = []
    for a in articles[:30]:
        when = _dt.datetime.combine(a["published"], _dt.time(9, 0), tzinfo=_dt.timezone.utc)
        items.append(f"""  <item>
    <title>{esc(a["title"])}</title>
    <link>{site}/articles/{a["slug"]}/</link>
    <guid isPermaLink="true">{site}/articles/{a["slug"]}/</guid>
    <pubDate>{format_datetime(when)}</pubDate>
    <description>{esc(a["description"])}</description>
  </item>""")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0">\n<channel>\n'
            f"  <title>Hey Genda articles</title>\n  <link>{site}/articles/</link>\n"
            "  <description>Guides for everyday planning with a to-do list.</description>\n  <language>en</language>\n"
            + "\n".join(items) + "\n</channel>\n</rss>\n")


def search_index(articles: list[dict]) -> str:
    return json.dumps([{"title": a["title"], "url": f"/articles/{a['slug']}/", "category": a["category"],
                        "description": a["description"], "tags": a["tags"], "text": a["text"][:4000]}
                       for a in articles], ensure_ascii=False)


def render_shared_lists(config: dict, assets: dict, year: int, page: dict, articles: list[dict]) -> str:
    """/features/shared-lists/ (AL1-SPEC-0010 §4.1): what is built and verified, with a real capture, the platforms that
    have it (from config/features.json) and the use cases that have a guide in this variant."""
    feature = next(f for f in config["features"] if f["id"] == "shared-lists")
    names = {"windows": "Windows", "android": "Android", "web": "the Web", "macos": "Mac", "ios": "iPhone"}
    have = [names[p] for p in ("windows", "android", "web", "macos", "ios") if feature["platforms"][p] == "available"]
    if not have:
        raise ConfigError("the shared lists page needs at least one platform where shared lists are available")
    shot = config["featureShots"].get("shared-together")
    figure = ""
    if shot:
        figure = (f'<figure class="shot article-shot" data-shot="shared-together"><div class="screen">'
                  f'{shot_pictures(shot, ARTICLE_SHOT_SIZES)}</div><figcaption class="shot-caption">A shared list in the '
                  f'Web app (test version): two people, one tick for everybody. Captured on '
                  f'{human_date(_dt.date.fromisoformat(shot["captured"]))} with sample accounts.</figcaption></figure>')
    by_slug = {a["slug"]: a for a in articles}
    guides = [(slug, text) for slug, text in SHARED_LIST_USE_CASES if slug in by_slug]
    cases = "".join(f'<li><a href="/articles/{esc(slug)}/">{esc(by_slug[slug]["title"])}</a>: {esc(text)}</li>'
                    for slug, text in guides)
    use_cases = (f'<div class="prose"><h2 id="use-cases">Use cases</h2><p>Guides with a shared list at work:</p>'
                 f'<ul>{cases}</ul></div>') if guides else ""
    cta = ('<p class="cta-row"><a class="button button--primary" href="/downloads/" data-cta="get-app" '
           'data-section="shared-lists">Get Hey Genda</a> <a class="button button--secondary" href="/features/" '
           'data-cta="features" data-section="shared-lists">All features</a></p>')
    body = f"""{page_head("Features", page["title"], esc(page["description"]))}
    <div class="container container--narrow content-page">
      {figure}
      <p data-platforms="{esc(",".join(have))}"><strong>Available in the test versions on {esc(listing(have))}.</strong></p>
      {toc(page["headings"])}
      <div class="prose">{page["html"]}</div>
      {use_cases}
      {cta}
    </div>"""
    return shell(config, assets, year, path="/features/shared-lists/", title=page["title"],
                 description=page["description"], body=body, page="shared-lists",
                 trail=[("Home", "/"), ("Features", "/features/"), (page["title"], "/features/shared-lists/")])


# Guides that show shared lists at work (AL1-SPEC-0010 §4.2), linked only where the article is built in this variant.
SHARED_LIST_USE_CASES = (
    ("family-shopping-list", "one grocery list for the household, ticked off together."),
    ("shared-family-todo-list", "chores and errands assigned to the person who does them."),
    ("shared-homework-planner", "a tutor publishes homework; each learner has their own progress."),
    ("personal-trainer-workout-planner", "a weekly workout for each client, with a repeat and their own ticks."),
    ("shared-trip-planning-checklist", "bookings and packing for a trip, split between the travellers."),
    ("party-planning-checklist", "who brings what, so nothing is bought twice."),
)


def render_content_page(config: dict, assets: dict, year: int, page: dict, path: str, eyebrow: str, crumb: str,
                        page_id: str, extra: str = "", parent: tuple[str, str] | None = None) -> str:
    trail = [("Home", "/")] + ([parent] if parent else []) + [(crumb, path)]
    body = f"""{page_head(eyebrow, page["title"], esc(page["description"]))}
    <div class="container container--narrow content-page">
      {toc(page["headings"])}
      <div class="prose">{page["html"]}</div>
      {extra}
    </div>"""
    return shell(config, assets, year, path=path, title=page["title"], description=page["description"], body=body,
                 page=page_id, trail=trail)


def render_docs(config: dict, assets: dict, year: int, docs: dict) -> list[tuple[str, str]]:
    ordered = sorted(docs.values(), key=lambda d: int(d.get("order", "99")))
    cards = "".join(f'<li class="doc-card"><h2><a href="/docs/{esc(d["slug"])}/">{esc(d["title"])}</a></h2><p>{esc(d["description"])}</p></li>'
                    for d in ordered)
    body = f"""{page_head("Resources", "Documentation", "How each feature works, with the differences between Windows, Android and the Web.")}
    <section class="section section--flush"><div class="container">
      <p class="callout">New here? Start with <a href="/getting-started/">Getting started</a>. Questions? See the <a href="/faq/">FAQ</a>.</p>
      <ul class="doc-grid">{cards}</ul>
    </div></section>"""
    out = [("/docs/", shell(config, assets, year, path="/docs/", title="Documentation",
                            description="User guides for tasks, lists, dates, reminders, Plan for me, sync, files and your data.",
                            body=body, page="docs", trail=[("Home", "/"), ("Documentation", "/docs/")]))]
    for i, d in enumerate(ordered):
        path = f"/docs/{d['slug']}/"
        nav = []
        if i > 0:
            nav.append(f'<a class="doc-prev" href="/docs/{esc(ordered[i-1]["slug"])}/">← {esc(ordered[i-1]["title"])}</a>')
        if i < len(ordered) - 1:
            nav.append(f'<a class="doc-next" href="/docs/{esc(ordered[i+1]["slug"])}/">{esc(ordered[i+1]["title"])} →</a>')
        extra = f'<nav class="doc-pager" aria-label="Documentation pages">{"".join(nav)}</nav>'
        out.append((path, render_content_page(config, assets, year, d, path, "Documentation", d["title"], "docs", extra,
                                              parent=("Documentation", "/docs/"))))
    return out


def resource_cta(config: dict, page_id: str, placement: str) -> str:
    """Calls to action on the discovery pages: the demo where it runs, otherwise the demo page, plus downloads and plans."""
    demo = demo_url(config) or "/demo/"
    attrs = f'data-section="{esc(placement)}" data-resource="{esc(page_id)}"'
    return (f'<div class="resource-cta card"><p class="resource-cta-title">Try Hey Genda, our own to-do app</p>'
            '<p>Start without an account. No Microsoft account, work account or Microsoft 365 subscription is needed.</p>'
            f'<p class="cta-row"><a class="button button--primary" {link_attrs(demo)} data-cta="demo" {attrs}>Try the demo</a> '
            f'<a class="button button--secondary" href="/downloads/" data-cta="downloads" {attrs}>Downloads</a> '
            f'<a class="button button--secondary" href="/pricing/" data-cta="pricing" {attrs}>Plans &amp; pricing</a></p></div>')


def resource_heygenda(config: dict, records: dict, page: dict) -> str:
    """The publisher's own product, with real screenshots and the same fields as every other tool."""
    t = records["tools"]["heygenda"]
    shot = ""
    if "web-myday" in config["screenshots"]:
        shot = (f'<figure class="resource-shot">{shot_pair(config, "web-myday", SHOT_SIZES["web"])}'
                '<figcaption>The Hey Genda Web app (test version), My Day.</figcaption></figure>')
    return resources.profile(t, page) + shot + resource_cta(config, page["id"], "heygenda")


def render_resources(config: dict, assets: dict, year: int, records: dict, pages: list[dict]) -> list[tuple[str, str]]:
    out = []
    for page in pages:
        path = f"/{page['slug']}/"
        body_html = resources.render_body(page, records, pages, resource_heygenda(config, records, page),
                                          lambda placement, pid=page["id"]: resource_cta(config, pid, placement))
        updated = (f' · Updated <time datetime="{page["updated"].isoformat()}">{human_date(page["updated"])}</time>'
                   if page["updated"] != page["published"] else "")
        hero_cta = (f'<p class="cta-row"><a class="button button--primary" href="#{esc(page.get("primaryAnchor", "comparison"))}" '
                    f'data-cta="resource-jump" data-section="hero" data-resource="{esc(page["id"])}">{esc(page.get("primaryCta", "See the comparison"))}</a> '
                    f'<a class="button button--secondary" {link_attrs(demo_url(config) or "/demo/")} data-cta="demo" data-section="hero" '
                    f'data-resource="{esc(page["id"])}">Try Hey Genda</a></p>')
        body = f"""<article class="resource-page" data-resource-view="{esc(page["id"])}">
      <header class="page-head container">
        <p class="eyebrow">{esc(page["eyebrow"])}</p>
        <h1>{esc(page["h1"])}</h1>
        <p class="section-intro">{esc(page["lede"])}</p>
        <p class="article-meta">By Hey Genda · <time datetime="{page["published"].isoformat()}">{human_date(page["published"])}</time>{updated}</p>
        {hero_cta}
      </header>
      <div class="container container--narrow content-page">
        {toc(page["headings"])}
        <div class="prose">{body_html}</div>
      </div>
    </article>"""
        site = config["siteUrl"]
        ld = [{"@context": "https://schema.org", "@type": "Article", "headline": page["h1"], "description": page["description"],
               "datePublished": page["published"].isoformat(), "dateModified": page["updated"].isoformat(),
               "author": {"@type": "Organization", "name": "Hey Genda"},
               "publisher": {"@type": "Organization", "name": "Hey Genda",
                             "logo": {"@type": "ImageObject", "url": site + "/images/heygenda-logo-256.png"}},
               "mainEntityOfPage": site + path},
              resources.item_list_ld(page, records, site)]
        out.append((path, shell(config, assets, year, path=path, title=page["titleTag"], description=page["description"],
                                body=body, page="resource", og_type="article", json_ld=ld,
                                # Titles stay within 70 characters: a long spec title is used without the site suffix.
                                suffix=len(page["titleTag"]) + len(" | Hey Genda") <= 70,
                                trail=[("Home", "/"), ("Articles", "/articles/"), (page["navTitle"], path)])))
    return out


def render_demo(config: dict, assets: dict, year: int) -> str:
    url = demo_url(config)
    if url:
        action = (f'<p class="cta-row"><a class="button button--primary button--lg" {link_attrs(url)} data-cta="demo" '
                  f'data-section="demo-page">{icon("play", "icon", 20)}Open the demo</a></p>')
        status = ("The demo opens the real Web app with sample lists in a temporary workspace of its own. No account, no "
                  "email, nothing to install.")
    else:
        action = '<p class="callout">The demo is not available on this site yet. You can <a href="/downloads/">get the app</a> instead.</p>'
        status = "The demo runs in the test version of Hey Genda."
    body = f"""{page_head("Product", "Try the demo", esc(status))}
    <div class="container container--narrow content-page">
      {action}
      <div class="prose">
        <h2 id="what-you-can-do">What you can do</h2>
        <ul><li>Add, complete and organize tasks in sample lists: groceries, a summer trip, study plans and more.</li>
        <li>Try My Day, Planned, tags and the calendar.</li>
        <li>See Plan for me with sample plans (no AI request is made in the demo).</li></ul>
        <h2 id="what-the-demo-does-not-do">What the demo does not do</h2>
        <ul><li>Nothing you do leaves the demo: it is deleted when the demo ends, at the latest after 120 minutes.</li>
        <li>Files, email and connected accounts are turned off.</li>
        <li>Your demo changes are never moved into a real account. Reset starts again with fresh sample data.</li></ul>
      </div>
    </div>"""
    return shell(config, assets, year, path="/demo/", title="Try the demo", description="Try the real Hey Genda Web app with sample lists. No account needed.",
                 body=body, page="demo", trail=[("Home", "/"), ("Try the demo", "/demo/")])


def render_feedback(config: dict, assets: dict, year: int) -> str:
    url = config.get("feedbackUrl", "")
    if url:
        action = (f'<p class="cta-row"><a class="button button--primary" {link_attrs(url)} data-cta="feedback">'
                  'Report a problem or share an idea</a></p>')
        where = "Reports go to the public issue list of the Hey Genda website on GitHub. A GitHub account is needed."
    else:
        action = '<p class="callout">A feedback channel for this site is not set up yet.</p>'
        where = "Feedback will be collected here once the channel is ready."
    body = f"""{page_head("Company", "Feedback", "Found a problem? Have an idea? Tell us.")}
    <div class="container container--narrow content-page">
      {action}
      <div class="prose">
        <p>{esc(where)}</p>
        <h2 id="before-you-send">Before you send</h2>
        <ul><li><strong>Reports are public.</strong> Never include personal data, email addresses, sign-in codes, or
        screenshots of private content.</li>
        <li>Say which app (Windows, Android or Web) and which version you used, what you did and what happened.</li>
        <li>For the Windows and Android apps, Settings → About has a Copy diagnostics button that contains no personal data.</li></ul>
      </div>
    </div>"""
    return shell(config, assets, year, path="/feedback/", title="Feedback", description="Report a problem or share an idea about Hey Genda.",
                 body=body, page="feedback", trail=[("Home", "/"), ("Feedback", "/feedback/")])


def render_test_information(config: dict, assets: dict, year: int) -> str:
    """Dev only: the details behind the compact test-version notice (readiness spec §15)."""
    manage = config["links"].get("account", "")
    account = f'<a {link_attrs(manage)}>account page</a>' if manage else "account page"
    body = f"""{page_head("Test version", "About the test version", "This is where Hey Genda is built and tested. It is not a finished commercial service.")}
    <div class="container container--narrow content-page"><div class="prose">
      <h2 id="test-data">Use test data</h2>
      <p>Features and stored data may change. Do not store sensitive information.</p>
      <h2 id="no-charges">No payments</h2>
      <p>Nothing can be bought and nothing is charged. Sync and other paid features work with a time-limited test plan;
      ask for one through <a href="/feedback/">Feedback</a>.</p>
      <h2 id="sign-in-emails">Sign-in emails</h2>
      <p>Sign-in codes in the test version may not reach real mailboxes yet. If no code arrives, mention it in your
      feedback.</p>
      <h2 id="where-data-is-stored">Where data is stored</h2>
      <p>Without sync, tasks stay on your device. Synced data is stored on the Hey Genda test server in Germany and kept
      across updates. The database is backed up on that server and backups are deleted after 35 days. You can delete your
      account on the {account}; the data in the apps on your devices stays there.</p>
      <h2 id="indexing">Not for search engines</h2>
      <p>This test site asks search engines not to index it. That is not an access restriction.</p>
    </div></div>"""
    return shell(config, assets, year, path="/test-information/", title="About the test version",
                 description="What to expect from the Hey Genda test version: test data, no payments, sign-in emails, storage.",
                 body=body, page="test-information", trail=[("Home", "/"), ("About the test version", "/test-information/")])


# ---------------------------------------------------------------------------------------------------------------
# Privacy, Terms, Contact
# ---------------------------------------------------------------------------------------------------------------

def load_legal(path: Path = LEGAL) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("$comment", None)
    for key in LEGAL_FIELDS:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"legal.{key} must be set (use a [PLACEHOLDER] until it is known)")
        if key.endswith("Email") and not PLACEHOLDER.fullmatch(value) and not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+\.[a-z]{2,}", value):
            raise ConfigError(f"legal.{key} must be an email address, got {value!r}")
    unknown = set(data) - set(LEGAL_FIELDS)
    if unknown:
        raise ConfigError(f"unknown legal fields: {', '.join(sorted(unknown))}")
    return data


def legal_placeholders(legal: dict) -> list[str]:
    """Fields still holding a [PLACEHOLDER]."""
    return [key for key in LEGAL_FIELDS if PLACEHOLDER.search(legal[key])]


def render_legal(slug: str, config: dict, legal: dict, assets: dict, year: int, draft: bool) -> str:
    def field(match: re.Match) -> str:
        key = match.group(1)
        if key not in legal:
            raise KeyError(f"legal page {slug}: unknown field {{{{{key}}}}}")
        if key == "phone":  # one unbroken number
            return esc(legal[key]).replace(" ", "&nbsp;")
        return esc(legal[key])

    legal = {**legal, "phoneHref": re.sub(r"[^+0-9]", "", legal["phone"])}
    body_html = re.sub(r"\{\{([a-z][A-Za-z]*)\}\}", field, (LEGAL_DIR / f"{slug}.html").read_text(encoding="utf-8"))
    title, description = LEGAL_PAGES[slug]
    notice = ('<p class="legal-draft" role="note"><strong>Draft.</strong> Details shown [in brackets] are not confirmed '
              'yet, and the text still needs legal review. This page is not published on heygenda.com until then.</p>'
              if draft else "")
    body = f'<div class="legal container">{notice}{body_html}</div>'
    return shell(config, assets, year, path=f"/{slug}/", title=title, description=description, body=body, page=slug,
                 trail=[("Home", "/"), (title, f"/{slug}/")], page_class="legal-page")


# ---------------------------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------------------------

def render_404(config: dict, assets: dict, year: int) -> str:
    """The error page in the shared shell (header, footer, themes); never indexed, no canonical URL."""
    body = ('<section class="not-found"><div><img src="/images/heygenda-logo-256.png" alt="" width="96" height="96">'
            '<h1>Page not found</h1><p>This page does not exist. Everything is one click away from the home page.</p>'
            '<a class="button button--primary" href="/">Go to the home page</a></div></section>')
    page = shell(config, assets, year, path="/404.html", title="Page not found", description="This page does not exist.",
                 body=body, page="404")
    page = re.sub(r'\s*<link rel="canonical"[^>]*>', "", page)
    if 'name="robots"' not in page:
        page = page.replace("<title>", '<meta name="robots" content="noindex">\n  <title>', 1)
    return page


_IMAGE_URL = re.compile(r"/images/[A-Za-z0-9._/-]+\.(?:png|webp|jpe?g|svg|gif|ico)(?![A-Za-z0-9?])")
_image_versions: dict[str, str] = {}


def version_images(text: str) -> str:
    """Add ?v=<content hash> to every /images/ URL of an existing public file.

    Images are cached for a week (nginx, Cloudflare, browsers); a changed image gets a new URL, so nobody keeps seeing
    the old one (2026-12-07: the renamed og-image.png stayed cached under its old URL).
    """
    def add(m: re.Match) -> str:
        url = m.group(0)
        if url not in _image_versions:
            f = PUBLIC / url.lstrip("/")
            _image_versions[url] = hashlib.sha256(f.read_bytes()).hexdigest()[:10] if f.is_file() else ""
        v = _image_versions[url]
        return f"{url}?v={v}" if v else url
    return _IMAGE_URL.sub(add, text)


def write(out: Path, path: str, text: str) -> None:
    target = out / path.strip("/") / "index.html" if path.endswith("/") else out / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(version_images(text), encoding="utf-8", newline="\n")


def feature_page_built(page: dict, environment: str | None) -> bool:
    """A feature page in review is built on dev and locally, never on prod (owner's editorial review)."""
    status = page.get("status", "published")
    if status not in ("review", "published"):
        raise ConfigError(f"content/pages/{page['slug']}.md: status must be review or published")
    return status == "published" or environment != "prod"


def build(out: Path, env: dict[str, str] | None = None, year: int | None = None, environment: str | None = None,
          legal_path: Path = LEGAL, today: _dt.date | None = None) -> dict:
    config = load_config(env=env, environment=environment)
    legal = load_legal(legal_path)
    missing = legal_placeholders(legal)
    if not PLACEHOLDER.search(legal["operatorName"]):
        config["operatorName"] = legal["operatorName"]
    # Drafts are shown on dev and in local builds. Prod publishes the pages only when every detail is filled in, and
    # without a published privacy policy it does not load analytics at all.
    publish_legal = not missing or environment != "prod"
    if publish_legal:
        for slug in LEGAL_PAGES:
            if not config["links"][slug]:
                config["links"][slug] = f"/{slug}/"
    elif config.get("gtmId"):
        config["gtmId"] = ""
        print(f"note: prod analytics off until config/legal.json is complete (missing: {', '.join(missing)})", file=sys.stderr)
    today = today or _dt.date.today()
    try:
        articles = sitegen.load_articles(environment or "local", today, config["templateIds"],
                                         prompt_ids={p["id"] for p in config["prompts"]})
        pages = sitegen.load_pages(sitegen.CONTENT / "pages")
        docs = sitegen.load_pages(sitegen.CONTENT / "docs")
        resource_records = resources.load_tools()
        resource_pages = resources.load_pages(resource_records, today)
    except ContentError as error:
        raise ConfigError(str(error)) from None
    check_publisher_prices(resource_records)
    built_templates = {t["id"] for t in config["templates"]}
    prompt_templates = {p["id"]: p.get("templateId") for p in config["prompts"]}
    for a in articles:
        needed = set(a["templates"]) | ({prompt_templates[a["prompt"]]} if prompt_templates.get(a["prompt"]) else set())
        if needed - built_templates:
            raise ConfigError(f"{a['slug']}: links to templates in review ({', '.join(sorted(needed - built_templates))})")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(PUBLIC, out)
    year = year or today.year
    assets = {"css": fingerprint(STATIC / "styles.css", out, token_css()), "js": fingerprint(STATIC / "main.js", out)}
    assets["analytics"] = analytics_tags(config, out) + visits_tag(config, out)

    routes: list[tuple[str, str]] = [
        ("/", render_home(config, assets, year, pages, articles)),
        ("/downloads/", render_downloads(config, assets, year)),
        ("/features/", render_features(config, assets, year, {
            "shared-lists": path for path, slug in FEATURE_PAGES.items() if feature_page_built(pages[slug], environment)})),
        ("/pricing/", render_pricing(config, assets, year)),
        ("/demo/", render_demo(config, assets, year)),
        ("/feedback/", render_feedback(config, assets, year)),
        ("/getting-started/", render_content_page(config, assets, year, pages["getting-started"], "/getting-started/",
                                                  "Resources", "Getting started", "getting-started")),
        ("/faq/", render_content_page(config, assets, year, pages["faq"], "/faq/", "Resources", "FAQ", "faq")),
        ("/about/", render_content_page(config, assets, year, pages["about"], "/about/", "Company", "About Hey Genda", "about")),
        ("/whats-new/", render_content_page(config, assets, year, pages["whats-new"], "/whats-new/", "Product",
                                            "What's new", "whats-new")),
    ]
    for path, slug in FEATURE_PAGES.items():
        if feature_page_built(pages[slug], environment):
            routes.append((path, render_shared_lists(config, assets, year, pages[slug], articles)))
    routes += render_templates(config, assets, year)
    routes += render_articles(config, assets, year, articles)
    if ideas_built(config):
        routes.append((IDEAS_PATH, render_prompt_library(config, assets, year, articles)))
    routes += render_docs(config, assets, year, docs)
    routes += render_resources(config, assets, year, resource_records, resource_pages)
    if environment != "prod":
        routes.append(("/test-information/", render_test_information(config, assets, year)))
    if publish_legal:
        for slug in LEGAL_PAGES:
            if config["links"][slug] == f"/{slug}/":
                routes.append((f"/{slug}/", render_legal(slug, config, legal, assets, year, bool(missing))))
    routes = resolve_links(routes, out)
    for path, text in routes:
        write(out, path, text)
    write(out, "/articles/feed.xml", feed_xml(config, articles))
    write(out, "/articles/search-index.json", search_index(articles))

    site = config["siteUrl"]
    if config["noindex"]:
        # dev and other non-public variants: keep crawlers out entirely (nginx adds X-Robots-Tag as well).
        (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8", newline="\n")
    else:
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {site}/sitemap.xml\n",
                                        encoding="utf-8", newline="\n")
        urls = "".join(f"  <url><loc>{site}{path}</loc></url>\n" for path, _ in routes if path != "/test-information/")
        (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                         '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                         + urls + "</urlset>\n", encoding="utf-8", newline="\n")
    (out / "404.html").write_text(version_images(render_404(config, assets, year)), encoding="utf-8", newline="\n")
    config["routes"] = [path for path, _ in routes]
    if not login_url(config):
        print("note: login URL not configured; Sign in buttons are hidden", file=sys.stderr)
    return config


_INTERNAL_LINK = re.compile(r'<a (?P<attrs>[^>]*?)href="(?P<href>/[^"#?]*)(?P<rest>[#?][^"]*)?"(?P<after>[^>]*)>(?P<label>.*?)</a>', re.S)


def resolve_links(routes: list[tuple[str, str]], out: Path) -> list[tuple[str, str]]:
    """Content is shared by every environment, but some pages exist only in one (the test information page on dev, the
    legal pages once complete). A plain content link to a page not built here becomes its text; any other dead internal
    link fails the build."""
    built = {path for path, _ in routes}

    def exists(href: str) -> bool:
        return href in built or (not href.endswith("/") and (out / href.lstrip("/")).is_file())

    resolved = []
    for path, text in routes:
        def fix(m: re.Match) -> str:
            href = m.group("href")
            if exists(href):
                return m.group(0)
            if not m.group("attrs").strip() and not m.group("after").strip():
                return m.group("label")
            raise ConfigError(f"{path}: link to {href}, which is not built in this environment")
        resolved.append((path, _INTERNAL_LINK.sub(fix, text)))
    return resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--env", choices=ENVIRONMENTS, help="build one variant into --out (default: every variant)")
    parser.add_argument("--release-gate", action="store_true",
                        help="exit 1 unless config/legal.json is complete for production (AL1-SPEC-0023 §11.6)")
    args = parser.parse_args(argv)
    if args.release_gate:
        missing = legal_placeholders(load_legal())
        if missing:
            print(f"release gate: legal details not confirmed: {', '.join(missing)}", file=sys.stderr)
            return 1
        print("release gate: legal details complete")
        return 0
    try:
        if args.env:
            build(args.out, environment=args.env)
            print(f"built {args.out} ({args.env})")
        else:
            if args.out.exists():
                shutil.rmtree(args.out)
            for environment in ENVIRONMENTS:
                build(args.out / environment, environment=environment)
                print(f"built {args.out / environment}")
    except ConfigError as error:
        print(f"config error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
