"""Evaluator contract. Each evaluator checks one thing about a bot turn and explains its verdict."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chatqa.config.profile import Profile
from chatqa.core.models import BotTurn


@dataclass
class EvalResult:
    name: str
    passed: bool
    reason: str
    score: float | None = None
    skipped: bool = False  # e.g. no API key for the judge, or platform can't see the intent
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def skip(cls, name: str, reason: str) -> EvalResult:
        return cls(name=name, passed=True, reason=f"SKIPPED: {reason}", skipped=True)

    def __str__(self) -> str:
        status = "SKIP" if self.skipped else ("PASS" if self.passed else "FAIL")
        score = f" score={self.score:.2f}" if self.score is not None else ""
        return f"[{status}] {self.name}{score}: {self.reason}"


@dataclass
class EvalContext:
    turn: BotTurn
    profile: Profile
    options: dict[str, Any] = field(default_factory=dict)  # e.g. similarity_threshold, rubric
    read_state: Callable[[str], Any] | None = None  # GETs a JSON path from the bot's backend


class Evaluator(ABC):
    name: str = "evaluator"

    @abstractmethod
    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult: ...

    @staticmethod
    def as_list(value: Any) -> list[str]:
        return [str(v) for v in value] if isinstance(value, list | tuple) else [str(value)]
