"""Run history: one line per run in ``reports/history/history.jsonl``, used for trends and flaky tests.

A test is **flaky** when, on the same platform, it both passed and failed within the last N runs. Flaky
tests are reported apart from real failures, so a random timing problem is not filed as a bot bug.
"""

from __future__ import annotations

import itertools
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FILE = Path("history") / "history.jsonl"


def append(results: list[dict[str, Any]], meta: dict[str, Any], out_dir: Path) -> None:
    path = out_dir / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    executed = [r for r in results if r["outcome"] in ("passed", "failed")]
    entry = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "platform": meta.get("platform"),
             "profile": meta.get("profile"),
             "passed": sum(r["outcome"] == "passed" for r in executed),
             "failed": sum(r["outcome"] == "failed" for r in executed),
             "tests": {r["nodeid"]: r["outcome"] for r in executed}}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def load(out_dir: Path, platform: str | None = None, last: int = 10,
         profile: str | None = None) -> list[dict[str, Any]]:
    path = out_dir / FILE
    if not path.exists():
        return []
    runs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in runs if platform in (None, r.get("platform")) and profile in (None, r.get("profile"))][-last:]


def flaky(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[str, list[str]] = defaultdict(list)
    for run in runs:
        for nodeid, outcome in run["tests"].items():
            seen[nodeid].append(outcome)
    out = [{"test": t, "runs": len(o), "failed": o.count("failed"), "flip_rate": round(_flips(o) / (len(o) - 1), 2)}
           for t, o in seen.items() if "passed" in o and "failed" in o]
    return sorted(out, key=lambda f: -f["flip_rate"])


def _flips(outcomes: list[str]) -> int:
    return sum(a != b for a, b in itertools.pairwise(outcomes))


def trend(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"run_at": r["run_at"], "passed": r["passed"], "failed": r["failed"],
             "pass_rate": round(r["passed"] / (r["passed"] + r["failed"]), 4) if r["passed"] + r["failed"] else None}
            for r in runs]
