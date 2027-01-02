"""Simulated battery and inverter.

It follows the four settings Copilot also uses: grid limit, slot battery %, slot grid charging
and grid charging current. The inverter's fast peak shaving is part of the model.
"""
from __future__ import annotations

from dataclasses import dataclass

from .settings import Settings


@dataclass(frozen=True)
class Command:
    """What the planner would set. Writing it is the job of control.py and writer.py."""

    grid_limit_w: float
    target_soc: float
    grid_charge: bool
    grid_charge_current: float
    sell_w: float = 0.0  # from the battery to the grid, down to target_soc
    store_solar: bool = True  # False: solar that the house does not need is sold, and the battery waits


@dataclass(frozen=True)
class Result:
    soc: float
    grid_w: float  # positive = import
    battery_w: float  # positive = discharge, as on the Deye
    unused_solar_w: float  # what goes to the grid, not part of grid_w: solar that is left over, and what the battery sells


def step(soc: float, load_w: float, pv_w: float, cmd: Command, seconds: float, s: Settings) -> Result:
    hours = seconds / 3600
    if hours <= 0:
        return Result(soc, load_w - pv_w, 0.0, 0.0)
    limit = max(0.0, cmd.grid_limit_w - s.limit_margin_w)
    net = load_w + s.overhead_w - pv_w  # what the house needs after solar

    room_w = max(0.0, 100 - soc) / 100 * s.capacity_kwh * 1000 / s.charge_efficiency / hours
    max_battery_w = s.max_battery_current * s.battery_voltage

    def available(floor: float) -> float:
        stored = max(0.0, soc - floor) / 100 * s.capacity_kwh * 1000
        return min(max_battery_w, stored * s.discharge_efficiency / hours)

    charge = discharge = unused = 0.0
    if net < 0:  # more solar than the house needs
        charge = min(-net, room_w, max_battery_w) if cmd.store_solar else 0.0
        unused = -net - charge
        need = 0.0
    else:
        need = net
        # With the slot battery % at or above the present level, the battery is held.
        discharge = min(need, available(max(cmd.target_soc, s.min_soc)))
        # Peak shaving: above the limit the battery helps even when held.
        if need - discharge > limit:
            discharge = min(need, max(discharge, min(need - limit, available(s.min_soc))))
        need -= discharge

    if cmd.sell_w and charge == 0 and need == 0:  # only when the grid gives nothing
        more = min(cmd.sell_w, s.max_export_w - unused, available(max(cmd.target_soc, s.min_soc)) - discharge)
        if more > 0:
            discharge += more
            unused += more

    grid_charge = 0.0
    if cmd.grid_charge and discharge == 0 and soc < cmd.target_soc:
        to_target = (cmd.target_soc - soc) / 100 * s.capacity_kwh * 1000 / s.charge_efficiency / hours
        grid_charge = max(
            0.0,
            min(
                # Seen in the log: battery power = current x voltage + solar, the house runs on the grid
                cmd.grid_charge_current * s.battery_voltage + min(pv_w, load_w),
                limit - need,
                to_target - charge,
                room_w - charge,
                max_battery_w - charge,
            ),
        )
    charge += grid_charge
    if charge == 0 and discharge == 0:
        need += s.held_overhead_w
    stored_kwh = (charge * s.charge_efficiency - discharge / s.discharge_efficiency) * hours / 1000
    new_soc = min(100.0, max(0.0, soc + stored_kwh / s.capacity_kwh * 100))
    return Result(new_soc, need + grid_charge, discharge - charge, unused)
