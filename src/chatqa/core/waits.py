"""Smart waits. No fixed sleeps anywhere in the framework: everything polls a condition."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def poll_until(
    condition: Callable[[], T],
    timeout_ms: int,
    poll_ms: int = 100,
    message: str = "condition",
    exc_type: type[Exception] = TimeoutError,
) -> T:
    """Call ``condition`` until it returns something truthy, or raise ``exc_type``."""
    deadline = time.monotonic() + timeout_ms / 1000
    last_error: Exception | None = None
    while True:
        try:
            result = condition()
            if result:
                return result
        except Exception as exc:  # element not present yet, stale element, etc.
            last_error = exc
        if time.monotonic() >= deadline:
            detail = f" (last error: {last_error})" if last_error else ""
            raise exc_type(f"Timed out after {timeout_ms} ms waiting for {message}{detail}")
        time.sleep(poll_ms / 1000)


def wait_until_stable(
    read_value: Callable[[], T],
    stable_ms: int,
    timeout_ms: int,
    poll_ms: int = 100,
    message: str = "value to stop changing",
    exc_type: type[Exception] = TimeoutError,
) -> T:
    """Return once ``read_value`` has returned the same value for ``stable_ms``.

    This is how a streaming reply is detected as finished on UIs that give no 'done' signal.
    """
    deadline = time.monotonic() + timeout_ms / 1000
    last = read_value()
    stable_since = time.monotonic()
    while True:
        time.sleep(poll_ms / 1000)
        current = read_value()
        now = time.monotonic()
        if current != last:
            last, stable_since = current, now
        elif (now - stable_since) * 1000 >= stable_ms:
            return current
        if now >= deadline:
            raise exc_type(f"Timed out after {timeout_ms} ms waiting for {message}")
