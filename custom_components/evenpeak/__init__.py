"""Evenpeak.

Reads sensors, makes a plan, simulates it and compares it with the real system.
It changes the inverter only with mode: control, and only in writer.py.
"""
from __future__ import annotations

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import move, pages
from .const import DOMAIN, PLATFORMS
from .coordinator import PlannerCoordinator
from .core import report
from .core.config_file import KNOWN, check
from .core.prices import choose, compile_lists, normal
from .settings_file import async_load, async_present, backup, path_of, write

VERSION = "0.18.0"


class DataView(HomeAssistantView):
    """Gives the page its data. Needs a Home Assistant login, like every other API address."""

    url = "/api/evenpeak/data"
    name = "api:evenpeak:data"

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.page_data())


class ShowView(DataView):
    """The same for the energy page."""

    url = "/api/evenpeak/show"
    name = "api:evenpeak:show"

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.show_data())


class LaundryView(DataView):
    """The same for the washing page."""

    url = "/api/evenpeak/laundry"
    name = "api:evenpeak:laundry"

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json(coordinator.laundry_data())


class CompareView(DataView):
    """What other suppliers would cost, and the plan with their prices."""

    url = "/api/evenpeak/compare"
    name = "api:evenpeak:compare"

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json({**await coordinator.compared(), "admin": request["hass_user"].is_admin})


class OwnView(DataView):
    """Extra power and battery charges that a person adds to the plan. Everyone who can log in may use it."""

    url = "/api/evenpeak/own"
    name = "api:evenpeak:own"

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


class ReportsView(DataView):
    """The button "Something is wrong". It only saves a file. Everyone who can log in may press it."""

    url = "/api/evenpeak/reports"
    name = "api:evenpeak:reports"

    async def post(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        try:
            words = str((await request.json()).get("words", ""))
        except (ValueError, AttributeError):
            words = ""
        try:
            return self.json({"wrong": "", "name": await coordinator.async_report(words=words)})
        except OSError as err:
            return self.json({"wrong": f"The report was not saved: {err}"})

    async def get(self, request):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        return self.json({"reports": coordinator.reports})


class ReportView(DataView):
    """One saved report. It shows when somebody was at home, so only administrators get it."""

    url = "/api/evenpeak/reports/{file}"
    name = "api:evenpeak:report"

    async def get(self, request, file):
        coordinator = self.hass.data.get(DOMAIN)
        if coordinator is None:
            return self.json_message("Evenpeak is not running", 503)
        if not request["hass_user"].is_admin:
            return self.json_message("Only for administrators", 403)
        if not report.NAME.fullmatch(file):  # nothing else in the folder, and no other folder
            return self.json_message("No such report", 404)
        try:
            body = await self.hass.async_add_executor_job((coordinator.folder / report.FOLDER / file).read_bytes)
        except OSError:
            return self.json_message("No such report", 404)
        return web.Response(body=body, content_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{file}"'})


class SavedView(DataView):
    """All settings of the inverter in files: compare, save now, and put back. Putting back works only with mode: control."""

    url = "/api/evenpeak/saved"
    name = "api:evenpeak:saved"

    def _wrong(self, request):
        if self.hass.data.get(DOMAIN) is None:
            return self.json_message("Evenpeak is not running", 503)
        return None if request["hass_user"].is_admin else self.json_message("Only for administrators", 403)

    async def get(self, request):
        if wrong := self._wrong(request):
            return wrong
        try:
            return self.json({"wrong": "", **await self.hass.data[DOMAIN].saved_data(request.query.get("file", ""))})
        except ValueError as err:
            return self.json({"wrong": str(err)})

    async def post(self, request):
        if wrong := self._wrong(request):
            return wrong
        coordinator = self.hass.data[DOMAIN]
        try:
            asked = await request.json()
            if asked.get("save") is True:
                return self.json({"wrong": "", "file": await coordinator.async_save_settings()})
            if asked.get("put_back"):
                return self.json({"wrong": "", "failed": await coordinator.async_put_back(str(asked["put_back"]))})
            return self.json({"wrong": "Nothing was asked"})
        except (ValueError, AttributeError, OSError) as err:
            return self.json({"wrong": str(err)})


class PricesView(DataView):
    """The price lists, for the page Prices. Saving writes settings.yaml; nothing here reaches the inverter."""

    url = "/api/evenpeak/prices"
    name = "api:evenpeak:prices"

    def _entry(self, request) -> ConfigEntry | None:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries and request["hass_user"].is_admin else None

    async def get(self, request):
        if (entry := self._entry(request)) is None:
            return self.json_message("Only for administrators", 403)
        now = dt_util.now()
        flat = await async_present(self.hass, entry)
        lists = flat["prices"]
        used = compile_lists(lists)
        coordinator = self.hass.data.get(DOMAIN)
        sensors = coordinator.market_sensors() if coordinator else []
        return self.json({"fee": flat["own_fee"], "suppliers": flat["suppliers"], "sensors": sensors, "lists": lists, "now": now.strftime("%H:%M"), "used": used.index(choose(used, now.date()))})

    async def post(self, request):
        if (entry := self._entry(request)) is None:
            return self.json_message("Only for administrators", 403)
        try:
            asked = await request.json()
            lists = normal(asked["lists"])
            more = {KNOWN["compare", k].key: check(KNOWN["compare", k], asked[short]) for k, short in (("own_monthly_fee", "fee"), ("suppliers", "suppliers")) if short in asked}
        except (ValueError, KeyError, TypeError) as err:
            return self.json({"wrong": str(err)})
        flat = {**await async_present(self.hass, entry), "prices": lists, **more}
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
    await move.async_move(hass, entry)
    coordinator = PlannerCoordinator(hass, entry, *await async_load(hass, entry), version=VERSION)
    await coordinator.async_start()
    hass.data[DOMAIN] = coordinator

    if not hass.data.get(DOMAIN + "_web"):
        hass.data[DOMAIN + "_web"] = True
        hass.http.register_view(DataView(hass))
        hass.http.register_view(ShowView(hass))
        hass.http.register_view(LaundryView(hass))
        hass.http.register_view(CompareView(hass))
        hass.http.register_view(PricesView(hass))
        hass.http.register_view(OwnView(hass))
        hass.http.register_view(ReportsView(hass))
        hass.http.register_view(SavedView(hass))
        hass.http.register_view(ReportView(hass))
        hass.http.register_view(pages.FileView())
        hass.http.register_view(pages.MarkView())
    hass.data[DOMAIN + "_pages"] = await pages.async_add(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        pages.remove(hass, hass.data.pop(DOMAIN + "_pages"))
        await hass.data.pop(DOMAIN).async_stop()
    return ok
