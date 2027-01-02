"""The settings file and the decisions about writing. No Home Assistant needed."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from custom_components.evenpeak.core.config_file import FIELDS, SECTIONS, clean, defaults, dump, parse
from custom_components.evenpeak.core.control import MOST_WRITES, Watch, resting, steps, wanted
from custom_components.evenpeak.core.prices import choose, compile_lists, from_old, missing, normal, usual
from custom_components.evenpeak.core.settings import Settings
from custom_components.evenpeak.core.tariff import energy, grid_charge_allowed

GOOD = {**defaults(), **{k: f"sensor.{k}" for k in ("soc", "battery_power", "grid_power", "load_power", "pv_power")}}
NOW = datetime(2027, 1, 13, 12, 0)  # a Wednesday


def test_file_goes_out_and_comes_back():
    full = {**GOOD, "panels": "5,30,180; 3.2,30,90", "alert_area": 'North "East" # 1: č', "weather_entity": "", "use_alerts": False}
    text = dump(full)
    assert parse(text) == (full, [])
    assert "# sensors" not in text and all(f"\n{s}:" in text for s in SECTIONS)
    assert len({f.key for f in FIELDS}) == len(FIELDS)
    assert parse(dump({}))[1][0] == "sensors, battery_level: is needed"  # a file without sensors is not used


@pytest.mark.parametrize("old, new, says", [
    ("mode: observe", "mode: on", "mode: must be observe, rehearse or control"),
    ("mode: observe", "mode: control", "mode: control needs other_controller_is_off: true"),
    ("other_controller_is_off: false", 'other_controller_is_off: "yes"', "other_controller_is_off: must be true or false"),
    ("monday_to_friday: 6000", "monday_to_friday: 60", "limits, monday_to_friday: must be between 1000 and 50000"),
    ("monday_to_friday: 6000", "monday_to_friday: 5 kW", "limits, monday_to_friday: must be a number"),
    ("monday_to_friday: 6000", "monday_to_friday: .nan", "limits, monday_to_friday: must be a number"),
    ("monday_to_friday: 6000", "monday_to_fryday: 6000", "limits, monday_to_fryday: is not known. Did you mean monday_to_friday?"),
    ("highest_grid_charge_current: 10", "highest_grid_charge_current: 9.5", "battery, highest_grid_charge_current: must be a whole number"),
    ("winter_reserve: 30", "winter_reserve: 10", "battery, winter_reserve: must not be lower than lowest_level"),
    ('"sensor.soc"', '"number.soc"', "sensors, battery_level: must be an entity id that starts with sensor."),
    ("panels:", "panels: [{kwp: 5, tilt: 30}]", "solar, panels: each roof side needs kwp, tilt and direction"),
    ("panels:", "panels: [{kwp: 5, tilt: 30, direction: 400}]", "solar, panels: kwp must be 0 to 100, tilt 0 to 90, direction 0 to 360"),
    ("prices:", "price:", "price: is not known. Did you mean prices?"),
    ("prices:", "prices: [", "The file can't be read"),
    ('name: "Winter"', "nome: x", "prices: price list 1: name is missing"),
    ('from: "11-01"', 'from: "31-10"', 'prices: Winter: "31-10" is not a date'),
    ('from: "11-01"', 'from: "10-20"', "prices: Winter and Summer are both for 20 October"),
    ('from: "11-01"', 'from: "11-05"', "prices: there is no price list for 1 November"),
    ('from: "11-01"', 'from: "2026-11-01"', "prices: Winter: write the year in both dates, or in none"),
    ("import: 0.0409", "import: 4.09", "prices: Summer: must be between -2 and 2 euro per kWh, for example 0.1299"),
    ('to: "16:00", import: 0.0409', 'to: "15:00", import: 0.0409', "prices: Summer: the times must follow each other from 00:00 to 24:00, but after 15:00 comes 16:00"),
    ('to: "16:00", import: 0.0409', 'to: "16:10", import: 0.0409', "prices: Summer: times must be full quarter hours"),
])
def test_says_what_is_wrong(old, new, says):
    text = dump(GOOD)
    assert text.count(old) == 1
    wrong = parse(text.replace(old, new))[1]
    assert wrong and wrong[0].startswith(says), wrong


def test_the_example_in_the_documentation_is_up_to_date():
    text = (Path(__file__).parents[1] / "docs" / "settings.example.yaml").read_text(encoding="utf-8")
    assert text == dump({}), "run: python tools/write_example.py"
    here = Path(__file__).parents[1] / "custom_components" / "evenpeak"
    words = json.loads((here / "strings.json").read_text(encoding="utf-8"))
    assert words == json.loads((here / "translations" / "en.json").read_text(encoding="utf-8"))
    for f in FIELDS:  # every setting is on the settings page, or on the page Prices
        assert f.section in ("prices", "compare") or words["options"]["step"][f.section]["data"][f.key]


def test_old_settings_that_no_longer_fit_become_defaults():
    out = clean({**GOOD, "min_soc": 40, "panels": "bad", "unknown": 1})
    assert out["winter_reserve_soc"] == 40
    assert out["panels"] == "" and "unknown" not in out and parse(dump(out)) == (out, [])


def test_prices_of_0_9_0_become_two_lists():
    old = """prices:
  normal: 10
  midday_winter: 8  # mine
  evening: 20
  vat_percent: 10
"""
    text = dump(GOOD)
    start, end = text.index("prices:"), text.index("# One line for each roof side")
    flat, wrong = parse(text[:start] + old + text[end:])
    assert not wrong and [p["name"] for p in flat["prices"]] == ["Winter", "Summer"]
    s = Settings.from_dict(flat)
    assert energy(NOW, s) == pytest.approx(8.8) and energy(NOW.replace(hour=20), s) == pytest.approx(22)
    assert energy(datetime(2028, 2, 29, 3), s) == pytest.approx(11) == usual(s.prices)
    assert grid_charge_allowed(NOW, s) and not grid_charge_allowed(NOW.replace(hour=18), s)
    assert clean({"price_base": 10, "vat_percent": 10})["prices"][0]["times"][0]["import"] == 0.1


def test_a_list_with_years_goes_first_and_is_not_lost_when_it_ends():
    def year_list(name, a, b, buy):
        return {"name": name, "from": a, "to": b, "vat_percent": 0, "times": [{"from": "00:00", "to": "24:00", "import": buy, "export": 0}]}

    lists = compile_lists(normal([*from_old({}), year_list("New", "2027-01-01", "2027-06-30", 0.2)]))
    assert choose(lists, NOW.date()).name == "New" and choose(lists, datetime(2027, 7, 1).date()).name == "Summer"
    only = compile_lists(normal([year_list("A", "2026-11-01", "2027-02-28", 0.1), year_list("B", "2027-03-01", "2027-10-31", 0.2)]))
    late = datetime(2028, 1, 5).date()
    assert missing(only, late) and choose(only, late).name == "A" and not missing(only, NOW.date())
    with pytest.raises(ValueError, match="A and B are both for 1 February 2027"):
        normal([year_list("A", "2026-11-01", "2027-02-28", 0.1), year_list("B", "2027-02-01", "2027-10-31", 0.2)])
    # Without quotes YAML gives a date, and a number for some times
    import yaml
    text = "[{name: A, from: 2027-01-01, to: 2027-12-31, vat_percent: 22, times: [{from: 00:00, to: 16:00, import: 0.1, export: 0}, {from: 16:00, to: 24:00, import: 0.2, export: 0}]}]"
    assert normal(yaml.safe_load(text))[0]["times"][1]["from"] == "16:00"


def slot(action="use", limit=3000, target=30, charge=False, current=0, start=NOW, alert=False, manual=False):
    return SimpleNamespace(action=action, grid_limit_w=limit, target_soc=target, grid_charge=charge, grid_charge_current=current, alert=alert, manual=manual, start=start.isoformat())


HAVE = {"limit": 5000, "level": 21, "charging": "Disabled", "current": 5}


def test_never_more_than_the_users_limits():
    s = Settings(limit_weekday_w=5000, limit_weekend_w=4000, min_soc=21, max_grid_charge_current=8)
    much = slot("charge", 99999, 90, True, 99, alert=True)
    assert wanted(much, 50, HAVE, s) == {"limit": 5000, "level": 100, "charging": "Grid", "current": 8}
    much.start = datetime(2027, 1, 16, 12).isoformat()  # Saturday
    assert wanted(much, 50, HAVE, s)["limit"] == 4000
    assert wanted(slot(limit=0, target=0), 30, HAVE, s) == {"limit": 1000, "level": 21, "charging": "Disabled", "current": 5}
    assert wanted(slot(limit=3457, target=30.4), 50, HAVE, s)["limit"] == 3450
    assert wanted(slot(limit=3457, target=30.4), 40, HAVE, s)["level"] == 31
    assert wanted(slot(target=30.4), 47, HAVE, s)["level"] == 21  # 31 would change nothing yet, so no write
    assert resting(NOW, s) == {"limit": 5000, "level": 21, "charging": "Disabled"}


def test_hold_keeps_the_level_and_does_not_write_each_percent():
    s = Settings()
    assert wanted(slot("hold", target=54.2), 54, HAVE, s)["level"] == 55
    held = {**HAVE, "level": 55}
    assert wanted(slot("hold", target=53), 53, held, s)["level"] == 55
    assert wanted(slot("hold", target=49), 49, held, s)["level"] == 50
    assert wanted(slot("hold", target=56), 56, held, s)["level"] == 60  # the sun fills it
    assert wanted(slot("hold", target=99), 99, held, s)["level"] == 100


def test_a_slow_charge_does_not_write_each_percent():
    s, have, levels = Settings(), dict(HAVE), []
    for target in range(51, 75):  # each new plan charges one percent more
        have = {**have, **wanted(slot("charge", target=target, charge=True, current=1), target - 1, have, s)}
        levels.append(have["level"])
    assert sorted(set(levels)) == [55, 60, 65, 70, 75] and all(lv >= t for lv, t in zip(levels, range(51, 75)))
    far = {**HAVE, "level": 90, "charging": "Grid"}
    assert wanted(slot("charge", target=70, charge=True, current=1), 50, far, s)["level"] == 90  # both far away
    assert wanted(slot("charge", target=70, charge=True, current=1), 60, far, s)["level"] == 70
    assert wanted(slot("charge", target=52, charge=True, current=1, manual=True), 50, HAVE, s)["level"] == 52  # as the person said


def test_charging_starts_last_and_stops_first():
    want = {"limit": 4000, "level": 80, "charging": "Grid", "current": 7}
    assert [k for k, _, _ in steps(HAVE, want)] == ["limit", "current", "level", "charging"]
    assert [k for k, _, _ in steps(want, HAVE)] == ["charging", "level", "current", "limit"]
    assert steps(HAVE, HAVE) == []


def test_a_change_by_somebody_else_pauses_until_a_person_resumes():
    w = Watch()
    assert w.check(NOW, HAVE) == ""  # nothing written yet, so nothing can be wrong
    w.note(NOW, "limit", 4000)
    assert w.check(NOW + timedelta(minutes=3), HAVE) == ""  # Solarman has not read it again yet
    assert w.check(NOW + timedelta(minutes=8), {**HAVE, "limit": 4000}) == ""
    again = Watch(**w.as_dict())  # after a restart
    assert "Grid Peak shaving is 5000, but 4000 was written" in again.check(NOW + timedelta(minutes=9), HAVE)
    assert again.check(NOW + timedelta(minutes=10), {**HAVE, "limit": 4000})  # it does not go on by itself
    again.resume()
    assert again.check(NOW + timedelta(minutes=11), HAVE) == ""


def test_too_many_writes_in_one_day():
    w = Watch()
    assert w.allow(NOW, MOST_WRITES) and not w.allow(NOW, 1) and w.allow(NOW + timedelta(days=1), 14)
