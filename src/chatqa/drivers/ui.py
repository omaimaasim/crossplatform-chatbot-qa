"""Shared logic for every *rendered* chat UI (Playwright web, Appium Android/iOS).

The reply-detection algorithm is written once here; subclasses only supply a handful of
element primitives (find, read text, click, type). That is why web and mobile behave
identically in tests.

Locator keys a profile provides (``locators/<platform>.yaml``):
  required: input, send, bot_message, message_text
  optional: launcher, close, restart, typing_indicator, quick_reply, carousel_item,
            upload_input, status_banner, retry, user_message, feedback_up
"""

from __future__ import annotations

import contextlib
from abc import abstractmethod
from pathlib import Path
from typing import Any

from chatqa.core.exceptions import BotReplyTimeout, UnsupportedOperation
from chatqa.core.models import BotMessage, BotTurn
from chatqa.core.waits import poll_until, wait_until_stable
from chatqa.drivers.base import Capability, ChatbotDriver


class UIChatDriver(ChatbotDriver):
    capabilities = frozenset(
        {Capability.UI, Capability.QUICK_REPLIES, Capability.CAROUSEL, Capability.TYPING_INDICATOR}
    )

    def __init__(self, profile: Any) -> None:
        super().__init__(profile)
        self._bot_count_before = 0
        self._sent_at_ms = 0.0

    # ---------------- primitives each UI driver implements ---------------- #
    @abstractmethod
    def _find_all(self, key: str, parent: Any = None) -> list[Any]: ...

    @abstractmethod
    def _text_of(self, element: Any) -> str: ...

    @abstractmethod
    def _click(self, element: Any) -> None: ...

    @abstractmethod
    def _type(self, element: Any, text: str) -> None: ...

    @abstractmethod
    def _is_displayed(self, element: Any) -> bool: ...

    def _has(self, key: str) -> bool:
        return self.profile.has_locator(self.platform, key)

    def _first(self, key: str) -> Any:
        found = self._find_all(key)
        if not found:
            raise LookupError(f"element '{key}' not found")
        return found[0]

    def _is_enabled(self, element: Any) -> bool:  # drivers override; default: assume usable
        return True

    def _ready_timeout(self) -> int:
        return self.profile.waits.ready_timeout_ms or self._timeout(None) * 4

    def _ready(self, key: str) -> bool:
        """Visible AND enabled: many bots disable the input while they load."""
        return self._has(key) and any(self._is_displayed(e) and self._is_enabled(e) for e in self._find_all(key))

    def _visible(self, key: str) -> bool:
        if not self._has(key):
            return False
        return any(self._is_displayed(e) for e in self._find_all(key))

    def _timeout(self, timeout_ms: int | None) -> int:
        return timeout_ms or self.profile.waits.reply_timeout_ms

    # ---------------- interface ---------------- #
    def open_chat(self) -> None:
        if self._has("launcher") and not self._visible("input"):
            self._click(self._first("launcher"))
        poll_until(lambda: self._ready("input"), self._ready_timeout(), message="the chat input to be ready")
        self._settle()

    def close_chat(self) -> None:
        if self._has("close") and self._visible("close"):
            self._click(self._first("close"))

    def bot_message_count(self) -> int:
        return len(self._find_all("bot_message"))

    def bot_message_texts(self) -> list[str]:
        """Texts of every bot bubble currently on screen (including the welcome message)."""
        return [m.text for m in self._read_messages(0)]

    def wait_for_any_bot_message(self, timeout_ms: int = 5000) -> list[str]:
        poll_until(lambda: self.bot_message_count() > 0, timeout_ms, message="a bot message")
        return self.bot_message_texts()

    def send_message(self, text: str) -> None:
        # some bots disable the input while they are busy: wait until it can take the next message
        poll_until(lambda: self._ready("input"), self._ready_timeout(), message="the chat input to be ready")
        self._bot_count_before = self.bot_message_count()
        field = self._first("input")
        self._type(field, text)
        self._sent_at_ms = self._now_ms()
        self._click(self._first("send"))

    def click_quick_reply(self, label: str) -> None:
        self._bot_count_before = self.bot_message_count()
        buttons = [b for b in self._find_all("quick_reply") if self._text_of(b).strip() == label]
        if not buttons:
            raise LookupError(f"quick reply '{label}' not found")
        self._sent_at_ms = self._now_ms()
        self._click(buttons[-1])

    def select_carousel_item(self, index: int) -> None:
        items = self._find_all("carousel_item")
        self._bot_count_before = self.bot_message_count()
        self._sent_at_ms = self._now_ms()
        self._click(items[index])

    def restart_conversation(self) -> None:
        if not self._has("restart"):
            raise UnsupportedOperation("profile has no 'restart' locator")
        before = self.bot_message_count()
        self._click(self._first("restart"))
        self.transcript.entries.clear()
        with contextlib.suppress(Exception):  # old messages usually vanish at once; the count may still match
            poll_until(lambda: self.bot_message_count() != before, 3000, message="the conversation to reset")
        self._settle()

    def _settle(self) -> None:
        """Let the welcome message / restored history finish rendering, so it is never counted as part of
        the next reply (seen on slow CI machines and right after a restart)."""
        waits = self.profile.waits
        if self.profile.expectations.welcome_contains:  # the bot is known to greet: wait for the greeting
            poll_until(lambda: self.bot_message_count() > 0, self._timeout(None), waits.poll_ms,
                       message="the welcome message")
        wait_until_stable(self.bot_message_count, waits.stable_ms, self._timeout(None), waits.poll_ms)

    def is_typing_indicator_visible(self) -> bool:
        return self._visible("typing_indicator")

    def wait_for_bot_reply(self, timeout_ms: int | None = None) -> BotTurn:
        timeout = self._timeout(timeout_ms)
        waits = self.profile.waits
        before = self._bot_count_before

        # 1) something new appeared (first token / first bubble)
        poll_until(lambda: self.bot_message_count() > before, timeout, waits.poll_ms,
                   message="the bot to start replying", exc_type=BotReplyTimeout)
        first_token_ms = self._now_ms() - self._sent_at_ms

        # 2) streaming finished: typing indicator gone AND new bubbles unchanged for stable_ms
        def snapshot() -> tuple[Any, ...]:
            texts = tuple(self._text_of(e) for e in self._find_all("bot_message")[before:])
            return (*texts, self.is_typing_indicator_visible() if self._has("typing_indicator") else False)

        elapsed = int(self._now_ms() - self._sent_at_ms)
        final = wait_until_stable(snapshot, waits.stable_ms, max(timeout - elapsed, waits.stable_ms * 2),
                                  waits.poll_ms, message="the bot reply to finish", exc_type=BotReplyTimeout)
        if final and final[-1] is True:
            poll_until(lambda: not self.is_typing_indicator_visible(), timeout, waits.poll_ms,
                       message="typing indicator to disappear", exc_type=BotReplyTimeout)
        busy = {b.strip() for b in waits.busy_text}

        def placeholder() -> bool:
            texts = [self._text_of(e).strip() for e in self._find_all("bot_message")[before:]]
            return bool(texts) and texts[-1] in busy

        if placeholder():  # a "…" bubble: wait for the real text, then for it to settle
            poll_until(lambda: not placeholder(), timeout, waits.poll_ms,
                       message="the bot to replace its typing placeholder", exc_type=BotReplyTimeout)
            wait_until_stable(snapshot, waits.stable_ms, timeout, waits.poll_ms,
                              message="the bot reply to finish", exc_type=BotReplyTimeout)
        latency_ms = self._now_ms() - self._sent_at_ms - waits.stable_ms  # remove the stability window
        return BotTurn(user_text="", messages=self._read_messages(before), latency_ms=max(latency_ms, first_token_ms),
                       first_token_ms=first_token_ms)

    def ask(self, text: str, timeout_ms: int | None = None) -> BotTurn:
        waits = self.profile.waits
        deadline = self._now_ms() + self._timeout(timeout_ms) * 4
        turn = super().ask(text, timeout_ms)
        # the bot is still starting up (it said so): wait, then ask again, within a bounded time
        while (waits.not_ready_contains and self._now_ms() < deadline
               and any(m.lower() in turn.text.lower() for m in waits.not_ready_contains)):
            self._sleep_ms(waits.not_ready_retry_ms)
            turn = super().ask(text, timeout_ms)
        turn.user_text = text
        return turn

    def _read_messages(self, start: int) -> list[BotMessage]:
        messages = []
        for el in self._find_all("bot_message")[start:]:
            text_els = self._find_all("message_text", parent=el) if self._has("message_text") else []
            text = self._text_of(text_els[0]) if text_els else self._text_of(el)
            quick = [self._text_of(q).strip() for q in self._find_all("quick_reply", parent=el)] \
                if self._has("quick_reply") else []
            cards = [{"title": self._text_of(c).strip()} for c in self._find_all("carousel_item", parent=el)] \
                if self._has("carousel_item") else []
            messages.append(BotMessage(text=text.strip(), quick_replies=quick, carousel=cards, raw=el))
        return messages

    def upload_file(self, path: Path) -> BotTurn:
        self.require(Capability.UPLOAD)
        self._bot_count_before = self.bot_message_count()
        self._sent_at_ms = self._now_ms()
        self._set_file(path)
        self.transcript.add_user(f"[upload] {path.name}")
        return self._record(self.wait_for_bot_reply())

    def _set_file(self, path: Path) -> None:
        raise UnsupportedOperation("file upload not implemented for this UI driver")
