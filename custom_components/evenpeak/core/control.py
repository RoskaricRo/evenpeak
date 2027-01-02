"""Decides what to write to the inverter, and when to stop. Nothing in this file writes anything."""
from __future__ import annotations

from datetime import datetime, timedelta
from math import ceil

from .settings import Settings
from .tariff import grid_limit

LOWEST_LIMIT_W = 1000
GRACE = timedelta(minutes=7)  # Solarman reads the settings every 5 minutes; until then it shows what was written
MOST_WRITES = 600  # in one day. Replaying a real January needed about 150, and 383 on the busiest day
FAR = 15  # %. The battery can't lose or gain more in a quarter hour
NEAR = 5  # %. A level is written in steps of this size, not again for each percent
CHARGE, KEEP = "Grid", "Disabled"
NAMES = {
    "limit": "Grid Peak shaving", "level": "Program 1-6 SOC", "charging": "Program 1-6 Charging",
    "current": "Battery Grid Charging Current",
}


STEPS = (  # the first days: a person presses Next step when the one before worked
    ("only the grid limit", ("limit",)),
    ("the grid limit and the battery level", ("limit", "level")),
    ("all four settings, also charging from the grid", tuple(NAMES)),
)


def _stay(level: float, have: float) -> int:
    """The level that the inverter has when it is near enough, else the next full step."""
    return int(have) if level <= have <= level + NEAR else int(min(100, ceil(level / NEAR) * NEAR))


def wanted(plan, soc: float, have: dict, s: Settings) -> dict:
    """The four settings for this quarter hour, always inside the user's limits.

    `have` is what the inverter has now. `plan` is the first quarter hour of the plan.
    """
    top = grid_limit(datetime.fromisoformat(plan.start), s)
    out = {
        "limit": int(max(LOWEST_LIMIT_W, min(top, plan.grid_limit_w)) // 10 * 10),
        "level": int(min(100, max(ceil(s.min_soc), ceil(plan.target_soc - 0.01)))),
        "charging": CHARGE if plan.grid_charge else KEEP,
        "current": have["current"],  # means nothing while the grid does not charge, so it is left alone
    }
    if plan.action == "hold":
        # At or above the battery's own level it is held, so a little more is the same
        out["level"] = _stay(max(out["level"], ceil(soc)), have["level"])
    elif plan.action == "use" and have["charging"] == KEEP and s.min_soc <= have["level"] and soc > max(have["level"], out["level"]) + FAR:
        out["level"] = int(have["level"])  # far away, so it changes nothing in the next quarter hour
    if plan.grid_charge:
        if plan.alert:
            out["level"] = 100
        elif not plan.manual:  # the current decides how much is charged, and the next plan says when to stop
            far = have["charging"] == CHARGE and min(have["level"], out["level"]) >= soc + FAR
            out["level"] = int(have["level"]) if far else _stay(out["level"], have["level"])
        out["current"] = int(min(s.max_grid_charge_current, max(1, plan.grid_charge_current)))
    return out


def resting(now: datetime, s: Settings) -> dict:
    """Settings that are safe to leave behind: the battery supplies the house, and the grid does not charge."""
    return {"limit": int(grid_limit(now, s)), "level": ceil(s.min_soc), "charging": KEEP}


def steps(have: dict, want: dict) -> list[tuple[str, object, object]]:
    """What to write, in a safe order: charging is stopped first and started last."""
    order = ("limit", "current", "level", "charging")
    if want["charging"] != CHARGE:
        order = order[::-1]
    return [(k, have.get(k), want[k]) for k in order if k in want and have.get(k) != want[k]]


class Watch:
    """Remembers what was written, and sees when the inverter has something else."""

    def __init__(self, expected: dict | None = None, wrote: str | None = None, paused: str = "", day: str = "", count: int = 0, step: int = 1) -> None:
        self.expected: dict = expected or {}
        self.wrote = wrote
        self.paused = paused  # why nothing is written until a person says so
        self.day, self.count = day, count
        self.step = min(len(STEPS), max(1, step))  # of the first days

    def note(self, now: datetime, key: str, value) -> None:
        self.expected[key] = value
        self.wrote = now.isoformat()

    def allow(self, now: datetime, number: int) -> bool:
        day = now.date().isoformat()
        self.day, self.count = day, (self.count if day == self.day else 0) + number
        return self.count <= MOST_WRITES

    def check(self, now: datetime, have: dict) -> str:
        """Pauses when a value is not the one we wrote. Two controllers on one inverter must never happen."""
        if self.paused or not self.wrote or now - datetime.fromisoformat(self.wrote) < GRACE:
            return self.paused
        for key, value in self.expected.items():
            if key in have and have[key] != value:
                self.paused = (
                    f"{NAMES[key]} is {have[key]}, but {value} was written. Another program (for example Deye Copilot) "
                    "or a person changed it, or the inverter did not accept it"
                )
                break
        return self.paused

    def resume(self) -> None:
        self.paused, self.expected, self.wrote, self.count = "", {}, None, 0

    def as_dict(self) -> dict:
        return {"expected": self.expected, "wrote": self.wrote, "paused": self.paused, "day": self.day, "count": self.count, "step": self.step}
