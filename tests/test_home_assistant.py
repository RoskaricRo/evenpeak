"""Runs the integration inside a real Home Assistant core."""
import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.evenpeak.const import DOMAIN, GUESSES, MEASUREMENTS
from custom_components.evenpeak.core import online


def set_states(hass, soc=50, battery=-3000, grid=5500, load=2500, pv=0):
    for key, value in zip(MEASUREMENTS, (soc, battery, grid, load, pv)):
        hass.states.async_set(GUESSES[key], value, {"unit_of_measurement": "%" if key == "soc" else "W"})
    hass.states.async_set(GUESSES["copilot_limit"], 6000)


@pytest.fixture
async def house(hass, aioclient_mock, tmp_path, hass_storage):
    hass.config.config_dir = str(tmp_path)
    await hass.config.async_set_time_zone("Europe/Ljubljana")
    hass.config.latitude, hass.config.longitude = 46.05, 14.5  # the city, for sunrise and sunset
    aioclient_mock.get("https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-slovenia", exc=TimeoutError)  # offline
    set_states(hass)
    assert await async_setup_component(hass, "http", {})


@pytest.fixture
async def entry(hass, house):
    e = MockConfigEntry(domain=DOMAIN, data={**{k: GUESSES[k] for k in MEASUREMENTS}, "copilot_limit": GUESSES["copilot_limit"]})
    e.add_to_hass(hass)
    return e


@pytest.mark.freeze_time("2026-12-28T12:00:30+00:00")
async def test_runs_offline_and_calls_no_service(hass, entry, freezer, hass_client, hass_client_no_auth, hass_storage, tmp_path):
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append(e.data))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(20):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    real, sim = c.days["2026-12-28"]["real"], c.days["2026-12-28"]["sim"]
    assert real.hours == pytest.approx(20 / 60, abs=0.02) == sim.hours
    assert real.import_kwh == pytest.approx(5.5 * real.hours, rel=0.01)
    assert real.cost_cents == pytest.approx(real.import_kwh * 14.02, rel=0.01)
    assert real.network_cents == pytest.approx(real.import_kwh * 2.907, rel=0.01)
    assert sim.max_grid_w <= 6000
    assert hass.states.get("sensor.evenpeak_plan_now").state in ("charge", "hold", "use")
    assert (await (await hass_client_no_auth()).get("/api/evenpeak/data")).status == 401
    data = await (await (await hass_client()).get("/api/evenpeak/data")).json()
    panels = hass.data["frontend_panels"]
    assert [p for p, x in panels.items() if x.sidebar_title == "Evenpeak"] == ["evenpeak"] and not panels["evenpeak"].require_admin
    assert panels["battery-laundry"].config["tab"] == "pranje" and not panels["battery-laundry"].sidebar_title  # an old bookmark
    start = await (await hass_client_no_auth()).get(panels["evenpeak"].config["_panel_custom"]["module_url"])
    assert start.status == 200 and start.headers["Cache-Control"] == "no-cache"
    assert (await (await hass_client_no_auth()).get("/api/evenpeak/page")).status == 401
    mark = (await (await (await hass_client()).get("/api/evenpeak/page")).json())["mark"]
    panel = f"/evenpeak_page/{mark}/show.js"
    assert (await (await hass_client()).get(f"/evenpeak_page/{mark}/THREE-LICENSE")).status == 404
    assert (await (await hass_client()).get(f"/evenpeak_page/{mark}/..%2Fconst.py")).status in (400, 404)
    for file in ("app.js", "plan.js", "own.js", "box.js", "saved.js", "show.js", "laundry.js", "scene.js", "charts.js", "flat.js", "weather.js", "three.module.min.js", "prices.js"):
        page = await (await hass_client()).get(panel.replace("show.js", file))
        assert page.status == 200 and "javascript" in page.content_type
    assert (await (await hass_client_no_auth()).get("/api/evenpeak/show")).status == 401
    assert (await (await hass_client_no_auth()).get("/api/evenpeak/laundry")).status == 401
    wash = await (await (await hass_client()).get("/api/evenpeak/laundry")).json()
    state = hass.states.get("sensor.evenpeak_pranje")
    assert state.state == wash["words"]["name"] in ("zelena", "rumena", "rdeča")
    assert wash["starts"][-1][0].startswith("2026-12-29T23:45") and state.attributes["nasvet"] and not wash["price_only"]
    show = await (await (await hass_client()).get("/api/evenpeak/show")).json()
    assert [d["day"] for d in show["days"]] == ["2026-12-27", "2026-12-28", "2026-12-29"]
    assert all(len(d["slots"]) == 96 for d in show["days"])
    today = show["days"][1]["slots"]
    assert today[52]["real"] == [0, 2500, 5500, -3000, 50] and today[53]["plan"] is None  # 13:00 measured, 13:15 is now
    assert today[54]["real"] is None and today[54]["plan"][1] == data["plan"][1]["load_w"]
    assert show["days"][2]["slots"][47]["plan"] and show["power"]["blocks"][0]["real"] == 5500
    assert 7 < show["sun"]["sunrise"] < 8.5 and 15.5 < show["sun"]["sunset"] < 17 and show["miss"] is None
    assert len(data["plan"]) == 144 and data["copilot"]["copilot_limit"] == "6000" and not data["problem"]
    with open(next((tmp_path / DOMAIN).glob("decisions-*.csv"))) as f:
        assert len(rows := list(csv.DictReader(f))) == 2
    assert float(rows[1]["real_grid_average_w"]) == 5500 and rows[1]["simulated_grid_average_w"] != ""
    assert data["track"][-1][3] == 5500 and 0 < data["track"][-1][4] <= sim.max_grid_w + 1
    power = data["power"]
    assert power["month"] == "2026-12" and [b["block"] for b in power["blocks"]] == [1, 2, 3, 4]
    assert power["blocks"][0]["real"] == 5500 and power["blocks"][1]["real_billed"] == 5.5
    assert calls == []

    c.alerts = [{"start": "2026-12-28T18:00:00+00:00", "end": "2026-12-29T08:59:00+00:00", "event": "Severe Wind Warning", "area": "North"}]
    assert [x["alerts"][0]["when"] for x in (c.show_data(), c.page_data())] == ["from Monday 19:00 to Tuesday 09:59"] * 2
    c.alerts = []

    # The storm button belongs to our own plan only
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.evenpeak_storm_plan_only"}, blocking=True)
    assert c.plan[0].alert and c.plan[0].action == "charge"
    assert [(x["domain"], x["service"]) for x in calls] == [("switch", "turn_on")]

    # Sensors gone: say so, count nothing, and come back
    before = real.hours
    hass.states.async_set(GUESSES["grid_power"], "unavailable")
    for _ in range(3):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
    assert c.laundry_data()["price_only"]
    assert "grid_power" in c.problem and real.hours - before < 0.02
    set_states(hass)

    # The connection hangs: all values stay, but nothing reports any more
    freezer.tick(timedelta(minutes=25))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "have not changed since" in c.problem and real.hours - before < 0.02
    set_states(hass)

    # Home Assistant stopping saves everything
    hass.bus.async_fire("homeassistant_final_write")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass_storage[DOMAIN]["data"]["days"]["2026-12-28"]["real"]["hours"] == real.hours

    # A restart keeps the simulated battery and the totals
    soc = c.sim_soc
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.data[DOMAIN].sim_soc == soc and hass.data[DOMAIN].days["2026-12-28"]["real"].hours == real.hours
    assert hass.data[DOMAIN].storm and hass.data[DOMAIN].peaks["real"].month("2026-12") == {1: 5500}
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_update_from_0_1_1_keeps_data_and_corrects_the_price(hass, aioclient_mock, entry, hass_storage):
    old = {"import_kwh": 9, "cost_cents": 130, "evening_kwh": 0, "max_grid_w": 6400, "over_limit_minutes": 0, "soc": 60, "start_soc": 50, "hours": 7}
    today = dt_util.now().date().isoformat()
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": {
        "history": {}, "sim_soc": 44, "track": [], "days": {today: {"real": dict(old), "sim": dict(old)}}}}
    hass.config_entries.async_update_entry(entry, options={"price_midday_summer": 0.19, "price_evening": 25})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert c.settings.prices[1].times[1][1] == 4.09 and c.settings.prices[0].times[3][1] == 25
    assert c.sim_soc == 44 and c.days[today]["real"].import_kwh == 9
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_lists_changed_settings_of_the_inverter(hass, aioclient_mock, entry, freezer, tmp_path, hass_client):
    solarman = MockConfigEntry(domain="solarman")
    solarman.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=solarman.entry_id, identifiers={("solarman", "1")})

    def add(kind, name, value, disabled=None):
        e = er.async_get(hass).async_get_or_create(
            kind, "solarman", name, device_id=device.id, original_name=name, disabled_by=disabled,
            suggested_object_id="deye_solar_inverter_" + name.lower().replace(" ", "_"))
        if not disabled:
            hass.states.async_set(e.entity_id, value)
        return e.entity_id

    hass.states.async_remove(GUESSES["soc"])  # frees the id for the registered sensor
    add("sensor", "Battery", 50)  # the chosen sensor leads to the device
    current, switch = add("number", "Battery Max Charging Current", 20), add("switch", "Battery Grid Charging", "off")
    slots = [add("select", f"Program {i} Charging", "Disabled") for i in range(1, 7)]
    add("number", "Battery Float", None, er.RegistryEntryDisabler.USER)
    set_states(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert len(c.changes.known) == 8 and not c.changes.items

    async def minute():
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)

    hass.states.async_set(switch, "unavailable")
    await minute()
    assert not c.changes.items
    hass.states.async_set(switch, "on")
    hass.states.async_set(current, 1)
    for s in slots:
        hass.states.async_set(s, "Grid")
    await minute()
    assert {(x["setting"], x["old"], x["new"]) for x in c.changes.items} == {
        ("Battery Max Charging Current", "20", "1"), ("Battery Grid Charging", "off", "on"), ("Program 1-6 Charging", "Disabled", "Grid")}
    with open(next((tmp_path / DOMAIN).glob("setting-changes-*.csv"))) as f:
        assert len(rows := list(csv.DictReader(f))) == 3 and rows[0]["soc"] == "50.0"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    data = await (await (await hass_client()).get("/api/evenpeak/data")).json()
    assert len(data["changes"]) == 3 and data["settings_watched"] == 8
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_form(hass):
    set_states(hass)
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert form["type"] == "form" and "soc" in {str(k) for k in form["data_schema"].schema}
    assert form["data_schema"]({})["soc"] == GUESSES["soc"]  # pre-filled when the entity exists


async def section(hass, entry, name):
    """Opens one part of the settings page."""
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] == "menu"
    return await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": name})


async def test_options(hass, aioclient_mock, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    options = await section(hass, entry, "solar")
    values = options["data_schema"]({})
    bad = await hass.config_entries.options.async_configure(options["flow_id"], {**values, "panels": "x"})
    assert bad["errors"] == {"panels": "panels"}
    options = await section(hass, entry, "prices")  # only the way to the page with the table
    assert (await hass.config_entries.options.async_configure(options["flow_id"], {}))["type"] == "create_entry"
    texts = json.loads((Path(__file__).parents[1] / "custom_components/evenpeak/strings.json").read_text())
    assert "(/evenpeak/prices)" in texts["options"]["step"]["prices"]["description"]
    options = await section(hass, entry, "battery")
    values = options["data_schema"]({})
    done = await hass.config_entries.options.async_configure(options["flow_id"], {**values, "winter_reserve_soc": 40})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert done["type"] == "create_entry" and hass.data[DOMAIN].settings.winter_reserve_soc == 40
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_after_an_update_it_asks_to_reload_the_browser_only_when_wanted(hass, aioclient_mock, entry, hass_storage, tmp_path):
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "evenpeak_updated" not in notes(hass)  # a new installation has nothing old
    assert await hass.config_entries.async_unload(entry.entry_id)
    version = hass_storage[DOMAIN]["data"].pop("version")  # as saved by 0.10.0
    file = tmp_path / DOMAIN / "settings.yaml"
    text = file.read_text()
    assert "  after_update: false" in text
    file.write_text(text[: text.index("# Notifications about problems")])  # as written by an older version
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "evenpeak_updated" not in notes(hass) and hass.data[DOMAIN].config["tell_update"] is False
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "notifications"})
    done = await hass.config_entries.options.async_configure(menu["flow_id"], {"tell_update": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert done["type"] == "create_entry" and "  after_update: true" in file.read_text()
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass_storage[DOMAIN]["data"].pop("version")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert version in notes(hass).pop("evenpeak_updated")["title"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[DOMAIN]["data"]["version"] == version
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "evenpeak_updated" not in notes(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-29T08:00:00+00:00")
async def test_machines_from_their_plugs(recorder_mock, hass, aioclient_mock, entry, freezer, hass_client, hass_storage):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.tasks import ImportStatisticsTask
    from homeassistant.components.recorder.db_schema import StatisticsShortTerm
    from homeassistant.components.recorder import get_instance
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    washer = "sensor.a_plug_power"
    now = dt_util.utcnow()
    begin = now - timedelta(hours=8)
    course = [1] * 12 + [1900] * 4 + [200] * 14 + [1] * 66
    get_instance(hass).queue_task(ImportStatisticsTask(
        {"source": "recorder", "statistic_id": washer, "name": None, "unit_of_measurement": "W", "unit_class": "power",
         "has_mean": True, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False},
        [{"start": begin + timedelta(minutes=5 * i), "mean": w, "min": w, "max": w} for i, w in enumerate(course)],
        StatisticsShortTerm,
    ))
    await async_wait_recording_done(hass)
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append(e.data))
    hass.states.async_set(washer, 1, {"unit_of_measurement": "W", "device_class": "power"})
    # Up to 0.8.1 the sensor could be in the kept data only
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": {"machines": {
        "washer": {"sensor": washer, "runs": []}, "dryer": {"sensor": "sensor.another_plug_power", "runs": []}}}}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    usual = c.machines["washer"].typical()
    assert usual["minutes"] == 90 and usual["runs"] == 1 and c.machines["dryer"].typical() is None
    expected = c.plan[2].load_w

    hass.states.async_set(washer, 1900, {"unit_of_measurement": "W", "device_class": "power"})
    set_states(hass, load=4400)
    for _ in range(16):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
        hass.states.async_set(washer, 1900, {"unit_of_measurement": "W", "device_class": "power"}, force_update=True)
    wash = await (await (await hass_client()).get("/api/evenpeak/laundry")).json()
    assert wash["running"] == ["washer"] and wash["words"]["busy"] == ["Pralni stroj dela, konča okoli 10:31."]
    assert "izmerjeno 1 h 30 min" in wash["basis"] and "Sušilec: ocena 2 h 0 min" in wash["basis"]
    assert hass.states.get("sensor.evenpeak_pranje").attributes["dela"].startswith("Pralni stroj dela")
    assert c.plan[2].load_w < expected + 700  # the wash ends its heating soon, so it is not taken for a lasting high use
    assert calls == []

    assert await hass.config_entries.async_reload(entry.entry_id)  # the runs are kept
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(hass.data[DOMAIN].machines["washer"].runs) == 1

    # The form offers the plugs. An emptied field stays empty
    options = await section(hass, entry, "washing")
    offered = {str(k): (k.description or {}).get("suggested_value") for k in options["data_schema"].schema}
    assert offered["washer_power"] == washer and offered["dryer_power"] == "sensor.another_plug_power"
    await hass.config_entries.options.async_configure(options["flow_id"], options["data_schema"]({}))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.data[DOMAIN].machines == {}
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-29T10:00:00+00:00")
async def test_weather_for_the_picture(recorder_mock, hass, aioclient_mock, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert c.show_data()["weather"] is None  # no weather entity
    hass.states.async_set("weather.a_station", "rainy", {"temperature": 41, "temperature_unit": "°F"})
    assert c.show_data()["weather"] == {"state": "rainy", "temperature": 5}
    hass.states.async_set("weather.forecast_home", "snowy", {"temperature": -2.4, "temperature_unit": "°C"})
    assert c.show_data()["weather"] == {"state": "snowy", "temperature": -2.4}
    hass.states.async_set("weather.forecast_home", "unavailable")
    hass.states.async_set("weather.a_station", "unknown")
    assert c.show_data()["weather"] is None
    # ARSO comes first, also when it gives only the clouds
    hass.states.async_set("weather.forecast_home", "sunny")
    arso = {"temperature": 9.5, "temperature_unit": "°C", "attribution": "Vir podatkov: Agencija RS za okolje", "cloud_coverage": 90}
    hass.states.async_set("weather.z_station", "fog", arso)
    assert c.show_data()["weather"] == {"state": "fog", "temperature": 9.5}
    hass.states.async_set("weather.z_station", "ni podatka", arso)
    assert c.show_data()["weather"]["state"] == "cloudy"
    hass.states.async_remove("weather.z_station")

    # The form offers what works; the choice is used, and an emptied field means no weather
    hass.states.async_set("weather.a_station", "fog")
    hass.states.async_set("weather.forecast_home", "sunny")
    for chosen, state in (("weather.a_station", "fog"), (None, None)):
        options = await section(hass, entry, "weather")
        values = options["data_schema"]({"weather_entity": chosen} if chosen else {})
        await hass.config_entries.options.async_configure(options["flow_id"], values)
        await hass.async_block_till_done(wait_background_tasks=True)
        weather = hass.data[DOMAIN].show_data()["weather"]
        assert (weather and weather["state"]) == state
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_file_with_past_hours(recorder_mock, hass, aioclient_mock, entry, tmp_path):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    station = MockConfigEntry(domain="arso")
    station.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=station.entry_id, identifiers={("arso", "1")}, name="ARSO Weather")
    make = er.async_get(hass).async_get_or_create
    make("weather", "arso", "w", device_id=device.id, suggested_object_id="arso")
    sun = make("sensor", "arso", "s", device_id=device.id, original_device_class="irradiance", suggested_object_id="sun").entity_id
    make("sensor", "arso", "r", device_id=device.id, original_device_class="precipitation", suggested_object_id="rain")
    hass.states.async_set("weather.arso", "sunny")
    first = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(days=200)
    for name, unit, kind, value in ((GUESSES["pv_power"], "kW", "power", 1.5), (sun, "W/m²", None, 109)):
        async_import_statistics(
            hass,
            {"source": "recorder", "statistic_id": name, "name": None, "unit_of_measurement": unit, "unit_class": kind,
             "has_mean": True, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False},
            [{"start": first + timedelta(hours=i), "mean": value, "min": value, "max": value} for i in range(3)],
        )
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    with open(next((tmp_path / DOMAIN).glob("past-hours.csv"))) as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and rows[0]["start_utc"] == first.strftime("%Y-%m-%d %H:%M")
    assert rows[0][GUESSES["pv_power"]] == "1500.0" and rows[0][sun] == "109.0" and rows[0][GUESSES["load_power"]] == ""
    assert "sensor.rain" not in rows[0]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_form_finds_a_plug_by_its_name(hass, entry):
    from custom_components.evenpeak.settings_file import find_machine
    from custom_components.evenpeak.const import MACHINE_WORDS

    matter = MockConfigEntry(domain="matter")
    matter.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=matter.entry_id, identifiers={("matter", "1")}, name="A plug")
    dr.async_get(hass).async_update_device(device.id, name_by_user="Sušilec")
    for kind, unit in (("energy", "kWh"), ("power", "W")):
        er.async_get(hass).async_get_or_create("sensor", "matter", kind, device_id=device.id, original_device_class=kind, suggested_object_id="odd_" + kind)
    assert find_machine(hass, MACHINE_WORDS["dryer"]) == "sensor.odd_power" and find_machine(hass, MACHINE_WORDS["washer"]) == ""


async def test_learns_from_earlier_statistics(recorder_mock, hass, aioclient_mock, entry):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    first = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(days=3)
    for key, watts in (("load_power", 1800), ("pv_power", 700)):
        async_import_statistics(
            hass,
            {"source": "recorder", "statistic_id": GUESSES[key], "name": None, "unit_of_measurement": "W",
             "unit_class": "power", "has_mean": True, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False},
            [{"start": first + timedelta(hours=i), "mean": watts, "min": watts, "max": watts} for i in range(48)],
        )
    await async_wait_recording_done(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert len(c.history.days) >= 3
    assert c.plan[60].load_w == pytest.approx(1800 * 1.15, abs=2) and c.plan[60].pv_w == 700
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-28T21:30:30+00:00")
async def test_forecast_beside_real_data(recorder_mock, hass, aioclient_mock, entry, freezer, tmp_path):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    # Eight past days, 2000 W from the panels at midday. The service said 340 W/m2 x 10 kWp x 0.85 = 2890 W.
    first = datetime(2026, 12, 20, tzinfo=UTC)
    hours = [first + timedelta(hours=i) for i in range(24 * 8)]
    sunny = [9 <= h.hour < 14 for h in hours]
    values = {"load_power": lambda s: 1000, "pv_power": lambda s: 2000 if s else 0, "grid_power": lambda s: 1500,
              "battery_power": lambda s: -2500 if s else -500, "soc": lambda s: 60}
    for key, of in values.items():
        power = key != "soc"
        async_import_statistics(
            hass,
            {"source": "recorder", "statistic_id": GUESSES[key], "name": None, "unit_of_measurement": "W" if power else "%",
             "unit_class": "power" if power else None, "has_mean": True, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False},
            [{"start": h, "mean": of(s), "min": of(s), "max": of(s)} for h, s in zip(hours, sunny)],
        )
    await async_wait_recording_done(hass)
    times = [first + timedelta(hours=i) for i in range(24 * 12)]
    aioclient_mock.get(online.SOLAR_URL, json={"hourly": {
        "time": [f"{t + timedelta(hours=1):%Y-%m-%dT%H:%M}" for t in times],
        "global_tilted_irradiance": [340 if 9 <= t.hour < 14 else 0 for t in times]}})
    hass.config_entries.async_update_entry(entry, options={"panels": "10,30,180"})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    asked = [call[1].query for call in aioclient_mock.mock_calls if "open-meteo" in str(call[1])]
    assert [q["past_days"] for q in asked] == ["0", "28"]
    assert c.forecast.filled and c.forecast.days_used == 8 and 0.69 < c.forecast.day_factor < 0.8
    noon = next(p for p in c.plan if p.start == "2026-12-29T12:00:00+01:00")
    assert noon.pv_w == pytest.approx(2890 * c.forecast.hours[12], abs=1) and noon.pv_w < 2300

    for _ in range(100):  # over midnight, until 00:10
        set_states(hass)
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(c.forecast.days["2026-12-29"]) == 96
    assert c.forecast.days["2026-12-29"][48][0] == 2890
    used = c.forecast.days["2026-12-29"][48][1]
    assert used == pytest.approx(noon.pv_w, abs=30)  # the past days are one day older now, so they count a little less
    with open(tmp_path / DOMAIN / "forecast-2026-12.csv") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["time"] == "2026-12-28 22:30" and len(rows) == 6 and rows[0]["house_real_w"] == "2500"
    data = json.loads(json.dumps(c.page_data()))["forecast"]
    assert len(data["points"]) == 288 and data["points"][0][0] == "2026-12-28T00:00:00+01:00"
    assert data["points"][96 + 48][2:4] == [used, 2890] and data["points"][96 + 48][1] is None
    assert data["points"][192 + 48][3] == 2890 and data["days_used"] == 8
    assert await hass.config_entries.async_reload(entry.entry_id)  # a restart does not ask for past days again
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [call[1].query["past_days"] for call in aioclient_mock.mock_calls if "open-meteo" in str(call[1])].count("28") == 1
    assert hass.data[DOMAIN].forecast.hours == c.forecast.hours
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-28T14:00:00+00:00")
async def test_a_person_changes_the_plan(hass, aioclient_mock, entry, hass_client, hass_client_no_auth, tmp_path):
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append(e.data))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    url, c = "/api/evenpeak/own", hass.data[DOMAIN]
    assert (await (await hass_client_no_auth()).post(url, json={"remove": 1})).status == 401
    client = await hass_client()

    async def send(body):
        answer = await client.post(url, json=body)
        assert answer.status == 200
        return (await answer.json())["wrong"]

    before = [p.load_w for p in c.plan]
    assert await send({"add": {"kind": "load", "watts": 2500, "hours": 4}}) == ""
    assert [round(p.load_w - b) for p, b in zip(c.plan, before)] == [2500] * 16 + [0] * 128
    assert "15 minutes" in await send({"add": {"kind": "charge", "target": 90, "hours": 0}})
    assert await send([1]) and await send({"add": "x"})
    assert await send({"add": {"kind": "charge", "target": 90, "hours": 2, "start": c.plan[4].start}}) == ""
    assert [p.manual for p in c.plan[:14]] == [False] * 4 + [True] * 8 + [False] * 2
    shown = await (await client.get(url)).json()
    assert [i["kind"] for i in shown["items"]] == ["load", "charge"] and shown["items"][1]["reaches"] == c.plan[11].soc
    assert (await (await client.get("/api/evenpeak/data")).json())["own"]["items"] == shown["items"]
    assert (await client.get("/api/evenpeak/laundry")).status == 200

    assert await hass.config_entries.async_reload(entry.entry_id)  # both are kept
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    assert len(c.own) == 2 and c.plan[4].manual
    assert await send({"remove": 2}) == "" and await send({"remove": 77}) == ""
    assert not any(p.manual for p in c.plan) and c.plan[0].extra_w == 2500
    lines = (Path(hass.config.path(DOMAIN)) / "plan-changes-2026-12.csv").read_text().splitlines()
    assert [x.split(",")[1:3] for x in lines[1:]] == [["added", "load"], ["added", "charge"], ["removed", "charge"]]
    assert not [x for x in calls if x["domain"] not in ("persistent_notification",)]  # nothing goes to the inverter
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-28T16:02:00+00:00")
async def test_a_sudden_change_gets_a_new_plan_and_a_warning(hass, aioclient_mock, entry, freezer, hass_client):
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c, folder = hass.data[DOMAIN], Path(hass.config.path(DOMAIN))
    c.sim_soc = 40.0

    async def minute(load, soc=None):
        freezer.tick(timedelta(seconds=60))
        old = hass.states.get(c.config["load_power"])
        hass.states.async_set(c.config["load_power"], load, {**old.attributes, "n": freezer().isoformat()})
        grid, solar, battery = (float(hass.states.get(c.config[k]).state) for k in ("grid_power", "pv_power", "battery_power"))
        hass.states.async_set(c.config["grid_power"], load - solar - battery, hass.states.get(c.config["grid_power"]).attributes)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

    lines = lambda: len((next(folder.glob("decisions-*.csv"))).read_text().splitlines())
    for _ in range(4):
        await minute(800)
    first, logged = c.plan, lines()
    await minute(5500)
    assert c.plan is first  # one value can be a mistake
    await minute(5500)
    assert c.plan is not first and c.plan[0].load_w > first[0].load_w + 2000
    assert lines() == logged and c._quarter[0] > 0  # the decision log and its averages do not notice it
    quick = (folder / "quick-plans-2026-12.csv").read_text().splitlines()
    assert len(quick) == 2 and "House use changed from about" in quick[1]
    assert c.short["late"] and hass.states.get("sensor.evenpeak_battery_warning").state == "too late to charge"
    assert "simulated battery" in notes(hass)["evenpeak_short"]["message"]
    assert "not enough time" in (await (await (await hass_client()).get("/api/evenpeak/data")).json())["problem"]

    c.sim_soc = 100.0  # solved
    await c.async_replan()
    assert "evenpeak_short" not in notes(hass) and not c.warning
    for _ in range(9):
        await minute(5500)
    assert lines() == logged + 1  # one line for the new quarter hour
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-28T12:00:30+00:00")
async def test_a_warning_that_is_taken_back_is_in_the_log(hass, entry, aioclient_mock):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    c.alerts = [{"start": "2026-12-28T18:00:00+00:00", "end": "2026-12-29T08:59:00+00:00", "event": "Severe Wind Warning", "area": "North"}]
    await c._fetch()  # no answer: the warning stays, and nothing is written
    assert c.alerts and not list(c.folder.glob("warnings-*"))
    aioclient_mock.clear_requests()
    aioclient_mock.get(online.ALERT_URL, text="<feed xmlns='http://www.w3.org/2005/Atom'></feed>")
    await c._fetch()
    with (c.folder / "warnings-2026-12.csv").open() as f:
        row, = csv.DictReader(f)
    assert not c.alerts and row["what"] == "removed early" and row["start"] == "2026-12-28T19:00+01:00" and row["time"].startswith("2026-12-28T13:00")
