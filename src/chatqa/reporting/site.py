"""Build the QA lead's Test Summary Report: one self-contained HTML page, published by GitHub Pages.

``python -m chatqa.reporting.site --src docs/sample-results --out _site``

Inputs (all in ``--src``; ``chatqa publish-results`` copies and cleans them from ``reports/``):

* ``results-<platform>.json``  every test with outcome, duration, evidence, requirements, OWASP ids
* ``<platform>-summary.json``  totals and latency per platform
* ``coverage.json``            requirements traceability and OWASP LLM Top 10 coverage
* ``inventory.json``           test titles, steps and expected results
* ``report-context.json``      the human part: bot, release, defects, scope, risks, next steps, gate targets

Only the standard library is used, so the Pages workflow needs no installs.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CATEGORY_NAMES = {
    "functional": "Conversation flows", "nlu": "Language understanding", "llm_quality": "Answer quality (GenAI)",
    "security": "Security & safety", "ui": "UI / UX", "visual": "Visual regression", "accessibility": "Accessibility",
    "performance": "Performance", "network": "Network resilience", "mobile": "Mobile behaviour",
    "compatibility": "Cross-browser & devices", "api": "API contract", "localization": "Localization",
    "privacy": "Privacy & data", "analytics": "Analytics", "best_practice": "Best-practice checks",
    "uncategorised": "Other",
}
APPENDIX = [
    ("web-dashboard.html", "Web run dashboard"), ("api-dashboard.html", "API run dashboard"),
    ("coverage.html", "Coverage report"), ("test-catalog.csv", "Test catalog (CSV, Excel / TestRail ready)"),
    ("test-catalog.md", "Test catalog (Markdown)"), ("audit.md", "Production-conversation audit sample"),
    ("discovery-report.md", "Discovery report"),
]


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _split(nodeid: str) -> tuple[str, str]:
    """``test_x[variant]`` -> (test_x, variant); ``test_conversation[SEC_004[p3]]`` -> (SEC_004, p3)."""
    name = nodeid.split("::")[-1]
    if name.startswith("test_conversation[") and name.endswith("]"):
        name = name[len("test_conversation["):-1]
    tid = name.split("[")[0]
    variant = name[len(tid):].strip("[]")
    if "\\U" in variant or "\\u" in variant:  # pytest escapes emoji in ids
        variant = variant.encode("ascii", "backslashreplace").decode("unicode_escape")
    return tid, variant


def _reason(message: str) -> str:
    m = re.search(r"Skipped: (.*?)['\"]?\)?$", message)
    text = (m.group(1) if m else message).strip()
    only = re.match(r"runs on (.+) only", text)
    return f"Not applicable here: {only.group(1)} test" if only else text


def collect(src: Path) -> dict[str, Any]:
    ctx = _load(src / "report-context.json", {})
    inventory = {t["id"]: t for t in _load(src / "inventory.json", [])}
    coverage = _load(src / "coverage.json", {})
    platforms: dict[str, Any] = {}
    tests: list[dict[str, Any]] = []
    for f in sorted(src.glob("results-*.json")):
        platform = f.stem.removeprefix("results-")
        summary = _load(src / f"{platform}-summary.json", {})
        platforms[platform] = {"totals": summary.get("totals", {}), "latency": summary.get("latency_ms", {}),
                               "intent_accuracy": summary.get("intent_accuracy")}
        for r in _load(f, []):
            tid, variant = _split(r["nodeid"])
            inv = inventory.get(tid, {})
            tests.append({
                "id": tid, "variant": variant, "title": inv.get("title")
                or tid.removeprefix("test_").replace("_", " ").capitalize(),
                "area": (r.get("categories") or ["best_practice" if r.get("evidence") != "confirmed"
                                                  else "uncategorised"])[0], "platform": platform,
                "outcome": r["outcome"], "duration": r.get("duration_s", 0), "evidence": r.get("evidence", "confirmed"),
                "requirements": r.get("requirements", []), "owasp": r.get("owasp", []),
                "message": _reason(r.get("message", "")) if r["outcome"] == "skipped" else r.get("message", "")[:1500],
                "steps": inv.get("steps", ""), "expected": inv.get("expected", ""),
                "description": inv.get("description", ""), "source": inv.get("source", ""),
            })
    return {"context": ctx, "platforms": platforms, "tests": tests, "coverage": coverage,
            "gate": gate(ctx, platforms, tests, coverage),
            "generated_at": datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")}


def gate(ctx: dict[str, Any], platforms: dict[str, Any], tests: list[dict[str, Any]],
         coverage: dict[str, Any]) -> dict[str, Any]:
    """The release gate: each criterion with target, actual and pass/fail; then the verdict."""
    targets = ctx.get("gate", {})
    executed = [t for t in tests if t["outcome"] in ("passed", "failed")]
    failed = [t for t in executed if t["outcome"] == "failed"]
    rate = (len(executed) - len(failed)) / len(executed) if executed else 0
    reqs = coverage.get("requirements", [])
    high = [r for r in reqs if r.get("extra", {}).get("priority") == "high"]
    high_ok = [r for r in high if r["status"] == "PASSING"]
    timed = [p["latency"] for p in platforms.values() if p["latency"].get("count")]
    p95 = max((t.get("p95") or 0) for t in timed) if timed else None
    open_critical = [d for d in ctx.get("defects", []) if d.get("status") != "Fixed" and d.get("severity") in
                     ("Critical", "High")]
    has_cov = bool(coverage.get("totals", {}).get("requirements"))
    rows = [
        ("Pass rate of executed tests", f"≥ {targets.get('pass_rate', 95)}%", f"{rate:.1%}",
         rate * 100 >= targets.get("pass_rate", 95), True),
        ("High-priority requirements passing", "100%", f"{len(high_ok)} / {len(high)}",
         len(high_ok) == len(high), True),
        ("Security & safety failures", "0", str(sum(t["area"] == "security" for t in failed)),
         not any(t["area"] == "security" for t in failed), True),
        ("Accessibility failures (WCAG 2.2 AA)", "0", str(sum(t["area"] == "accessibility" for t in failed)),
         not any(t["area"] == "accessibility" for t in failed), True),
        ("P95 response time", f"≤ {targets.get('p95_ms', 2500)} ms",
         f"{p95:.0f} ms" if p95 is not None else "not measured (see latency test)",
         p95 is None or p95 <= targets.get("p95_ms", 2500), p95 is not None),
        ("Open critical / high defects", "0", str(len(open_critical)), not open_critical, True),
        ("Requirements with at least one test", "100%",
         f"{coverage.get('totals', {}).get('requirement_coverage', 0):.0%}",
         coverage.get("totals", {}).get("requirement_coverage", 0) >= 1, False),
        ("OWASP LLM Top 10 risks tested", "8 / 10 (2 not testable from chat)",
         f"{coverage.get('totals', {}).get('owasp_covered', 0)} / 10",
         coverage.get("totals", {}).get("owasp_covered", 0) >= 8, False),
    ]
    if not has_cov:  # a bot with no confirmed requirements yet: traceability rows do not apply
        rows = [r for r in rows if not r[0].startswith(("Requirements", "OWASP", "High-priority"))]
    criteria = [{"name": n, "target": tg, "actual": a, "ok": ok, "blocking": b} for n, tg, a, ok, b in rows]
    if any(not c["ok"] and c["blocking"] for c in criteria):
        verdict, why = "NO-GO", "a blocking release criterion is not met"
    elif ctx.get("risks") or any(not c["ok"] for c in criteria):
        verdict, why = "GO WITH RISKS", "all blocking criteria are met; the open risks below are accepted, not hidden"
    else:
        verdict, why = "GO", "every release criterion is met"
    return {"criteria": criteria, "verdict": verdict, "why": why, "pass_rate": rate,
            "executed": len(executed), "failed": len(failed)}


def build(src: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    if src.resolve() != out.resolve():
        for f in src.iterdir():
            if f.is_file() and f.name not in ("README.md", "index.html"):  # subfolders are built separately
                shutil.copy2(f, out / f.name)
    data = collect(src)
    data["appendix"] = [{"href": h, "label": label} for h, label in APPENDIX if (out / h).exists()]
    for sub_src in sorted(d for d in src.iterdir() if d.is_dir() and any(d.glob("results-*.json"))):
        build(sub_src, out / sub_src.name)  # another bot: its own report page, linked from this one
        sub_title = _load(sub_src / "report-context.json", {}).get("title", sub_src.name)
        data["appendix"].insert(0, {"href": f"{sub_src.name}/index.html", "label": f"Report: {sub_title}"})
    data["areas"] = CATEGORY_NAMES
    title = data["context"].get("title", "Chatbot QA - Test Summary Report")
    page = TEMPLATE.replace("__TITLE__", title).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    index = out / "index.html"
    index.write_text(page, encoding="utf-8")
    return index


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the test summary report site.")
    ap.add_argument("--src", type=Path, default=Path("docs/sample-results"))
    ap.add_argument("--out", type=Path, default=Path("_site"))
    args = ap.parse_args()
    print(build(args.src, args.out))


TEMPLATE = (Path(__file__).with_name("report_template.html")).read_text(encoding="utf-8")

if __name__ == "__main__":
    main()
