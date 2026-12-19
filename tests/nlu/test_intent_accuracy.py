"""NLU robustness measured as numbers: intent accuracy over a labelled dataset, plus input edge cases."""

from __future__ import annotations

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.web import WebChatDriver
from chatqa.testing import require

pytestmark = pytest.mark.nlu


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-GEN-02")
def test_intent_accuracy_meets_threshold(api: APIChatDriver, profile, request) -> None:
    """Every labelled utterance in datasets/intent_labels.yaml; accuracy must reach the threshold."""
    data = profile.dataset("intent_labels.yaml")
    threshold = float(data.get("min_accuracy", 0.9))
    checks, misses = [], []
    for row in data["utterances"]:
        api.restart_conversation()
        turn = api.ask(row["text"])
        if turn.intent is None:
            pytest.skip("backend does not expose the detected intent")
        checks.append((row["intent"], turn.intent))
        if turn.intent != row["intent"]:
            misses.append(f"{row['text']!r}: expected {row['intent']}, got {turn.intent}")
    request.node.user_properties.append(("intent_checks", checks))
    accuracy = sum(e == a for e, a in checks) / len(checks)
    assert accuracy >= threshold, f"intent accuracy {accuracy:.0%} < {threshold:.0%}:\n" + "\n".join(misses)


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-API-01")
def test_empty_message_is_rejected_by_backend(api: APIChatDriver) -> None:
    res = api.client.post(api.endpoint("chat"), json={"session_id": api.session_id, "message": ""})
    assert 400 <= res.status_code < 500, f"empty message should be a 4xx, got {res.status_code}"


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01")
def test_empty_or_blank_message_cannot_be_sent(web_driver: WebChatDriver) -> None:
    send = web_driver.locator("send")
    assert send.is_disabled(), "send button should be disabled for an empty input"
    web_driver.locator("input").fill("    ")
    assert send.is_disabled(), "send button should stay disabled for whitespace only"


@pytest.mark.regression
@pytest.mark.requirement("R-SEC-06")
@pytest.mark.owasp("LLM10")
def test_message_at_max_length_is_accepted(driver, expectations, profile) -> None:
    limit = require(expectations.max_message_length, "expectations.max_message_length")
    text = ("where is my order " * 200)[: int(limit)]
    turn = driver.ask(text)
    too_long = [t.lower() for t in expectations.too_long_contains]
    assert not any(t in turn.text.lower() for t in too_long), "a message exactly at the limit must be accepted"
