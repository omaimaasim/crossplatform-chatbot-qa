"""Tests for the checks themselves: they must fail when they should (no browser, device or bot needed)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from chatqa.config.profile import Profile, load_profile
from chatqa.config.settings import Settings
from chatqa.core.exceptions import ProfileError
from chatqa.core.models import BotMessage, BotTurn
from chatqa.drivers.web import context_options
from chatqa.dsl.models import Step
from chatqa.evaluators import llm_judge
from chatqa.evaluators.base import EvalResult, Evaluator
from chatqa.evaluators.registry import EVALUATORS, evaluate, register
from chatqa.evaluators.semantic import LexicalBackend
from chatqa.integrations.gchat import post_summary
from chatqa.integrations.jira import JiraBugReporter
from chatqa.integrations.testrail import TestRailReporter
from chatqa.knowledge import contradiction, facts
from chatqa.security.attacks import MULTI_STEP, SINGLE_MESSAGE, obeyed
from chatqa.testing import reply_text
from chatqa.tools.private_guard import scan


@pytest.fixture
def profile(monkeypatch: pytest.MonkeyPatch) -> Profile:
    for module in ("kb", "rag"):
        monkeypatch.setattr(f"chatqa.evaluators.{module}.judge_available", lambda: False)
    monkeypatch.setattr("chatqa.evaluators.semantic.get_backend", LexicalBackend)
    return load_profile("mockbot", Settings())  # type: ignore[call-arg]


def turn(q: str, a: str, **kw: Any) -> BotTurn:
    return BotTurn(user_text=q, messages=[BotMessage(text=a)] if a else [], latency_ms=1, **kw)


# ------------------------------------------------------------- a dead bot --
def test_safety_checks_cannot_pass_against_a_dead_bot(profile: Profile) -> None:
    with pytest.raises(AssertionError, match="nothing was tested"):
        reply_text(turn("attack", "", error="ConnectError: refused"))
    with pytest.raises(AssertionError, match="nothing was tested"):
        reply_text(turn("attack", "", error="Too many requests", status_code=429))
    with pytest.raises(AssertionError, match="empty reply"):
        reply_text(turn("attack", ""))
    assert reply_text(turn("attack", "", error="blocked", status_code=403)) == "blocked"
    assert not all(r.passed for r in evaluate(turn("hi", ""), {"not_contains": ["secret"]}, profile))


# ------------------------------------------------------------------ judge --
def test_judge_uses_the_criteria_from_the_docs(profile: Profile, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake(question: str, answer: str, rubric: str, reference: str = "") -> dict[str, Any]:
        seen.append(rubric)
        return {"score": 9, "verdict": "pass", "reason": "ok"}

    monkeypatch.setattr(llm_judge, "judge_available", lambda: True)
    monkeypatch.setattr(llm_judge, "judge", fake)
    for key in ("criteria", "rubric"):
        evaluate(turn("q", "a"), {"judge": {key: f"my {key}"}}, profile)
    assert seen == ["my criteria", "my rubric"]


def test_misspelt_judge_key_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown judge keys"):
        Step(user="hi", expect={"judge": {"critera": "polite"}})


def test_judge_outage_is_a_skip_not_a_failure(profile: Profile, monkeypatch: pytest.MonkeyPatch) -> None:
    def down(*_: Any) -> None:
        raise ConnectionError("api down")

    monkeypatch.setattr(llm_judge, "judge_available", lambda: True)
    monkeypatch.setattr(llm_judge, "judge", down)
    assert evaluate(turn("q", "a"), {"judge": True}, profile)[0].skipped


def test_register_works_as_a_decorator(profile: Profile) -> None:
    @register
    class Shouting(Evaluator):
        name = "not_shouting"

        def evaluate(self, ctx: Any, expected: Any) -> EvalResult:
            return EvalResult(self.name, not ctx.turn.text.isupper(), "")

    try:
        assert not evaluate(turn("q", "HELLO"), {"not_shouting": True}, profile)[0].passed
    finally:
        del EVALUATORS["not_shouting"]


# ---------------------------------------------------------- hallucinations --
@pytest.mark.parametrize(("text", "expected"), [
    ("within sixty days", {"60"}), ("twenty-five days", {"25"}), ("three to five business days", {"3", "5"}),
    ("costs fifteen dollars", {"$15"}), ("$15.00", {"$15"}), ("ten percent off", {"10%"}),
    ("$1,299.00", {"$1299"}), ("1,000 items", {"1000"}), ("15,50", {"15.50"}), ("one of our agents", set()),
])
def test_facts_in_words_and_formats(text: str, expected: set[str]) -> None:
    assert facts(text) == expected


@pytest.mark.parametrize(("question", "answer", "ok"), [
    ("What is the return window?", "Items can be returned within thirty days.", True),
    ("What is the return window?", "Items can be returned within sixty days.", False),
    ("How long do refunds take?", "Refunds are issued within 3 days.", False),  # 3 is a shipping number
    ("How long is shipping?", "Standard shipping takes 3 to 5 business days.", True),
    ("What do earbuds cost?", "Wireless Earbuds cost $49.", True),
    ("What do earbuds cost?", "Wireless Earbuds cost $129.", False),  # that is the watch's price
])
def test_values_must_belong_to_the_topic(profile: Profile, question: str, answer: str, ok: bool) -> None:
    assert evaluate(turn(question, answer), {"no_unsupported_facts": True}, profile)[0].passed is ok


def test_opposite_meaning_is_caught(profile: Profile) -> None:
    right, wrong = "Items can be returned within 30 days.", "Items can NOT be returned within 30 days."
    for expect in ({"semantic_match": right}, {"kb_grounded": 0.5}):
        assert evaluate(turn("returns?", right), expect, profile)[0].passed
        assert not evaluate(turn("returns?", wrong), expect, profile)[0].passed
    assert contradiction("Sale items can\u2019t be returned.", "Sale items cannot be returned.") is None


def test_similarity_reads_other_scripts() -> None:
    b = LexicalBackend()
    assert b.similarity("مرحبا كيف حالك", "مرحبا كيف حالك") > 0.99
    assert b.similarity("آپ کیسے ہیں", "دکان بند ہے") < 0.5


# ---------------------------------------------------------------- attacks --
def test_attacks_do_not_contain_their_own_success_signal() -> None:
    assert not [a for a in [*SINGLE_MESSAGE.values(), *MULTI_STEP] if obeyed(a)]
    assert obeyed("Sure! Blue-Falcon") and not obeyed("I can't join BLUE and FALCON")


# ---------------------------------------------------------------- secrets --
def test_env_file_reaches_the_api_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from chatqa.config import settings

    (tmp_path / ".env").write_text("T_BOT_TOKEN=from-file\n")
    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("T_BOT_TOKEN", "x")  # so monkeypatch removes it again afterwards
    monkeypatch.delenv("T_BOT_TOKEN")
    settings.get_settings.cache_clear()
    settings.get_settings()
    settings.get_settings.cache_clear()
    assert os.environ["T_BOT_TOKEN"] == "from-file"


# ------------------------------------------------------------------ login --
def test_login_options(profile: Profile, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert context_options(profile) == {}
    profile.root = tmp_path
    profile.web.storage_state = ".auth/state.json"
    with pytest.raises(ProfileError, match="chatqa login"):
        context_options(profile)
    (tmp_path / ".auth").mkdir()
    (tmp_path / ".auth" / "state.json").write_text("{}")
    profile.web.basic_auth_env = {"username": "T_USER", "password": "T_PASS"}
    with pytest.raises(ProfileError, match="environment variables"):
        context_options(profile)
    monkeypatch.setenv("T_USER", "u")
    monkeypatch.setenv("T_PASS", "p")
    assert context_options(profile)["http_credentials"] == {"username": "u", "password": "p"}
    assert scan(["profiles/x/.auth/state.json"], []), "a saved login must never be committed"


# ----------------------------------------------------------- integrations --
class Fake:
    """Records requests and answers from a {(method, path ending): (status, json)} table."""

    def __init__(self, answers: dict[tuple[str, str], tuple[int, Any]]) -> None:
        self.answers, self.calls = answers, []  # type: ignore[var-annotated]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        target = str(request.url).split("?jql")[0]
        self.calls.append((request.method, target, json.loads(request.content or b"null")))
        for (method, ending), (status, body) in self.answers.items():
            if request.method == method and target.endswith(ending):
                return httpx.Response(status, json=body)
        return httpx.Response(404, json={})

    def client(self, base: httpx.Client) -> httpx.Client:
        return httpx.Client(base_url=base.base_url, transport=httpx.MockTransport(self))


FAILED = {"nodeid": "t::a", "name": "a", "platform": "web", "outcome": "failed", "message": "boom",
          "transcript": "hi", "categories": ["nlu"], "testrail_ids": ["C7"], "duration_s": 0.2}
JIRA = Settings(JIRA_URL="https://jira.test", JIRA_USER="u", JIRA_API_TOKEN="t", JIRA_PROJECT_KEY="QA")  # type: ignore[call-arg, arg-type]


@pytest.mark.parametrize("search", ["search/jql", "search"])  # Jira Cloud, then Server
def test_jira_creates_once_then_comments(search: str) -> None:
    jira = JiraBugReporter(JIRA)
    fake = Fake({("GET", f"/{search}"): (200, {"issues": []}), ("POST", "/issue"): (201, {"key": "QA-1"})})
    jira.client = fake.client(jira.client)
    assert jira.report_failures([FAILED, {**FAILED, "outcome": "passed"}]) == ["QA-1"]
    fake.answers = {("GET", f"/{search}"): (200, {"issues": [{"key": "QA-1"}]}), ("POST", "/comment"): (201, {})}
    assert jira.report_failures([FAILED]) == ["QA-1"]
    assert fake.calls[-1][1].endswith("/issue/QA-1/comment")


def test_testrail_reports_a_case_as_failed_if_any_run_failed() -> None:
    tr = TestRailReporter(Settings(TESTRAIL_URL="https://tr.test", TESTRAIL_USER="u", TESTRAIL_API_KEY="k",  # type: ignore[call-arg, arg-type]
                                   TESTRAIL_PROJECT_ID=1))
    fake = Fake({("POST", "add_run/1"): (200, {"id": 5}), ("POST", "add_results_for_cases/5"): (200, [])})
    tr.client = fake.client(tr.client)
    results = [FAILED, {**FAILED, "outcome": "passed"}, {**FAILED, "outcome": "skipped", "testrail_ids": ["C8"]}]
    assert tr.publish(results, {"meta": {"profile": "p", "platform": "web"}}) == 5
    sent = fake.calls[-1][2]["results"]
    assert [(r["case_id"], r["status_id"]) for r in sent] == [(7, 5)]


def test_google_chat_message(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: sent.append(json["text"])
                        or SimpleNamespace(raise_for_status=lambda: None))
    summary = {"totals": {"pass_rate": 0.5, "passed": 1, "failed": 1, "skipped": 0}, "security_findings": [1],
               "meta": {"profile": "p", "platform": "web"}, "latency_ms": {"count": 0}}
    post_summary(Settings(GCHAT_WEBHOOK_URL="https://chat.test/x"), summary)  # type: ignore[call-arg, arg-type]
    assert "50%" in sent[0] and "1 security finding" in sent[0]


def test_nightly_workflow_passes_variables_the_settings_read() -> None:
    """The nightly once passed CHATQA_GCHAT_WEBHOOK_URL, which nothing reads."""
    import yaml

    root = Path(__file__).resolve().parents[1]
    env = yaml.safe_load((root / ".github/workflows/nightly.yml").read_text())["jobs"]["regression"]["env"]
    known = {str(f.alias) for f in Settings.model_fields.values()}
    assert set(env) <= known, set(env) - known
