"""Localization checks on the rendered UI (en-US today). For a new locale, add it to the profile's
``locales`` and extend these tests / add a conversations/localization_<lang>.yaml file."""

from __future__ import annotations

import re

import pytest

from chatqa.drivers.web import WebChatDriver
from chatqa.testing import require

pytestmark = [pytest.mark.localization, pytest.mark.platforms("web")]


@pytest.mark.regression
@pytest.mark.requirement("R-L10N-01")
def test_page_declares_its_language(web_driver: WebChatDriver, profile) -> None:
    lang = web_driver.page.evaluate("document.documentElement.lang")
    assert lang and profile.locales[0].lower().startswith(lang.lower()), f"<html lang={lang!r}>"


@pytest.mark.regression
@pytest.mark.requirement("R-L10N-01")
def test_timestamps_follow_locale_format(web_driver: WebChatDriver, profile, expectations) -> None:
    if profile.locales[0] != "en-US":
        pytest.skip("format rule below is for en-US")
    web_driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    times = web_driver.page.locator(web_driver.selector("message_time")).all_inner_texts()
    assert all(re.fullmatch(r"\d{1,2}:\d{2}\s?(AM|PM)", t.strip()) for t in times), times


@pytest.mark.regression
@pytest.mark.requirement("R-L10N-01")
def test_unicode_text_round_trips_in_the_ui(web_driver: WebChatDriver) -> None:
    text = "Hello 😊 café naïve ✓"
    web_driver.ask(text)
    assert web_driver.locator("user_message").last.locator(web_driver.selector("message_text")).inner_text() == text
