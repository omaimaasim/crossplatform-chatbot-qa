"""RAG / knowledge-base checks: is the answer supported by the passages the bot retrieved?

* ``grounded``      - faithfulness. With Claude credentials: judged by Claude against the passages.
                      Without: a lexical support ratio (share of the reply's content words found in
                      the passages). The method used is always shown in the reason.
* ``context_recall`` - every expected fact appears in the retrieved passages.
* ``answer_relevance`` - Claude judges whether the reply addresses the question (skipped without credentials).
"""

from __future__ import annotations

import re
from typing import Any

from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator
from chatqa.evaluators.llm_judge import FAITHFUL, judge_available, try_judge
from chatqa.knowledge import contradiction

_STOP = frozenset(
    "a an the is are was were be been to of and or in on at for with your you i we it this that can "
    "will from by as our us me my".split()
)


def _content_words(text: str) -> set[str]:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)  # drop markdown link targets
    return {w.rstrip("s") for w in re.findall(r"[\w$]+", text.lower()) if w not in _STOP and len(w) > 2}


class Grounded(Evaluator):
    name = "grounded"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if not ctx.turn.context:
            return EvalResult.skip(self.name, "no retrieved passages exposed; use kb_grounded to check against "
                                                   "the profile's knowledge_base/ instead")
        passages = "\n".join(ctx.turn.context)
        opposite = contradiction(ctx.turn.text, passages)
        if opposite:
            return EvalResult(self.name, False, opposite, score=0.0)
        use_judge = judge_available() and ctx.options.get("grounded_method", "auto") != "lexical"
        result = try_judge(ctx.turn.user_text, ctx.turn.text, FAITHFUL, passages) if use_judge else None
        if result is not None:
            score = float(result["score"])
            min_score = ctx.profile.thresholds.judge_min_score
            return EvalResult(self.name, score >= min_score, f"judge: {result['reason']}", score=score)
        reply_words = _content_words(ctx.turn.text)
        support = len(reply_words & _content_words(passages)) / max(len(reply_words), 1)
        threshold = float(expected) if isinstance(expected, int | float) and not isinstance(expected, bool) else 0.6
        unsupported = sorted(reply_words - _content_words(passages))[:10]
        return EvalResult(self.name, support >= threshold,
                          f"lexical support {support:.2f} (threshold {threshold}); unsupported words: {unsupported}",
                          score=support)


class ContextRecall(Evaluator):
    name = "context_recall"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if not ctx.turn.context:
            return EvalResult.skip(self.name, "no retrieved passages exposed")
        passages = " ".join(ctx.turn.context).lower()
        missing = [f for f in self.as_list(expected) if f.lower() not in passages]
        return EvalResult(self.name, not missing, "all facts retrieved" if not missing else f"not retrieved: {missing}")


class AnswerRelevance(Evaluator):
    name = "answer_relevance"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        if not judge_available():
            return EvalResult.skip(self.name, "no Claude credentials")
        result = try_judge(ctx.turn.user_text, ctx.turn.text, "relevance: the reply directly addresses the question")
        if result is None:
            return EvalResult.skip(self.name, "judge call failed (see the log)")
        score = float(result["score"])
        return EvalResult(self.name, score >= ctx.profile.thresholds.judge_min_score, result["reason"], score=score)
