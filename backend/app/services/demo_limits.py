"""What keeps the public demo from being abused. Counted in memory: one process serves Vie, and
losing the counts on a deploy is harmless. Addresses are kept for an hour and never logged."""

import threading
import time as clock
from collections import Counter

from app.config import get_settings
from app.models import User

HOUR = 3600

_lock = threading.Lock()
_starts: dict[str, list[float]] = {}
_changes: Counter[int] = Counter()


def may_start(visitor: str) -> bool:
    """One more demo from this address?"""
    now = clock.monotonic()
    with _lock:
        for key in list(_starts):
            _starts[key] = [t for t in _starts[key] if now - t < HOUR]
            if not _starts[key]:
                del _starts[key]
        recent = _starts.setdefault(visitor, [])
        if len(recent) >= get_settings().demo_per_visitor_hour:
            return False
        recent.append(now)
        return True


def may_change(user: User) -> bool:
    """One more write in this demo account?"""
    with _lock:
        _changes[user.id] += 1
        return _changes[user.id] <= get_settings().demo_max_changes


def forget(user_ids: list[int]) -> None:
    with _lock:
        for user_id in user_ids:
            _changes.pop(user_id, None)


def reset() -> None:
    with _lock:
        _starts.clear()
        _changes.clear()
