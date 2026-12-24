"""Cross-browser and device-emulation compatibility (web). Real-device coverage comes from the
Android/iOS runs and, when enabled, the device cloud (BrowserStack)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Error, Page, Playwright

from chatqa.drivers.web import WebChatDriver, context_options
from chatqa.evaluators.registry import assert_passed, check
from chatqa.testing import require

pytestmark = [pytest.mark.compatibility, pytest.mark.platforms("web")]

DEVICES = ["iPhone 13", "Pixel 7", "iPad Mini", "Galaxy S9+"]


@pytest.fixture(params=["chromium", "firefox", "webkit"])
def any_browser(request: pytest.FixtureRequest, playwright_instance: Playwright, profile) -> Iterator[Browser]:
    if request.param not in profile.web.browsers:
        pytest.skip(f"{request.param} not in profile.web.browsers")
    try:
        b = getattr(playwright_instance, request.param).launch()
    except Error as exc:
        pytest.skip(f"{request.param} not installed (run `playwright install {request.param}`): {exc.message[:80]}")
    yield b
    b.close()


@pytest.mark.regression
@pytest.mark.requirement("R-UX-04")
def test_core_flow_in_every_browser(any_browser: Browser, profile, expectations) -> None:
    page = any_browser.new_page(**context_options(profile))
    try:
        drv = WebChatDriver(profile, page)
        drv.open_chat()
        turn = drv.ask(require(expectations.sample_question, "expectations.sample_question"))
        assert_passed(check(turn, profile, contains=expectations.sample_answer_contains))
    finally:
        page.close()


@pytest.mark.regression
@pytest.mark.parametrize("device", DEVICES)
@pytest.mark.requirement("R-UX-04")
def test_chat_fits_mobile_and_tablet_screens(browser: Browser, playwright_instance: Playwright, profile,
                                             expectations, device: str) -> None:
    descriptor = dict(playwright_instance.devices[device])
    descriptor.pop("default_browser_type", None)
    context = browser.new_context(**descriptor, **context_options(profile))
    try:
        page = context.new_page()
        drv = WebChatDriver(profile, page)
        drv.open_chat()
        box = drv.locator("panel").bounding_box()
        vw, vh = page.viewport_size["width"], page.viewport_size["height"]  # type: ignore[index]
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= vw + 1, f"panel off-screen: {box} in {vw}x{vh}"
        assert box["y"] >= 0 and box["y"] + box["height"] <= vh + 1
        turn = drv.ask(require(expectations.sample_question, "expectations.sample_question"))
        assert turn.text
    finally:
        context.close()


@pytest.mark.regression
@pytest.mark.requirement("R-UX-04")
def test_chat_works_inside_an_iframe(page: Page, profile) -> None:
    """Many real widgets live in an iframe: embed the demo bot in a host page and talk to it there."""
    if not profile.mock_server.autostart:
        pytest.skip("embeds the bundled demo bot only; a real bot's iframe is set with web.frame")
    host = f'<h1>Shop</h1><iframe id="chat-frame" src="{profile.web.url}" width="900" height="700"></iframe>'
    page.route("**/host.html", lambda route: route.fulfill(body=host, content_type="text/html"))
    embedded = profile.model_copy(update={"web": profile.web.model_copy(update={"frame": "#chat-frame"}),
                                          "root": profile.root, "locators": profile.locators})
    drv = WebChatDriver(embedded, page, url=profile.web.url.rstrip("/") + "/host.html")
    drv.open_chat()
    turn = drv.ask("What are your store hours?")
    assert_passed(check(turn, profile, contains="9 AM"))
    assert drv.evaluate("location.pathname") != "/host.html", "scripts must run inside the iframe"
