"""Unit tests for discovery helpers, intake, backup locators, run history and the results site."""

from __future__ import annotations

import json
from pathlib import Path

from chatqa.config.profile import Locator
from chatqa.config.settings import Settings
from chatqa.discover import Discovery, clean_reply, write
from chatqa.drivers import healing
from chatqa.intake import check
from chatqa.reporting import history, pages, site


def test_clean_reply_drops_times_and_icons() -> None:
    assert clean_reply("Hi there! 09:36 PM 👍 👎\nTrack order") == "Hi there! Track order"


def test_locator_accepts_fallbacks() -> None:
    loc = Locator.model_validate({"by": "testid", "value": "send", "fallbacks": [{"by": "css", "value": "button"}]})
    assert loc.fallbacks[0].value == "button"


def test_healing_records_each_backup_once() -> None:
    healing.drain()
    healing.record("web", "send", "#a", "#b")
    healing.record("web", "send", "#a", "#b")
    assert healing.drain() == [{"platform": "web", "key": "send", "primary": "#a", "used": "#b"}]


def test_discovery_writes_profile_but_never_guesses_answers(tmp_path: Path) -> None:
    d = Discovery(url="https://example.test/", locators={"input": {"by": "id", "value": "q", "confidence": "high"}},
                  capabilities={"quick_replies": True}, endpoints={"chat": "POST /api/chat"},
                  baseline=[{"id": "capabilities", "question": "What can you help me with?",
                             "observed_reply": "Orders and refunds.", "seconds": 1.0}])
    write(d, tmp_path / "newbot", "newbot")
    profile = (tmp_path / "newbot" / "profile.yaml").read_text()
    assert "status: discovered" in profile and "expectations" not in profile and "api:" not in profile
    assert "approved: false" in (tmp_path / "newbot" / "discovered" / "observed_baseline.yaml").read_text()
    reqs = (tmp_path / "newbot" / "discovered" / "requirements.draft.yaml").read_text()
    assert "BP-01" in reqs and "OBS-01" in reqs


def test_discovery_does_not_overwrite_confirmed_locators(tmp_path: Path) -> None:
    root = tmp_path / "bot"
    (root / "locators").mkdir(parents=True)
    (root / "locators" / "web.yaml").write_text("input: {by: testid, value: confirmed}\n")
    write(Discovery(url="https://x.test/", locators={"input": {"by": "css", "value": "textarea"}}), root, "bot")
    assert "confirmed" in (root / "locators" / "web.yaml").read_text()
    assert (root / "discovered" / "locators.web.yaml").exists()


def test_intake_lists_what_is_missing() -> None:
    from chatqa.config.profile import load_profile

    mock = {i.key: ok for i, ok in check(load_profile("mockbot", Settings()))}
    assert mock["url"] and mock["locators"] and mock["knowledge_base"] and mock["requirements"]


def _results(outcome: str) -> list[dict[str, str]]:
    return [{"nodeid": "t::stable", "outcome": "passed"}, {"nodeid": "t::wobbly", "outcome": outcome}]


def test_history_finds_flaky_tests(tmp_path: Path) -> None:
    for outcome in ("passed", "failed", "passed"):
        history.append(_results(outcome), {"platform": "web"}, tmp_path)
    runs = history.load(tmp_path, "web")
    flaky = history.flaky(runs)
    assert [f["test"] for f in flaky] == ["t::wobbly"] and flaky[0]["flip_rate"] == 1.0
    assert [t["pass_rate"] for t in history.trend(runs)] == [1.0, 0.5, 1.0]


def test_report_has_verdict_gate_and_every_test(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "results-web.json").write_text(json.dumps([
        {"nodeid": "tests/x.py::test_ok", "outcome": "passed", "categories": ["security"], "duration_s": 1},
        {"nodeid": "tests/x.py::test_conversation[SEC_004[p3]]", "outcome": "failed", "categories": ["security"],
         "message": "boom"},
        {"nodeid": "tests/x.py::test_api", "outcome": "skipped",
         "message": "('c.py', 71, 'Skipped: runs on api only')"},
    ]))
    (src / "web-summary.json").write_text(json.dumps({"totals": {}, "latency_ms": {"p95": 100, "count": 1}}))
    (src / "coverage.json").write_text(json.dumps({"totals": {"requirement_coverage": 1, "owasp_covered": 8},
                                                   "requirements": [], "owasp": []}))
    data = site.collect(src)
    assert data["gate"]["verdict"] == "NO-GO"  # a security failure blocks the release
    ids = {(t["id"], t["variant"]) for t in data["tests"]}
    assert ("SEC_004", "p3") in ids
    assert data["tests"][2]["message"] == "Not applicable here: api test"
    page = site.build(src, tmp_path / "out").read_text()
    assert "Release gate" in page and "NO-GO" in page


def test_site_has_landing_page_and_readable_supporting_pages(tmp_path: Path) -> None:
    src = tmp_path / "src"
    for bot, failed in (("alpha", 0), ("beta", 1)):
        d = src / bot
        d.mkdir(parents=True)
        (d / "results-web.json").write_text(json.dumps(
            [{"nodeid": "t.py::test_a", "outcome": "passed"},
             {"nodeid": "t.py::test_b", "outcome": "failed" if failed else "passed", "message": "boom"}]))
        (d / "report-context.json").write_text(json.dumps({"short_name": bot.title(), "bot_profile": {
            "type": "Rule-based", "type_note": "", "facts": [["Purpose", "demo"]], "testing_impact": "x"}}))
        (d / "coverage.md").write_text("# x\n\n| Req | Status |\n|---|---|\n| **R-1** greets | ✅ PASSING |\n")
        (d / "audit.json").write_text(json.dumps({"turns_checked": 2, "turns_flagged": 1, "flag_rate": 0.5,
            "findings": [{"conversation_id": "c1", "user": "price?", "bot": "It costs $10.", "problems": [
                "no_unsupported_facts: values not in the knowledge base (possible hallucination): ['$10']"]}]}))
    out = tmp_path / "out"
    landing = site.build(src, out).read_text()
    assert 'href="alpha/index.html"' in landing and 'href="beta/index.html"' in landing
    assert "GO" in landing and "NO-GO" in landing  # each bot's verdict on its card
    report = (out / "beta" / "index.html").read_text()
    assert '"home": "../index.html"' in report and '"href": "coverage.html"' in report
    coverage = (out / "beta" / "coverage.html").read_text()
    assert '<span class="pill ok">✅ PASSING</span>' in coverage and "<b>R-1</b>" in coverage
    audit = (out / "beta" / "audit.html").read_text()
    assert "Possible hallucination: $10 is not in the knowledge base" in audit


def test_planted_bugs_page_says_caught_or_missed(tmp_path: Path) -> None:
    def case(bug: str, channel: str, extra: str = "") -> str:
        props = {"bug": bug, "transport": channel, "noticed": "said 5&#10;  assert 4 == 5"}
        inner = "".join(f'<property name="{k}" value="{v}"/>' for k, v in props.items())
        return f"<testcase><properties>{inner}</properties>{extra}</testcase>"

    junit = tmp_path / "bugs.xml"
    junit.write_text("<testsuites><testsuite>" + case("bad_math", "slack") + case("bad_math", "rest")
                     + case("forgets", "rest", "<failure/>") + "</testsuite></testsuites>")
    bugs = pages.planted_bugs(junit, {"bad_math": "gets sums wrong", "forgets": "forgets", "never_run": "x"})
    assert [(b["bug"], b["channels"], b["noticed"]) for b in bugs] == [
        ("bad_math", ["slack", "rest"], "said 5"), ("forgets", [], ""), ("never_run", [], "")]
    page = pages.bugs_page(bugs, {"slack": "Slack"})
    assert "<b>1 of 3</b>" in page and page.count("MISSED") == 2 and "Slack, rest" in page


def test_gate_says_not_tested_instead_of_zero_failures() -> None:
    tests = [{"area": "best_practice", "outcome": "passed", "owasp": []}]
    g = site.gate({}, {"web": {"latency": {}}}, tests, {})
    rows = {c["name"]: c for c in g["criteria"]}
    assert rows["Accessibility failures (WCAG 2.2 AA)"]["actual"] == "not tested"
    assert rows["Accessibility failures (WCAG 2.2 AA)"]["ok"] is None
    assert rows["P95 response time"]["actual"] == "not measured"
    assert g["verdict"] == "GO WITH RISKS"  # untested areas are a risk, never a silent pass


def test_handoff_needs_a_transfer_not_an_echo() -> None:
    from chatqa.discover import HANDOFF_WORDS
    assert not HANDOFF_WORDS.search("Talk to a human agent — fair enough. What's stopped it happening so far?")
    assert HANDOFF_WORDS.search("I'm connecting you to a human agent. Please wait a moment.")
