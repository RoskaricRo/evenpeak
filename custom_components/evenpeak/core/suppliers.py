"""What would the same days have cost with the prices of another supplier?

Each finished day is calculated again with its real house use and sun, once for each supplier. Each one has its own
simulated battery and its own highest powers, because other prices need another plan. The plan knows the day beforehand,
and it does so for everybody, also for the present supplier. So the differences are fair, and the sums are a little too good.
"""
from __future__ import annotations

import hashlib
import json
from calendar import monthrange
from dataclasses import replace
from datetime import date, datetime, timedelta

from . import network
from .compare import Totals, fair_cost
from .market import Market
from .planner import SLOT, Slot, make_plan
from .prices import _keys, _number, choose, compile_lists, normal
from .settings import Settings

MOST = 8  # suppliers
KEEP_DAYS = 400
COMPLETE = 92  # of the 96 quarter hours
AHEAD = 48  # quarter hours of the same day again, so that the battery is not emptied at midnight
START = 50.0  # %, battery level before the first day
OWN = ""  # the name of the present supplier in the results
MARKET = {"sensor", "step_minutes", "import_extra", "export_extra", "vat_percent"}


def _market(value) -> dict:
    if isinstance(value, dict):
        value = {"step_minutes": 15, **value}
    _keys(value, MARKET, "market")
    if value["step_minutes"] not in (15, 60):
        raise ValueError("step_minutes must be 15 or 60")
    sensor = value["sensor"]
    if not isinstance(sensor, str) or not sensor.strip().startswith("sensor.") or sensor.count(".") != 1:
        raise ValueError("market needs a sensor with the prices")
    euro = " euro per kWh, for example 0.015"
    return {
        "sensor": sensor.strip(), "step_minutes": value["step_minutes"], "import_extra": _number(value["import_extra"], -2, 2, euro),
        "export_extra": None if value["export_extra"] is None else _number(value["export_extra"], -2, 2, euro),
        "vat_percent": _number(value["vat_percent"], 0, 100, " for vat_percent"),
    }


def check(value) -> list[dict]:
    """The suppliers as a person wrote them, or ValueError. A fee or an export price of None is not known yet."""
    if value in (None, "", []):
        return []
    if not isinstance(value, list):
        raise ValueError("must be a list, one part for each supplier")
    if len(value) > MOST:
        raise ValueError(f"at most {MOST} suppliers can be compared")
    out = []
    for one in value:
        if not isinstance(one, dict) or not isinstance(one.get("name"), str) or not one["name"].strip():
            raise ValueError("each supplier needs a name")
        name = one["name"].strip()[:60]
        if wrong := set(one) - {"name", "monthly_fee", "prices", "market"}:
            raise ValueError(f"{name}: {sorted(map(str, wrong))[0]} is not known")
        if name in [x["name"] for x in out]:
            raise ValueError(f"{name} is there twice")
        fee = one.get("monthly_fee", 0)
        if fee is not None and (isinstance(fee, bool) or not isinstance(fee, (int, float)) or not 0 <= fee <= 200):
            raise ValueError(f"{name}: monthly_fee must be between 0 and 200")
        try:
            if one.get("market") is not None and one.get("prices"):
                raise ValueError("write prices or market, not both")
            how = {"market": _market(one["market"])} if one.get("market") is not None else {"prices": normal(one.get("prices"), True)}
        except ValueError as err:
            raise ValueError(f"{name}: {err}") from None
        out.append({"name": name, "monthly_fee": None if fee is None else float(fee), **how})
    return out


def _mark(one: dict) -> str:
    return hashlib.sha1(json.dumps(one.get("market") or one["prices"], sort_keys=True).encode()).hexdigest()[:10]


def missing(one: dict) -> list[str]:
    """What a person still has to enter. Until then it counts as 0."""
    out = ["monthly fee"] if one["monthly_fee"] is None else []
    if one["market"]["export_extra"] is None if one.get("market") else any(t["export"] is None for p in one["prices"] for t in p["times"]):
        out.append("export price")
    return out


def _rows(slots: dict[int, list[float]]) -> list[tuple[float, float]] | None:
    """House use and sun of a whole day. A short gap gets the value before it."""
    if len(slots) < COMPLETE:
        return None
    last, out = next(iter(sorted(slots.items())))[1], []
    for i in range(96):
        last = slots.get(i, last)
        out.append((last[0], last[1]))
    return out


class Suppliers:
    def __init__(self, days: dict | None = None, market: Market | None = None) -> None:
        self.days: dict[str, dict[str, dict]] = days or {}  # name of the supplier -> day -> what it cost
        self.market = market or Market()

    def lists(self, one: dict, days: list[date]) -> tuple | None:
        """The prices of a supplier for these days, as the planner uses them. None: not known."""
        return self.market.lists(one["market"], days) if one.get("market") else compile_lists(one["prices"])

    def next_job(self, wanted: list[dict], history: dict, today: date) -> tuple | None:
        """The next day that must be calculated: (supplier, its prices, day, rows, battery level, highest powers of the month)."""
        for one in wanted:
            done, mark = self.days.get(one["name"], {}), _mark(one)
            for day in sorted(history):
                if day >= today.isoformat() or done.get(day, {}).get("mark") == mark:
                    continue
                if (rows := _rows(history[day])) is None:
                    continue
                when = date.fromisoformat(day)
                if one.get("market") and not self.market.complete(one["market"]["sensor"], when):
                    continue
                before = [d for d in sorted(done) if d < day]
                peaks: dict[int, float] = {}
                for d in before:
                    if d[:7] == day[:7]:
                        _higher(peaks, done[d]["peaks"])
                return one, self.lists(one, [when, when + timedelta(days=1)]), day, rows, done[before[-1]]["soc"] if before else START, peaks
        return None

    def remember(self, name: str, day: str, result: dict) -> None:
        kept = self.days.setdefault(name, {})
        kept[day] = result
        for old in sorted(kept)[:-KEEP_DAYS]:
            del kept[old]

    def months(self, wanted: list[dict], s: Settings) -> list[dict]:
        """For the page, newest first. Each supplier is compared on the days that it shares with the present supplier."""
        own, out = wanted[0], []
        mine = sorted(self.days.get(own["name"], {}))
        for month in sorted({d[:7] for d in mine}, reverse=True):
            days, rows = [d for d in mine if d[:7] == month], []
            for one in wanted:
                both = [d for d in days if d in self.days.get(one["name"], {})]
                if not both:
                    continue
                row, same = _Sum(one), _Sum(own)
                for d in both:
                    row.add(d, self.days[one["name"]][d])
                    same.add(d, self.days[own["name"]][d])
                row = row.result(s)
                row["difference"] = row["total"] - same.result(s)["total"]
                rows.append({"name": one["name"], "days": len(both), **{k: round(v, 2) for k, v in row.items()}})
            out.append({"month": month, "days": len(days), "rows": rows})
        return out

    def course(self, wanted: list[dict], s: Settings) -> list[dict]:
        """The difference to the present supplier, added up day after day. Less than 0: that supplier is cheaper."""
        own, out = wanted[0], []
        mine = self.days.get(own["name"], {})
        for one in wanted[1:]:
            theirs = self.days.get(one["name"], {})
            before, last, points, month = 0.0, 0.0, [], ""
            for day in sorted(set(mine) & set(theirs)):
                if day[:7] != month:
                    month, before, here, same = day[:7], last, _Sum(one), _Sum(own)
                here.add(day, theirs[day])
                same.add(day, mine[day])
                last = before + here.result(s)["total"] - same.result(s)["total"]
                points.append([day, round(last, 2)])
            out.append({"name": one["name"], "points": points})
        return out


class _Sum:
    """Some days of one month with one supplier."""

    def __init__(self, one: dict) -> None:
        self.one, self.days, self.last = one, 0, ""
        self.sums = dict.fromkeys(("bought_kwh", "sold_kwh", "energy", "network", "sold", "battery"), 0.0)
        self.peaks: dict[int, float] = {}

    def add(self, day: str, result: dict) -> None:
        self.days, self.last = self.days + 1, day
        for k in self.sums:
            self.sums[k] += result[k]
        _higher(self.peaks, result["peaks"])

    def result(self, s: Settings) -> dict:
        """EUR with VAT. The power charge and the fee are counted for these days only."""
        day = date.fromisoformat(self.last)
        share = self.days / monthrange(day.year, day.month)[1]
        out = {k: v if k.endswith("kwh") else v / 100 for k, v in self.sums.items()}
        out["power"] = network.power_cost(day.year, day.month, self.peaks, s) / 100 * share if s.power_charge else 0.0
        out["fee"] = (self.one["monthly_fee"] or 0) * (1 + _vat(self.one, day) / 100) * share
        return out | {"total": _total(out)}


def _higher(peaks: dict[int, float], more: dict) -> None:
    for block, watts in more.items():
        peaks[int(block)] = max(peaks.get(int(block), 0.0), watts)


def _vat(one: dict, day: date) -> float:
    return one["market"]["vat_percent"] if one.get("market") else choose(compile_lists(one["prices"]), day).vat_percent


def _total(row: dict) -> float:
    return row["energy"] + row["network"] + row["power"] + row["fee"] - row["sold"] - row["battery"]


def _add_up(slots: list[Slot], plan: list, soc: float, s: Settings) -> tuple[Totals, dict[str, dict[int, float]]]:
    """What a plan costs, and the highest power of each month and time block."""
    total, high = Totals(start_soc=soc, soc=soc), {}
    for x, p in zip(slots, plan):
        grid = max(-s.max_export_w, p.grid_w)
        total.add(x.start, grid, 900, p.soc, s)
        _higher(high.setdefault(f"{x.start:%Y-%m}", {}), {p.block: float(max(0, grid))})
    return total, high


def _cents(total: Totals, s: Settings) -> dict:
    paid = total.cost_cents + total.network_cents - total.export_cents
    return {
        "bought_kwh": round(total.import_kwh, 2), "sold_kwh": round(total.export_kwh, 2),
        "energy": round(total.cost_cents, 2), "network": round(total.network_cents, 2), "sold": round(total.export_cents, 2),
        "battery": round(paid - fair_cost(total, s), 2),
    }


def replay(one: dict, lists: tuple, day: str, rows: list, soc: float, peaks: dict[int, float], s: Settings) -> dict:
    """One day with the prices of one supplier. Takes some seconds, so it runs beside the other work."""
    s = replace(s, prices=lists)
    start = datetime.fromisoformat(day)
    slots = [Slot(start + i * SLOT, *rows[i % 96]) for i in range(96 + AHEAD)]
    total, high = _add_up(slots[:96], make_plan(soc, slots, s, {day[:7]: peaks}), soc, s)
    return {"mark": _mark(one), "soc": total.soc, "peaks": {str(b): w for b, w in high[day[:7]].items()}, **_cents(total, s)}


def coming(one: dict, lists: tuple, basis: dict, s: Settings) -> dict:
    """The plan for the coming hours with the prices of one supplier, and what its first 24 hours cost in EUR.

    `basis` is what the plan for the present supplier was made from, so all of them have the same battery level,
    house use, sun and weather warnings.
    """
    s = replace(s, prices=lists)
    slots, soc, reached = basis["slots"], basis["soc"], basis["reached"]
    plan = make_plan(soc, slots, s, reached, basis["past"], basis["before"])
    total, high = _add_up(slots[:96], plan, soc, s)
    row = {k: v / 100 if k[-3:] != "kwh" else v for k, v in _cents(total, s).items()} | {"power": 0.0, "fee": 0.0}
    for month, peaks in high.items():
        year, number = int(month[:4]), int(month[5:])
        if s.power_charge:  # only what these hours add to the month
            new = dict(reached.get(month, {}))
            _higher(new, peaks)
            row["power"] += (network.power_cost(year, number, new, s) - network.power_cost(year, number, reached.get(month, {}), s)) / 100
    first = slots[0].start
    row["fee"] = (one["monthly_fee"] or 0) * (1 + _vat(one, first.date()) / 100) / monthrange(first.year, first.month)[1]
    row["total"] = _total(row)
    return {"mark": _mark(one), "made": basis["made"], **{k: round(v, 2) for k, v in row.items()}, "plan": [p.as_dict() for p in plan]}
