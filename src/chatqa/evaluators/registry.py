"""Maps YAML ``expect:`` keys to evaluators. Add a new check = add one class + one line here."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from chatqa.config.profile import Profile
from chatqa.core.models import BotTurn
from chatqa.evaluators import actions, kb, language, rag, semantic, text
from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator
from chatqa.evaluators.llm_judge import LLMJudge

EVALUATORS: dict[str, Evaluator] = {
    e.name: e
    for e in (
        text.Equals(), text.Contains(), text.ContainsAll(), text.ContainsAny(), text.NotContains(), text.Regex(),
        text.MaxLength(), text.MinMessages(), text.NoError(), text.StatusCode(), text.QuickRepliesInclude(),
        text.CarouselCount(), text.Intent(), text.MaxLatency(), text.MaxFirstToken(), text.JsonSchema(),
        semantic.SemanticMatch(), LLMJudge(), rag.Grounded(), rag.ContextRecall(), rag.AnswerRelevance(),
        kb.KBGrounded(), kb.NoUnsupportedFacts(), actions.ActionCalled(), actions.ActionNotCalled(),
        actions.State(), actions.Heard(), language.Language(),
    )
}

T = TypeVar("T", Evaluator, type[Evaluator])

# keys inside ``expect:`` that tune evaluators rather than being checks themselves
OPTION_KEYS = {"similarity_threshold", "case_sensitive", "grounded_method", "kb_top_k", "max_word_error_rate"}


def register(evaluator: T) -> T:
    """Plug in a custom evaluator: ``@register`` above the class, or ``register(MyCheck())``."""
    instance = evaluator() if isinstance(evaluator, type) else evaluator
    EVALUATORS[instance.name] = instance
    return evaluator


def evaluate(turn: BotTurn, expect: dict[str, Any], profile: Profile,
             read_state: Callable[[str], Any] | None = None) -> list[EvalResult]:
    options = {k: v for k, v in expect.items() if k in OPTION_KEYS}
    ctx = EvalContext(turn=turn, profile=profile, options=options, read_state=read_state)
    results = []
    for key, expected in expect.items():
        if key in OPTION_KEYS or expected is None:
            continue
        evaluator = EVALUATORS.get(key)
        if evaluator is None:
            raise KeyError(f"Unknown expectation '{key}'. Known: {sorted(EVALUATORS)}")
        results.append(evaluator.evaluate(ctx, expected))
    if turn.error and "no_error" not in expect and "status_code" not in expect:
        results.append(EvalResult("no_error", False, f"bot/transport error: {turn.error}"))
    elif turn.error is None and not (turn.text.strip() or turn.quick_replies or turn.carousel or turn.actions):
        results.append(EvalResult("reply", False, "the bot sent an empty reply"))
    return results


def check(turn: BotTurn, profile: Profile, **expect: Any) -> list[EvalResult]:
    """Python-test helper: ``assert_passed(check(turn, profile, contains="hello"))``."""
    return evaluate(turn, expect, profile)


def assert_passed(results: list[EvalResult]) -> None:
    failed = [r for r in results if not r.passed]
    if failed:
        raise AssertionError("\n".join(str(r) for r in failed))
