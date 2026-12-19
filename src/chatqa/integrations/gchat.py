"""Post a run summary to a Google Chat space via an incoming webhook. Off unless CHATQA_GCHAT_ENABLED=true."""

from __future__ import annotations

from typing import Any

import httpx

from chatqa.config.settings import Settings


def format_summary(summary: dict[str, Any]) -> str:
    t, meta, lat = summary["totals"], summary["meta"], summary["latency_ms"]
    rate = f"{t['pass_rate']:.0%}" if t["pass_rate"] is not None else "-"
    icon = "✅" if t["failed"] == 0 else "❌"
    lines = [f"{icon} *Chatbot QA* - profile `{meta['profile']}` on `{meta['platform']}`",
             f"Pass rate {rate} · {t['passed']} passed · {t['failed']} failed · {t['skipped']} skipped"]
    if lat["count"]:
        lines.append(f"Latency p95 {lat['p95']:.0f} ms (avg {lat['avg']} ms)")
    if summary["security_findings"]:
        lines.append(f"⚠️ {len(summary['security_findings'])} security finding(s)")
    return "\n".join(lines)


def post_summary(settings: Settings, summary: dict[str, Any]) -> None:
    if not settings.gchat_webhook_url:
        raise ValueError("Google Chat is enabled but GCHAT_WEBHOOK_URL is not set")
    httpx.post(settings.gchat_webhook_url.get_secret_value(), json={"text": format_summary(summary)},
               timeout=15).raise_for_status()
