"""Reads and writes /config/battery_planner/settings.yaml, and finds the entities for a first file."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MACHINE_WORDS, MACHINES, SOLARMAN_NAMES
from .core.config_file import FIELDS, clean, dump, is_old, parse

_LOGGER = logging.getLogger(__name__)
NAME = "settings.yaml"


def path_of(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DOMAIN)) / NAME


def read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as err:
        return f"%{err}"  # not YAML, so it is reported as a file that can't be read


def write(path: Path, flat: dict) -> None:
    """Replaces the file in one step, so a power cut never leaves half a file."""
    path.parent.mkdir(exist_ok=True)
    old = read(path)
    if old is not None and parse(old)[1]:
        os.replace(path, path.with_name("settings-with-mistakes.yaml"))  # somebody's work; not thrown away
    draft = path.with_suffix(".tmp")
    draft.write_text(dump(flat), encoding="utf-8")
    os.replace(draft, path)


def backup(flat: dict) -> dict:
    """The copy Home Assistant keeps: the last good settings, also readable by versions from before the file."""
    return {k: v for k, v in flat.items() if (k, v) != ("weather_entity", "auto")}


def find_entities(hass: HomeAssistant, near: str = "") -> dict[str, str]:
    """Entities of a Solarman inverter by their names. `near`: take only the device of this entity."""
    registry = er.async_get(hass)
    known = registry.async_get(near) if near else None
    out: dict[str, str] = {}
    for e in registry.entities.values():
        if e.disabled_by or (e.device_id != known.device_id if known and known.device_id else e.platform != "solarman"):
            continue
        for key, (domain, name) in SOLARMAN_NAMES.items():
            if e.domain == domain and e.original_name == name:
                out.setdefault(key, e.entity_id)
    return out


def find_machine(hass: HomeAssistant, words: tuple[str, ...]) -> str:
    """The power sensor of the plug whose name says washing machine or dryer."""
    devices = dr.async_get(hass)
    for e in er.async_get(hass).entities.values():
        if e.domain != "sensor" or (e.device_class or e.original_device_class) != "power" or e.disabled_by or not e.device_id:
            continue
        device = devices.async_get(e.device_id)
        if any(w in f"{device.name_by_user or device.name if device else ''} {e.name or ''}".lower() for w in words):
            return e.entity_id
    return ""


async def _first(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Settings for a new file: what was set before, and what can be found."""
    old = {**entry.data, **entry.options}
    if not old.get("soc"):
        old = {**old, **find_entities(hass)}
    found = find_entities(hass, old.get("copilot_limit") or old.get("soc") or "")
    old = {**found, **{k: v for k, v in old.items() if v not in (None, "") or k not in found}}
    kept = ((await Store(hass, 1, DOMAIN).async_load()) or {}).get("machines", {})
    for name, key in MACHINES.items():
        if key not in old:  # up to 0.8.1 the sensor in use was not always among the settings
            old[key] = kept.get(name, {}).get("sensor") or find_machine(hass, MACHINE_WORDS[name])
    return clean(old)


async def async_load(hass: HomeAssistant, entry: ConfigEntry) -> tuple[dict, str, str | None]:
    """The settings, what is wrong with the file, and its text."""
    path = path_of(hass)
    text = await hass.async_add_executor_job(read, path)
    if text is None:
        flat = await _first(hass, entry)
        await hass.async_add_executor_job(write, path, flat)
        text, wrong = await hass.async_add_executor_job(read, path), []
    else:
        flat, wrong = await hass.async_add_executor_job(parse, text)
        if not wrong and is_old(text):  # 0.9.0 had fixed times for the prices
            await hass.async_add_executor_job(os.replace, path, path.with_name("settings-before-0.10.yaml"))
            await hass.async_add_executor_job(write, path, flat)
            text = await hass.async_add_executor_job(read, path)
    if wrong:
        _LOGGER.warning("%s is not used: %s", path, "; ".join(wrong))
        flat = clean({**entry.data, **entry.options})
        # Never write to the inverter with settings that may not be what the person wants
        flat["mode"] = "observe"
        told = f"{NAME} has a mistake, so the last good settings are used, with mode: observe. {'. '.join(wrong)}."
        persistent_notification.async_create(hass, told, "Evenpeak settings", DOMAIN + "_settings")
        return flat, told, text
    persistent_notification.async_dismiss(hass, DOMAIN + "_settings")
    if backup(flat) != dict(entry.options):
        hass.config_entries.async_update_entry(entry, options=backup(flat))
    return flat, "", text


async def async_present(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """The settings in the file, or the last good ones when the file has a mistake."""
    flat, wrong = await hass.async_add_executor_job(lambda: parse(read(path_of(hass)) or ""))
    return clean({**entry.data, **entry.options}) if wrong else flat


FIELDS_OF = {s: [f for f in FIELDS if f.section == s] for s in dict.fromkeys(f.section for f in FIELDS)}
