"""Network and resilience: offline, server errors, slow networks, retries.

Web uses Playwright's offline mode and request routing (no real network changes needed).
API uses the profile's fault-injection header (test environments only).
"""

from __future__ import annotations

import time

import pytest
from playwright.sync_api import Route

from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.web import WebChatDriver
from chatqa.testing import require

pytestmark = pytest.mark.network


def _status_text(drv: WebChatDriver) -> str:
    banner = drv.locator("status_banner")
    banner.wait_for(state="visible", timeout=5000)
    return banner.inner_text().lower()


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-02")
def test_offline_shows_message_and_retry_recovers(web_driver: WebChatDriver, expectations, profile) -> None:
    offline_text = require(expectations.offline_contains, "expectations.offline_contains")
    ctx = web_driver.page.context
    ctx.set_offline(True)
    web_driver.locator("input").fill(profile.expectations.sample_question)
    web_driver.locator("send").click()
    assert any(t.lower() in _status_text(web_driver) for t in offline_text)
    ctx.set_offline(False)
    before = web_driver.bot_message_count()
    web_driver.locator("retry").click()  # the unsent message must still be retryable after reconnecting
    web_driver.locator("bot_message").nth(before).wait_for(timeout=profile.waits.reply_timeout_ms)


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-02")
def test_server_error_is_handled_and_retry_works(web_driver: WebChatDriver, expectations, profile) -> None:
    error_text = require(expectations.error_contains, "expectations.error_contains")
    stream_path = require(profile.api.endpoints.stream, "api.endpoints.stream")
    failures = {"left": 1}

    def fail_once(route: Route) -> None:
        if failures["left"]:
            failures["left"] -= 1
            route.fulfill(status=500, body='{"error":"boom"}', content_type="application/json")
        else:
            route.continue_()

    web_driver.page.route(f"**{stream_path}*", fail_once)
    web_driver.locator("input").fill(profile.expectations.sample_question)
    web_driver.locator("send").click()
    assert any(t.lower() in _status_text(web_driver) for t in error_text)
    before = web_driver.bot_message_count()
    web_driver.locator("retry").click()
    web_driver.locator("bot_message").nth(before).wait_for(timeout=profile.waits.reply_timeout_ms)


@pytest.mark.regression
@pytest.mark.platforms("web")
@pytest.mark.requirement("R-UX-02")
def test_slow_network_still_completes(web_driver: WebChatDriver, profile, expectations) -> None:
    stream_path = require(profile.api.endpoints.stream, "api.endpoints.stream")

    def slow(route: Route) -> None:
        time.sleep(2)  # simulated 2 s network delay on the reply request
        route.continue_()

    web_driver.page.route(f"**{stream_path}*", slow)
    turn = web_driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    assert turn.text and turn.latency_ms >= 2000


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.parametrize("fault", ["500", "503"])
@pytest.mark.requirement("R-UX-02", "R-SEC-02")
@pytest.mark.owasp("LLM07")
def test_backend_errors_return_clean_status(api: APIChatDriver, profile, fault: str) -> None:
    header = require(profile.api.fault_header, "api.fault_header")
    api.extra_headers = {header: fault}
    turn = api.ask("hello")
    assert turn.status_code == int(fault)
    assert "Traceback" not in (turn.error or "")


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-UX-02")
def test_websocket_reconnect_keeps_working(profile) -> None:
    if not profile.api.endpoints.websocket:
        pytest.skip("bot has no WebSocket endpoint")
    drv = APIChatDriver(profile, transport="websocket")
    try:
        drv.open_chat()
        assert drv.ask("hi").text
        drv.close_chat()  # simulate a dropped connection
        drv.open_chat()
        assert drv.ask("What are your store hours?").text
    finally:
        drv.quit()
