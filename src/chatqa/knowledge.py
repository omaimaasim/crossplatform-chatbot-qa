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
_NUM = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)"
FACT_PATTERN = re.compile(rf"\$\s?{_NUM}|{_NUM}\s?%|\b{_NUM}\b")

# numbers written as words, only when they measure something ("sixty days", not "one of our agents")
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_WORDS = {**{w: i for i, w in enumerate(_ONES)}, **_TENS, "hundred": 100}
_NUMBER_WORD = rf"\b(?:(?:{'|'.join(_TENS)})[- ](?:{'|'.join(_ONES[1:10])})|{'|'.join(_WORDS)})\b"
_UNIT = r"(?:(?:business|working|calendar) )?(?:minute|hour|day|week|month|year|percent|dollar)s?"
_WORDED = re.compile(rf"\b(?:{_NUMBER_WORD}|\d+)(?:(?: to | or | and |-){_NUMBER_WORD})?(?= {_UNIT}\b)", re.I)

SAME_TOPIC = 0.4  # share of the best passage's score that a passage needs to count as the same topic
_NEGATION = re.compile(r"\b(?:not|no|never|cannot|without|neither|nor)\b|n['\u2019]t\b", re.I)


def tokens(text: str) -> list[str]:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return [w.rstrip("s") for w in re.findall(r"[\w$]+", text.lower()) if w not in _STOP and len(w) > 1]


def _value(word: str) -> str:
    return str(sum(_WORDS[p] for p in re.split(r"[- ]", word.lower())))


def _digits(text: str) -> str:
    """ "sixty days" -> "60 days", "15 dollars" -> "$15", "ten percent" -> "10%"."""
    text = _WORDED.sub(lambda m: re.sub(_NUMBER_WORD, lambda w: _value(w.group()), m.group(), flags=re.I), text)
    text = re.sub(rf"({_NUM}) dollars?\b", r"$\1", text, flags=re.I)
    return re.sub(rf"({_NUM}) percent\b", r"\1%", text, flags=re.I)


def _normalise(fact: str) -> str:
    fact = re.sub(r"\s", "", fact)
    fact = re.sub(r",(?=\d{3}(?:\D|$))", "", fact).replace(",", ".")
    return re.sub(r"\.0+(?=%|$)", "", fact)


def facts(text: str) -> set[str]:
    """Numeric facts in a text, normalised ("$ 15.00" -> "$15", "1,299" -> "1299", "sixty days" -> "60")."""
    return {_normalise(f) for f in FACT_PATTERN.findall(_digits(text))}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?\u06d4\u061f\u0964])\s+|\n+", text) if s.strip()]


def contradiction(reply: str, reference: str) -> str | None:
    """A reply sentence that says the opposite of its closest reference sentence ("can" vs "can not").

    Word overlap and embeddings both score such a pair as nearly identical, so it is checked on its own.
    """
    def words(s: str) -> set[str]:
        return set(tokens(_NEGATION.sub(" ", s))) - {"can", "ca", "wo", "do"}

    refs = [(s, words(s)) for s in sentences(reference)]
    for said in sentences(reply):
        mine = words(said)
        scored = [(len(mine & w) / len(mine | w), s) for s, w in refs if mine and w]
        score, closest = max(scored, default=(0.0, ""))
        if score >= 0.6 and bool(_NEGATION.search(said)) != bool(_NEGATION.search(closest)):
            return f"{said!r} contradicts {closest!r}"
    return None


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

    def unsupported(self, reply: str, question: str, allowed: set[str], k: int = 3) -> list[str]:
        """Values in the reply that the knowledge base does not state *about that topic*.

        A value that exists only in an unrelated passage is wrong too: "refunds take 3 days" must not pass
        because shipping takes 3 days.
        """
        bad: set[str] = set()
        for sentence in sentences(reply):
            claimed = facts(sentence) - allowed
            if not claimed:
                continue
            topic = FACT_PATTERN.sub(" ", _digits(sentence))
            ranked = self.rank(topic) or self.rank(question)
            # only passages about the same thing: "earbuds cost $129" must not pass because a watch does
            passages = [p for score, p in ranked[:k] if score >= ranked[0][0] * SAME_TOPIC]
            known = set().union(*(facts(p.text) for p in passages)) if passages else self.all_facts
            bad |= claimed - known
        return sorted(bad)

    def search(self, query: str, k: int = 3) -> list[Passage]:
        return [p for _, p in self.rank(query)[:k]]

    def rank(self, query: str) -> list[tuple[float, Passage]]:
        """Passages that share words with the query, best first (BM25)."""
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
        return sorted(scored, key=lambda x: -x[0])


@lru_cache(maxsize=16)
def _load(folder: str) -> KnowledgeBase:
    return KnowledgeBase.from_dir(Path(folder))


def knowledge_base(folder: Path) -> KnowledgeBase:
    return _load(str(folder)) if folder.is_dir() else KnowledgeBase([])
