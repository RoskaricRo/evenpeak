"""Price lists of the energy supplier: named, for a part of the year, with a price for each time of the day.

In the file and on the page prices are EUR per kWh, as on a bill. Inside the program they are cents.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

DAY = 24 * 60


@dataclass(frozen=True)
class PriceList:
    name: str
    first: tuple[int, int, int]  # year, month, day. Year 0: every year
    last: tuple[int, int, int]
    vat_percent: float
    times: tuple[tuple[int, float, float], ...]  # start in minutes, import and export in cents, both without VAT

    def covers(self, day: date, any_year: bool = False) -> bool:
        if self.first[0] and not any_year:
            return self.first <= (day.year, day.month, day.day) <= self.last
        if self.first[0] and date(*self.last) - date(*self.first) >= timedelta(days=365):
            return True
        a, b, d = self.first[1:], self.last[1:], (day.month, day.day)
        if b == (2, 28):
            b = (2, 29)  # nobody means that 29 February has no price
        return a <= d <= b if a <= b else d >= a or d <= b

    def at(self, when: datetime) -> tuple[float, float]:
        minute = when.hour * 60 + when.minute
        return next((buy, sell) for start, buy, sell in reversed(self.times) if start <= minute)


def choose(lists: tuple[PriceList, ...], day: date) -> PriceList:
    """The list for this day. One with years goes before one for every year; the newest goes first.

    When no list is left, for example because a new one was not entered yet, the last one for the same season is used.
    """
    for any_year in (False, True):
        fit = [p for p in lists if p.covers(day, any_year)]
        if fit:
            return max(fit, key=lambda p: p.first if p.first[0] else (0, 0, 0))
    return lists[-1]  # not possible with checked lists


def missing(lists: tuple[PriceList, ...], day: date) -> bool:
    return not any(p.covers(day) for p in lists)


def usual(lists: tuple[PriceList, ...]) -> float:
    """The import price with VAT that is valid for most hours of the lists. With market prices: the one in the middle."""
    hours: dict[float, int] = {}
    for p in lists:
        for (start, buy, _), end in zip(p.times, [*(t[0] for t in p.times[1:]), DAY]):
            gross = buy * (1 + p.vat_percent / 100)
            hours[gross] = hours.get(gross, 0) + end - start
    most, total = max(hours, key=hours.get), sum(hours.values())
    if hours[most] * 4 < total:
        half = 0
        for most in sorted(hours):
            half += hours[most]
            if half * 2 >= total:
                break
    return most


# Reading what a person wrote ------------------------------------------------------------


def _clock(value) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        minutes = value  # YAML reads 16:00 without quotes as the number 960
    else:
        try:
            hour, minute = str(value).split(":")
            minutes = int(hour) * 60 + int(minute)
            if len(minute) != 2 or not 0 <= int(minute) < 60 or int(hour) < 0:
                raise ValueError
        except ValueError:
            raise ValueError(f'"{value}" is not a time like 09:00') from None
    if not 0 <= minutes <= DAY or minutes % 15:
        raise ValueError("times must be full quarter hours from 00:00 to 24:00")
    return minutes


def _show_clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _day(value) -> tuple[int, int, int]:
    text = value.isoformat()[:10] if isinstance(value, date) else str(value).strip()
    try:
        parts = [int(x) for x in text.split("-")]
        year, month, day = parts if len(parts) == 3 else [0, *parts]
        date(year or 2028, month, day)  # 2028 has 29 February
        if len(parts) == 3 and year < 2000:
            raise ValueError
    except ValueError:
        raise ValueError(f'"{text}" is not a date. Write month-day for every year, like 11-01, or year-month-day, like 2026-11-01') from None
    return year, month, day


def _show_day(day: tuple[int, int, int]) -> str:
    return (f"{day[0]}-" if day[0] else "") + f"{day[1]:02d}-{day[2]:02d}"


def _number(value, low: float, high: float, hint: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("must be a number")
    if not low <= value <= high:
        raise ValueError(f"must be between {low:g} and {high:g}{hint}")
    return float(value)


def _keys(value, needed: set[str], what: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{what} needs {', '.join(sorted(needed))}")
    if lost := needed - set(value):
        raise ValueError(f"{sorted(lost)[0]} is missing")
    if more := set(value) - needed:
        raise ValueError(f"{sorted(map(str, more))[0]} is not known")


def normal(value, unknown: bool = False) -> list[dict]:
    """Checks all lists and gives them back in one clean form, ready for the file. ValueError says what is wrong.

    `unknown`: an export price may be None, because a person does not know it yet. Only for the comparison.
    """
    if not isinstance(value, list) or not value:
        raise ValueError("at least one price list is needed")
    out = []
    for number, one in enumerate(value, 1):
        label = f"price list {number}"
        try:
            if isinstance(one, dict) and str(one.get("name") or "").strip():
                label = str(one["name"]).strip()[:60]
            _keys(one, {"name", "from", "to", "vat_percent", "times"}, "a price list")
            first, last = _day(one["from"]), _day(one["to"])
            if bool(first[0]) != bool(last[0]):
                raise ValueError("write the year in both dates, or in none")
            if first[0] and first > last:
                raise ValueError("the last day is before the first day")
            vat = _number(one["vat_percent"], 0, 100, " for vat_percent")
            if not isinstance(one["times"], list) or not one["times"]:
                raise ValueError("times are missing")
            times, end = [], 0
            for row in one["times"]:
                _keys(row, {"from", "to", "import", "export"}, "each time")
                a, b = _clock(row["from"]), _clock(row["to"])
                if a != end:
                    raise ValueError(f"the times must follow each other from 00:00 to 24:00, but after {_show_clock(end)} comes {_show_clock(a)}")
                if b <= a:
                    raise ValueError(f"the time from {_show_clock(a)} must end later than it starts")
                end = b
                euro = " euro per kWh, for example 0.1299"
                times.append({"from": _show_clock(a), "to": _show_clock(b), "import": _number(row["import"], -2, 2, euro), "export": None if unknown and row["export"] is None else _number(row["export"], -2, 2, euro)})
            if end != DAY:
                raise ValueError(f"the times end at {_show_clock(end)}, but they must go on until 24:00")
        except ValueError as err:
            raise ValueError(f"{label}: {err}") from None
        out.append({"name": label, "from": _show_day(first), "to": _show_day(last), "vat_percent": vat, "times": times})
    lists = compile_lists(out)
    leap = [date(2028, 1, 1) + timedelta(days=i) for i in range(366)]
    for day in leap:
        every = [p.name for p in lists if not p.first[0] and p.covers(day)]
        if len(every) > 1:
            raise ValueError(f"{every[0]} and {every[1]} are both for {day.day} {day:%B}")
        if not any(p.covers(day, True) for p in lists):
            raise ValueError(f"there is no price list for {day.day} {day:%B}")
    dated = sorted((p for p in lists if p.first[0]), key=lambda p: p.first)
    for a, b in zip(dated, dated[1:]):
        if b.first <= a.last:
            raise ValueError(f"{a.name} and {b.name} are both for {b.first[2]} {date(*b.first):%B %Y}")
    return out


def compile_lists(value: list[dict]) -> tuple[PriceList, ...]:
    """The checked lists, as the planner uses them."""
    return tuple(
        PriceList(p["name"], _day(p["from"]), _day(p["to"]), p["vat_percent"], tuple(
            (_clock(t["from"]), round(t["import"] * 100, 6), round((t["export"] or 0) * 100, 6)) for t in p["times"]
        ))
        for p in value
    )


def from_old(old: dict) -> list[dict]:
    """Up to 0.9.0 there were eight prices in cents with fixed times and seasons."""
    d = {
        "price_base": 12.99, "price_midday_winter": 11.49, "price_midday_summer": 4.09, "price_evening": 19.29, "vat_percent": 22.0,
        "export_base": 7.49, "export_midday_winter": 6.99, "export_midday_summer": 0.19, "export_evening": 14.99,
    }
    d.update({k: float(old[k]) for k in d if isinstance(old.get(k), (int, float)) and not isinstance(old[k], bool)})

    def times(season: str) -> list[dict]:
        rows = (("00:00", "09:00", "base"), ("09:00", "16:00", f"midday_{season}"), ("16:00", "18:00", "base"), ("18:00", "21:00", "evening"), ("21:00", "24:00", "base"))
        return [{"from": a, "to": b, "import": round(d[f"price_{k}"] / 100, 6), "export": round(d[f"export_{k}"] / 100, 6)} for a, b, k in rows]

    return [
        {"name": "Winter", "from": "11-01", "to": "02-28", "vat_percent": d["vat_percent"], "times": times("winter")},
        {"name": "Summer", "from": "03-01", "to": "10-31", "vat_percent": d["vat_percent"], "times": times("summer")},
    ]


OLD_NAMES = {  # in the file of 0.9.0
    "normal": "price_base", "midday_winter": "price_midday_winter", "midday_summer": "price_midday_summer", "evening": "price_evening",
    "vat_percent": "vat_percent", "sold_normal": "export_base", "sold_midday_winter": "export_midday_winter",
    "sold_midday_summer": "export_midday_summer", "sold_evening": "export_evening",
}
EXAMPLE = from_old({})
