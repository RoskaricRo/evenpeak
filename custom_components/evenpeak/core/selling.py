"""Where the plan may sell, from March to October. In winter nothing is sold from the battery.

Two things, each with its own switch:
- in the evening, sell from the battery what the night does not need,
- in the morning, sell the sun while the price is good, and let the battery wait for the cheap hours at midday.
The battery never charges from the grid to sell: the grid may charge only when the plan without selling does it too.
"""
from __future__ import annotations

from dataclasses import dataclass

from .network import high_season
from .settings import Settings
from .tariff import export_price

POWERS = (0.25, 0.5, 0.75, 1.0)  # parts of the highest export that are tried


@dataclass(frozen=True)
class Chance:
    amps: float  # the highest charging current from the grid
    watts: tuple[int, ...] = ()  # what the battery may sell
    keep: float = 100.0  # battery level in % that stays after selling
    sun: bool = False  # the sun may be sold first


def chances(slots: list, plan: list, s: Settings) -> list[Chance] | None:
    """For each quarter hour. None when there is nothing to sell, so the plan stays as it is."""
    if not (s.sell_evening or s.sell_sun_first):
        return None
    night, room = _night(slots, s), _sun_later(slots, s)
    sold = [export_price(x.start, s) for x in slots]
    # Energy that leaves the battery now is filled again from sun that could be sold for the lowest price
    worth = min(sold) / s.charge_efficiency / s.discharge_efficiency + s.wear_cents_per_kwh
    out, any_ = [], False
    for x, p, price, keep, later in zip(slots, plan, sold, night, room):
        free = not (high_season(x.start.month) or x.alert or x.charge_to is not None or p.alert)
        surplus = x.pv_w - x.load_w - s.overhead_w
        watts = ()
        if free and s.sell_evening and keep is not None and keep < 100 and price > worth:
            watts = tuple(round(s.max_export_w * part / 10) * 10 for part in POWERS)
        sun = free and s.sell_sun_first and surplus > 0 and price > min(sold) and later >= (100 - p.soc) + _percent(surplus / 4000, s)
        any_ = any_ or bool(watts) or sun
        out.append(Chance(p.grid_charge_current if p.grid_charge else 0, watts, 100.0 if keep is None else keep, sun))
    # Bad weather ahead: the battery must be full for it, so nothing is sold before it
    alert = max((i for i, x in enumerate(slots) if x.alert), default=-1)
    out = [Chance(c.amps) if i <= alert else c for i, c in enumerate(out)]
    return out if any_ and any(c.watts or c.sun for c in out) else None


def _percent(kwh: float, s: Settings) -> float:
    return kwh / s.capacity_kwh * 100


def _night(slots: list, s: Settings) -> list[float | None]:
    """Battery level that each quarter hour must end with, so that the battery runs the house until the sun does.

    The evening needs the most, and that level holds for the whole day: the sun that may still come before is no
    reason to sell more. None when the plan does not reach so far: then nobody knows what the night needs.
    """
    out: list[float | None] = []
    need = most = day = unknown = None
    for x in reversed(slots):
        if x.start.date() != day:
            day, most = x.start.date(), None
        if need is not None:
            most = max(most or 0.0, min(100.0, s.min_soc + s.keep_for_night_percent + _percent(need, s)))
        out.append(None if day == unknown else most)
        net = (x.load_w + s.overhead_w - x.pv_w) / 4000
        if need is None:
            unknown = day  # the plan ends before the sun after this evening
        if net < 0:
            # Sun after this hour fills the battery again, but a short sunny moment does not make up for the whole need
            need = max(0.0, (need or 0.0) + net * s.charge_efficiency * s.sun_trust_percent / 100)
        elif need is not None:
            need += net / s.discharge_efficiency
    return out[::-1]


def _sun_later(slots: list, s: Settings) -> list[float]:
    """Battery level in % that the sun of the same day still adds after each quarter hour, counted carefully."""
    out, day, total = [], None, 0.0
    for x in reversed(slots):
        if x.start.date() != day:
            day, total = x.start.date(), 0.0
        out.append(total)
        surplus = min(max(0.0, x.pv_w - x.load_w - s.overhead_w), s.max_battery_current * s.battery_voltage)
        total += _percent(surplus / 4000 * s.charge_efficiency * s.sun_trust_percent / 100, s)
    return out[::-1]
