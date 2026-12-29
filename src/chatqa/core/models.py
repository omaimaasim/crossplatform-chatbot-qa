"""Platform-neutral data the drivers return and the evaluators consume."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class BotMessage:
    text: str
    quick_replies: list[str] = field(default_factory=list)
    carousel: list[dict[str, Any]] = field(default_factory=list)
    raw: Any = None


@dataclass
class Action:
    """Something the bot did (a tool / function call), as opposed to something it said."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class BotTurn:
    """Everything the bot sent back for one user input."""

    user_text: str
    messages: list[BotMessage]
    latency_ms: float  # send -> reply finished
    first_token_ms: float | None = None  # send -> first visible output (streaming)
    intent: str | None = None  # only when the platform exposes it (API)
    confidence: float | None = None
    context: list[str] = field(default_factory=list)  # retrieved passages (RAG bots, API)
    status_code: int | None = None
    error: str | None = None
    raw: Any = None  # raw backend response (API platform) for schema/contract checks
    actions: list[Action] | None = None  # None = this platform does not show what the bot did
    heard: str | None = None  # voice bots: what the speech recogniser understood

    @property
    def text(self) -> str:
        """All bubbles joined - what most assertions look at."""
        return "\n".join(m.text for m in self.messages).strip()

    @property
    def quick_replies(self) -> list[str]:
        return [q for m in self.messages for q in m.quick_replies]

    @property
    def carousel(self) -> list[dict[str, Any]]:
        return [c for m in self.messages for c in m.carousel]


@dataclass
class TranscriptEntry:
    role: str  # user | bot | system
    text: str
    latency_ms: float | None = None


@dataclass
class Transcript:
    entries: list[TranscriptEntry] = field(default_factory=list)

    def add_user(self, text: str) -> None:
        self.entries.append(TranscriptEntry("user", text))

    def add_turn(self, turn: BotTurn) -> None:
        if turn.error:
            self.entries.append(TranscriptEntry("system", f"ERROR: {turn.error}", turn.latency_ms))
        for i, msg in enumerate(turn.messages):
            self.entries.append(TranscriptEntry("bot", msg.text, turn.latency_ms if i == 0 else None))

    def as_text(self) -> str:
        lines = []
        for e in self.entries:
            lat = f"  ({e.latency_ms:.0f} ms)" if e.latency_ms is not None else ""
            lines.append(f"{e.role.upper():>6}: {e.text}{lat}")
        return "\n".join(lines)
