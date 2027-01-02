"""Finds out in time that the battery will be too low when the expensive hours begin."""
from __future__ import annotations

from datetime import datetime, timedelta

from .battery import Command, step
from .planner import SECONDS, SLOT, PlanSlot, Slot
from .settings import Settings
from .tariff import battery_floor, grid_charge_allowed, grid_limit

MISSING = 5.0  # % of the battery; less is not worth a message
GONE = 2.0  # a message stays until less than this is missing


def shortage(soc: float, slots: list[Slot], plan: list[PlanSlot], s: Settings, now: datetime, warned: bool = False) -> dict | None:
    """Compares the level at the start of the next expensive hours with what the house needs in them.

    `best` is the level with charging at full power from now on. When that is too low as well, time is the problem.
    Otherwise the plan could charge more, but the higher grid power would cost more than it saves.
    """
    dear = [not grid_charge_allowed(x.start, s) for x in slots]
    first = next((i for i in range(1, len(dear)) if dear[i] and not dear[i - 1]), None)
    if first is None or first >= len(plan):
        return None
    last = next((i for i in range(first, len(dear)) if not dear[i]), len(dear))
    if any(x.alert for x in slots[:last]):  # the battery is filled for the weather anyway
        return None

    kwh = s.capacity_kwh / 100
    need = 0.0  # backwards, so that sunshine helps only the hours after it
    for x in reversed(slots[first:last]):
        net = x.load_w + s.overhead_w - x.pv_w
        # above the grid limit or not, in these hours the battery should carry the house
        need = max(0.0, need + (net / 4000 / s.discharge_efficiency if net > 0 else net / 4000 * s.charge_efficiency) / kwh)
    needed = min(100.0, battery_floor(slots[first].start, s) + need)

    best = soc
    for i, x in enumerate(slots[:first]):
        seconds = SECONDS if i else max(1.0, (x.start + SLOT - now).total_seconds())
        full = Command(grid_limit(x.start, s), 100.0, True, s.max_grid_charge_current)
        best = step(best, x.load_w, x.pv_w, full, seconds, s).soc
    reached = min(best, plan[first - 1].soc)
    if needed - reached <= (GONE if warned else MISSING):
        return None
    return {
        "at": slots[first].start.isoformat(), "until": (slots[last - 1].start + timedelta(minutes=15)).isoformat(),
        "needed": round(needed), "reached": round(reached), "best": round(best),
        "late": needed - best > (GONE if warned else MISSING),
    }


def sentence(x: dict, real: bool) -> str:
    """`real` is False while the battery is only simulated."""
    text = (
        f"The {'' if real else 'simulated '}battery will have about {x['reached']} % at {x['at'][11:16]}, "
        f"but the expensive hours until {x['until'][11:16]} need about {x['needed']} %. "
    )
    if not x["late"]:
        return text + "Charging more would cost more than it saves, because the network power charge would go up."
    text += f"There is not enough time: also with full charging power it reaches only {x['best']} %. "
    return text + (
        "It helps to switch something big off, or to use it later." if real
        else "This is only our plan, not your real battery, so you don't need to do anything."
    )
