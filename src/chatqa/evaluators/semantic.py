"""Meaning-based comparison, for bots that word the same answer differently each time.

Backends (``CHATQA_EMBEDDINGS_BACKEND``):
  fastembed - local ONNX embedding model (BAAI/bge-small-en-v1.5), no API key; downloads ~130 MB once
  lexical   - dependency-free token cosine; catches wording overlap, not true paraphrase
  auto      - fastembed if installed AND its model is already cached locally, else lexical
             (so a test run never triggers a surprise download)
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from chatqa.config.settings import get_settings
from chatqa.core.logging import get_logger
from chatqa.evaluators.base import EvalContext, EvalResult, Evaluator
from chatqa.knowledge import contradiction

log = get_logger("semantic")
FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"
_STOP = frozenset(
    "a an the is are was were be to of and or in on at for with your you i we it this that".split()
)


class SimilarityBackend(Protocol):
    name: str

    def similarity(self, a: str, b: str) -> float: ...


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[\w$]+", text.lower())
    return [w.rstrip("s") if len(w) > 3 else w for w in words if w not in _STOP]


class LexicalBackend:
    name = "lexical"

    def similarity(self, a: str, b: str) -> float:
        ca, cb = Counter(_tokens(a)), Counter(_tokens(b))
        if not ca or not cb:
            return 0.0
        dot = sum(ca[t] * cb[t] for t in ca)
        return dot / (math.sqrt(sum(v * v for v in ca.values())) * math.sqrt(sum(v * v for v in cb.values())))


class FastEmbedBackend:
    name = "fastembed"

    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=FASTEMBED_MODEL)

    @lru_cache(maxsize=2048)  # noqa: B019 - backend is a process-wide singleton
    def _embed(self, text: str) -> tuple[float, ...]:
        return tuple(float(x) for x in next(iter(self._model.embed([text]))))

    def similarity(self, a: str, b: str) -> float:
        va, vb = self._embed(a), self._embed(b)
        dot = sum(x * y for x, y in zip(va, vb, strict=True))
        return dot / (math.sqrt(sum(x * x for x in va)) * math.sqrt(sum(y * y for y in vb)))


def _fastembed_cached() -> bool:
    cache = Path(os.getenv("FASTEMBED_CACHE_PATH", Path(os.getenv("TMPDIR", "/tmp")) / "fastembed_cache"))
    return cache.exists() and any("bge-small-en-v1.5" in p.name for p in cache.iterdir())


@lru_cache(maxsize=1)
def get_backend() -> SimilarityBackend:
    choice = get_settings().embeddings_backend
    if choice in ("fastembed", "auto"):
        try:
            import fastembed  # noqa: F401
        except ImportError:
            if choice == "fastembed":
                raise
            return LexicalBackend()
        if choice == "fastembed" or _fastembed_cached():
            return FastEmbedBackend()
        log.info("fastembed model not cached; using lexical similarity (set CHATQA_EMBEDDINGS_BACKEND=fastembed)")
    return LexicalBackend()


class SemanticMatch(Evaluator):
    name = "semantic_match"

    def evaluate(self, ctx: EvalContext, expected: Any) -> EvalResult:
        backend = get_backend()
        threshold = float(ctx.options.get("similarity_threshold", ctx.profile.thresholds.semantic_similarity))
        candidates = self.as_list(expected)  # any of several reference answers may match
        best, closest = max((backend.similarity(ctx.turn.text, c), c) for c in candidates)
        opposite = contradiction(ctx.turn.text, closest)
        if opposite:
            return EvalResult(self.name, False, opposite, score=best, details={"backend": backend.name})
        return EvalResult(self.name, best >= threshold, f"similarity {best:.2f} vs threshold {threshold} "
                                                       f"({backend.name})", score=best,
                          details={"backend": backend.name})
