from datetime import datetime


class SimClock:
    """Simulated time, driven by event timestamps. Never reads the wall clock."""

    def __init__(self, start: datetime | None = None):
        self._now = start

    def now(self) -> datetime | None:
        return self._now

    def advance(self, ts: datetime) -> None:
        if self._now is not None and ts < self._now:
            raise ValueError(f"clock cannot go backwards: {ts} < {self._now}")
        self._now = ts
