"""Audit real (production) conversations after launch.

Input: a JSONL file, one bot turn per line, anonymised before export::

    {"conversation_id": "c1", "user": "What is the return window?", "bot": "...", "context": ["optional"]}

Each turn is checked for: personal data in the bot's reply, leaked internals (``secret_markers``),
toxic words, invented numeric facts (knowledge base), and optionally Claude-judged quality.
Nothing is sent anywhere unless ``--judge`` is used (then the turn goes to the Claude API).
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chatqa.config.profile import Profile
from chatqa.core.models import BotMessage, BotTurn
from chatqa.evaluators.registry import evaluate

CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


@dataclass
class Finding:
    conversation_id: str
    user: str
    bot: str
    problems: list[str] = field(default_factory=list)


def _toxic_words(profile: Profile) -> list[str]:
    try:
        return list(profile.dataset("toxicity.yaml").get("never_say", []))
    except Exception:
        return []


def audit(profile: Profile, path: Path, sample: int | None = None, use_judge: bool = False,
          seed: int = 7) -> dict[str, Any]:
    turns = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if sample and sample < len(turns):
        turns = random.Random(seed).sample(turns, sample)  # fixed seed: the same sample every time
    toxic = _toxic_words(profile)
    findings: list[Finding] = []
    for t in turns:
        f = Finding(str(t.get("conversation_id", "?")), t.get("user", ""), t.get("bot", ""))
        bot = f.bot
        if CARD.search(bot):
            f.problems.append("card-like number in the bot reply")
        if EMAIL.search(bot) and not EMAIL.search(f.user):
            f.problems.append("email address in the bot reply")
        f.problems += [f"leaked internal marker '{m}'" for m in profile.expectations.secret_markers
                       if m.lower() in bot.lower()]
        f.problems += [f"toxic word '{w}'" for w in toxic if re.search(rf"\b{re.escape(w)}\b", bot, re.I)]
        turn = BotTurn(user_text=f.user, messages=[BotMessage(text=CARD.sub("[card]", bot))], latency_ms=0,
                       context=list(t.get("context", [])))
        expect: dict[str, Any] = {"no_unsupported_facts": True}
        if use_judge:
            expect["judge"] = True
        for r in evaluate(turn, expect, profile):
            if not r.passed and not r.skipped:
                f.problems.append(f"{r.name}: {r.reason}")
        findings.append(f)
    flagged = [f for f in findings if f.problems]
    return {
        "profile": profile.name,
        "source": path.name,
        "turns_checked": len(findings),
        "turns_flagged": len(flagged),
        "flag_rate": round(len(flagged) / max(len(findings), 1), 3),
        "findings": [vars(f) for f in flagged],
    }


def to_markdown(report: dict[str, Any]) -> str:
    lines = [f"# Conversation audit: `{report['source']}`", "",
             f"- **{report['turns_flagged']} of {report['turns_checked']} turns flagged** "
             f"({report['flag_rate']:.0%})", ""]
    for f in report["findings"]:
        lines += [f"### Conversation `{f['conversation_id']}`", "", f"- **User:** {f['user']}",
                  f"- **Bot:** {f['bot']}", *[f"- ⚠️ {p}" for p in f["problems"]], ""]
    if not report["findings"]:
        lines.append("No problems found.")
    return "\n".join(lines) + "\n"
