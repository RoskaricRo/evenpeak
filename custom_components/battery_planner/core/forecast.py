"""Keeps each day's forecast, compares it with what really happened, and corrects the next solar forecast from that.

The learning always compares real production with the weather service's own forecast, never with our corrected one.
Otherwise the correction would chase itself. Quarter hours in which the inverter may have reduced the solar power are
left out: with a full battery and no export, low production says nothing about the weather or the panels.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .history import slot_of

KEEP_DAYS = 28
MIN_DAYS = 3  # fewer days than this say too little
HALF_LIFE = 7  # days after which a day counts half
CAUTION = 2  # how many average days of "the forecast was right" are added to the evidence
DAY_LIMITS = (0.5, 1.4)
HOUR_LIMITS = (0.2, 1.6)
USEFUL_KWH = 0.5  # a darker day says nothing about the panels
RAW, USED, HOUSE = 0, 1, 2


def may_be_reduced(soc: float, grid_w: float, battery_w: float) -> bool:
    """True when solar power possibly had nowhere to go. A negative battery power means charging."""
    return grid_w < 200 and (soc >= 95 or abs(battery_w) < 200)


class Forecast:
    def __init__(self, days: dict | None = None, reduced: dict | None = None, panels: str = "", filled: bool = False,
                 written: str = "") -> None:
        # day -> slot -> [service's solar forecast, solar forecast the plan used, house use forecast], in watts
        self.days: dict[str, dict[int, list]] = {d: {int(k): v for k, v in s.items()} for d, s in (days or {}).items()}
        self.reduced: dict[str, list[int]] = reduced or {}
        self.panels, self.filled, self.written = panels, filled, written
        self.day_factor = 1.0
        self.hours: dict[int, float] = {}  # local hour -> factor
        self.days_used = 0

    def set_panels(self, panels: str) -> None:
        """Other panels give another forecast, so what was learned before no longer applies."""
        if panels != self.panels:
            for slots in self.days.values():
                for values in slots.values():
                    values[RAW] = None
            self.panels, self.filled = panels, False

    def remember(self, when: datetime, raw: float | None, used: float | None, house: float | None) -> None:
        """Only the first forecast of the day is kept, so the comparison is with what was known at midnight."""
        slots = self.days.setdefault(when.date().isoformat(), {})
        old = slots.get(slot_of(when))
        if old is None or (old[RAW] is None and raw is not None):
            slots[slot_of(when)] = [None if v is None else round(v) for v in (raw, used, house)]
        while len(self.days) > KEEP_DAYS + 1:
            del self.days[min(self.days)]

    def mark_reduced(self, when: datetime) -> None:
        slots = self.reduced.setdefault(when.date().isoformat(), [])
        if slot_of(when) not in slots:
            slots.append(slot_of(when))
        while len(self.reduced) > KEEP_DAYS + 1:
            del self.reduced[min(self.reduced)]

    def learn(self, real: dict[str, dict[int, list[float]]], today: date) -> None:
        """`real` is History.days. Finds one factor for the whole day and one for each hour (shade, for example)."""
        self.day_factor, self.hours, self.days_used = 1.0, {}, 0
        total, by_hour, amount = [0.0, 0.0], {}, 0.0
        for name, slots in self.days.items():
            age = (today - date.fromisoformat(name)).days
            if not 1 <= age <= KEEP_DAYS:
                continue
            measured, skip = real.get(name, {}), self.reduced.get(name, [])
            pairs = [(k, v[RAW] / 4000, measured[k][1] / 4000) for k, v in slots.items()
                     if v[RAW] is not None and k in measured and k not in skip]
            forecast, produced = sum(p[1] for p in pairs), sum(p[2] for p in pairs)
            if forecast < USEFUL_KWH or produced < 0.1 * forecast:  # dark, or snow, or switched off
                continue
            weight = 0.5 ** ((age - 1) / HALF_LIFE)
            self.days_used += 1
            amount += weight
            for k, f, p in pairs:
                hour = by_hour.setdefault(k // 4, [0.0, 0.0])
                for sums in (total, hour):
                    sums[0] += weight * f
                    sums[1] += weight * p
        if self.days_used < MIN_DAYS:
            return

        def factor(sums: list[float], normal: float, limits: tuple[float, float]) -> float:
            extra = CAUTION * sums[0] / amount
            return min(max((sums[1] + extra * normal) / (sums[0] + extra), limits[0]), limits[1])

        self.day_factor = factor(total, 1.0, DAY_LIMITS)
        self.hours = {h: factor(s, self.day_factor, HOUR_LIMITS) for h, s in by_hour.items() if s[0] > 0.05}

    def correct(self, when: datetime, raw: float) -> float:
        return raw * self.hours.get(when.hour, self.day_factor)

    def usual_miss(self, real: dict[str, dict[int, list[float]]]) -> float | None:
        """How far a whole day is usually from our forecast, as a share of it. None until there are three days."""
        shares = []
        for name, slots in self.days.items():
            measured, skip = real.get(name, {}), self.reduced.get(name, [])
            both = [(v[USED], measured[k][1]) for k, v in slots.items()
                    if v[USED] is not None and k in measured and k not in skip]
            expected = sum(f for f, _ in both) / 4000
            if len(slots) >= 92 and len(both) >= 48 and expected >= USEFUL_KWH and name < max(self.days):
                shares.append(abs(sum(p for _, p in both) / 4000 - expected) / expected)
        return min(0.9, sum(shares) / len(shares)) if len(shares) >= MIN_DAYS else None

    def table(self, real: dict[str, dict[int, list[float]]], last: int = 7) -> dict:
        """Energy per day for the page, and the average miss of both solar forecasts."""
        rows, misses = [], []
        for name in sorted(self.days):
            slots, measured = self.days[name], real.get(name, {})
            both = [(k, v, measured[k]) for k, v in slots.items() if v[HOUSE] is not None and k in measured]
            if not both:
                continue

            def kwh(values) -> float | None:
                values = list(values)
                return None if any(v is None for v in values) else sum(values) / 4000

            skip = self.reduced.get(name, [])
            sun = [(v, m[1]) for k, v, m in both if k not in skip and v[RAW] is not None]
            rows.append({
                "day": name, "hours": len(both) / 4, "raw": kwh(v[RAW] for _, v, _ in both),
                "used": kwh(v[USED] for _, v, _ in both), "solar": kwh(m[1] for _, _, m in both),
                "house_forecast": kwh(v[HOUSE] for _, v, _ in both), "house": kwh(m[0] for _, _, m in both),
                "reduced_hours": sum(k in skip and m[1] > 50 for k, _, m in both) / 4,
            })
            if len(both) >= 90 and len(sun) >= 48:
                misses.append([abs(sum(v[i] - p for v, p in sun)) / 4000 for i in (RAW, USED)])
        average = [sum(m[i] for m in misses) / len(misses) for i in (0, 1)] if misses else None
        return {"days": rows[-last:], "miss": average, "miss_days": len(misses)}

    def rows(self, name: str, real: dict[str, dict[int, list[float]]]) -> list[dict]:
        """One finished day for the CSV file."""
        out, measured = [], real.get(name, {})
        for k, (raw, used, house) in sorted(self.days.get(name, {}).items()):
            if house is None:
                continue
            load, pv = measured[k][:2] if k in measured else (None, None)
            out.append({
                "time": f"{name} {k // 4:02d}:{k % 4 * 15:02d}", "solar_service_w": raw, "solar_forecast_w": used,
                "solar_real_w": None if pv is None else round(pv), "solar_maybe_reduced": k in self.reduced.get(name, []),
                "house_forecast_w": house, "house_real_w": None if load is None else round(load),
            })
        return out

    def as_dict(self) -> dict:
        return {
            "days": {d: {str(k): v for k, v in s.items()} for d, s in self.days.items()}, "reduced": self.reduced,
            "panels": self.panels, "filled": self.filled, "written": self.written,
        }
