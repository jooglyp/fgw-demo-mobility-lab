"""Clocks.

The synthetic corpus uses dates around a fixed fictional epoch. The demo clock
starts at that epoch and then advances in real time, so approval expiry still
works while the fixture dates stay reproducible. Tests use ``ManualClock``.

Processes that share a store must agree on the time: the API writes an expiry
that the worker checks, and the worker writes a session expiry that the tool
gateway checks. The demo clock therefore takes its starting point from the
store, where the first process to start records it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol

FIXTURE_EPOCH = datetime(2031, 3, 3, 6, 0, 0, tzinfo=UTC)


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class DemoClock:
    """Fixture epoch plus the real time elapsed since ``anchor``.

    ``anchor`` is the real time at which the demo started. Every process that
    is given the same anchor reports the same time.
    """

    def __init__(self, epoch: datetime = FIXTURE_EPOCH, anchor: datetime | None = None) -> None:
        self._epoch = epoch
        self._anchor = anchor or datetime.now(UTC)

    def now(self) -> datetime:
        return self._epoch + (datetime.now(UTC) - self._anchor)


class ManualClock:
    def __init__(self, start: datetime = FIXTURE_EPOCH) -> None:
        self._now = start

    def now(self) -> datetime:
        return self._now

    def advance(self, **kwargs: float) -> None:
        self._now = self._now + timedelta(**kwargs)


class AnchorStore(Protocol):
    def shared_value(self, key: str, default: str) -> str: ...


def make_clock(kind: str, store: AnchorStore | None = None) -> Clock:
    if kind == "system":
        return SystemClock()
    if kind == "demo":
        if store is None:
            return DemoClock()
        anchor = store.shared_value("demo_clock_anchor", datetime.now(UTC).isoformat())
        return DemoClock(anchor=datetime.fromisoformat(anchor))
    raise ValueError(f"unknown clock kind: {kind}")
