"""Evenpeak.

Reads sensors, makes a plan, simulates it and compares it with the real system.
It changes the inverter only with mode: control, and only in writer.py.
"""
from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS
from .coordinator import PlannerCoordinator
from .core.prices import choose, compile_lists, normal
from .settings_file import async_load, async_present, backup, path_of, write

VERSION = "0.12.0"
PANEL_JS = "/battery_planner_static/panel.js"
SHOW = f"/battery_planner_static/show-{VERSION}"  # the version is in the address, so no old file stays in a browser


class DataView(HomeAssistantView):
    """Gives the page its data. Needs a Home Assistant login, like every other API address."""

    url = "/api/battery_planner/data"
    name = "api:battery_planner:data"

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.page_data())


class ShowView(DataView):
    """The same for the energy page."""

    url = "/api/battery_planner/show"
    name = "api:battery_planner:show"

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.show_data())


class LaundryView(DataView):
    """The same for the washing page."""

    url = "/api/battery_planner/laundry"
    name = "api:battery_planner:laundry"

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.laundry_data())


class OwnView(DataView):
    """Extra power and battery charges that a person adds to the plan. Everyone who can log in may use it."""

    url = "/api/battery_planner/own"
    name = "api:battery_planner:own"

    async def post(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        try:
            asked = await request.json()
            await coordinator.async_change_plan(asked.get("add"), asked.get("remove"))
        except (ValueError, AttributeError) as err:
            return self.json({"wrong": str(err)})
        return self.json({"wrong": ""})

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.own_data())


class PricesView(DataView):
    """The price lists, for the page Prices. Saving writes settings.yaml; nothing here reaches the inverter."""

    url = "/api/battery_planner/prices"
    name = "api:battery_planner:prices"

    def _entry(self, request) -> ConfigEntry | None:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries and request["hass_user"].is_admin else None

    async def get(self, request):
        if (entry := self._entry(request)) is None:
            return self.json_message("Only for administrators", 403)
        now = dt_util.now()
        lists = (await async_present(self.hass, entry))["prices"]
        used = compile_lists(lists)
        return self.json({"lists": lists, "now": now.strftime("%H:%M"), "used": used.index(choose(used, now.date()))})

    async def post(self, request):
        if (entry := self._entry(request)) is None:
            return self.json_message("Only for administrators", 403)
        try:
            lists = normal((await request.json())["lists"])
        except (ValueError, KeyError, TypeError) as err:
            return self.json({"wrong": str(err)})
        flat = {**await async_present(self.hass, entry), "prices": lists}
        await self.hass.async_add_executor_job(write, path_of(self.hass), flat)
        self.hass.config_entries.async_update_entry(entry, options=backup(flat))  # starts again with the new prices
        return self.json({"wrong": ""})


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Up to 0.1.1 the summer midday price was the export price by mistake (0.19 instead of 4.09 cents)."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        options = dict(entry.options)
        if options.get("price_midday_summer") == 0.19:
            options["price_midday_summer"] = 4.09
        hass.config_entries.async_update_entry(entry, options=options, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if entry.title.startswith("Battery Planner"):  # its name before 0.10.0
        hass.config_entries.async_update_entry(entry, title="Evenpeak")
    coordinator = PlannerCoordinator(hass, entry, *await async_load(hass, entry), version=VERSION)
    await coordinator.async_start()
    hass.data[DOMAIN] = coordinator

    if not hass.data.get(DOMAIN + "_web"):
        hass.data[DOMAIN + "_web"] = True
        hass.http.register_view(DataView(hass))
        hass.http.register_view(ShowView(hass))
        hass.http.register_view(LaundryView(hass))
        hass.http.register_view(PricesView(hass))
        hass.http.register_view(OwnView(hass))
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(PANEL_JS, str(Path(__file__).parent / "panel.js"), False),
                StaticPathConfig(SHOW, str(Path(__file__).parent / "show"), True),
            ]
        )
    await async_register_panel(
        hass, frontend_url_path="battery-planner", webcomponent_name="battery-planner-panel",
        sidebar_title="Battery plan", sidebar_icon="mdi:battery-clock", module_url=f"{PANEL_JS}?v={VERSION}",
    )
    await async_register_panel(
        hass, frontend_url_path="battery-energy", webcomponent_name="battery-planner-show",
        sidebar_title="Energy view", sidebar_icon="mdi:home-lightning-bolt", module_url=f"{SHOW}/show.js",
    )
    await async_register_panel(
        hass, frontend_url_path="battery-laundry", webcomponent_name="battery-planner-laundry",
        sidebar_title="Pranje", sidebar_icon="mdi:washing-machine", module_url=f"{SHOW}/laundry.js",
    )
    await async_register_panel(  # not in the left menu: it is opened from Configure and from Energy view
        hass, frontend_url_path="battery-prices", webcomponent_name="battery-planner-prices",
        module_url=f"{SHOW}/prices.js", require_admin=True,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        async_remove_panel(hass, "battery-planner")
        async_remove_panel(hass, "battery-energy")
        async_remove_panel(hass, "battery-laundry")
        async_remove_panel(hass, "battery-prices")
        await hass.data.pop(DOMAIN).async_stop()
    return ok
