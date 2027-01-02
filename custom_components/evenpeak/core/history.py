"""House use and solar forecast from this house's own past. Works without internet."""
from __future__ import annotations

from datetime import date, datetime, timedelta

SLOTS_PER_DAY = 96
QUARTER = timedelta(minutes=15)
TREND_LIMITS = (0.6, 1.6)
HALF_GONE = 1.5  # hours after which half of an unusual house use is gone, measured on January and February 2026
LASTS = 4  # hours that the battery must be able to carry an unusually high use


def slot_of(when: datetime) -> int:
    return when.hour * 4 + when.minute // 15


class History:
    """15-minute averages per day. Values are watts; None means no data."""

    def __init__(self, keep_days: int = 28) -> None:
        self.keep_days = keep_days
        self.days: dict[str, dict[int, list[float]]] = {}  # day -> slot -> [load, pv, weight]

    def add(self, when: datetime, load_w: float, pv_w: float, weight: float = 1.0) -> None:
        day = self.days.setdefault(when.date().isoformat(), {})
        load, pv, total = day.get(slot_of(when), [0.0, 0.0, 0.0])
        new = total + weight
        day[slot_of(when)] = [(load * total + load_w * weight) / new, (pv * total + pv_w * weight) / new, new]
        while len(self.days) > self.keep_days:
            del self.days[min(self.days)]

    def _values(self, index: int, slot: int, before: date, days: int) -> list[float]:
        oldest = (before - timedelta(days=days)).isoformat()
        out = []
        for name, slots in self.days.items():
            if oldest <= name <= before.isoformat():
                out += [slots[k][index] for k in (slot - 1, slot, slot + 1) if k in slots]
        return out

    def load(self, when: datetime, now: datetime, default: float) -> float:
        # Half from the last two weeks, and half from the same kind of day when there is one.
        every = self._values(0, slot_of(when), now.date(), 14)
        if not every:
            seen = [v[0] for slots in self.days.values() for v in slots.values()]
            return sum(seen) / len(seen) if len(seen) >= 24 else default
        same = []
        weekend = when.weekday() >= 5
        for name, slots in self.days.items():
            if (date.fromisoformat(name).weekday() >= 5) == weekend and slot_of(when) in slots:
                same.append(slots[slot_of(when)][0])
        average = sum(every) / len(every)
        return (average + sum(same) / len(same)) / 2 if len(same) >= 2 else average

    def trend(self, now: datetime) -> float:
        """House use of the last 48 hours against the days before them. Above 1 when it is colder than usual."""
        real = usual = 0.0
        older = now.date() - timedelta(days=3)
        if sum(name <= older.isoformat() for name in self.days) < 5:
            return 1.0
        for i in range(1, 2 * SLOTS_PER_DAY + 1):
            when = now - i * QUARTER
            seen = self.days.get(when.date().isoformat(), {}).get(slot_of(when))
            values = self._values(0, slot_of(when), older, 14)
            if seen and values:
                real += seen[0]
                usual += sum(values) / len(values)
        return min(TREND_LIMITS[1], max(TREND_LIMITS[0], real / usual)) if usual else 1.0

    def past(self, slots: list[datetime]) -> list[list[float | None]]:
        """The same hours on each earlier day: what the house took after its own solar. None means no data."""
        out = []
        first = slots[0].date()
        for name in sorted(self.days):
            back = first - date.fromisoformat(name)
            if back <= timedelta(0):
                continue
            row = []
            for when in slots:
                seen = self.days.get((when.date() - back).isoformat(), {}).get(slot_of(when))
                row.append(seen[0] - seen[1] if seen else None)
            if sum(v is not None for v in row) > len(row) / 2:
                out.append(row)
        return out

    def surprise(self, now: datetime, expected: list[float], known: float = 0.0, planned: float = 0.0,
        level: float | None = None,
    ) -> tuple[list[float], list[float]]:
        """The house use expected from now on, corrected by what the house takes now.

        Gives the likely course, and a careful one in which a high use goes on for some hours.
        `known` is what a washing machine or dryer took just now. It is no surprise, so it is left out.
        `planned` is extra power that a person announced. It explains a higher use, but only as much as there is.
        `level` is what the house takes since a sudden change. Without one, the last half hour counts.
        """
        seen = [self.days.get(t.date().isoformat(), {}).get(slot_of(t)) for t in (now - QUARTER, now - 2 * QUARTER)]
        seen = [v[0] for v in seen if v] if level is None else [level]
        if not seen:
            return expected, expected
        present = max(0.0, sum(seen) / len(seen) - known)
        present -= min(planned, max(0.0, present - expected[0]))
        excess = present - expected[0]
        likely = [max(0.0, v + excess * 0.5 ** ((i / 4 + 0.25) / HALF_GONE)) for i, v in enumerate(expected)]
        careful = [max(a, present) if i < LASTS * 4 else a for i, a in enumerate(likely)]
        return likely, careful

    def solar(self, when: datetime, now: datetime) -> float:
        values = self._values(1, slot_of(when), now.date(), 5)
        return sum(values) / len(values) if values else 0.0

    def as_dict(self) -> dict:
        return {"days": {d: {str(k): v for k, v in s.items()} for d, s in self.days.items()}}

    @classmethod
    def from_dict(cls, data: dict | None) -> "History":
        new = cls()
        for day, slots in (data or {}).get("days", {}).items():
            new.days[day] = {int(k): list(v) for k, v in slots.items()}
        return new
