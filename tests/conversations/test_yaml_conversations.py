"""Runs every YAML conversation test in the selected profile, on the selected platform.

QA adds tests by adding YAML under ``<profile>/conversations/`` - this file never changes.
"""

from __future__ import annotations

from typing import Any

import allure
import pytest

from chatqa.config.profile import load_profile
from chatqa.config.settings import get_settings
from chatqa.drivers.base import ChatbotDriver
from chatqa.dsl.loader import LoadedTest, load_conversations
from chatqa.dsl.runner import ConversationRunner
from chatqa.reporting.allure_helpers import attach_evals, attach_transcript

KNOWN_MARKERS = {"smoke", "regression", "sanity", "functional", "nlu", "llm_quality", "security", "ui", "visual",
                 "accessibility", "performance", "network", "mobile", "compatibility", "api", "localization",
                 "privacy", "analytics", "needs_judge"}


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "conversation" not in metafunc.fixturenames:
        return
    settings = get_settings()
    profile = load_profile(settings.profile, settings)
    params = []
    for lt in load_conversations(profile):
        marks: list[Any] = [getattr(pytest.mark, t) for t in lt.test.tags if t in KNOWN_MARKERS]
        marks.append(pytest.mark.platforms(*lt.test.platforms))
        if lt.test.testrail_id:
            marks.append(pytest.mark.testrail(lt.test.testrail_id))
        if lt.test.requirements:
            marks.append(pytest.mark.requirement(*lt.test.requirements))
        if lt.test.owasp:
            marks.append(pytest.mark.owasp(*lt.test.owasp))
        params.append(pytest.param(lt, id=lt.test_id, marks=marks))
    metafunc.parametrize("conversation", params)


def test_conversation(conversation: LoadedTest, driver: ChatbotDriver, request: pytest.FixtureRequest) -> None:
    allure.dynamic.title(f"{conversation.test_id}: {conversation.test.title}")
    for tag in conversation.test.tags:
        allure.dynamic.tag(tag)

    result = ConversationRunner(driver).run(conversation)

    intent_checks = []
    all_evals = []
    for i, run in enumerate(result.runs, 1):
        attach_transcript(run.transcript, f"Transcript run {i}")
        for step in run.steps:
            all_evals += step.evals
            attach_evals(step.evals, f"Checks run {i}: {step.step.user or step.step.quick_reply or step.step.action}")
            for e in step.evals:
                if e.name == "intent" and not e.skipped and step.turn is not None:
                    intent_checks.append((step.step.expect.get("intent"), step.turn.intent))
    request.node.user_properties.append(("intent_checks", intent_checks))
    if conversation.test.testrail_id:
        request.node.user_properties.append(("testrail_id", conversation.test.testrail_id))

    assert result.passed, result.failure_report()
    if all_evals and all(e.skipped for e in all_evals):
        pytest.skip("; ".join(sorted({e.reason for e in all_evals})))
