"""Pytest plugin: collects per-test outcomes, writes the summary dashboard and, when enabled,
pushes results to TestRail / Jira / Google Chat at the end of the run."""

from __future__ import annotations

from typing import Any

import pytest

from chatqa.config.settings import Settings
from chatqa.core.logging import get_logger
from chatqa.reporting.dashboard import CATEGORIES, write_reports
from chatqa.testing import evidence_of

log = get_logger("collector")


class ResultCollector:
    """Each result travels on the test report, because with pytest-xdist the tests run in worker processes
    and only the main process (``main=True``) sees them all."""

    def __init__(self, settings: Settings, platform: str, profile: str, main: bool = True) -> None:
        self.main = main
        self.settings = settings
        self.platform = platform
        self.profile = profile
        self.results: list[dict[str, Any]] = []

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
        outcome = yield
        report = outcome.get_result()
        if report.when == "setup" and report.outcome != "skipped" and not report.failed:
            return
        if report.when == "teardown" and not report.failed:
            return
        if report.when == "call" or report.skipped or report.failed:
            props = dict(item.user_properties)
            report.chatqa = {
                "nodeid": item.nodeid,
                "name": item.name,
                "outcome": "skipped" if report.skipped else ("failed" if report.failed else "passed"),
                "phase": report.when,
                "duration_s": round(report.duration, 3),
                "platform": self.platform,
                "categories": [m.name for m in item.iter_markers() if m.name in CATEGORIES],
                "tags": sorted({m.name for m in item.iter_markers()}),
                "testrail_ids": [str(a) for m in item.iter_markers("testrail") for a in m.args]
                + ([props["testrail_id"]] if props.get("testrail_id") else []),
                "requirements": sorted({str(a) for m in item.iter_markers("requirement") for a in m.args}),
                "owasp": sorted({str(a) for m in item.iter_markers("owasp") for a in m.args}),
                "evidence": evidence_of(item),
                "latencies_ms": props.get("latencies_ms", []),
                "intent_checks": props.get("intent_checks", []),
                "transcript": props.get("transcript", ""),
                "message": str(report.longrepr)[-2000:] if report.failed or report.skipped else "",
            }

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        result = getattr(report, "chatqa", None)
        if result is None and report.failed:  # a worker process crashed: xdist reports it without our details
            result = {"nodeid": report.nodeid, "name": report.nodeid.split("::")[-1], "outcome": "failed",
                      "phase": report.when, "duration_s": 0, "platform": self.platform, "categories": [], "tags": [],
                      "testrail_ids": [], "requirements": [], "owasp": [], "evidence": "confirmed",
                      "latencies_ms": [], "intent_checks": [], "transcript": "",
                      "message": str(report.longrepr)[-2000:]}
        if result is not None:
            self.results.append(result)

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if not self.main or not self.results:
            return
        meta = {"profile": self.profile, "platform": self.platform}
        summary = write_reports(self.results, meta, self.settings.reports_dir)
        log.info("Summary written to %s", self.settings.reports_dir / "summary.html")
        self._integrations(summary)

    def _integrations(self, summary: dict[str, Any]) -> None:
        s = self.settings
        if s.testrail_enabled:
            from chatqa.integrations.testrail import TestRailReporter

            _safe("TestRail", lambda: TestRailReporter(s).publish(self.results, summary))
        if s.jira_enabled:
            from chatqa.integrations.jira import JiraBugReporter

            _safe("Jira", lambda: JiraBugReporter(s).report_failures(self.results))
        if s.gchat_enabled:
            from chatqa.integrations.gchat import post_summary

            _safe("Google Chat", lambda: post_summary(s, summary))


def _safe(name: str, fn: Any) -> None:
    """An integration outage must never hide the real test results."""
    try:
        fn()
    except Exception as exc:
        log.error("%s integration failed: %s", name, exc)
