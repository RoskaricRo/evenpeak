"""Moves everything from battery_planner, the technical name of Evenpeak up to 0.15, to evenpeak. Runs once.

Files and learned data are copied, so the old version still works when it is turned on again. Only the entities really
move, because their history in Home Assistant belongs to the entity itself.
"""
from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .core.config_file import parse
from .settings_file import NAME, read

_LOGGER = logging.getLogger(__name__)
OLD = "battery_planner"


def old_entry(hass: HomeAssistant) -> ConfigEntry | None:
    """The old version, when it has not been moved yet."""
    return next((e for e in hass.config_entries.async_entries(OLD) if not e.disabled_by), None)


async def async_controls(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """True when the old version may write to the inverter now. Then nothing is moved."""
    text = await hass.async_add_executor_job(read, Path(hass.config.path(OLD)) / NAME)
    flat = (await hass.async_add_executor_job(parse, text))[0] if text is not None else {}
    return "control" in (entry.options.get("mode"), (flat or {}).get("mode"))


def _copy(old: Path, new: Path) -> None:
    """All files, or none: a copy that was interrupted is never taken for a full one."""
    if new.exists() or not old.is_dir():
        return
    draft = new.with_name(new.name + ".moving")
    shutil.rmtree(draft, ignore_errors=True)
    shutil.copytree(old, draft)
    os.replace(draft, new)


async def async_move(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Before Evenpeak starts for the first time. Each step can be repeated, in case Home Assistant stops in the middle."""
    old = old_entry(hass)
    if old is None:
        return
    if old.state is ConfigEntryState.LOADED and not await hass.config_entries.async_unload(old.entry_id):
        raise ConfigEntryNotReady("The old version does not stop. Restart Home Assistant")
    if old.state is ConfigEntryState.SETUP_IN_PROGRESS:
        raise ConfigEntryNotReady("The old version is starting")
    store = Store(hass, 1, DOMAIN)
    learned = await Store(hass, 1, OLD).async_load()  # the old version saves it when it stops
    if learned and not await store.async_load():
        await store.async_save(learned)
    await hass.async_add_executor_job(_copy, Path(hass.config.path(OLD)), Path(hass.config.path(DOMAIN)))
    renamed = _entities(hass, old, entry)
    hass.config_entries.async_update_entry(entry, title="Evenpeak", data=dict(old.data), options=dict(old.options))
    await hass.config_entries.async_set_disabled_by(old.entry_id, ConfigEntryDisabler.USER)
    _LOGGER.info("Moved from %s: %s", OLD, renamed)
    kept = [e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id) if f".{OLD}_" in e.entity_id]
    names = ("Sensors with a new name. Change them in your own automations and dashboards, if you use them there:\n"
             + "\n".join(f"- `{a}` is now `{b}`" for a, b in renamed)) if renamed else "No sensor got a new name, so your automations and dashboards can stay as they are."
    if kept:  # another entity has the new name already
        names += "\n\nThese keep their old name, because the new one was taken: " + ", ".join(f"`{x}`" for x in sorted(kept))
    persistent_notification.async_create(
        hass, "Settings, logs, learned data and the history of the sensors are here. The logs are now in "
        f"`/config/{DOMAIN}`. Reload this page once (Ctrl+F5).\n\n"
        f"{names}\n\nThe old version is turned off, and its files in `/config/{OLD}` stay as "
        "they were. Delete them only after some days without problems.", "Evenpeak has moved", DOMAIN + "_moved",
    )


@callback
def _entities(hass: HomeAssistant, old: ConfigEntry, new: ConfigEntry) -> list[tuple[str, str]]:
    """The same entities under the new version. Home Assistant's recorder follows a renamed entity with its history."""
    registry, renamed = er.async_get(hass), []
    for e in er.async_entries_for_config_entry(registry, old.entry_id):
        unique = e.unique_id.replace(OLD, DOMAIN, 1)
        if registry.async_get_entity_id(e.domain, DOMAIN, unique):
            continue
        hass.states.async_remove(e.entity_id)  # the "unavailable" that the old version left behind
        registry.async_update_entity_platform(
            e.entity_id, DOMAIN, new_config_entry_id=new.entry_id, new_unique_id=unique, new_device_id=None
        )
        name = e.entity_id.replace(f".{OLD}_", f".{DOMAIN}_", 1)
        if name != e.entity_id and registry.async_get(name) is None and hass.states.get(name) is None:
            registry.async_update_entity(e.entity_id, new_entity_id=name)
            renamed.append((e.entity_id, name))
    return sorted(renamed)
