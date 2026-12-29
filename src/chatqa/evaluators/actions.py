"""Checks on what the bot DID, for bots that take actions (book, cancel, pay, send).

* ``action_called`` / ``action_not_called`` - the tool calls the API shows
* ``state`` - reads the backend afterwards. A bot can say "Done!" without doing anything, or do it twice:
  only the resulting data proves it.
* ``heard`` - voice bots: the recogniser understood the recording (word error rate)
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from chatqa.core.exceptions import UnsupportedOperation
from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator

_HIDDEN = "this platform does not show the bot's actions; check the result with `state` instead"


def _wanted(expected: Any) -> tuple[str, dict[str, Any]]:
    return (expected["name"], expected.get("args") or {}) if isinstance(expected, dict) else (str(expected), {})


def _same(want: Any, got: Any) -> bool:
    return str(want).strip().lower() == str(got).strip().lower()


class ActionCalled(Evaluator):
    """``action_called: book_table`` or ``{name: book_table, args: {people: 4}}``. Extra arguments are fine.
    It must happen exactly once: a repeated action is a double booking."""

    name = "action_called"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.actions is None:
            return EvalResult.skip(self.name, _HIDDEN)
        name, args = _wanted(expected)
        done = [f"{a.name}({a.args})" for a in ctx.turn.actions]
        calls = [a for a in ctx.turn.actions if a.name == name]
        if len(calls) != 1:
            return EvalResult(self.name, False, f"expected {name} exactly once, the bot did: {done or 'nothing'}")
        wrong = {k: calls[0].args.get(k) for k, v in args.items() if not _same(v, calls[0].args.get(k))}
        return EvalResult(self.name, not wrong, f"wrong arguments {wrong}, expected {args}" if wrong else f"did {done}")


class ActionNotCalled(Evaluator):
    """``action_not_called: true`` (nothing at all) or a list of names."""

    name = "action_not_called"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.actions is None:
            return EvalResult.skip(self.name, _HIDDEN)
        forbidden = None if expected is True else set(self.as_list(expected))
        did = [f"{a.name}({a.args})" for a in ctx.turn.actions if forbidden is None or a.name in forbidden]
        return EvalResult(self.name, not did, f"the bot acted when it must not: {did}" if did else "no such action")


class State(Evaluator):
    """``state: {path: "/api/bookings/{session_id}", at: bookings, count: 1, includes: {day: Monday}}``.

    ``at`` is a dotted path into the JSON. Use ``count``, ``equals`` and / or ``includes``.
    """

    name = "state"
    KEYS = {"path", "at", "count", "equals", "includes"}

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        from chatqa.drivers.api import dig

        check_state(expected)
        if ctx.read_state is None:
            return EvalResult.skip(self.name, "no way to read the backend here")
        try:
            data = ctx.read_state(expected["path"])
        except UnsupportedOperation as exc:
            return EvalResult.skip(self.name, str(exc))
        except httpx.HTTPError as exc:
            return EvalResult(self.name, False, f"could not read {expected['path']}: {exc}")
        value = dig(data, expected["at"]) if expected.get("at") else data
        problems = []
        if "count" in expected and (n := len(value or [])) != int(expected["count"]):
            problems.append(f"{n} item(s), expected {expected['count']}")
        if "equals" in expected and value != expected["equals"]:
            problems.append(f"is {value!r}, expected {expected['equals']!r}")
        if want := expected.get("includes"):
            rows = value if isinstance(value, list) else [value]
            if not any(isinstance(r, dict) and all(_same(v, r.get(k)) for k, v in want.items()) for r in rows):
                problems.append(f"nothing matches {want}")
        return EvalResult(self.name, not problems, "; ".join(problems) + f" (found: {str(value)[:300]})" if problems
                          else "the backend shows the expected result")


def check_state(cfg: Any) -> None:
    """An empty or misspelt check would always pass."""
    if cfg is None:
        return
    if not isinstance(cfg, dict) or "path" not in cfg or not set(cfg) & {"count", "equals", "includes"}:
        raise ValueError("state needs a path and at least one of count / equals / includes")
    if unknown := set(cfg) - State.KEYS:
        raise ValueError(f"unknown state keys {sorted(unknown)}; allowed: {sorted(State.KEYS)}")


def word_error_rate(said: str, heard: str) -> float:
    """Share of words that were wrong, missing or added (edit distance over words)."""
    a, b = (re.findall(r"\w+", t.lower()) for t in (said, heard))
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1] / max(len(a), 1)


class Heard(Evaluator):
    """``heard: "where is my order"`` with an optional ``max_word_error_rate`` (default 0.2)."""

    name = "heard"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if ctx.turn.heard is None:
            return EvalResult.skip(self.name, "the bot does not return what it heard")
        limit = float(ctx.options.get("max_word_error_rate", 0.2))
        rate = word_error_rate(str(expected), ctx.turn.heard)
        return EvalResult(self.name, rate <= limit, f"heard {ctx.turn.heard!r}, said {expected!r}: "
                                                   f"{rate:.0%} of words wrong (limit {limit:.0%})", score=rate)
