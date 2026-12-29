"""Tests WhatsApp, Slack and Microsoft Teams bots without a real account.

A messaging bot is a webhook: the platform posts the user's message to it, and the bot posts its answers to
the platform's API. This driver plays the platform. It sends the same signed JSON the platform sends, and runs
a small local server that receives the answers.

The bot under test needs a test build that sends answers to this server instead of slack.com or
graph.facebook.com (one base-URL setting in most SDKs). Teams bots already answer to the ``serviceUrl`` inside
each message, but must accept unsigned test messages: only Microsoft can sign real ones.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform
from chatqa.core.exceptions import BotReplyTimeout, InfrastructureError, ProfileError, UnsupportedOperation
from chatqa.core.models import BotMessage, BotTurn
from chatqa.core.waits import poll_until
from chatqa.drivers.api import dig
from chatqa.drivers.base import Capability, ChatbotDriver


@dataclass
class Channel:
    """One conversation with one user, in the words of one platform."""

    secret: str = ""
    user: str = field(default_factory=lambda: str(uuid.uuid4().int)[:11])

    def event(self, text: str, callback: str) -> dict[str, Any]:
        """What the platform posts when the user writes ``text``."""
        raise NotImplementedError

    def tap(self, label: str, message: BotMessage, callback: str) -> dict[str, Any]:
        """What the platform posts when the user taps a button of ``message``."""
        raise NotImplementedError

    def sign(self, body: bytes) -> dict[str, str]:
        return {}

    def message_of(self, path: str, body: dict[str, Any]) -> BotMessage | None:
        """The bot's call to the platform -> a message the user would see (None for typing, read receipts...)."""
        raise NotImplementedError

    def accepted(self, message_id: str) -> dict[str, Any]:
        """What the platform's API answers to the bot."""
        raise NotImplementedError

    def edited(self, path: str, body: dict[str, Any]) -> str | None:
        """The id of the message this call changes (bots "stream" by editing), or None for a new message."""
        return None

    def problems(self, message: BotMessage) -> list[str]:
        """Reasons the real platform would reject or cut this message."""
        return []


class Slack(Channel):
    def event(self, text: str, callback: str) -> dict[str, Any]:
        now = f"{time.time():.6f}"
        return {"type": "event_callback", "team_id": "T0CHATQA", "api_app_id": "A0CHATQA",
                "event_id": f"Ev{uuid.uuid4().hex[:10].upper()}", "event_time": int(float(now)),
                "event": {"type": "message", "channel_type": "im", "channel": f"D{self.user}",
                          "user": f"U{self.user}", "text": text, "ts": now, "event_ts": now}}

    def tap(self, label: str, message: BotMessage, callback: str) -> dict[str, Any]:
        """Slack sends taps as a "block_actions" payload to the interactivity address, not as a message."""
        now = f"{time.time():.6f}"
        button = next(e for b in _blocks(message.raw) for e in b.get("elements") or [] if dig(e, "text.text") == label)
        action = {k: button[k] for k in ("type", "action_id", "value", "text") if k in button}
        channel = f"D{self.user}"
        return {"type": "block_actions", "api_app_id": "A0CHATQA", "team": {"id": "T0CHATQA"},
                "user": {"id": f"U{self.user}"}, "channel": {"id": channel}, "trigger_id": uuid.uuid4().hex,
                "response_url": f"{callback}/response/{channel}",
                "container": {"type": "message", "channel_id": channel}, "message": message.raw,
                "actions": [{**action, "action_ts": now}]}

    def sign(self, body: bytes) -> dict[str, str]:
        ts = str(int(time.time()))
        digest = hmac.new(self.secret.encode(), b"v0:" + ts.encode() + b":" + body, hashlib.sha256).hexdigest()
        return {"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": f"v0={digest}"}

    def message_of(self, path: str, body: dict[str, Any]) -> BotMessage | None:
        if not path.endswith(("chat.postMessage", "chat.update")) or body.get("channel") != f"D{self.user}":
            return None
        blocks = _blocks(body)
        buttons = [str(dig(e, "text.text", "")) for b in blocks for e in b.get("elements") or []
                   if isinstance(e, dict) and e.get("type") == "button"]
        text = "\n".join(str(dig(b, "text.text")) for b in blocks if dig(b, "text.text")) or str(body.get("text") or "")
        return BotMessage(text, quick_replies=buttons, raw=body)

    def accepted(self, message_id: str) -> dict[str, Any]:
        return {"ok": True, "channel": f"D{self.user}", "ts": message_id}

    def edited(self, path: str, body: dict[str, Any]) -> str | None:
        return str(body.get("ts")) if path.endswith("chat.update") else None


def _blocks(body: dict[str, Any]) -> list[dict[str, Any]]:
    blocks = body.get("blocks") or []
    return list(json.loads(blocks) if isinstance(blocks, str) else blocks)


class WhatsApp(Channel):
    def event(self, text: str, callback: str) -> dict[str, Any]:
        return self._message({"type": "text", "text": {"body": text}})

    def tap(self, label: str, message: BotMessage, callback: str) -> dict[str, Any]:
        action = dig(message.raw, "interactive.action", {})
        replies = [("button_reply", b.get("reply") or {}) for b in action.get("buttons") or []]
        replies += [("list_reply", r) for s in action.get("sections") or [] for r in s.get("rows") or []]
        kind, reply = next((k, r) for k, r in replies if r.get("title") == label)
        return self._message({"type": "interactive", "interactive": {"type": kind, kind: reply}})

    def _message(self, content: dict[str, Any]) -> dict[str, Any]:
        message = {"from": self.user, "id": f"wamid.{uuid.uuid4().hex}", "timestamp": str(int(time.time())), **content}
        value = {"messaging_product": "whatsapp",
                 "metadata": {"display_phone_number": "15550000000", "phone_number_id": "100000000000001"},
                 "contacts": [{"profile": {"name": "Test User"}, "wa_id": self.user}], "messages": [message]}
        return {"object": "whatsapp_business_account",
                "entry": [{"id": "100000000000000", "changes": [{"value": value, "field": "messages"}]}]}

    def sign(self, body: bytes) -> dict[str, str]:
        digest = hmac.new(self.secret.encode(), body, hashlib.sha256).hexdigest()
        return {"X-Hub-Signature-256": f"sha256={digest}"}

    def message_of(self, path: str, body: dict[str, Any]) -> BotMessage | None:
        if body.get("to") != self.user or body.get("status"):  # another user, or a read receipt
            return None
        if body.get("type") != "interactive":
            text = dig(body, "text.body")
            return BotMessage(str(text), raw=body) if text else None
        action = dig(body, "interactive.action", {})
        choices = [dig(b, "reply.title", "") for b in action.get("buttons") or []]
        choices += [r.get("title", "") for s in action.get("sections") or [] for r in s.get("rows") or []]
        return BotMessage(str(dig(body, "interactive.body.text", "")), quick_replies=choices, raw=body)

    def accepted(self, message_id: str) -> dict[str, Any]:
        return {"messaging_product": "whatsapp", "messages": [{"id": message_id}]}

    def problems(self, message: BotMessage) -> list[str]:
        buttons = [str(dig(b, "reply.title", "")) for b in dig(message.raw, "interactive.action.buttons", [])]
        limit = 1024 if dig(message.raw, "type") == "interactive" else 4096
        size = len(message.text)
        return [*([f"text has {size} characters, the limit is {limit}"] if size > limit else []),
                *([f"{len(buttons)} buttons, the limit is 3"] if len(buttons) > 3 else []),
                *(f"button {b!r} is longer than 20 characters" for b in buttons if len(b) > 20)]


class Teams(Channel):
    def event(self, text: str, callback: str) -> dict[str, Any]:
        return {"type": "message", "id": uuid.uuid4().hex, "channelId": "msteams", "serviceUrl": callback,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "text": text,
                "from": {"id": f"29:{self.user}", "name": "Test User"},
                "recipient": {"id": "28:chatqa-bot", "name": "Bot"},
                "conversation": {"id": f"a:{self.user}", "conversationType": "personal"}}

    def tap(self, label: str, message: BotMessage, callback: str) -> dict[str, Any]:
        """A tap on an "imBack" button sends the button's value as a normal message."""
        button = next(b for b in _teams_buttons(message.raw) if b.get("title") == label)
        if button.get("type") not in ("imBack", "messageBack"):
            raise UnsupportedOperation(f"Teams button type {button.get('type')!r} is not supported")
        return self.event(str(button.get("value") if button.get("type") == "imBack" else button.get("text")), callback)

    def message_of(self, path: str, body: dict[str, Any]) -> BotMessage | None:
        if f"a:{self.user}" not in httpx.URL(path).path or body.get("type") != "message":
            return None  # another conversation, or a typing activity
        cards = [a.get("content") or {} for a in body.get("attachments") or []]
        text = "\n".join(filter(None, [str(body.get("text") or ""), *(str(c.get("text") or "") for c in cards)]))
        return BotMessage(text, quick_replies=[str(b.get("title", "")) for b in _teams_buttons(body)],
                          carousel=[{"title": c.get("title"), "subtitle": c.get("subtitle")} for c in cards
                                    if c.get("title")], raw=body)

    def accepted(self, message_id: str) -> dict[str, Any]:
        return {"id": message_id}


def _teams_buttons(body: dict[str, Any]) -> list[dict[str, Any]]:
    cards = [a.get("content") or {} for a in body.get("attachments") or []]
    return [*dig(body, "suggestedActions.actions", []), *(b for c in cards for b in c.get("buttons") or [])]


CHANNELS: dict[str, type[Channel]] = {"slack": Slack, "whatsapp": WhatsApp, "teams": Teams}


class MessagingDriver(ChatbotDriver):
    platform = Platform.API

    def __init__(self, profile: Profile, transport: str) -> None:
        super().__init__(profile)
        cfg = profile.api.messaging.get(transport)
        if cfg is None or not profile.api.base_url:
            raise ProfileError(f"Profile '{profile.name}' has no api.messaging.{transport} (or no api.base_url)")
        if cfg.callback_port == 0 and not cfg.callback_header and transport != "teams":
            raise ProfileError(f"api.messaging.{transport}: callback_port 0 needs callback_header, "
                               "or the bot cannot know where to answer")
        self.cfg, self.transport = cfg, transport
        secret = os.getenv(cfg.secret_env, "") if cfg.secret_env else ""
        if cfg.secret_env and not secret:
            raise ProfileError(f"set {cfg.secret_env}: the secret the test bot checks {transport} messages with")
        self.channel = CHANNELS[transport](secret=secret)
        self.capabilities = frozenset({Capability.QUICK_REPLIES} if transport != "teams" else
                                      {Capability.QUICK_REPLIES, Capability.CAROUSEL})
        self.client = httpx.Client(base_url=profile.api.base_url, headers=profile.api.all_headers(),
                                   timeout=profile.waits.reply_timeout_ms / 1000)
        self._inbox: list[tuple[str, float, BotMessage]] = []  # message id, when it arrived, message
        self._lock = threading.Lock()
        self._changed_ms = 0.0
        self._text = ""
        self._server = self._start_server(cfg.callback_port)
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        self.callback = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._sent_ms = 0.0
        self._seen = 0
        self._failed: BotTurn | None = None

    # ---------------- the platform's side: receives the bot's answers ----------------
    def _start_server(self, port: int) -> ThreadingHTTPServer:
        driver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if "json" in self.headers.get("Content-Type", ""):
                    body = json.loads(raw or b"{}")
                else:  # Slack SDKs may send a form
                    body = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
                edited = (self.path.rsplit("/", 1)[-1] if self.command == "PUT"
                          else driver.channel.edited(self.path, body))
                message_id = edited or f"{time.time_ns() / 1e9:.6f}"
                message = driver.channel.message_of(self.path, body)
                if message is not None:
                    driver._receive(message_id, message)
                reply = driver.channel.accepted(message_id)
                if self.path.endswith("auth.test"):  # Slack's own SDK asks who it is before it answers
                    reply = {"ok": True, "team_id": "T0CHATQA", "user_id": "U0CHATQABOT", "bot_id": "B0CHATQA"}
                answer = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            do_PUT = do_POST  # Teams edits a message with PUT

            def log_message(self, format: str, *args: Any) -> None:
                """Quiet: the transcript already shows every message."""

        try:
            return ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError as exc:
            raise InfrastructureError(f"port {port} for the bot's answers is in use (parallel runs need "
                                      f"callback_port: 0 with callback_header): {exc}") from exc

    def _receive(self, message_id: str, message: BotMessage) -> None:
        with self._lock:
            self._changed_ms = self._now_ms()
            for i, (known, at, _) in enumerate(self._inbox):
                if known == message_id:  # an edit replaces what the user sees
                    self._inbox[i] = (known, at, message)
                    return
            self._inbox.append((message_id, self._changed_ms, message))

    @property
    def received(self) -> list[BotMessage]:
        """Every message the bot sent to this user so far."""
        with self._lock:
            return [m for _, _, m in self._inbox]

    # ---------------- the user's side ----------------
    def deliver(self, event: dict[str, Any], signature: dict[str, str] | None = None) -> httpx.Response:
        """Post one event to the bot's webhook, as the platform would."""
        path, kind, body = self.cfg.webhook, "application/json", json.dumps(event, ensure_ascii=False).encode()
        if event.get("type") == "block_actions":
            path, kind = self.cfg.interactive or path, "application/x-www-form-urlencoded"
            body = urlencode({"payload": body.decode()}).encode()
        headers = {"Content-Type": kind, **(self.channel.sign(body) if signature is None else signature)}
        if self.cfg.callback_header:
            headers[self.cfg.callback_header] = self.callback
        return self.client.post(path, content=body, headers=headers)

    def new_event(self, text: str) -> dict[str, Any]:
        return self.channel.event(text, self.callback)

    def _send(self, text: str, event: dict[str, Any]) -> None:
        self._text = text
        self._sent_ms, self._seen, self._failed = self._now_ms(), len(self._inbox), None
        try:
            res = self.deliver(event)
        except httpx.HTTPError as exc:
            self._failed = BotTurn(text, [], self._now_ms() - self._sent_ms, error=f"{type(exc).__name__}: {exc}")
            return
        if res.status_code >= 400:
            self._failed = BotTurn(text, [], self._now_ms() - self._sent_ms, status_code=res.status_code,
                                   error=res.text[:500] or f"HTTP {res.status_code}")

    def send_message(self, text: str) -> None:
        self._send(text, self.new_event(text))

    def click_quick_reply(self, label: str) -> None:
        messages = self._last_turn.messages if self._last_turn else []
        message = next((m for m in reversed(messages) if label in m.quick_replies), None)
        if message is None:
            shown = [q for m in messages for q in m.quick_replies]
            raise LookupError(f"the bot shows no button {label!r}; buttons: {shown}")
        self._send(label, self.channel.tap(label, message, self.callback))

    def wait_for_bot_reply(self, timeout_ms: int | None = None) -> BotTurn:
        if self._failed is not None:
            return self._failed
        waits = self.profile.waits
        poll_until(lambda: len(self._inbox) > self._seen, timeout_ms or waits.reply_timeout_ms, 20,
                   f"an answer from the bot (does the test bot send its answers to {self.callback}?)", BotReplyTimeout)
        # a bot may send several messages: done when nothing new came for `stable_ms`
        poll_until(lambda: self._now_ms() - self._changed_ms >= waits.stable_ms, waits.reply_timeout_ms, 20,
                   "the bot to finish sending", BotReplyTimeout)
        new = self._inbox[self._seen:]
        return BotTurn(self._text, [m for _, _, m in new], latency_ms=self._changed_ms - self._sent_ms,
                       first_token_ms=new[0][1] - self._sent_ms)

    def open_chat(self) -> None:
        """Nothing to open: the first message starts the conversation."""

    def close_chat(self) -> None:
        """Nothing to close."""

    def restart_conversation(self) -> None:
        """A new user, so the bot has no memory of the old conversation."""
        self.channel = type(self.channel)(secret=self.channel.secret)
        self.transcript.entries.clear()
        self._last_turn = None

    def quit(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self.client.close()
