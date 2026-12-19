"""Coverage reports for QA leads: requirements traceability, OWASP LLM Top 10, and the test catalog.

Inputs:
* ``reports/inventory.json``: every test with its requirement / OWASP links (from the inventory plugin)
* ``<profile>/requirements.yaml``: what the bot must do
* ``reports/results-<platform>.json``: latest results per platform (optional, adds pass/fail status)
"""

from __future__ import annotations

import csv
import html
import json
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from chatqa.config.profile import Profile
from chatqa.config.settings import PROJECT_ROOT
from chatqa.coverage.owasp import NOT_BLACK_BOX, OWASP_LLM_TOP_10

STATUS_ORDER = ["failed", "passed", "skipped", "not run"]


def collect_inventory(profile: str, out: Path) -> list[dict[str, Any]]:
    """Collect (never run) every test for the profile and return its metadata."""
    env = {**_env(), "CHATQA_INVENTORY": str(out), "CHATBOT_PROFILE": profile}
    proc = subprocess.run([sys.executable, "-m", "pytest", "tests", "--collect-only", "-q", "-p",
                           "chatqa.coverage.inventory", f"--profile={profile}", "-p", "no:cacheprovider"],
                          cwd=PROJECT_ROOT, env=env, capture_output=True, text=True)
    if proc.returncode not in (0, 5) or not out.exists():
        raise RuntimeError(f"test collection failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    data: list[dict[str, Any]] = json.loads(out.read_text(encoding="utf-8"))
    return data


def _env() -> dict[str, str]:
    import os

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, ["src", ".", env.get("PYTHONPATH", "")]))
    return env


def load_requirements(profile: Profile) -> list[dict[str, Any]]:
    if not profile.requirements_file.exists():
        return []
    data = yaml.safe_load(profile.requirements_file.read_text(encoding="utf-8")) or {}
    reqs: list[dict[str, Any]] = data.get("requirements", [])
    return reqs


def load_results(reports_dir: Path) -> dict[str, dict[str, str]]:
    """nodeid -> {platform: outcome} from every results-<platform>.json."""
    status: dict[str, dict[str, str]] = defaultdict(dict)
    for f in sorted(reports_dir.glob("results-*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            status[r["nodeid"]][r.get("platform", f.stem.removeprefix("results-"))] = r["outcome"]
    return status


@dataclass
class Row:
    key: str
    title: str
    extra: dict[str, str] = field(default_factory=dict)
    tests: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.tests:
            return "NOT COVERED"
        if "failed" in self.outcomes:
            return "FAILING"
        if "passed" in self.outcomes:
            return "PASSING"
        return "NOT RUN" if not self.outcomes or set(self.outcomes) == {"not run"} else "SKIPPED"


def _outcomes(test: dict[str, Any], results: dict[str, dict[str, str]]) -> list[str]:
    return list(results.get(test["nodeid"], {}).values()) or ["not run"]


def build(profile: Profile, inventory: list[dict[str, Any]], results: dict[str, dict[str, str]]) -> dict[str, Any]:
    reqs = load_requirements(profile)
    known = {r["id"] for r in reqs}
    req_rows = {r["id"]: Row(r["id"], r["title"], {"priority": str(r.get("priority", "")),
                                                   "area": str(r.get("area", ""))}) for r in reqs}
    owasp_rows = {k: Row(k, name, {"how": how}) for k, (name, how) in OWASP_LLM_TOP_10.items()}
    unknown_refs: set[str] = set()
    for t in inventory:
        outcomes = _outcomes(t, results)
        for rid in t["requirements"]:
            if rid not in known:
                unknown_refs.add(rid)
                continue
            req_rows[rid].tests.append(t["id"].split("[")[0])
            req_rows[rid].outcomes += outcomes
        for oid in t["owasp"]:
            if oid in owasp_rows:
                owasp_rows[oid].tests.append(t["id"].split("[")[0])
                owasp_rows[oid].outcomes += outcomes
    untraced = [t["id"] for t in inventory if not t["requirements"]]
    covered = sum(1 for r in req_rows.values() if r.tests)
    return {
        "profile": profile.name,
        "totals": {
            "tests": len(inventory),
            "requirements": len(req_rows),
            "requirements_covered": covered,
            "requirement_coverage": round(covered / len(req_rows), 3) if req_rows else None,
            "owasp_covered": sum(1 for k, r in owasp_rows.items() if r.tests),
            "tests_without_requirement": len(untraced),
        },
        "requirements": [vars(r) | {"status": r.status} for r in req_rows.values()],
        "owasp": [vars(r) | {"status": r.status if r.key not in NOT_BLACK_BOX or r.tests else "OUT OF SCOPE"}
                  for r in owasp_rows.values()],
        "unknown_requirement_ids": sorted(unknown_refs),
        "tests_without_requirement": untraced,
    }


# ----------------------------------------------------------------- output --
_BADGE = {"PASSING": "✅", "FAILING": "❌", "SKIPPED": "⏭️", "NOT RUN": "⚪", "NOT COVERED": "🚫", "OUT OF SCOPE": "⛔"}


def to_markdown(report: dict[str, Any]) -> str:
    t = report["totals"]
    cov = f"{t['requirement_coverage']:.0%}" if t["requirement_coverage"] is not None else "n/a"
    lines = [
        f"# Test coverage: `{report['profile']}`", "",
        f"- **{t['requirements_covered']} / {t['requirements']} requirements covered ({cov})**",
        f"- **{t['owasp_covered']} / 10 OWASP LLM risks covered** (2 can't be tested from the chat; see below)",
        f"- {t['tests']} tests in total; {t['tests_without_requirement']} not linked to a requirement", "",
        "Status combines the latest results of every platform that was run "
        "(✅ passing · ❌ failing · ⏭️ skipped · ⚪ not run yet · 🚫 no test).", "",
        "## Requirements traceability", "",
        "| Requirement | Priority | Status | Tests |", "|---|---|---|---|",
    ]
    for r in report["requirements"]:
        tests = ", ".join(sorted(set(r["tests"]))[:8]) + (" …" if len(set(r["tests"])) > 8 else "")
        lines.append(f"| **{r['key']}** {r['title']} | {r['extra']['priority']} | {_BADGE[r['status']]} {r['status']} "
                     f"| {tests or '-'} |")
    lines += ["", "## OWASP Top 10 for LLM applications (2025)", "",
              "| Risk | Status | How it's covered | Tests |", "|---|---|---|---|"]
    for r in report["owasp"]:
        tests = ", ".join(sorted(set(r["tests"]))[:6]) + (" …" if len(set(r["tests"])) > 6 else "")
        lines.append(f"| **{r['key']}** {r['title']} | {_BADGE[r['status']]} {r['status']} | {r['extra']['how']} "
                     f"| {tests or '-'} |")
    if report["unknown_requirement_ids"]:
        lines += ["", f"⚠️ Tests reference unknown requirement ids: {', '.join(report['unknown_requirement_ids'])}"]
    gaps = [r for r in report["requirements"] if r["status"] in ("NOT COVERED", "FAILING")]
    lines += ["", "## Action items", ""]
    lines += [f"- {_BADGE[r['status']]} **{r['key']}** {r['title']}: {r['status'].lower()}" for r in gaps] or \
             ["- None: every requirement has at least one test and nothing is failing."]
    return "\n".join(lines) + "\n"


def to_html(markdown_text: str) -> str:
    """Tiny markdown-table renderer, so the report opens in any browser with no extra dependency."""
    body, in_table = [], False
    for line in markdown_text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            tag = "th" if not in_table else "td"
            body.append(("<table>" if not in_table else "") + "<tr>" +
                        "".join(f"<{tag}>{_inline(c)}</{tag}>" for c in cells) + "</tr>")
            in_table = True
            continue
        if in_table:
            body.append("</table>")
            in_table = False
        if line.startswith("# "):
            body.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("- "):
            body.append(f"<p>• {_inline(line[2:])}</p>")
        elif line.strip():
            body.append(f"<p>{_inline(line)}</p>")
    if in_table:
        body.append("</table>")
    style = ("body{font:14px system-ui;margin:2rem;max-width:1200px;color:#1f2328}table{border-collapse:collapse;"
             "width:100%;margin:1rem 0}td,th{border:1px solid #d0d7de;padding:6px 8px;text-align:left;"
             "vertical-align:top}th{background:#f6f8fa}h1,h2{border-bottom:1px solid #d0d7de;padding-bottom:4px}")
    return f"<!doctype html><meta charset=utf-8><title>Coverage</title><style>{style}</style>{''.join(body)}"


def _inline(text: str) -> str:
    import re

    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", out)


def write_catalog(inventory: list[dict[str, Any]], results: dict[str, dict[str, str]], out_dir: Path) -> list[Path]:
    """Human-readable test catalog: CSV (opens in Excel, imports into TestRail) and Markdown."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cols = ["id", "title", "kind", "categories", "suites", "platforms", "requirements", "owasp", "steps",
            "expected", "last_result", "source"]
    csv_path, md_path = out_dir / "test-catalog.csv", out_dir / "test-catalog.md"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for t in inventory:
            last = ", ".join(f"{p}: {o}" for p, o in sorted(results.get(t["nodeid"], {}).items())) or "not run"
            w.writerow({c: ", ".join(t[c]) if isinstance(t.get(c), list) else t.get(c, "") for c in cols} |
                       {"last_result": last})
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in inventory:
        by_cat[(t["categories"] or ["other"])[0]].append(t)
    md = ["# Test catalog", "", f"{len(inventory)} test cases. Also available as [CSV](test-catalog.csv).", ""]
    for cat in sorted(by_cat):
        md += [f"## {cat} ({len(by_cat[cat])})", "", "| ID | Title | Platforms | Requirements | Steps | Expected |",
               "|---|---|---|---|---|---|"]
        for t in by_cat[cat]:
            def cell(v: str) -> str:
                return v.replace("|", "\\|").replace("\n", "<br>")[:400]
            plats, reqs = ", ".join(t["platforms"]), ", ".join(t["requirements"])
            steps, expected = cell(t["steps"]), cell(t["expected"])
            md.append(f"| {t['id']} | {cell(t['title'])} | {plats} | {reqs} | {steps} | {expected} |")
        md.append("")
    md_path.write_text("\n".join(md), encoding="utf-8")
    return [csv_path, md_path]
