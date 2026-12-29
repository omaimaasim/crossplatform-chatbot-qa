"""The smallest possible driver, for a bot that no built-in driver fits.

Put a file in the profile folder and name it in ``profile.yaml`` (``drivers: {api: "driver.py:MyBot"}``)::

    from chatqa.drivers.simple import SimpleChatDriver

    class MyBot(SimpleChatDriver):
        def start(self) -> None:                # a new conversation
            self.chat = my_sdk.new_chat()

        def reply(self, text: str) -> str:      # one user message in, the bot's answer out
            return self.chat.send(text)

Every conversation test and best-practice check then runs against it. Return a ``BotTurn`` instead of a
string to also report intent, actions or retrieved passages.
"""

from __future__ import annotations

import importlib.util
from abc import abstractmethod

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform
from chatqa.core.exceptions import ProfileError
from chatqa.core.models import BotMessage, BotTurn
from chatqa.drivers.base import ChatbotDriver


class SimpleChatDriver(ChatbotDriver):
    platform = Platform.API
    _pending: BotTurn | None = None

    @abstractmethod
    def reply(self, text: str) -> str | BotTurn: ...

    def start(self) -> None:
        """Begin a new conversation."""

    def stop(self) -> None:
        """Release whatever start() opened."""

    def open_chat(self) -> None:
        self.start()

    def close_chat(self) -> None:
        self.stop()

    def quit(self) -> None:
        self.stop()

    def restart_conversation(self) -> None:
        self.stop()
        self.transcript.entries.clear()
        self.start()

    def send_message(self, text: str) -> None:
        started = self._now_ms()
        try:
            answer = self.reply(text)
        except Exception as exc:  # an outage is a failed turn with a reason, not a crash of the whole run
            answer = BotTurn(text, [], 0, error=f"{type(exc).__name__}: {exc}")
        turn = answer if isinstance(answer, BotTurn) else BotTurn(text, [BotMessage(answer)], 0)
        turn.user_text, turn.latency_ms = text, turn.latency_ms or self._now_ms() - started
        self._pending = turn

    def wait_for_bot_reply(self, timeout_ms: int | None = None) -> BotTurn:
        if self._pending is None:
            raise RuntimeError("wait_for_bot_reply() called before send_message()")
        turn, self._pending = self._pending, None
        return turn


def load_custom_driver(profile: Profile, spec: str) -> type[ChatbotDriver]:
    """``"driver.py:MyBot"`` -> the class, from the profile's own folder."""
    file, _, name = spec.partition(":")
    path = (profile.root / file).resolve()
    if not name or not path.is_relative_to(profile.root.resolve()) or not path.is_file():
        raise ProfileError(f"drivers: {spec!r} must be 'file.py:ClassName' with the file inside {profile.root}")
    module_spec = importlib.util.spec_from_file_location(f"chatqa_custom_{profile.root.name}".replace("-", "_"), path)
    assert module_spec is not None and module_spec.loader is not None
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    cls = getattr(module, name, None)
    if not (isinstance(cls, type) and issubclass(cls, ChatbotDriver)):
        raise ProfileError(f"{path}: no class {name} based on SimpleChatDriver or ChatbotDriver")
    return cls
