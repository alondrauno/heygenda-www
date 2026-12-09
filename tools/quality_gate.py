"""UI quality gate for the public website (AL1-SPEC-0014 §10; heygenda-strategy quality/UI-QUALITY-GATE.md).

    python -I tools/quality_gate.py              # run every required check on the staged snapshot, write the report
    python -I tools/quality_gate.py --check      # pre-commit: a passing report for exactly the staged tree?
    python -I tools/quality_gate.py --check-tree <tree>   # pre-push: the same for a commit's tree
    python -I tools/quality_gate.py --show       # print the latest report

The report (.ui-quality/report.json and report.md) is bound to the staged tree (git write-tree), the pinned design-system
version and a hash of the test configuration. A report for another tree, another configuration, a failed or skipped
required check, or a missing report is refused. Unstaged changes to UI files are refused too: the gate tests what will
be committed, nothing else. Hooks are a convenience; CI runs the same checks on the exact commit and is authoritative.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / ".ui-quality"
REPORT = REPORT_DIR / "report.json"
# Files whose change makes a commit UI-affecting (§10: components, assets, text, layout, themes, tokens, tests).
UI_PATHS = ("src/", "public/", "config/", "content/", "design/", "build.py", "sitegen.py", "tests/", "tools/",
            "playwright.config.ts", "package.json", "package-lock.json", "nginx/")
CONFIG_FILES = ("playwright.config.ts", "package-lock.json", "tools/design_lint.py", "tools/quality_gate.py")
NODE = shutil.which("node") or "node"
NPX = shutil.which("npx") or "npx"


def git(*args: str, check: bool = True) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=check, capture_output=True, text=True).stdout.strip()


def config_hash() -> str:
    h = hashlib.sha256()
    for name in CONFIG_FILES:
        h.update(name.encode())
        h.update((ROOT / name).read_bytes())
    for spec in sorted((ROOT / "tests" / "ui").glob("*.ts")):
        h.update(spec.name.encode())
        h.update(spec.read_bytes())
    return h.hexdigest()[:16]


def design_version() -> str:
    return (ROOT / "design" / "DESIGN_SYSTEM_VERSION").read_text(encoding="utf-8").strip()


def staged_ui_files() -> list[str]:
    files = git("diff", "--cached", "--name-only").splitlines()
    return [f for f in files if f.startswith(UI_PATHS)]


def unstaged_ui_files() -> list[str]:
    files = git("diff", "--name-only").splitlines() + git("ls-files", "--others", "--exclude-standard").splitlines()
    return [f for f in files if f.startswith(UI_PATHS)]


def problems_with(report: dict | None, tree: str, cfg: str, version: str) -> list[str]:
    """Why a report does not allow this tree (empty when it does). Pure, so the refusal cases are unit-tested (T35)."""
    if not report:
        return ["no UI quality report: run `python -I tools/quality_gate.py` first"]
    out = []
    if report.get("tree") != tree:
        out.append(f"the report is for tree {str(report.get('tree'))[:12]}, the candidate is {tree[:12]} (stale report)")
    if report.get("configHash") != cfg:
        out.append("the test configuration changed since the report")
    if report.get("designSystem") != version:
        out.append("the pinned design-system version changed since the report")
    if report.get("status") != "passed":
        out.append(f"the report status is {report.get('status')!r}, not passed")
    for check in report.get("checks", []):
        if check.get("required") and check.get("status") != "passed":
            out.append(f"required check {check['name']!r} is {check.get('status')}")
    return out


def load_report() -> dict | None:
    try:
        return json.loads(REPORT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run(name: str, cmd: list[str], required: bool = True, env: dict | None = None) -> dict:
    print(f"== {name}: {' '.join(cmd)}", flush=True)
    started = _dt.datetime.now(_dt.timezone.utc)
    proc = subprocess.run(cmd, cwd=ROOT, env={**os.environ, **(env or {})})
    seconds = round((_dt.datetime.now(_dt.timezone.utc) - started).total_seconds(), 1)
    return {"name": name, "command": " ".join(cmd), "required": required, "seconds": seconds,
            "status": "passed" if proc.returncode == 0 else "failed"}


def gate() -> int:
    unstaged = unstaged_ui_files()
    if unstaged:
        print("refused: these UI files differ from what is staged (stage or stash them, then run again):")
        print("\n".join("  " + f for f in unstaged[:20]))
        return 2
    tree = git("write-tree")
    checks = [
        run("unit and content tests", [sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-t", "."]),
        run("build (dev and prod)", [sys.executable, "-I", "build.py", "--out", "dist"]),
        run("design tokens and contrast", [sys.executable, "-I", "tools/design_lint.py"]),
        run("HTML validation", [NPX, "--yes", "html-validate@9", "dist/dev/**/*.html", "dist/prod/**/*.html"]),
        run("layout, geometry and functional (Chromium)", [NPX, "playwright", "test", "--project=chromium",
                                                            "tests/ui/layout.spec.ts", "tests/ui/functional.spec.ts"]),
        run("accessibility (axe, both themes)", [NPX, "playwright", "test", "--project=chromium", "tests/ui/a11y.spec.ts"]),
        run("functional (Firefox, WebKit)", [NPX, "playwright", "test", "--project=firefox", "--project=webkit",
                                            "tests/ui/functional.spec.ts"]),
    ]
    # Visual baselines exist only for the pinned CI container; locally the comparison is not run, and says so.
    checks.append({"name": "visual comparison", "required": False, "status": "not_run",
                   "command": "CI job ui-visual (pinned Playwright container)", "seconds": 0})
    status = "passed" if all(c["status"] == "passed" for c in checks if c["required"]) else "failed"
    report = {
        "repository": "heygenda-www", "spec": "AL1-SPEC-0014", "tree": tree, "head": git("rev-parse", "HEAD", check=False),
        "designSystem": design_version(), "configHash": config_hash(), "environment": "local",
        "runner": {"os": platform.platform(), "python": platform.python_version(),
                   "node": subprocess.run([NODE, "--version"], capture_output=True, text=True).stdout.strip(),
                   "playwright": json.loads((ROOT / "node_modules/@playwright/test/package.json").read_text())["version"]},
        "createdAt": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "checks": checks, "status": status,
        "notes": "Visual review of rendered screenshots is recorded separately in the spec's execution record.",
    }
    REPORT_DIR.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md = [f"# UI quality gate: {status}", "", f"- Tree `{tree}`, design system {report['designSystem']}, config {report['configHash']}",
          f"- {report['createdAt']} on {report['runner']['os']}", "", "| Check | Required | Status | Seconds |", "| --- | --- | --- | --- |"]
    md += [f"| {c['name']} | {'yes' if c['required'] else 'no'} | {c['status']} | {c['seconds']} |" for c in checks]
    (REPORT_DIR / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0 if status == "passed" else 1


def check(tree: str) -> int:
    problems = problems_with(load_report(), tree, config_hash(), design_version())
    for p in problems:
        print("UI quality gate: " + p)
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if "--show" in argv:
        print((REPORT_DIR / "report.md").read_text(encoding="utf-8") if (REPORT_DIR / "report.md").exists() else "no report")
        return 0
    if "--check" in argv:
        if not staged_ui_files():
            return 0  # nothing UI-affecting staged
        unstaged = unstaged_ui_files()
        if unstaged:
            print("UI quality gate: unstaged UI changes differ from the staged snapshot: " + ", ".join(unstaged[:5]))
            return 1
        return check(git("write-tree"))
    if "--check-tree" in argv:
        return check(argv[argv.index("--check-tree") + 1])
    return gate()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
