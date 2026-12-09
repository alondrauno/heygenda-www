"""Compare config/billing-catalog.json with the backend's live billing catalog (AL1-SPEC-0023 §3, D-026).

    python tools/catalog_check.py                       # Dev: https://api.heygenda.dev/v1/billing/plans
    python tools/catalog_check.py --api <url>           # another catalog endpoint (never needed for prod builds)
    python tools/catalog_check.py --write               # take the live values into the snapshot

Exit 1 when the prices, cadences, seats, pricing version or checkout availability differ, so a price change in the
backend cannot go unnoticed on the website. Read-only: one anonymous GET of a public endpoint.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "config" / "billing-catalog.json"
DEFAULT_API = "https://api.heygenda.dev/v1/billing/plans"
PAID = ("personal", "family")


def summarize(live: dict) -> dict:
    """The fields the website shows, from a /v1/billing/plans answer."""
    plans = {}
    for plan in live["plans"]:
        if plan["code"] not in PAID:
            continue
        if plan.get("currency") != "EUR":
            raise SystemExit(f"{plan['code']}: currency {plan.get('currency')!r}, the site shows EUR")
        prices = {p["interval"]: p["price_cents"] for p in plan["prices"]}
        plans[plan["code"]] = {"month": prices["month"], "year": prices["year"],
                               "included_seats": plan["included_seats"], "max_seats": plan["max_seats"]}
    return {"pricing_version": live["pricing_version"], "policy_version": live["policy_version"],
            "currency": live["currency"], "checkout_available": live["checkout_available"], "plans": plans}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--api", default=DEFAULT_API)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    if not args.api.startswith("https://"):
        raise SystemExit("the catalog URL must be https")
    req = urllib.request.Request(args.api, headers={"Accept": "application/json", "User-Agent": "heygenda-www-catalog-check"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep: dynamic-urllib-use-detected -- https only, checked above
        live = summarize(json.load(resp))
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    current = {k: snapshot[k] for k in live}
    if current == live:
        print(f"billing catalog matches {args.api} (pricing {live['pricing_version']})")
        return 0
    if args.write:
        snapshot.update(live, source=args.api, checked=datetime.date.today().isoformat())
        SNAPSHOT.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print("updated config/billing-catalog.json; review the plans text in config/site.json and the legal pages")
        return 0
    print("config/billing-catalog.json differs from the live catalog:", file=sys.stderr)
    print(json.dumps({"snapshot": current, "live": live}, indent=2), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
