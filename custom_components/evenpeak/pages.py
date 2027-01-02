"""The pages in the browser: one entry in the left menu, with a tab for each page.

The files are read from the disk when a browser asks, and their address has a mark made from their content. So after an
update that changes only the pages, loading the page again is enough.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from aiohttp import web
from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.core import HomeAssistant

from .const import DOMAIN

FOLDER = Path(__file__).parent / "show"
FILE = re.compile(r"[a-z0-9_.-]+\.(js|svg)")
KINDS = {"js": "text/javascript", "svg": "image/svg+xml"}
START = "start.js"  # the only file that a browser asks for again each time
# Addresses from before 0.16, for bookmarks. They open the same page under its new address
BEFORE = {"battery-planner": "plan", "battery-energy": "energy", "battery-laundry": "pranje", "battery-prices": "prices"}


def mark() -> str:
    """Changes when any page file changes."""
    found = hashlib.sha256()
    for path in sorted(FOLDER.iterdir()):
        if path.is_file():
            found.update(path.name.encode() + path.read_bytes())
    return found.hexdigest()[:12]


class FileView(HomeAssistantView):
    """Only the program of the pages, no data. So it needs no login, like Home Assistant's own pages."""

    url = "/evenpeak_page/{mark}/{file}"
    name = "evenpeak_page:file"
    requires_auth = False

    async def get(self, request, mark, file):
        if not FILE.fullmatch(file):
            return web.Response(status=404)
        try:
            body = await request.app["hass"].async_add_executor_job((FOLDER / file).read_bytes)
        except OSError:
            return web.Response(status=404)
        keep = "no-cache" if file == START else "public, max-age=2678400"
        return web.Response(body=body, content_type=KINDS[file.rsplit(".", 1)[1]], headers={"Cache-Control": keep})


class MarkView(HomeAssistantView):
    """Which files are on the disk now."""

    url = "/api/evenpeak/page"
    name = "api:evenpeak:page"

    async def get(self, request):
        return self.json({"mark": await request.app["hass"].async_add_executor_job(mark)})


async def async_add(hass: HomeAssistant) -> list[str]:
    """The entry in the left menu and the old addresses. Returns what has to be removed again."""
    module = f"/evenpeak_page/start/{START}"
    await async_register_panel(
        hass, frontend_url_path=DOMAIN, webcomponent_name="evenpeak-start", sidebar_title="Evenpeak",
        sidebar_icon="mdi:home-battery", module_url=module, config={},
    )
    added = [DOMAIN]
    for path, tab in BEFORE.items():
        if path not in hass.data.get("frontend_panels", {}):  # the old version may still be there
            await async_register_panel(
                hass, frontend_url_path=path, webcomponent_name="evenpeak-start", module_url=module, config={"tab": tab},
            )
            added.append(path)
    return added


def remove(hass: HomeAssistant, added: list[str]) -> None:
    for path in added:
        async_remove_panel(hass, path)
