"""Response-time checks. Load / stress / soak tests run separately with k6 (perf/k6/)."""

from __future__ import annotations

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.reporting.dashboard import percentile
from chatqa.testing import require

pytestmark = pytest.mark.performance

SAMPLE_SIZE = 20


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-PRF-01")
@pytest.mark.owasp("LLM10")
def test_p95_response_time_within_budget(api: APIChatDriver, profile, expectations, request) -> None:
    question = require(expectations.sample_question, "expectations.sample_question")
    latencies = []
    for _ in range(SAMPLE_SIZE):
        turn = api.ask(question)
        assert turn.error is None, turn.error
        latencies.append(turn.latency_ms)
    request.node.user_properties.append(("latencies_ms", [round(x, 1) for x in latencies]))
    p50, p95 = percentile(latencies, 50), percentile(latencies, 95)
    assert p95 <= profile.thresholds.p95_latency_ms, f"p95 {p95:.0f} ms (p50 {p50:.0f}) > budget"


@pytest.mark.regression
@pytest.mark.platforms("api")
@pytest.mark.requirement("R-PRF-01")
def test_streaming_first_token_is_fast(profile, expectations) -> None:
    if not profile.api.endpoints.stream:
        pytest.skip("bot has no streaming endpoint")
    drv = APIChatDriver(profile, transport="sse")
    try:
        drv.open_chat()
        turn = drv.ask(require(expectations.sample_question, "expectations.sample_question"))
        assert turn.first_token_ms is not None
        budget = profile.thresholds.p95_latency_ms
        assert turn.first_token_ms <= budget, f"first token after {turn.first_token_ms:.0f} ms > {budget} ms"
        assert turn.first_token_ms <= turn.latency_ms
    finally:
        drv.quit()


@pytest.mark.smoke
@pytest.mark.regression
@pytest.mark.platforms("web", "android", "ios")
@pytest.mark.requirement("R-PRF-01")
def test_ui_round_trip_within_budget(driver, profile, expectations) -> None:
    turn = driver.ask(require(expectations.sample_question, "expectations.sample_question"))
    assert turn.latency_ms <= profile.thresholds.max_latency_ms, \
        f"reply took {turn.latency_ms:.0f} ms (limit {profile.thresholds.max_latency_ms})"
