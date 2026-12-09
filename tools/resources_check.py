"""Freshness check for the to-do discovery pages (AL1-SPEC-0018 §7).

    python -I tools/resources_check.py           # validate config/tools.json and content/resources/*.md
    python -I tools/resources_check.py --stale   # also list records past their review cadence

It never changes a record: re-read the sources, edit the facts, then set lastVerified by hand. In CI a stale record is
a warning (GitHub annotation), not a failure; invalid records fail.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import resources  # noqa: E402
from sitegen import ContentError  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stale", action="store_true")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    args = ap.parse_args()
    today = _dt.date.fromisoformat(args.today) if args.today else _dt.date.today()
    try:
        records = resources.load_tools()
        pages = resources.load_pages(records, today)
    except ContentError as error:
        print(f"resources: {error}")
        return 1
    print(f"resources: {len(records['tools'])} tools, {len(pages)} pages valid")
    if args.stale:
        old = resources.stale(records, today)
        for item in old:
            print(f"::warning::review due: {item}" if os.environ.get("GITHUB_ACTIONS") else f"review due: {item}")
        if not old:
            print("resources: every record is within its review cadence")
    return 0


if __name__ == "__main__":
    sys.exit(main())
