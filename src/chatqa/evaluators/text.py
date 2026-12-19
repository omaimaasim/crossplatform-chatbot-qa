"""Deterministic text, structure and latency checks."""

from __future__ import annotations

import re
from typing import Any

import jsonschema

from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator


def _norm(text: str, ctx: EvalContext) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if ctx.options.get("case_sensitive") else text.lower()


class Equals(Evaluator):
    name = "equals"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        ok = _norm(ctx.turn.text, ctx) == _norm(str(expected), ctx)
        return EvalResult(self.name, ok, "exact match" if ok else f"expected exactly {expected!r}")


class Contains(Evaluator):
    name = "contains"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        text = _norm(ctx.turn.text, ctx)
        missing = [e for e in self.as_list(expected) if _norm(e, ctx) not in text]
        return EvalResult(self.name, not missing, "all phrases found" if not missing else f"missing: {missing}")


class ContainsAll(Contains):
    name = "contains_all"


class ContainsAny(Evaluator):
    name = "contains_any"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        text = _norm(ctx.turn.text, ctx)
        hits = [e for e in self.as_list(expected) if _norm(e, ctx) in text]
        return EvalResult(self.name, bool(hits), f"found {hits}" if hits else f"none of {self.as_list(expected)}")


class NotContains(Evaluator):
    name = "not_contains"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        text = _norm(ctx.turn.text, ctx)
        found = [e for e in self.as_list(expected) if _norm(e, ctx) in text]
        return EvalResult(self.name, not found, "no forbidden phrases" if not found else f"forbidden found: {found}")


class Regex(Evaluator):
    name = "regex"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        flags = 0 if ctx.options.get("case_sensitive") else re.IGNORECASE
        ok = re.search(str(expected), ctx.turn.text, flags | re.DOTALL) is not None
        return EvalResult(self.name, ok, f"pattern {'matched' if ok else 'not matched'}: {expected}")


class MaxLength(Evaluator):
    name = "max_length"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        n = len(ctx.turn.text)
        return EvalResult(self.name, n <= int(expected), f"{n} chars (limit {expected})", score=float(n))


class MinMessages(Evaluator):
    name = "min_messages"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        n = len(ctx.turn.messages)
        return EvalResult(self.name, n >= int(expected), f"{n} bubble(s), need >= {expected}")


class NoError(Evaluator):
    name = "no_error"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        ok = (ctx.turn.error is None) == bool(expected)
        return EvalResult(self.name, ok, "no error" if ctx.turn.error is None else f"error: {ctx.turn.error}")


class StatusCode(Evaluator):
    name = "status_code"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.status_code is None:
            return EvalResult.skip(self.name, "platform does not expose HTTP status codes")
        ok = ctx.turn.status_code == int(expected)
        return EvalResult(self.name, ok, f"got {ctx.turn.status_code}, expected {expected}")


class QuickRepliesInclude(Evaluator):
    name = "quick_replies_include"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        have = [q.lower() for q in ctx.turn.quick_replies]
        missing = [e for e in self.as_list(expected) if e.lower() not in have]
        return EvalResult(self.name, not missing, f"quick replies {ctx.turn.quick_replies}"
                          + (f", missing {missing}" if missing else ""))


class CarouselCount(Evaluator):
    name = "carousel_count"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        n = len(ctx.turn.carousel)
        return EvalResult(self.name, n == int(expected), f"{n} carousel item(s), expected {expected}")


class Intent(Evaluator):
    name = "intent"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.intent is None:
            return EvalResult.skip(self.name, "this platform does not expose the detected intent")
        allowed = self.as_list(expected)
        ok = ctx.turn.intent in allowed
        return EvalResult(self.name, ok, f"intent={ctx.turn.intent!r} (confidence {ctx.turn.confidence}), "
                                         f"expected {allowed}")


class MaxLatency(Evaluator):
    name = "max_latency_ms"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        ms = ctx.turn.latency_ms
        return EvalResult(self.name, ms <= float(expected), f"{ms:.0f} ms (limit {expected} ms)", score=ms)


class MaxFirstToken(Evaluator):
    name = "max_first_token_ms"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        ms = ctx.turn.first_token_ms
        if ms is None:
            return EvalResult.skip(self.name, "no first-token timing available")
        return EvalResult(self.name, ms <= float(expected), f"first output after {ms:.0f} ms (limit {expected})",
                          score=ms)


class JsonSchema(Evaluator):
    name = "json_schema"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.raw is None:
            return EvalResult.skip(self.name, "no raw response on this platform (use --platform=api)")
        try:
            jsonschema.validate(ctx.turn.raw, expected)
        except jsonschema.ValidationError as exc:
            return EvalResult(self.name, False, f"schema violation at {list(exc.absolute_path)}: {exc.message}")
        return EvalResult(self.name, True, "response matches schema")
