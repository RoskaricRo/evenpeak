"""Setup, and the settings page. The page changes the same file that can be edited by hand."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import move
from .const import COPILOT, DOMAIN, GUESSES, MEASUREMENTS
from .core.config_file import MODES, SECTIONS, clean, parse, together
from .core.online import parse_panels
from .settings_file import FIELDS_OF, async_present, backup, find_entities, path_of, read, write


def _entity(kind: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=kind.split(",")))


def _form(section: str, have: dict) -> vol.Schema:
    out = {}
    for f in FIELDS_OF[section]:
        if f.kind in ("amount", "whole"):
            out[vol.Required(f.key, default=have[f.key])] = selector.NumberSelector(
                selector.NumberSelectorConfig(min=f.low, max=f.high, step=1 if f.kind == "whole" else "any", mode="box")
            )
        elif f.kind == "yes":
            out[vol.Required(f.key, default=have[f.key])] = bool
        elif f.kind == "mode":
            out[vol.Required(f.key, default=have[f.key])] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(MODES), translation_key="mode", mode="list")
            )
        elif f.key == "weather_entity":  # auto is a word, not an entity
            out[vol.Optional(f.key, description={"suggested_value": have[f.key]})] = str
        elif f.kind in ("text", "panels"):
            out[vol.Optional(f.key, description={"suggested_value": have[f.key]})] = str
        else:  # suggested, not default, so that the field can be emptied
            out[vol.Optional(f.key, description={"suggested_value": have[f.key]})] = _entity(f.kind)
    return vol.Schema(out)


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Evenpeak", data=user_input)
        if move.old_entry(self.hass):
            return await self.async_step_move()
        text = await self.hass.async_add_executor_job(read, path_of(self.hass))
        if text is not None and not (await self.hass.async_add_executor_job(parse, text))[1]:
            return self.async_create_entry(title="Evenpeak", data={})  # a good settings file is already there
        found, fields = find_entities(self.hass), {}
        for key in (*MEASUREMENTS, *COPILOT):
            needed = key in MEASUREMENTS
            guess = found.get(key) or (GUESSES[key] if self.hass.states.get(GUESSES[key]) else None)
            name = vol.Required(key, default=guess) if needed and guess else (vol.Required if needed else vol.Optional)(
                key, description={"suggested_value": guess}
            )
            fields[name] = _entity("sensor" if needed else "number,select,sensor")
        return self.async_show_form(step_id="user", data_schema=vol.Schema(fields))

    async def async_step_move(self, user_input=None):
        """The version up to 0.15 is here under its old technical name. Everything is taken over when the entry starts."""
        old = move.old_entry(self.hass)
        if old and await move.async_controls(self.hass, old):
            return self.async_abort(reason="controls")
        if user_input is not None:
            return self.async_create_entry(title="Evenpeak", data={})
        return self.async_show_form(step_id="move", data_schema=vol.Schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(entry):
        return Options()


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=[s for s in SECTIONS if s != "compare"])

    async def async_step_prices(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=dict(self.config_entry.options))
        return self.async_show_form(step_id="prices", data_schema=vol.Schema({}))

    async def _section(self, section: str, user_input: dict | None):
        flat = await async_present(self.hass, self.config_entry)
        errors = {}
        if user_input is not None:
            new = {**flat, **{f.key: user_input.get(f.key, "") for f in FIELDS_OF[section]}}
            try:
                parse_panels(new["panels"])
            except ValueError:
                errors["panels"] = "panels"
            if not errors:
                kept = clean(new)
                bad = [f.key for f in FIELDS_OF[section] if kept[f.key] != new[f.key]]
                problems = together({**new, **({} if bad else kept)})
                if bad:
                    errors[bad[0]] = "value"
                elif problems:
                    errors["base"] = "control" if new["mode"] == "control" else "together"
                else:
                    await self.hass.async_add_executor_job(write, path_of(self.hass), kept)
                    return self.async_create_entry(data=backup(kept))
            flat = {**new}
        return self.async_show_form(step_id=section, data_schema=_form(section, flat), errors=errors)


def _step(section: str):
    async def step(self, user_input=None):
        return await self._section(section, user_input)

    return step


for _name in SECTIONS:
    if _name in ("prices", "compare"):  # has its own page, with a table
        continue
    setattr(Options, f"async_step_{_name}", _step(_name))
