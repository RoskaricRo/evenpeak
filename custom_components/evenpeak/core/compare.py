"""Running totals for the real system and for the simulated one, over the same minutes."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime

from .network import block, energy_price
from .settings import Settings
from .prices import usual
from .tariff import energy, export_price, grid_limit

ENOUGH = 600  # seconds of readings that make a quarter hour count


@dataclass
class Totals:
    import_kwh: float = 0.0
    cost_cents: float = 0.0  # energy only
    evening_kwh: float = 0.0  # 18-21
    max_grid_w: float = 0.0
    over_limit_minutes: float = 0.0
    soc: float = 0.0
    start_soc: float = 0.0
    hours: float = 0.0
    network_cents: float = 0.0  # network energy and fees; zero on days before 0.2.0
    export_kwh: float = 0.0
    export_cents: float = 0.0

    def add(self, when: datetime, grid_w: float, seconds: float, soc: float, s: Settings) -> None:
        """`grid_w` is positive for import and negative for export."""
        kwh = max(0.0, grid_w) * seconds / 3.6e6
        self.import_kwh += kwh
        sold = max(0.0, -grid_w) * seconds / 3.6e6
        self.export_kwh += sold
        self.export_cents += sold * export_price(when, s)
        self.cost_cents += kwh * energy(when, s)
        self.network_cents += kwh * energy_price(when, s)
        if 18 <= when.hour < 21:
            self.evening_kwh += kwh
        self.max_grid_w = max(self.max_grid_w, grid_w)
        if grid_w > grid_limit(when, s) + 50:
            self.over_limit_minutes += seconds / 60
        self.hours += seconds / 3600
        self.soc = soc

    def as_dict(self) -> dict:
        return asdict(self)


def fair_cost(totals: Totals, s: Settings) -> float:
    """Energy, network energy and fees, minus sold energy and minus the value of the energy gained in the battery.

    The network power charge is not in here, because it belongs to a month and not to a day.
    """
    gained = (totals.soc - totals.start_soc) / 100 * s.capacity_kwh
    worth = gained * s.discharge_efficiency * usual(s.prices)
    return totals.cost_cents + totals.network_cents - totals.export_cents - worth


@dataclass
class Peaks:
    """Highest 15-minute import per time block and month, in quarters by the clock as the meter does it."""

    months: dict[str, dict[str, float]] = field(default_factory=dict)  # "2027-01": {"1": watts}
    quarter: str = ""  # the quarter being filled
    seconds: float = 0.0
    watt_seconds: float = 0.0

    def add(self, when: datetime, grid_w: float, seconds: float) -> None:
        start = when.replace(minute=when.minute // 15 * 15, second=0, microsecond=0)
        if start.isoformat() != self.quarter:
            self._close()
            self.quarter, self.seconds, self.watt_seconds = start.isoformat(), 0.0, 0.0
        self.seconds += seconds
        self.watt_seconds += max(0.0, grid_w) * seconds

    def _close(self) -> None:
        if self.seconds >= ENOUGH:
            when = datetime.fromisoformat(self.quarter)
            month = self.months.setdefault(f"{when:%Y-%m}", {})
            number = str(block(when))
            month[number] = round(max(month.get(number, 0.0), self.watt_seconds / self.seconds), 1)
            for old in sorted(self.months)[:-14]:
                del self.months[old]

    def month(self, name: str) -> dict[int, float]:
        return {int(b): w for b, w in self.months.get(name, {}).items()}

    def as_dict(self) -> dict:
        return asdict(self)
