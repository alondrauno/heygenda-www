"""Google Tag Manager import for the production website (D-022; AL1-SPEC-0021 §11, AL1-SPEC-0011 §4).

    python tools/gtm_container.py            # writes analytics/gtm-container.json from config/analytics-events.json
    python tools/gtm_container.py --check    # fails if the committed export is not what the event list gives

The export holds one Google tag (GA4) and, per website event, a Custom Event trigger and a GA4 event tag with the
event's parameters read from the data layer. Every tag requires analytics_storage consent (a second safety net: the
page loads GTM only after Accept). Google signals and ad personalization are off; there are no advertising tags.
Import it in GTM: Admin -> Import container -> this file -> workspace "Default" -> Merge, "Rename conflicting tags,
triggers and variables". Then set the variable "GA4 measurement ID" to the GA4 web stream's id (G-...) and publish.
Nothing here is secret; the measurement id is public once the page loads it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "config" / "analytics-events.json"
EXPORT = ROOT / "analytics" / "gtm-container.json"
# GTM's built-in "Initialization - All Pages" trigger: the Google tag fires before any event tag.
INITIALIZATION_ALL_PAGES = "2147479573"
MEASUREMENT_VARIABLE = "GA4 measurement ID"
# Google tag settings: no Google signals and no ad personalization (the banner asks only about analytics).
GOOGLE_TAG_SETTINGS = (("allow_google_signals", "false"), ("allow_ad_personalization_signals", "false"))


def _t(key: str, value: str) -> dict:
    return {"type": "template", "key": key, "value": value}


def _table(key: str, rows) -> dict:
    return {"type": "list", "key": key, "list": [
        {"type": "map", "map": [_t("parameter", name), _t("parameterValue", value)]} for name, value in rows]}


def _consent() -> dict:
    return {"consentStatus": "needed", "consentType": {"type": "list", "list": [
        {"type": "template", "value": "analytics_storage"}]}}


def _ids(obj: dict) -> dict:
    return {"accountId": "0", "containerId": "0", **obj}


def container(spec: dict) -> dict:
    events = spec["events"]
    params = sorted({p for e in events.values() for p in e["params"]})
    variables = [_ids({"variableId": "1", "name": MEASUREMENT_VARIABLE, "type": "c",
                       "parameter": [_t("value", spec["measurementId"])]})]
    for i, name in enumerate(params, start=2):
        variables.append(_ids({"variableId": str(i), "name": f"DLV - {name}", "type": "v", "parameter": [
            {"type": "integer", "key": "dataLayerVersion", "value": "2"},
            {"type": "boolean", "key": "setDefaultValue", "value": "false"},
            _t("name", name)]}))
    tags = [_ids({"tagId": "1", "name": "Google tag - GA4", "type": "googtag", "parameter": [
        _t("tagId", "{{" + MEASUREMENT_VARIABLE + "}}"), _table("configSettingsTable", GOOGLE_TAG_SETTINGS)],
        "firingTriggerId": [INITIALIZATION_ALL_PAGES], "tagFiringOption": "ONCE_PER_EVENT",
        "consentSettings": _consent()})]
    triggers = []
    for i, (event, info) in enumerate(sorted(events.items()), start=1):
        trigger_id = str(100 + i)
        triggers.append(_ids({"triggerId": trigger_id, "name": f"CE - {event}", "type": "customEvent",
                              "customEventFilter": [{"type": "equals", "parameter": [
                                  _t("arg0", "{{_event}}"), _t("arg1", event)]}]}))
        tags.append(_ids({"tagId": str(100 + i), "name": f"GA4 event - {event}", "type": "gaawe", "parameter": [
            {"type": "boolean", "key": "sendEcommerceData", "value": "false"},
            _t("eventName", event),
            _t("measurementIdOverride", "{{" + MEASUREMENT_VARIABLE + "}}"),
            _table("eventSettingsTable", [(p, "{{DLV - " + p + "}}") for p in info["params"]])],
            "firingTriggerId": [trigger_id], "tagFiringOption": "ONCE_PER_EVENT",
            "notes": info["purpose"], "consentSettings": _consent()}))
    return {
        "exportFormatVersion": 2,
        "exportTime": "2026-12-09 00:00:00",
        "containerVersion": _ids({
            "path": "accounts/0/containers/0/versions/0", "containerVersionId": "0",
            "container": _ids({"path": "accounts/0/containers/0", "name": "heygenda.com",
                               "publicId": spec["containerId"], "usageContext": ["WEB"]}),
            "tag": tags, "trigger": triggers, "variable": variables,
            "builtInVariable": [_ids({"type": "EVENT", "name": "Event"})],
        }),
    }


def render(spec: dict) -> str:
    return json.dumps(container(spec), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail if the committed export is out of date")
    args = ap.parse_args()
    text = render(json.loads(EVENTS.read_text(encoding="utf-8")))
    if args.check:
        if not EXPORT.exists() or EXPORT.read_text(encoding="utf-8") != text:
            print("analytics/gtm-container.json is out of date: run python tools/gtm_container.py", file=sys.stderr)
            return 1
        print("gtm container export is current")
        return 0
    EXPORT.parent.mkdir(exist_ok=True)
    EXPORT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {EXPORT.relative_to(ROOT)}: {len(json.loads(text)['containerVersion']['tag'])} tags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
