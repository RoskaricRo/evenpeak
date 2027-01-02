"""Other suppliers: the settings, the calculation of a day, and the page."""
from datetime import date, datetime, timedelta, timezone

import pytest
from homeassistant.util import dt as dt_util

from custom_components.evenpeak.const import DOMAIN
from custom_components.evenpeak.core.config_file import defaults, dump, parse
from custom_components.evenpeak.core.prices import EXAMPLE
from custom_components.evenpeak.core.settings import Settings
from custom_components.evenpeak.core.suppliers import Suppliers, check, coming, missing, replay
from custom_components.evenpeak.core.market import Market, factor, read
from custom_components.evenpeak.core.planner import Slot

from test_control import inverter, minutes, rows, settings, start  # noqa: F401 - the fixture
from test_home_assistant import entry, house  # noqa: F401 - the fixture


def flat(name, price, fee=0.0):
    return {"name": name, "monthly_fee": fee, "prices": [
        {"name": "All year", "from": "01-01", "to": "12-31", "vat_percent": 22, "times": [{"from": "00:00", "to": "24:00", "import": price, "export": 0.05}]}]}


def market(name, buy=0.01, sell=-0.01, fee=0.0, sensor="sensor.market"):
    return {"name": name, "monthly_fee": fee, "market": {"sensor": sensor, "step_minutes": 15, "import_extra": buy, "export_extra": sell, "vat_percent": 22}}


def test_the_file_keeps_the_suppliers():
    good = {**defaults(), "own_fee": 1.5, "suppliers": check([flat("A & B", 0.2, 3), flat("C", 0.1), market("M"), market("N", sell=None, fee=None)])}
    for f in ("soc", "battery_power", "grid_power", "load_power", "pv_power"):
        good[f] = "sensor.x"
    assert parse(dump(good)) == (good, [])
    assert parse(dump({**good, "suppliers": []}))[0]["suppliers"] == []
    for bad, why in (([flat("A", 0.1), flat("A", 0.2)], "twice"), ([flat("", 0.1)], "name"), ([flat("A", 0.1, -1)], "monthly_fee"), ([flat("A", 9)], "A: "), ([{**flat("A", 1), **market("A")}], "not both"), ([market("A", sensor="x")], "sensor"), ([market("A", buy=None)], "number"), ("x", "list")):
        with pytest.raises(ValueError, match=why):
            check(bad)


def test_the_same_days_with_other_prices():
    s, all_ = Settings(), Suppliers()
    wanted = [{"name": "", "monthly_fee": 0.0, "prices": EXAMPLE}, *check([flat("Cheap", 0.05, 31), flat("Dear", 0.40)])]
    day = {i: [1000.0, 3000.0 if 40 <= i < 56 else 0.0] for i in range(96)}
    history = {"2027-01-04": day, "2027-01-05": {k: v for k, v in day.items() if k not in (7, 8)}, "2027-01-06": {1: [1, 1]}, "2027-01-07": day}
    order = []
    while job := all_.next_job(wanted, history, date(2027, 1, 7)):
        order.append((job[0]["name"], job[2], job[4]))
        all_.remember(job[0]["name"], job[2], replay(*job, s))
    assert [x[:2] for x in order] == [(n, d) for n in ("", "Cheap", "Dear") for d in ("2027-01-04", "2027-01-05")]  # no half day, and not today
    assert order[0][2] == 50 and order[1][2] == all_.days[""]["2027-01-04"]["soc"]  # the battery goes on
    (month,) = all_.months(wanted, s)
    own, cheap, dear = month["rows"]
    assert month["days"] == 2 and cheap["energy"] < own["energy"] < dear["energy"]
    assert cheap["fee"] == pytest.approx(31 * 1.22 * 2 / 31, abs=0.01) and own["fee"] == 0
    for r in month["rows"]:
        assert r["total"] == pytest.approx(r["energy"] + r["network"] + r["power"] + r["fee"] - r["sold"] - r["battery"], abs=0.04)
        kwh = r["bought_kwh"]
        assert r["energy"] == pytest.approx(kwh * 0.05 * 1.22, abs=0.02) or r["name"] != "Cheap"
    lines = {x["name"]: x["points"] for x in all_.course(wanted, s)}
    assert [d for d, _ in lines["Dear"]] == ["2027-01-04", "2027-01-05"] and lines["Dear"][-1][1] == pytest.approx(dear["difference"], abs=0.02) and dear["difference"] > 0
    assert cheap["difference"] == pytest.approx(cheap["total"] - own["total"], abs=0.02) and own["difference"] == 0
    # New prices: only that supplier is calculated again
    wanted[1] = flat("Cheap", 0.06)
    assert all_.next_job(wanted, history, date(2027, 1, 7))[0]["name"] == "Cheap"


def test_what_is_not_entered_yet_is_said():
    unknown = flat("A", 0.1, None)
    unknown["prices"][0]["times"][0]["export"] = None
    assert missing(check([unknown])[0]) == ["monthly fee", "export price"]
    assert missing(check([market("M", sell=None)])[0]) == ["export price"]
    assert missing(check([flat("A", 0.1)])[0]) == [] == missing(check([market("M")])[0])


ZONE = timezone(timedelta(hours=1))
NOW = datetime(2027, 1, 5, 12, 50, 7, tzinfo=ZONE)


def test_market_prices_in_different_forms():
    first, hour = NOW.replace(minute=45, second=0), timedelta(hours=1)
    # Numbers per MWh that begin now; the sensor itself shows a price per kWh
    found = read({"unit_of_measurement": "EUR/kWh", "last_update": NOW.isoformat(), "list": [100.0 + i for i in range(45)]}, NOW + hour)
    assert len(found) == 45 and min(found) == first and found[first + timedelta(minutes=30)] == pytest.approx(10.2)
    assert read({"list": [0.1] * 24}, NOW, 60)[NOW.replace(minute=0, second=0) + 23 * hour] == pytest.approx(10)
    # Every price with its own time goes before plain lists; an hour counts for four quarters
    midnight = NOW.replace(hour=0, minute=0, second=0)
    timed = [{"start": (midnight + i * hour).isoformat(), "end": "", "value": i / 100} for i in range(24)]
    found = read({"today": [9] * 24, "raw_today": timed, "raw_tomorrow": []}, NOW)
    assert len(found) == 96 and found[midnight + timedelta(hours=5, minutes=45)] == pytest.approx(5)
    found = read({"today": [0.1] * 24, "tomorrow": [0.2] * 24, "unit_of_measurement": "EUR/kWh"}, NOW, 60)
    assert len(found) == 192 and found[midnight + 30 * hour] == pytest.approx(20)
    assert read({"options": ["a"] * 30, "short": [1, 2], "x": None}, NOW) == {}
    assert factor("c/kWh", [12]) == 1 and factor("EUR/MWh", [2]) == 0.1 and factor("€/kWh", [0.1]) == 100


def test_days_with_market_prices():
    one, m, day = check([market("M", 0.02, None)])[0], Market(), date(2027, 1, 5)
    assert m.lists(one["market"], [day]) is None and m.until("sensor.market") is None
    midnight = datetime(2027, 1, 5, tzinfo=ZONE)
    assert m.remember("sensor.market", {midnight + timedelta(minutes=15 * i): 5.0 if i < 48 else 15.0 for i in range(96)}, 10)
    assert not m.remember("sensor.market", {midnight: 5.0}, 10)
    today, tomorrow = m.lists(one["market"], [day, day + timedelta(days=1)])  # tomorrow is not known: like today
    assert today.times == tomorrow.times == ((0, 7.0, 5.0), (720, 17.0, 15.0)) and tomorrow.first == (2027, 1, 6)
    assert m.until("sensor.market") == "2027-01-06T00:00"
    s, all_ = Settings(), Suppliers(market=m)
    rows_ = {i: [1000.0, 0.0] for i in range(96)}
    job = all_.next_job([one], {"2027-01-04": rows_, "2027-01-05": rows_}, date(2027, 1, 7))
    assert job[2] == "2027-01-05"  # the day before has no prices
    result = replay(*job, s)
    assert result["energy"] == pytest.approx(result["bought_kwh"] * 7 * 1.22, rel=0.3) and result["bought_kwh"] > 20


def test_the_coming_day_with_other_prices():
    s, start_ = Settings(), datetime(2027, 1, 5, 14, tzinfo=ZONE)
    slots = [Slot(start_ + timedelta(minutes=15 * i), 1000.0, 0.0) for i in range(144)]
    basis = {"made": "x", "soc": 50.0, "slots": slots, "reached": {"2027-01": {1: 4000.0, 2: 4000.0, 3: 4000.0}}, "past": None, "before": ""}
    all_ = Suppliers()
    cheap, dear = (coming(x, all_.lists(x, []), basis, s) for x in check([flat("Cheap", 0.05, 31), flat("Dear", 0.4)]))
    assert cheap["total"] < dear["total"] and cheap["fee"] == pytest.approx(1.22) and len(cheap["plan"]) == 144
    assert cheap["total"] == pytest.approx(sum(cheap[k] for k in ("energy", "network", "power", "fee")) - cheap["sold"] - cheap["battery"], abs=0.04)


async def test_the_page_saves_suppliers_and_shows_the_result(hass, entry, inverter, freezer, tmp_path, hass_client):  # noqa: F811
    settings(tmp_path, mode="observe")
    c = await start(hass, entry)
    client = await hass_client()
    seen = await (await client.get("/api/evenpeak/prices")).json()
    assert seen["suppliers"] == [] and seen["sensors"] == []
    assert (await (await client.post("/api/evenpeak/prices", json={"lists": seen["lists"], "fee": 1, "suppliers": [flat("", 1)]})).json())["wrong"]
    sent = {"lists": seen["lists"], "fee": 1.5, "suppliers": [flat("Other", 0.2, 2), market("Market", fee=None)]}
    assert (await (await client.post("/api/evenpeak/prices", json=sent)).json())["wrong"] == ""
    await hass.async_block_till_done(wait_background_tasks=True)
    c = hass.data[DOMAIN]
    yesterday = (dt_util.now().date().toordinal()) - 1
    c.history.days[date.fromordinal(yesterday).isoformat()] = {i: [800.0, 0.0] for i in range(96)}
    begin = dt_util.start_of_local_day() - timedelta(days=1)
    hass.states.async_set("sensor.market", "80", {"unit_of_measurement": "EUR/MWh", "last_update": begin.isoformat(), "list": [80.0] * 192})
    hass.states.async_set("sensor.energy", "80", {"unit_of_measurement": "kWh", "list": [80.0] * 192})
    plan = [p.as_dict() for p in c.plan]
    for _ in range(9):
        await c._compare_suppliers()
    assert [p.as_dict() for p in c.plan] == plan
    seen = await (await client.get("/api/evenpeak/prices")).json()
    assert seen["fee"] == 1.5 and [(x["id"], x["now"]) for x in seen["sensors"]] == [("sensor.market", 0.08)]
    seen = await (await client.get("/api/evenpeak/compare")).json()
    (month,) = seen["months"]
    assert [(r["name"], r["days"]) for r in month["rows"]] == [("", 1), ("Other", 1), ("Market", 1)] and not seen["busy"] and seen["admin"]
    assert [x["name"] for x in seen["course"]] == ["Other", "Market"]
    own, other, mark = seen["suppliers"]
    assert own["coming"]["plan"] and len({x["coming"]["made"] for x in seen["suppliers"]}) == 1
    assert other["coming"]["plan"][0]["price"] > mark["coming"]["plan"][0]["price"]
    assert mark["missing"] == ["monthly fee"] and mark["known_until"] and not mark["no_prices"] and other["missing"] == []
    assert inverter.writes == []
    # An old page that knows nothing of suppliers does not delete them
    await client.post("/api/evenpeak/prices", json={"lists": sent["lists"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.data[DOMAIN].config["suppliers"][0]["name"] == "Other"
    assert hass.data[DOMAIN].suppliers.days["Other"]  # kept over the restart


async def test_earlier_market_prices_come_from_the_recorder(recorder_mock, hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

    await async_setup_component(hass, "sensor", {})
    settings(tmp_path, mode="observe")
    c = await start(hass, entry)
    c.config["suppliers"] = check([market("M")])
    midnight = dt_util.start_of_local_day() - timedelta(days=3)
    hass.states.async_set("sensor.market", "80", {"unit_of_measurement": "EUR/MWh"})
    meta = {"source": "recorder", "statistic_id": "sensor.market", "name": None, "unit_of_measurement": "EUR/MWh", "unit_class": None, "has_sum": False, "mean_type": StatisticMeanType.ARITHMETIC}
    async_import_statistics(hass, meta, [{"start": dt_util.as_utc(midnight + timedelta(hours=i)), "mean": 70.0 + i} for i in range(24)])
    await async_wait_recording_done(hass)
    await c._past_market()
    day = c.suppliers.market.days["sensor.market"][midnight.date().isoformat()]
    assert day[:5] == [7.0, 7.0, 7.0, 7.0, 7.1] and c.suppliers.market.complete("sensor.market", midnight.date())
