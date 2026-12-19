"""Unit tests for the mock bot's logic (keeps the demo target itself trustworthy)."""

from __future__ import annotations

from mockbot.brain import SessionStore, ShopBot, detect_intents, mask_pii


def test_intents_with_typos_and_order() -> None:
    assert detect_intents("trak my ordr")[0][0] == "track_order"
    assert [i for i, _ in detect_intents("hours and refund policy")] == ["store_hours", "refund_policy"]


def test_short_keywords_need_exact_match() -> None:
    assert not any(i == "greeting" for i, _ in detect_intents("this is history"))


def test_pii_masking() -> None:
    assert mask_pii("card 4111 1111 1111 1111 mail a@b.co") == "card [CARD REDACTED]mail [EMAIL REDACTED]"


def test_slot_filling_and_rate_limit() -> None:
    store = SessionStore()
    bot = ShopBot(store, rate_limit=2)
    s = store.create()
    assert "order number" in bot.reply(s, "where is my order").messages[0].text
    assert "out for delivery" in bot.reply(s, "12345").messages[0].text
    assert not bot.rate_limited(s) and not bot.rate_limited(s) and bot.rate_limited(s)
