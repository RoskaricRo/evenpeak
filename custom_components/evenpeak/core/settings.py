"""All numbers the planner uses, with where each one comes from."""
from __future__ import annotations

from dataclasses import dataclass, field, fields

from .prices import EXAMPLE, PriceList, compile_lists


@dataclass(frozen=True)
class Settings:
    # Battery. The two efficiencies were measured from a 54-hour winter log of the tested system:
    # charging took 0.216 kWh per 1 %, discharging gave 0.191 kWh per 1 %.
    capacity_kwh: float = 20.45
    charge_efficiency: float = 0.948
    discharge_efficiency: float = 0.936
    battery_voltage: float = 530.0
    max_battery_current: float = 20.0  # solar and grid together
    max_grid_charge_current: int = 10  # the highest value Copilot used
    overhead_w: float = 40.0  # inverter's own use, seen while the battery works
    held_overhead_w: float = 85.0  # extra grid use while the battery is held, from the same log

    # Grid limit that the inverter's own peak shaving holds
    limit_weekday_w: float = 6000.0
    limit_weekend_w: float = 6000.0
    limit_margin_w: float = 100.0  # the log shows the inverter regulating just under the limit

    # Battery floor
    min_soc: float = 21.0  # the value Copilot used
    winter_reserve_soc: float = 30.0  # November to February: below this, only to stay under the grid limit

    # What energy costs and earns, see prices.py. The example is a public Slovenian price list of 2026
    prices: tuple[PriceList, ...] = field(default_factory=lambda: compile_lists(EXAMPLE))
    max_export_w: float = 6200.0  # an example, set your own

    # Network power charge: billed on the highest 15-minute average of each time block in the month
    power_charge: bool = True
    connection_kw: float = 17.0  # an example, 3 x 25 A; it sets the lowest power that can be billed

    # Planning
    wear_cents_per_kwh: float = 1.0  # avoids cycling the battery for almost no gain
    spare_cents_per_kwh: float = 0.5  # small value of having extra energy at 21:00; fills the battery when midday is almost free
    load_safety_percent: float = 15.0  # plan for a little more use than the average
    default_load_w: float = 1000.0  # only until there is history

    # Selling in March to October. Off: the battery always takes the sun first, and never sells
    sell_evening: bool = False  # sell from the battery what the night does not need
    sell_sun_first: bool = False  # sell the sun while the price is good, and fill the battery later
    keep_for_night_percent: float = 5.0  # of the battery, kept on top of what the night is expected to need
    sun_trust_percent: float = 70.0  # how much of the expected sun must be enough to fill the battery later

    # Washing machine and dryer, only for the advice page. Careful guesses for one machine and one run
    laundry_hours: float = 2.0
    laundry_power_w: float = 2000.0  # while it heats
    laundry_kwh: float = 2.0

    @property
    def minimum_power_kw(self) -> float:
        """Lowest billed power for a three-phase connection up to 43 kW."""
        return max(2.8, 0.2 * self.connection_kw)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        known = {f.name: f.type for f in fields(cls)}
        out = {}
        for key, value in data.items():
            if key == "prices":
                out[key] = compile_lists(value)
            elif key in known and value is not None:
                out[key] = {"int": int, "bool": bool}.get(known[key], float)(value)
        return cls(**out)
