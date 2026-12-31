"""What protects the inverter when something stops: the watchdog of the proxy, and the saved settings."""
import json
from datetime import timedelta

import pytest
import yaml
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.battery_planner.const import DOMAIN
from custom_components.battery_planner.core import saved

from test_control import IDS, P, inverter, minutes, rows, settings, start  # noqa: F401 - the fixture
from test_home_assistant import entry  # noqa: F401 - the fixture

URL = "http://192.0.2.20:1504"


class Proxy:
    """Answers like the status page of pysolarmanproxy-write 1.2."""

    def __init__(self, mock) -> None:
        self.dog = {"state": "idle", "minutes": 15, "acted": 0, "ready": True, "remembers": True}
        self.heard, self.wrong, self.gone = [], "", False
        mock.get(URL, side_effect=self.get)
        mock.post(URL + "/alive", side_effect=self.post)

    def _answer(self, method, url, data, code=200):
        if self.gone:
            raise TimeoutError
        return AiohttpClientMockResponse(method, url, status=code, json=data)

    async def get(self, method, url, data):
        return self._answer(method, url, {"started": 5, "failed_tries": 0, "read_errors": 0, "write_errors": 0, "writes_refused": 0, "watchdog": self.dog})

    async def post(self, method, url, data):
        if self.wrong:
            return self._answer(method, url, {"error": self.wrong, "watchdog": self.dog}, 400)
        if not self.gone:
            self.heard.append(data)
            if data.get("resume"):
                self.dog["state"] = "idle"
            elif self.dog["state"] in ("idle", "watching"):
                self.dog["state"] = "watching" if data["control"] else "idle"
        return self._answer(method, url, {"watchdog": self.dog})


@pytest.fixture
def proxy(aioclient_mock):
    return Proxy(aioclient_mock)


def card(c):
    return c.show_data()["health"]["watchdog"]


async def test_it_says_that_it_is_alive_only_while_it_really_controls(hass, entry, inverter, freezer, tmp_path, proxy):  # noqa: F811
    settings(tmp_path, proxy_status="192.0.2.20:1504", limit_weekend_w=4500.0)
    c = await start(hass, entry)
    await minutes(hass, freezer, 3)
    assert proxy.heard[-1] == {"control": True, "safe_limit_w": 4500, "safe_level": 30}  # the lower limit, and the winter reserve
    assert "watchdog is on: safe settings after 15 minutes" in card(c)
    number = len(proxy.heard)
    await minutes(hass, freezer, 3)
    assert len(proxy.heard) == number + 3  # each minute

    # Home Assistant runs, but there are no plans any more: then it must be silent, so that the watchdog acts
    c.writer.ran = dt_util.now() - timedelta(minutes=21)
    c.async_replan = _nothing
    number = len(proxy.heard)
    await minutes(hass, freezer, 3)
    assert len(proxy.heard) == number and proxy.dog["state"] == "watching"

    # A clean stop is told
    await c.async_hand_back()
    await minutes(hass, freezer, 1)
    assert proxy.heard[-1] == {"control": False} and "does not watch now" in card(c)
    number = len(proxy.heard)
    await minutes(hass, freezer, 3)
    assert len(proxy.heard) == number
    assert await hass.config_entries.async_unload(entry.entry_id)


async def _nothing(*_):
    pass


@pytest.mark.parametrize("mode", ["observe", "rehearse"])
async def test_without_control_nobody_is_watched(hass, entry, inverter, freezer, tmp_path, proxy, mode):  # noqa: F811
    settings(tmp_path, mode=mode, proxy_status="192.0.2.20:1504")
    c = await start(hass, entry)
    await minutes(hass, freezer, 5)
    assert proxy.heard == [] and "starts when Evenpeak is in control" in card(c)
    proxy.dog["state"] = "watching"  # it was in control before, and somebody changed the mode
    await minutes(hass, freezer, 1)
    assert proxy.heard == [{"control": False}] and inverter.writes == []
    proxy.dog["state"] = "acted"
    await minutes(hass, freezer, 2)
    assert len(proxy.heard) == 1 and not c.writer.watch.paused
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_after_the_watchdog_it_waits_for_a_person(hass, entry, inverter, freezer, tmp_path, proxy):  # noqa: F811
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    settings(tmp_path, proxy_status="192.0.2.20:1504")
    c = await start(hass, entry)
    await minutes(hass, freezer, 3)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=40))
    proxy.dog.update(state="acted", acted=int(dt_util.utcnow().timestamp()) - 1200)
    before = len(inverter.writes)
    c = await start(hass, entry)
    await minutes(hass, freezer, 20)
    assert "Nothing was heard from Evenpeak for 15 minutes" in c.writer.watch.paused and "13 January at 12:2" in c.writer.watch.paused
    assert "watchdog" in notes(hass)["battery_planner_control"]["message"] and len(inverter.writes) == before
    assert len(c.reports) == 1 and "has written safe settings" in card(c)

    proxy.gone = True  # the door would let nothing through, so it stays paused
    with pytest.raises(HomeAssistantError):
        await c.async_resume_control()
    assert c.writer.watch.paused
    proxy.gone = False
    await c.async_resume_control()
    await hass.async_block_till_done(wait_background_tasks=True)
    await minutes(hass, freezer, 2)
    assert {"resume": True} in proxy.heard and not c.writer.watch.paused and proxy.dog["state"] == "watching"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_proxy_that_does_not_listen_or_has_no_watchdog(hass, entry, inverter, freezer, tmp_path, proxy):  # noqa: F811
    settings(tmp_path, proxy_status="192.0.2.20:1504")
    proxy.wrong = "192.0.2.30 is not in PROXY_WRITE_CLIENTS"
    c = await start(hass, entry)
    await minutes(hass, freezer, 3)
    assert "does not watch now. 192.0.2.30 is not in" in card(c) and not c.writer.watch.paused
    proxy.dog = None  # an older version
    await minutes(hass, freezer, 1)
    assert card(c).startswith("No watchdog") and not c.writer.watch.paused
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_the_settings_are_saved_once_and_before_control(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    folder = tmp_path / DOMAIN / "inverter-settings"
    settings(tmp_path, mode="rehearse")
    hass.states.async_set(f"number.{P}program_3_soc", "unavailable")
    c = await start(hass, entry)
    await minutes(hass, freezer, 5)
    assert c.saved == []  # Solarman has not read everything yet
    hass.states.async_set(f"number.{P}program_3_soc", 21)
    await minutes(hass, freezer, 5)
    assert len(c.saved) == 1 and c.saved[0].endswith("first-run.yaml") and inverter.writes == []
    data = yaml.safe_load((folder / c.saved[0]).read_text())
    assert len(data["settings"]) == 14 and {x["value"] for x in data["settings"] if "charging" in x["entity"] and "program" in x["entity"]} == {"Disabled"}
    assert await hass.config_entries.async_unload(entry.entry_id)

    settings(tmp_path)
    hass.states.async_set(IDS["copilot_limit"], 3210)
    c = await start(hass, entry)
    await minutes(hass, freezer, 20)
    assert [n.split("-", 4)[-1] for n in c.saved] == ["before-control.yaml", "first-run.yaml"] and inverter.writes
    kept = saved.load(tmp_path / DOMAIN, c.saved[0])
    assert kept[IDS["copilot_limit"]][1] == "3210"  # as it was before the first write
    assert await hass.config_entries.async_unload(entry.entry_id)
    c = await start(hass, entry)  # still in control after a restart: no new file with our own values
    await minutes(hass, freezer, 20)
    assert len(c.saved) == 2
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_nothing_is_written_without_the_file(hass, entry, inverter, freezer, tmp_path, monkeypatch):  # noqa: F811
    settings(tmp_path)

    def full(*_):
        raise OSError("disk full")

    monkeypatch.setattr(saved, "save", full)
    c = await start(hass, entry)
    await minutes(hass, freezer, 20)
    assert inverter.writes == [] and "could not be saved first (disk full)" in c.writer.sentence
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_put_everything_back(hass, entry, inverter, freezer, tmp_path, hass_client, hass_client_no_auth, hass_read_only_access_token):  # noqa: F811
    for n in (2, 3):  # not all six the same: each one gets its own value back
        hass.states.async_set(f"number.{P}program_{n}_soc", 20 + n * 10)
    inverter_options = hass.states.get(f"select.{P}program_4_charging").attributes
    hass.states.async_set(f"select.{P}program_4_charging", "Grid", inverter_options)
    before = {s.entity_id: s.state for s in hass.states.async_all(("number", "select", "switch"))}
    settings(tmp_path)
    c = await start(hass, entry)
    await c.async_set_storm(True)
    await minutes(hass, freezer, 5)
    client, api = await hass_client(), "/api/battery_planner/saved"
    file = next(n for n in c.saved if "before-control" in n)
    data = await (await client.get(api, params={"file": file})).json()
    assert data["controls"] and data["files"] == c.saved and data["rows"] and all(r["button"] for r in data["rows"])
    inverter.writes.clear()
    assert await (await client.post(api, json={"put_back": file})).json() == {"wrong": "", "failed": []}
    assert {k: v for k, v in before.items()} == {k: _as(before[k], hass.states.get(k).state) for k in before}
    kinds = [w for w in inverter.writes if "charging" in w[0] and "program" in w[0]]
    assert inverter.writes[: len(kinds)] == kinds and {v for _, v in kinds} == {"Disabled"}  # charging stops first; program 4 had it already
    assert c.writer.state == "paused" and c.writer.watch.paused.startswith("Stopped by hand") and "were put back" in c.writer.watch.paused
    assert {r["result"] for r in rows(tmp_path)} == {"written", "put back"} and c.reports == []
    written = len(inverter.writes)
    await minutes(hass, freezer, 20)
    assert len(inverter.writes) == written  # it stays stopped
    assert (await (await client.get(api, params={"file": file})).json())["rows"] == []

    # One that the inverter refuses does not stop the others
    hass.states.async_set(IDS["copilot_limit"], 1111)
    hass.states.async_set(IDS["copilot_current"], 9)
    inverter.refuse = "grid_peak_shaving"
    answer = await (await client.post(api, json={"put_back": file})).json()
    assert len(answer["failed"]) == 1 and "illegal function" in answer["failed"][0] and float(hass.states.get(IDS["copilot_current"]).state) == 5
    assert "but not" in c.writer.watch.paused

    for bad in ("../settings.yaml", "settings.yaml", "2020-01-01-000000-by-hand.yaml"):
        assert "no such file" in (await (await client.post(api, json={"put_back": bad})).json())["wrong"]
    assert (await (await client.post(api, json={"save": True})).json())["file"] == c.saved[0]
    guest = await hass_client(hass_read_only_access_token)
    assert (await guest.get(api)).status == 403 and (await guest.post(api, json={"put_back": file})).status == 403
    assert (await (await hass_client_no_auth()).post(api, json={})).status == 401
    assert await hass.config_entries.async_unload(entry.entry_id)


def _as(like, value):
    return like if saved._plain(like) == saved._plain(value) else value


@pytest.mark.parametrize("mode", ["observe", "rehearse"])
async def test_put_back_writes_nothing_without_control(hass, entry, inverter, freezer, tmp_path, mode, hass_client):  # noqa: F811
    settings(tmp_path, mode=mode)
    c = await start(hass, entry)
    await minutes(hass, freezer, 2)
    hass.states.async_set(IDS["copilot_limit"], 1234)
    client = await hass_client()
    answer = await (await client.post("/api/battery_planner/saved", json={"put_back": c.saved[0]})).json()
    assert "Only mode: control" in answer["wrong"] and inverter.writes == []
    page = await (await client.get("/api/battery_planner/saved")).json()
    assert [(r["saved"], r["now"]) for r in page["rows"]] == [("5000", "1234")] and not page["controls"]
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_the_files(tmp_path):
    now = dt_util.parse_datetime("2027-01-13T11:00:00+01:00")
    old = {"number.a": ("Čas", "10", "A"), "select.b": ("Work Mode", "Zero Export", ""), "number.p": ("Grid Power Factor", "1", "")}
    first = saved.save(tmp_path, now, "first-run", old, ["number.x"])
    for i in range(1, 25):
        saved.save(tmp_path, now + timedelta(seconds=i), "by-hand", old, [])
    assert len(saved.names(tmp_path)) == 21 and saved.names(tmp_path)[-1] == first
    assert saved.load(tmp_path, first) == old
    new = {"number.a": ("Čas", "10.0", "A"), "select.b": ("Work Mode", "Selling First", ""), "number.p": ("Grid Power Factor", "2", "")}
    assert [(r["name"], r["saved"], r["now"], r["button"]) for r in saved.differences(old, new, {"number.a"})] == [("Work Mode", "Zero Export", "Selling First", False)]
    assert [(r["name"], r["now"], r["button"]) for r in saved.differences(old, {}, {"number.a"})] == [("Čas", None, True), ("Work Mode", None, False)]
    (tmp_path / "inverter-settings" / first).write_text("settings: 5")
    with pytest.raises(ValueError, match="can't be read"):
        saved.load(tmp_path, first)
    assert json.dumps(saved.names(tmp_path))
