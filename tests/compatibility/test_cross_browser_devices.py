"""Cross-browser and device-emulation compatibility (web). Real-device coverage comes from the
Android/iOS runs and, when enabled, the device cloud (BrowserStack)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, Error, Playwright

from chatqa.drivers.web import WebChatDriver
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
    page = any_browser.new_page()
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
    context = browser.new_context(**descriptor)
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
