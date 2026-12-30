"""Washing machine and dryer, from the power sensors of their plugs. Only reads; the plugs are never switched."""
from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean, median

from .settings import Settings

ON_W = 25  # below this the machine only waits, or turns the laundry now and then
FIVE = timedelta(minutes=5)
PAUSE = timedelta(minutes=15)  # a longer pause ends the run
KEEP_RUNS = 20
SHORTEST = 15  # minutes
LEAST_KWH = 0.1
QUARTER = timedelta(minutes=15)


def find_runs(rows: list[tuple[datetime, float]], now: datetime) -> tuple[list[dict], datetime | None]:
    """Runs in 5-minute averages, and the start of a run that is not over yet. Runs with missing data are left out."""
    groups: list[list[tuple[datetime, float]]] = []
    broken: set[int] = set()
    before = None
    for at, watts in rows:
        hole = before is not None and at - before > 2 * FIVE
        before = at
        if watts < ON_W:
            if hole and groups:
                broken.add(len(groups) - 1)
            continue
        if groups and at - groups[-1][-1][0] <= PAUSE + FIVE:
            groups[-1].append((at, watts))
        else:
            groups.append([(at, watts)])
        if hole:
            broken.add(len(groups) - 1)
    if rows and groups and groups[0][0][0] == rows[0][0]:
        broken.add(0)  # it may have begun earlier
    ongoing, runs = None, []
    for i, group in enumerate(groups):
        start, end = group[0][0], group[-1][0] + FIVE
        if now - end <= PAUSE:
            ongoing = start
            continue
        minutes = round((end - start).total_seconds() / 60)
        kwh = sum(w for _, w in group) / 12000
        if i in broken or minutes < SHORTEST or kwh < LEAST_KWH:
            continue
        profile = [0.0] * -(-minutes // 15)
        for at, watts in group:
            profile[int((at - start) / QUARTER)] += watts / 3
        runs.append({"start": start.isoformat(), "minutes": minutes, "kwh": round(kwh, 3), "profile": [round(w) for w in profile]})
    return runs, ongoing


class Machine:
    def __init__(self, sensor: str, runs: list[dict] | None = None) -> None:
        self.sensor = sensor
        self.runs = runs or []
        self.samples: list[tuple[datetime, float]] = []  # the last 45 minutes
        self.since: datetime | None = None  # start of the present run

    def learn(self, rows: list[tuple[datetime, float]], now: datetime) -> None:
        runs, ongoing = find_runs(rows, now)
        known = {r["start"]: r for r in self.runs}
        known.update({r["start"]: r for r in runs})
        self.runs = [known[k] for k in sorted(known, key=datetime.fromisoformat)][-KEEP_RUNS:]
        if ongoing and self.since:
            self.since = min(self.since, ongoing)  # Home Assistant restarted during the run

    def sample(self, now: datetime, watts: float | None) -> None:
        self.samples = [(t, w) for t, w in self.samples if now - t <= timedelta(minutes=45)]
        if watts is not None:
            self.samples.append((now, max(0.0, watts)))
        recent = [(t, w) for t, w in self.samples if now - t <= timedelta(minutes=10)]
        on = [t for t, w in recent if w >= ON_W]
        if not recent or (self.since and mean(w for _, w in recent) < ON_W):
            self.since = None
        elif self.since is None and len(on) >= 2 and recent[-1][1] >= ON_W:
            self.since = on[0]

    def average(self, start: datetime, end: datetime) -> float:
        values = [w for t, w in self.samples if start <= t < end]
        return mean(values) if values else 0.0

    def typical(self) -> dict | None:
        """A usual run, from the last ten. The course is on the careful side: four of five runs stay below it."""
        runs = self.runs[-10:]
        if not runs:
            return None
        profile = []
        for k in range(max(len(r["profile"]) for r in runs)):
            values = sorted(r["profile"][k] if k < len(r["profile"]) else 0 for r in runs)
            profile.append(float(values[round(0.8 * (len(values) - 1))]))
        while len(profile) > 1 and profile[-1] < ON_W:
            profile.pop()
        return {"minutes": round(median(r["minutes"] for r in runs)), "kwh": round(mean(r["kwh"] for r in runs), 2),
                "profile": profile, "runs": len(self.runs)}

    def ends(self, now: datetime) -> datetime | None:
        """When the present run should be over, if earlier runs are known and it is not already late."""
        usual = self.typical()
        if not self.since or not usual:
            return None
        end = self.since + timedelta(minutes=usual["minutes"])
        return end if end > now else None

    def remaining(self, now: datetime, s: Settings) -> list[float]:
        """Watts for each quarter hour that the present run still takes."""
        if not self.since:
            return []
        usual = self.typical()
        rest = (usual["profile"] if usual else guess(s))[int((now - self.since) / QUARTER):]
        return rest or [self.average(now - QUARTER, now + QUARTER)]


def guess(s: Settings) -> list[float]:
    """The course of a run that was never measured: it heats first."""
    left, out = s.laundry_kwh * 1000, []
    for _ in range(max(1, round(s.laundry_hours * 4))):
        watts = min(s.laundry_power_w, left * 4)
        left -= watts / 4
        out.append(watts)
    return out
