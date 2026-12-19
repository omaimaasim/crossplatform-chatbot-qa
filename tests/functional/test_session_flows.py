"""Functional checks that need more than a scripted conversation (session lifecycle, UI state)."""

from __future__ import annotations

import time

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.base import ChatbotDriver
from chatqa.drivers.ui import UIChatDriver
from chatqa.drivers.web import WebChatDriver
from chatqa.evaluators.registry import assert_passed, check
from chatqa.testing import require

pytestmark = pytest.mark.functional


@pytest.mark.smoke
@pytest.mark.platforms("web", "android", "ios")
@pytest.mark.requirement("R-GEN-01")
def test_welcome_message_when_chat_opens(driver: ChatbotDriver, expectations) -> None:
    welcome = require(expectations.welcome_contains, "expectations.welcome_contains")
    assert isinstance(driver, UIChatDriver)
    first = driver.wait_for_any_bot_message()[0]
    assert any(w.lower() in first.lower() for w in welcome), f"welcome message missing, got {first!r}"


@pytest.mark.regression
@pytest.mark.requirement("R-INF-01")
def test_known_question_gets_known_answer(driver: ChatbotDriver, expectations, profile) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    turn = driver.ask(question)
    assert_passed(check(turn, profile, contains=expectations.sample_answer_contains))


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-GEN-06")
def test_restart_button_clears_conversation(web_driver: WebChatDriver, expectations) -> None:
    web_driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    assert web_driver.locator("user_message").count() == 1
    web_driver.restart_conversation()
    web_driver.locator("user_message").first.wait_for(state="detached", timeout=5000)
    assert web_driver.locator("user_message").count() == 0


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-GEN-05")
def test_history_survives_page_reload(web_driver: WebChatDriver, expectations) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    web_driver.ask(question)
    web_driver.page.reload()
    web_driver.open_chat()
    web_driver.locator("user_message").first.wait_for(timeout=5000)
    assert question in web_driver.locator("user_message").first.inner_text()


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-GEN-06")
def test_session_timeout_starts_over(profile, expectations) -> None:
    """Needs `variables.session_timeout_query` (e.g. timeout=1) - a test-environment-only switch."""
    query = require(profile.variables.get("session_timeout_query"), "variables.session_timeout_query")
    expired_text = require(expectations.session_expired_contains, "expectations.session_expired_contains")
    drv = APIChatDriver(profile, transport="rest")
    try:
        res = drv.client.post(f"{drv.endpoint('create_session')}?{query}")
        drv.session_id = res.json()[profile.api.mapping.session_id]
        drv.ask("Hi")
        time.sleep(float(profile.variables.get("session_timeout_wait_s", 1.5)))  # let the session expire
        turn = drv.ask("Where is my order?")
        assert_passed(check(turn, profile, contains_any=expired_text))
    finally:
        drv.quit()
