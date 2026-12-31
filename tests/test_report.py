"""The black box: the check "did it obey?", and the report file."""
import csv
import io
import json
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from custom_components.battery_planner.const import DOMAIN
from custom_components.battery_planner.core import report
from custom_components.battery_planner.core.battery import Command, step
from custom_components.battery_planner.core.box import Box
from custom_components.battery_planner.core.obey import MINUTE, Situation, check
from custom_components.battery_planner.core.settings import Settings

from test_control import IDS, inverter, minutes, settings, start  # noqa: F401 - the fixture
from test_home_assistant import entry, set_states  # noqa: F401 - the fixture

T = datetime.fromisoformat("2027-01-13T11:00:00+01:00")
S = Settings()


def lived(load=2000, sun=0, soc=60, limit=5000, level=21, charging="Disabled", current=5, **change):
    """15 minutes of a battery that does exactly what its settings ask for, and then what is changed by hand."""
    r = step(soc, load, sun, Command(limit, level, charging == "Grid", current), 60, S)
    row = {
        "soc": soc, "load_w": load, "solar_w": sun, "battery_w": r.battery_w, "grid_w": load - sun - r.battery_w, "simulated_soc": soc,
        "limit": limit, "level": level, "charging": charging, "current": current, "max_charge": None, **change,
    }
    return [{"time": (T + timedelta(minutes=i)).isoformat(), **row} for i in range(15)]


class Plan:
    start, action, load_w, pv_w = T.isoformat(), "use", 2000, 0


@pytest.mark.parametrize("rows", [
    lived(), lived(level=100), lived(level=60), lived(soc=40, level=80, charging="Grid"), lived(load=7000, level=100), lived(sun=6000), lived(sun=6000, soc=99, battery_w=0, grid_w=-4000),
    lived(soc=40, level=80, charging="Grid", max_charge=1, battery_w=-530, grid_w=2530),
])
def test_a_battery_that_obeys(rows):
    found = check(T, rows, Situation(False), S)
    assert (found["where"], found["inverter"], found["writing"], found["plan"]) == ("ok", "ok", "not checked", "not checked")


@pytest.mark.parametrize("rows, words", [
    (lived(soc=40, level=80, charging="Grid", battery_w=0, grid_w=2000), "the battery should charge with 2.6 kW, but it rested"),
    (lived(battery_w=0, grid_w=2000), "the battery should give 2.0 kW, but it rested"),
    (lived(level=100, battery_w=2000, grid_w=0), "the battery should rest, but it gave 2.0 kW"),
    (lived(load=7000, battery_w=0, grid_w=7000), "The grid gave 7.0 kW, more than the limit of 5.0 kW"),
])
def test_a_battery_that_does_not(rows, words):
    found = check(T, rows, Situation(False), S)
    assert found["where"] == "inverter" and words in found["what"]


def test_the_first_fault_is_named():
    late = T - timedelta(minutes=10)
    ours = Situation(True, written={"limit": 5000, "level": 21}, wrote=late, plan=Plan)
    assert check(T, lived(), ours, S)["writing"] == "ok"
    found = check(T, lived(limit=3000), ours, S)
    assert found["where"] == "writing" and found["what"] == "Grid Peak shaving is 3000, but 5000 was written" and found["inverter"] == "ok"
    assert check(T, lived(limit=3000), replace(ours, wrote=T + timedelta(minutes=12)), S)["writing"] == "not checked"  # Solarman needs some minutes
    assert "Nothing was written. Paused" in check(T, lived(), replace(ours, stopped="Paused"), S)["what"]

    found = check(T, lived(load=4500), ours, S)
    assert found["where"] == "plan" and found["what"] == "The house took 4.5 kW, but the plan expected 2.0 kW"
    assert "The sun gave 3.0 kW" in check(T, lived(sun=3000), ours, S)["what"]
    assert check(T, lived(), ours, S)["where"] == "ok"

    gone = [{**r, "soc": None} if i < 6 else r for i, r in enumerate(lived(limit=3000, load=4500))]
    found = check(T, gone, ours, S)
    assert found["where"] == "readings" and "6 of 15 readings are missing" in found["what"] and found["inverter"] == "not checked"
    assert "do not add up by 3.0 kW" in check(T, lived(grid_w=3000), ours, S)["what"]
    assert check(T, lived()[:9], ours, S) is None  # after a restart


def test_what_can_not_be_judged():
    def inverter_of(rows, **more):
        found = check(T, rows, Situation(False, **more), S)
        return found["where"], found["inverter"]

    wrong = {"battery_w": 0, "grid_w": 2000}
    assert inverter_of(lived(**wrong))[0] == "inverter"
    assert inverter_of([{**r, "level": "21/80"} for r in lived(**wrong)]) == ("ok", "not checked")
    assert inverter_of([{**r, "limit": None} for r in lived(**wrong)]) == ("ok", "not checked")
    assert inverter_of(lived(**wrong), switches="Time of Use is not on") == ("ok", "not checked")
    assert inverter_of([*lived(level=100)[:11], *lived(**wrong)[11:]]) == ("ok", "not checked")  # changed 4 minutes before the end
    assert inverter_of([*lived(level=100)[:4], *lived(**wrong)[4:]])[0] == "inverter"


def test_the_box_checks_each_quarter_hour_once_and_stays_small():
    box, found = Box(), []
    box.plan = Plan
    for i in range(14 * 60):
        now = T + timedelta(minutes=i, seconds=20)
        found.append(box.close(now, Situation(False), S))
        box.add(now, lived()[0])
    found = [f for f in found if f]
    assert len(found) == 55 and found[0]["plan"] == "ok" and found[1]["plan"] == "not checked"  # a plan is used for its own quarter hour only
    assert len(box.minutes) == 720 and box.disobeyed == ""
    again = Box(**json.loads(json.dumps(box.as_dict())))
    assert again.rows() == box.rows() and set(again.rows()[0]) == set(MINUTE)
    again.checks = [{"where": "ok", "what": ""}, {"where": "inverter", "what": "a"}]
    assert not again.disobeyed
    again.checks.append({"where": "inverter", "what": "b"})
    assert again.disobeyed == "b"


def test_the_file(tmp_path):
    old, new = "2026-12-28T10:00:00+01:00", "2027-01-01T10:00:00+01:00"
    for month, when in (("2026-12", old), ("2026-12", "2026-12-31T20:00:00+01:00"), ("2027-01", new)):
        path = tmp_path / f"writes-{month}.csv"
        path.write_text((path.read_text() if path.exists() else "time,new\n") + f"{when},5\n")
    (tmp_path / "decisions-2027-01-v3.csv").write_bytes(b"time\n\xff\xfe\n")  # a broken log
    (tmp_path / "settings.yaml").write_text('weather:\n  entity: "weather.my_town"\n  warning_area: "North-West"  # x\nconnection:\n  proxy_status: 192.0.2.20:1504\n')
    now = datetime.fromisoformat("2027-01-01T12:00:00+01:00")
    save = lambda i, by="by-hand": report.save(tmp_path, now + timedelta(seconds=i), by, "Why", "words", {"Fact": "yes"}, [], {"minutes": lived()}, {"now": {"alerts": [{"area": "Slovenia / North-West"}], "log": "serial 1234567890 at 192.0.2.9", "watts": 0.1234567890}})
    name = save(0)
    with zipfile.ZipFile(tmp_path / "reports" / name) as z:
        assert {"summary.txt", "minutes.csv", "now.json", "settings.yaml", "writes-2026-12.csv", "writes-2027-01.csv"} <= set(z.namelist())
        text = {n: z.read(n).decode() for n in z.namelist()}
    assert "words" in text["summary.txt"] and "decisions-2027-01-v3.csv" in text["summary.txt"]
    assert old not in text["writes-2026-12.csv"] and "2026-12-31T20" in text["writes-2026-12.csv"] and new in text["writes-2027-01.csv"]
    assert "192.0.2" not in "".join(text.values()) and "1234567890 at" not in text["now.json"] and "0.123456789" in text["now.json"]
    assert "my_town" not in "".join(text.values()) and "North-West" not in "".join(text.values()) and json.loads(text["now.json"])["alerts"]
    assert len(list(csv.DictReader(io.StringIO(text["minutes.csv"])))) == 15
    for i in range(1, 25):
        save(i, "by-itself")
    assert len(report.names(tmp_path, "by-itself")) == 10 and report.names(tmp_path, "by-hand") == [name]  # a person's file stays
    assert report.names(tmp_path)[0].endswith("120024-by-itself.zip")


async def test_the_button_and_the_page(hass, entry, inverter, freezer, tmp_path, hass_client, hass_client_no_auth, hass_ws_client, hass_read_only_access_token):  # noqa: F811
    settings(tmp_path, mode="rehearse")
    c = await start(hass, entry)
    await minutes(hass, freezer, 20)  # a login of this test ends after 30
    page = c.show_data()["box"]
    assert len(page["checks"]) == 1 and page["reports"] == [] and not page["controls"]
    # The made-up inverter does not obey Copilot either: shown, but no notification and no report
    assert page["checks"][-1][1] == "inverter" and not (tmp_path / DOMAIN / "reports").exists()
    await hass.services.async_call("button", "press", {"entity_id": "button.evenpeak_something_is_wrong"}, blocking=True)
    assert len(c.reports) == 1 and c.reports[0].endswith("by-hand.zip") and inverter.writes == []

    freezer.tick(timedelta(seconds=5))
    client = await hass_client()
    answer = await (await client.post("/api/battery_planner/reports", json={"words": "the battery\n did not charge " + "x" * 900})).json()
    assert answer["wrong"] == "" and c.show_data()["box"]["reports"][0] == answer["name"]
    url = f"/api/battery_planner/reports/{answer['name']}"
    got = await client.get(url)
    assert got.status == 200 and "attachment" in got.headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(await got.read())) as z:
        summary, now = z.read("summary.txt").decode(), json.loads(z.read("now.json"))
        plans, rows = json.loads(z.read("plans.json")), list(csv.DictReader(io.StringIO(z.read("minutes.csv").decode())))
        course = {r["time"][:16]: r for r in csv.DictReader(io.StringIO(z.read("forecast-and-real.csv").decode()))}
        assert any(n.startswith("checks-") for n in z.namelist())
    assert "In words: the battery did not charge xxx" in summary and "x" * 501 not in summary and "rehearse" in summary
    assert len(plans) == 3 and len(plans[0]["slots"]) == 48 and len(rows) == 21 and rows[-1]["limit"] == "5000"
    assert len(course) == 288 and course["2027-01-13T12:00"]["house_real_w"] == "2500" and course["2027-01-13T12:00"]["house_expected_w"]
    assert "Running since: 13 January, 11:59" in summary and "Minutes in this file: 21, since 2027-01-13 11:59" in summary
    assert now["plan"] and "46.05" not in json.dumps(now)  # not where the house is
    for bad in ("settings.yaml", "..%2Fsettings.yaml", "evenpeak-2020-01-01-000000-by-hand.zip"):
        assert (await client.get(f"/api/battery_planner/reports/{bad}")).status in (400, 404)
    assert (await (await hass_client_no_auth()).get(url)).status == 401
    ws = await hass_ws_client(hass)  # the way the page downloads it
    await ws.send_json({"id": 1, "type": "auth/sign_path", "path": url})
    signed = (await ws.receive_json())["result"]["path"]
    assert (await (await hass_client_no_auth()).get(signed)).status == 200
    guest = await hass_client(hass_read_only_access_token)
    assert (await guest.get(url)).status == 403 and (await guest.post("/api/battery_planner/reports", json={})).status == 200
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_it_saves_a_report_by_itself(hass, entry, inverter, freezer, tmp_path):  # noqa: F811
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes

    settings(tmp_path)
    set_states(hass, soc=60, battery=0, grid=2500, load=2500)  # a battery that never does anything
    c = await start(hass, entry)
    await c.async_change_plan({"kind": "charge", "start": "", "hours": 4, "target": 100})
    await minutes(hass, freezer, 60)
    assert not c.writer.watch.paused and c.box.checks[-1]["where"] == "inverter" and "should charge" in c.box.checks[-1]["what"]
    assert "should charge" in notes(hass)["battery_planner_obey"]["message"]
    assert [r[-13:] for r in c.reports] == ["by-itself.zip"]  # one, not one for each quarter hour
    hass.states.async_set(IDS["copilot_limit"], 1234)  # somebody else
    await minutes(hass, freezer, 12)
    assert c.writer.watch.paused and len(c.reports) == 2
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    c = await start(hass, entry)  # after a restart: the box is still there, and the old pause gives no new report
    assert len(c.box.minutes) > 60 and c.box.checks
    await minutes(hass, freezer, 3)
    assert len(c.reports) == 2
    assert await hass.config_entries.async_unload(entry.entry_id)
