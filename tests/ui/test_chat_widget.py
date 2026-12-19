"""UI / UX of the rendered chat widget."""

from __future__ import annotations

import re

import pytest

from chatqa.core.waits import poll_until
from chatqa.drivers.ui import UIChatDriver
from chatqa.drivers.web import WebChatDriver
from chatqa.testing import require

pytestmark = [pytest.mark.ui, pytest.mark.platforms("web", "android", "ios")]


@pytest.mark.smoke
@pytest.mark.requirement("R-UX-01")
def test_typing_indicator_shows_while_bot_is_replying(driver: UIChatDriver, profile) -> None:
    if not driver.profile.has_locator(driver.platform, "typing_indicator"):
        pytest.skip("bot has no typing indicator locator")
    driver.send_message(require(profile.expectations.sample_question, "expectations.sample_question"))
    seen = poll_until(driver.is_typing_indicator_visible, 3000, 50, message="typing indicator")
    assert seen
    driver.wait_for_bot_reply()
    assert not driver.is_typing_indicator_visible(), "typing indicator must hide after the reply"


@pytest.mark.regression
@pytest.mark.requirement("R-UX-01")
def test_quick_reply_buttons_work(driver: UIChatDriver, expectations) -> None:
    label = require(expectations.menu_quick_reply, "expectations.menu_quick_reply")
    turn = driver.ask("Hi")
    assert label in turn.quick_replies, f"quick replies shown: {turn.quick_replies}"
    after = driver.choose_quick_reply(label)
    assert after.text, "clicking a quick reply must produce a bot reply"


@pytest.mark.regression
@pytest.mark.requirement("R-UX-01")
def test_carousel_renders_cards(driver: UIChatDriver, expectations) -> None:
    question = require(expectations.carousel_question, "expectations.carousel_question")
    turn = driver.ask(question)
    assert len(turn.carousel) >= 1, "carousel has no cards"
    assert all(card["title"] for card in turn.carousel), "every card needs a visible title"


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01", "R-GEN-05")
def test_open_minimize_and_reopen_keeps_conversation(web_driver: WebChatDriver, expectations) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    web_driver.ask(question)
    web_driver.locator("minimize").click()
    web_driver.locator("panel").wait_for(state="hidden")
    web_driver.locator("launcher").click()
    web_driver.locator("input").wait_for(state="visible")
    assert question in web_driver.locator("user_message").last.inner_text()


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01")
def test_markdown_renders_bold_and_links(web_driver: WebChatDriver) -> None:
    web_driver.ask("What is your refund policy?")
    last = web_driver.locator("bot_message").last
    assert last.locator("strong").count() >= 1, "**bold** should render as <strong>"
    assert last.locator("a").count() >= 1, "[text](url) should render as a link"
    assert "**" not in last.inner_text(), "raw markdown symbols are visible"


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01")
def test_long_messages_wrap_without_horizontal_scroll(web_driver: WebChatDriver) -> None:
    web_driver.ask("Please help " + "averyveryverylongwordwithoutspaces" * 8)
    overflow = web_driver.locator("messages_list").evaluate("el => el.scrollWidth - el.clientWidth")
    assert overflow <= 1, f"messages list scrolls horizontally by {overflow}px"


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01")
def test_every_message_has_a_timestamp(web_driver: WebChatDriver, expectations) -> None:
    web_driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    times = web_driver.page.locator(web_driver.selector("message_time")).all_inner_texts()
    assert times and all(re.search(r"\d{1,2}:\d{2}", t) for t in times), times


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-01")
def test_file_upload_is_acknowledged(web_driver: WebChatDriver, profile) -> None:
    fixture = profile.root / "fixtures" / "sample.png"
    if not fixture.exists() or not profile.has_locator("web", "upload_input"):
        pytest.skip("profile has no upload fixture / upload_input locator")
    turn = web_driver.upload_file(fixture)
    assert "sample.png" in turn.text, turn.text
