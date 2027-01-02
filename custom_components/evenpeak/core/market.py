"""Market prices from a sensor of Home Assistant, for suppliers whose price changes every hour or quarter hour.

Many integrations show them, each in its own form. Understood are a list (or a table) where each price has its
own start time, lists named today and tomorrow, and one list of numbers that begins at the time of the last update. Prices are kept per day, because a
sensor forgets yesterday.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import median

from .prices import PriceList

QUARTER = timedelta(minutes=15)
SHORTEST = 20  # prices. A shorter list is something else
STARTS = ("start", "start_time", "starts_at", "startsat", "from", "datetime", "time", "timestamp", "hour")
VALUES = ("value", "price", "total", "price_per_kwh", "marketprice")
COMPLETE = 92  # quarter hours of a day


def _number(value) -> float | None:
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _time(value) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return value if isinstance(value, datetime) and value.tzinfo else None


def _first(row: dict, names: tuple[str, ...]):
    low = {str(k).lower(): v for k, v in row.items()}
    return next((low[n] for n in names if n in low), None)


def _timed(value) -> list[tuple[datetime, float]]:
    """(start, price) of an attribute where each price has its own time."""
    if isinstance(value, dict):
        value = [{"start": k, "value": v} for k, v in value.items()]
    if not isinstance(value, (list, tuple)) or len(value) < SHORTEST or not all(isinstance(x, dict) for x in value):
        return []
    found = [(_time(_first(x, STARTS)), _number(_first(x, VALUES))) for x in value]
    return sorted((t, p) for t, p in found if t and p is not None)


def _plain(attributes: dict, now: datetime, begin: datetime, step: timedelta) -> list[tuple[datetime, float]]:
    """(start, price) of lists with only numbers: today and tomorrow from midnight, or else one list from `begin`."""
    lists = {str(k).lower(): [_number(x) for x in v] for k, v in attributes.items() if isinstance(v, (list, tuple)) and len(v) >= SHORTEST}
    lists = {k: v for k, v in lists.items() if None not in v}
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for name, start in (("today", midnight), ("tomorrow", midnight + timedelta(days=1))):
        if name in lists:
            out += [(start + i * step, p) for i, p in enumerate(lists[name])]
    if out or not lists:
        return out
    begin -= timedelta(minutes=begin.minute % (step // timedelta(minutes=1)), seconds=begin.second, microseconds=begin.microsecond)
    return [(begin + i * step, p) for i, p in enumerate(max(lists.values(), key=len))]


def factor(unit: str, prices: list[float]) -> float:
    """From the sensor's unit to cents per kWh.

    Some sensors show the price now per kWh but the list per MWh. No energy costs 3 euro per kWh, so big numbers are per MWh.
    """
    unit = unit.lower().replace(" ", "")
    size = median(abs(p) for p in prices)
    if unit.endswith("kwh") and unit.startswith(("c", "¢")):
        return 1.0
    return 0.1 if size > 3 or unit.endswith("mwh") else 100.0


def read(attributes: dict, changed: datetime, step_minutes: int = 15) -> dict[datetime, float]:
    """Start of each quarter hour -> cents per kWh without anything added. Empty when the sensor has no list of prices.

    `changed`: when the sensor was last updated, in local time.
    """
    pairs = sorted({p[0]: p for v in attributes.values() for p in _timed(v)}.values())
    if len(pairs) < SHORTEST:
        begin = _time(attributes.get("last_update")) or changed
        pairs = _plain(attributes, changed, begin, timedelta(minutes=step_minutes))
    if len(pairs) < SHORTEST:
        return {}
    times = factor(str(attributes.get("unit_of_measurement") or ""), [p for _, p in pairs])
    found = {}
    for i, (start, price) in enumerate(pairs):
        gap = pairs[i + 1][0] - start if i + 1 < len(pairs) else start - pairs[i - 1][0]
        for k in range(min(4, max(1, round(gap / QUARTER)))):
            found[start + k * QUARTER] = round(price * times, 4)
    return found


def is_price(attributes: dict) -> bool:
    unit = str(attributes.get("unit_of_measurement") or "").lower().replace(" ", "")
    return unit.endswith(("/kwh", "/mwh"))


class Market:
    """The prices of each day, for each sensor. 96 places a day, None where nothing is known."""

    def __init__(self, days: dict | None = None) -> None:
        self.days: dict[str, dict[str, list]] = days or {}

    def remember(self, sensor: str, prices: dict[datetime, float], keep: int, replace: bool = True) -> bool:
        """`prices` with local times. True when something is new."""
        kept, new = self.days.setdefault(sensor, {}), False
        for when, price in prices.items():
            row = kept.setdefault(when.date().isoformat(), [None] * 96)
            i = when.hour * 4 + when.minute // 15
            if row[i] != price and (replace or row[i] is None):
                row[i], new = price, True
        for old in sorted(kept)[:-keep]:
            del kept[old]
        return new

    def complete(self, sensor: str, day: date) -> bool:
        return sum(x is not None for x in self.days.get(sensor, {}).get(day.isoformat(), [])) >= COMPLETE

    def until(self, sensor: str) -> str | None:
        """The end of the last price that is known, as local time."""
        for day in sorted(self.days.get(sensor, {}), reverse=True):
            known = [i for i, x in enumerate(self.days[sensor][day]) if x is not None]
            if known:
                return (datetime.fromisoformat(day) + (known[-1] + 1) * QUARTER).isoformat(timespec="minutes")
        return None

    def lists(self, market: dict, days: list[date]) -> tuple[PriceList, ...] | None:
        """One price list for each of these days. Where no price is known yet, the same time of the day before counts."""
        kept, out = self.days.get(market["sensor"], {}), []
        usual = next((kept[d] for d in sorted(kept, reverse=True) if d < days[0].isoformat()), [None] * 96)
        for day in days:
            row = [x if x is not None else u for x, u in zip(kept.get(day.isoformat(), [None] * 96), usual)]
            last = next((x for x in row if x is not None), None)
            if last is None:
                return None
            times = []
            for i, x in enumerate(row):
                last = row[i] = last if x is None else x
                buy, sell = last + market["import_extra"] * 100, last + (market["export_extra"] or 0) * 100
                if not times or times[-1][1:] != (buy, sell):
                    times.append((i * 15, buy, sell))
            first = (day.year, day.month, day.day)
            out.append(PriceList("Market", first, first, market["vat_percent"], tuple(times)))
            usual = row
        return tuple(out)
