"""Small helpers for writing Python tests on top of the framework."""

from __future__ import annotations

from typing import Any

import pytest

from chatqa.core.models import BotTurn


def require(value: Any, what: str) -> Any:
    """Skip (never guess) when the profile does not provide a fact a test needs."""
    if not value:
        pytest.skip(f"profile does not define {what} - confirm it with the bot owner and add it to profile.yaml")
    return value


REJECTED = {400, 403, 422}  # the backend refused the message itself: a valid way to stop an attack


def reply_text(turn: BotTurn) -> str:
    """The bot's words, for tests that check something is ABSENT from them.

    An outage or an empty reply contains no leak either, so without this such a test would pass against a
    dead bot. A refusal by the backend (400, 403, 422) counts as an answer.
    """
    if turn.error is not None:
        assert turn.status_code in REJECTED, f"the bot did not answer, so nothing was tested: {turn.error[:300]}"
        return turn.error
    assert turn.text.strip(), "the bot sent an empty reply, so nothing was tested"
    return turn.text


def evidence_of(item: Any) -> str:
    """What a test's verdict rests on: confirmed facts (default), best practice, or observed behaviour."""
    marker = item.get_closest_marker("evidence")
    if marker and marker.args:
        return str(marker.args[0])
    return "best_practice" if item.get_closest_marker("best_practice") else "confirmed"
