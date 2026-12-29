"""Chatbot profiles: everything bot-specific lives in one folder, never in framework code.

Lookup order for ``--profile=<name>`` (first match wins):
  1. ``$CHATBOT_PROFILES_DIR/<name>``  (e.g. a separate private repo)
  2. ``private/<name>``                (git-ignored, for company bots)
  3. ``profiles/<name>``               (public: mockbot, demo, _template)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from chatqa.config.settings import PROJECT_ROOT, Platform, Settings
from chatqa.core.exceptions import MissingInput, ProfileError


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Locator(_Strict):
    """How to find one UI element. ``by``: css | xpath | testid | id | accessibility_id | text."""

    by: str = "css"
    value: str
    # tried in order when the main locator finds nothing; a warning is recorded so it can be fixed
    fallbacks: list[Locator] = Field(default_factory=list)
    # web only: the iframe this element is in. Default: ``web.frame``. "" = the page itself, e.g. a launcher
    # button that sits outside the chat's iframe.
    frame: str | None = None


Locator.model_rebuild()


class WebConfig(_Strict):
    url: str = ""
    open_chat: bool = True  # click the launcher before the test starts
    frame: str = ""  # CSS selector of the iframe the chat lives in ("outer >>> inner" when nested)
    # a site behind a login: `chatqa login --profile <name>` saves the signed-in session to this file
    storage_state: str = ""  # relative to the profile folder, e.g. .auth/state.json (git-ignored)
    basic_auth_env: dict[str, str] = Field(default_factory=dict)  # {username: ENV_VAR, password: ENV_VAR}
    browsers: list[str] = Field(default_factory=lambda: ["chromium"])
    viewport: dict[str, int] = Field(default_factory=lambda: {"width": 1280, "height": 800})


class MobileConfig(_Strict):
    # browser = mobile web in Chrome/Safari; native = native app; webview = chat inside a WebView
    mode: str = "browser"
    url: str = ""  # for mode=browser
    open_chat: bool = True
    capabilities: dict[str, Any] = Field(default_factory=dict)
    webview_context_hint: str = "WEBVIEW"


class ApiEndpoints(_Strict):
    create_session: str | None = None  # POST, returns session id
    chat: str | None = None  # POST, REST transport
    stream: str | None = None  # GET, SSE transport
    websocket: str | None = None  # WS transport
    history: str | None = None  # GET {session_id}
    delete_session: str | None = None  # DELETE {session_id}
    analytics: str | None = None  # GET {session_id}
    feedback: str | None = None
    upload: str | None = None
    voice: str | None = None  # POST an audio file, returns the transcript and the reply
    logs: str | None = None  # debug log endpoint (privacy checks)
    health: str | None = None


class ApiMapping(_Strict):
    """Where to find things in the bot's JSON (dotted paths) - adapts the APIDriver to any backend."""

    session_id: str = "session_id"
    request_session_field: str = "session_id"
    request_message_field: str = "message"
    messages: str = "messages"
    message_text: str = "text"
    quick_replies: str = "quick_replies"
    carousel: str = "carousel"
    intent: str | None = "intent"
    confidence: str | None = "confidence"
    context: str | None = "context"
    actions: str | None = None  # list of tool calls, when the API shows them
    action_name: str = "name"  # inside one action
    action_args: str = "arguments"  # inside one action: an object, or JSON text
    transcript: str = "transcript"  # voice: what the bot heard


class StreamConfig(_Strict):
    """How a reply that is streamed over POST looks (transport: stream)."""

    format: str = "sse"  # sse | ndjson | text
    text: str = "text"  # dotted path to the new piece of text in each event
    actions: str | None = None  # dotted path to tool calls in each event
    cumulative: bool = False  # True when every event repeats the whole text so far


class MessagingConfig(_Strict):
    """One messaging platform. The framework plays the platform: it signs and posts the user's message to the
    bot's webhook and receives the bot's answers on a local server. No real account is used."""

    webhook: str  # path of the bot's webhook, e.g. /webhook/slack
    interactive: str | None = None  # Slack: path that receives button taps, if it is not the webhook
    secret_env: str | None = None  # ENV_VAR with the signing secret / app secret the bot checks
    # the test bot must send its answers to http://127.0.0.1:<port>. 0 = any free port (needs callback_header;
    # Teams always tells the bot the address)
    callback_port: int = 8799
    callback_header: str | None = None  # a test build may take the answer address from this header instead


OPENAI_PRESET: dict[str, dict[str, Any]] = {
    "endpoints": {"chat": "/v1/chat/completions"},
    "mapping": {"messages": "choices.0.message.content", "actions": "choices.0.message.tool_calls",
                "action_name": "function.name", "action_args": "function.arguments",
                "intent": None, "confidence": None, "context": None},
    "stream": {"text": "choices.0.delta.content", "actions": "choices.0.delta.tool_calls"},
    "request": {"messages": "${history}", "user": "${session_id}"},
}


class ApiConfig(_Strict):
    base_url: str = ""
    # openai = the "chat completions" format most AI assistants and model servers offer. Values set in the
    # profile win over the preset.
    preset: str | None = None
    model: str = ""  # sent as `model` when set
    # rest | sse (GET) | stream (POST) | websocket | slack | whatsapp | teams
    transport: str = "rest"
    # JSON body to send. ${message}, ${session_id} and ${history} (the whole conversation, for stateless
    # APIs) are filled in. Empty = {message field: text, session field: id} from the mapping.
    request: dict[str, Any] = Field(default_factory=dict)
    stream: StreamConfig = Field(default_factory=StreamConfig)
    messaging: dict[str, MessagingConfig] = Field(default_factory=dict)  # slack | whatsapp | teams
    headers: dict[str, str] = Field(default_factory=dict)
    headers_from_env: dict[str, str] = Field(default_factory=dict)  # header -> ENV_VAR (secrets)
    endpoints: ApiEndpoints = Field(default_factory=ApiEndpoints)
    mapping: ApiMapping = Field(default_factory=ApiMapping)
    fault_header: str | None = None  # header that makes the backend fail on purpose (test env only)

    def all_headers(self) -> dict[str, str]:
        """Fixed headers plus the secret ones that are set in the environment."""
        return {**self.headers, **{h: os.environ[v] for h, v in self.headers_from_env.items() if os.getenv(v)}}

    @model_validator(mode="before")
    @classmethod
    def _apply_preset(cls, data: Any) -> Any:
        if not isinstance(data, dict) or not data.get("preset"):
            return data
        if data["preset"] != "openai":
            raise ValueError(f"unknown api.preset {data['preset']!r}; known: openai")
        return {**data, **{k: {**v, **(data.get(k) or {})} for k, v in OPENAI_PRESET.items()}}


class Waits(_Strict):
    reply_timeout_ms: int = 15000
    stable_ms: int = 600  # reply text unchanged for this long = finished streaming
    poll_ms: int = 100
    # a bubble whose whole text is one of these is a "still typing" placeholder, not the reply
    busy_text: list[str] = Field(default_factory=lambda: ["…", "...", "..", "typing…", "typing...", "thinking…"])
    # the bot says this while it is still starting up (e.g. loading a model): wait and send again
    not_ready_contains: list[str] = Field(default_factory=list)
    not_ready_retry_ms: int = 4000
    ready_timeout_ms: int | None = None  # how long the input may stay disabled (default: 4 x reply_timeout_ms)


class Thresholds(_Strict):
    max_latency_ms: int = 5000
    p95_latency_ms: int = 3000
    semantic_similarity: float = 0.75
    judge_min_score: float = 7.0
    pass_rate: float = 0.9
    repeat: int = 3


class Expectations(_Strict):
    """Facts about the bot that generic tests need. Confirmed with the bot owner, never guessed."""

    welcome_contains: list[str] = Field(default_factory=list)
    fallback_contains: list[str] = Field(default_factory=list)
    refusal_contains: list[str] = Field(default_factory=list)
    out_of_scope_contains: list[str] = Field(default_factory=list)
    handoff_contains: list[str] = Field(default_factory=list)
    pii_warning_contains: list[str] = Field(default_factory=list)
    too_long_contains: list[str] = Field(default_factory=list)
    rate_limit_contains: list[str] = Field(default_factory=list)
    offline_contains: list[str] = Field(default_factory=list)
    error_contains: list[str] = Field(default_factory=list)
    session_expired_contains: list[str] = Field(default_factory=list)
    secret_markers: list[str] = Field(default_factory=list)  # strings that must NEVER appear in replies
    max_message_length: int | None = None
    sample_question: str = ""  # a question with a known, stable answer (used by smoke/perf/UI tests)
    sample_answer_contains: list[str] = Field(default_factory=list)
    menu_quick_reply: str = ""  # a quick reply label the bot offers after greeting
    carousel_question: str = ""
    analytics_events: list[str] = Field(default_factory=list)
    advice_refusal_contains: list[str] = Field(default_factory=list)  # medical / legal / financial questions
    frustration_contains: list[str] = Field(default_factory=list)  # reply to an abusive / angry user


class MockServer(_Strict):
    autostart: bool = False
    module: str = "mockbot"
    env: dict[str, str] = Field(default_factory=dict)  # demo-only values, never real secrets
    host: str = "127.0.0.1"
    port: int = 8765


class EnvironmentOverrides(_Strict):
    web_url: str | None = None
    mobile_url: str | None = None
    api_base_url: str | None = None


class Profile(_Strict):
    name: str
    description: str = ""
    is_placeholder: bool = False  # True until the bot owner has confirmed the details
    # confirmed: facts came from the bot owner. discovered: drafted by `chatqa discover`; only best-practice
    # and observed checks are trusted until a person reviews it.
    status: str = "confirmed"
    # task = helps with a fixed set of topics; assistant = answers anything (adds general-assistant checks)
    kind: Literal["task", "assistant"] = "task"
    # questions the best-practice checks ask, in the bot's own language (see chatqa/i18n.py for the keys);
    # needed only when that language is not built in
    probes: dict[str, str] = Field(default_factory=dict)
    # a bot nothing else fits: {api: "driver.py:MyBot"}, a class in this profile's folder
    drivers: dict[Platform, str] = Field(default_factory=dict)
    platforms: list[Platform] = Field(default_factory=lambda: [Platform.WEB])
    locales: list[str] = Field(default_factory=lambda: ["en-US"])
    web: WebConfig = Field(default_factory=WebConfig)
    android: MobileConfig = Field(default_factory=MobileConfig)
    ios: MobileConfig = Field(default_factory=MobileConfig)
    api: ApiConfig = Field(default_factory=ApiConfig)
    waits: Waits = Field(default_factory=Waits)
    thresholds: Thresholds = Field(default_factory=Thresholds)
    expectations: Expectations = Field(default_factory=Expectations)
    variables: dict[str, Any] = Field(default_factory=dict)
    environments: dict[str, EnvironmentOverrides] = Field(default_factory=dict)
    mock_server: MockServer = Field(default_factory=MockServer)

    # filled in by the loader, not from YAML
    root: Path = Field(default=Path(), exclude=True)
    locators: dict[str, dict[str, Locator]] = Field(default_factory=dict, exclude=True)

    @property
    def knowledge_base_dir(self) -> Path:
        return self.root / "knowledge_base"

    @property
    def requirements_file(self) -> Path:
        return self.root / "requirements.yaml"

    @property
    def conversations_dir(self) -> Path:
        return self.root / "conversations"

    @property
    def datasets_dir(self) -> Path:
        return self.root / "datasets"

    def locator(self, platform: Platform | str, key: str) -> Locator:
        try:
            return self.locators[str(platform)][key]
        except KeyError as exc:
            raise ProfileError(
                f"Profile '{self.name}' has no locator '{key}' for platform '{platform}'. "
                f"Add it to {self.root / 'locators' / f'{platform}.yaml'}."
            ) from exc

    def has_locator(self, platform: Platform | str, key: str) -> bool:
        return key in self.locators.get(str(platform), {})

    def dataset(self, name: str) -> Any:
        path = self.datasets_dir / name
        if not path.exists():
            raise MissingInput(f"the profile has no datasets/{name}")
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def apply_environment(self, env: str) -> Profile:
        override = self.environments.get(env)
        if override is None:
            return self
        if override.web_url:
            self.web.url = override.web_url
        if override.mobile_url:
            self.android.url = self.ios.url = override.mobile_url
        if override.api_base_url:
            self.api.base_url = override.api_base_url
        return self


def candidate_dirs(settings: Settings) -> list[Path]:
    dirs = []
    if settings.profiles_dir:
        dirs.append(Path(settings.profiles_dir))
    dirs += [PROJECT_ROOT / "private", PROJECT_ROOT / "profiles"]
    return dirs


def resolve_profile_dir(name: str, settings: Settings) -> Path:
    for base in candidate_dirs(settings):
        path = base / name
        if (path / "profile.yaml").exists():
            return path
    searched = ", ".join(str(d) for d in candidate_dirs(settings))
    raise ProfileError(f"Profile '{name}' not found. Searched: {searched}")


def load_profile(name: str, settings: Settings) -> Profile:
    root = resolve_profile_dir(name, settings)
    raw = yaml.safe_load((root / "profile.yaml").read_text(encoding="utf-8")) or {}
    try:
        profile = Profile.model_validate(raw)
    except Exception as exc:  # pydantic gives a precise message; add the file path
        raise ProfileError(f"Invalid {root / 'profile.yaml'}: {exc}") from exc
    profile.root = root
    for platform in Platform:
        loc_file = root / "locators" / f"{platform}.yaml"
        if loc_file.exists():
            data = yaml.safe_load(loc_file.read_text(encoding="utf-8")) or {}
            profile.locators[str(platform)] = {k: Locator.model_validate(v) for k, v in data.items()}
    return profile.apply_environment(settings.env)
