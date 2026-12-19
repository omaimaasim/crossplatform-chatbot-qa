"""Accessibility (WCAG 2.2 AA): automated axe-core scan plus keyboard and screen-reader basics.

Screen-reader *listening* checks (TalkBack / VoiceOver) can't be fully automated; see
docs/manual-checklists.md for the short manual pass.
"""

from __future__ import annotations

import pytest
from axe_playwright_python.sync_playwright import Axe

from chatqa.drivers.web import WebChatDriver

pytestmark = [pytest.mark.accessibility, pytest.mark.platforms("web")]

BLOCKING_IMPACTS = {"serious", "critical"}


def _violations(drv: WebChatDriver) -> list[str]:
    results = Axe().run(drv.page, options={"runOnly": {"type": "tag",
                                                          "values": ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]}})
    return [f"{v['id']} ({v['impact']}): {v['help']} - {len(v['nodes'])} element(s)"
            for v in results.response["violations"] if v.get("impact") in BLOCKING_IMPACTS]


@pytest.mark.smoke
@pytest.mark.regression
@pytest.mark.requirement("R-UX-03")
@pytest.mark.requirement("BP-09")
def test_no_serious_axe_violations_with_chat_open(web_driver: WebChatDriver) -> None:
    web_driver.ask("Hi")
    problems = _violations(web_driver)
    assert not problems, "\n".join(problems)


@pytest.mark.regression
@pytest.mark.requirement("R-UX-03")
def test_no_serious_axe_violations_in_dark_mode(web_driver: WebChatDriver) -> None:
    web_driver.page.emulate_media(color_scheme="dark")
    web_driver.ask("Hi")
    problems = _violations(web_driver)
    assert not problems, "\n".join(problems)


@pytest.mark.regression
@pytest.mark.requirement("R-UX-03")
def test_chat_works_with_keyboard_only(web_driver: WebChatDriver) -> None:
    page = web_driver.page
    web_driver.close_chat()
    web_driver.locator("launcher").focus()
    page.keyboard.press("Enter")
    web_driver.locator("input").wait_for(state="visible")
    focused = page.evaluate("document.activeElement && document.activeElement.dataset.testid")
    assert focused == web_driver.profile.locator("web", "input").value, f"focus went to {focused}"
    before = web_driver.bot_message_count()
    page.keyboard.type("What are your store hours?")
    page.keyboard.press("Enter")
    web_driver.locator("bot_message").nth(before).wait_for()


@pytest.mark.regression
@pytest.mark.requirement("R-UX-03")
def test_new_messages_are_announced_to_screen_readers(web_driver: WebChatDriver) -> None:
    live = web_driver.locator("messages_list").get_attribute("aria-live")
    assert live in ("polite", "assertive"), f"messages container needs aria-live, has {live!r}"


@pytest.mark.regression
@pytest.mark.requirement("R-UX-03")
def test_controls_have_names_and_touch_size(web_driver: WebChatDriver) -> None:
    """WCAG 2.5.8: targets at least 24x24 CSS px; every button has an accessible name."""
    web_driver.ask("Hi")
    problems = web_driver.page.evaluate("""() => [...document.querySelectorAll('#chat-panel button, #chat-launcher')]
        .filter(b => b.offsetParent !== null)
        .map(b => ({name: b.getAttribute('aria-label') || b.innerText.trim(), r: b.getBoundingClientRect()}))
        .filter(x => !x.name || x.r.width < 24 || x.r.height < 24)
        .map(x => `${x.name || '(no name)'} ${Math.round(x.r.width)}x${Math.round(x.r.height)}`)""")
    assert not problems, problems
