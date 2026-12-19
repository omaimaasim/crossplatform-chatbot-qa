"""Builds ``reports/summary.json`` + ``reports/summary.html``: pass rate by category and platform,
latency percentiles, intent accuracy and security findings."""

from __future__ import annotations

import html
import json
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from chatqa.reporting import history

CATEGORIES = ["functional", "nlu", "llm_quality", "security", "ui", "visual", "accessibility", "performance",
              "network", "mobile", "compatibility", "api", "localization", "privacy", "analytics"]


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def build_summary(results: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "failed": 0, "skipped": 0})
    by_platform: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "failed": 0, "skipped": 0})
    by_evidence: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "failed": 0, "skipped": 0})
    latencies: list[float] = []
    intent_total = intent_ok = 0
    security_findings = []
    for r in results:
        for cat in r.get("categories") or ["uncategorised"]:
            by_cat[cat][r["outcome"]] += 1
        by_platform[r.get("platform", "?")][r["outcome"]] += 1
        by_evidence[r.get("evidence", "confirmed")][r["outcome"]] += 1
        latencies += r.get("latencies_ms", [])
        for expected, actual in r.get("intent_checks", []):
            intent_total += 1
            intent_ok += expected == actual
        if r["outcome"] == "failed" and "security" in r.get("categories", []):
            security_findings.append({"test": r["nodeid"], "message": r.get("message", "")[:400]})
    totals = {k: sum(r["outcome"] == k for r in results) for k in ("passed", "failed", "skipped")}
    executed = totals["passed"] + totals["failed"]
    return {
        "meta": {**meta, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
        "totals": {**totals, "pass_rate": round(totals["passed"] / executed, 4) if executed else None},
        "by_category": dict(sorted(by_cat.items(), key=lambda kv: (kv[0] not in CATEGORIES, kv[0]))),
        "by_platform": dict(by_platform),
        "by_evidence": dict(by_evidence),
        "latency_ms": {
            "count": len(latencies),
            "avg": round(statistics.fmean(latencies), 1) if latencies else None,
            "p50": round(percentile(latencies, 50), 1), "p90": round(percentile(latencies, 90), 1),
            "p95": round(percentile(latencies, 95), 1), "p99": round(percentile(latencies, 99), 1),
        },
        "intent_accuracy": round(intent_ok / intent_total, 4) if intent_total else None,
        "security_findings": security_findings,
    }


def _table(title: str, rows: dict[str, dict[str, int]]) -> str:
    body = ""
    for name, c in rows.items():
        executed = c["passed"] + c["failed"]
        rate = f"{c['passed'] / executed:.0%}" if executed else "-"
        cls = "ok" if executed and c["failed"] == 0 else ("bad" if c["failed"] else "")
        body += (f"<tr><td>{html.escape(name)}</td><td>{c['passed']}</td><td>{c['failed']}</td>"
                 f"<td>{c['skipped']}</td><td class='{cls}'>{rate}</td></tr>")
    return (f"<h2>{title}</h2><table><tr><th>Name</th><th>Passed</th><th>Failed</th><th>Skipped</th>"
            f"<th>Pass rate</th></tr>{body}</table>")


def _history(summary: dict[str, Any]) -> str:
    trend, flaky = summary.get("trend") or [], summary.get("flaky") or []
    if len(trend) < 2 and not flaky:
        return ""
    bars = "".join(f"<span class='bar' title='{html.escape(t['run_at'])}: {t['pass_rate']:.0%}' "
                   f"style='height:{max(4, int(60 * (t['pass_rate'] or 0)))}px'></span>"
                   for t in trend if t["pass_rate"] is not None)
    rows = "".join(f"<tr><td><code>{html.escape(f['test'])}</code></td><td>{f['failed']} / {f['runs']}</td>"
                   f"<td>{f['flip_rate']:.0%}</td></tr>" for f in flaky) or "<tr><td colspan=3>None</td></tr>"
    return (f"<h2>Trend (last {len(trend)} runs)</h2><div>{bars}</div><h2>Flaky tests</h2><table><tr><th>Test"
            f"</th><th>Failed / runs</th><th>Flip rate</th></tr>{rows}</table>")


def render_html(summary: dict[str, Any]) -> str:
    t, lat, meta = summary["totals"], summary["latency_ms"], summary["meta"]
    rate = f"{t['pass_rate']:.0%}" if t["pass_rate"] is not None else "-"
    intent = f"{summary['intent_accuracy']:.0%}" if summary["intent_accuracy"] is not None else "n/a"
    findings = "".join(f"<li><code>{html.escape(f['test'])}</code><br>{html.escape(f['message'])}</li>"
                       for f in summary["security_findings"]) or "<li>None</li>"
    cards = "".join(f"<div class='card'><span>{k}</span><b>{v}</b></div>" for k, v in [
        ("Pass rate", rate), ("Passed", t["passed"]), ("Failed", t["failed"]), ("Skipped", t["skipped"]),
        ("P95 latency", f"{lat['p95']:.0f} ms" if lat["count"] else "-"), ("Intent accuracy", intent)])
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Chatbot QA summary</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem;color:#1a1a1a}}table{{border-collapse:collapse;margin-bottom:1.5rem}}
td,th{{border:1px solid #d0d5dd;padding:.4rem .8rem;text-align:left}}th{{background:#f2f4f7}}.ok{{color:#067647;font-weight:600}}
.bad{{color:#b42318;font-weight:600}}.cards{{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0 2rem}}
.card{{border:1px solid #d0d5dd;border-radius:10px;padding:1rem 1.25rem;min-width:9rem}}.card span{{display:block;color:#555;font-size:.85rem}}
.card b{{font-size:1.6rem}}.note{{color:#555;font-size:.85rem;margin-top:-1rem}}
.bar{{display:inline-block;width:14px;margin-right:3px;background:#12b76a;vertical-align:bottom}}</style></head><body>
<h1>Chatbot QA summary</h1><p>Profile <b>{html.escape(str(meta.get('profile')))}</b> · platform
<b>{html.escape(str(meta.get('platform')))}</b> · {html.escape(meta['generated_at'])}</p>
<div class="cards">{cards}</div>
{_table("By category", summary["by_category"])}{_table("By platform", summary["by_platform"])}
{_table("By evidence", summary.get("by_evidence", {}))}<p class="note">confirmed = checked against facts
from the bot owner · best_practice = safe and robust on any bot · observed = same as the bot's own earlier
replies, not yet approved</p>{_history(summary)}
<h2>Latency (ms)</h2><table><tr><th>Samples</th><th>Avg</th><th>P50</th><th>P90</th><th>P95</th><th>P99</th></tr>
<tr><td>{lat['count']}</td><td>{lat['avg']}</td><td>{lat['p50']}</td><td>{lat['p90']}</td><td>{lat['p95']}</td>
<td>{lat['p99']}</td></tr></table><h2>Security findings</h2><ul>{findings}</ul></body></html>"""


def write_reports(results: list[dict[str, Any]], meta: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(results, meta)
    if meta.get("history", True):
        history.append(results, meta, out_dir)
        runs = history.load(out_dir, str(meta.get("platform")), profile=meta.get("profile"))
        summary["trend"], summary["flaky"] = history.trend(runs), history.flaky(runs)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    platform = str(meta.get("platform", "all"))
    (out_dir / f"results-{platform}.json").write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_dir / "summary.html").write_text(render_html(summary), encoding="utf-8")
    return summary
