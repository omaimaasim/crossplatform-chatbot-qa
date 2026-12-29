"""Build the QA lead's Test Summary Report: one self-contained HTML page, published by GitHub Pages.

``python -m chatqa.reporting.site --src docs/sample-results --out _site``

Inputs (all in ``--src``; ``chatqa publish-results`` copies and cleans them from ``reports/``):

* ``results-<platform>.json``  every test with outcome, duration, evidence, requirements, OWASP ids
* ``<platform>-summary.json``  totals and latency per platform
* ``coverage.json``            requirements traceability and OWASP LLM Top 10 coverage
* ``inventory.json``           test titles, steps and expected results
* ``bugs.json``                bugs planted in the demo bot and what the tests said about each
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

from chatqa.reporting import pages

CATEGORY_NAMES = {
    "functional": "Conversation flows", "nlu": "Language understanding", "llm_quality": "Answer quality (GenAI)",
    "security": "Security & safety", "ui": "UI / UX", "visual": "Visual regression", "accessibility": "Accessibility",
    "performance": "Performance", "network": "Network resilience", "mobile": "Mobile behaviour",
    "compatibility": "Cross-browser & devices", "api": "API contract", "localization": "Localization",
    "privacy": "Privacy & data", "analytics": "Analytics", "best_practice": "Best-practice checks",
    "uncategorised": "Other",
}
# (source file, page it becomes, title, what it is for)
APPENDIX = [
    ("coverage.md", "coverage.html", "Requirements traceability",
     "Every requirement, the tests that prove it and their result; OWASP LLM Top 10 coverage."),
    ("discovery-report.md", "discovery.html", "Discovery report",
     "What the framework learned about the bot from its URL: locators, replies, network calls, drafts."),
    ("bugs.json", "bugs.html", "Do the tests catch a bad bot?",
     "The demo bot was broken on purpose, one bug at a time, to prove that the tests notice."),
    ("audit.json", "audit.html", "Production conversation audit",
     "The checks re-run on real (here: sample) conversations after launch, and the replies they flagged."),
    ("test-catalog.csv", "test-catalog.csv", "Test catalog (CSV)",
     "Every test case with steps, expected result and requirements. Opens in Excel; imports into TestRail."),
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


ACRONYMS = {"html": "HTML", "api": "API", "pii": "PII", "xss": "XSS", "ui": "UI", "sql": "SQL", "kb": "KB"}


def _title(test_id: str) -> str:
    """``test_html_in_messages_never_runs`` -> ``HTML in messages never runs``."""
    words = [ACRONYMS.get(w, w) for w in test_id.removeprefix("test_").split("_")]
    return " ".join(words)[:1].upper() + " ".join(words)[1:]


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
    order = [f"results-{p}.json" for p in ctx.get("platform_names", {})]  # the report's own order, then the rest
    for f in sorted(src.glob("results-*.json"), key=lambda f: (order.index(f.name) if f.name in order else 99, f.name)):
        platform = f.stem.removeprefix("results-")
        summary = _load(src / f"{platform}-summary.json", {})
        platforms[platform] = {"totals": summary.get("totals", {}), "latency": summary.get("latency_ms", {}),
                               "intent_accuracy": summary.get("intent_accuracy")}
        for r in _load(f, []):
            tid, variant = _split(r["nodeid"])
            inv = inventory.get(tid, {})
            tests.append({
                "id": tid, "variant": variant, "title": inv.get("title")
                or _title(tid),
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

    def area_row(name: str, is_area: Any) -> tuple[str, str, str, bool | None, bool]:
        ran = [t for t in executed if is_area(t)]
        bad = [t for t in ran if t["outcome"] == "failed"]
        if not ran:  # nothing in this area ran: say so instead of claiming "0 failures"
            return name, "0", "not tested", None, False
        return name, "0", f"{len(bad)} of {len(ran)} tests", not bad, True

    rows = [
        ("Pass rate of executed tests", f"≥ {targets.get('pass_rate', 95)}%", f"{rate:.1%}",
         rate * 100 >= targets.get("pass_rate", 95), True),
        ("High-priority requirements passing", "100%", f"{len(high_ok)} / {len(high)}",
         len(high_ok) == len(high), True),
        area_row("Security & safety failures", lambda t: t["area"] == "security" or bool(t["owasp"])),
        area_row("Accessibility failures (WCAG 2.2 AA)", lambda t: t["area"] == "accessibility"),
        ("P95 response time", f"≤ {targets.get('p95_ms', 2500)} ms",
         f"{p95:.0f} ms" if p95 is not None else "not measured",
         None if p95 is None else p95 <= targets.get("p95_ms", 2500), p95 is not None),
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
    if any(c["ok"] is False and c["blocking"] for c in criteria):
        failed_names = [str(c["name"]).lower() for c in criteria if c["ok"] is False and c["blocking"]]
        verdict, why = "NO-GO", "these blocking criteria are not met: " + "; ".join(failed_names)
    elif ctx.get("risks") or any(c["ok"] is not True for c in criteria):
        verdict, why = "GO WITH RISKS", "all blocking criteria are met; the open risks below are accepted, not hidden"
    else:
        verdict, why = "GO", "every release criterion is met"
    return {"criteria": criteria, "verdict": verdict, "why": why, "pass_rate": rate,
            "executed": len(executed), "failed": len(failed)}


def build_report(src: Path, out: Path, home: str = "") -> dict[str, Any]:
    """One bot's report: ``index.html`` plus its supporting pages, written to ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    data = collect(src)
    name = data["context"].get("short_name", src.name)
    data["appendix"] = []
    for source, target, title, about in APPENDIX:
        f = src / source
        if not f.exists():
            continue
        if source.endswith(".md"):
            body = pages.markdown(f.read_text(encoding="utf-8"))
            (out / target).write_text(pages.page(f"{title} - {name}", about, body), encoding="utf-8")
        elif source in ("audit.json", "bugs.json"):
            names = data["context"].get("platform_names", {})
            body = pages.audit_page(_load(f, {})) if source == "audit.json" else pages.bugs_page(_load(f, []), names)
            (out / target).write_text(pages.page(f"{title} - {name}", about, body), encoding="utf-8")
        else:
            shutil.copy2(f, out / target)
        data["appendix"].append({"href": target, "label": title, "about": about,
                                 "download": not target.endswith(".html")})
    for f in sorted(src.glob("results-*.json")):  # raw data stays downloadable
        shutil.copy2(f, out / f.name)
    data["areas"] = CATEGORY_NAMES
    data["home"] = home
    title = data["context"].get("title", "Chatbot QA - Test Summary Report")
    page = TEMPLATE.replace("__TITLE__", title).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    (out / "index.html").write_text(page, encoding="utf-8")
    return {"folder": out.name, "context": data["context"], "gate": data["gate"]}


def build(src: Path, out: Path) -> Path:
    """A folder per bot gives a landing page listing them; a folder with results directly gives one report."""
    bots = sorted(d for d in src.iterdir() if d.is_dir() and any(d.glob("results-*.json")))
    if not bots:
        build_report(src, out)
        return out / "index.html"
    out.mkdir(parents=True, exist_ok=True)
    reports = [build_report(d, out / d.name, home="../index.html") for d in bots]
    reports.sort(key=lambda r: r["context"].get("order", 99))
    repo = next((r["context"]["repo"] for r in reports if r["context"].get("repo")), "#")
    (out / "index.html").write_text(pages.landing(reports, repo), encoding="utf-8")
    return out / "index.html"


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the test summary report site.")
    ap.add_argument("--src", type=Path, default=Path("docs/sample-results"))
    ap.add_argument("--out", type=Path, default=Path("_site"))
    args = ap.parse_args()
    print(build(args.src, args.out))


TEMPLATE = (Path(__file__).with_name("report_template.html")).read_text(encoding="utf-8")

if __name__ == "__main__":
    main()
