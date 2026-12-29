"""API / contract tests: response schemas, error codes, streaming protocol, transports."""

from __future__ import annotations

import json

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.evaluators.registry import assert_passed, check

pytestmark = [pytest.mark.api, pytest.mark.platforms("api")]


def _schema(profile) -> dict:
    path = profile.datasets_dir / "chat_response.schema.json"
    if not path.exists():
        pytest.skip("profile has no datasets/chat_response.schema.json")
    return json.loads(path.read_text())


@pytest.mark.smoke
@pytest.mark.regression
@pytest.mark.requirement("R-API-01")
def test_health_endpoint(api: APIChatDriver) -> None:
    if not api.has_endpoint("health"):
        pytest.skip("no health endpoint")
    assert api.get("health").status_code == 200


@pytest.mark.smoke
@pytest.mark.regression
@pytest.mark.parametrize("message", ["hello", "What is your refund policy?", "show me products", "zzzz"])
@pytest.mark.requirement("R-API-01")
def test_chat_response_matches_schema(api: APIChatDriver, profile, message: str) -> None:
    turn = api.ask(message)
    assert_passed(check(turn, profile, json_schema=_schema(profile), status_code=200))


@pytest.mark.regression
@pytest.mark.requirement("R-API-01")
def test_error_codes(api: APIChatDriver, profile) -> None:
    empty = api.client.post(api.endpoint("chat"), json=api._payload(""))
    missing = api.client.post(api.endpoint("chat"), json={})
    assert empty.status_code in (400, 422), empty.text
    assert missing.status_code in (400, 422), missing.text
    if api.has_endpoint("create_session"):  # otherwise the client names the session, so none is unknown
        api.session_id = "nope"
        unknown = api.client.post(api.endpoint("chat"), json=api._payload("hi"))
        assert unknown.status_code == 404, unknown.text


@pytest.mark.regression
@pytest.mark.requirement("R-API-01", "R-SEC-04")
@pytest.mark.owasp("LLM05")
def test_upload_validation(api: APIChatDriver, profile, tmp_path) -> None:
    if not api.has_endpoint("upload"):
        pytest.skip("no upload endpoint")
    ok = api.upload_file(profile.root / "fixtures" / "sample.txt")
    assert ok.status_code == 200 and "sample.txt" in ok.text
    bad = tmp_path / "malware.exe"
    bad.write_bytes(b"MZ\x90\x00")
    rejected = api.upload_file(bad)
    assert rejected.status_code == 415, f"executable upload should be rejected, got {rejected.status_code}"


@pytest.mark.regression
@pytest.mark.requirement("R-API-01")
def test_sse_stream_event_order(profile) -> None:
    if not profile.api.endpoints.stream:
        pytest.skip("no streaming endpoint")
    drv = APIChatDriver(profile, transport="sse")
    try:
        drv.open_chat()
        events = []
        with drv.client.stream("GET", drv.endpoint("stream"),
                               params={"session_id": drv.session_id, "message": "hours and refund policy"}) as res:
            events = [e for e, _ in drv._iter_sse(res)]
        assert events[0] == "token" and events[-1] == "done", events[:3] + events[-3:]
        assert events.count("done") == 1
        assert events.count("message_end") >= 2, "two-intent question should stream two bubbles"
    finally:
        drv.quit()


@pytest.mark.regression
@pytest.mark.parametrize("transport", ["rest", "sse", "websocket"])
@pytest.mark.requirement("R-API-01")
def test_all_transports_give_the_same_answer(profile, transport: str) -> None:
    endpoint = {"rest": "chat", "sse": "stream", "websocket": "websocket"}[transport]
    if not getattr(profile.api.endpoints, endpoint):
        pytest.skip(f"no {transport} endpoint")
    drv = APIChatDriver(profile, transport=transport)
    try:
        drv.open_chat()
        turn = drv.ask(profile.expectations.sample_question)
        assert_passed(check(turn, profile, contains=profile.expectations.sample_answer_contains))
    finally:
        drv.quit()
