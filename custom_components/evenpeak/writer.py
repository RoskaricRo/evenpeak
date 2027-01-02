"""The only place that changes the inverter, through the settings that Solarman shows in Home Assistant.

It works only with mode: control. With mode: rehearse it does everything except the last step, the write.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .core.control import CHARGE, KEEP, NAMES, STEPS, Watch, resting, steps, wanted
from .core.settings import Settings

_LOGGER = logging.getLogger(__name__)
SERVICES = {"limit": ("number", "set_value", "value"), "level": ("number", "set_value", "value"),
            "current": ("number", "set_value", "value"), "charging": ("select", "select_option", "option")}
ANSWER = 60  # seconds for one write
WORKS = timedelta(minutes=20)  # a plan comes at least every quarter hour; without one, control does not work any more


class Refused(Exception):
    """A write that did not work."""


class Writer:
    def __init__(self, hass: HomeAssistant, config: dict, settings: Settings, log, failed=lambda: None, before=None) -> None:
        self.hass, self.config, self.settings, self.log = hass, config, settings, log
        self.failed = failed  # is told about each write that did not work
        self.before = before  # is waited for before a write; returns why nothing may be written yet
        self.ran: datetime | None = None  # the last time the inverter was brought to the plan
        self.mode = config["mode"]
        self.watch = Watch()
        self.waiting = ""  # why nothing is written now; it goes away by itself
        self.pretend: dict = {}  # rehearsal: what the inverter would have
        self._busy = asyncio.Lock()

    # What the inverter has ------------------------------------------------------------

    def _ids(self, key: str) -> list[str]:
        """Entities of one setting. The six time programs always get the same value."""
        first = self.config[{"limit": "copilot_limit", "level": "copilot_soc", "charging": "copilot_charge", "current": "copilot_current"}[key]]
        if key in ("limit", "current"):
            return [first]
        if first.count("program_1_") != 1:
            return [first]
        return [first.replace("program_1_", f"program_{n}_") for n in range(1, 7)]

    def _state(self, entity: str) -> str | None:
        state = self.hass.states.get(entity) if entity else None
        return None if state is None or state.state in ("unknown", "unavailable") else state.state

    def have(self) -> tuple[dict, str]:
        """The four settings now, and what is missing. Different values in the six programs are shown as a text."""
        out, missing = {}, []
        for key in NAMES:
            values = []
            for entity in self._ids(key):
                value = self._state(entity)
                if value is None:
                    missing.append(entity or NAMES[key])
                    continue
                try:
                    values.append(value if key == "charging" else round(float(value)))
                except ValueError:
                    missing.append(entity)
            if values:
                out[key] = values[0] if len(set(values)) == 1 else "/".join(map(str, values))
        return out, f"No value from {', '.join(missing)}" if missing else ""

    def _obstacle(self) -> str:
        """The inverter must be set up so that the plan can work, and so that it protects the grid limit by itself."""
        for key in ("level", "charging"):
            if len(self._ids(key)) != 6:
                return f"{NAMES[key]}: the name of program 1 must contain program_1_, so that the other five can be found"
        have, missing = self.have()
        if missing:
            return missing
        if self._state(self.config["peak_switch"]) != "on":
            return "Grid Peak shaving is not switched on in the inverter, so nothing would hold the grid limit"
        if self._state(self.config["time_of_use"]) not in ("Week", "Enabled"):  # on the other days the programs do nothing
            return "Time of Use is not switched on for the whole week in the inverter"
        if self._state(self.config["grid_switch"]) != "on":
            return "Battery Grid Charging is not switched on in the inverter, so the grid can't charge the battery"
        try:
            most = float(self._state(self.config["max_charge"]))
        except (TypeError, ValueError):
            return "No value from Battery Max Charging Current"
        if most < self.settings.max_grid_charge_current:
            return f"Battery Max Charging Current is {most:g} A, less than the {self.settings.max_grid_charge_current} A the plan may use"
        for entity in self._ids("charging"):
            if not {CHARGE, KEEP} <= set(self.hass.states.get(entity).attributes.get("options", ())):
                return f"{entity} has no choices {CHARGE} and {KEEP}"
        return ""

    # Write ----------------------------------------------------------------------------

    async def run(self, now: datetime, plan, soc: float, problem: str) -> None:
        """Once per plan. Brings the inverter to the first quarter hour of the plan."""
        if self.mode not in ("rehearse", "control") or self._busy.locked():
            return
        async with self._busy:
            self.waiting = problem or self._obstacle()
            if self.waiting:
                return
            have, _ = self.have()
            allowed = STEPS[self.watch.step - 1][1]
            if self.mode == "control" and "charging" not in allowed and have["charging"] != KEEP:
                self.waiting = (
                    "In the first steps Evenpeak does not change charging from the grid, so it must be Disabled in all six programs. "
                    "Set it to Disabled in Solarman")
                return
            if self.mode == "rehearse":
                have = self.pretend or {**have, "current": have["current"]}
                todo = steps(have, wanted(plan, soc, _whole(have), self.settings))
                self.pretend = {**have, **{k: new for k, _, new in todo}}
                await self._note(now, todo, plan.reason, "rehearsal, not written")
                return
            if self._check(now):
                return
            todo = [x for x in steps(have, wanted(plan, soc, _whole(have), self.settings)) if x[0] in allowed]
            if todo and self.before and (why := await self.before()):
                self.waiting = why
                return
            await self._write(now, todo, plan.reason)
            if not self.watch.paused:
                self.ran = now

    def works(self, now: datetime) -> bool:
        """Really in control: the watchdog of the proxy hears "I am alive" only then. Not when Home Assistant runs but no plan comes."""
        return self.mode == "control" and not self.watch.paused and self.ran is not None and now - self.ran < WORKS

    def stop(self, why: str) -> None:
        """Something outside says that Evenpeak must not go on by itself."""
        if self.mode == "control" and self.watch.paused != why:
            self.watch.paused = why
            self._tell()

    def ours(self) -> dict[str, str]:
        """The entities that may be written, and which of the four settings each one is."""
        return {entity: key for key in NAMES for entity in self._ids(key) if entity}

    async def restore(self, now: datetime, saved: dict[str, tuple[str, str, str]], when: str) -> list[str]:
        """Puts the settings back that Evenpeak changes, each one as it was, and stops control. Returns what did not work."""
        if self.mode != "control" or not self.config["other_off"]:
            raise Refused("Only mode: control may write to the inverter")
        async with self._busy:
            self.watch.paused = f"Stopped by hand. The settings saved on {when} are being put back"
            keys, todo, wrong = self.ours(), [], []
            for entity, (name, value, _) in saved.items():
                if (key := keys.get(entity)) is None:
                    continue
                try:
                    todo.append((key, entity, name, value if key == "charging" else round(float(value))))
                except ValueError:
                    wrong.append(f"{name}: {value} is not a number")
            # Charging from the grid stops first and starts last
            todo.sort(key=lambda x: {"limit": 1, "current": 2, "level": 3}.get(x[0], 4 if x[3] == CHARGE else 0))
            for key, entity, name, value in todo:
                old = self._state(entity)
                if old is not None and (old == value if key == "charging" else round(float(old)) == value):
                    continue
                self.watch.allow(now, 1)  # only counted
                result = "put back"
                try:
                    await self._set(key, entity, value)
                except Exception as err:  # noqa: BLE001 - the others are still tried
                    wrong.append(f"{name}: {str(err) or type(err).__name__}")
                    self.failed()
                    result = "failed"
                await self.hass.async_add_executor_job(self.log, f"writes-{now:%Y-%m}.csv", [{
                    "time": now.isoformat(timespec="seconds"), "setting": name, "old": old, "new": value, "reason": f"Settings of {when}", "result": result}])
            self.watch.paused = f"Stopped by hand. The settings saved on {when} were put back" + (f", but not: {'; '.join(wrong)}" if wrong else "")
            return wrong

    def check(self, now: datetime) -> None:
        """Every minute with mode: control. Stops when somebody else changes what we wrote."""
        if self.mode == "control" and not self._busy.locked():  # in the middle of our own writes nothing can be compared
            self._check(now)

    def _check(self, now: datetime) -> str:
        before = self.watch.paused
        have, _ = self.have()
        if self.watch.check(now, have) and not before:
            self._tell()
        return self.watch.paused

    async def _write(self, now: datetime, todo: list, reason: str) -> None:
        if self.mode != "control" or not self.config["other_off"]:
            raise Refused("only mode: control may write")
        if not self.watch.allow(now, sum(len(self._ids(k)) for k, _, _ in todo)):
            self.watch.paused = "More settings were written today than normal use needs"
            self._tell()
            return
        for key, old, new in todo:
            try:
                for entity in self._ids(key):
                    await self._set(key, entity, new)
            except Exception as err:  # noqa: BLE001 - whatever went wrong, stop and tell
                self.watch.paused = f"{NAMES[key]} could not be written ({str(err) or type(err).__name__})"
                self.failed()
                await self._note(now, [(key, old, new)], reason, "failed")
                self._tell()
                return
            self.watch.note(now, key, new)
            await self._note(now, [(key, old, new)], reason, "written")

    async def _set(self, key: str, entity: str, value) -> None:
        domain, service, field = SERVICES[key]
        async with asyncio.timeout(ANSWER):
            await self.hass.services.async_call(domain, service, {"entity_id": entity, field: value}, blocking=True)
        shown = self._state(entity)
        if key == "charging" and shown != value or key != "charging" and (shown is None or round(float(shown)) != value):
            raise Refused(f"{entity} still shows {shown}")

    async def hand_back(self, now: datetime) -> None:
        """Safe settings, and then nothing more until a person resumes."""
        async with self._busy:
            if self.mode != "control":
                return
            have, missing = self.have()
            if missing:
                self.watch.paused = f"Stopped by hand, but safe settings could not be written. {missing}"
                self._tell()
                return
            await self._write(now, steps(have, resting(now, self.settings)), "Stopped by hand")
            if not self.watch.paused:
                self.watch.paused = "Stopped by hand, and safe settings were written"

    def can_step(self) -> bool:
        return self.mode == "control" and not self.watch.paused and not self.waiting and self.watch.step < len(STEPS)

    def next_step(self) -> None:
        if self.can_step():
            self.watch.step += 1

    def resume(self) -> None:
        self.watch.resume()
        persistent_notification.async_dismiss(self.hass, DOMAIN + "_control")

    # Tell -----------------------------------------------------------------------------

    @property
    def state(self) -> str:
        if self.mode == "observe":
            return "observing"
        if self.mode == "control" and self.watch.paused:
            return "paused"
        if self.waiting:
            return "waiting"
        return "rehearsing" if self.mode == "rehearse" else "in control"

    @property
    def sentence(self) -> str:
        """For the top of the page."""
        why = (self.watch.paused if self.mode == "control" else "") or self.waiting
        return {
            "observing": "Working mode: observe. This page only reads and plans. It changes nothing in the inverter.",
            "rehearsing": "Working mode: rehearse. What would be written is logged. Nothing is changed in the inverter.",
            "waiting": f"Working mode: {self.mode}. Nothing is written now. {why}.",
            "paused": f"Working mode: control, but PAUSED. Nothing is written until you press Resume control. {why}.",
            "in control": "Working mode: control. Evenpeak changes the inverter." + (
                f" Step {self.watch.step} of {len(STEPS)}: {STEPS[self.watch.step - 1][0]}. When Did it obey? shows no problems, press Next step."
                if self.watch.step < len(STEPS) else ""),
        }[self.state]

    async def _note(self, now: datetime, todo: list, reason: str, result: str) -> None:
        rows = [
            {"time": now.isoformat(timespec="seconds"), "setting": NAMES[k], "old": old, "new": new, "reason": reason, "result": result}
            for k, old, new in todo
        ]
        if rows:
            await self.hass.async_add_executor_job(self.log, f"writes-{now:%Y-%m}.csv", rows)

    def _tell(self) -> None:
        _LOGGER.warning("Control is paused: %s", self.watch.paused)
        persistent_notification.async_create(
            self.hass, f"{self.watch.paused}. Nothing more is written to the inverter. The settings that are there now stay. "
            "Look at the inverter, and then press Resume control on the Evenpeak device.",
            "Evenpeak has stopped controlling", DOMAIN + "_control",
        )


def _whole(have: dict) -> dict:
    """For comparing numbers: programs with different values count as unknown."""
    return {k: (v if k == "charging" or not isinstance(v, str) else -1) for k, v in have.items()}
