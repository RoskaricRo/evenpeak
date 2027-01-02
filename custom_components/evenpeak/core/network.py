"""Slovenian network charge: time blocks, energy price and power price. Needs no internet.

Household on low voltage with a 15-minute meter (user group 0). Prices are EUR without VAT.
2026 power and energy prices for blocks 1-4 were checked against a real electricity bill;
2027 comes from the Energy Agency's price list for 2027 (Tarifne postavke omreznine za leto 2027).
Each new year needs a new table. After the last known year, the last table is used.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .prices import choose
from .settings import Settings

LAST_YEAR = 2027
ENERGY = {  # EUR per kWh, blocks 1-5
    2026: (0.02217, 0.01998, 0.01717, 0.01805, 0.01299),
    2027: (0.02174, 0.02114, 0.01969, 0.01626, 0.01886),
}
POWER = {  # EUR per kW and month, blocks 1-5
    2026: (3.82301, 1.09230, 0.28902, 0.02436, 0.00245),
    2027: (3.23942, 1.86803, 0.68853, 0.17385, 0.00544),
}
BLOCK_1_REDUCED = {  # block 1 is phased in
    (2026, 11): 2.67611, (2026, 12): 2.67611,
    (2027, 1): 2.26759, (2027, 2): 2.26759, (2027, 11): 2.91547, (2027, 12): 2.91547,
}
FEES = 0.00013 + 0.00153  # EUR per kWh: market operator and excise duty, from a bill
FIXED_HOLIDAYS = {(1, 1), (1, 2), (2, 8), (4, 27), (5, 1), (5, 2), (6, 25), (8, 15), (10, 31), (11, 1), (12, 25), (12, 26)}


def _year(year: int) -> int:
    return min(max(year, 2026), LAST_YEAR)


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    n = h + k - 7 * m + 114
    return date(year, n // 31, n % 31 + 1)


def high_season(month: int) -> bool:
    return month in (11, 12, 1, 2)


def day_off(when: datetime) -> bool:
    """Weekend or work-free public holiday. The other movable holidays are always Sundays."""
    return (
        when.weekday() >= 5
        or (when.month, when.day) in FIXED_HOLIDAYS
        or when.date() == _easter(when.year) + timedelta(days=1)
    )


def block(when: datetime) -> int:
    """Time block 1 (dearest power) to 5, by local time."""
    h = when.hour
    if _year(when.year) == 2026:
        first = 1 if 7 <= h < 14 or 16 <= h < 20 else 2 if 6 <= h < 22 else 3
        return first + (not high_season(when.month)) + day_off(when)
    off = day_off(when)
    if high_season(when.month) and not off:
        return 1 if 6 <= h < 12 or 17 <= h < 20 else 2 if 12 <= h < 22 else 3
    day = 6 <= h < 12 or 17 <= h < 22
    if high_season(when.month):
        return 3 if day else 4
    if not off:
        return 3 if day else 4 if 12 <= h < 17 else 5
    return 4 if day else 5


def month_blocks(month: int, year: int) -> tuple[int, ...]:
    """Blocks that exist in a month. Only these are billed."""
    if high_season(month):
        return (1, 2, 3, 4)
    return (2, 3, 4, 5) if _year(year) == 2026 else (3, 4, 5)


def block_times(year: int, month: int) -> dict[int, dict[str, list[list[int]]]]:
    """When each block of the month applies: hours on a workday and on a weekend or holiday, as [from, to]."""
    out = {b: {"workday": [], "off": []} for b in month_blocks(month, year)}
    days = [datetime(year, month, d) for d in range(1, 29)]
    for kind, off in (("workday", False), ("off", True)):
        day = next(d for d in days if day_off(d) == off)
        for hour in range(24):
            spans = out[block(day.replace(hour=hour))][kind]
            if spans and spans[-1][1] == hour:
                spans[-1][1] = hour + 1
            else:
                spans.append([hour, hour + 1])
    return out


def next_time(now: datetime, number: int) -> datetime | None:
    """The next full hour in this month that belongs to a block, or None when there is none left."""
    at = now.replace(minute=0, second=0, microsecond=0)
    while at.month == now.month:
        if block(at) == number:
            return at
        at += timedelta(hours=1)
    return None


def energy_price(when: datetime, s: Settings) -> float:
    """Network energy and fees in cents per kWh, VAT included."""
    return (ENERGY[_year(when.year)][block(when) - 1] + FEES) * 100 * (1 + choose(s.prices, when.date()).vat_percent / 100)


def power_price(year: int, month: int, number: int, s: Settings) -> float:
    """Cents per kW for one month, VAT included."""
    y = _year(year)
    euro = BLOCK_1_REDUCED.get((y, month), POWER[y][0]) if number == 1 else POWER[y][number - 1]
    return euro * 100 * (1 + choose(s.prices, date(year, month, 1)).vat_percent / 100)


def billed_kw(year: int, month: int, peaks_w: dict[int, float], s: Settings) -> dict[int, float]:
    """Power on the bill: the highest 15 minutes per block, never lower than the block before or the minimum."""
    out, before = {}, s.minimum_power_kw
    for number in month_blocks(month, year):
        before = out[number] = max(before, peaks_w.get(number, 0.0) / 1000)
    return out


def power_table(name: str, reached: dict[str, dict[int, float]], s: Settings) -> dict:
    """The month's power charge for the page, for each side in `reached`. `name` is like "2027-01"."""
    year, month = int(name[:4]), int(name[5:])
    billed = {k: billed_kw(year, month, r, s) for k, r in reached.items()}
    return {
        "month": name, "minimum_kw": s.minimum_power_kw, "old_prices": year > LAST_YEAR,
        "blocks": [
            {"block": b, "price": power_price(year, month, b, s) / 100,
             **{k: reached[k].get(b) for k in reached}, **{k + "_billed": billed[k][b] for k in billed}}
            for b in month_blocks(month, year)
        ],
        **{k + "_cost": power_cost(year, month, r, s) / 100 for k, r in reached.items()},
    }


def power_cost(year: int, month: int, peaks_w: dict[int, float], s: Settings) -> float:
    """Cents for one month, VAT included."""
    return sum(kw * power_price(year, month, b, s) for b, kw in billed_kw(year, month, peaks_w, s).items())
