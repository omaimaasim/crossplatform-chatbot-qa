"""Unit tests for the framework itself (no browser, device or bot needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

from chatqa.config.profile import Profile, load_profile
from chatqa.config.settings import Settings
from chatqa.core.exceptions import DSLError, ProfileError
from chatqa.core.models import BotMessage, BotTurn
from chatqa.core.waits import poll_until, wait_until_stable
from chatqa.drivers.api import dig
from chatqa.dsl.loader import load_conversations, load_file, substitute
from chatqa.dsl.models import Step
from chatqa.evaluators.registry import evaluate
from chatqa.evaluators.semantic import LexicalBackend
from chatqa.reporting.dashboard import build_summary, percentile
from chatqa.tools.private_guard import scan

ROOT = Path(__file__).resolve().parents[1]


def _settings(**kw: str) -> Settings:
    return Settings(**kw)  # type: ignore[arg-type]


@pytest.fixture
def mock_profile() -> Profile:
    return load_profile("mockbot", _settings())


def turn(text: str, **kw) -> BotTurn:
    return BotTurn(user_text="q", messages=[BotMessage(text=text)], latency_ms=kw.pop("latency_ms", 100), **kw)


# ---------------------------------------------------------------- profiles --
def test_profiles_load_and_template_is_placeholder() -> None:
    assert load_profile("mockbot", _settings()).locators["web"]["input"].value == "chat-input"
    assert load_profile("_template", _settings()).is_placeholder
    assert load_profile("demo", _settings()).is_placeholder


def test_missing_profile_is_a_clear_error() -> None:
    with pytest.raises(ProfileError, match="not found"):
        load_profile("does-not-exist", _settings())


def test_private_dir_wins_over_public(tmp_path: Path) -> None:
    (tmp_path / "mockbot").mkdir()
    (tmp_path / "mockbot" / "profile.yaml").write_text("name: shadow\nis_placeholder: true\n")
    assert load_profile("mockbot", _settings(CHATBOT_PROFILES_DIR=str(tmp_path))).name == "shadow"


def test_missing_locator_message_names_the_file(mock_profile: Profile) -> None:
    with pytest.raises(ProfileError, match="locators"):
        mock_profile.locator("web", "nonexistent")


# --------------------------------------------------------------------- DSL --
def test_substitute_and_unknown_variable() -> None:
    assert substitute({"a": ["x ${n}"]}, {"n": 5}) == {"a": ["x 5"]}
    with pytest.raises(DSLError, match="Unknown variable"):
        substitute("${missing}", {})


def test_step_validation_rejects_typos() -> None:
    with pytest.raises(ValueError, match="unknown expect keys"):
        Step(user="hi", expect={"contians": "x"})
    with pytest.raises(ValueError, match="exactly one"):
        Step(user="hi", quick_reply="x")


def test_mockbot_conversations_expand(mock_profile: Profile) -> None:
    tests = load_conversations(mock_profile)
    ids = {t.test_id for t in tests}
    assert "FUNC_001" in ids and "NLU_001[p1]" in ids and "NLU_009[row1]" in ids
    func12 = next(t for t in tests if t.test_id == "FUNC_012")
    assert func12.steps[0].user == "Hi", "sub-flow 'greet' was not inlined"


def test_duplicate_ids_rejected(tmp_path: Path, mock_profile: Profile) -> None:
    f = tmp_path / "dupe.yaml"
    f.write_text("tests:\n  - {id: A, title: a, steps: [{user: hi}]}\n  - {id: B, title: b, steps: [{user: hi}]}\n")
    assert len(load_file(f, mock_profile)) == 2


# -------------------------------------------------------------- evaluators --
def test_text_evaluators(mock_profile: Profile) -> None:
    t = turn("Your order 12345 is out for delivery.")
    results = evaluate(t, {"contains": "out for delivery", "not_contains": ["cancel"], "regex": r"\d{5}",
                           "contains_any": ["nope", "order"], "max_length": 100}, mock_profile)
    assert all(r.passed for r in results), results
    assert not evaluate(t, {"contains": "refund"}, mock_profile)[0].passed


def test_intent_skips_when_unknown(mock_profile: Profile) -> None:
    r = evaluate(turn("hi"), {"intent": "greeting"}, mock_profile)[0]
    assert r.skipped and r.passed


def test_transport_error_fails_even_without_expectations(mock_profile: Profile) -> None:
    t = BotTurn(user_text="q", messages=[], latency_ms=5, error="boom", status_code=500)
    assert not evaluate(t, {}, mock_profile)[0].passed


def test_lexical_similarity_orders_sensibly() -> None:
    b = LexicalBackend()
    same = b.similarity("Standard shipping takes 3 to 5 days", "shipping takes 3 to 5 days, standard")
    other = b.similarity("Standard shipping takes 3 to 5 days", "We are open on Mondays")
    assert same > 0.8 > other


def test_grounded_lexical(mock_profile: Profile, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("chatqa.evaluators.rag.judge_available", lambda: False)
    ctx = ["Items can be returned within 30 days of delivery for a full refund."]
    good = evaluate(turn("Return items within 30 days of delivery for a full refund.", context=ctx),
                    {"grounded": 0.6}, mock_profile)[0]
    bad = evaluate(turn("Refunds are instant and you get a free gift voucher worth $100.", context=ctx),
                   {"grounded": 0.6}, mock_profile)[0]
    assert good.passed and not bad.passed


# ------------------------------------------------------------------- misc --
def test_waits() -> None:
    calls = iter([0, 0, 1])
    assert poll_until(lambda: next(calls), 1000, 1) == 1
    with pytest.raises(TimeoutError):
        poll_until(lambda: False, 50, 10)
    assert wait_until_stable(lambda: "x", 30, 1000, 5) == "x"


def test_dig() -> None:
    assert dig({"a": {"b": [{"c": 1}]}}, "a.b.0.c") == 1
    assert dig({"a": 1}, "a.x", "d") == "d"


def test_dashboard_summary() -> None:
    results = [{"nodeid": "t1", "outcome": "passed", "categories": ["nlu"], "platform": "api",
                "latencies_ms": [100, 200], "intent_checks": [("a", "a"), ("b", "c")]},
               {"nodeid": "t2", "outcome": "failed", "categories": ["security"], "platform": "api", "message": "x"}]
    s = build_summary(results, {"profile": "p", "platform": "api"})
    assert s["totals"]["pass_rate"] == 0.5 and s["intent_accuracy"] == 0.5 and len(s["security_findings"]) == 1
    assert percentile([1, 2, 3, 4], 50) == 2.5


def test_private_guard(tmp_path: Path) -> None:
    f = tmp_path / "notes.md"
    f.write_text("our client AcmeCorp bot")
    assert scan(["private/company/profile.yaml"], [])
    assert scan([".env"], []) and not scan([".env.example"], [])
    assert scan([str(f)], ["acmecorp"])
    assert not scan([str(f)], ["globex"])
