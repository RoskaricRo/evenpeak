"""Finds the cheapest 15-minute plan with dynamic programming."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import inf

from .battery import Command, step
from .network import billed_kw, block, power_cost, power_price
from .selling import Chance, chances
from .settings import Settings
from .tariff import battery_floor, export_price, grid_charge_allowed, grid_limit, price

SLOT = timedelta(minutes=15)
SECONDS = 900.0
GRID = 2  # battery levels are searched in steps of 2 %
WEIGHT = 3.0  # one bad day sets the charge for the whole month, so a higher peak counts more than its daily share
STEADY = 0.5  # cents per quarter hour: a smaller gain is no reason to change what the battery does
LEVELS = (0.0, 0.1, 0.2, 0.35, 0.5, 0.7)  # grid caps that are tried, between the lowest billed power and the limit
MANUAL = 100.0  # cents for each % that is missing when a manual charge ends: the person asked for it, so it comes before price
SOON = 0.05  # cents for each % and quarter hour, so that a manual charge does not wait until the last moment
KEPT = 5.0  # %. A charge is for the bad weather when the battery then stays at this level until it comes
SAME = 0.05  # cents. Prices that look the same on the page
SHORT = 30.0  # cents for each kWh and quarter hour below what a heavy day would need


@dataclass
class Slot:
    start: datetime
    load_w: float
    pv_w: float
    alert: bool = False
    charge_to: float | None = None  # a person asked for this battery level here
    extra_w: float = 0.0  # part of load_w that a person added


@dataclass
class PlanSlot:
    start: str
    action: str  # charge, hold, use, sell (from the battery) or sun (sell the sun, the battery waits)
    reason: str
    price: float
    load_w: float
    pv_w: float
    grid_w: float
    battery_w: float
    soc: float  # at the end of the slot
    alert: bool
    grid_limit_w: float
    target_soc: float
    grid_charge: bool
    grid_charge_current: float
    block: int = 0  # time block of the network charge
    manual: bool = False  # a person asked for this charge
    extra_w: float = 0.0  # part of load_w that a person added
    sell_w: float = 0.0  # from the battery to the grid

    def command(self) -> Command:
        return Command(self.grid_limit_w, self.target_soc, self.grid_charge, self.grid_charge_current, self.sell_w, self.action != "sun")

    def as_dict(self) -> dict:
        return asdict(self)


def slot_start(when: datetime) -> datetime:
    return when.replace(minute=when.minute // 15 * 15, second=0, microsecond=0)


def _command(action: tuple[str, int], soc: float, limit: float, floor: float, charge_to: float | None = None) -> Command:
    kind, amps = action
    if kind == "charge":
        return Command(limit, 100.0 if charge_to is None else max(charge_to, soc), True, amps)
    if kind == "hold":
        return Command(limit, max(floor, soc), False, 0)
    if kind == "sun":
        return Command(limit, floor, False, 0, 0, False)
    return Command(limit, floor, False, 0)


def make_plan(
    soc: float, slots: list[Slot], s: Settings, peaks: dict[str, dict[int, float]] | None = None,
    past: list[list[float | None]] | None = None, before: str = "",
) -> list[PlanSlot]:
    """`peaks` holds the highest 15 minutes reached so far, per month ("2027-01") and time block.

    The network charge is paid on the highest 15 minutes of each block. So the plan is made with a few
    grid caps, and the one with the lowest total of energy and power wins.

    `past` holds what the house took in the same hours on earlier days. The battery keeps enough that any
    of those days could come again without going over the cap. `before` is what the battery did until now.
    """
    if not slots:
        return []
    base = [grid_limit(x.start, s) for x in slots]
    if not s.power_charge:
        plan = _search(soc, slots, s, base, [0.0] * len(slots), {}, before=before)[1]
        chance = chances(slots, plan, s)
        return _search(soc, slots, s, base, [0.0] * len(slots), {}, before=before, chance=chance)[1] if chance else plan
    peaks = peaks or {}
    blocks = [block(x.start) for x in slots]
    months = {}  # month: (year, number, share of the month's price that this plan has to earn back)
    for x in slots:
        key = f"{x.start:%Y-%m}"
        if key not in months:
            days_left = monthrange(x.start.year, x.start.month)[1] - x.start.day + 1
            months[key] = (x.start.year, x.start.month, min(1.0, len(slots) / 96 / days_left))
    keys = [f"{x.start:%Y-%m}" for x in slots]
    free = {}  # power that costs nothing extra: already reached, or paid through a lower block
    for key, (year, month, _) in months.items():
        for number, kw in billed_kw(year, month, peaks.get(key, {}), s).items():
            free[key, number] = kw * 1000
    # Price in cents of one more watt in a slot
    extra = [
        0.0 if x.alert else power_price(*months[k][:2], b, s) * months[k][2] / 1000
        for x, k, b in zip(slots, keys, blocks)
    ]

    def limits(dear: float, other: float) -> tuple[float, ...]:
        out = []
        for x, k, b, top in zip(slots, keys, blocks, base):
            cap = max(dear if b <= 2 else other, free[k, b]) + s.limit_margin_w
            out.append(top if x.alert else min(top, float(int(cap / 100 + 0.999) * 100)))
        return tuple(out)

    # The most the house may take in each slot. If the battery is being kept, the grid gives that much, up to the cap.
    heavy = [
        max([x.load_w - x.pv_w] + [row[i] for row in past or [] if row[i] is not None]) + s.overhead_w + s.held_overhead_w
        for i, x in enumerate(slots)
    ]

    tables: dict = {}  # shared between the searches, because most slots keep their limit
    tried: dict[tuple, tuple[float, list[PlanSlot]]] = {}

    def total(dear: float, other: float) -> float:
        chosen = limits(dear, other)
        if chosen not in tried:
            cost, plan = _search(soc, slots, s, list(chosen), extra, tables, _needs(slots, s, chosen, past or []), before)
            for key, (year, month, share) in months.items():
                reached = peaks.get(key, {})
                after = dict(reached)
                for p, k, h, cap in zip(plan, keys, heavy, chosen):
                    if k == key and not p.alert:
                        after[p.block] = max(after.get(p.block, 0.0), p.grid_w, min(h, cap - s.limit_margin_w))
                cost += (power_cost(year, month, after, s) - power_cost(year, month, reached, s)) * min(1.0, share * WEIGHT)
            tried[chosen] = cost, plan
        return tried[chosen][0]

    top, low = max(base), s.minimum_power_kw * 1000
    levels = [low + (top - low) * f for f in LEVELS] + [top] if top > low else [top]
    dear = min(levels, key=lambda level: total(level, top))
    other = min(levels, key=lambda level: total(dear, level))
    chosen = limits(dear, other)
    plan = tried[chosen][1]
    # The plan for the house comes first. Only then a second look: what can be sold without buying more for it?
    chance = chances(slots, plan, s)
    if chance:
        return _search(soc, slots, s, list(chosen), extra, {}, _needs(slots, s, chosen, past or []), before, chance)[1]
    return plan


def _needs(slots: list[Slot], s: Settings, limits: tuple[float, ...], past: list[list[float | None]]) -> list[float]:
    """Battery level in % that each slot must start with, so that the worst of the earlier days stays under the limits."""
    worst = [0.0] * (len(slots) + 1)
    kwh = s.capacity_kwh / 100
    for row in [[x.load_w - x.pv_w for x in slots], *past]:
        need = 0.0
        for i in range(len(slots) - 1, -1, -1):
            net = slots[i].load_w - slots[i].pv_w if row[i] is None else row[i]
            over = net + s.overhead_w - (limits[i] - s.limit_margin_w)
            if over > 0:
                need += over / 4000 / s.discharge_efficiency / kwh
            elif grid_charge_allowed(slots[i].start, s) or net < 0:
                most = min(-over, s.max_grid_charge_current * s.battery_voltage)
                need = max(0.0, need - most / 4000 * s.charge_efficiency / kwh)
            worst[i] = max(worst[i], need)
    return [min(100.0, s.min_soc + n) if n else 0.0 for n in worst]


def _search(
    soc: float, slots: list[Slot], s: Settings, limits: list[float], extra: list[float], tables: dict,
    needs: list[float] | None = None, before: str = "", chance: list[Chance] | None = None,
) -> tuple[float, list[PlanSlot]]:
    """Cheapest plan under fixed grid limits, and its cost. `extra` is the price of each watt above the limit."""
    prices = [price(x.start, s) for x in slots]
    sold = [export_price(x.start, s) for x in slots]
    floors = [battery_floor(x.start, s) for x in slots]
    if needs:
        floors = [max(f, GRID * round(n / GRID)) for f, n in zip(floors, needs[1:])]

    def short(i: int, level: float) -> float:
        return max(0.0, needs[i] - level) / 100 * s.capacity_kwh * SHORT if needs else 0.0


    currents = sorted({a for a in (1, 2, 4, 6, 8) if a < s.max_grid_charge_current} | {s.max_grid_charge_current})

    manual = [x.charge_to is not None and not x.alert for x in slots]
    last = [m and (i + 1 == len(slots) or slots[i + 1].charge_to != slots[i].charge_to) for i, m in enumerate(manual)]

    def command(i: int, soc_now: float, action: tuple[str, int]) -> Command:
        if action[0] == "sell":
            return Command(limits[i], max(floors[i], chance[i].keep), False, 0, action[1])
        return _command(action, soc_now, limits[i], floors[i], slots[i].charge_to if manual[i] else None)

    def actions(i: int) -> list[tuple[str, int]]:
        if manual[i]:
            return [("charge", a) for a in currents]
        out = [("use", 0), ("hold", 0)]
        if slots[i].alert or grid_charge_allowed(slots[i].start, s):
            out += [("charge", a) for a in currents if not chance or a <= chance[i].amps]
        if chance:
            out += [("sell", w) for w in chance[i].watts]
            if chance[i].sun:
                out.append(("sun", 0))
        return out

    def slot_cost(i: int, soc_now: float, action: tuple[str, int]) -> tuple[float, float]:
        x = slots[i]
        r = step(soc_now, x.load_w, x.pv_w, command(i, soc_now, action), SECONDS, s)
        cost = max(0.0, r.grid_w) / 4000 * prices[i]
        cost += max(0.0, r.battery_w) / 4000 * s.wear_cents_per_kwh
        cost -= min(s.max_export_w, r.unused_solar_w) / 4000 * sold[i]
        cost += max(0.0, r.grid_w - limits[i]) * extra[i]
        if action[0] == "charge":
            # Same idle loss as holding, so a tiny current is no trick to save it. Equal cost: gentler current.
            cost += s.held_overhead_w / 4000 * prices[i] + 0.0005 * action[1]
        if action[0] == "sell":
            cost += s.held_overhead_w / 4000 * prices[i] + STEADY  # also no trick, and not for a small gain
        if manual[i]:
            cost += max(0.0, x.charge_to - r.soc) * (MANUAL if last[i] else SOON)
        if (x.start.hour, x.start.minute) == (21, 0):
            cost -= soc_now / 100 * s.capacity_kwh * s.spare_cents_per_kwh
        if x.alert:
            cost += (100 - r.soc) * 5.0  # a full battery matters more than price
            if action[0] == "use":
                cost += 5.0  # keep it full until the warning ends
        return cost, r.soc

    # Energy left at the end is worth what it would cost to buy at the cheapest price.
    left = min(prices) * s.capacity_kwh / 100
    value = [-left * max(0.0, k - s.min_soc) for k in range(0, 101, GRID)]
    choice: list[list[tuple[str, int]]] = []

    def place(x: float) -> tuple[int, float]:
        k = min(100 // GRID - 1, int(x / GRID))
        return k, x / GRID - k

    def look(values: list[float], x: float) -> float:
        k, part = place(x)
        return values[k] + (values[k + 1] - values[k]) * part

    for i in range(len(slots) - 1, -1, -1):
        after, new, best_actions = value, [], []
        key = i, limits[i], floors[i]
        table = tables.get(key)
        if table is None:
            options = actions(i)
            table = tables[key] = [
                [(a, c, *place(end)) for a in options for c, end in [slot_cost(i, float(k), a)]] for k in range(0, 101, GRID)
            ]
        for k, results in enumerate(table):
            low, best = inf, None
            for action, cost, n, part in results:
                total = cost + value[n] + (value[n + 1] - value[n]) * part
                if total < low - 1e-9:
                    low, best = total, action
            new.append(low + short(i, float(k * GRID)))
            best_actions.append(best)
        value = new
        choice.append(best_actions)
    choice.reverse()

    def first(level: float) -> tuple[str, int]:
        """The best action now, or what was done before when that costs almost the same."""
        totals = {a: c + look(after, level_next) for a in actions(0) for c, level_next in [slot_cost(0, level, a)]}
        best = min(totals, key=totals.get)
        same = [a for a in totals if a[0] == before]
        kept = min(same, key=totals.get) if same else best
        return kept if totals[kept] - totals[best] < STEADY else best

    plan: list[PlanSlot] = []
    now, cost = min(100.0, max(0.0, soc)), 0.0
    for i, x in enumerate(slots):
        action = first(now) if i == 0 else choice[i][min(100 // GRID, round(now / GRID))]
        cost += slot_cost(i, now, action)[0] + short(i, now)
        cmd = command(i, now, action)
        r = step(now, x.load_w, x.pv_w, cmd, SECONDS, s)
        plan.append(
            PlanSlot(
                x.start.isoformat(), action[0], "", round(prices[i], 2), round(x.load_w), round(x.pv_w),
                round(r.grid_w - r.unused_solar_w), round(r.battery_w), round(r.soc, 1), x.alert, cmd.grid_limit_w,
                round(cmd.target_soc, 1), cmd.grid_charge, cmd.grid_charge_current, block(x.start),
                manual[i], x.extra_w, cmd.sell_w,
            )
        )
        now = r.soc
    _finish(plan, prices, s)
    return cost - left * max(0.0, now - s.min_soc), plan


def _finish(plan: list[PlanSlot], prices: list[float], s: Settings) -> None:
    """Give each charging run its end level as target, and say why each slot does what it does."""
    target = None
    charging = kept = False
    lowest = None  # battery level from here until the next bad weather. None: no bad weather ahead
    for i in range(len(plan) - 1, -1, -1):
        p = plan[i]
        if not (charging and p.action == "charge"):  # one answer for the whole run, from the level it ends with
            kept = lowest is not None and lowest >= p.soc - KEPT
        charging = p.action == "charge" and not p.alert and not p.manual
        lowest = 100.0 if p.alert else None if lowest is None else min(lowest, p.soc)
        if p.action == "charge" and not p.manual:
            target = target if target is not None else min(100.0, float(int(p.soc + 0.999)))
            p.target_soc = target
        else:
            target = None
        later = prices[i + 1 :]
        level = plan[i - 1].soc if i else p.soc  # at the start of this slot
        if p.alert:
            p.reason = "Bad weather: fill the battery and keep it full"
        elif p.manual:
            p.reason = f"Your manual charge to {p.target_soc:.0f} %"
        elif p.action == "charge":
            if kept:  # energy that is used again before the warning was charged for its price
                p.reason = "Bad weather is coming: charge before it starts"
            else:
                p.reason = f"Cheap now ({p.price:.1f} c), needed later at up to {max(later, default=p.price):.1f} c"
        elif p.action == "sell":
            p.reason = f"Sell what the night does not need, down to {p.target_soc:.0f} %"
        elif p.action == "sun":
            p.reason = "Sell the sun now. There is enough sun later to fill the battery"
        elif p.action == "hold":
            if lowest is not None and lowest >= level - KEPT:
                p.reason = "Keep the battery full for the bad weather" if level >= 95 else "Keep the battery for the bad weather"
            elif max(later[:48], default=0) > prices[i] + SAME:
                p.reason = "Keep the battery for more expensive hours"
            elif any(x.action == "use" and x.battery_w > 50 and abs(y - prices[i]) < 1 for x, y in zip(plan[i + 1 : i + 17], later)):
                p.reason = "The battery is not enough for all expensive hours"
            else:
                p.reason = "Using the battery now would save almost nothing"
        elif p.battery_w < -50:
            p.reason = "Solar charges the battery"
        elif p.battery_w > 50 and p.soc < p.target_soc - 1:
            p.reason = "Keep the reserve: the battery helps only above the grid limit"
        elif p.battery_w > 50:
            p.reason = "Battery supplies the house"
        elif p.soc <= s.min_soc + 1:
            p.reason = "Battery is at its minimum"
        elif p.soc <= p.target_soc + 1:
            p.reason = "Keep the reserve for high house use"
        else:
            p.reason = "Solar covers the house"
