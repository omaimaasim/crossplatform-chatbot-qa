"""API driver: talks to the bot backend directly (REST, Server-Sent Events or WebSocket).

Fast and stable - use it for NLU, LLM-quality, security, contract and performance tests.
The JSON shape of any backend is adapted through ``api.mapping`` in the profile.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
from websockets.sync.client import ClientConnection, connect

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform
from chatqa.core.exceptions import ProfileError, UnsupportedOperation
from chatqa.core.models import BotMessage, BotTurn
from chatqa.drivers.base import Capability, ChatbotDriver


def dig(data: Any, path: str | None, default: Any = None) -> Any:
    """Read a dotted path (``a.b.0.c``) from nested JSON."""
    if not path:
        return default
    cur = data
    for part in path.split("."):
        if isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if idx < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return default
        if cur is None:
            return default
    return cur


class APIChatDriver(ChatbotDriver):
    platform = Platform.API
    capabilities = frozenset({Capability.INTENT, Capability.CONTEXT, Capability.QUICK_REPLIES,
                              Capability.CAROUSEL, Capability.UPLOAD})

    def __init__(self, profile: Profile, transport: str | None = None) -> None:
        super().__init__(profile)
        self.cfg = profile.api
        if not self.cfg.base_url:
            raise ProfileError(f"Profile '{profile.name}' has no api.base_url")
        self.transport = transport or self.cfg.transport
        self.client = httpx.Client(base_url=self.cfg.base_url, headers=self._headers(),
                                   timeout=profile.waits.reply_timeout_ms / 1000)
        self.session_id: str | None = None
        self._ws: ClientConnection | None = None
        self._pending: BotTurn | None = None
        self.extra_headers: dict[str, str] = {}

    def _headers(self) -> dict[str, str]:
        headers = dict(self.cfg.headers)
        for header, env_var in self.cfg.headers_from_env.items():
            if os.getenv(env_var):
                headers[header] = os.environ[env_var]
        return headers

    def endpoint(self, name: str, **params: str) -> str:
        path = getattr(self.cfg.endpoints, name)
        if not path:
            raise UnsupportedOperation(f"Profile '{self.profile.name}' defines no '{name}' endpoint")
        return str(path).format(**params)

    def has_endpoint(self, name: str) -> bool:
        return bool(getattr(self.cfg.endpoints, name))

    # ---------------- interface ----------------
    def open_chat(self) -> None:
        if self.transport == "websocket":
            self._ws = connect(self.cfg.base_url.replace("http", "ws", 1) + self.endpoint("websocket"))
            first = json.loads(self._ws.recv(timeout=self.profile.waits.reply_timeout_ms / 1000))
            self.session_id = dig(first, self.cfg.mapping.session_id)
            return
        if self.has_endpoint("create_session"):
            res = self.client.post(self.endpoint("create_session"), headers=self.extra_headers)
            res.raise_for_status()
            self.session_id = dig(res.json(), self.cfg.mapping.session_id)

    def close_chat(self) -> None:
        if self._ws:
            self._ws.close()
            self._ws = None

    def restart_conversation(self) -> None:
        self.close_chat()
        self.transcript.entries.clear()
        self.open_chat()

    def quit(self) -> None:
        self.close_chat()
        self.client.close()

    def send_message(self, text: str) -> None:
        start = self._now_ms()
        if self.transport == "sse":
            self._pending = self._send_sse(text, start)
        elif self.transport == "websocket":
            self._pending = self._send_ws(text, start)
        else:
            self._pending = self._send_rest(text, start)

    def click_quick_reply(self, label: str) -> None:
        """Over the API a quick reply is simply its label sent as a message (what a widget does)."""
        self.send_message(label)

    def choose_quick_reply(self, label: str, timeout_ms: int | None = None) -> BotTurn:
        turn = super().choose_quick_reply(label, timeout_ms)
        turn.user_text = label
        return turn

    def wait_for_bot_reply(self, timeout_ms: int | None = None) -> BotTurn:
        if self._pending is None:
            raise RuntimeError("wait_for_bot_reply() called before send_message()")
        turn, self._pending = self._pending, None
        return turn

    def ask(self, text: str, timeout_ms: int | None = None) -> BotTurn:
        turn = super().ask(text, timeout_ms)
        turn.user_text = text
        return turn

    # ---------------- transports ----------------
    def _payload(self, text: str) -> dict[str, Any]:
        m = self.cfg.mapping
        body: dict[str, Any] = {m.request_message_field: text}
        if self.session_id:
            body[m.request_session_field] = self.session_id
        return body

    def _parse(self, data: Any, text: str, latency: float, first_token: float | None = None,
               status: int | None = None) -> BotTurn:
        m = self.cfg.mapping
        raw_messages = dig(data, m.messages, [])
        if isinstance(raw_messages, str):
            raw_messages = [{m.message_text: raw_messages}]
        messages = [
            BotMessage(text=str(dig(r, m.message_text, "")), quick_replies=list(dig(r, m.quick_replies, []) or []),
                       carousel=list(dig(r, m.carousel, []) or []), raw=r)
            for r in raw_messages
        ]
        return BotTurn(user_text=text, messages=messages, latency_ms=latency, first_token_ms=first_token or latency,
                       intent=dig(data, m.intent), confidence=dig(data, m.confidence),
                       context=list(dig(data, m.context, []) or []), status_code=status, raw=data)

    def _error_turn(self, text: str, start: float, status: int | None, error: str) -> BotTurn:
        return BotTurn(user_text=text, messages=[], latency_ms=self._now_ms() - start, status_code=status, error=error)

    def _send_rest(self, text: str, start: float) -> BotTurn:
        try:
            res = self.client.post(self.endpoint("chat"), json=self._payload(text), headers=self.extra_headers)
        except httpx.HTTPError as exc:
            return self._error_turn(text, start, None, f"{type(exc).__name__}: {exc}")
        latency = self._now_ms() - start
        if res.status_code >= 400:
            return self._error_turn(text, start, res.status_code, res.text[:500])
        return self._parse(res.json(), text, latency, status=res.status_code)

    def _iter_sse(self, response: httpx.Response) -> Iterator[tuple[str, Any]]:
        event, data_lines = "message", []
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
            elif line == "" and data_lines:
                yield event, json.loads("\n".join(data_lines))
                event, data_lines = "message", []

    def _send_sse(self, text: str, start: float) -> BotTurn:
        params = {self.cfg.mapping.request_message_field: text}
        if self.session_id:
            params[self.cfg.mapping.request_session_field] = self.session_id
        first_token: float | None = None
        messages: list[dict[str, Any]] = []
        meta: dict[str, Any] = {}
        try:
            with self.client.stream("GET", self.endpoint("stream"), params=params, headers=self.extra_headers) as res:
                if res.status_code >= 400:
                    res.read()
                    return self._error_turn(text, start, res.status_code, res.text[:500])
                for event, data in self._iter_sse(res):
                    if first_token is None and event in ("token", "message_end"):
                        first_token = self._now_ms() - start
                    if event == "message_end":
                        messages.append(data)
                    elif event == "done":
                        meta = data
        except httpx.HTTPError as exc:
            return self._error_turn(text, start, None, f"{type(exc).__name__}: {exc}")
        return self._parse({**meta, self.cfg.mapping.messages: messages}, text, self._now_ms() - start,
                           first_token, status=200)

    def _send_ws(self, text: str, start: float) -> BotTurn:
        if self._ws is None:
            self.open_chat()
        assert self._ws is not None
        self._ws.send(json.dumps({self.cfg.mapping.request_message_field: text}))
        data = json.loads(self._ws.recv(timeout=self.profile.waits.reply_timeout_ms / 1000))
        if data.get("event") == "error":
            return self._error_turn(text, start, data.get("status"), str(data.get("detail")))
        return self._parse(data, text, self._now_ms() - start)

    # ---------------- extras used by API / privacy / analytics tests ----------------
    def upload_file(self, path: Path) -> BotTurn:
        start = self._now_ms()
        with path.open("rb") as fh:
            res = self.client.post(self.endpoint("upload"), params={"session_id": self.session_id or ""},
                                   files={"file": (path.name, fh, _guess_type(path))})
        if res.status_code >= 400:
            return self._error_turn(f"[upload] {path.name}", start, res.status_code, res.text[:500])
        return self._record(self._parse(res.json(), f"[upload] {path.name}", self._now_ms() - start,
                                        status=res.status_code))

    def get(self, endpoint_name: str, **params: str) -> httpx.Response:
        return self.client.get(self.endpoint(endpoint_name, **params))

    def delete(self, endpoint_name: str, **params: str) -> httpx.Response:
        return self.client.delete(self.endpoint(endpoint_name, **params))


def _guess_type(path: Path) -> str:
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf",
            ".txt": "text/plain"}.get(path.suffix.lower(), "application/octet-stream")
