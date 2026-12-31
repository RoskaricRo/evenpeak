"""Counts problems on the way to the inverter, and says which of them are worth a notification.

Evenpeak sees only that readings stay away and that its own writes fail. The exact Modbus errors come from the
proxy pysolarmanproxy-write, when its status page is set.
"""
from __future__ import annotations

from datetime import datetime, timedelta

KINDS = ("gaps", "gap_minutes", "write_errors", "foreign", "proxy_failed_tries", "proxy_read_errors", "proxy_write_errors", "proxy_refused")
# What the proxy calls them
FROM_PROXY = {
    "failed_tries": "proxy_failed_tries", "read_errors": "proxy_read_errors", "write_errors": "proxy_write_errors", "writes_refused": "proxy_refused",
}
LATE = timedelta(minutes=6)  # Solarman reads every few seconds to minutes, so after this a reading is missing
START = timedelta(minutes=10)  # Home Assistant and Solarman need some time after a restart
LONG = timedelta(minutes=20)  # a gap this long is a major problem
HOUR = timedelta(hours=1)
MANY = {"gaps": 6, "proxy_read_errors": 30, "proxy_write_errors": 3}  # in one hour
WORDS = {"gaps": "gaps in the readings", "proxy_read_errors": "read errors in the proxy", "proxy_write_errors": "write errors in the proxy"}


def _apart(later: datetime, earlier: datetime) -> timedelta:
    """Real time, also in the night when the clocks change."""
    return timedelta(seconds=later.timestamp() - earlier.timestamp())


class Health:
    def __init__(
        self, since: str | None = None, day: str = "", today: dict | None = None, total: dict | None = None,
        recent: list | None = None, last: dict | None = None, proxy: dict | None = None,
    ) -> None:
        self.since = since  # counting began
        self.day = day
        self.today: dict[str, float] = today or {}
        self.total: dict[str, float] = total or {}
        self.recent: list[list] = recent or []  # [time, kind, number] of the last hour
        self.last: dict[str, str] = last or {}  # kind: time
        self.proxy: dict = proxy or {}  # its counters when they were read last
        self.gap: datetime | None = None  # the last good reading, while there is a gap
        self.good: datetime | None = None
        self.begun: datetime | None = None  # the first look after a start
        self.answers: bool | None = None  # the status page of the proxy

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("since", "day", "today", "total", "recent", "last", "proxy")}

    def _date(self, now: datetime) -> None:
        self.since = self.since or now.isoformat()
        if self.day != now.date().isoformat():
            self.day, self.today = now.date().isoformat(), {}
        self.recent = [r for r in self.recent if _apart(now, datetime.fromisoformat(r[0])) < HOUR]

    def add(self, now: datetime, kind: str, number: float = 1) -> None:
        self._date(now)
        if number <= 0:
            return
        self.today[kind] = self.today.get(kind, 0) + number
        self.total[kind] = self.total.get(kind, 0) + number
        if kind != "gap_minutes":
            self.last[kind] = now.isoformat(timespec="seconds")
        if kind in MANY:
            self.recent.append([now.isoformat(), kind, number])

    def reading(self, now: datetime, newest: datetime | None) -> None:
        """Once a minute. `newest` is when the sensors reported last, or None when one of them has no value."""
        self._date(now)
        if newest is not None and _apart(now, newest) <= LATE:
            self.good, self.gap = now, None
            return
        self.begun = self.begun or now
        if self.good is None:
            if _apart(now, self.begun) < START:
                return
            self.good = self.begun
        if self.gap is None:
            if newest is None and _apart(now, self.good) < timedelta(minutes=2):  # one minute without a value is normal
                return
            self.gap = min(self.good, newest or self.good)
            self.add(now, "gaps")
            self.add(now, "gap_minutes", round(_apart(now, self.gap).total_seconds() / 60))
        else:
            self.add(now, "gap_minutes", 1)

    def from_proxy(self, now: datetime, status: dict | None) -> None:
        """The proxy counts from its own start. Only what is new since the last time is added."""
        self._date(now)
        try:
            new = {k: int(status[k]) for k in ("started", *FROM_PROXY)}
        except (KeyError, TypeError, ValueError):
            self.answers = False
            return
        self.answers = True
        old = self.proxy
        self.proxy = new
        if not old:
            return  # the first time: earlier errors have no known day
        same = old.get("started") == new["started"]
        for theirs, ours in FROM_PROXY.items():
            self.add(now, ours, new[theirs] - (old.get(theirs, 0) if same else 0))

    def major(self, now: datetime) -> str:
        """A sentence when something needs a person, otherwise "". """
        if self.gap and _apart(now, self.gap) >= LONG:
            return f"There are no readings from the inverter since {self.gap:%H:%M}."
        for kind, most in MANY.items():
            number = sum(r[2] for r in self.recent if r[1] == kind and _apart(now, datetime.fromisoformat(r[0])) < HOUR)
            if number >= most:
                return f"There were {number:.0f} {WORDS[kind]} in the last hour."
        return ""

    def report(self, now: datetime, proxy: bool) -> dict:
        self._date(now)
        major = self.major(now)
        return {
            "state": "major" if major else "minor" if self.gap or any(v for k, v in self.today.items() if k != "proxy_failed_tries") else "ok",
            "major": major, "gap_since": self.gap.isoformat() if self.gap else None, "since": self.since,
            "today": {k: self.today.get(k, 0) for k in KINDS}, "total": {k: self.total.get(k, 0) for k in KINDS},
            "last": self.last, "proxy": self.answers if proxy else None,
        }
