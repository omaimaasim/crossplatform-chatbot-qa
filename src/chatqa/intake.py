"""What the framework needs to know about a bot, and what each input unlocks.

``chatqa doctor --profile <name>`` shows this list for one profile: which inputs are there, which are
missing, and which tests run anyway on best practice alone. The framework asks for inputs first and
never invents them; with only a URL it still runs the best-practice suite.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from chatqa.config.profile import Profile
from chatqa.config.settings import Platform


@dataclass(frozen=True)
class Input:
    key: str
    ask: str  # the question to ask the bot owner
    level: str  # required | recommended | optional
    unlocks: str
    present: Callable[[Profile], bool]


def _no_screen(p: Profile) -> bool:
    """An assistant, Slack / WhatsApp / Teams or custom bot that is tested without a website or app."""
    return p.platforms == [Platform.API] and bool(p.api.base_url or p.drivers)


def _any_locators(p: Profile) -> bool:
    return _no_screen(p) or any(p.locators.get(pl) for pl in ("web", "android", "ios"))


def _expect(*names: str) -> Callable[[Profile], bool]:
    return lambda p: all(bool(getattr(p.expectations, n)) for n in names)


def _dataset(name: str) -> Callable[[Profile], bool]:
    return lambda p: (p.datasets_dir / name).exists()


INPUTS: list[Input] = [
    Input("url", "Where does the bot live? (website URL, or the APK / IPA for an app)", "required",
          "every UI test", lambda p: bool(_no_screen(p) or p.web.url or p.android.url or p.ios.url
                                          or p.android.capabilities.get("appium:app")
                                          or p.ios.capabilities.get("appium:app"))),
    Input("locators", "How do we find the chat input, send button and messages? (or run `chatqa discover`)",
          "required", "every UI test", _any_locators),
    Input("api", "Is there a chat API? Base URL, endpoints, auth", "recommended",
          "API, load, privacy, analytics and intent-accuracy tests", lambda p: bool(p.api.base_url)),
    Input("requirements", "What must the bot do? (scope, user stories, acceptance criteria)", "recommended",
          "requirements coverage report", lambda p: p.requirements_file.exists()),
    Input("knowledge_base", "What is the bot's source of truth? (policies, FAQs, product facts)", "recommended",
          "hallucination checks (kb_grounded, no_unsupported_facts)",
          lambda p: p.knowledge_base_dir.is_dir() and any(p.knowledge_base_dir.glob("*.md"))),
    Input("fixed_phrases", "What exactly does it say to greet, when it doesn't understand, and when it refuses?",
          "recommended", "fallback, refusal and welcome checks",
          _expect("welcome_contains", "fallback_contains", "refusal_contains")),
    Input("sample_question", "One question with a stable, known answer", "recommended",
          "smoke, latency, UI and cross-browser checks", _expect("sample_question", "sample_answer_contains")),
    Input("intents", "Which intents exist, with example phrases?", "optional", "NLU accuracy and paraphrase tests",
          _dataset("intent_labels.yaml")),
    Input("golden_answers", "Known questions with confirmed answers", "optional", "golden-answer correctness",
          _dataset("golden_answers.yaml")),
    Input("secret_markers", "Words that must never appear in a reply (internal names, prompt text)", "optional",
          "bot-specific leak checks (generic leak checks run anyway)", _expect("secret_markers")),
    Input("actions", "Does it DO things (book, cancel, pay)? Does its API show the tool calls, or can we read the "
          "result afterwards? Use a test environment only", "optional", "action_called and state checks",
          lambda p: bool(p.api.mapping.actions)),
    Input("languages", "Which languages must it answer in?", "optional", "reply-language check, for each language",
          lambda p: len(p.locales) > 1 or not p.locales[0].startswith("en")),
    Input("handoff", "Can users reach a human? What does the bot say then?", "optional", "handoff tests",
          _expect("handoff_contains")),
]

ALWAYS = ("prompt-injection leaks, HTML/script handling, emoji / gibberish / SQL / very long input, abusive users, "
          "medicine dosage advice, card-number echo, consistent answers, latency, accessibility (axe), and "
          "comparison with the observed baseline from `chatqa discover`")


def check(profile: Profile) -> list[tuple[Input, bool]]:
    return [(i, i.present(profile)) for i in INPUTS]
