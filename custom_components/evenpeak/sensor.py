"""Sensors about our own plan. All of them describe a simulation."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .core.compare import fair_cost
from .core.laundry import NAMES


def _saving(c) -> float | None:
    if not c.days:
        return None
    cents = sum(fair_cost(d["real"], c.settings) - fair_cost(d["sim"], c.settings) for d in c.days.values())
    return round(cents / 100, 2)


SENSORS = (
    ("plan_action", "Plan now", None, "mdi:battery-clock", lambda c: c.plan[0].action if c.plan else None),
    ("plan_target", "Plan target", "%", "mdi:battery-arrow-up", lambda c: c.plan[0].target_soc if c.plan else None),
    ("simulated_battery", "Simulated battery", "%", "mdi:battery-sync", lambda c: None if c.sim_soc is None else round(c.sim_soc, 1)),
    ("simulated_saving", "Simulated saving against Copilot", "EUR", "mdi:cash", _saving),
)


PROBLEMS = (("gaps", "Lost readings", "mdi:lan-disconnect"), ("write_errors", "Failed writes", "mdi:pencil-off"))
PROXY_PROBLEMS = (
    ("proxy_read_errors", "Proxy read errors", "mdi:lan-disconnect"), ("proxy_write_errors", "Proxy write errors", "mdi:pencil-off"),
    ("proxy_refused", "Proxy refused writes", "mdi:shield-lock"),
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = hass.data[DOMAIN]
    async_add_entities(ProblemSensor(c, *p) for p in PROBLEMS + (PROXY_PROBLEMS if c.config["proxy_status"] else ()))
    async_add_entities(PlannerSensor(hass.data[DOMAIN], *s) for s in SENSORS)
    async_add_entities([LaundrySensor(hass.data[DOMAIN]), WarningSensor(hass.data[DOMAIN]), ControlSensor(hass.data[DOMAIN])])


class PlannerSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, name, unit, icon, value) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = icon
        self._attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}
        self._value = value

    @property
    def native_value(self):
        return self._value(self.coordinator)


class ControlSensor(CoordinatorEntity, SensorEntity):
    """What Evenpeak does with the inverter now."""

    _attr_has_entity_name = True
    _attr_name = "Control"
    _attr_icon = "mdi:shield-check"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["observing", "rehearsing", "waiting", "in control", "paused"]
    _attr_unique_id = f"{DOMAIN}_control"
    _attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    @property
    def native_value(self):
        return self.coordinator.writer.state

    @property
    def extra_state_attributes(self):
        w = self.coordinator.writer
        return {"mode": w.mode, "why": w.watch.paused or w.waiting, "last_write": w.watch.wrote}


class ProblemSensor(CoordinatorEntity, SensorEntity):
    """A number that only goes up, so that Home Assistant can make a graph for each day."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    def __init__(self, coordinator, kind, name, icon) -> None:
        super().__init__(coordinator)
        self._kind, self._attr_name, self._attr_icon = kind, name, icon
        self._attr_unique_id = f"{DOMAIN}_{kind}"

    @property
    def native_value(self):
        return round(self.coordinator.health.total.get(self._kind, 0))

    @property
    def extra_state_attributes(self):
        h = self.coordinator.health
        out = {"today": round(h.today.get(self._kind, 0)), "last": h.last.get(self._kind), "counted_since": h.since}
        return {**out, "minutes_today": h.today.get("gap_minutes", 0)} if self._kind == "gaps" else out


class WarningSensor(CoordinatorEntity, SensorEntity):
    """For your own automation, for example a message on the phone."""

    _attr_has_entity_name = True
    _attr_name = "Battery warning"
    _attr_icon = "mdi:battery-alert"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["none", "too low", "too late to charge"]
    _attr_unique_id = f"{DOMAIN}_warning"
    _attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    @property
    def native_value(self):
        short = self.coordinator.short
        return "none" if not short else "too late to charge" if short["late"] else "too low"

    @property
    def extra_state_attributes(self):
        return {"message": self.coordinator.warning, **(self.coordinator.short or {})}


class LaundrySensor(CoordinatorEntity, SensorEntity):
    """The traffic light for washing and drying. In Slovenian, because it is made for a Slovenian home."""

    _attr_has_entity_name = True
    _attr_name = "Pranje"
    _attr_icon = "mdi:washing-machine"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(NAMES.values())
    _attr_unique_id = f"{DOMAIN}_laundry"
    _attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    @property
    def native_value(self):
        return self.coordinator.laundry_data()["words"]["name"]

    @property
    def extra_state_attributes(self):
        data = self.coordinator.laundry_data()
        w, best = data["words"], data["best"] or {}
        return {"naslov": w["head"], "razlog": w["reason"], "nasvet": w["tip"], "dela": " ".join(w["busy"]), "najbolje_od": best.get("from"), "najbolje_do": best.get("to")}
