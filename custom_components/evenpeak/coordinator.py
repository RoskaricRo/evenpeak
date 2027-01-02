"""Reads once a minute, plans every 15 minutes, keeps the simulated battery and the comparison."""
from __future__ import annotations

import asyncio
import csv
import logging
import math
from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONDITIONS, CONF_ALERTS, CONF_AREA, CONF_EVENTS, CONF_LOAD, CONF_PANELS, CONF_PV, CONF_WEATHER, COPILOT, DOMAIN,
    MACHINES, MEASUREMENTS, find_weather,
)
from .core import laundry, network, online, own
from .core import report, saved as saved_files
from .core.battery import Command, step
from .core.box import Box
from .core.changes import Changes, important
from .core.compare import Peaks, Totals, fair_cost
from .core.forecast import Forecast, may_be_reduced
from .core.health import Health
from .core.history import History, slot_of
from .core.machines import Machine, guess
from .core.obey import Situation
from .core.planner import SLOT, Slot, make_plan, slot_start
from .core.prices import missing
from .core.settings import Settings
from .core.shortage import sentence, shortage
from .core.show import Quarters, heat
from .core.sudden import Sudden
from .core.market import Market, factor as price_factor, is_price, read as read_market
from .core.suppliers import KEEP_DAYS, OWN, Suppliers, coming, missing as not_entered, replay
from .core.control import Watch
from .core.tariff import battery_floor, export_price, grid_limit, price
from .settings_file import path_of, read
from .writer import Refused, Writer

_LOGGER = logging.getLogger(__name__)
READ_EVERY = timedelta(minutes=1)
FROZEN = timedelta(minutes=20)  # when no sensor reported for this long, the values are old
LONGEST_GAP = 300  # seconds; longer gaps are left out for both sides
KEEP_DAYS = 60
PAUSE = timedelta(minutes=5)  # between two plans inside a quarter hour, so that a stove does not cause one each minute
PLAN_SLOTS = 144  # 36 hours
COMPARE_EVERY = timedelta(minutes=1)
COMING_EVERY = timedelta(hours=1)
ONCE = timedelta(hours=1)  # between two reports that are saved by themselves for the same reason
SETTING_KINDS = ("number", "select", "switch", "time")


class PlannerCoordinator(DataUpdateCoordinator[None]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, config: dict, mistake: str = "", text: str | None = None, version: str = "") -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry)
        self.version = version
        self.config = config  # the settings file, already checked
        self.mistake, self._text = mistake, text  # what is wrong with the file, and the text that was read
        self.settings = Settings.from_dict(self.config)
        if self.config["mode"] == "control":  # the writer does not know the settings that sell, so the plan must not count on them
            self.settings = replace(self.settings, sell_evening=False, sell_sun_first=False)
        self.store: Store = Store(hass, 1, DOMAIN)
        self.folder = Path(hass.config.path(DOMAIN))
        self.writer = Writer(hass, config, self.settings, self._append, lambda: self.health.add(dt_util.now(), "write_errors"), self._save_before_control)
        self.history = History()
        self.plan: list = []
        self.command: Command | None = None
        self.sim_soc: float | None = None
        self.now: dict = {}
        self.last: datetime | None = None
        self.days: dict[str, dict[str, Totals]] = {}
        self.peaks = {"real": Peaks(), "sim": Peaks()}  # for the network power charge
        self.peaks_since: str | None = None
        self.track: list[list] = []  # [time, real %, simulated %, real grid, simulated grid, load, solar]
        self.changes = Changes()  # what Copilot, or a person, changed in the inverter
        self.forecast = Forecast()  # each day's forecast, and what is learned from it
        self.quarters = Quarters()  # for the energy page
        self.health = Health()  # problems on the way to the inverter
        self._status = asyncio.Lock()
        self.watchdog: dict | None = None  # what the watchdog in the proxy says. None: no such proxy
        self._unheard = ""  # why the watchdog does not listen to us
        self.saved: list[str] = []  # files with all settings of the inverter
        self._control_saved = False  # they were saved for this time in control
        self._saving = asyncio.Lock()
        self.started = dt_util.now()
        self.box = Box()  # the last hours, for a report when something is wrong
        self.plans: deque = deque(maxlen=48)  # one for each quarter hour, as it was then
        self.reports: list[str] = []
        self._reporting = asyncio.Lock()
        self._reported: dict[str, datetime] = {}  # kind of problem: the last report made by itself
        self._paused = ""
        self._disobeyed = ""
        self.storm = False
        self.own: list[dict] = []  # extra power and charges that a person added to the plan
        self.alerts: list[dict] = []
        self.solar: dict[str, float] = {}
        self.fetched: dict[str, str] = {}
        self.problem = "Waiting for the first readings"
        self.machines = {name: Machine(self.config[key]) for name, key in MACHINES.items() if self.config[key]}
        self._laundry: tuple | None = None  # the quarter hour, and its advice
        self.sudden = Sudden()
        self.suppliers = Suppliers()
        self._supplier_store = Store(hass, 1, DOMAIN + "_suppliers")
        self._market_store = Store(hass, 1, DOMAIN + "_market")
        self._basis: dict | None = None  # what the last plan was made from, for the plans with other prices
        self._coming_basis: dict | None = None
        self._coming: dict[str, dict] = {}  # supplier -> the plan for the coming hours with its prices
        self._sums: dict | None = None  # the comparison as the page shows it, until something changes
        self._turn = False
        self._calculating = False
        self._waiting: str = ""  # a sudden change that has no new plan yet
        self._quick: datetime | None = None  # the last plan inside a quarter hour
        self.short: dict | None = None  # the battery will be too low for the expensive hours
        self._told = ""
        self._major = False
        self.trend = 1.0  # house use of the last two days against the days before
        self._quarter = [0.0, 0.0, 0.0]  # seconds, and watt-seconds real and simulated, since the last decision
        self._planned: datetime | None = None
        self._planning = asyncio.Lock()
        self._stop: list = []

    # Start and stop -----------------------------------------------------------------

    async def async_start(self) -> None:
        saved = await self.store.async_load() or {}
        if self.config["tell_update"] and saved and saved.get("version") != self.version:  # a browser that is still open keeps the old texts until then
            persistent_notification.async_create(
                self.hass, "Please reload this page once (Ctrl+F5 on a computer; on a phone close and open the app), so that your "
                "browser shows the new texts.\n\n[Prices](/evenpeak/prices) · [Battery plan](/evenpeak/plan) · [Energy view](/evenpeak/energy)",
                f"Evenpeak was updated to {self.version}", DOMAIN + "_updated",
            )
        self.history = History.from_dict(saved.get("history"))
        self.sim_soc = saved.get("sim_soc")
        self.storm = saved.get("storm", False)
        self.health = Health(**saved.get("health", {}))
        self.alerts = saved.get("alerts", [])
        self.own = own.running(saved.get("own", []), dt_util.utcnow())
        self.solar = saved.get("solar", {})
        self.fetched = saved.get("fetched", {})
        self.track = saved.get("track", [])
        self.days = {d: {k: Totals(**v) for k, v in both.items()} for d, both in saved.get("days", {}).items()}
        self.peaks = {k: Peaks(**v) for k, v in saved.get("peaks", {}).items()} or self.peaks
        self.peaks_since = saved.get("peaks_since")
        self.changes = Changes(**saved.get("changes", {}))
        self.forecast = Forecast(**saved.get("forecast", {}))
        if self.config["mode"] == "control":  # otherwise an old pause means nothing any more
            self.writer.watch = Watch(**saved.get("control", {}))
        self._paused = self.writer.watch.paused
        self._control_saved = self.controls and saved.get("control_saved", False)
        self.saved = await self.hass.async_add_executor_job(saved_files.names, self.folder)
        if self.controls and self.config["proxy_status"]:
            await self._ask_proxy()  # before the first write: did the watchdog act while we were away?
        self.box = Box(**saved.get("box", {}))
        self.reports = await self.hass.async_add_executor_job(report.names, self.folder)
        self.quarters = Quarters(**saved.get("quarters", {}))
        self.quarters.seed(self.track, self.history.days, (dt_util.now().date() - timedelta(days=1)).isoformat())
        for name, machine in self.machines.items():
            kept = saved.get("machines", {}).get(name, {})
            if kept.get("sensor") == machine.sensor:
                machine.runs = kept["runs"]
        if self.forecast.panels != self._panels():
            self.solar = {}  # made for other panels
        self.forecast.set_panels(self._panels())
        if not self.history.days:
            await self._learn_from_recorder()
        self.suppliers = Suppliers(await self._supplier_store.async_load() or {}, Market(await self._market_store.async_load()))
        await self._learn_runs()
        await self._minute(dt_util.utcnow())
        # In the background, so that a missing internet connection never delays the start
        self.config_entry.async_create_background_task(self.hass, self._fetch(), "evenpeak_fetch")
        self._stop.append(async_track_time_interval(self.hass, self._minute, READ_EVERY))
        self.config_entry.async_on_unload(
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_FINAL_WRITE, self._save)  # nothing is lost at a restart
        )
        self._stop.append(async_track_time_interval(self.hass, self._fetch, timedelta(minutes=30)))
        if self.config["suppliers"]:
            self.config_entry.async_create_background_task(self.hass, self._past_market(), "evenpeak_market")
            self._stop.append(async_track_time_interval(self.hass, self._compare_suppliers, COMPARE_EVERY))
        self._stop.append(async_track_time_interval(self.hass, self._learn_runs, timedelta(minutes=30)))
        self.config_entry.async_create_background_task(self.hass, self._write_past(), "evenpeak_past")
        self._stop.append(async_track_time_interval(self.hass, self._write_past, timedelta(hours=24)))

    async def async_stop(self) -> None:
        for stop in self._stop:
            stop()
        async with self.writer._busy:  # a write that has begun is finished first
            pass
        await self.store.async_save(self._to_save())

    async def _save(self, _event) -> None:
        await self.store.async_save(self._to_save())

    def _to_save(self) -> dict:
        return {
            "version": self.version, "history": self.history.as_dict(), "sim_soc": self.sim_soc, "storm": self.storm, "alerts": self.alerts,
            "own": self.own, "health": self.health.as_dict(), "box": self.box.as_dict(), "solar": self.solar, "fetched": self.fetched, "track": self.track,
            "days": {d: {k: t.as_dict() for k, t in both.items()} for d, both in self.days.items()},
            "peaks": {k: p.as_dict() for k, p in self.peaks.items()}, "peaks_since": self.peaks_since,
            "changes": self.changes.as_dict(), "forecast": self.forecast.as_dict(),
            "quarters": self.quarters.as_dict(),
            "control": self.writer.watch.as_dict(), "control_saved": self._control_saved,
            "machines": {n: {"sensor": m.sensor, "runs": m.runs} for n, m in self.machines.items()},
        }

    async def _hourly(self, *keys: str) -> dict[str, dict[float, float]]:
        """Hourly averages of the last 28 days that Home Assistant already has: key -> {start: average}."""
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period

        end = dt_util.utcnow()
        found = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period, self.hass, end - timedelta(days=28), end, {self.config[k] for k in keys},
            "hour", {"power": "W"}, {"mean"},
        )
        return {
            k: {r["start"]: r["mean"] for r in found.get(self.config[k], []) if r.get("mean") is not None} for k in keys
        }

    async def _learn_from_recorder(self) -> None:
        """Start with the hourly averages Home Assistant already has, so the first plan is not a blind one."""
        try:
            found = await self._hourly(CONF_LOAD, CONF_PV)
            for start, load in found[CONF_LOAD].items():
                local = dt_util.as_local(dt_util.utc_from_timestamp(start))
                for quarter in range(4):
                    self.history.add(local + quarter * SLOT, load, found[CONF_PV].get(start, 0.0))
            _LOGGER.info("Learned house use from %s earlier days", len(self.history.days))
        except Exception as err:  # noqa: BLE001 - history is a bonus, never a reason not to start
            _LOGGER.info("No earlier history available: %s", err)

    def _station(self) -> list[str]:
        """Sun and temperature sensors of the weather station that the picture uses. ARSO has them."""
        registry = er.async_get(self.hass)
        weather = registry.async_get(self._weather_entity() or "")
        if weather is None or not weather.device_id:
            return []
        return sorted(
            e.entity_id for e in er.async_entries_for_device(registry, weather.device_id)
            if e.domain == "sensor" and (e.device_class or e.original_device_class) in ("irradiance", "temperature")
        )

    async def _write_past(self, _now=None) -> None:
        """One file with everything measured per hour that Home Assistant still knows, for tests with real data.

        The plan does not use it. It is written again each day, so it is always complete.
        """
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            ids = [*(self.config[k] for k in MEASUREMENTS), *(m.sensor for m in self.machines.values()), *self._station()]
            end = dt_util.utcnow()
            found = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, end - timedelta(days=400), end, set(ids),
                "hour", {"power": "W", "temperature": "°C"}, {"mean"},
            )
            hours: dict[float, dict] = {}
            for entity in ids:
                for row in found.get(entity, []):
                    if row.get("mean") is not None:
                        hours.setdefault(row["start"], {})[entity] = round(row["mean"], 1)
            if hours:
                await self.hass.async_add_executor_job(self._write_hours, ids, hours)
        except Exception as err:  # noqa: BLE001 - only for tests, never a reason to stop
            _LOGGER.info("The file with past hours was not written: %s", err)

    def _write_hours(self, ids: list[str], hours: dict[float, dict]) -> None:
        self.folder.mkdir(exist_ok=True)
        draft = self.folder / "past-hours.tmp"
        with draft.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["start_utc", *ids])
            for start, row in sorted(hours.items()):
                writer.writerow([dt_util.utc_from_timestamp(start).strftime("%Y-%m-%d %H:%M"), *(row.get(i, "") for i in ids)])
        draft.replace(self.folder / "past-hours.csv")

    async def _learn_runs(self, _now=None) -> None:
        """Finished runs of the washing machine and the dryer, from the 5-minute averages Home Assistant keeps for some days."""
        if not self.machines:
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            now = dt_util.utcnow()
            found = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, now - timedelta(days=10), now, {m.sensor for m in self.machines.values()},
                "5minute", {"power": "W"}, {"mean"},
            )
            for m in self.machines.values():
                rows = [(dt_util.utc_from_timestamp(r["start"]), r["mean"]) for r in found.get(m.sensor, []) if r.get("mean") is not None]
                m.learn(rows, now)
        except Exception as err:  # noqa: BLE001 - without this the guesses from Configure are used
            _LOGGER.info("Runs of the washing machine and dryer not available: %s", err)

    # Online extras --------------------------------------------------------------------

    async def _fetch(self, _now=None) -> None:
        session = async_get_clientsession(self.hass)
        if self.config.get(CONF_ALERTS, True):
            try:
                async with session.get(online.ALERT_URL, timeout=20) as answer:
                    answer.raise_for_status()
                    alerts = online.parse_alerts(
                        await answer.text(), self.config.get(CONF_AREA, ""), self.config.get(CONF_EVENTS, online.EVENTS)
                    )
                # Before the list is replaced, so that a warning that was taken back is not lost without a trace
                now = dt_util.now()
                before, self.alerts = self.alerts, alerts
                if found := online.changes(before, alerts, now):
                    await self.hass.async_add_executor_job(self._append, f"warnings-{now:%Y-%m}.csv", found)
                self.fetched["alerts"] = dt_util.utcnow().isoformat()
            except Exception as err:  # noqa: BLE001 - offline is normal; the last warnings stay in use
                _LOGGER.info("Weather warnings not available: %s", err)
        else:
            self.alerts = []
        panels = online.parse_panels(self.config.get(CONF_PANELS, ""))
        if not panels:
            self.solar = {}
            return
        try:
            total = await self._download_solar(session, panels)
            first = not self.solar
            self.solar = total
            self.fetched["solar"] = dt_util.utcnow().isoformat()
        except Exception as err:  # noqa: BLE001
            _LOGGER.info("Solar forecast not available: %s", err)
            return
        if not self.forecast.filled:
            try:
                await self._fill_past_days(session, panels)
                self.forecast.filled = True
            except Exception as err:  # noqa: BLE001 - then it learns from the coming days only
                _LOGGER.info("Forecasts of past days not available: %s", err)
        if first:
            await self.async_replan()  # the plan made at the start did not know this forecast yet
            self.async_set_updated_data(None)

    def _panels(self) -> str:
        return (self.config.get(CONF_PANELS) or "").strip()

    async def _download_solar(self, session, panels: list, past_days: int = 0) -> dict[str, float]:
        """Watts for each UTC hour, all roof sides together."""
        total: dict[str, float] = {}
        for kwp, tilt, direction in panels:
            params = online.solar_params(self.hass.config.latitude, self.hass.config.longitude, tilt, direction, past_days)
            async with session.get(online.SOLAR_URL, params=params, timeout=20) as answer:
                answer.raise_for_status()
                for hour, watts in online.parse_solar(await answer.json(), kwp).items():
                    total[hour] = total.get(hour, 0.0) + watts
        return total

    async def _fill_past_days(self, session, panels: list) -> None:
        """Once: the service's forecasts for past days beside our own history, so that learning can start at once."""
        found = await self._hourly("soc", "grid_power", "battery_power")
        if not found["soc"]:
            return
        today = dt_util.now().date()
        for hour, watts in (await self._download_solar(session, panels, 28)).items():
            utc = datetime.fromisoformat(hour)
            state = [v.get(utc.timestamp()) for v in found.values()]
            if dt_util.as_local(utc).date() >= today or None in state:  # without these, reduced solar can't be seen
                continue
            for quarter in range(4):
                when = dt_util.as_local(utc + quarter * SLOT)
                known = self.forecast.days.get(when.date().isoformat(), {}).get(slot_of(when), [None] * 3)
                self.forecast.remember(when, watts, known[1], known[2])
                if may_be_reduced(*state, self.settings.max_export_w):
                    self.forecast.mark_reduced(when)

    # Every minute ---------------------------------------------------------------------

    def _number(self, key: str) -> float | None:
        return self._watts(self.config.get(key))

    def _watts(self, entity: str | None) -> float | None:
        """The number a sensor shows now; kW become W."""
        state = self.hass.states.get(entity) if entity else None
        try:
            value = float(state.state)
        except (AttributeError, TypeError, ValueError):
            return None
        if not math.isfinite(value):
            return None
        return value * 1000 if state.attributes.get("unit_of_measurement") == "kW" else value

    def _copilot(self) -> dict:
        out = {}
        for key in COPILOT:
            state = self.hass.states.get(self.config[key]) if self.config.get(key) else None
            out[key] = state.state if state and state.state not in ("unknown", "unavailable") else None
        return out

    def _inverter_settings(self) -> dict[str, tuple[str, str, str]]:
        """Every setting Home Assistant reads from the inverter: id -> (name, value, unit). Nothing has to be chosen."""
        registry = er.async_get(self.hass)
        chosen = [registry.async_get(self.config[k]) for k in (*MEASUREMENTS, *COPILOT) if self.config.get(k)]
        out = {}
        for device in {e.device_id for e in chosen if e and e.device_id}:
            for entry in er.async_entries_for_device(registry, device):
                state = self.hass.states.get(entry.entity_id) if entry.domain in SETTING_KINDS else None
                if state is None or state.state in ("unknown", "unavailable"):
                    continue
                name = entry.name or entry.original_name or state.name
                out[entry.entity_id] = (name, state.state, state.attributes.get("unit_of_measurement") or "")
        return out

    async def _check_settings(self, now: datetime) -> None:
        n = self.now
        situation = {
            "soc": n["soc"], "load_w": round(n["load"]), "solar_w": round(n["pv"]), "grid_w": round(n["grid"]),
            "battery_w": round(n["battery"]), "price_cents": round(price(now, self.settings), 2), "block": network.block(now),
        }
        new = self.changes.check(now, self._inverter_settings(), situation)
        if new:
            await self.hass.async_add_executor_job(self._append, f"setting-changes-{now:%Y-%m}.csv", new)
        foreign = [c for c in new if important(c)] if self.controls else []
        if foreign:
            self.health.add(now, "foreign", len(foreign))
            lines = "\n".join(f"- {c['setting']}: {c['old']} is now {c['new']} {c['unit']}".rstrip() for c in foreign)
            persistent_notification.async_create(
                self.hass, f"Evenpeak did not change this. Another program or a person did:\n\n{lines}\n\nThe plan depends on "
                "these settings, so please look at the inverter.", "Evenpeak: a setting of the inverter was changed", DOMAIN + "_foreign",
            )
            self._report_itself("foreign", "Another program or a person changed an important setting of the inverter")

    def _check_health(self, now: datetime, values: dict) -> None:
        """Counts lost readings. Only a major problem gives a notification, and it goes away when the problem is over."""
        states = [self.hass.states.get(self.config[k]) for k in MEASUREMENTS]
        newest = None if None in values.values() else max(s.last_reported for s in states)
        self.health.reading(now, newest and dt_util.as_local(newest))
        if self.config["proxy_status"] and not self._status.locked():
            self.config_entry.async_create_background_task(self.hass, self._ask_proxy(), "evenpeak_proxy")
        major = self.health.major(now)
        if major and not self._major:
            persistent_notification.async_create(
                self.hass, f"{major} Look at the connection: the inverter, its data logger, the proxy, and the Solarman integration."
                "\n\n[Energy view](/evenpeak/energy)", "Evenpeak: problem with the connection to the inverter", DOMAIN + "_connection",
            )
            self._report_itself("connection", major)
        elif not major:
            persistent_notification.async_dismiss(self.hass, DOMAIN + "_connection")
        self._major = bool(major)

    def _switches(self) -> str:
        """Why the four settings can't work in the inverter now. Switches that were not chosen are not known, so nothing is said."""
        for key, good, name in (
            ("peak_switch", ("on",), "Grid Peak shaving"), ("grid_switch", ("on",), "Battery Grid Charging"),
            ("time_of_use", ("Week", "Enabled"), "Time of Use"),
        ):
            state = self.hass.states.get(self.config[key]) if self.config[key] else None
            if state and state.state not in (*good, "unknown", "unavailable"):
                return f"{name} is not on in the inverter"
        return ""

    async def _black_box(self, now: datetime, values: dict) -> None:
        """Keeps this minute, and checks the last quarter hour when it is over: did everything do what it should?"""
        w = self.writer
        found = self.box.close(now, Situation(
            self.controls, w.watch.paused or w.waiting, w.watch.expected,
            datetime.fromisoformat(w.watch.wrote) if w.watch.wrote else None, self._switches(),
        ), self.settings)
        have, _ = w.have()
        old = bool(self.health.gap)  # values that stay the same because nothing reports any more
        names = {"soc": "soc", "load_w": "load_power", "solar_w": "pv_power", "grid_w": "grid_power", "battery_w": "battery_power"}
        self.box.add(now, {
            **{ours: None if old else values[key] for ours, key in names.items()}, **have,
            "simulated_soc": self.sim_soc, "max_charge": self._number("max_charge"),
        })
        if found:
            await self.hass.async_add_executor_job(self._append, f"checks-{now:%Y-%m}.csv", [found])
            self._tell_disobeyed()
        paused = w.watch.paused
        if paused and not self._paused and not paused.startswith("Stopped by hand"):
            self._report_itself("paused", f"Control was paused. {paused}")
        self._paused = paused

    def _tell_disobeyed(self) -> None:
        """Only with mode: control. With another controller this is only shown."""
        what = self.box.disobeyed if self.controls else ""
        if what and not self._disobeyed:
            persistent_notification.async_create(
                self.hass, f"{what}. This is so for half an hour now. The settings are in the inverter, so the reason is in the "
                "inverter or the battery.\n\n[Energy view](/evenpeak/energy)", "Evenpeak: the battery does not do what is set", DOMAIN + "_obey",
            )
            self._report_itself("inverter", what)
        elif not what and self._disobeyed:
            persistent_notification.async_dismiss(self.hass, DOMAIN + "_obey")
        self._disobeyed = what

    def _report_itself(self, kind: str, why: str) -> None:
        now, last = dt_util.utcnow(), self._reported.get(kind)
        if last and now - last < ONCE:
            return
        self._reported[kind] = now
        self.config_entry.async_create_background_task(self.hass, self._report_quietly(why), "evenpeak_report")

    async def _report_quietly(self, why: str) -> None:
        try:
            await self.async_report("by-itself", why)
        except Exception:  # noqa: BLE001 - a report must never stop anything else
            _LOGGER.exception("The report was not saved")

    async def async_report(self, by: str = "by-hand", why: str = "Somebody pressed the button Something is wrong", words: str = "") -> str:
        """Saves one file with the hours before now, and returns its name."""
        now, n = dt_util.now(), self.now
        facts = {
            "Evenpeak": self.version, "Running since": f"{self.started:%d %B, %H:%M}", "Home Assistant": HA_VERSION, "Mode": self.writer.sentence, "Shown on the pages": self._notes() or "nothing",
            "Measured": f"battery {n['soc']:.0f} %, house {n['load']:.0f} W, sun {n['pv']:.0f} W, grid {n['grid']:.0f} W, battery {n['battery']:.0f} W (minus is charging)"
            if n else "no readings", "Plan now": f"{self.plan[0].action}. {self.plan[0].reason}" if self.plan else "none",
        }
        if self.watchdog_text():
            facts["Watchdog"] = self.watchdog_text()
        minutes = self.box.rows()
        facts["Minutes in this file"] = f"{len(minutes)}, since {minutes[0]['time'][:16].replace('T', ' ')}" if minutes else "none"
        columns = ("time", "solar_real_w", "solar_expected_w", "solar_expected_by_the_service_w", "house_real_w", "house_expected_w")
        tables = {"minutes": minutes, "forecast-and-real": [dict(zip(columns, p)) for p in self.forecast_data()["points"]]}
        data = {
            "now": {
                **{k: v for k, v in self.page_data().items() if k not in ("track", "forecast")}, "health": self.health.report(now, bool(self.config["proxy_status"])),
                "proxy": self.health.proxy, "control": self.writer.watch.as_dict(), "waiting": self.writer.waiting, "trend": self.trend,
                "inverter_settings": {name: f"{value} {unit}".strip() for name, value, unit in self._inverter_settings().values()},
            },
            "plans": list(self.plans), "home-assistant-log": self._ha_log(),
        }
        words = " ".join(str(words).split())[:500]
        async with self._reporting:
            name = await self.hass.async_add_executor_job(
                report.save, self.folder, now, by, why, words, facts, list(self.box.checks), tables, data)
            self.reports = await self.hass.async_add_executor_job(report.names, self.folder)
        self.async_set_updated_data(None)
        return name

    def _ha_log(self) -> list:
        """Warnings of Evenpeak and Solarman that Home Assistant still has."""
        try:
            return [
                {k: x[k] for k in ("timestamp", "first_occurred", "count", "level", "name", "message", "exception")}
                for x in self.hass.data["system_log"].records.to_list() if any(w in x["name"] for w in (DOMAIN, "solarman"))
            ]
        except Exception as err:  # noqa: BLE001 - its form can change with Home Assistant
            return [{"not available": str(err)}]

    async def _ask_proxy(self) -> None:
        """The counters of the proxy. Without an answer everything else goes on."""
        async with self._status:
            status = await self._proxy()
            self.health.from_proxy(dt_util.now(), status)
            dog = status.get("watchdog") if isinstance(status, dict) else None
            if status is not None:
                self.watchdog = dog if isinstance(dog, dict) else None
            if dog and self.writer.works(dt_util.now()):
                await self._tell_watchdog({"control": True, **self.safe_settings()})
            elif dog and dog.get("state") == "watching" and (not self.controls or self.writer.watch.paused):
                await self._tell_watchdog({"control": False})  # a clean stop. Without it, silence would count
            self._watchdog_acted()

    async def _proxy(self, message: dict | None = None):
        """The status page of the proxy, or its answer to a message. None without an answer."""
        address = self.config["proxy_status"].strip()
        url = (address if address.startswith(("http://", "https://")) else f"http://{address}").rstrip("/")
        session = async_get_clientsession(self.hass)
        try:
            async with (session.get(url, timeout=5) if message is None else session.post(url + "/alive", json=message, timeout=5)) as answer:
                if message is None:
                    answer.raise_for_status()
                return await answer.json(content_type=None)
        except Exception as err:  # noqa: BLE001 - without an answer everything else goes on
            _LOGGER.debug("No answer from the proxy: %s", err)
            return None

    async def _tell_watchdog(self, message: dict) -> bool:
        answer = await self._proxy(message)
        if not isinstance(answer, dict):
            self._unheard = "It does not answer"
            return False
        self._unheard = str(answer.get("error", ""))
        if isinstance(answer.get("watchdog"), dict):
            self.watchdog = answer["watchdog"]
        return not self._unheard

    def safe_settings(self) -> dict:
        """What the watchdog writes when nothing is heard from here. The lower grid limit, because it can last over a weekend."""
        s = self.settings
        return {"safe_limit_w": int(min(s.limit_weekday_w, s.limit_weekend_w)), "safe_level": math.ceil(battery_floor(dt_util.now(), s))}

    def _watchdog_acted(self) -> None:
        dog = self.watchdog or {}
        if dog.get("state") not in ("acting", "acted") or not self.controls or self.writer.watch.paused.startswith("Stopped by hand"):
            return
        at = dt_util.as_local(dt_util.utc_from_timestamp(dog.get("acted", 0)))
        self.writer.stop(f"Nothing was heard from Evenpeak for {dog.get('minutes')} minutes, so the watchdog in the proxy began to write safe settings on {at:%d %B at %H:%M}")

    def watchdog_text(self) -> str:
        """One or two sentences for the energy page."""
        dog = self.watchdog
        if not self.controls:
            return "The watchdog of the proxy starts when Evenpeak is in control." if dog else ""
        if not dog:
            return "No watchdog: when Evenpeak stops, the inverter keeps its last settings."
        state = dog.get("state")
        if state in ("acting", "acted"):
            return "The watchdog has written safe settings." if state == "acted" else "The watchdog is writing safe settings."
        if state != "watching":
            return f"The watchdog does not watch now. {self._unheard or ('' if dog.get('ready') else 'The write door is closed')}".strip()
        forgets = "" if dog.get("remembers", True) else " It can't save its file, so a restart of the proxy ends the watch."
        return f"The watchdog is on: safe settings after {dog.get('minutes')} minutes without Evenpeak.{forgets}"

    # All settings of the inverter in a file --------------------------------------------

    def _all_settings(self) -> tuple[dict[str, tuple[str, str, str]], list[str]]:
        """Every setting that has a value now, and the names of those that have none."""
        registry, found, missing = er.async_get(self.hass), {}, []
        for entity in self.writer.ours():
            if state := self.hass.states.get(entity):
                found[entity] = (state.name, state.state, state.attributes.get("unit_of_measurement") or "")
        found.update(self._inverter_settings())
        chosen = [registry.async_get(self.config[k]) for k in (*MEASUREMENTS, *COPILOT) if self.config.get(k)]
        for device in {e.device_id for e in chosen if e and e.device_id}:
            missing += [e.entity_id for e in er.async_entries_for_device(registry, device) if e.domain in SETTING_KINDS and e.entity_id not in found]
        missing += [e for e, x in found.items() if x[1] in ("unknown", "unavailable")]
        return {e: x for e, x in found.items() if e not in missing}, sorted(set(missing))

    async def async_save_settings(self, why: str = "by-hand") -> str:
        """Saves all settings of the inverter, and returns the name of the file."""
        settings, missing = self._all_settings()
        if not settings:
            raise ValueError("Home Assistant has no settings of the inverter now")
        async with self._saving:
            name = await self.hass.async_add_executor_job(saved_files.save, self.folder, dt_util.now(), why, settings, missing)
            self.saved = await self.hass.async_add_executor_job(saved_files.names, self.folder)
        return name

    async def _save_first(self, now: datetime) -> None:
        """Once, at the first run. Waits until Solarman has read everything, but not for ever: some settings never have a value."""
        if any(n.endswith("first-run.yaml") for n in self.saved):
            return
        settings, missing = self._all_settings()
        if settings and (not missing or now - self.started > timedelta(minutes=30)):
            try:
                await self.async_save_settings("first-run")
            except (OSError, ValueError) as err:
                _LOGGER.warning("The settings of the inverter were not saved: %s", err)

    async def _save_before_control(self) -> str:
        """Before the first write. Without the file nothing is written."""
        if not self._control_saved:
            try:
                await self.async_save_settings("before-control")
            except (OSError, ValueError) as err:
                return f"The present settings of the inverter could not be saved first ({err})"
            self._control_saved = True
        return ""

    async def saved_data(self, name: str = "") -> dict:
        """For the page: the files, and what is different now from one of them."""
        name = name or (self.saved[0] if self.saved else "")
        rows = []
        if name:
            kept = await self.hass.async_add_executor_job(saved_files.load, self.folder, name)
            rows = saved_files.differences(kept, self._all_settings()[0], set(self.writer.ours()))
        return {"files": self.saved, "file": name, "rows": rows, "controls": self.controls, "state": self.writer.sentence}

    async def async_put_back(self, name: str) -> list[str]:
        """Writes the saved values of the settings that Evenpeak changes, and stops control. Returns what did not work."""
        kept = await self.hass.async_add_executor_job(saved_files.load, self.folder, name)
        if not self.controls:
            raise ValueError("Only mode: control may write to the inverter")
        await self._wake_door()
        try:
            wrong = await self.writer.restore(dt_util.now(), kept, f"{name[:10]} at {name[11:13]}:{name[13:15]}")
        except Refused as err:
            raise ValueError(str(err)) from None
        self._control_saved = False  # the next time in control gets its own file
        await self.store.async_save(self._to_save())
        self.async_set_updated_data(None)
        return wrong

    async def _wake_door(self) -> None:
        """After the watchdog has acted, the proxy lets nothing through until a person goes on."""
        if (self.watchdog or {}).get("state") in ("acting", "acted"):
            async with self._status:
                if not await self._tell_watchdog({"resume": True}):
                    raise ValueError("The proxy does not answer, so its watchdog still blocks every write. Please try again")

    async def _changed_file(self) -> bool:
        """Somebody edited the settings file: start again with it."""
        text = await self.hass.async_add_executor_job(read, path_of(self.hass))
        if text == self._text:
            return False
        self._text = text
        self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return True

    async def _minute(self, _now: datetime) -> None:
        now = dt_util.now()
        if await self._changed_file():
            return
        self.writer.check(now)
        for m in self.machines.values():
            m.sample(dt_util.utcnow(), self._watts(m.sensor))
        values = {k: self._number(k) for k in MEASUREMENTS}
        self._check_health(now, values)
        await self._black_box(now, values)
        missing = [self.config[k] for k, v in values.items() if v is None]
        if missing:
            self.problem = "No value from " + ", ".join(missing)
            self.now, self.last = {}, None
            self.async_set_updated_data(None)
            return
        reported = max(self.hass.states.get(self.config[k]).last_reported for k in MEASUREMENTS)
        if dt_util.utcnow() - reported > FROZEN:
            self.problem = f"The sensors have not changed since {dt_util.as_local(reported):%H:%M}. Check the connection to the inverter."
            self.now, self.last = {}, None
            self.async_set_updated_data(None)
            return
        soc, load, pv, grid, battery = (values[k] for k in ("soc", "load_power", "pv_power", "grid_power", "battery_power"))
        off = grid + pv + battery - load
        self.problem = (
            f"The readings do not add up by {abs(off):.0f} W. Check that the right sensors are chosen."
            if abs(off) > 1500 else ""
        )
        if self.sim_soc is None or self.controls:
            self.sim_soc = soc  # with mode: control the plan is about the real battery
        if self.last and self.command and self.now:
            seconds = (now - self.last).total_seconds()
            if 0 < seconds <= LONGEST_GAP:
                self._account(self.last, seconds, soc)
        self.history.add(now, load, pv)
        if may_be_reduced(soc, grid, battery, self.settings.max_export_w):
            self.forecast.mark_reduced(now)
        self.quarters.add(now, pv, load, grid, battery, soc, self.sim_soc)
        before = self.sudden.present() or (None, self.plan[0].load_w if self.plan else load)
        if self.sudden.add(now, load):
            self._waiting = f"House use changed from about {before[1]:.0f} to {load:.0f} W"
        new_slot = slot_start(now) != self._planned
        self.now = {"time": now.isoformat(), "soc": soc, "load": load, "pv": pv, "grid": grid, "battery": battery}
        self.last = now
        await self._check_settings(now)
        await self._save_first(now)
        if new_slot:
            self._planned = slot_start(now)  # set first, so a slow plan is not started twice
            self._waiting = ""
            await self.async_replan(now, True)
        elif self._waiting and (self._quick is None or now - self._quick >= PAUSE):
            self._quick = now
            why, self._waiting = self._waiting, ""
            await self.async_replan(now)
            await self.hass.async_add_executor_job(self._write_quick, now, why)
        self.async_set_updated_data(None)

    @property
    def controls(self) -> bool:
        return self.config["mode"] == "control"

    def _account(self, since: datetime, seconds: float, soc_now: float) -> None:
        """Book the last minute on both sides: measured, and simulated with the same house use and solar."""
        s, old = self.settings, self.now
        if self.controls:  # nothing to compare: both sides would be ours
            self.peaks["real"].add(since, old["grid"], seconds)
            self._quarter = [a + b * seconds for a, b in zip(self._quarter, (1, old["grid"], old["grid"]))]
            return
        day = self.days.setdefault(
            since.date().isoformat(),
            {"real": Totals(start_soc=old["soc"], soc=old["soc"]), "sim": Totals(start_soc=self.sim_soc, soc=self.sim_soc)},
        )
        while len(self.days) > KEEP_DAYS:
            del self.days[min(self.days)]
        result = step(self.sim_soc, old["load"], old["pv"], self.command, seconds, s)
        day["real"].add(since, old["grid"], seconds, soc_now, s)
        day["sim"].add(since, result.grid_w - min(result.unused_solar_w, s.max_export_w), seconds, result.soc, s)
        self.peaks_since = self.peaks_since or since.isoformat()
        self.peaks["real"].add(since, old["grid"], seconds)
        self.peaks["sim"].add(since, result.grid_w, seconds)
        self.sim_soc = result.soc
        self._quarter[0] += seconds
        self._quarter[1] += old["grid"] * seconds
        self._quarter[2] += result.grid_w * seconds

    async def async_replan(self, now: datetime | None = None, quarter: bool = False) -> None:
        """`quarter` is True for the plan at the start of a quarter hour. Only that one closes the averages and goes into
        the decision log, so the log has one line for each quarter hour, whatever happens in between."""
        async with self._planning:
            await self._replan(now or dt_util.now(), quarter)

    def _expected(self, utc: datetime, now: datetime) -> tuple[float | None, float, float]:
        """Solar as the service says it, solar as we expect it, and house use, for one quarter hour."""
        local = dt_util.as_local(utc)
        raw = self.solar.get(utc.replace(minute=0).isoformat())
        solar = self.history.solar(local, now) if raw is None else self.forecast.correct(local, raw)
        return raw, solar, self.history.load(local, now, self.settings.default_load_w) * self.trend

    def _house(self, now: datetime, expected: list[float]) -> tuple[list[float], list[float]]:
        """House use from now on, likely and careful. A running washing machine or dryer is added for as long as it lasts."""
        utc = dt_util.as_utc(slot_start(now))
        since, level = self.sudden.present() or (None, None)
        if since is None:
            known = sum(m.average(utc - 2 * SLOT, utc) for m in self.machines.values())
        else:
            known = sum(m.average(dt_util.as_utc(since), dt_util.utcnow() + READ_EVERY) for m in self.machines.values())
        planned = max(own.extra_watts(self.own, utc - i * SLOT) for i in range(3))
        out = [list(x) for x in self.history.surprise(now, expected, known, planned, level)]
        for m in self.machines.values():
            for i, watts in enumerate(m.remaining(dt_util.utcnow(), self.settings)[: len(expected)]):
                for course in out:
                    course[i] += watts
        for i in range(len(expected)):
            for course in out:
                course[i] += own.extra_watts(self.own, utc + i * SLOT)
        return out[0], out[1]

    async def _replan(self, now: datetime, quarter: bool) -> None:
        if self.sim_soc is None:
            return
        s = self.settings
        first = dt_util.as_utc(slot_start(now))
        self.forecast.learn(self.history.days, now.date())
        self.own = own.running(self.own, dt_util.as_utc(now))
        self.trend = self.history.trend(now)
        slots = []
        for i in range(PLAN_SLOTS):
            utc = first + i * SLOT
            local = dt_util.as_local(utc)
            raw, solar, house = self._expected(utc, now)
            if local.date() == now.date():
                self.forecast.remember(local, raw, solar, house)
            slots.append(Slot(
                local, house * (1 + s.load_safety_percent / 100), solar,
                self.storm or online.alert_at(self.alerts, utc),
                own.charge_to(self.own, utc), own.extra_watts(self.own, utc),
            ))
        peaks = self.peaks["real" if self.controls else "sim"]
        reached = {m: peaks.month(m) for m in list(peaks.months)}
        likely, careful = self._house(now, [x.load_w for x in slots])
        for x, watts in zip(slots, likely):
            x.load_w = watts
        past = [*self.history.past([x.start for x in slots]), [w - x.pv_w for w, x in zip(careful, slots)]]
        before = self.plan[0].action if self.plan else ""
        self._basis = {"made": now.isoformat(timespec="minutes"), "soc": self.sim_soc, "slots": slots, "reached": reached, "past": past, "before": before}
        self.plan = await self.hass.async_add_executor_job(
            make_plan, self.sim_soc, slots, s, reached, past, before
        )
        self.command = self.plan[0].command()
        self.short = shortage(self.sim_soc, slots, self.plan, s, now, bool(self.short))
        self._tell()
        if quarter:
            self.box.plan = self.plan[0]
            self.plans.append({"made": now.isoformat(timespec="seconds"), "columns": ["start", "action", "level", "grid_w", "house_w", "solar_w"], "slots": [
                [p.start[:16], p.action, round(p.soc), round(p.grid_w), round(p.load_w), round(p.pv_w)] for p in self.plan[:48]]})
        if self.now and quarter:
            seconds, real, sim = self._quarter
            self._quarter = [0.0, 0.0, 0.0]
            averages = (round(real / seconds), round(sim / seconds)) if seconds else (None, None)
            self.track.append([
                now.isoformat(), self.now["soc"], round(self.sim_soc, 1), *averages,
                round(self.now["load"]), round(self.now["pv"]),
            ])
            self.track = self.track[-192:]
            await self.hass.async_add_executor_job(self._write_log, now, averages)
        if self.now:
            if self.last == now or self.last is None or (now - self.last).total_seconds() < 120:
                # In the background: the inverter can need some time for each setting
                self.config_entry.async_create_background_task(
                    self.hass, self._control(now, self.plan[0], self.now["soc"]), "evenpeak_write"
                )
        await self._write_forecasts(now)
        await self.store.async_save(self._to_save())

    async def _write_forecasts(self, now: datetime) -> None:
        """Each finished day once, forecast beside real."""
        for day in sorted(self.forecast.days):
            if self.forecast.written < day < now.date().isoformat():
                rows = self.forecast.rows(day, self.history.days)
                if rows:
                    await self.hass.async_add_executor_job(self._append, f"forecast-{day[:7]}.csv", rows)
                self.forecast.written = day

    def _write_log(self, now: datetime, averages: tuple) -> None:
        """One line per decision, for the comparison after one or two weeks."""
        p, n, copilot = self.plan[0], self.now, self._copilot()
        row = {
            "time": now.isoformat(timespec="seconds"), "price_cents": p.price,
            "load_w": n["load"], "solar_w": n["pv"],
            "real_soc": n["soc"], "real_grid_w": n["grid"], "real_battery_w": n["battery"],
            "copilot_grid_limit_w": copilot["copilot_limit"], "copilot_target_soc": copilot["copilot_soc"],
            "copilot_grid_charge": copilot["copilot_charge"], "copilot_current_a": copilot["copilot_current"],
            "simulated_soc": round(self.sim_soc, 1), "plan_action": p.action, "plan_grid_limit_w": p.grid_limit_w,
            "plan_target_soc": p.target_soc, "plan_grid_charge": p.grid_charge,
            "plan_current_a": p.grid_charge_current, "plan_reason": p.reason,
            "network_block": p.block, "export_price_cents": export_price(now, self.settings),
            "real_grid_average_w": averages[0], "simulated_grid_average_w": averages[1],  # since the line before
        }
        self._append(f"decisions-{now:%Y-%m}-v3.csv", [row])

    def _write_quick(self, now: datetime, why: str) -> None:
        """Plans that were made at once after a sudden change. In their own file."""
        p = self.plan[0]
        self._append(f"quick-plans-{now:%Y-%m}.csv", [{
            "time": now.isoformat(timespec="seconds"), "why": why, "battery_soc": round(self.sim_soc, 1), "plan_action": p.action,
            "plan_grid_limit_w": p.grid_limit_w, "plan_target_soc": p.target_soc, "plan_grid_charge": p.grid_charge,
            "plan_current_a": p.grid_charge_current, "plan_reason": p.reason, "warning": self.warning,
        }])

    @property
    def warning(self) -> str:
        return sentence(self.short, self.controls) if self.short else ""

    def _tell(self) -> None:
        """A notification only when there is too little time. One for each expensive period; it goes away by itself. The pages show the newest numbers."""
        late = self.short["at"] if self.short and self.short["late"] else ""
        if late and late != self._told:
            persistent_notification.async_create(
                self.hass, self.warning + "\n\n[Battery plan](/evenpeak/plan)", "Evenpeak: battery too low for the expensive hours",
                DOMAIN + "_short",
            )
        elif not late:
            persistent_notification.async_dismiss(self.hass, DOMAIN + "_short")
        self._told = late

    def _append(self, name: str, rows: list[dict]) -> None:
        self.folder.mkdir(exist_ok=True)
        path = self.folder / name
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, rows[0].keys())
            if new:
                writer.writeheader()
            writer.writerows(rows)

    async def _control(self, now: datetime, plan, soc: float) -> None:
        await self.writer.run(now, plan, soc, self.problem.rstrip("."))
        await self.store.async_save(self._to_save())
        self.async_set_updated_data(None)

    async def async_resume_control(self) -> None:
        try:
            await self._wake_door()
        except ValueError as err:
            raise HomeAssistantError(str(err)) from None
        self.writer.resume()
        await self.async_replan()
        self.async_set_updated_data(None)

    async def async_next_step(self) -> None:
        self.writer.next_step()
        await self.async_replan()
        self.async_set_updated_data(None)

    async def async_hand_back(self) -> None:
        await self.writer.hand_back(dt_util.now())
        await self.store.async_save(self._to_save())
        self.async_set_updated_data(None)

    async def async_set_storm(self, on: bool) -> None:
        self.storm = on
        await self.async_replan()
        self.async_set_updated_data(None)

    async def async_change_plan(self, add: dict | None = None, remove: int | None = None) -> None:
        """A person adds extra power or a charge, or takes it away. ValueError says what is wrong."""
        now = dt_util.utcnow()
        self.own = own.running(self.own, now)
        if add is not None:
            changed, what = own.make(add, now, self.own), "added"
            self.own = [*self.own, changed]
        else:
            changed, what = next((c for c in self.own if c["id"] == remove), None), "removed"
            if changed is None:
                return
            self.own = [c for c in self.own if c["id"] != remove]
        local = {k: dt_util.as_local(datetime.fromisoformat(changed[k])).isoformat(timespec="minutes") for k in ("start", "end")}
        await self.hass.async_add_executor_job(self._append, f"plan-changes-{dt_util.now():%Y-%m}.csv", [{
            "time": dt_util.now().isoformat(timespec="seconds"), "what": what, "kind": changed["kind"], **local,
            "amount": changed["amount"], "unit": "W" if changed["kind"] == "load" else "%",
        }])
        self._laundry = None  # the traffic light has to know it too
        await self.async_replan()
        self.async_set_updated_data(None)

    def own_data(self) -> dict:
        """The changes a person made, and what the plan makes of each charge."""
        out, now = [], dt_util.now()
        for c in sorted(own.running(self.own, dt_util.utcnow()), key=lambda c: c["start"]):
            start, end = (dt_util.as_local(datetime.fromisoformat(c[k])) for k in ("start", "end"))
            item = {**c, "start": start.isoformat(), "end": end.isoformat()}
            slots = [p for p in self.plan if start <= datetime.fromisoformat(p.start) < end]
            if c["kind"] == "charge" and slots:
                item["reaches"] = slots[-1].soc
            if c["kind"] == "load":  # what a charge at the same time does is said there
                slots = [p for p in slots if not p.manual]
            item["grid_w"] = max((p.grid_w for p in slots), default=None)
            reached = self.peaks["real" if self.controls else "sim"].month(f"{now:%Y-%m}")
            above = [p for p in slots if p.start[:7] == f"{now:%Y-%m}" and p.grid_w > reached.get(p.block, 0) + 100]
            item["raises_peak"] = bool(above) and self.settings.power_charge
            out.append(item)
        return {"items": out, "time": now.isoformat(), "controls": self.controls}

    def _notes(self) -> str:
        """Everything the person should know, on top of both pages."""
        old = "No price list is valid today, so the last one for this season is used. Please enter the new prices." if missing(
            self.settings.prices, dt_util.now().date()) else ""
        return " ".join(x for x in (self.mistake, self.problem, self.warning, old) if x)

    # For the page and the sensors --------------------------------------------------------

    def _compared_suppliers(self) -> list[dict]:
        own = {"name": OWN, "monthly_fee": self.config["own_fee"], "prices": self.config["prices"]}
        return [own, *self.config["suppliers"]]

    async def _compare_suppliers(self, _now=None) -> None:
        """One plan at a time, because each needs some seconds of the processor: the coming hours, or else a finished day."""
        if self._calculating:
            return
        self._calculating = True
        try:
            await self._read_market()
            wanted, now = self._compared_suppliers(), dt_util.now()
            if job := self._next_coming(wanted, now):
                one, lists, basis = job
                self._coming[one["name"]] = await self.hass.async_add_executor_job(coming, one, lists, basis, self.settings)
                return
            self._turn = not self._turn  # the finished days have time, so only every second minute
            if self._turn and (job := self.suppliers.next_job(wanted, self.history.days, now.date())):
                self.suppliers.remember(job[0]["name"], job[2], await self.hass.async_add_executor_job(replay, *job, self.settings))
                self._sums = None
                await self._supplier_store.async_save(self.suppliers.days)
        finally:
            self._calculating = False

    def _next_coming(self, wanted: list[dict], now: datetime) -> tuple | None:
        """All suppliers get their plan from the same moment, once an hour."""
        if self._basis is None:
            return None
        if not self._coming_basis or now - self._coming_basis["slots"][0].start >= COMING_EVERY:
            self._coming_basis = self._basis
        basis = self._coming_basis
        days = sorted({x.start.date() for x in basis["slots"]})
        for one in wanted:
            if self._coming.get(one["name"], {}).get("made") != basis["made"] and (lists := self.suppliers.lists(one, days)):
                return one, lists, basis
        return None

    def _markets(self) -> dict[str, int]:
        return {x["market"]["sensor"]: x["market"]["step_minutes"] for x in self.config["suppliers"] if x.get("market")}

    async def _read_market(self) -> None:
        new = False
        for sensor, step in self._markets().items():
            if state := self.hass.states.get(sensor):
                found = read_market(state.attributes, dt_util.as_local(state.last_updated), step)
                new |= self.suppliers.market.remember(sensor, {dt_util.as_local(t): p for t, p in found.items()}, KEEP_DAYS)
        if new:
            await self._market_store.async_save(self.suppliers.market.days)

    async def _past_market(self) -> None:
        """The price of the last 28 days, when Home Assistant has kept an hourly average of the sensor."""
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            end = dt_util.utcnow()
            for sensor in self._markets():
                state = self.hass.states.get(sensor)
                if state is None or self.suppliers.market.complete(sensor, dt_util.now().date() - timedelta(days=2)):
                    continue
                found = await get_instance(self.hass).async_add_executor_job(
                    statistics_during_period, self.hass, end - timedelta(days=28), end, {sensor}, "hour", None, {"mean"},
                )
                hours = {dt_util.as_local(dt_util.utc_from_timestamp(r["start"])): r["mean"] for r in found.get(sensor, []) if r.get("mean") is not None}
                if hours:
                    times = price_factor(str(state.attributes.get("unit_of_measurement") or ""), list(hours.values()))
                    quarters = {t + k * SLOT: round(p * times, 4) for t, p in hours.items() for k in range(4)}
                    self.suppliers.market.remember(sensor, quarters, KEEP_DAYS, replace=False)
                    await self._market_store.async_save(self.suppliers.market.days)
        except Exception as err:  # noqa: BLE001 - only for the comparison
            _LOGGER.info("No earlier market prices available: %s", err)

    def market_sensors(self) -> list[dict]:
        """For the page Prices: the sensors that have a list of prices, with the price of now as it is understood."""
        out, now = [], dt_util.as_utc(slot_start(dt_util.now()))
        for state in self.hass.states.async_all("sensor"):
            if is_price(state.attributes):
                found = read_market(state.attributes, dt_util.as_local(state.last_updated))
                price = next((p for t, p in found.items() if dt_util.as_utc(t) == now), None)
                if found:
                    out.append({"id": state.entity_id, "name": state.name, "now": None if price is None else round(price / 100, 5)})
        return sorted(out, key=lambda x: x["name"])

    async def compared(self) -> dict:
        """Everything for the page Compare."""
        wanted, today = self._compared_suppliers(), dt_util.now().date()
        if self._sums is None:
            self._sums = await self.hass.async_add_executor_job(
                lambda: {"months": self.suppliers.months(wanted, self.settings), "course": self.suppliers.course(wanted, self.settings)})
        rows = []
        for one in wanted:
            market = one.get("market")
            rows.append({
                "name": one["name"], "fee": one["monthly_fee"], "market": bool(market), "missing": not_entered(one),
                "no_prices": self.suppliers.lists(one, [today, today + timedelta(days=1)]) is None,
                "known_until": self.suppliers.market.until(market["sensor"]) if market else None,
                "coming": self._coming.get(one["name"]),
            })
        return {**self._sums, "suppliers": rows, "busy": self.suppliers.next_job(wanted, self.history.days, today) is not None, "now": dt_util.now().isoformat()}

    def power_data(self) -> dict | None:
        """The network power charge of this month, on both sides."""
        if not self.settings.power_charge:
            return None
        name = dt_util.now().strftime("%Y-%m")
        table = network.power_table(name, {k: p.month(name) for k, p in self.peaks.items()}, self.settings)
        return {**table, "since": self.peaks_since}

    def forecast_data(self) -> dict:
        """Yesterday, today and tomorrow: [time, solar real, solar forecast, service's forecast, house real, forecast]."""
        now, points = dt_util.now(), []
        utc, end = (dt_util.as_utc(dt_util.start_of_local_day(now.date() + timedelta(days=d))) for d in (-1, 2))
        while utc < end:
            local = dt_util.as_local(utc)
            day, slot = local.date().isoformat(), slot_of(local)
            real = self.history.days.get(day, {}).get(slot)
            raw, used, house = (
                self._expected(utc, now) if local.date() > now.date()
                else self.forecast.days.get(day, {}).get(slot, (None, None, None))
            )
            values = (real and real[1], used, raw, real and real[0], house)
            points.append([local.isoformat(), *(None if v is None else round(v) for v in values)])
            utc += SLOT
        f = self.forecast
        return {
            "points": points, **f.table(self.history.days), "panels": bool(f.panels),
            "service": bool(self.solar), "days_used": f.days_used, "day_factor": f.day_factor, "better": f.better,
            "hours": {str(h): v for h, v in sorted(f.hours.items())},
        }

    def _weather_entity(self) -> str | None:
        chosen = self.config[CONF_WEATHER]  # "" means no weather
        return find_weather(self.hass) if chosen == "auto" else chosen

    def _weather(self) -> dict | None:
        """The weather for the 3D picture, from a weather entity Home Assistant already has. The planner does not use it."""
        entity = self._weather_entity()
        state = self.hass.states.get(entity) if entity else None
        if state is None or state.state == "unavailable":
            return None
        condition, clouds = state.state, state.attributes.get("cloud_coverage")
        if condition not in CONDITIONS:  # some services sometimes give no usual word; the clouds still say something
            if clouds is None:
                return None
            condition = "cloudy" if clouds >= 75 else "partlycloudy" if clouds >= 20 else "sunny"
        degrees = state.attributes.get("temperature")
        if degrees is not None and state.attributes.get("temperature_unit") == "°F":
            degrees = (degrees - 32) / 1.8
        return {"state": condition, "temperature": degrees}

    def show_data(self) -> dict:
        """Everything the energy page needs: yesterday, today and tomorrow in quarter hours, and the totals."""
        now, plan = dt_util.now(), {p.start: p for p in self.plan}
        current, days = slot_start(now), []
        for offset in (-1, 0, 1):
            date = now.date() + timedelta(days=offset)
            utc = dt_util.as_utc(dt_util.start_of_local_day(date))
            end = dt_util.as_utc(dt_util.start_of_local_day(date + timedelta(days=1)))
            name, slots = date.isoformat(), {}
            real, kept = self.quarters.rows(name), self.forecast.days.get(name, {})
            while utc < end:  # by clock time, so that the two days with a clock change also have 96 places
                local = dt_util.as_local(utc)
                k, p = slot_of(local), plan.get(local.isoformat())
                solar, house = self._expected(utc, now)[1:] if offset > 0 else kept.get(k, (None, None, None))[1:]
                slots[k] = {
                    "price": round(price(local, self.settings), 2),
                    "real": [round(v, 1) for v in real[k][:5]] if k in real else None,
                    "sim": round(real[k][5], 1) if k in real else None,
                    "plan": [p.pv_w, p.load_w, p.grid_w, p.battery_w, p.soc] if p and local > current else None,
                    "solar": None if solar is None else round(solar), "house": None if house is None else round(house),
                }
                utc += SLOT
            days.append({"day": name, "slots": [slots.get(k) for k in range(96)]})
        week = [self.days[d] for d in sorted(self.days)[-7:]]
        sun = {}
        for name in ("sunrise", "sunset"):
            at = get_astral_event_date(self.hass, name, now.date())
            local = dt_util.as_local(at) if at else None
            sun[name] = local.hour + local.minute / 60 if local else {"sunrise": 6, "sunset": 18}[name]
        return {
            "time": now.isoformat(), "now": self.now, "mode": self.writer.sentence,
            "problem": self._notes(), "storm": self.storm, "sun": sun, "weather": self._weather(),
            "alerts": online.shown(self.alerts, now),
            "limit": grid_limit(now, self.settings), "days": days, "miss": self.forecast.usual_miss(self.history.days),
            "house_miss": self.forecast.usual_house_miss(self.history.days),
            "health": {**self.health.report(now, bool(self.config["proxy_status"])), "mode": self.config["mode"], "watchdog": self.watchdog_text()},
            "box": self.box_data(now),
            "power": self.power_data(), "blocks": self._block_info(now), "heat": heat(self.history.days, now),
            "compare": {
                "days": len(week), "hours": sum(d["real"].hours for d in week),
                **{k: sum(fair_cost(d[k], self.settings) for d in week) for k in ("real", "sim")},
            },
        }

    def box_data(self, now: datetime) -> dict:
        """For the energy page: the checks of the last 24 hours, and the saved reports."""
        first = (now - timedelta(hours=24)).timestamp()
        return {
            "checks": [
                [c["time"], c["where"], c["what"], c["inverter"] != "not checked"] for c in self.box.checks
                if datetime.fromisoformat(c["time"]).timestamp() >= first
            ],
            "reports": self.reports[:5], "controls": self.controls,
        }

    def laundry_data(self) -> dict:
        """The traffic light for washing and drying, for today and tomorrow. Made once per quarter hour."""
        now = dt_util.now()
        s, utc_now = self.settings, dt_util.utcnow()
        running = {n: len(m.remaining(utc_now, s)) for n, m in self.machines.items() if m.since}
        usual = {n: m.typical() for n, m in self.machines.items()}
        runs = {n: usual[n]["profile"] if usual.get(n) else guess(s) for n in MACHINES}
        key = slot_start(now), bool(self.now), tuple(running)
        if self._laundry is None or self._laundry[0] != key:
            first = dt_util.as_utc(slot_start(now))
            end = dt_util.as_utc(dt_util.start_of_local_day(now.date() + timedelta(days=2)))
            count = int((end - first) / SLOT) + max(len(r) for r in runs.values()) - 1
            actions = {p.start: p.action for p in self.plan}
            hours = []
            for i in range(count):
                utc = first + i * SLOT
                local = dt_util.as_local(utc)
                _, solar, house = self._expected(utc, now)
                hours.append(laundry.Hour(local, house, solar, actions.get(local.isoformat(), "use")))
            for h, watts in zip(hours, self._house(now, [h.load_w for h in hours])[0]):
                h.load_w = watts
            self._laundry = key, laundry.advise(hours, self.now.get("soc"), s, runs, running)
        advice = self._laundry[1]
        return {"time": now.isoformat(), **advice, "basis": laundry.basis(usual, s), "words": laundry.words(advice, now, {
            n: dt_util.as_local(end) for n, m in self.machines.items() if (end := m.ends(utc_now))
        })}

    def _block_info(self, now: datetime) -> dict:
        """For the energy page: which blocks this season has, when they apply, and when each one comes next."""
        times = network.block_times(now.year, now.month)
        clock = now.replace(tzinfo=None)
        ahead = {b: network.next_time(clock, b) for b in times}
        return {
            "winter": network.high_season(now.month),
            "times": {str(b): t for b, t in times.items()},
            "next": {str(b): t.isoformat() if t else None for b, t in ahead.items()},
        }

    def page_data(self) -> dict:
        days = []
        for name in sorted(self.days):
            real, sim = self.days[name]["real"], self.days[name]["sim"]
            days.append({
                "day": name, "real": real.as_dict(), "sim": sim.as_dict(),
                "real_fair": fair_cost(real, self.settings), "sim_fair": fair_cost(sim, self.settings),
            })
        return {
            "subtitle": self.writer.sentence, "now": self.now, "sim_soc": self.sim_soc,
            "problem": self._notes(), "storm": self.storm,
            "alerts": online.shown(self.alerts, dt_util.now()), "fetched": self.fetched, "copilot": self._copilot(),
            "plan": [p.as_dict() for p in self.plan], "days": days, "track": self.track, "own": self.own_data(),
            "power": self.power_data(),
            "forecast": self.forecast_data(),
            "changes": self.changes.items[-60:], "settings_watched": len(self.changes.known),
        }
