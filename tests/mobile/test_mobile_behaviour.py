"""Mobile-only behaviour on a real device / emulator / simulator (Appium).

Some checks need an installed app (mode native/webview) and skip in browser mode.
Real incoming calls and push notifications are covered by docs/manual-checklists.md.
"""

from __future__ import annotations

import pytest

from chatqa.drivers.mobile import AppiumChatDriver
from chatqa.testing import require

pytestmark = [pytest.mark.mobile, pytest.mark.platforms("android", "ios")]


@pytest.fixture
def mobile(driver) -> AppiumChatDriver:
    assert isinstance(driver, AppiumChatDriver)
    return driver


@pytest.mark.regression
@pytest.mark.requirement("R-UX-04")
def test_input_stays_visible_above_keyboard(mobile: AppiumChatDriver) -> None:
    field = mobile._first("input")
    field.click()  # opens the on-screen keyboard
    rect, screen = mobile.element_rect("input"), mobile.window_size()
    assert rect["y"] + rect["height"] <= screen["height"], f"input hidden: {rect} on {screen}"
    mobile.hide_keyboard()


@pytest.mark.regression
@pytest.mark.requirement("R-UX-04", "R-GEN-05")
def test_rotation_keeps_the_conversation(mobile: AppiumChatDriver, expectations) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    mobile.ask(question)
    count = mobile.bot_message_count()
    try:
        mobile.rotate("LANDSCAPE")
        assert mobile.bot_message_count() >= count
        assert mobile._visible("input"), "input not visible in landscape"
    finally:
        mobile.rotate("PORTRAIT")


@pytest.mark.regression
@pytest.mark.requirement("R-UX-02")
def test_reply_survives_app_going_to_background(mobile: AppiumChatDriver, expectations) -> None:
    mobile.send_message(require(expectations.sample_question, "expectations.sample_question"))
    mobile.background_app(3)  # skips in browser mode (needs an installed app)
    turn = mobile.wait_for_bot_reply()
    assert turn.text


@pytest.mark.regression
@pytest.mark.requirement("R-GEN-05")
def test_history_kept_after_app_relaunch(mobile: AppiumChatDriver, expectations) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    mobile.ask(question)
    mobile.relaunch_app()  # skips in browser mode
    mobile.open_chat()
    assert any(question in t for t in [mobile._text_of(e) for e in mobile._find_all("user_message")])
