"""Data for the energy page with the 3D picture. The planner itself does not use anything from here."""
from __future__ import annotations

from datetime import datetime, timedelta

from .history import slot_of

KEEP_DAYS = 3
PV, LOAD, GRID, BATTERY, SOC, SIM, COUNT = range(7)


class Quarters:
    """Measured 15-minute averages: solar, house, grid (plus is import), battery (plus is discharge), and both levels."""

    def __init__(self, days: dict | None = None) -> None:
        self.days: dict[str, dict[int, list[float]]] = {d: {int(k): v for k, v in s.items()} for d, s in (days or {}).items()}

    def add(self, when: datetime, pv: float, load: float, grid: float, battery: float, soc: float, sim: float) -> None:
        old = self.days.setdefault(when.date().isoformat(), {}).setdefault(slot_of(when), [0.0] * 7)
        n = old[COUNT]
        for i, value in enumerate((pv, load, grid, battery, soc, sim)):
            old[i] = (old[i] * n + value) / (n + 1)
        old[COUNT] = n + 1
        while len(self.days) > KEEP_DAYS:
            del self.days[min(self.days)]

    def seed(self, track: list[list], history: dict[str, dict[int, list[float]]], first: str) -> None:
        """Fill quarters that are missing, for example after an update, from what the other page keeps.

        A line in `track` holds the levels at its start and the grid average of the time since the line before.
        After a restart the lines do not start on the quarter, so each one is shared out by time.
        """
        found: dict[tuple[str, int], list[float]] = {}  # seconds, then grid and both levels times seconds
        for before, line in zip(track, track[1:]):
            start, end = datetime.fromisoformat(before[0]), datetime.fromisoformat(line[0])
            length = (end - start).total_seconds()
            if line[3] is None or not 60 <= length <= 1200:
                continue
            at = start
            while at < end:
                until = min(end, at.replace(minute=at.minute // 15 * 15, second=0, microsecond=0) + timedelta(minutes=15))
                seconds, part = (until - at).total_seconds(), ((at - start) + (until - start)).total_seconds() / 2 / length
                sums = found.setdefault((at.date().isoformat(), slot_of(at)), [0.0] * 4)
                levels = (before[k] + (line[k] - before[k]) * part for k in (1, 2))
                for i, value in enumerate((1, line[3], *levels)):
                    sums[i] += value * seconds
                at = until
        for (day, slot), (seconds, *sums) in found.items():
            known = history.get(day, {}).get(slot)
            if day < first or known is None or seconds < 300 or slot in self.days.get(day, {}):
                continue
            load, pv = known[:2]
            grid, soc, sim = (v / seconds for v in sums)
            self.days.setdefault(day, {})[slot] = [pv, load, grid, load - pv - grid, soc, sim, 1]

    def rows(self, day: str) -> dict[int, list[float]]:
        return self.days.get(day, {})

    def as_dict(self) -> dict:
        return {"days": {
            d: {str(k): [round(x, 1) for x in v] for k, v in s.items()} for d, s in self.days.items()}}


def heat(history: dict[str, dict[int, list[float]]], today: datetime, days: int = 14) -> list[dict]:
    """House use in half hours, oldest day first. None where nothing was measured."""
    out = []
    for back in range(days - 1, -1, -1):
        name = (today.date() - timedelta(days=back)).isoformat()
        slots, values = history.get(name, {}), []
        for half in range(48):
            both = [slots[k][0] for k in (half * 2, half * 2 + 1) if k in slots]
            values.append(round(sum(both) / len(both)) if both else None)
        if any(v is not None for v in values) or out:
            out.append({"day": name, "values": values})
    return out
