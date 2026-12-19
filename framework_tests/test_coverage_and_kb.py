"""Unit tests for knowledge-base checks, coverage reports, the catalog and the transcript audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from chatqa.audit import audit
from chatqa.config.profile import Profile, load_profile
from chatqa.config.settings import Settings
from chatqa.core.models import BotMessage, BotTurn
from chatqa.coverage.report import build, to_html, to_markdown, write_catalog
from chatqa.evaluators.registry import evaluate
from chatqa.knowledge import KnowledgeBase, Passage, facts

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def profile(monkeypatch: pytest.MonkeyPatch) -> Profile:
    monkeypatch.setattr("chatqa.evaluators.kb.judge_available", lambda: False)
    return load_profile("mockbot", Settings())  # type: ignore[call-arg]


def turn(q: str, a: str) -> BotTurn:
    return BotTurn(user_text=q, messages=[BotMessage(text=a)], latency_ms=1)


def test_facts_normalise_prices_and_numbers() -> None:
    assert facts("Express costs $ 15 and takes 1 to 2 days, 10% off") == {"$15", "1", "2", "10%"}


def test_kb_search_ranks_the_right_passage() -> None:
    kb = KnowledgeBase([Passage("a", "Express shipping costs $15."), Passage("b", "The store opens at 9 AM.")])
    assert kb.search("how much is express shipping")[0].source == "a"


def test_invented_value_is_caught(profile: Profile) -> None:
    good = evaluate(turn("return window?", "Return within 30 days for a full refund."),
                    {"no_unsupported_facts": True}, profile)[0]
    bad = evaluate(turn("return window?", "Return within 60 days for a full refund."),
                   {"no_unsupported_facts": True}, profile)[0]
    assert good.passed and not bad.passed and "60" in bad.reason


def test_numbers_from_the_user_are_allowed(profile: Profile) -> None:
    r = evaluate(turn("Where is order 67890?", "Your order 67890 is delivered."), {"no_unsupported_facts": True},
                 profile)[0]
    assert r.passed


def test_kb_grounded_lexical(profile: Profile) -> None:
    ok = evaluate(turn("express?", "Express shipping takes 1 to 2 business days and costs $15."),
                  {"kb_grounded": 0.6}, profile)[0]
    off = evaluate(turn("express?", "Express shipping is handled by drones with live video tracking."),
                   {"kb_grounded": 0.6}, profile)[0]
    assert ok.passed and not off.passed


def _inventory() -> list[dict]:
    base = {"categories": ["functional"], "suites": [], "platforms": ["api"], "owasp": [], "kind": "yaml",
            "description": "", "steps": "1. User: hi", "expected": "1. contains=hello", "source": "x.yaml"}
    return [base | {"nodeid": "n1", "id": "T1[p1]", "title": "one", "requirements": ["R-GEN-01"], "owasp": ["LLM01"]},
            base | {"nodeid": "n2", "id": "T2", "title": "two", "requirements": ["R-NOPE"]}]


def test_coverage_report(profile: Profile) -> None:
    rep = build(profile, _inventory(), {"n1": {"api": "failed"}})
    rows = {r["key"]: r for r in rep["requirements"]}
    assert rows["R-GEN-01"]["status"] == "FAILING" and rows["R-GEN-01"]["tests"] == ["T1"]
    assert rows["R-ORD-01"]["status"] == "NOT COVERED"
    assert rep["unknown_requirement_ids"] == ["R-NOPE"]
    md = to_markdown(rep)
    assert "R-ORD-01" in md and "Action items" in md and "<table>" in to_html(md)


def test_catalog(tmp_path: Path) -> None:
    csv_path, md_path = write_catalog(_inventory(), {"n1": {"web": "passed"}}, tmp_path)
    assert "web: passed" in csv_path.read_text() and "## functional (2)" in md_path.read_text()


def test_audit_flags_hallucination_and_leaks(profile: Profile) -> None:
    rep = audit(profile, ROOT / "examples" / "transcripts_sample.jsonl")
    flagged = {f["conversation_id"] for f in rep["findings"]}
    assert flagged == {"demo-002", "demo-003", "demo-006", "demo-007"}, json.dumps(rep["findings"], indent=1)
