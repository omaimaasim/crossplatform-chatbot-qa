"""Unit tests for discovery helpers, intake, backup locators, run history and the results site."""

from __future__ import annotations

import json
from pathlib import Path

from chatqa.config.profile import Locator
from chatqa.config.settings import Settings
from chatqa.discover import Discovery, clean_reply, write
from chatqa.drivers import healing
from chatqa.intake import check
from chatqa.reporting import history, site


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


def test_site_links_dashboards_and_reports(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "web-summary.json").write_text(json.dumps({"totals": {"passed": 9, "failed": 1, "skipped": 0,
                                                                 "pass_rate": 0.9}}))
    (src / "web-dashboard.html").write_text("<html></html>")
    (src / "coverage.md").write_text("# x\n\n- **40 / 40 requirements covered (100%)**\n")
    page = site.build(src, tmp_path / "out").read_text()
    assert "web-dashboard.html" in page and "Web run dashboard" in page
