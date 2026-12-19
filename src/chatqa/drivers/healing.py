"""Records when a backup locator had to be used, so the main locator can be fixed before it rots."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)
_used: list[dict[str, str]] = []


def record(platform: str, key: str, primary: str, used: str) -> None:
    entry = {"platform": platform, "key": key, "primary": primary, "used": used}
    if entry not in _used:
        log.warning("locator '%s' (%s) found nothing; backup '%s' worked: update the profile", key, primary, used)
        _used.append(entry)


def drain() -> list[dict[str, str]]:
    out = list(_used)
    _used.clear()
    return out
