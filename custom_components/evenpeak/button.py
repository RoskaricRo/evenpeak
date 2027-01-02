"""Three buttons for mode: control, and one that saves a report."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c = hass.data[DOMAIN]
    async_add_entities([
        ControlButton(c, "resume", "Resume control", "mdi:play", c.async_resume_control),
        ControlButton(c, "hand_back", "Stop control, leave safe settings", "mdi:hand-back-left", c.async_hand_back),
        NextButton(c, "next_step", "Next step", "mdi:debug-step-over", c.async_next_step),
        ReportButton(c, "report", "Something is wrong", "mdi:alert-box", c.async_report),
    ])


class ControlButton(CoordinatorEntity, ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, name, icon, action) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self._attr_name, self._attr_icon, self._action = name, icon, action
        self._attr_device_info = {"identifiers": {(DOMAIN, "planner")}, "name": "Evenpeak", "configuration_url": "homeassistant://evenpeak/prices"}

    @property
    def available(self) -> bool:
        return self.coordinator.config["mode"] == "control"

    async def async_press(self) -> None:
        await self._action()


class NextButton(ControlButton):
    """The first days: allows one more of the settings."""

    @property
    def available(self) -> bool:
        return self.coordinator.writer.can_step()


class ReportButton(ControlButton):
    """Saves one file with the last hours. It works in every mode and changes nothing."""

    available = True
