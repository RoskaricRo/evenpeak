"""Storm button: tells our own plan to fill the battery and keep it full. It does not touch the inverter."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([StormSwitch(hass.data[DOMAIN])])


class StormSwitch(CoordinatorEntity, SwitchEntity):
    _attr_has_entity_name = True
    _attr_name = "Storm (plan only)"
    _attr_icon = "mdi:weather-lightning"
    _attr_unique_id = f"{DOMAIN}_storm"
    _attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    @property
    def is_on(self) -> bool:
        return self.coordinator.storm

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_storm(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_storm(False)
