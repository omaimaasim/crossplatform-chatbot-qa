"""Compare today's replies with what ``chatqa discover`` recorded (``discovered/observed_baseline.yaml``).

A failure means the bot's answer CHANGED since discovery, not that it is wrong: evidence is ``observed``.
Rows a person marked ``approved: true`` are reported as confirmed.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from chatqa.discover import clean_reply
from chatqa.drivers.base import ChatbotDriver
from chatqa.evaluators.semantic import get_backend

pytestmark = [pytest.mark.best_practice, pytest.mark.regression, pytest.mark.evidence("observed")]
MIN_SIMILARITY = 0.6


def _rows(profile: Any) -> list[dict[str, Any]]:
    path = Path(profile.root) / "discovered" / "observed_baseline.yaml"
    if not path.exists():
        pytest.skip("no observed baseline: run `chatqa discover` for this profile first")
    return list((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("rows", []))


@pytest.mark.requirement("BP-10")
def test_replies_match_observed_baseline(driver: ChatbotDriver, profile) -> None:
    rows = _rows(profile)
    backend = get_backend()
    changed = []
    driver.open_chat()
    for row in rows:
        with contextlib.suppress(Exception):
            driver.restart_conversation()
        now = clean_reply(driver.ask(row["question"]).text)
        score = backend.similarity(now, row["observed_reply"])
        if score < MIN_SIMILARITY:
            changed.append(f"{row['question']!r} (similarity {score:.2f})\n  then: {row['observed_reply'][:150]}"
                           f"\n  now:  {now[:150]}")
    assert not changed, "Replies changed since discovery (check whether that was intended):\n" + "\n".join(changed)
