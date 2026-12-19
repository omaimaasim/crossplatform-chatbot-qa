"""Attach conversation transcripts, evaluator verdicts and screenshots to the Allure report."""

from __future__ import annotations

import html
import json
from typing import Any

import allure

from chatqa.core.models import Transcript
from chatqa.drivers.base import ChatbotDriver
from chatqa.evaluators.base import EvalResult


def transcript_html(transcript: Transcript) -> str:
    rows = []
    for e in transcript.entries:
        lat = f"<small>{e.latency_ms:.0f} ms</small>" if e.latency_ms is not None else ""
        rows.append(f'<div class="{e.role}"><b>{e.role}</b> {lat}<br>{html.escape(e.text)}</div>')
    style = ("<style>div{margin:6px 0;padding:8px 10px;border-radius:8px;font-family:sans-serif;white-space:pre-wrap}"
             ".user{background:#dbe7ff;margin-left:20%}.bot{background:#eef1f6;margin-right:20%}"
             ".system{background:#fde2e1}</style>")
    return style + "".join(rows)


def attach_transcript(transcript: Transcript, name: str = "Conversation transcript") -> None:
    if not transcript.entries:
        return
    allure.attach(transcript.as_text(), name=f"{name} (text)", attachment_type=allure.attachment_type.TEXT)
    allure.attach(transcript_html(transcript), name=name, attachment_type=allure.attachment_type.HTML)


def attach_evals(results: list[EvalResult], name: str = "Evaluator results") -> None:
    if results:
        allure.attach("\n".join(str(r) for r in results), name=name, attachment_type=allure.attachment_type.TEXT)


def attach_screenshot(driver: ChatbotDriver, name: str = "Screenshot") -> None:
    try:
        png = driver.screenshot()
    except Exception:  # browser/device already gone
        png = None
    if png:
        allure.attach(png, name=name, attachment_type=allure.attachment_type.PNG)


def attach_json(data: Any, name: str) -> None:
    allure.attach(json.dumps(data, indent=2, default=str), name=name, attachment_type=allure.attachment_type.JSON)
