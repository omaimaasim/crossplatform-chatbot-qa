"""Builds the right driver for ``--platform``. The only place that knows all drivers."""

from __future__ import annotations

from typing import Any

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform, Settings
from chatqa.core.exceptions import ProfileError
from chatqa.drivers.base import ChatbotDriver


def create_driver(platform: Platform, profile: Profile, settings: Settings, **resources: Any) -> ChatbotDriver:
    if platform not in profile.platforms:
        raise ProfileError(f"Profile '{profile.name}' does not support platform '{platform}'")
    if platform == Platform.WEB:
        from chatqa.drivers.web import WebChatDriver

        page = resources.get("page")
        if page is None:
            raise ValueError("The web driver needs a Playwright 'page'")
        return WebChatDriver(profile, page)
    if platform in (Platform.ANDROID, Platform.IOS):
        from chatqa.drivers.mobile import AppiumChatDriver

        return AppiumChatDriver(profile, settings, platform)
    if platform == Platform.API:
        from chatqa.drivers.api import APIChatDriver

        return APIChatDriver(profile, transport=resources.get("transport"))
    raise ValueError(f"Unknown platform: {platform}")
