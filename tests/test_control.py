"""Working modes inside a real Home Assistant core, against a made-up inverter."""
import csv
from datetime import timedelta

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.evenpeak.const import DOMAIN, GUESSES, MEASUREMENTS
from custom_components.evenpeak.core.control import Watch
from custom_components.evenpeak.core.config_file import defaults, dump, parse

from test_home_assistant import entry, house, section, set_states  # noqa: F401 - the fixture

P = "deye_solar_inverter_"
IDS = {
    **GUESSES, "peak_switch": f"switch.{P}grid_peak_shaving", "time_of_use": f"select.{P}time_of_use",
    "grid_switch": f"switch.{P}battery_grid_charging", "max_charge": f"number.{P}battery_max_charging_current",
}
START = "2027-01-13T10:59:30+00:00"  # Wednesday, 11:59:30 local time


class Inverter:
    """Takes the same service calls as the Solarman entities, and remembers them."""

    def __init__(self, hass) -> None:
        self.hass, self.writes, self.refuse, self.deaf = hass, [], "", False
        hass.states.async_set(IDS["copilot_limit"], 5000)
        hass.states.async_set(IDS["copilot_current"], 5)
        for n in range(1, 7):
            hass.states.async_set(f"number.{P}program_{n}_soc", 21)
            hass.states.async_set(f"select.{P}program_{n}_charging", "Disabled", {"options": ["Disabled", "Grid", "Generator", "Both"]})
        hass.states.async_set(IDS["peak_switch"], "on")
        hass.states.async_set(IDS["grid_switch"], "on")
        hass.states.async_set(IDS["time_of_use"], "Week")
        hass.states.async_set(IDS["max_charge"], 20)
        hass.services.async_register("number", "set_value", self._take)
        hass.services.async_register("select", "select_option", self._take)

    async def _take(self, call) -> None:
        entity, value = call.data["entity_id"], call.data.get("value", call.data.get("option"))
        if self.refuse and self.refuse in entity:
            raise HomeAssistantError("illegal function")
        self.writes.append((entity.split(P)[1], value))
        if not self.deaf:
            self.hass.states.async_set(entity, value, self.hass.states.get(entity).attributes)


@pytest.fixture
async def inverter(hass, entry, freezer, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Watch.__init__, "__defaults__", (None, None, "", "", 0, 3))  # after the first days
    freezer.move_to(START)
    set_states(hass, soc=40)
    return Inverter(hass)


def settings(tmp_path, **change):
    (tmp_path / DOMAIN).mkdir(exist_ok=True)
    flat = {**defaults(), **IDS, "limit_weekday_w": 5000.0, "limit_weekend_w": 5000.0, "mode": "control", "other_off": True, **change}
    text = dump(flat)
    assert not parse(text)[1]
    (tmp_path / DOMAIN / "settings.yaml").write_text(text)


async def minutes(hass, freezer, number):
    for _ in range(number):
        freezer.tick(timedelta(minutes=1))
        set_states_again(hass)
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)


def set_states_again(hass):
    for key in MEASUREMENTS:
        state = hass.states.get(GUESSES[key])
        hass.states.async_set(GUESSES[key], state.state, state.attributes, force_update=True)


async def start(hass, entry):  # noqa: F811
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return hass.data[DOMAIN]


def rows(tmp_path):
    files = list((tmp_path / DOMAIN).glob("writes-*.csv"))
    return list(csv.DictReader(files[0].open())) if files else []


@pytest.mark.parametrize("mode", ["observe", "rehearse"])
async def test_no_write_without_control(hass, entry, inverter, freezer, tmp_path, mode):  # noqa: F811
    settings(tmp_path, mode=mode)
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append(e.data))
    c = await start(hass, entry)
    await c.async_set_storm(True)
    await minutes(hass, freezer, 40)
    await c.async_hand_back()
    assert inverter.writes == [] and calls == []
    assert hass.states.get("sensor.evenpeak_control").state == {"observe": "observing", "rehearse": "rehearsing"}[mode]
    assert hass.states.get("button.evenpeak_resume_control").state == "unavailable"
    log = rows(tmp_path)
    if mode == "observe":
        assert log == []
    else:  # each change once, as if the inverter had it
        assert [(r["setting"], r["new"]) for r in log if r["setting"] == "Program 1-6 Charging"][-1:] == [("Program 1-6 Charging", "Grid")]
        assert {r["result"] for r in log} == {"rehearsal, not written"} and "rehearse" in c.page_data()["subtitle"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_control_writes_the_plan_once_and_in_order(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    settings(tmp_path)
    c = await start(hass, entry)
    await c.async_set_storm(True)  # charge now
    await minutes(hass, freezer, 20)
    names = [n for n, _ in inverter.writes]
    first = names.index("program_1_charging")
    assert names[first:first + 6] == [f"program_{n}_charging" for n in range(1, 7)]
    assert {"grid_peak_shaving", "battery_grid_charging_current", "program_6_soc"} <= set(names[:first])
    assert hass.states.get(f"select.{P}program_6_charging").state == "Grid" and hass.states.get(f"number.{P}program_3_soc").state == "100"
    limits = [v for n, v in inverter.writes if n == "grid_peak_shaving"]
    assert all(1000 <= v <= 5000 for v in limits) and all(1 <= v <= 10 for n, v in inverter.writes if "current" in n)
    assert hass.states.get("sensor.evenpeak_control").state == "in control" and c.sim_soc == 40
    assert "changes the inverter" in c.page_data()["subtitle"] and all(r["result"] == "written" for r in rows(tmp_path))
    before = len(inverter.writes)
    await minutes(hass, freezer, 30)
    assert len([w for w in inverter.writes[before:] if "program" in w[0]]) == 0  # nothing new, nothing written

    # Stopped by hand: safe settings, charging off first, then silence, also after a restart
    before = len(inverter.writes)
    await hass.services.async_call("button", "press", {"entity_id": "button.evenpeak_stop_control_leave_safe_settings"}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert inverter.writes[before] == ("program_1_charging", "Disabled")
    assert hass.states.get(f"number.{P}program_6_soc").state == "21" and hass.states.get(IDS["copilot_limit"]).state == "5000"
    before = len(inverter.writes)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await minutes(hass, freezer, 20)
    assert len(inverter.writes) == before and hass.states.get("sensor.evenpeak_control").state == "paused"
    await hass.services.async_call("button", "press", {"entity_id": "button.evenpeak_resume_control"}, blocking=True)
    await minutes(hass, freezer, 16)
    assert len(inverter.writes) > before
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_stops_when_another_program_writes(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    settings(tmp_path)
    c = await start(hass, entry)
    await c.async_set_storm(True)
    await minutes(hass, freezer, 20)
    hass.states.async_set(f"number.{P}program_4_soc", 21)  # for example Copilot
    before = len(inverter.writes)
    await minutes(hass, freezer, 30)
    assert len(inverter.writes) == before and "100/100/100/21/100/100, but 100 was written" in c.writer.watch.paused
    assert "PAUSED" in c.page_data()["subtitle"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_its_own_slow_writes_are_no_foreign_change(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    settings(tmp_path)
    c = await start(hass, entry)
    await minutes(hass, freezer, 11)
    async with c.writer._busy:  # as while the six programs are being written
        hass.states.async_set(f"number.{P}program_1_soc", 77)
        c.writer.check(dt_util.now())
        assert not c.writer.watch.paused
    c.writer.check(dt_util.now())
    assert c.writer.watch.paused
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("fault", ["refuse", "deaf"])
async def test_stops_after_a_failed_write(hass, entry, inverter, freezer, tmp_path, fault):  # noqa: F811
    """`refuse` is what the read-only proxy does."""
    setattr(inverter, fault, "program_3" if fault == "refuse" else True)
    settings(tmp_path)
    c = await start(hass, entry)
    await c.async_set_storm(True)
    await minutes(hass, freezer, 20)
    before = len(inverter.writes)
    await minutes(hass, freezer, 30)
    assert "could not be written" in c.writer.watch.paused and len(inverter.writes) == before
    assert not [w for w in inverter.writes if w[0].endswith("_charging")]  # the grid never started charging
    assert rows(tmp_path)[-1]["result"] == "failed"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("entity, value, why", [
    (IDS["peak_switch"], "off", "not switched on"), (IDS["time_of_use"], "Disabled", "Time of Use"),
    (IDS["time_of_use"], "Weekdays", "whole week"), (IDS["grid_switch"], "off", "can't charge"),
    (IDS["max_charge"], 1, "less than the 10 A"), (f"number.{P}program_5_soc", "unavailable", "No value from"),
    (GUESSES["grid_power"], "unavailable", "grid_power"),
])
async def test_waits_while_something_is_not_right(hass, entry, inverter, freezer, tmp_path, entity, value, why):  # noqa: F811
    settings(tmp_path)
    c = await start(hass, entry)
    good = hass.states.get(entity)
    before = len(inverter.writes)
    hass.states.async_set(entity, value)
    await minutes(hass, freezer, 20)
    writes = [w for w in inverter.writes[before:]]
    await c.async_set_storm(True)
    await minutes(hass, freezer, 20)
    if entity != GUESSES["grid_power"]:
        assert why in c.writer.sentence and hass.states.get("sensor.evenpeak_control").state == "waiting"
    assert [w for w in inverter.writes[before:]] == writes == []
    hass.states.async_set(entity, good.state, good.attributes)
    await minutes(hass, freezer, 20)
    assert inverter.writes[before:]  # and goes on by itself
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_change_in_the_file_is_used_and_a_mistake_is_not(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    c = await start(hass, entry)
    path = tmp_path / DOMAIN / "settings.yaml"
    flat, wrong = parse(path.read_text())  # made at the first start from the settings that were there
    assert not wrong and flat["mode"] == "observe" and flat["grid_power"] == GUESSES["grid_power"]
    text = path.read_text()
    path.write_text(text.replace("monday_to_friday: 6000", "monday_to_friday: 4800  # mine"))
    await minutes(hass, freezer, 1)
    assert hass.data[DOMAIN].settings.limit_weekday_w == 4800 and entry.options["limit_weekday_w"] == 4800
    assert "# mine" in path.read_text()  # reading does not change the file

    settings(tmp_path)
    good = path.read_text()
    path.write_text(good.replace("monday_to_friday: 5000", "monday_to_friday: 50"))
    writes = len(inverter.writes)
    await minutes(hass, freezer, 20)
    c = hass.data[DOMAIN]
    assert c.settings.limit_weekday_w == 4800 and "must be between 1000 and 50000" in c.page_data()["problem"]
    assert c.writer.mode == "observe" and len(inverter.writes) == writes

    # The settings page repairs it, and the file with the mistake is kept
    form = await section(hass, entry, "limits")
    values = form["data_schema"]({"limit_weekday_w": 4900})
    done = await hass.config_entries.options.async_configure(form["flow_id"], values)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert done["type"] == "create_entry" and parse(path.read_text())[0]["limit_weekday_w"] == 4900
    assert hass.data[DOMAIN].settings.limit_weekday_w == 4900 and not hass.data[DOMAIN].mistake
    assert path.with_name("settings-with-mistakes.yaml").exists()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_the_price_page_changes_the_file(hass, entry, inverter, freezer, tmp_path, hass_client, hass_read_only_access_token, hass_client_no_auth):  # noqa: F811
    # The file of 0.9.0, with a mode somebody chose
    settings(tmp_path, mode="rehearse")
    path = tmp_path / DOMAIN / "settings.yaml"
    text = path.read_text()
    old = "prices:\n  normal: 10\n  evening: 20\n\n"
    old_id = er.async_get(hass).async_get_or_create("sensor", DOMAIN, f"{DOMAIN}_control", suggested_object_id="evenpeak_control", config_entry=entry).entity_id
    path.write_text(text[:text.index("prices:")] + old + text[text.index("# One line for each roof side"):])
    c = await start(hass, entry)
    assert hass.states.get(old_id).state == "rehearsing"
    assert not c.mistake and c.writer.mode == "rehearse" and c.settings.prices[0].times[0][1] == 10
    assert "import: 0.1," in path.read_text() and old in path.with_name("settings-before-0.10.yaml").read_text()

    client, url = await hass_client(), "/api/evenpeak/prices"
    data = await (await client.get(url)).json()
    assert data["used"] == 0 and data["lists"][0]["times"][3]["import"] == 0.2
    data["lists"][0]["times"][3]["import"] = 0.3
    bad = [{**data["lists"][0], "from": "12-01"}, data["lists"][1]]
    before = path.read_text()
    assert "no price list for 1 November" in (await (await client.post(url, json={"lists": bad})).json())["wrong"]
    for nonsense in ({}, [], {"lists": 5}, {"lists": [1]}):
        assert (await (await client.post(url, json=nonsense)).json())["wrong"]
    assert path.read_text() == before
    assert (await (await client.post(url, json={"lists": data["lists"]})).json())["wrong"] == ""
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert c.settings.prices[0].times[3][1] == 30 and c.writer.mode == "rehearse" and inverter.writes == []
    assert parse(path.read_text())[0]["prices"][0]["times"][3]["import"] == 0.3
    assert (await (await hass_client_no_auth()).post(url, json={"lists": data["lists"]})).status == 401
    guest = await hass_client(hass_read_only_access_token)
    assert (await guest.post(url, json={"lists": data["lists"]})).status == 403 == (await guest.get(url)).status
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_control_on_the_settings_page_needs_everything(hass, entry, inverter, tmp_path):  # noqa: F811
    settings(tmp_path, mode="observe", other_off=False)
    await start(hass, entry)
    form = await section(hass, entry, "mode")
    bad = await hass.config_entries.options.async_configure(form["flow_id"], {"mode": "control", "other_off": False})
    assert bad["errors"] == {"base": "control"}
    done = await hass.config_entries.options.async_configure(form["flow_id"], {"mode": "control", "other_off": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert done["type"] == "create_entry" and hass.data[DOMAIN].writer.mode == "control"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_problems_are_counted_and_only_big_ones_give_a_notification(hass, entry, inverter, freezer, tmp_path, aioclient_mock, hass_client):  # noqa: F811
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    status = {"started": 5, "failed_tries": 0, "read_errors": 0, "write_errors": 0, "writes_refused": 0}
    aioclient_mock.get("http://192.0.2.20:1504", json=status)
    settings(tmp_path, proxy_status="192.0.2.20:1504")
    c = await start(hass, entry)
    await minutes(hass, freezer, 3)
    data = lambda: c.show_data()["health"]
    assert data()["state"] == "ok" and data()["proxy"] is True
    aioclient_mock.clear_requests()
    aioclient_mock.get("http://192.0.2.20:1504", json={**status, "read_errors": 2})
    await minutes(hass, freezer, 1)
    assert data()["state"] == "minor" and hass.states.get("sensor.evenpeak_proxy_read_errors").state == "2"
    assert "evenpeak_connection" not in notes(hass)

    aioclient_mock.clear_requests()  # the proxy is gone: nothing else stops
    aioclient_mock.get("http://192.0.2.20:1504", exc=TimeoutError())
    old = hass.states.get(GUESSES["soc"])
    hass.states.async_set(GUESSES["soc"], "unavailable")
    for i in range(22):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
        if i == 10:
            assert data()["today"]["gaps"] == 1 and "evenpeak_connection" not in notes(hass)
    assert data()["state"] == "major" and data()["proxy"] is False
    assert "no readings from the inverter" in notes(hass)["evenpeak_connection"]["message"]
    hass.states.async_set(GUESSES["soc"], old.state, old.attributes)
    await minutes(hass, freezer, 1)
    assert "evenpeak_connection" not in notes(hass)  # it goes away by itself
    lost = hass.states.get("sensor.evenpeak_lost_readings")
    assert lost.state == "1" and lost.attributes["today"] == 1 and lost.attributes["minutes_today"] >= 20
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_failed_write_is_counted(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    settings(tmp_path)
    inverter.refuse = "program_3_soc"
    c = await start(hass, entry)
    await c.async_set_storm(True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await minutes(hass, freezer, 1)
    assert "could not be written" in c.writer.watch.paused
    assert c.health.total["write_errors"] == 1 and hass.states.get("sensor.evenpeak_failed_writes").state == "1"
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("mode", ["control", "rehearse"])
async def test_an_important_setting_that_somebody_changed(hass, entry, inverter, freezer, tmp_path, mode, monkeypatch):  # noqa: F811
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    settings(tmp_path, mode=mode)
    c = await start(hass, entry)
    names = {IDS["max_charge"]: "Battery Max Charging Current", IDS["copilot_soc"]: "Program 1 SOC", f"switch.{P}beep": "Beep"}
    hass.states.async_set(f"switch.{P}beep", "on")
    monkeypatch.setattr(c, "_inverter_settings", lambda: {k: (n, hass.states.get(k).state, "") for k, n in names.items()})
    await minutes(hass, freezer, 2)
    hass.states.async_set(f"switch.{P}beep", "off")
    await minutes(hass, freezer, 1)
    assert "evenpeak_foreign" not in notes(hass)
    hass.states.async_set(IDS["max_charge"], 1)
    await minutes(hass, freezer, 1)
    if mode == "control":
        assert "Battery Max Charging Current: 20 is now 1" in notes(hass)["evenpeak_foreign"]["message"]
        assert c.show_data()["health"]["today"]["foreign"] == 1
    else:  # another controller works there, so changes are normal
        assert "evenpeak_foreign" not in notes(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_the_first_days_go_step_by_step(hass, entry, inverter, freezer, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.undo()
    settings(tmp_path, sell_evening=True)
    hass.states.async_set(f"select.{P}program_4_charging", "Grid", {"options": ["Disabled", "Grid"]})
    c = await start(hass, entry)
    button = "button.evenpeak_next_step"
    await c.async_set_storm(True)  # the plan wants all four settings
    await minutes(hass, freezer, 3)
    # Nobody would stop this charging, so nothing is written at all
    assert inverter.writes == [] and "must be Disabled" in c.writer.sentence and hass.states.get(button).state == "unavailable"
    assert not c.settings.sell_evening  # control can't sell

    hass.states.async_set(f"select.{P}program_4_charging", "Disabled", {"options": ["Disabled", "Grid"]})
    await minutes(hass, freezer, 17)
    assert {n for n, _ in inverter.writes} <= {"grid_peak_shaving"} and "Step 1 of 3" in c.page_data()["subtitle"]
    assert hass.states.get(button).state != "unavailable"

    async def press():
        inverter.writes.clear()
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
        await minutes(hass, freezer, 17)
        return {n for n, _ in inverter.writes if n != "grid_peak_shaving"}

    assert await press() == {f"program_{n}_soc" for n in range(1, 7)}
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert "Step 2 of 3" in c.page_data()["subtitle"]  # remembered
    c.storm = True
    await minutes(hass, freezer, 2)
    assert await press() >= {f"program_{n}_charging" for n in range(1, 7)}
    assert "Step" not in c.page_data()["subtitle"] and hass.states.get(button).state == "unavailable"
