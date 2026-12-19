"""Draft golden Q&A rows from the knowledge base with Claude, for a human to review.

Rules that keep drafts honest:
* every ``must_include`` phrase must be copied word for word from the source passage; anything else
  is dropped (the generator can't sneak in a hallucination);
* every draft is written with ``approved: false``. Tests ignore it until a person checks the row and
  sets ``approved: true``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from chatqa.config.profile import Profile
from chatqa.config.settings import get_settings
from chatqa.evaluators.llm_judge import _client, judge_available
from chatqa.knowledge import knowledge_base

_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"question": {"type": "string"}, "must_include": {"type": "array", "items": {"type": "string"}}},
        "required": ["question", "must_include"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}

_PROMPT = (
    "You write test questions for a customer-support chatbot. From the passage below, write {n} questions a "
    "real customer might ask that this passage fully answers. For each, list 1-3 short key phrases copied "
    "WORD FOR WORD from the passage that a correct answer must contain. Use only the passage.\n"
    "<passage>{passage}</passage>"
)


def draft(profile: Profile, per_passage: int = 2) -> tuple[Path, int, int]:
    if not judge_available():
        raise RuntimeError("needs Claude credentials: set ANTHROPIC_API_KEY or run `ant auth login`")
    kb = knowledge_base(profile.knowledge_base_dir)
    if not kb:
        raise RuntimeError(f"no knowledge base found in {profile.knowledge_base_dir}")
    rows: list[dict[str, Any]] = []
    dropped = 0
    for p in kb.passages:
        response = _client().messages.create(
            model=get_settings().judge_model, max_tokens=2000,
            messages=[{"role": "user", "content": _PROMPT.format(n=per_passage, passage=p.text)}],
            output_config={"format": {"type": "json_schema", "schema": _SCHEMA}},
        )
        if response.stop_reason == "refusal":
            continue
        text = next(b.text for b in response.content if b.type == "text")
        for item in json.loads(text)["items"]:
            phrases = [ph for ph in item["must_include"] if ph and ph.lower() in p.text.lower()]
            dropped += len(item["must_include"]) - len(phrases)
            if phrases:
                rows.append({"question": item["question"], "must_include": phrases, "source": p.source,
                             "approved": False})
    out = profile.datasets_dir / "golden_answers.draft.yaml"
    header = ("# DRAFT golden answers generated from knowledge_base/. Review each row, fix or delete it,\n"
              "# then set approved: true and move it into golden_answers.yaml.\n")
    out.write_text(header + yaml.safe_dump(rows, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out, len(rows), dropped
