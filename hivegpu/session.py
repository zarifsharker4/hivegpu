"""Session guards. Free Colab and Kaggle do not expose exact remaining time,
so the worker stops at a safe time budget and again when Colab shows a warning."""
from __future__ import annotations

import os
import time
from typing import Optional

PROVIDER_DEFAULT_MINUTES = {
    "colab": 660,   # 11 h: below the ~12 h Colab free limit, keeps a margin
    "kaggle": 660,  # 11 h: below the 12 h Kaggle session limit
    "local": 0,     # 0 = no time limit
}

_active_guard = None


class SessionEnding(Exception):
    """Raised inside a job when the worker must save and return the job to the queue."""


class SessionGuard:
    def __init__(self, provider: str = "local", max_minutes: Optional[float] = None, margin_minutes: float = 6.0):
        self.provider = provider
        env_minutes = os.environ.get("HIVE_SESSION_MINUTES")
        if max_minutes is None and env_minutes:
            try:
                max_minutes = float(env_minutes)
            except ValueError:
                max_minutes = None
        if max_minutes is None:
            max_minutes = PROVIDER_DEFAULT_MINUTES.get(provider, 0)
        self.max_minutes = float(max_minutes or 0)
        self.margin_seconds = max(0.0, float(margin_minutes) * 60.0)
        self.started_at = time.time()
        self.warning_reason: Optional[str] = None
        self.warning_at: Optional[float] = None

    def trigger_warning(self, reason: str = "Colab showed a session-ending warning") -> None:
        self.warning_reason = reason
        self.warning_at = time.time()

    def elapsed(self) -> float:
        return time.time() - self.started_at

    def time_left(self) -> Optional[float]:
        if self.max_minutes <= 0:
            return None
        return max(0.0, self.max_minutes * 60.0 - self.elapsed())

    def should_stop(self) -> bool:
        if self.warning_at is not None:
            return True
        if self.max_minutes <= 0:
            return False
        return self.elapsed() >= (self.max_minutes * 60.0 - self.margin_seconds)

    def reason(self) -> str:
        if self.warning_reason:
            return self.warning_reason
        if self.should_stop():
            return "session time budget reached"
        return ""

    def describe(self) -> str:
        left = self.time_left()
        if left is None:
            return f"{self.provider}: no time limit set"
        return f"{self.provider}: about {int(left // 60)} min of safe time left (budget {int(self.max_minutes)} min)"


def register_colab_hook(guard: SessionGuard) -> bool:
    """Register the callback that the notebook JavaScript calls when Colab shows a warning."""
    global _active_guard
    _active_guard = guard
    try:
        from google.colab import output as colab_output  # type: ignore

        def _callback(*_args, **_kwargs):
            current = _active_guard
            if current is not None:
                current.trigger_warning("Colab showed a session-ending warning")
            return "saving checkpoint"

        colab_output.register_callback("hivegpu.session_warning", _callback)
        return True
    except Exception:
        return False
