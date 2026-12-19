"""Analytics: the right events fire for the right user actions."""

from __future__ import annotations

import pytest

from chatqa.core.waits import poll_until
from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.web import WebChatDriver
from chatqa.testing import require

pytestmark = pytest.mark.analytics


def _events(api: APIChatDriver, session_id: str) -> list[str]:
    return [e["event"] for e in api.get("analytics", session_id=session_id).json()["events"]]


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-ANA-01")
def test_conversation_events_are_tracked(api: APIChatDriver, expectations) -> None:
    require(expectations.analytics_events, "expectations.analytics_events")
    if not api.has_endpoint("analytics"):
        pytest.skip("no analytics endpoint")
    api.ask("hello")
    api.ask("blorp zzz")  # fallback
    api.ask("talk to a human")  # handoff
    events = _events(api, api.session_id or "")
    for expected in ("conversation_started", "intent_matched", "fallback", "handoff"):
        if expected in expectations.analytics_events:
            assert expected in events, f"'{expected}' not tracked; got {events}"


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-ANA-01")
def test_feedback_click_is_tracked(web_driver: WebChatDriver, profile, expectations) -> None:
    if "feedback_submitted" not in expectations.analytics_events or not profile.has_locator("web", "feedback_up"):
        pytest.skip("bot has no feedback buttons / event")
    web_driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    web_driver.locator("feedback_up").last.click()
    session_id = web_driver.page.evaluate("localStorage.getItem('shopbot_session_id')")
    if not session_id:
        pytest.skip("cannot read the session id from this web client")
    api = APIChatDriver(profile, transport="rest")
    try:
        poll_until(lambda: "feedback_submitted" in _events(api, session_id), 5000, message="feedback event")
    finally:
        api.quit()
