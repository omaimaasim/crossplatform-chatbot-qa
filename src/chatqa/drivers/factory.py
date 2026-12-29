"""Builds the right driver for ``--platform``. The only place that knows all drivers."""

from __future__ import annotations

from typing import Any

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform, Settings
from chatqa.core.exceptions import ProfileError
from chatqa.drivers.base import ChatbotDriver

MESSAGING_PLATFORMS = ("slack", "whatsapp", "teams")


def create_driver(platform: Platform, profile: Profile, settings: Settings, **resources: Any) -> ChatbotDriver:
    if platform not in profile.platforms:
        raise ProfileError(f"Profile '{profile.name}' does not support platform '{platform}'")
    if platform in profile.drivers:
        from chatqa.drivers.simple import load_custom_driver

        custom: ChatbotDriver = load_custom_driver(profile, profile.drivers[platform])(profile)
        return custom
    if platform == Platform.WEB:
        from chatqa.drivers.web import WebChatDriver

        page = resources.get("page")
        if page is None:
            raise ValueError("The web driver needs a Playwright 'page'")
        return WebChatDriver(profile, page)
    if platform in (Platform.ANDROID, Platform.IOS):
        from chatqa.drivers.mobile import AppiumChatDriver

        return AppiumChatDriver(profile, settings, platform, session=resources.get("appium"))
    if platform == Platform.API:
        from chatqa.drivers.api import APIChatDriver

        transport = resources.get("transport") or profile.api.transport
        if transport in MESSAGING_PLATFORMS:
            from chatqa.drivers.messaging import MessagingDriver

            return MessagingDriver(profile, transport)
        return APIChatDriver(profile, transport=transport)
    raise ValueError(f"Unknown platform: {platform}")
