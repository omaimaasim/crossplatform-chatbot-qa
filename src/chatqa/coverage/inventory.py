"""pytest plugin that lists every collected test with its metadata, without running anything.

Used by ``chatqa coverage`` and ``chatqa catalog``:
``pytest tests --collect-only -q -p chatqa.coverage.inventory`` writes ``reports/inventory.json``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from chatqa.reporting.dashboard import CATEGORIES
from chatqa.testing import evidence_of

ALL_PLATFORMS = ["web", "android", "ios", "api"]


def _steps(item: pytest.Item) -> tuple[str, str, str]:
    """(steps, expected, source) for YAML tests; docstring for Python tests."""
    callspec = getattr(item, "callspec", None)
    lt = callspec.params.get("conversation") if callspec else None
    if lt is not None:
        steps, expected = [], []
        for i, st in enumerate(lt.steps, 1):
            what = (f"User: {st.user}" if st.user is not None else f"Click quick reply '{st.quick_reply}'"
                    if st.quick_reply is not None else f"Open card {st.carousel_item}" if st.carousel_item is not None
                    else f"Upload {st.upload}" if st.upload else f"Say {st.voice}" if st.voice
                    else f"Action: {st.action}")
            steps.append(f"{i}. {what[:200]}")
            if st.expect:
                expected.append(f"{i}. " + "; ".join(f"{k}={v}" for k, v in st.expect.items())[:300])
        return "\n".join(steps), "\n".join(expected), str(Path(lt.source).name)
    doc = (getattr(item, "function", None).__doc__ or "").strip() if hasattr(item, "function") else ""
    return doc.split("\n\n")[0].replace("\n", " "), "see test code", Path(str(item.fspath)).name


def _record(item: pytest.Item) -> dict[str, Any]:
    callspec = getattr(item, "callspec", None)
    lt = callspec.params.get("conversation") if callspec else None
    platforms = item.get_closest_marker("platforms")
    steps, expected, source = _steps(item)
    return {
        "nodeid": item.nodeid,
        "id": lt.test_id if lt is not None else item.name,
        "title": lt.test.title if lt is not None else item.name.replace("test_", "").replace("_", " ").capitalize(),
        "kind": "yaml" if lt is not None else "python",
        "categories": sorted({m.name for m in item.iter_markers() if m.name in CATEGORIES}),
        "suites": sorted({m.name for m in item.iter_markers() if m.name in ("smoke", "regression", "sanity")}),
        "platforms": list(platforms.args) if platforms else ALL_PLATFORMS,
        "requirements": sorted({str(a) for m in item.iter_markers("requirement") for a in m.args}),
        "owasp": sorted({str(a) for m in item.iter_markers("owasp") for a in m.args}),
        "evidence": evidence_of(item),
        "description": (lt.test.description if lt is not None else ""),
        "steps": steps,
        "expected": expected,
        "source": source,
    }


def pytest_collection_finish(session: pytest.Session) -> None:
    out = Path(os.getenv("CHATQA_INVENTORY", "reports/inventory.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([_record(i) for i in session.items], indent=2), encoding="utf-8")
