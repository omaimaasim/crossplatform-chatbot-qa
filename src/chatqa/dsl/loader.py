"""Loads YAML conversation files: variables, sub-flows, paraphrase and data expansion."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from chatqa.config.profile import Profile
from chatqa.core.exceptions import DSLError
from chatqa.dsl.models import ConversationFile, ConversationTest, Expansion, Step

_VAR = re.compile(r"\$\{([a-zA-Z_][\w.]*)\}")


@dataclass
class LoadedTest:
    """A fully expanded, ready-to-run test (one per paraphrase / data row)."""

    test: ConversationTest
    steps: list[Step]
    source: Path
    variant: str = ""
    variables: dict[str, Any] = field(default_factory=dict)

    @property
    def test_id(self) -> str:
        return f"{self.test.id}[{self.variant}]" if self.variant else self.test.id


def substitute(value: Any, variables: dict[str, Any]) -> Any:
    """Replace ${name} placeholders recursively; unknown names are an error, never silently empty."""
    if isinstance(value, str):
        def repl(m: re.Match[str]) -> str:
            name = m.group(1)
            if name not in variables:
                raise DSLError(f"Unknown variable ${{{name}}}. Known: {sorted(variables)}")
            return str(variables[name])
        return _VAR.sub(repl, value)
    if isinstance(value, list):
        return [substitute(v, variables) for v in value]
    if isinstance(value, dict):
        return {k: substitute(v, variables) for k, v in value.items()}
    return value


def _read_data(path: Path) -> Any:
    if not path.exists():
        raise DSLError(f"Data file not found: {path}")
    if path.suffix == ".csv":
        with path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if path.suffix in (".xlsx", ".xls"):
        raise DSLError("Excel data files: save the sheet as CSV (keeps the framework dependency-light)")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _expansion_rows(exp: Expansion, profile: Profile) -> Any:
    data = _read_data(profile.datasets_dir / exp.dataset)
    if exp.key:
        if not isinstance(data, dict) or exp.key not in data:
            raise DSLError(f"Key '{exp.key}' not found in {exp.dataset}")
        data = data[exp.key]
    if not isinstance(data, list) or not data:
        raise DSLError(f"{exp.dataset}{'#' + exp.key if exp.key else ''} must be a non-empty list")
    return data


def _expand_subflows(steps: list[Step], profile: Profile, depth: int = 0) -> list[Step]:
    if depth > 5:
        raise DSLError("Sub-flows nested too deep (possible cycle)")
    out: list[Step] = []
    for step in steps:
        if step.use:
            path = profile.conversations_dir / "_subflows" / f"{step.use}.yaml"
            if not path.exists():
                raise DSLError(f"Sub-flow '{step.use}' not found at {path}")
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
            out += _expand_subflows([Step.model_validate(s) for s in raw], profile, depth + 1)
        else:
            out.append(step)
    return out


def _materialise(steps: list[Step], variables: dict[str, Any]) -> list[Step]:
    return [Step.model_validate(substitute(s.model_dump(exclude_none=True), variables)) for s in steps]


def load_file(path: Path, profile: Profile) -> list[LoadedTest]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        cfile = ConversationFile.model_validate(raw if isinstance(raw, dict) else {"tests": raw})
    except Exception as exc:
        raise DSLError(f"{path}: {exc}") from exc
    base_vars = {**profile.variables, **cfile.variables}
    loaded: list[LoadedTest] = []
    for test in cfile.tests:
        steps = _expand_subflows(test.steps, profile)
        variants: list[tuple[str, dict[str, Any]]] = [("", {})]
        if test.paraphrases:
            rows = _expansion_rows(test.paraphrases, profile)
            variants = [(f"p{i + 1}", {"paraphrase": str(r)}) for i, r in enumerate(rows)]
        if test.data:
            rows = _expansion_rows(test.data, profile)
            variants = [(f"{v}-row{i + 1}".strip("-"), {**vv, **dict(r)})
                        for v, vv in variants for i, r in enumerate(rows)]
        for variant, extra in variants:
            variables = {**base_vars, **extra}
            try:
                loaded.append(LoadedTest(test, _materialise(steps, variables), path, variant, variables))
            except DSLError as exc:
                raise DSLError(f"{path} / {test.id}: {exc}") from exc
    return loaded


def load_conversations(profile: Profile, pattern: str = "**/*.yaml") -> list[LoadedTest]:
    if not profile.conversations_dir.exists():
        return []
    files = sorted(p for p in profile.conversations_dir.glob(pattern) if "_subflows" not in p.parts)
    tests = [t for f in files for t in load_file(f, profile)]
    ids = [t.test_id for t in tests]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise DSLError(f"Duplicate test ids: {sorted(dupes)}")
    return tests
