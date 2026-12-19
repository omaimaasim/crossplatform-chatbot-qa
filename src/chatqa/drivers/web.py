"""Web driver (Playwright). Works for any browser engine Playwright supports."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from playwright.sync_api import Locator as PwLocator
from playwright.sync_api import Page

from chatqa.config.profile import Locator, Profile
from chatqa.config.settings import Platform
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
        if not loc.fallbacks or self.page.locator(primary).count():
            return primary
        for backup in loc.fallbacks:
            candidate = to_playwright_selector(backup)
            if self.page.locator(candidate).count():
                healing.record(str(self.platform), key, primary, candidate)
                return candidate
        return primary

    def locator(self, key: str) -> PwLocator:
        """Expose a Playwright locator for web-only UI tests."""
        return self.page.locator(self.selector(key))

    def _find_all(self, key: str, parent: Any = None) -> list[Any]:
        root = parent if parent is not None else self.page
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
        self.page.locator(self.selector("upload_input")).set_input_files(str(path))
