"""Android (UiAutomator2) and iOS (XCUITest) drivers on Appium 2+.

Three modes, set per platform in the profile:
  browser - the chatbot web page in Chrome (Android) / Safari (iOS); uses CSS locators
  webview - a hybrid app whose chat lives in a WebView; switches into the WEBVIEW context
  native  - a native chat screen; uses id / accessibility_id / xpath / text locators
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

from appium import webdriver
from appium.options.common import AppiumOptions
from appium.webdriver.common.appiumby import AppiumBy

from chatqa.config.profile import Locator, MobileConfig, Profile
from chatqa.config.settings import Platform, Settings
from chatqa.core.exceptions import InfrastructureError, UnsupportedOperation
from chatqa.core.waits import poll_until
from chatqa.drivers import healing
from chatqa.drivers.base import Capability
from chatqa.drivers.ui import UIChatDriver

BROWSERSTACK_HUB = "https://hub.browserstack.com/wd/hub"


class AppiumChatDriver(UIChatDriver):
    capabilities = UIChatDriver.capabilities | {Capability.APP_LIFECYCLE}

    def __init__(self, profile: Profile, settings: Settings, platform: Platform,
                 session: webdriver.Remote | None = None) -> None:
        super().__init__(profile)
        self.platform = platform
        self.settings = settings
        self.config: MobileConfig = profile.android if platform == Platform.ANDROID else profile.ios
        self._owns_session = session is None
        self.driver = session or self._start_session()

    # ---------------- session ----------------
    def _capabilities(self) -> dict[str, Any]:
        caps = {**self.config.capabilities, **self.settings.device_caps}
        if self.settings.device_cloud == "browserstack":
            caps.setdefault("bstack:options", {})
            caps["bstack:options"].update({
                "userName": self.settings.browserstack_username,
                "accessKey": self.settings.browserstack_access_key.get_secret_value()
                if self.settings.browserstack_access_key else "",
            })
        return caps

    def _start_session(self) -> webdriver.Remote:
        options = AppiumOptions()
        options.load_capabilities(self._capabilities())
        url = BROWSERSTACK_HUB if self.settings.device_cloud == "browserstack" else self.settings.appium_server_url
        try:
            driver = webdriver.Remote(url, options=options)
        except Exception as exc:  # appium not running, no device, bad caps
            raise InfrastructureError(f"Could not start {self.platform} session at {url}: {exc}") from exc
        driver.implicitly_wait(0)  # we use explicit smart waits only
        return driver

    def open_chat(self) -> None:
        if self.config.mode == "browser":
            if not self._owns_session:  # a session that earlier tests used: start as a new visitor
                self.driver.get(self.config.url)
                self.driver.execute_script("localStorage.clear(); sessionStorage.clear();")
                self.driver.delete_all_cookies()
            self.driver.get(self.config.url)
        elif self.config.mode == "webview":
            self.switch_to_webview()
        if self.config.open_chat:
            super().open_chat()

    def switch_to_webview(self) -> None:
        hint = self.config.webview_context_hint
        ctx = poll_until(lambda: next((c for c in self.driver.contexts if hint in c), None),
                         self.profile.waits.reply_timeout_ms, message=f"a context containing '{hint}'")
        self.driver.switch_to.context(ctx)

    def quit(self) -> None:
        if not self._owns_session:
            return
        with contextlib.suppress(Exception):  # session may already be gone
            self.driver.quit()

    def screenshot(self) -> bytes | None:
        return bytes(self.driver.get_screenshot_as_png())

    # ---------------- locators ----------------
    def _by(self, loc: Locator) -> tuple[str, str]:
        if self.config.mode in ("browser", "webview"):
            return {
                "css": (AppiumBy.CSS_SELECTOR, loc.value),
                "testid": (AppiumBy.CSS_SELECTOR, f'[data-testid="{loc.value}"]'),
                "xpath": (AppiumBy.XPATH, loc.value),
                "id": (AppiumBy.CSS_SELECTOR, f"#{loc.value}"),
                "accessibility_id": (AppiumBy.CSS_SELECTOR, f'[aria-label="{loc.value}"]'),
            }.get(loc.by, (AppiumBy.CSS_SELECTOR, loc.value))
        if loc.by == "text":
            if self.platform == Platform.ANDROID:
                return AppiumBy.ANDROID_UIAUTOMATOR, f'new UiSelector().text("{loc.value}")'
            return AppiumBy.IOS_PREDICATE, f'label == "{loc.value}"'
        return {
            "id": (AppiumBy.ID, loc.value),
            "accessibility_id": (AppiumBy.ACCESSIBILITY_ID, loc.value),
            "xpath": (AppiumBy.XPATH, loc.value),
            "class": (AppiumBy.CLASS_NAME, loc.value),
        }.get(loc.by, (AppiumBy.XPATH, loc.value))

    # ---------------- primitives ----------------
    def _find_all(self, key: str, parent: Any = None) -> list[Any]:
        loc = self.profile.locator(self.platform, key)
        root = parent if parent is not None else self.driver
        found = list(root.find_elements(*self._by(loc)))
        for backup in loc.fallbacks if not found else []:
            found = list(root.find_elements(*self._by(backup)))
            if found:
                healing.record(str(self.platform), key, loc.value, backup.value)
                break
        return found

    def _text_of(self, element: Any) -> str:
        return str(element.text or element.get_attribute("label") or element.get_attribute("content-desc") or "")

    def _click(self, element: Any) -> None:
        element.click()

    def _type(self, element: Any, text: str) -> None:
        element.clear()
        element.send_keys(text)

    def _is_enabled(self, element: Any) -> bool:
        return bool(element.is_enabled())

    def _is_displayed(self, element: Any) -> bool:
        try:
            return bool(element.is_displayed())
        except Exception:  # stale element
            return False

    # ---------------- mobile-only actions ----------------
    def background_app(self, seconds: int = 3) -> None:
        if self.config.mode == "browser":
            raise UnsupportedOperation("background_app needs an installed app (mode native/webview)")
        self.driver.background_app(seconds)

    def relaunch_app(self) -> None:
        app_id = self.config.capabilities.get("appium:appPackage") or self.config.capabilities.get("appium:bundleId")
        if not app_id or self.config.mode == "browser":
            raise UnsupportedOperation("relaunch needs appPackage/bundleId in the profile capabilities")
        self.driver.terminate_app(app_id)
        self.driver.activate_app(app_id)
        if self.config.mode == "webview":
            self.switch_to_webview()

    def rotate(self, orientation: str) -> None:
        self.driver.orientation = orientation.upper()  # PORTRAIT | LANDSCAPE

    def hide_keyboard(self) -> None:
        with contextlib.suppress(Exception):  # no keyboard shown
            self.driver.hide_keyboard()

    def element_rect(self, key: str) -> dict[str, int]:
        return dict(self._first(key).rect)

    def window_size(self) -> dict[str, int]:
        return dict(self.driver.get_window_size())

    def _set_file(self, path: Path) -> None:
        raise UnsupportedOperation("file upload from a device picker is not automated; test it via the API driver")
