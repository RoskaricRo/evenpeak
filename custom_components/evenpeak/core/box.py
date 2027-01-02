"""The black box: the last hours, minute by minute, and the last answers of the check "did it obey?"."""
from __future__ import annotations

from datetime import datetime, timedelta

from .obey import MINUTE, Situation, check
from .planner import slot_start
from .settings import Settings

HOURS = 12
QUARTER = timedelta(minutes=15)
CHECKS = 192  # two days
TWICE = 2  # quarter hours in a row; one alone can be chance


class Box:
    def __init__(self, minutes: list | None = None, checks: list | None = None) -> None:
        self.minutes: list[list] = minutes or []  # the values of MINUTE, as short lists because there are many
        self.checks: list[dict] = checks or []
        self.plan = None  # the plan for this quarter hour, made at its start
        self._open: datetime | None = None  # the quarter hour that is not checked yet

    def as_dict(self) -> dict:
        return {"minutes": self.minutes, "checks": self.checks}

    def rows(self) -> list[dict]:
        return [dict(zip(MINUTE, m)) for m in self.minutes]

    def add(self, now: datetime, values: dict) -> None:
        self._open = self._open or slot_start(now)
        self.minutes.append([now.isoformat(timespec="seconds"), *(_short(values.get(k)) for k in MINUTE[1:])])
        self.minutes = self.minutes[-HOURS * 60:]

    def close(self, now: datetime, situation: Situation, settings: Settings) -> dict | None:
        """At the first look in a new quarter hour: check the one before."""
        if self._open is None or slot_start(now) == self._open:
            return None
        start, self._open = self._open, None
        plan = self.plan if self.plan and datetime.fromisoformat(self.plan.start) == start else None
        situation.plan, self.plan = plan, None
        first, last = start.timestamp(), (start + QUARTER).timestamp()
        # 15 minutes are at most 16 lines, so only the newest are looked at
        rows = [dict(zip(MINUTE, m)) for m in self.minutes[-20:] if first <= datetime.fromisoformat(m[0]).timestamp() < last]
        found = check(start, rows, situation, settings)
        if found:
            self.checks = [*self.checks, found][-CHECKS:]
        return found

    @property
    def disobeyed(self) -> str:
        """A sentence when the inverter did something else for two quarter hours in a row."""
        last = self.checks[-TWICE:]
        return last[-1]["what"] if len(last) == TWICE and all(c["where"] == "inverter" for c in last) else ""


def _short(value):
    return round(value, 1) if isinstance(value, float) else value
