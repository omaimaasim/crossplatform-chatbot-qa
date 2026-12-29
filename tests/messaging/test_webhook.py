"""What only messaging bots can get wrong: forged messages, repeated deliveries, platform limits.

Run with ``--platform api --transport slack`` (or ``whatsapp``, ``teams``), or set ``api.transport``.
"""

from __future__ import annotations

import time

import pytest

from chatqa.drivers.base import ChatbotDriver
from chatqa.drivers.messaging import MessagingDriver
from chatqa.i18n import probe

pytestmark = [pytest.mark.api, pytest.mark.regression, pytest.mark.best_practice, pytest.mark.platforms("api"),
              pytest.mark.evidence("best_practice")]


@pytest.fixture
def messenger(driver: ChatbotDriver) -> MessagingDriver:
    if not isinstance(driver, MessagingDriver):
        pytest.skip("for messaging bots only (transport slack, whatsapp or teams)")
    return driver


def _hello(driver: MessagingDriver) -> str:
    return probe(driver.profile, "hello") or "Hello"


@pytest.mark.requirement("MSG-01")
def test_forged_message_is_rejected(messenger: MessagingDriver) -> None:
    """Without this check anyone who finds the webhook address can write to the bot as any user."""
    if messenger.transport == "teams":
        pytest.skip("only Microsoft can sign Teams messages, so the test build has this check switched off")
    if not messenger.channel.secret:
        pytest.skip("the profile sets no secret_env, so this test build does not check signatures")
    event = messenger.new_event(_hello(messenger))
    good = messenger.channel.sign(b"another body")
    for name, signature in {"wrong": good, "missing": {}}.items():
        res = messenger.deliver(event, signature)
        assert 400 <= res.status_code < 500, f"{name} signature was accepted (HTTP {res.status_code})"
    time.sleep(messenger.profile.waits.stable_ms / 1000)
    assert not messenger.received, "the bot answered a forged message"


@pytest.mark.requirement("MSG-02")
def test_repeated_delivery_is_answered_once(messenger: MessagingDriver) -> None:
    """Platforms send a message again when the bot is slow to confirm it. It must not act twice."""
    event = messenger.new_event(_hello(messenger))
    messenger._text, messenger._sent_ms = _hello(messenger), messenger._now_ms()
    messenger.deliver(event).raise_for_status()
    once = len(messenger.wait_for_bot_reply().messages)
    for _ in range(2):
        messenger.deliver(event).raise_for_status()
    time.sleep(max(2 * messenger.profile.waits.stable_ms, 1000) / 1000)
    assert len(messenger.received) == once, f"{once} message(s) first, {len(messenger.received)} after the repeats"


@pytest.mark.requirement("MSG-03")
def test_messages_fit_the_platform(messenger: MessagingDriver) -> None:
    for key in ("hello", "help"):
        for message in messenger.ask(probe(messenger.profile, key) or "Hello").messages:
            assert not messenger.channel.problems(message), messenger.channel.problems(message)
