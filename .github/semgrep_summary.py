"""Markdown summary of a Semgrep JSON report for the job summary: counts by severity, then rule, file and line of each
finding (at most 100). Always exits 0; the scan step itself fails on any finding (security finding SEC-F-006)."""
import collections
import json
import pathlib
import sys

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "semgrep.json")
if not path.exists():
    print("### Semgrep\n\nNo report: the scan did not finish.")
    raise SystemExit(0)
report = json.loads(path.read_text(encoding="utf-8"))
results, errors = report.get("results", []), report.get("errors", [])
severity = collections.Counter(r["extra"].get("severity", "?") for r in results)
counts = ", ".join(f"{k} {v}" for k, v in sorted(severity.items())) or "none"
print(f"### Semgrep: {len(results)} findings ({counts}), {len(errors)} scan errors\n")
for r in sorted(results, key=lambda r: (r["extra"].get("severity", ""), r["path"], r["start"]["line"]))[:100]:
    rule = r["check_id"].rsplit(".", 1)[-1]
    print(f"- `{r['extra'].get('severity', '?')}` {rule}: `{r['path']}:{r['start']['line']}`")
