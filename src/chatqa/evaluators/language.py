"""``language: es`` - the reply is written in this language."""

from __future__ import annotations

from typing import Any

from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator
from chatqa.i18n import detect_language, language_of


class Language(Evaluator):
    name = "language"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        found = detect_language(ctx.turn.text)
        if found is None:
            return EvalResult.skip(self.name, f"too short or mixed to tell the language: {ctx.turn.text[:80]!r}")
        return EvalResult(self.name, found == language_of(str(expected)),
                          f"reply is in '{found}', expected '{expected}'")
