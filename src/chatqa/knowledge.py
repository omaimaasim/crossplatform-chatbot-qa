"""The profile's own copy of the bot's knowledge base, used to catch hallucinations.

Put the bot's source of truth (policies, FAQs, product facts) as ``.md`` / ``.txt`` files in
``<profile>/knowledge_base/``. Each paragraph becomes a passage. Retrieval is a small, dependency-free
BM25, so it works offline and gives the same result every time.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_STOP = frozenset(
    "a an the is are was were be been to of and or in on at for with your you i we it this that can will "
    "from by as our us me my do does how what when where which who why if not no yes".split()
)

# numbers, prices, percentages and durations: the facts hallucinations usually get wrong
FACT_PATTERN = re.compile(r"\$\s?\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s?%|\b\d+(?:[.,]\d+)?\b")


def tokens(text: str) -> list[str]:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return [w.rstrip("s") for w in re.findall(r"[a-z0-9$]+", text.lower()) if w not in _STOP and len(w) > 1]


def facts(text: str) -> set[str]:
    """Numeric facts in a text, normalised ("$ 15" -> "$15", "15,00" -> "15.00")."""
    return {re.sub(r"\s", "", f).replace(",", ".") for f in FACT_PATTERN.findall(text)}


@dataclass(frozen=True)
class Passage:
    source: str  # file name + paragraph number
    text: str


class KnowledgeBase:
    def __init__(self, passages: list[Passage]) -> None:
        self.passages = passages
        self._docs = [tokens(p.text) for p in passages]
        self._df = Counter(t for d in self._docs for t in set(d))
        self._avg = sum(len(d) for d in self._docs) / max(len(self._docs), 1)
        self.all_facts = set().union(*(facts(p.text) for p in passages)) if passages else set()

    @classmethod
    def from_dir(cls, folder: Path) -> KnowledgeBase:
        passages = []
        for f in sorted(folder.rglob("*")):
            if f.suffix.lower() not in (".md", ".txt") or not f.is_file():
                continue
            paras = [p.strip() for p in re.split(r"\n\s*\n", f.read_text(encoding="utf-8")) if p.strip()]
            passages += [Passage(f"{f.relative_to(folder)}#{i}", p) for i, p in enumerate(paras, 1)
                         if not p.startswith("#") or "\n" in p]
        return cls(passages)

    def __bool__(self) -> bool:
        return bool(self.passages)

    def search(self, query: str, k: int = 3) -> list[Passage]:
        q = tokens(query)
        n = len(self._docs)
        scored = []
        for passage, doc in zip(self.passages, self._docs, strict=True):
            tf = Counter(doc)
            score = 0.0
            for t in q:
                if t not in tf:
                    continue
                idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
                score += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(doc) / max(self._avg, 1)))
            if score > 0:
                scored.append((score, passage))
        return [p for _, p in sorted(scored, key=lambda x: -x[0])[:k]]


@lru_cache(maxsize=16)
def _load(folder: str) -> KnowledgeBase:
    return KnowledgeBase.from_dir(Path(folder))


def knowledge_base(folder: Path) -> KnowledgeBase:
    return _load(str(folder)) if folder.is_dir() else KnowledgeBase([])
