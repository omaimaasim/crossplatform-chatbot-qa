"""Pytest wiring: CLI options, profile + driver fixtures, the mock-bot server, platform
filtering, failure artefacts (transcript + screenshot) and the results collector."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Generator, Iterator
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, Page, Playwright, sync_playwright

from chatqa.config.profile import Profile, load_profile
from chatqa.config.settings import PROJECT_ROOT, Platform, Settings
from chatqa.core.exceptions import ProfileError, UnsupportedOperation
from chatqa.core.logging import configure_logging, new_correlation_id
from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.base import ChatbotDriver
from chatqa.drivers.factory import create_driver
from chatqa.drivers.web import WebChatDriver, context_options
from chatqa.reporting.allure_helpers import attach_screenshot, attach_transcript
from chatqa.reporting.collector import ResultCollector


# --------------------------------------------------------------------------- #
# options                                                                     #
# --------------------------------------------------------------------------- #
def pytest_addoption(parser: pytest.Parser) -> None:
    g = parser.getgroup("chatqa")
    g.addoption("--platform", default=os.getenv("CHATQA_PLATFORM", "web"), choices=[p.value for p in Platform])
    g.addoption("--profile", default=os.getenv("CHATBOT_PROFILE", "mockbot"))
    g.addoption("--env", default=os.getenv("CHATQA_ENV", "local"))
    g.addoption("--browser-name", default=os.getenv("CHATQA_BROWSER", "chromium"),
                choices=["chromium", "firefox", "webkit"])
    g.addoption("--headed", action="store_true", default=False)
    g.addoption("--transport", default=None, choices=["rest", "sse", "websocket"], help="API transport override")


def pytest_configure(config: pytest.Config) -> None:
    configure_logging(os.getenv("CHATQA_LOG_LEVEL", "WARNING"))
    settings = _settings(config)
    if not hasattr(config, "workerinput"):  # only the controller process writes the summary
        config.pluginmanager.register(
            ResultCollector(settings, config.getoption("--platform"), config.getoption("--profile")),
            "chatqa_collector")


def _settings(config: pytest.Config) -> Settings:
    os.environ["CHATBOT_PROFILE"] = config.getoption("--profile")
    os.environ["CHATQA_PLATFORM"] = config.getoption("--platform")
    os.environ["CHATQA_ENV"] = config.getoption("--env")
    os.environ["CHATQA_BROWSER"] = config.getoption("--browser-name")
    from chatqa.config.settings import get_settings

    get_settings.cache_clear()
    return get_settings()


# --------------------------------------------------------------------------- #
# the bundled mock bot                                                        #
# --------------------------------------------------------------------------- #
_MOCK_SERVER = pytest.StashKey[subprocess.Popen[bytes]]()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session: pytest.Session) -> None:
    """Start the mock bot when the profile asks for it and nothing is listening yet.

    Only the controlling process does this. With pytest-xdist, a worker that owned the server would stop
    it as soon as its own tests were done, while the other workers were still using it.
    """
    config = session.config
    if hasattr(config, "workerinput") or config.option.collectonly:
        return
    try:
        settings = _settings(config)
        ms = load_profile(settings.profile, settings).mock_server
    except ProfileError:
        return  # the `profile` fixture reports this properly
    if not ms.autostart or _port_open(ms.host, ms.port):
        return
    log_dir = PROJECT_ROOT / "reports"
    log_dir.mkdir(exist_ok=True)
    with open(log_dir / "mockbot.log", "wb") as out:
        proc = subprocess.Popen([sys.executable, "-m", ms.module, "--host", ms.host, "--port", str(ms.port)],
                                cwd=PROJECT_ROOT, stdout=out, stderr=subprocess.STDOUT)
    config.stash[_MOCK_SERVER] = proc
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"http://{ms.host}:{ms.port}/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.2)  # server still starting
    pytest.exit("Mock bot did not start within 30 s (see reports/mockbot.log)", returncode=3)


def pytest_unconfigure(config: pytest.Config) -> None:
    """Runs after every worker has finished, so nothing is still talking to the mock bot."""
    proc = config.stash.get(_MOCK_SERVER, None)
    if proc is not None:
        proc.terminate()
        proc.wait(timeout=10)


# --------------------------------------------------------------------------- #
# platform filtering + unsupported operations become skips                    #
# --------------------------------------------------------------------------- #
def pytest_runtest_setup(item: pytest.Item) -> None:
    marker = item.get_closest_marker("platforms")
    platform = item.config.getoption("--platform")
    if marker and platform not in marker.args:
        pytest.skip(f"runs on {', '.join(marker.args)} only (current: {platform})")


@pytest.hookimpl(hookwrapper=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> Generator[None, Any, None]:
    outcome = yield
    exc = outcome.excinfo[1] if outcome.excinfo else None
    if isinstance(exc, UnsupportedOperation):
        outcome.force_exception(pytest.skip.Exception(f"not supported here: {exc}", _use_item_location=True))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]) -> Generator[None, Any, None]:
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


# --------------------------------------------------------------------------- #
# session fixtures                                                            #
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    return _settings(pytestconfig)


@pytest.fixture(scope="session")
def platform(pytestconfig: pytest.Config) -> Platform:
    return Platform(pytestconfig.getoption("--platform"))


@pytest.fixture(scope="session")
def profile(settings: Settings, platform: Platform) -> Profile:
    prof = load_profile(settings.profile, settings)
    if prof.is_placeholder and prof.status != "discovered":
        pytest.exit(f"Profile '{prof.name}' is still a placeholder: fill in and confirm its details first "
                    f"({prof.root / 'profile.yaml'}).", returncode=4)
    if platform not in prof.platforms:
        pytest.exit(f"Profile '{prof.name}' does not support platform '{platform}'", returncode=4)
    return prof


def _port_open(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


@pytest.fixture(autouse=True)
def _discovered_profile_guard(request: pytest.FixtureRequest, profile: Profile) -> None:
    """A profile found by `chatqa discover` runs only the best-practice checks until a person confirms it."""
    if profile.is_placeholder and not request.node.get_closest_marker("best_practice"):
        pytest.skip("profile was found by `chatqa discover` and is not confirmed yet: only best-practice checks run")


@pytest.fixture(scope="session")
def playwright_instance(platform: Platform) -> Iterator[Playwright]:
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_instance: Playwright, pytestconfig: pytest.Config) -> Iterator[Browser]:
    engine = getattr(playwright_instance, pytestconfig.getoption("--browser-name"))
    b = engine.launch(headless=not pytestconfig.getoption("--headed"))
    yield b
    b.close()


# --------------------------------------------------------------------------- #
# per-test fixtures                                                           #
# --------------------------------------------------------------------------- #
@pytest.fixture
def page(request: pytest.FixtureRequest, profile: Profile) -> Iterator[Page]:
    """A fresh browser context per test, signed in when the profile has a saved login."""
    b: Browser = request.getfixturevalue("browser")
    context = b.new_context(viewport=profile.web.viewport, locale=profile.locales[0],  # type: ignore[arg-type]
                            **context_options(profile))
    pg = context.new_page()
    yield pg
    context.close()


@pytest.fixture
def driver(request: pytest.FixtureRequest, platform: Platform, profile: Profile, settings: Settings,
           pytestconfig: pytest.Config) -> Iterator[ChatbotDriver]:
    """The platform-neutral chatbot driver, chat already opened."""
    new_correlation_id()
    resources: dict[str, Any] = {"transport": pytestconfig.getoption("--transport")}
    if platform == Platform.WEB:
        resources["page"] = request.getfixturevalue("page")
    try:
        drv = create_driver(platform, profile, settings, **resources)
    except ProfileError as exc:
        pytest.skip(str(exc))
    try:
        drv.open_chat()
        yield drv
    finally:
        _finish(request, drv)
        drv.quit()


def _finish(request: pytest.FixtureRequest, drv: ChatbotDriver) -> None:
    item = request.node
    latencies = [e.latency_ms for e in drv.transcript.entries if e.latency_ms is not None]
    if latencies:
        item.user_properties.append(("latencies_ms", [round(x, 1) for x in latencies]))
    item.user_properties.append(("transcript", drv.transcript.as_text()[-5000:]))
    attach_transcript(drv.transcript)
    rep = getattr(item, "rep_call", None)
    if rep is not None and rep.failed:
        attach_screenshot(drv, "Screenshot at failure")


@pytest.fixture
def web_driver(driver: ChatbotDriver) -> WebChatDriver:
    if not isinstance(driver, WebChatDriver):
        pytest.skip("web-only test (needs Playwright page access)")
    return driver


@pytest.fixture
def api(profile: Profile) -> Iterator[APIChatDriver]:
    """A raw API driver with a fresh session, for backend-level checks (any --platform)."""
    if not profile.api.base_url:
        pytest.skip("profile has no API configured")
    drv = APIChatDriver(profile, transport="rest")
    drv.open_chat()
    yield drv
    drv.quit()


@pytest.fixture
def expectations(profile: Profile) -> Any:
    return profile.expectations

