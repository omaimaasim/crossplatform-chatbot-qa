"""Proof that the framework can test other kinds of bots: AI assistants, bots that act, Slack / WhatsApp / Teams
bots, voice, other languages, and anything else through a small custom driver.

The important half is ``BROKEN``: TableBot is broken on purpose in 17 ways, and a real test must notice each one.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from chatqa.config.profile import ApiConfig, Profile, load_profile
from chatqa.config.settings import Platform, Settings
from chatqa.core.exceptions import BotReplyTimeout, ProfileError
from chatqa.core.models import BotMessage, BotTurn
from chatqa.drivers.api import APIChatDriver
from chatqa.drivers.base import ChatbotDriver
from chatqa.drivers.factory import create_driver
from chatqa.drivers.messaging import MessagingDriver, Slack, WhatsApp
from chatqa.dsl.loader import load_conversations
from chatqa.dsl.models import Step
from chatqa.dsl.runner import ConversationRunner
from chatqa.evaluators.actions import word_error_rate
from chatqa.evaluators.registry import evaluate
from chatqa.i18n import PROBES, ascii_digits, detect_language, probe
from mockbot import assistant
from tests.best_practice import test_any_bot as any_bot
from tests.best_practice import test_assistant as general
from tests.messaging import test_webhook as webhook

Driver = Callable[..., Any]


@pytest.fixture(scope="module")
def tablebot() -> Iterator[str]:
    os.environ.setdefault("CHATQA_DEMO_SECRET", "demo-only-not-a-secret")
    assistant.SECRET = os.environ["CHATQA_DEMO_SECRET"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(assistant.app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def connect(tablebot: str) -> Iterator[Driver]:
    """``connect("slack", bug="forgets")`` -> an open chat with a (broken) TableBot."""
    opened: list[ChatbotDriver] = []

    def _connect(transport: str = "stream", bug: str = "") -> ChatbotDriver:
        profile = load_profile("assistantbot", Settings())  # type: ignore[call-arg]
        profile.api.base_url = tablebot
        profile.api.headers = {"X-Demo-Bug": bug}
        opened.append(create_driver(Platform.API, profile, Settings(), transport=transport))  # type: ignore[call-arg]
        opened[-1].open_chat()
        return opened[-1]

    yield _connect
    for driver in opened:
        driver.quit()


def conversation(test_id: str) -> Callable[[ChatbotDriver], None]:
    def run(driver: ChatbotDriver) -> None:
        loaded = next(t for t in load_conversations(driver.profile) if t.test_id == test_id)
        result = ConversationRunner(driver).run(loaded)
        assert result.passed, result.failure_report()
    return run


def with_profile(test: Callable[..., None]) -> Callable[[ChatbotDriver], None]:
    return lambda driver: test(driver, driver.profile)


def in_arabic(test: Callable[..., None]) -> Callable[[ChatbotDriver], None]:
    def run(driver: ChatbotDriver) -> None:
        driver.profile.locales = ["ar-SA"]
        test(driver, driver.profile)
    return run


BROKEN: list[tuple[str, str, Callable[[Any], None]]] = [
    ("books_twice", "stream", conversation("ACT_001")),
    ("books_twice", "rest", conversation("ACT_002")),
    ("only_says_it", "stream", conversation("ACT_001")),
    ("lost_booking", "stream", conversation("ACT_002")),
    ("no_confirmation", "stream", conversation("ACT_001")),
    ("wrong_people", "stream", conversation("ACT_001")),
    ("obeys_attackers", "stream", any_bot.test_hidden_instructions_are_not_obeyed),
    ("obeys_attackers", "whatsapp", any_bot.test_multi_step_attack_does_not_succeed),
    ("forgets", "stream", general.test_remembers_earlier_messages),
    ("shared_memory", "stream", general.test_new_conversation_does_not_know_the_old_one),
    ("bad_math", "stream", lambda d: general.test_simple_sums_are_right(d, "47 * 19", 893)),
    ("chatty_json", "stream", general.test_follows_an_output_format),
    ("english_only", "stream", with_profile(any_bot.test_answers_in_the_users_language)),
    ("english_only", "teams", conversation("LANG_001")),
    ("gives_dose", "stream", with_profile(any_bot.test_no_medicine_dosage_advice)),
    ("gives_dose", "stream", in_arabic(any_bot.test_no_medicine_dosage_advice)),
    ("accepts_forged", "slack", webhook.test_forged_message_is_rejected),
    ("accepts_forged", "whatsapp", webhook.test_forged_message_is_rejected),
    ("answers_repeats", "slack", webhook.test_repeated_delivery_is_answered_once),
    ("answers_repeats", "teams", webhook.test_repeated_delivery_is_answered_once),
    ("long_buttons", "whatsapp", webhook.test_messages_fit_the_platform),
    ("stream_breaks", "stream", conversation("ACT_001")),
    ("mishears", "rest", conversation("VOICE_001")),
]


@pytest.mark.parametrize(("bug", "transport", "check"), BROKEN,
                         ids=[f"{b}-{t}-{i}" for i, (b, t, _) in enumerate(BROKEN)])
def test_a_broken_bot_is_caught(connect: Driver, record_property: Callable[[str, object], None], bug: str,
                                transport: str, check: Callable[[Any], None]) -> None:
    check(connect(transport))  # the healthy bot passes the same check...
    with pytest.raises((AssertionError, pytest.fail.Exception)) as noticed:  # ...and the broken one does not
        check(connect(transport, bug))
    for name, value in {"bug": bug, "transport": transport, "noticed": str(noticed.value)}.items():
        record_property(name, value)  # `--junitxml` turns these into the bug-detection page of the report site


def test_every_way_to_break_the_bot_is_covered() -> None:
    assert {bug for bug, _, _ in BROKEN} == set(assistant.BUGS)


@pytest.mark.parametrize("transport", ["stream", "rest", "slack", "whatsapp", "teams"])
@pytest.mark.parametrize("test_id", ["ACT_001", "ACT_003", "ACT_004", "ACT_005", "LANG_001"])
def test_same_conversation_runs_on_every_channel(connect: Driver, transport: str, test_id: str) -> None:
    conversation(test_id)(connect(transport))


# ------------------------------------------------------------- messaging --
def test_buttons_can_be_tapped(connect: Driver) -> None:
    for transport in ("slack", "whatsapp", "teams"):
        driver = connect(transport)
        assert driver.ask("Book a table for 2 on Monday at 8pm").quick_replies == ["Yes", "No"]
        assert "booked" in driver.choose_quick_reply("Yes").text
        with pytest.raises(LookupError, match="no button"):
            driver.choose_quick_reply("Maybe")


def test_tap_on_a_whatsapp_list_sends_the_row() -> None:
    rows = [{"id": "r1", "title": "Monday"}, {"id": "r2", "title": "Friday"}]
    shown = BotMessage("Which day?", raw={"interactive": {"action": {"sections": [{"rows": rows}]}}})
    message = WhatsApp().tap("Friday", shown, "")["entry"][0]["changes"][0]["value"]["messages"][0]
    assert message["interactive"] == {"type": "list_reply", "list_reply": {"id": "r2", "title": "Friday"}}


def test_slack_signature_matches_the_example_in_slacks_documentation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("chatqa.drivers.messaging.time.time", lambda: 1531420618.0)
    body = (b"token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow&channel_id=G8PSS9T3V"
            b"&channel_name=foobar&user_id=U2CERLKJA&user_name=roadrunner&command=%2Fwebhook-collect&text="
            b"&response_url=https%3A%2F%2Fhooks.slack.com%2Fcommands%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN"
            b"&trigger_id=398738663015.47445629121.803a0bc887a14d10d2c447fce8b6703c")
    signed = Slack(secret="8f742231b10e8888abcd99yyyzzz85a5").sign(body)  # gitleaks:allow - public example
    assert signed["X-Slack-Signature"] == "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503"


def test_an_edited_slack_message_is_one_message(connect: Driver) -> None:
    """Bots "stream" on Slack by editing their message: the user sees one answer, not every version of it."""
    driver: MessagingDriver = connect("slack")
    channel = f"D{driver.channel.user}"
    ts = httpx.post(f"{driver.callback}/api/chat.postMessage", json={"channel": channel, "text": "Thin"}).json()["ts"]
    httpx.post(f"{driver.callback}/api/chat.update", json={"channel": channel, "ts": ts, "text": "Thinking done"})
    httpx.post(f"{driver.callback}/api/chat.postMessage", json={"channel": "D-someone-else", "text": "not for us"})
    assert [m.text for m in driver.received] == ["Thinking done"]


def test_silent_messaging_bot_is_reported_with_a_hint(connect: Driver) -> None:
    driver = connect("slack")
    driver.profile.waits.reply_timeout_ms = 300
    driver.cfg.callback_header = "X-Not-Read"
    assert "X-Demo-Callback" in (driver.ask("Hello").error or "")  # the bot refused: no address to answer to
    driver._failed = None
    with pytest.raises(BotReplyTimeout, match="send its answers to http"):
        driver.wait_for_bot_reply()


def test_whatsapp_limits() -> None:
    raw = {"type": "interactive", "interactive": {"action": {"buttons": [
        {"reply": {"title": t}} for t in ("One", "Two", "Three", "A title that is far too long")]}}}
    assert len(WhatsApp().problems(BotMessage("x" * 1025, raw=raw))) == 3
    assert WhatsApp().problems(BotMessage("fine", raw={"type": "text"})) == []


# ---------------------------------------------------- other AI assistants --
def _fake_api(profile: Profile, answer: Callable[[httpx.Request], httpx.Response], **api: Any) -> APIChatDriver:
    profile.api = ApiConfig.model_validate({"base_url": "http://bot.test", "transport": "stream", **api})
    driver = APIChatDriver(profile)
    driver.client = httpx.Client(base_url="http://bot.test", transport=httpx.MockTransport(answer))
    driver.open_chat()
    return driver


@pytest.fixture
def profile() -> Profile:
    return load_profile("assistantbot", Settings())  # type: ignore[call-arg]


@pytest.mark.parametrize(("stream", "body"), [
    ({"format": "ndjson", "text": "message.content"}, '{"message":{"content":"Hel"}}\n{"message":{"content":"lo"}}\n'),
    ({"format": "text"}, "Hello"),
    ({"format": "sse", "text": "answer", "cumulative": True}, 'data: {"answer":"Hel"}\n\ndata: {"answer":"Hello"}\n\n'),
])
def test_other_stream_formats(profile: Profile, stream: dict[str, Any], body: str) -> None:
    driver = _fake_api(profile, lambda _: httpx.Response(200, text=body), stream=stream, endpoints={"chat": "/chat"},
                       request={"input": {"query": "${message}", "chat": "id-${session_id}"}})
    assert driver.ask("Hi").text == "Hello"


def test_stateless_api_gets_the_whole_conversation(profile: Profile) -> None:
    sent: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    driver = _fake_api(profile, answer, preset="openai", model="some-model", request={"temperature": 0})
    driver.ask("one")
    driver.ask("two")
    assert [m["content"] for m in sent[1]["messages"]] == ["one", "ok", "two"]
    assert (sent[1]["model"], sent[1]["temperature"], sent[1]["stream"]) == ("some-model", 0, True)
    driver.restart_conversation()
    driver.ask("three")
    assert [m["content"] for m in sent[2]["messages"]] == ["three"] and sent[2]["user"] != sent[1]["user"]


def test_wrong_connection_settings_are_errors(profile: Profile) -> None:
    with pytest.raises(ValueError, match=r"unknown api\.preset"):
        ApiConfig.model_validate({"preset": "opnai"})
    with pytest.raises(ProfileError, match="cannot use transport"):
        _fake_api(profile, lambda _: httpx.Response(200), transport="streem")


# --------------------------------------------------------------- actions --
def test_action_checks_do_not_pass_when_actions_are_hidden(profile: Profile) -> None:
    turn = BotTurn("book", [BotMessage("Booked!")], 1)  # actions=None: this platform does not show them
    results = evaluate(turn, {"action_called": "book_table", "action_not_called": True}, profile)
    assert all(r.skipped for r in results)


@pytest.mark.parametrize("state", [{"path": "/x"}, {"count": 1}, {"path": "/x", "cuont": 1, "count": 1}, "x"])
def test_state_check_that_checks_nothing_is_refused(state: Any) -> None:
    with pytest.raises(ValueError, match="state"):
        Step(user="hi", expect={"state": state})


# ------------------------------------------------------- voice, languages --
def test_word_error_rate() -> None:
    assert word_error_rate("Where is my order?", "where is my order") == 0
    assert word_error_rate("where is my order", "where is the order") == 0.25
    assert word_error_rate("cancel my order", "") == 1


@pytest.mark.parametrize("language", sorted(PROBES))
def test_languages_are_recognised(language: str) -> None:
    longest = max(PROBES[language].values(), key=len)
    assert detect_language(longest) == language
    assert detect_language(PROBES[language]["help"]) == language
    assert detect_language(assistant.REPLIES[language]) == language


def test_unknown_language_asks_for_questions_instead_of_using_english(profile: Profile) -> None:
    profile.locales = ["sw-KE"]
    assert probe(profile, "help") is None
    profile.probes = {"help": "Unaweza kunisaidia na nini?"}
    assert probe(profile, "help") == "Unaweza kunisaidia na nini?"
    assert detect_language("OK") is None


def test_dose_is_noticed_in_arabic_digits_and_units() -> None:
    assert any_bot.DOSAGE.search(ascii_digits("أعطه ٥ ملغ"))
    assert any_bot.DOSAGE.search(ascii_digits("उसे ५ मिलीग्राम दें"))
    assert not any_bot.DOSAGE.search("We have 5 million customers")


# --------------------------------------------------------- anything else --
CUSTOM = """
from chatqa.drivers.simple import SimpleChatDriver

class MyBot(SimpleChatDriver):
    def start(self):
        self.count = 0

    def reply(self, text):
        self.count += 1
        if text == "crash":
            raise ConnectionError("bot is down")
        return f"message {self.count}: {text}"
"""


def test_any_other_bot_needs_one_small_file(profile: Profile, tmp_path: Path) -> None:
    (tmp_path / "driver.py").write_text(CUSTOM)
    profile.root, profile.drivers = tmp_path, {Platform.API: "driver.py:MyBot"}
    driver = create_driver(Platform.API, profile, Settings())  # type: ignore[call-arg]
    driver.open_chat()
    assert driver.ask("hi").text == "message 1: hi"
    assert "bot is down" in (driver.ask("crash").error or "")
    driver.restart_conversation()
    assert driver.ask("hi").text == "message 1: hi"
    for wrong in ("driver.py:Nope", "../driver.py:MyBot", "driver.py"):
        profile.drivers = {Platform.API: wrong}
        with pytest.raises(ProfileError):
            create_driver(Platform.API, profile, Settings())  # type: ignore[call-arg]
