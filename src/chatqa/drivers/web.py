"""Web driver (Playwright). Works for any browser engine Playwright supports."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from playwright.sync_api import Frame, FrameLocator, Page
from playwright.sync_api import Locator as PwLocator

from chatqa.config.profile import Locator, Profile
from chatqa.config.settings import Platform
from chatqa.core.exceptions import ProfileError
from chatqa.drivers import healing
from chatqa.drivers.base import Capability
from chatqa.drivers.ui import UIChatDriver


def to_playwright_selector(loc: Locator) -> str:
    """Translate a profile locator into a Playwright selector string."""
    by, value = loc.by, loc.value
    return {
        "css": value,
        "xpath": f"xpath={value}",
        "testid": f'[data-testid="{value}"]',
        "id": f"#{value}",
        "accessibility_id": f'[aria-label="{value}"]',
        "text": f"text={value}",
    }.get(by, value)


def context_options(profile: Profile) -> dict[str, Any]:
    """Browser-context options that sign the test in: a saved session and / or HTTP basic auth."""
    options: dict[str, Any] = {}
    web = profile.web
    if web.storage_state:
        path = profile.root / web.storage_state
        if not path.exists():
            raise ProfileError(f"No saved login at {path}. Run: chatqa login --profile {profile.root.name}")
        options["storage_state"] = str(path)
    if web.basic_auth_env:
        values = {k: os.getenv(web.basic_auth_env.get(k, ""), "") for k in ("username", "password")}
        if not all(values.values()):
            raise ProfileError("web.basic_auth_env must name two environment variables that are set: "
                               "{username: ENV_VAR, password: ENV_VAR}")
        options["http_credentials"] = values
    return options


def _frame_path(frame: str) -> list[str]:
    return [p.strip() for p in frame.split(">>>") if p.strip()]


class WebChatDriver(UIChatDriver):
    platform = Platform.WEB
    capabilities = UIChatDriver.capabilities | {Capability.UPLOAD, Capability.NETWORK_CONTROL}

    def __init__(self, profile: Profile, page: Page, url: str | None = None) -> None:
        super().__init__(profile)
        self.page = page
        self.url = url or profile.web.url

    # ---- lifecycle ----
    def load(self) -> None:
        self.page.goto(self.url, wait_until="domcontentloaded")

    def open_chat(self) -> None:
        if self.page.url in ("about:blank", ""):
            self.load()
        super().open_chat()

    def screenshot(self) -> bytes | None:
        return self.page.screenshot(full_page=False)

    # ---- primitives ----
    def selector(self, key: str) -> str:
        """The main locator, or the first backup that matches when the main one finds nothing."""
        loc = self.profile.locator(self.platform, key)
        primary = to_playwright_selector(loc)
        root = self._root(key)
        if not loc.fallbacks or root.locator(primary).count():
            return primary
        for backup in loc.fallbacks:
            candidate = to_playwright_selector(backup)
            if root.locator(candidate).count():
                healing.record(str(self.platform), key, primary, candidate)
                return candidate
        return primary

    def locator(self, key: str) -> PwLocator:
        """Expose a Playwright locator for web-only UI tests."""
        return self._root(key).locator(self.selector(key))

    def _root(self, key: str) -> Page | FrameLocator:
        """The page, or the iframe that contains this element."""
        frame = self.profile.locator(self.platform, key).frame
        root: Page | FrameLocator = self.page
        for part in _frame_path(self.profile.web.frame if frame is None else frame):
            root = root.frame_locator(part)
        return root

    def evaluate(self, script: str) -> Any:
        """Run JavaScript where the chat lives (inside its iframe, if it has one)."""
        frame: Frame = self.page.main_frame
        for part in _frame_path(self.profile.web.frame):
            inner = frame.locator(part).element_handle().content_frame()
            assert inner is not None, f"{part!r} is not an iframe"
            frame = inner
        return frame.evaluate(script)

    def _find_all(self, key: str, parent: Any = None) -> list[Any]:
        root = parent if parent is not None else self._root(key)
        return list(root.locator(self.selector(key)).all())

    def _text_of(self, element: Any) -> str:
        return str(element.inner_text())

    def _click(self, element: Any) -> None:
        element.click()

    def _type(self, element: Any, text: str) -> None:
        element.fill(text)

    def _is_enabled(self, element: Any) -> bool:
        return bool(element.is_enabled())

    def _is_displayed(self, element: Any) -> bool:
        return bool(element.is_visible())

    def _set_file(self, path: Path) -> None:
        self.locator("upload_input").set_input_files(str(path))
