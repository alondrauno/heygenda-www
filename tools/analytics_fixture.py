"""Build the prod variant with analytics switched on, for the consent browser test (AL1-SPEC-0021 T21).

    python -I tools/analytics_fixture.py <out-dir>

The committed config/legal.json still has placeholders, so a normal prod build publishes no privacy policy and therefore
no Google Tag Manager. This fixture fills in the test operator details the unit tests use (never real ones) so the
browser test can check what production will do: no request to Google before consent, GTM after Accept.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build  # noqa: E402
from tests.test_site import COMPLETE_LEGAL, legal_file  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    cfg = build.build(Path(argv[0]), env={}, environment="prod", legal_path=legal_file(COMPLETE_LEGAL))
    if not cfg.get("gtmId"):
        print("analytics fixture: the prod build has no Google Tag Manager container", file=sys.stderr)
        return 1
    print(cfg["gtmId"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
