"""Small helpers for writing Python tests on top of the framework."""

from __future__ import annotations

from typing import Any

import pytest


def require(value: Any, what: str) -> Any:
    """Skip (never guess) when the profile does not provide a fact a test needs."""
    if not value:
        pytest.skip(f"profile does not define {what} - confirm it with the bot owner and add it to profile.yaml")
    return value
