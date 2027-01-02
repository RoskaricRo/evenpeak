"""Prices and grid limits by local time. Needs no internet."""
from __future__ import annotations

from datetime import datetime

from .network import energy_price, high_season
from .prices import choose
from .settings import Settings


def energy(when: datetime, s: Settings) -> float:
    """Energy alone in cents per kWh, VAT included. `when` is local time."""
    now = choose(s.prices, when.date())
    return now.at(when)[0] * (1 + now.vat_percent / 100)


def price(when: datetime, s: Settings) -> float:
    """What one more kWh from the grid costs: energy, network energy and fees. The power charge is separate."""
    return energy(when, s) + energy_price(when, s)


def export_price(when: datetime, s: Settings) -> float:
    """What one kWh sent to the grid earns, in cents."""
    return choose(s.prices, when.date()).at(when)[1]


def grid_limit(when: datetime, s: Settings) -> float:
    return s.limit_weekend_w if when.weekday() >= 5 else s.limit_weekday_w


def battery_floor(when: datetime, s: Settings) -> float:
    """Lowest battery level for normal use. In winter a reserve stays for peaks nobody can foresee."""
    if s.power_charge and high_season(when.month):
        return max(s.min_soc, s.winter_reserve_soc)
    return s.min_soc


def grid_charge_allowed(when: datetime, s: Settings) -> bool:
    """Never in the dearest hours of the price list."""
    now = choose(s.prices, when.date())
    all_day = [t[1] for t in now.times]
    return now.at(when)[0] < max(all_day) or max(all_day) == min(all_day)
