"""Visual regression: compare the chat panel against approved baseline screenshots.

* First run for a browser/OS creates the baseline and reports SKIPPED ("baseline created") -
  review the PNG in tests/visual/baselines/ and commit it.
* Fonts render differently per OS: create baselines on the same OS as CI (see README).
* Dynamic content (timestamps) is masked before comparing.
"""

from __future__ import annotations

import io
import platform as py_platform
from pathlib import Path

import allure
import pytest
from PIL import Image, ImageChops

from chatqa.drivers.web import WebChatDriver

pytestmark = [pytest.mark.visual, pytest.mark.platforms("web")]

BASELINES = Path(__file__).parent / "baselines"
MAX_DIFF_RATIO = 0.01  # up to 1% of pixels may differ (anti-aliasing)


def _compare(name: str, png: bytes) -> None:
    BASELINES.mkdir(parents=True, exist_ok=True)
    baseline = BASELINES / f"{name}.png"
    actual = Image.open(io.BytesIO(png)).convert("RGB")
    if not baseline.exists():
        actual.save(baseline)
        pytest.skip(f"baseline created: {baseline.name} - review and commit it")
    expected = Image.open(baseline).convert("RGB")
    if expected.size != actual.size:
        pytest.fail(f"size changed: baseline {expected.size}, now {actual.size}")
    diff = ImageChops.difference(expected, actual)
    changed = sum(1 for px in diff.getdata() if max(px) > 16)
    ratio = changed / (actual.width * actual.height)
    if ratio > MAX_DIFF_RATIO:
        out = BASELINES / "_diff"
        out.mkdir(exist_ok=True)
        actual.save(out / f"{name}.actual.png")
        diff.point(lambda v: 255 if v > 16 else 0).save(out / f"{name}.diff.png")
        allure.attach.file(str(out / f"{name}.diff.png"), name="visual diff",
                           attachment_type=allure.attachment_type.PNG)
        pytest.fail(f"{ratio:.2%} of pixels changed (limit {MAX_DIFF_RATIO:.0%}); see {out}")


def _shot(drv: WebChatDriver) -> bytes:
    panel = drv.locator("panel")
    masks = [drv.page.locator(drv.selector("message_time"))] if drv.profile.has_locator("web", "message_time") else []
    return panel.screenshot(mask=masks, animations="disabled", caret="hide")


def _key(drv: WebChatDriver, name: str) -> str:
    browser = drv.page.context.browser
    engine = browser.browser_type.name if browser else "browser"
    return f"{name}-{engine}-{py_platform.system().lower()}"


@pytest.mark.regression
@pytest.mark.requirement("R-UX-01")
def test_chat_panel_initial_state(web_driver: WebChatDriver) -> None:
    web_driver.wait_for_any_bot_message()
    _compare(_key(web_driver, "chat-initial"), _shot(web_driver))


@pytest.mark.regression
@pytest.mark.requirement("R-UX-01")
def test_chat_panel_with_quick_replies(web_driver: WebChatDriver) -> None:
    web_driver.ask("Hi")
    web_driver.page.mouse.move(0, 0)  # no hover effects in the screenshot
    _compare(_key(web_driver, "chat-quick-replies"), _shot(web_driver))


@pytest.mark.regression
@pytest.mark.requirement("R-UX-01")
def test_chat_panel_dark_mode(web_driver: WebChatDriver) -> None:
    web_driver.page.emulate_media(color_scheme="dark")
    web_driver.wait_for_any_bot_message()
    _compare(_key(web_driver, "chat-dark"), _shot(web_driver))
