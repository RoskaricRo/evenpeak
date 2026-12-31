"""After each quarter hour: did everything do what it should? If not, where did it go wrong?

Four places, in this order, because a fault in one of them makes the next ones meaningless:
readings (the data is missing or wrong), writing (the setting never reached the inverter), inverter (the setting was
there, but the battery did something else) and plan (everything obeyed, but the forecast was wrong).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean

from .battery import Command, step
from .control import CHARGE, GRACE, KEEP, NAMES
from .settings import Settings

PLACES = ("readings", "writing", "inverter", "plan")
MINUTE = ("time", "soc", "load_w", "solar_w", "grid_w", "battery_w", "simulated_soc", "limit", "level", "charging", "current", "max_charge")
SET = ("limit", "level", "charging", "current", "max_charge")
FEWEST = 10  # minutes; with fewer, for example after a restart, nothing is said
SETTLED = 5  # minutes with the same settings that are needed to judge the inverter
OFF_W = 1000  # the four powers do not add up
ABOVE_W = 300  # the grid is over the limit that is set
BATTERY_W, BATTERY_PART = 500, 0.25  # how far the battery may be from what the settings ask for
MISS_W = 1000  # house use less solar, against the plan
FULL = 95  # %; above this a battery takes less by itself


@dataclass
class Situation:
    """What the check needs to know beside the minutes."""

    controls: bool  # mode: control
    stopped: str = ""  # why nothing is written now
    written: dict | None = None  # the settings we wrote last
    wrote: datetime | None = None
    switches: str = ""  # why the settings can't work now, for example Time of Use is off
    plan: object | None = None  # the plan for this quarter hour, made at its start


def kw(watts: float) -> str:
    return f"{abs(watts) / 1000:.1f} kW"


def _does(battery_w: float, past: bool = False) -> str:
    if abs(battery_w) < 150:
        return "rested" if past else "rest"
    word = ("gave" if past else "give") if battery_w > 0 else ("charged with" if past else "charge with")
    return f"{word} {kw(battery_w)}"


def _readings(rows: list[dict]) -> tuple[str, list[dict]]:
    good = [r for r in rows if None not in (r["soc"], r["load_w"], r["solar_w"], r["grid_w"], r["battery_w"])]
    if len(good) < 0.7 * len(rows):
        return f"{len(rows) - len(good)} of {len(rows)} readings are missing", good
    off = fmean(r["grid_w"] + r["solar_w"] + r["battery_w"] - r["load_w"] for r in good)
    return (f"The readings do not add up by {kw(off)}" if abs(off) > OFF_W else ""), good


def _writing(rows: list[dict], now: datetime, s: Situation) -> str | None:
    """None: nothing to check."""
    if not s.controls:
        return None
    if s.stopped:
        return f"Nothing was written. {s.stopped}"
    if not s.written or not s.wrote or now - s.wrote < GRACE:
        return None
    last = rows[-1]
    for key, value in s.written.items():
        if last.get(key) is not None and last[key] != value:
            return f"{NAMES[key]} is {last[key]}, but {value} was written"
    return ""


def _settled(rows: list[dict]) -> list[dict]:
    """The minutes since the settings changed last."""
    first = 0
    for i in range(1, len(rows)):
        if any(rows[i][k] != rows[i - 1][k] for k in SET):
            first = i
    return rows[first:]


def _inverter(rows: list[dict], s: Situation, c: Settings) -> tuple[str | None, str, tuple | None]:
    """Compares the battery with the battery model, which gets the settings that the inverter really has.

    Returns the fault (None: not checked), why it was not checked, and what the battery should have done.
    """
    if s.switches:
        return None, s.switches, None
    rows = _settled(rows)
    if len(rows) < SETTLED:
        return None, "The settings were changed just before", None
    r = rows[-1]
    if None in (r["limit"], r["level"], r["charging"], r["current"]) or isinstance(r["level"], str) or r["charging"] not in (CHARGE, KEEP):
        return None, "The settings are not known, or the six programs are different", None
    command = Command(float(r["limit"]), float(r["level"]), r["charging"] == CHARGE, float(r["current"]))
    most = None if r["max_charge"] is None else float(r["max_charge"]) * c.battery_voltage
    low, high = [], []
    for m in rows:
        # The battery level is a whole number, so at the edge both answers are right
        out = [step(min(100, max(0, m["soc"] + d)), m["load_w"], m["solar_w"], command, 60, c).battery_w for d in (-1, 0, 1)]
        if most is not None:
            out = [max(w, -most) for w in out]
        if m["soc"] >= FULL:
            out.append(max(0.0, *out) if min(out) >= 0 else 0.0)
        low.append(min(out))
        high.append(max(out))
    low, high = fmean(low), fmean(high)
    real, grid = fmean(m["battery_w"] for m in rows), fmean(m["grid_w"] for m in rows)
    should = (round(low), round(high))
    if grid > command.grid_limit_w + ABOVE_W and rows[-1]["soc"] > c.min_soc + 1:
        return f"The grid gave {kw(grid)}, more than the limit of {kw(command.grid_limit_w)} that is set in the inverter", "", should
    if max(low - real, real - high) > max(BATTERY_W, BATTERY_PART * max(abs(low), abs(high))):
        near = low if real < low else high
        return f"With its settings the battery should {_does(near)}, but it {_does(real, True)}", "", should
    return "", "", should


def _plan(rows: list[dict], plan) -> str | None:
    if plan is None:
        return None
    load, sun = fmean(r["load_w"] for r in rows), fmean(r["solar_w"] for r in rows)
    house, solar = load - plan.load_w, plan.pv_w - sun
    if abs(house + solar) <= MISS_W:
        return ""
    if abs(house) >= abs(solar):
        return f"The house took {kw(load)}, but the plan expected {kw(plan.load_w)}"
    return f"The sun gave {kw(sun)}, but the plan expected {kw(plan.pv_w)}"


def check(start: datetime, rows: list[dict], s: Situation, c: Settings) -> dict | None:
    """One line for the quarter hour that began at `start`. None when too little of it was seen."""
    if len(rows) < FEWEST:
        return None
    found: dict[str, str | None] = dict.fromkeys(PLACES)
    skipped, should = "", None
    found["readings"], good = _readings(rows)
    if not found["readings"]:
        found["writing"] = _writing(rows, start + timedelta(minutes=15), s)
        found["inverter"], skipped, should = _inverter(good, s, c)
        found["plan"] = _plan(good, s.plan)
    place = next((p for p in PLACES if found[p]), "ok")
    average = {k: round(fmean(r[k] for r in good)) if good else None for k in ("load_w", "solar_w", "grid_w", "battery_w")}
    return {
        "time": start.isoformat(timespec="seconds"), "where": place, "what": found.get(place) or "",
        **{p: "not checked" if found[p] is None else found[p] or "ok" for p in PLACES}, "why_inverter_not_checked": skipped,
        "battery_should_from_w": should and should[0], "battery_should_to_w": should and should[1], **average,
        "battery_level": good[-1]["soc"] if good else None, **{f"set_{k}": rows[-1][k] for k in SET},
        "plan_action": s.plan.action if s.plan else None, "plan_load_w": s.plan and round(s.plan.load_w), "plan_solar_w": s.plan and round(s.plan.pv_w),
    }
