"""The one interface every platform implements (adapter pattern).

Tests and the YAML runner only ever talk to ``ChatbotDriver``, so the same test runs on
Web, Android, iOS or the raw API by changing ``--platform``.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform
from chatqa.core.exceptions import UnsupportedOperation
from chatqa.core.models import BotMessage, BotTurn, Transcript


class Capability:
    """Feature flags a driver can advertise; tests skip cleanly when one is missing."""

    UI = "ui"  # rendered chat widget (screenshots, visual, a11y)
    QUICK_REPLIES = "quick_replies"
    CAROUSEL = "carousel"
    UPLOAD = "upload"
    VOICE = "voice"
    INTENT = "intent"  # driver can see the detected intent / confidence
    CONTEXT = "context"  # driver can see retrieved knowledge passages
    NETWORK_CONTROL = "network_control"  # offline / throttling / fault routing
    APP_LIFECYCLE = "app_lifecycle"  # background, relaunch, rotate (mobile)
    TYPING_INDICATOR = "typing_indicator"
    ACTIONS = "actions"  # driver can see the bot's tool calls


class ChatbotDriver(ABC):
    platform: Platform
    capabilities: frozenset[str] = frozenset()

    def __init__(self, profile: Profile) -> None:
        self.profile = profile
        self.transcript = Transcript()
        self._last_turn: BotTurn | None = None

    # ------------------------------------------------------------------ #
    # capability helpers                                                  #
    # ------------------------------------------------------------------ #
    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    def require(self, capability: str) -> None:
        if not self.supports(capability):
            raise UnsupportedOperation(f"{self.platform} driver does not support '{capability}'")

    # ------------------------------------------------------------------ #
    # the interface                                                       #
    # ------------------------------------------------------------------ #
    @abstractmethod
    def open_chat(self) -> None: ...

    @abstractmethod
    def close_chat(self) -> None: ...

    @abstractmethod
    def send_message(self, text: str) -> None: ...

    @abstractmethod
    def wait_for_bot_reply(self, timeout_ms: int | None = None) -> BotTurn:
        """Block until the bot has *finished* replying to the last input; return the turn."""

    @abstractmethod
    def restart_conversation(self) -> None: ...

    def click_quick_reply(self, label: str) -> None:
        raise UnsupportedOperation(f"{self.platform}: quick replies are not supported")

    def select_carousel_item(self, index: int) -> None:
        raise UnsupportedOperation(f"{self.platform}: carousels are not supported")

    def upload_file(self, path: Path) -> BotTurn:
        raise UnsupportedOperation(f"{self.platform}: file upload is not supported")

    def send_voice(self, audio_file: Path) -> BotTurn:
        """Speak to the bot: send a recording, return its reply and what it heard."""
        raise UnsupportedOperation(f"{self.platform}: voice input is not supported")

    def is_typing_indicator_visible(self) -> bool:
        raise UnsupportedOperation(f"{self.platform}: no typing indicator")

    def read_state(self, path: str) -> Any:
        """GET a JSON resource from the bot's backend, to check that an action really happened."""
        base, session = self.profile.api.base_url, getattr(self, "session_id", None)
        if not base or ("{session_id}" in path and not session):
            raise UnsupportedOperation(f"{self.platform}: cannot read {path} (needs api.base_url"
                                       " and, for {session_id}, a driver that knows it)")
        res = httpx.get(base.rstrip("/") + path.replace("{session_id}", str(session)),
                        headers=self.profile.api.all_headers(), timeout=self.profile.waits.reply_timeout_ms / 1000)
        res.raise_for_status()
        return res.json()

    def screenshot(self) -> bytes | None:
        return None

    def quit(self) -> None:  # noqa: B027 - optional hook, most drivers override it
        """Release browser/device/HTTP resources."""

    # ------------------------------------------------------------------ #
    # conveniences built on the interface (shared by all platforms)       #
    # ------------------------------------------------------------------ #
    def ask(self, text: str, timeout_ms: int | None = None) -> BotTurn:
        """Send ``text`` and return the bot's complete reply, recorded in the transcript."""
        self.transcript.add_user(text)
        self.send_message(text)
        return self._record(self.wait_for_bot_reply(timeout_ms))

    def choose_quick_reply(self, label: str, timeout_ms: int | None = None) -> BotTurn:
        self.transcript.add_user(f"[quick reply] {label}")
        self.click_quick_reply(label)
        return self._record(self.wait_for_bot_reply(timeout_ms))

    def request_human_agent(self, phrase: str = "I want to talk to a human agent") -> BotTurn:
        return self.ask(phrase)

    def get_last_bot_message(self) -> BotMessage | None:
        if self._last_turn and self._last_turn.messages:
            return self._last_turn.messages[-1]
        return None

    def get_conversation_transcript(self) -> Transcript:
        return self.transcript

    def _record(self, turn: BotTurn) -> BotTurn:
        self.transcript.add_turn(turn)
        self._last_turn = turn
        return turn

    @staticmethod
    def _now_ms() -> float:
        return time.monotonic() * 1000

    @staticmethod
    def _sleep_ms(ms: float) -> None:
        time.sleep(ms / 1000)
