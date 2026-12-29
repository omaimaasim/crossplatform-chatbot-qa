"""Schema of the YAML conversation tests. ``extra="forbid"`` turns typos into clear errors."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from chatqa.evaluators.actions import check_state
from chatqa.evaluators.llm_judge import check_config
from chatqa.evaluators.registry import EVALUATORS, OPTION_KEYS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(_Strict):
    user: str | None = None  # type and send a message
    quick_reply: str | None = None  # click a quick-reply button
    carousel_item: int | None = None  # click carousel card N (0-based)
    upload: str | None = None  # file path (relative to the profile folder)
    voice: str | None = None  # a recording to say to the bot (relative to the profile folder)
    action: str | None = None  # restart
    use: str | None = None  # reuse a sub-flow from conversations/_subflows/<name>.yaml
    expect: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_action(self) -> Step:
        chosen = [k for k in ("user", "quick_reply", "carousel_item", "upload", "voice", "action", "use")
                  if getattr(self, k) is not None]
        if len(chosen) != 1:
            raise ValueError(f"each step needs exactly one of user/quick_reply/carousel_item/upload/voice/action/use, "
                             f"got {chosen or 'none'}")
        unknown = set(self.expect) - set(EVALUATORS) - OPTION_KEYS
        if unknown:
            raise ValueError(f"unknown expect keys {sorted(unknown)}; allowed: {sorted(set(EVALUATORS) | OPTION_KEYS)}")
        check_config(self.expect.get("judge"))
        check_state(self.expect.get("state"))
        return self


class Expansion(_Strict):
    """Run one test many times with different data (a paraphrase list or data rows)."""

    dataset: str  # file under the profile's datasets/ folder
    key: str | None = None  # top-level key inside that file


class ConversationTest(_Strict):
    id: str
    title: str
    tags: list[str] = Field(default_factory=list)
    platforms: list[str] = Field(default_factory=lambda: ["web", "android", "ios", "api"])
    description: str = ""  # optional: why this test exists (shown in the test catalog)
    requirements: list[str] = Field(default_factory=list)  # requirement ids from requirements.yaml it covers
    owasp: list[str] = Field(default_factory=list)  # OWASP Top 10 for LLM apps risks it covers, e.g. LLM01
    testrail_id: str | None = None
    repeat: int = 1  # run N times (non-deterministic bots)...
    pass_rate: float = 1.0  # ...and pass if at least this share of runs passes
    paraphrases: Expansion | None = None  # exposes ${paraphrase}
    data: Expansion | None = None  # exposes each row's columns as ${column}
    steps: list[Step]


class ConversationFile(_Strict):
    variables: dict[str, Any] = Field(default_factory=dict)
    tests: list[ConversationTest]
