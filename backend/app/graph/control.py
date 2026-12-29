"""Per-invocation controls propagated by LangGraph to its worker threads."""
from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass


class RunStopped(BaseException):
    """Cooperative stop, never converted to a retryable provider or fetch error."""


@dataclass(frozen=True)
class RunControl:
    deadline: float | None = None
    check: Callable[[], None] | None = None
    reserve_model: Callable[[], None] | None = None


control: ContextVar[RunControl] = ContextVar("research_control", default=RunControl())


def remaining_timeout(default: float) -> float:
    active = control.get()
    if active.check:
        active.check()
    if active.deadline is None:
        return default
    remaining = active.deadline - time.monotonic()
    if remaining <= 0:
        raise RunStopped("wall_clock")
    return min(default, remaining)
