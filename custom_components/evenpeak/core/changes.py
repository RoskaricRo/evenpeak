"""Finds changes in the inverter's settings by comparing each value with the one before."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

KEEP = 300
GAP = timedelta(minutes=15)  # after a longer pause, the time of a change is not known
MEASURED = re.compile(r"power factor", re.I)  # listed as a setting by Solarman, but moves by itself every few minutes
# With mode: control nobody else should touch these, because the plan depends on them. The four settings that Evenpeak
# writes itself are watched in control.py.
IMPORTANT = re.compile(
    r"(grid peak shaving|battery grid charging|time of use|work mode|energy pattern|export surplus|solar sell|solar export).*"
    r"|battery (max|shutdown|low|restart|capacity|operation|discharging|charging).*|program .* (time|power|voltage|mode)", re.I)
OWN = re.compile(r"(grid peak shaving|battery grid charging current|program .* (soc|charging))", re.I)
PROGRAM = re.compile(r"^Program ([1-6]) (.+)$")


def _plain(value: str) -> str:
    """6000 and 6000.0 are the same setting."""
    try:
        return f"{float(value):g}"
    except ValueError:
        return value


def _join(found: list[tuple[str, str, str, str]]) -> list[tuple[str, str, str, str]]:
    """The six time programs usually change together. One line is enough for them."""
    out: dict[tuple, list[str]] = {}
    for name, old, new, unit in found:
        m = PROGRAM.match(name)
        out.setdefault((m[2] if m else name, old, new, unit, bool(m)), []).append(m[1] if m else "")
    lines = []
    for (name, old, new, unit, program), numbers in out.items():
        if program:
            numbers.sort()
            joined = f"{numbers[0]}-{numbers[-1]}" if len(numbers) == 6 else ", ".join(numbers)
            name = f"Program {joined} {name}"
        lines.append((name, old, new, unit))
    return lines


def important(item: dict) -> bool:
    """A change that somebody else made and that matters to the plan. A switch may have the name of a number we write."""
    if OWN.fullmatch(item["setting"]) and item["new"] not in ("on", "off"):
        return False
    return bool(IMPORTANT.fullmatch(item["setting"]))


class Changes:
    def __init__(self, known: dict | None = None, items: list | None = None, checked: str | None = None) -> None:
        self.known: dict[str, str] = known or {}  # entity id -> last value
        self.items: list[dict] = [x for x in items or [] if not MEASURED.search(x["setting"])]
        self.checked = checked

    def check(self, now: datetime, settings: dict[str, tuple[str, str, str]], situation: dict) -> list[dict]:
        """`settings` holds id -> (name, value, unit), only for settings that have a value now. Returns the new changes."""
        found = []
        settings = {k: v for k, v in settings.items() if not MEASURED.search(v[0])}
        for key, (name, value, unit) in settings.items():
            value, old = _plain(value), self.known.get(key)
            if old is not None and old != value:
                found.append((name, old, value, unit))
            self.known[key] = value
        late = bool(self.checked) and now - datetime.fromisoformat(self.checked) > GAP
        if settings:
            self.checked = now.isoformat()
        new = [
            {"time": now.isoformat(timespec="seconds"), "setting": name, "old": old, "new": value, "unit": unit,
             "time_unknown": late, **situation}
            for name, old, value, unit in _join(found)
        ]
        self.items = (self.items + new)[-KEEP:]
        return new

    def as_dict(self) -> dict:
        return {"known": self.known, "items": self.items, "checked": self.checked}
