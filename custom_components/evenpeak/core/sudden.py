"""Sees within two readings that something big was switched on or off."""
from __future__ import annotations

from datetime import datetime, timedelta

BIG = 1500.0  # watts; smaller changes wait for the next quarter hour
KEEP = timedelta(minutes=30)
CYCLE = timedelta(minutes=20)  # a stove that goes off and on again is one use with an average, not a new one each time


class Sudden:
    """The house use of the last half hour, one value a minute."""

    def __init__(self) -> None:
        self.seen: list[tuple[datetime, float]] = []
        self.since: datetime | None = None  # when the present level began, after a sudden change
        self.up = False
        self.changed: datetime | None = None  # the last sudden change
        self.cycling: datetime | None = None  # when something began to go on and off

    def _level(self, values: list[tuple[datetime, float]]) -> float | None:
        used = [w for t, w in values if self.since is None or t >= self.since]
        return sum(used) / len(used) if len(used) >= 2 else None

    def add(self, now: datetime, watts: float) -> bool:
        """True when the last two values are both far away from the level before them."""
        if self.seen and now - self.seen[-1][0] > timedelta(minutes=5):  # after a gap nothing can be compared
            self.seen, self.since = [], None
        self.seen = [x for x in self.seen if now - x[0] <= KEEP] + [(now, watts)]
        if self.since and now - self.since > KEEP:
            self.since = None
        level = self._level(self.seen[:-2])
        if self.cycling and now - self.cycling >= CYCLE:
            self.cycling = None
        if level is None or self.cycling:  # on and off: the average counts, and the plan of each quarter hour is enough
            return False
        last = [w - level for _, w in self.seen[-2:]]
        up = min(last) > BIG
        if not up and max(last) > -BIG:
            return False
        back = self.changed is not None and up != self.up and now - self.changed < CYCLE
        self.since, self.up, self.changed = None if back else self.seen[-2][0], up, now
        self.cycling = now if back else None
        return True

    def present(self) -> tuple[datetime, float] | None:
        """Since when, and how much the house takes now. After a change only what came after it counts."""
        used = [x for x in self.seen if self.since is None or x[0] >= self.since]
        return (used[0][0], sum(w for _, w in used) / len(used)) if self.since and len(used) >= 2 else None
