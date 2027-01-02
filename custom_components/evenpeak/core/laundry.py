"""When is it a good time to run the washing machine or the dryer? Advice only, made from the plan's own numbers.

Green: the price is about as low as it gets that day, or the sun gives more than the house needs, and two machines
fit under the grid limit. Yellow: a normal price, or room for one machine only. Red: a dear hour, or no room.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from statistics import median

from .battery import Command, step
from .machines import guess
from .settings import Settings
from .tariff import battery_floor, export_price, grid_limit, price

CHEAP = 1.0  # cents above the lowest price of the day that still count as cheap
DEAR = 2.5  # cents above the usual price of the day
SAME = 0.3  # cents: a smaller difference is no reason to prefer another time
DAYTIME = range(6, 21)  # hours that are suggested as the best time to start


@dataclass
class Hour:
    """One quarter hour ahead. `action` is what our plan does with the battery then."""

    start: datetime
    load_w: float
    pv_w: float
    action: str = "use"


def _ahead(soc: float, hours: list[Hour], s: Settings) -> list[tuple[float, float]]:
    """Battery level and left-over solar in each quarter hour, without the machines."""
    out = []
    for h in hours:
        floor = battery_floor(h.start, s)
        target = {"charge": 100.0, "hold": max(floor, soc)}.get(h.action, floor)
        cmd = Command(grid_limit(h.start, s), target, h.action == "charge", s.max_grid_charge_current)
        r = step(soc, h.load_w, h.pv_w, cmd, 900, s)
        soc = r.soc
        out.append((soc, r.unused_solar_w))
    return out


def advise(
    hours: list[Hour], soc: float | None, s: Settings, runs: dict[str, list[float]] | None = None,
    running: dict[str, int] | None = None,
) -> dict:
    """`hours` starts with the present quarter hour. `soc` is the real battery, or None when the inverter can't be read.

    `runs` holds the watts of a usual run of each machine, per quarter hour. `running` says for how many more
    quarter hours a machine is busy; its power is then already part of the house use in `hours`.
    """
    runs = runs or {"washer": guess(s), "dryer": guess(s)}
    running = running or {}
    length = max(len(r) for r in runs.values())
    ahead = _ahead(soc, hours, s) if soc is not None else []
    prices = [price(h.start, s) for h in hours]
    days: dict = {}
    for h, p in zip(hours, prices):
        days.setdefault(h.start.date(), []).append(p)
    # The first day may have begun long ago, so its prices are taken for all 24 hours
    first = hours[0].start
    days[first.date()] = [price(first.replace(hour=k, minute=0), s) for k in range(24)]
    both = [sum(r[k] for r in runs.values() if k < len(r)) for k in range(length)]
    energy = sum(both)  # only used as a weight

    def cost(i: int) -> float:
        """Cents per kWh for a run that starts here. Left-over solar only costs what selling it would bring."""
        total = 0.0
        for k, watts in enumerate(both):
            if watts:
                free = min(1.0, ahead[i + k][1] / watts) if ahead else 0.0
                total += watts * (free * export_price(hours[i + k].start, s) + (1 - free) * prices[i + k])
        return total / energy

    def fits(i: int, machines: list[list[float]]) -> bool:
        """True when the grid and the energy above the battery's reserve can carry these machines."""
        if not ahead or not machines:
            return True
        over, count = 0.0, max(len(r) for r in machines)
        for k in range(count):
            h = hours[i + k]
            need = h.load_w + s.overhead_w - h.pv_w + sum(r[k] for r in machines if k < len(r))
            over += max(0.0, need - (grid_limit(h.start, s) - s.limit_margin_w)) / 4000
        level = min(x[0] for x in ahead[i : i + count])
        left = max(0.0, level - battery_floor(hours[i].start, s)) / 100 * s.capacity_kwh * s.discharge_efficiency
        return over <= left

    starts = []
    for i in range(len(hours) - length + 1):
        day, c = days[hours[i].start.date()], cost(i)
        idle = [r for name, r in runs.items() if running.get(name, 0) <= i]  # machines that could be started then
        cheap, dear = c <= min(day) + CHEAP, c >= median(day) + DEAR
        one, two = all(fits(i, [r]) for r in idle), fits(i, idle)
        if cheap and two:
            sunny = sum(x[1] for x in ahead[i : i + length]) >= energy / 2 if ahead else False
            light, why = "green", "sun" if sunny else "cheap"
        elif dear or not one:
            light, why = "red", "dear" if dear else "full"
        else:
            light, why = "yellow", "busy" if cheap else "normal"
        starts.append((light, why, c))

    def until(i: int) -> int:
        """Last quarter hour of the same colour, without a break."""
        while i + 1 < len(starts) and starts[i + 1][0] == starts[i][0]:
            i += 1
        return i

    now = starts[0]
    out = {
        "light": now[0], "why": now[1], "until": hours[until(0)].start.isoformat(), "best": None, "saves_cents": 0.0,
        "price_only": soc is None, "running": sorted(running),
        "starts": [[h.start.isoformat(), x[0]] for h, x in zip(hours, starts)],
    }
    if now[0] != "green":
        usable = [i for i in range(1, len(starts)) if hours[i].start.hour in DAYTIME]
        for light in ("green", "yellow"):
            found = [i for i in usable if starts[i][0] == light]
            if light == "yellow":  # only worth waiting for when it is better than now
                found = [i for i in found if now[0] == "red" or starts[i][2] < now[2] - CHEAP]
                low = min((starts[i][2] for i in found), default=0)
                found = [i for i in found if starts[i][2] <= low + SAME]
            if found:
                last = found[0]
                while last + 1 in found:
                    last += 1
                out["best"] = {"from": hours[found[0]].start.isoformat(), "to": hours[last].start.isoformat(), "light": light}
                out["saves_cents"] = round((now[2] - starts[found[0]][2]) * energy / 4000, 1)
                break
    return out


NAMES = {"green": "zelena", "yellow": "rumena", "red": "rdeča"}
HEADS = {"green": "Kar na polno!", "yellow": "Lahko, a en stroj naenkrat", "red": "Raje še počakaj"}
REASONS = {
    "sun": "Sonce daje več elektrike, kot je hiša porabi.",
    "cheap": "Elektrika je zdaj poceni in hiša zmore oba stroja hkrati.",
    "normal": "Elektrika ima zdaj običajno ceno.",
    "busy": "Elektrika je poceni, a hiša je že precej obremenjena.",
    "dear": "Elektrika bo med pranjem draga.",
    "full": "Hiša je zdaj že zelo obremenjena.",
}


MACHINES = {"washer": "Pralni stroj", "dryer": "Sušilec"}


def words(advice: dict, now: datetime, ends: dict[str, datetime | None] | None = None) -> dict:
    """The advice in Slovenian: a headline, the reason, and what to do. `ends` says when running machines should be ready."""
    def clock(t: datetime) -> str:
        return f"{t.hour}:{t.minute:02d}"

    def day(t: datetime) -> str:
        return "danes" if t.date() == now.date() else "jutri"

    best = advice["best"]
    if advice["light"] == "green":
        end = datetime.fromisoformat(advice["until"])
        tip = f"Vklopiš lahko {'' if end.date() == now.date() else 'jutri '}do {clock(end)}." if end > now else "Vklopi zdaj."
    elif best:
        a, b = datetime.fromisoformat(best["from"]), datetime.fromisoformat(best["to"])
        when = f"{day(a)} ob {clock(a)}" if a == b else f"{day(a)} med {clock(a)} in {clock(b)}"
        tip = f"Najboljši čas za vklop: {when}."
    elif advice["light"] == "yellow":
        tip = "Boljšega časa danes in jutri ne pričakujemo."
    else:
        tip = "Dobrega časa danes in jutri še ne vidimo."
    saves = ""
    if advice["saves_cents"] >= 5:
        euro = f"{advice['saves_cents'] / 100:.2f}".replace(".", ",")
        saves = f"Po ceniku sta takrat pranje in sušenje skupaj približno {euro} € cenejša."
    reason = REASONS[advice["why"]]
    if advice["price_only"]:
        reason = {"cheap": "Elektrika je zdaj poceni."}.get(advice["why"], reason)
    head, busy = HEADS[advice["light"]], []
    for name in advice["running"]:
        end = (ends or {}).get(name)
        busy.append(f"{MACHINES[name]} dela" + (f", konča okoli {clock(end)}." if end else "."))
    if len(busy) == len(MACHINES):
        head, tip, saves = "Oba stroja že delata", "", ""
        reason = "Elektrika je zdaj poceni." if advice["why"] in ("sun", "cheap") else "Elektrika zdaj ni poceni." if advice["why"] == "dear" else ""
    elif busy and advice["light"] == "yellow":
        head = "Drugi stroj naj počaka"
    elif busy and advice["why"] == "cheap" and not advice["price_only"]:
        reason = "Elektrika je zdaj poceni in hiša zmore še drugi stroj."
    return {"name": NAMES[advice["light"]], "head": head, "reason": reason, "tip": tip, "saves": saves, "busy": busy}


def length_words(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def basis(usual: dict[str, dict | None], s: Settings) -> str:
    """What the advice is based on, for the small print."""
    parts = []
    for name, label in MACHINES.items():
        u = usual.get(name)
        minutes, kwh = (u["minutes"], u["kwh"]) if u else (round(s.laundry_hours * 60), s.laundry_kwh)
        number = f"{kwh:.1f}".replace(".", ",")
        parts.append(f"{label}: {'izmerjeno' if u else 'ocena'} {length_words(minutes)} in {number} kWh.")
    return " ".join(parts)
