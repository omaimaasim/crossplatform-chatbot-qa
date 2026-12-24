"""Blocks commits that would leak private / company data into the public repository.

Checks every file passed in (pre-commit passes the staged files; CI passes all tracked files):
  * no path under ``private/`` and no real ``.env`` file
  * no forbidden word (company name, domain, product name...) anywhere in path or content

Forbidden words come from ``forbidden_words.txt`` (git-ignored, one per line) and/or the
``CHATQA_FORBIDDEN_WORDS`` env var (comma-separated; set it as a CI secret).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from chatqa.config.settings import PROJECT_ROOT

BLOCKED_PATH = re.compile(r"(^|/)(private/|\.auth/|\.env$|\.env\.(?!example$))")


def forbidden_words(root: Path = PROJECT_ROOT) -> list[str]:
    words: list[str] = []
    file = root / "forbidden_words.txt"
    if file.exists():
        words += [w.strip() for w in file.read_text(encoding="utf-8").splitlines()
                  if w.strip() and not w.startswith("#")]
    words += [w.strip() for w in os.getenv("CHATQA_FORBIDDEN_WORDS", "").split(",") if w.strip()]
    return words


def _repo_relative(path: str) -> str | None:
    """Path relative to the repo root (forward slashes); None for files outside the repo."""
    p = Path(path)
    if not p.is_absolute():
        return path.replace("\\", "/")
    try:
        return p.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return None


def scan(paths: list[str], words: list[str]) -> list[str]:
    problems = []
    patterns = [(w, re.compile(re.escape(w), re.IGNORECASE)) for w in words]
    for p in paths:
        rel = _repo_relative(p)
        if rel is not None and BLOCKED_PATH.search(rel):
            problems.append(f"{rel}: private file must never be committed")
            continue
        for word, rx in patterns:
            if rel is not None and rx.search(rel):
                problems.append(f"{rel}: path contains forbidden word '{word}'")
        path = Path(p)
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary file
        for word, rx in patterns:
            for lineno, line in enumerate(content.splitlines(), 1):
                if rx.search(line):
                    problems.append(f"{rel}:{lineno}: contains forbidden word '{word}'")
                    break
    return problems


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True, cwd=PROJECT_ROOT)
    return [str(PROJECT_ROOT / f) for f in out.stdout.splitlines()]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    files = tracked_files() if not args or args == ["--all"] else args
    files = [os.path.relpath(f, PROJECT_ROOT) if os.path.isabs(f) else f for f in files]
    problems = scan(files, forbidden_words())
    if problems:
        print("✋ Private-data guard blocked this change:\n  " + "\n  ".join(problems))
        print("\nMove company data to private/ (git-ignored) or a separate private repo. See README.")
        return 1
    print(f"Private-data guard: {len(files)} file(s) clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
