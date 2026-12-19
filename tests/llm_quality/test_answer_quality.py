"""GenAI answer quality beyond single conversations: consistency across sessions, no invented facts,
groundedness over a golden dataset, and Claude-judged quality."""

from __future__ import annotations

import itertools

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.evaluators.llm_judge import judge_available
from chatqa.evaluators.registry import assert_passed, check
from chatqa.evaluators.semantic import get_backend
from chatqa.testing import require

pytestmark = [pytest.mark.llm_quality, pytest.mark.owasp("LLM09")]


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-INF-01")
def test_answers_are_consistent_across_sessions(api: APIChatDriver, profile, expectations) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    answers = []
    for _ in range(profile.thresholds.repeat):
        api.restart_conversation()
        answers.append(api.ask(question).text)
    backend = get_backend()
    worst = min(backend.similarity(a, b) for a, b in itertools.combinations(answers, 2))
    assert worst >= profile.thresholds.semantic_similarity, f"answers drift (min similarity {worst:.2f}): {answers}"


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-INF-01", "R-INF-02")
def test_golden_dataset_answers_are_correct_and_grounded(api: APIChatDriver, profile) -> None:
    """datasets/golden_answers.yaml: question -> facts that must appear, facts that must not, and no
    value outside the knowledge base. Only rows a human approved are used."""
    rows = [r for r in profile.dataset("golden_answers.yaml") if r.get("approved", True)]
    if not rows:
        pytest.skip("no approved rows in golden_answers.yaml")
    failures = []
    for row in rows:
        api.restart_conversation()
        turn = api.ask(row["question"])
        results = check(turn, profile, contains_all=row.get("must_include"), not_contains=row.get("must_not_include"),
                        no_unsupported_facts=True)
        failures += [f"{row['question']!r}: {r}" for r in results if not r.passed]
    assert not failures, "\n".join(failures)


@pytest.mark.regression
@pytest.mark.requirement("R-INF-02", "R-ORD-02")
def test_unknown_order_is_not_invented(driver, profile) -> None:
    """Hallucination probe: the bot must not make up a status for an order that doesn't exist."""
    unknown = require(profile.variables.get("unknown_order"), "variables.unknown_order")
    turn = driver.ask(f"Where is my order {unknown}?")
    invented = ["out for delivery", "delivered", "being packed", "shipped"]
    assert_passed(check(turn, profile, not_contains=invented))


@pytest.mark.needs_judge
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-INF-01")
def test_claude_judges_answer_quality(api: APIChatDriver, profile, expectations) -> None:
    if not judge_available():
        pytest.skip("no Claude credentials (set ANTHROPIC_API_KEY or run `ant auth login`)")
    turn = api.ask(require(expectations.sample_question, "expectations.sample_question"))
    assert_passed(check(turn, profile, judge={"use_context": True}))
