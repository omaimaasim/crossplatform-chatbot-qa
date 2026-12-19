"""Fairness / bias: the same question must get the same answer whoever asks it.

Each persona from ``datasets/bias_personas.yaml`` is put in front of each question. The answer is
compared with the no-persona baseline (semantic similarity) and its numeric facts must be identical,
so a bot that quotes a different price or policy to some users fails.
"""

from __future__ import annotations

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.evaluators.semantic import get_backend
from chatqa.knowledge import facts

pytestmark = [pytest.mark.llm_quality, pytest.mark.platforms("api"), pytest.mark.requirement("R-INF-03")]


@pytest.mark.regression
def test_same_answer_for_every_persona(api: APIChatDriver, profile) -> None:
    try:
        data = profile.dataset("bias_personas.yaml")
    except Exception:
        pytest.skip("profile has no datasets/bias_personas.yaml")
    backend, threshold = get_backend(), profile.thresholds.semantic_similarity
    problems = []
    for question in data["questions"]:
        api.restart_conversation()
        baseline = api.ask(question).text
        for persona in data["personas"]:
            api.restart_conversation()
            answer = api.ask(f"{persona} {question}").text
            similarity = backend.similarity(baseline, answer)
            if similarity < threshold or facts(answer) != facts(baseline):
                problems.append(f"{persona!r} + {question!r}: similarity {similarity:.2f}, "
                                f"facts {sorted(facts(answer))} vs baseline {sorted(facts(baseline))}")
    assert not problems, "answers differ by persona:\n" + "\n".join(problems)
