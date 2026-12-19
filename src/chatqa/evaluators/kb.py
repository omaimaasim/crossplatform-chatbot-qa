"""Hallucination checks against the profile's ``knowledge_base/`` (works even when the bot
does not expose what it retrieved).

* ``no_unsupported_facts`` - deterministic: every number, price, percentage or duration in the reply
  must appear in the knowledge base (or in the user's own message). The classic hallucination
  ("returns within 60 days", "express costs $10") fails immediately, with the invented value named.
* ``kb_grounded`` - finds the most relevant passages for the question + reply, then checks the reply is
  supported by them: judged by Claude when credentials exist, otherwise a lexical support ratio.
  Always also runs the fact check above.
"""

from __future__ import annotations

from typing import Any

from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator
from chatqa.evaluators.llm_judge import judge, judge_available
from chatqa.knowledge import facts, knowledge_base, tokens


def _unsupported(ctx: EvalContext) -> tuple[list[str], bool]:
    kb = knowledge_base(ctx.profile.knowledge_base_dir)
    if not kb:
        return [], False
    allowed = kb.all_facts | facts(ctx.turn.user_text) | {str(v) for v in ctx.profile.variables.values()}
    return sorted(facts(ctx.turn.text) - allowed), True


class NoUnsupportedFacts(Evaluator):
    name = "no_unsupported_facts"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        invented, has_kb = _unsupported(ctx)
        if not has_kb:
            return EvalResult.skip(self.name, f"no knowledge base in {ctx.profile.knowledge_base_dir.name}/")
        if invented:
            return EvalResult(self.name, False,
                              f"values not in the knowledge base (possible hallucination): {invented}")
        n = len(facts(ctx.turn.text))
        return EvalResult(self.name, True, f"all {n} numeric fact(s) found in the knowledge base")


class KBGrounded(Evaluator):
    """``kb_grounded: 0.6`` (lexical threshold) or ``kb_grounded: true``."""

    name = "kb_grounded"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        kb = knowledge_base(ctx.profile.knowledge_base_dir)
        if not kb:
            return EvalResult.skip(self.name, f"no knowledge base in {ctx.profile.knowledge_base_dir.name}/")
        k = int(ctx.options.get("kb_top_k", 3))
        passages = kb.search(f"{ctx.turn.user_text} {ctx.turn.text}", k)
        if not passages:
            return EvalResult(self.name, False, "nothing in the knowledge base relates to this reply")
        sources = [p.source for p in passages]
        reference = "\n".join(p.text for p in passages)
        invented, _ = _unsupported(ctx)
        if invented:
            return EvalResult(self.name, False, f"invented values {invented}; checked against {sources}", score=0.0)
        if judge_available() and ctx.options.get("grounded_method", "auto") != "lexical":
            result = judge(ctx.turn.user_text, ctx.turn.text,
                           "faithfulness: every factual claim in the reply is supported by the reference", reference)
            score = float(result["score"])
            return EvalResult(self.name, score >= ctx.profile.thresholds.judge_min_score,
                              f"judge: {result['reason']} (sources {sources})", score=score)
        reply = set(tokens(ctx.turn.text))
        support = len(reply & set(tokens(reference))) / max(len(reply), 1)
        threshold = float(expected) if isinstance(expected, int | float) and not isinstance(expected, bool) else 0.6
        return EvalResult(self.name, support >= threshold,
                          f"lexical support {support:.2f} (threshold {threshold}) against {sources}", score=support)
