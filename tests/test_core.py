"""Planner rules, checked without Home Assistant."""
import ast
import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from custom_components.evenpeak.core import network, online, own
from custom_components.evenpeak.core.battery import Command, step
from custom_components.evenpeak.core.changes import Changes
from custom_components.evenpeak.core.compare import Peaks, Totals, fair_cost
from custom_components.evenpeak.core.forecast import Forecast, may_be_reduced
from custom_components.evenpeak.core.history import History
from custom_components.evenpeak.core.laundry import Hour, advise, words
from custom_components.evenpeak.core.machines import Machine, find_runs, guess
from custom_components.evenpeak.core.planner import SLOT, Slot, PlanSlot, _finish, make_plan
from custom_components.evenpeak.core.settings import Settings
from custom_components.evenpeak.core.shortage import sentence, shortage
from custom_components.evenpeak.core.show import Quarters, heat
from custom_components.evenpeak.core.sudden import Sudden
from custom_components.evenpeak.core.prices import compile_lists, from_old
from custom_components.evenpeak.core.tariff import energy, export_price, grid_limit, price

S = Settings()
ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "evenpeak"


def slots(start, count=96, load=800, pv=0, alert=lambda t: False):
    return [Slot(start + i * SLOT, load(start + i * SLOT) if callable(load) else load, pv, alert(start + i * SLOT)) for i in range(count)]


def test_prices_with_vat():
    for when, buy, sell in (
        (datetime(2026, 12, 28, 3), 15.848, 7.49), (datetime(2026, 12, 28, 10), 14.018, 6.99),
        (datetime(2027, 3, 1, 10), 4.99, 0.19), (datetime(2026, 12, 28, 20, 59), 23.534, 14.99),
        (datetime(2026, 12, 28, 21), 15.848, 7.49),
    ):
        assert energy(when, S) == pytest.approx(buy, abs=0.001) and export_price(when, S) == sell
    assert price(datetime(2026, 12, 28, 10), S) == pytest.approx((11.49 + 2.217 + 0.166) * 1.22)


def test_time_blocks():
    def day(*date):
        return "".join(str(network.block(datetime(*date, h))) for h in range(24))

    assert day(2026, 12, 28) == "333333211111112211112233"  # Monday, old hours
    assert day(2026, 12, 26) == "444444322222223322223344"  # holiday
    assert day(2027, 1, 4) == "333333111111222221112233"  # Monday, new hours
    assert day(2027, 1, 9) == day(2027, 2, 8) == "444444333333444443333344"  # Saturday, and a holiday on a Monday
    assert day(2027, 6, 14) == "555555333333444443333355"
    assert day(2027, 6, 13) == day(2027, 3, 29) == "555555444444555554444455"  # Sunday, Easter Monday


def test_power_charge_adds_up_over_the_blocks():
    cost = network.power_cost(2026, 11, {1: 5000, 2: 4000, 3: 9000, 4: 8000}, S)  # lower blocks lift the later ones
    assert cost / 122 == pytest.approx(5 * 2.67611 + 5 * 1.09230 + 9 * 0.28902 + 9 * 0.02436, abs=0.01)
    assert network.billed_kw(2027, 7, {}, S) == pytest.approx({3: 3.4, 4: 3.4, 5: 3.4})


def test_peak_is_a_15_minute_average_by_the_clock():
    p, begin = Peaks(), datetime(2027, 1, 4, 7, 0)
    for i in range(46):
        p.add(begin + timedelta(minutes=i), 9000 if i < 5 else -500 if i < 15 else 1200, 60)
    assert p.month("2027-01") == {1: 3000}
    assert Peaks(**p.as_dict()).months == p.months


def test_old_totals_still_load():
    old = Totals(**{"import_kwh": 5, "cost_cents": 70, "evening_kwh": 0, "max_grid_w": 1, "over_limit_minutes": 0, "soc": 50, "start_soc": 50, "hours": 3})
    assert fair_cost(old, S) == 70


def test_winter_reserve_is_only_for_peaks():
    night = slots(datetime(2027, 1, 11, 21), 48, 1500)
    assert min(p.soc for p in make_plan(60, night, S)) >= 29.9
    plan = make_plan(29, night, S)
    assert plan[0].grid_w > 1000 and plan[0].target_soc >= 29 and plan[0].battery_w <= 0
    peak = step(30, 7000, 0, plan[0].command(), 900, S)  # the house suddenly needs much more
    assert peak.grid_w <= plan[0].grid_limit_w and peak.soc < 30
    assert min(p.soc for p in make_plan(60, slots(datetime(2027, 4, 12, 21), 96, 1500), S)) < 25  # not in summer


def test_plan_lowers_the_dear_blocks_and_uses_power_already_paid():
    winter = slots(datetime(2027, 1, 11), 144, lambda t: 2500 if t.hour in (6, 7, 17, 18, 19) else 900)
    fresh = make_plan(40, winter, S)
    assert max(p.grid_w for p in fresh if p.block <= 2) <= 3500
    paid = make_plan(40, winter, S, {"2027-01": {1: 5900, 2: 5900}})
    assert max(p.grid_limit_w for p in paid if p.block <= 2) == 6000
    assert all(p.grid_limit_w == 6000 for p in make_plan(40, winter, Settings(power_charge=False)))


def january(load=2500):
    """Three weeks of the same day, seen on 25 January."""
    h = History()
    for i in range(21 * 96):
        when = datetime(2027, 1, 4) + i * SLOT
        h.add(when, load(when) if callable(load) else load, 0)
    return h


def test_cold_days_raise_the_expected_use():
    now = datetime(2027, 1, 25)
    assert january().trend(now) == 1.0
    assert january(lambda t: 3500 if t >= now - timedelta(days=2) else 2500).trend(now) == pytest.approx(1.4, abs=0.01)
    assert january(lambda t: 9000 if t >= now - timedelta(days=2) else 2500).trend(now) == 1.6  # kept within limits
    assert History().trend(now) == 1.0


def test_lowest_grid_limit_when_it_costs_nothing():
    plan = make_plan(80, slots(datetime(2027, 1, 11), 144, 1500), S)
    assert all(p.grid_limit_w <= 3500 for p in plan[:24])  # a surprise then meets a full battery, not a high limit


def test_keeps_enough_for_a_day_like_the_worst_one():
    start = datetime(2027, 1, 25, 3)  # the dear morning begins at 06:00
    times = slots(start, 144, 1200)
    h = january(lambda t: 6500 if t.day == 19 and 6 <= t.hour < 9 else 1200)
    calm, careful = make_plan(30, times, S), make_plan(30, times, S, past=h.past([x.start for x in times]))
    six = 11  # the last quarter hour before 06:00
    assert calm[six].soc < 32 and careful[six].soc > 50
    assert max(p.grid_w for p in careful) <= 6000


def test_reacts_to_a_sudden_high_use():
    now, h = datetime(2027, 1, 25, 17), january(1500)
    for i in range(17 * 4):
        h.add(datetime(2027, 1, 25) + i * SLOT, 7500 if i >= 66 else 1500, 0)
    times = slots(now, 144, 1500)
    likely, careful = h.surprise(now, [x.load_w for x in times])
    assert 6000 < likely[0] < 7500 and likely[40] < 1700 and careful[15] == 7500 and careful[16] < 3000
    assert h.surprise(datetime(2027, 3, 1), [1500.0]) == ([1500.0], [1500.0])  # nothing measured just now
    # Four hours like this from a battery at 95 %: it lasts, and the grid never gives all of the 7500 W
    soc, worst = 95.0, 0.0
    for i in range(16):
        when = now + i * SLOT
        if i % 2 == 0:
            times = slots(when, 144, 1500)
            likely, careful = h.surprise(when, [x.load_w for x in times])
            for x, watts in zip(times, likely):
                x.load_w = watts
            plan = make_plan(soc, times, S, past=[careful])
        r = step(soc, 7500, 0, plan[i % 2].command(), 900, S)
        soc, worst = r.soc, max(worst, r.grid_w)
        h.add(when, 7500, 0)
    assert soc > 21 and worst < 6000


def test_no_switching_for_almost_no_gain():
    flat = Settings(prices=compile_lists(from_old({"price_midday_winter": 12.99, "price_evening": 12.99})), power_charge=False, spare_cents_per_kwh=0)
    times = slots(datetime(2027, 1, 16, 7), 8, 800)
    assert {make_plan(60, times, flat, before=b)[0].action for b in ("hold", "use")} == {"hold", "use"}
    evening = slots(datetime(2027, 1, 11, 18), 144, 1500)
    assert make_plan(90, evening, S, before="hold")[0].action == "use"  # a real gain still changes it


def ask(now, load=1200, sun=0, soc=80, s=Settings(limit_weekday_w=5000, limit_weekend_w=5000)):
    end = datetime(now.year, now.month, now.day) + timedelta(days=2)
    action = lambda t: "charge" if 9 <= t.hour < 16 else "use" if 18 <= t.hour < 21 else "hold"
    hours = [
        Hour(t, load, sun if 9 <= t.hour < 15 else 0, action(t))
        for t in (now + i * SLOT for i in range(int((end - now) / SLOT) + 7))
    ]
    advice = advise(hours, soc, s)
    return advice, words(advice, now)


def test_washing_light_follows_price_and_room():
    noon, text = ask(datetime(2026, 12, 29, 12))
    assert (noon["light"], noon["why"]) == ("green", "cheap") and noon["until"] == "2026-12-29T15:15:00"
    assert text["tip"] == "Vklopiš lahko do 15:15."
    evening, text = ask(datetime(2026, 12, 29, 19))
    assert (evening["light"], evening["why"]) == ("red", "dear") and evening["saves_cents"] > 30
    assert text["tip"].startswith("Najboljši čas za vklop: jutri med 8:") and "0,3" in text["saves"]
    assert ask(datetime(2026, 12, 29, 21))[0]["light"] == "yellow"  # a normal price
    busy = ask(datetime(2026, 12, 29, 12), load=3000, soc=30)[0]
    assert (busy["light"], busy["why"]) == ("yellow", "busy")
    full = ask(datetime(2026, 12, 29, 12), load=4600, soc=30)[0]
    assert (full["light"], full["why"]) == ("red", "full")


def test_washing_light_with_sun_and_without_sensors():
    sunny = ask(datetime(2027, 7, 5, 12), load=500, sun=6000, soc=100)[0]
    assert (sunny["light"], sunny["why"]) == ("green", "sun")
    blind, text = ask(datetime(2026, 12, 29, 12), load=9000, soc=None)
    assert blind["price_only"] and blind["light"] == "green" and "oba" not in text["reason"]
    assert len({t for t, _ in blind["starts"]}) == 36 * 4  # every start until midnight tomorrow


def test_washing_never_suggests_the_night():
    for hour in range(24):
        for load in (800, 3500, 4600):
            best = ask(datetime(2027, 1, 4, hour), load=load, soc=40)[0]["best"]
            assert best is None or 6 <= datetime.fromisoformat(best["from"]).hour < 21


FIVE = timedelta(minutes=5)
WASH = [2000] * 5 + [150] * 6 + [5] * 2 + [150] * 5 + [500] * 2  # 100 minutes, with a short pause
MORNING = datetime(2026, 12, 29, 8)


def rows(*parts):
    """5-minute averages from 08:00: watts one after the other."""
    return [(MORNING + i * FIVE, w) for i, w in enumerate(w for p in parts for w in p)]


def test_finds_runs_of_a_machine():
    seen = rows([1] * 6, WASH, [1] * 20, [12, 1, 1] * 6, WASH, [1] * 5)  # the 12 W: turning the laundry after the end
    runs, ongoing = find_runs(seen, seen[-1][0] + FIVE)
    assert ongoing is None and [r["minutes"] for r in runs] == [100, 100]
    assert runs[0]["start"] == "2026-12-29T08:30:00" and runs[0]["kwh"] == pytest.approx(sum(w for w in WASH if w > 25) / 12000, abs=0.001)
    assert runs[0]["profile"][:3] == [2000, 1383, 150] and len(runs[0]["profile"]) == 7
    # Still running, begun before the data, with a hole in the data, or only a moment: not a run to learn from
    assert find_runs(rows([1] * 6, WASH[:8]), MORNING + 14 * FIVE) == ([], MORNING + 6 * FIVE)
    assert find_runs(rows(WASH, [1] * 9), MORNING + 40 * FIVE)[0] == []
    hole = [r for i, r in enumerate(rows([1] * 6, WASH, [1] * 9)) if i not in (12, 13, 14)]
    assert find_runs(hole, MORNING + 40 * FIVE)[0] == []
    assert find_runs(rows([1] * 6, [2000], [1] * 9), MORNING + 40 * FIVE)[0] == []


def test_machine_learns_and_sees_a_run():
    m = Machine("sensor.x")
    m.learn(rows([1] * 6, WASH, [1] * 9), MORNING + 40 * FIVE)
    m.learn(rows([1] * 6, WASH, [1] * 9), MORNING + 41 * FIVE)  # the same run again
    assert len(m.runs) == 1 and m.typical()["minutes"] == 100
    start, minute = datetime(2026, 12, 29, 14), timedelta(minutes=1)
    for i in range(5):
        m.sample(start + i * minute, 1)
    assert m.since is None and m.remaining(start, S) == []
    for i in range(5, 36):
        m.sample(start + i * minute, 2000)
    now = start + 35 * minute
    assert m.since == start + 5 * minute and m.ends(now) == start + 105 * minute
    assert m.remaining(now, S) == m.typical()["profile"][2:] and m.average(now - 10 * minute, now) == 2000
    for i in range(36, 40):
        m.sample(start + i * minute, 3)  # a short pause is not the end
    assert m.since
    for i in range(40, 60):
        m.sample(start + i * minute, 3)
    assert m.since is None
    m.sample(start + 60 * minute, None)  # plug not reachable
    assert Machine("sensor.y").typical() is None and sum(guess(S)) / 4 == 2000


def test_running_machine_in_the_washing_light():
    now = datetime(2026, 12, 29, 12)
    hours = [Hour(now + i * SLOT, 4500 if i < 4 else 1200, 0, "charge") for i in range(36 * 4 + 7)]
    limit = Settings(limit_weekday_w=5000)
    alone = advise(hours, 31, limit, running={"washer": 4})
    text = words(alone, now, {"washer": datetime(2026, 12, 29, 13)})
    assert alone["light"] == "red" and text["busy"] == ["Pralni stroj dela, konča okoli 13:00."]  # no room for the dryer yet
    assert "2026-12-29T12:30" <= alone["best"]["from"] <= "2026-12-29T13:00:00"
    full = words(advise(hours, 80, limit, running={"washer": 4}), now)
    assert full["reason"].endswith("še drugi stroj.") and full["busy"] == ["Pralni stroj dela."]
    assert words(advise(hours, 80, limit, running={"washer": 4, "dryer": 2}), now)["head"] == "Oba stroja že delata"


def test_running_machine_is_no_surprise():
    now, h = datetime(2027, 1, 25, 17), january(1500)
    for i in range(17 * 4):
        h.add(datetime(2027, 1, 25) + i * SLOT, 3500 if i >= 66 else 1500, 0)
    expected = [1500.0] * 20
    assert h.surprise(now, expected, 2000)[0] == expected and h.surprise(now, expected)[0][0] > 3000


def test_weekday_and_weekend_limit():
    assert grid_limit(datetime(2026, 12, 28), S) == 6000  # Monday
    assert grid_limit(datetime(2026, 12, 27), Settings(limit_weekend_w=6500)) == 6500  # Sunday


def test_heat_pump_slows_charging():
    cmd = Command(6000, 100, True, 10)
    calm, busy = step(50, 800, 0, cmd, 60, S), step(50, 4500, 0, cmd, 60, S)
    assert calm.battery_w < busy.battery_w < 0
    assert calm.grid_w <= 6000 and busy.grid_w <= 6000


def test_house_alone_above_limit_uses_battery():
    r = step(50, 9000, 0, Command(6000, 100, True, 10), 60, S)
    assert r.grid_w <= 6000 and r.battery_w > 0


def test_plan_never_above_limit_or_10_amps_or_in_the_evening():
    heat = lambda t: 4500 if t.hour % 3 == 0 else 900
    plan = make_plan(25, slots(datetime(2026, 12, 28, 0), 192, heat), S)
    for p in plan:
        hour = datetime.fromisoformat(p.start).hour
        assert p.grid_w <= p.grid_limit_w and p.grid_charge_current <= 10
        assert p.grid_limit_w <= 6000
        if 18 <= hour < 21:
            assert not p.grid_charge and p.grid_w < 100
    assert any(p.action == "charge" for p in plan)


def test_summer_charges_at_midday_for_the_whole_night():
    plan = make_plan(25, slots(datetime(2027, 7, 1, 0), 144), S)
    assert all(p.grid_w == 0 for p in plan if "2027-07-01T16" <= p.start < "2027-07-02T08")
    assert all(9 <= datetime.fromisoformat(p.start).hour < 16 for p in plan if p.grid_charge)


def test_only_energy_that_is_kept_is_for_the_bad_weather():
    begin = datetime(2027, 1, 14, 21)
    plan = make_plan(45, slots(datetime(2027, 1, 13, 12), 144, load=2000, alert=lambda t: t >= begin), S)
    early = [p for p in plan if p.action == "charge" and p.start < "2027-01-13T18"]
    late = [p for p in plan if p.action == "charge" and "2027-01-14T12" <= p.start < "2027-01-14T21"]
    assert early and late and min(p.soc for p in plan if p.start < "2027-01-14T12") < max(p.soc for p in early) - 10
    assert not any("Bad weather" in p.reason for p in early) and all("Cheap now" in p.reason for p in early)
    assert all("Bad weather is coming" in p.reason for p in late) and late[-1].soc > 90


def test_reasons_match_the_battery():
    day = [Slot(datetime(2026, 12, 29, 12) + i * SLOT, 1500, 1540) for i in range(4)]
    assert make_plan(67, day, S)[0].reason == "Solar covers the house"
    night = [Slot(datetime(2026, 12, 29, 3) + i * SLOT, 700, 0) for i in range(4)]
    assert make_plan(21, night, S)[0].reason == "Battery is at its minimum"


def test_reasons_of_a_held_battery():
    # Dear all evening, and the battery has only enough for a part of it
    def reasons(soc, price, alert=()):
        plan = [PlanSlot(f"2027-01-13T{18 + i // 4}:{i % 4 * 15:02d}", a, "", round(p, 2), 2000, 0, 0, w, level, i in alert, 3600, 30, False, 0)
                for i, (a, w, level, p) in enumerate(zip(("hold", "use", "use"), (0, 1900, 1900), soc, price))]
        _finish(plan, price, S)
        return plan[0].reason

    assert reasons((50, 47, 44), (26.404, 26.2, 26.2)) == "The battery is not enough for all expensive hours"
    assert reasons((50, 47, 44), (26.396, 26.404, 26.404)) == "The battery is not enough for all expensive hours"  # rounding is no higher price
    assert reasons((50, 47, 44), (18, 26, 26)) == "Keep the battery for more expensive hours"
    assert reasons((50, 47, 44), (26, 18, 18)) == "Using the battery now would save almost nothing"
    assert reasons((100, 100, 100), (26, 18, 18), (1, 2)) == "Keep the battery full for the bad weather"


def test_storm_is_full_before_and_held():
    begin = datetime(2026, 12, 29, 8)
    plan = make_plan(30, slots(datetime(2026, 12, 28, 21), 96, alert=lambda t: begin <= t < begin + timedelta(hours=10)), S)
    during = [p for p in plan if p.alert]
    assert during and all(p.soc >= 98 for p in during)


def test_the_time_of_a_warning_is_local():
    zone = timezone(timedelta(hours=1))
    alerts = [{"start": "2027-01-15T18:00:00+00:00", "end": "2027-01-16T08:59:00+00:00", "event": "Wind", "area": "North"}]
    said = lambda *t: [a["when"] for a in online.shown(alerts, datetime(2027, 1, *t, tzinfo=zone))]
    assert said(14, 11) == ["from Friday 19:00 to Saturday 09:59"] and said(15, 21) == ["until Saturday 09:59"]
    assert said(16, 9, 59) == []
    # The plan compares real times, so it never had this mistake
    at = [online.alert_at(alerts, datetime(2027, 1, *t, tzinfo=zone)) for t in ((15, 18, 45), (15, 19), (16, 9, 45), (16, 10))]
    assert at == [False, True, True, False]


def test_warning_feed():
    entry = """<entry><cap:areaDesc>{a}</cap:areaDesc><cap:event>Wind</cap:event><cap:severity>{s}</cap:severity>
    <cap:onset>2026-12-28T08:00:00+00:00</cap:onset><cap:expires>2026-12-29T09:00:00+00:00</cap:expires></entry>"""
    xml = '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">' + "".join(
        entry.format(a=a, s=s) for a, s in (("North", "Severe"), ("South", "Extreme"), ("North", "Moderate"))) + "</feed>"
    assert len(online.parse_alerts(xml)) == 2
    assert len(online.parse_alerts(xml, "North-West")) == 2  # unknown area names always count
    assert not online.parse_alerts(xml.replace("Wind", "Severe High temperature Warning"))
    assert len(online.parse_alerts(xml.replace("Wind", "Severe High temperature Warning"), "", "all")) == 2
    assert len(online.parse_alerts(xml.replace("Wind", "Severe Thunderstorms Warning"))) == 2
    assert len(online.parse_alerts(xml.replace("Wind", "Severe Rain Warning"), "", "rain")) == 2
    unlikely = xml.replace("<cap:onset>", "<cap:certainty>Unlikely</cap:certainty><cap:onset>")
    assert not online.parse_alerts(unlikely) and len(online.parse_alerts(unlikely.replace("Unlikely", "Likely"))) == 2
    xml = xml.replace(">North<", ">Slovenia / North-West<").replace(">South<", ">Slovenia / South-West<")
    found = online.parse_alerts(xml, "north west")
    assert len(found) == 1 and online.alert_at(found, datetime.fromisoformat("2026-12-28T12:00:00+01:00"))
    assert not online.alert_at(found, datetime.fromisoformat("2026-12-29T12:00:00+01:00"))
    assert len(online.parse_alerts(xml, "North-West, South-West")) == len(online.parse_alerts(xml, "Nort-Wst")) == 2
    assert not online.parse_alerts(xml, "Central")


def test_panels_and_solar():
    assert online.parse_panels("5.4,30,180; 3.2,30,90") == [(5.4, 30, 180), (3.2, 30, 90)]
    with pytest.raises(ValueError):
        online.parse_panels("5.4,30")
    got = online.parse_solar({"hourly": {"time": ["2026-12-28T11:00"], "global_tilted_irradiance": [500]}}, 10)
    assert got == {"2026-12-28T10:00:00+00:00": 4250}


def test_power_factor_is_not_a_setting():
    c = Changes(items=[{"setting": "Grid Power Factor"}, {"setting": "Grid Peak shaving"}])
    assert [x["setting"] for x in c.items] == ["Grid Peak shaving"]
    now = datetime(2026, 12, 29, 9)
    for minute, factor, limit in ((0, "42.1", "1000"), (1, "9.9", "1000"), (2, "80", "6000")):
        new = c.check(now + timedelta(minutes=minute), {"a": ("Grid Power Factor", factor, "%"), "b": ("Grid Peak shaving", limit, "W")}, {})
    assert [x["setting"] for x in new] == ["Grid Peak shaving"] and len(c.items) == 2


def test_setting_changes():
    def read(soc, limit, slots=range(1, 7)):
        return {**{f"p{i}": (f"Program {i} SOC", soc, "%") for i in slots}, "lim": ("Grid Peak shaving", limit, "W")}

    c, t = Changes(), datetime(2026, 12, 27, 0, 0)
    assert c.check(t, read("30", "6500"), {}) == []  # the first reading is only remembered
    assert c.check(t + timedelta(minutes=1), read("30.0", "6500.0"), {}) == []  # same value, written differently
    new = c.check(t + timedelta(minutes=2), read("21", "1000"), {"soc": 29})
    assert [(x["setting"], x["old"], x["new"], x["soc"], x["time_unknown"]) for x in new] == [
        ("Program 1-6 SOC", "30", "21", 29, False), ("Grid Peak shaving", "6500", "1000", 29, False)]
    c.check(t + timedelta(minutes=3), {}, {})  # the inverter does not answer: nothing is forgotten
    later = Changes(**c.as_dict()).check(t + timedelta(hours=2), read("100", "1000", range(1, 3)), {})
    assert [(x["setting"], x["old"], x["time_unknown"]) for x in later] == [("Program 1, 2 SOC", "21", True)]


def make_days(made, days=10, first=1):
    """Service forecasts for past December days, and what the panels made of them. `made` maps (day, slot, watts) to watts."""
    f, real = Forecast(panels="p"), {}
    for d in range(first, first + days):
        for slot in range(96):
            when = datetime(2026, 12, d, slot // 4, slot % 4 * 15)
            raw = 5000 * (0.4 + d % 3 * 0.3) if 32 <= slot < 64 else 0
            f.remember(when, raw, raw, 500)
            real.setdefault(when.date().isoformat(), {})[slot] = [500, made(d, slot, raw), 15]
    return f, real


def test_forecast_learns_a_steady_difference():
    # 20 % less all day, and shade before 10:00
    f, real = make_days(lambda d, slot, w: w * (0.2 if slot < 40 else 0.8))
    f.learn(real, date(2026, 12, 11))
    assert f.days_used == 10 and 0.65 < f.day_factor < 0.85
    morning, noon = (f.correct(datetime(2026, 12, 11, h), 5000) for h in (9, 12))
    assert abs(morning - 1000) < 1100 and abs(noon - 4000) < 300  # both far nearer than 5000
    again = Forecast(**json.loads(json.dumps(f.as_dict())))
    again.learn(real, date(2026, 12, 11))
    assert again.hours == f.hours


def test_forecast_stays_near_the_service_without_evidence():
    f, real = make_days(lambda d, slot, w: w * (0.7 if d % 2 else 1.3))  # no direction
    f.learn(real, date(2026, 12, 11))
    assert 0.9 < f.day_factor < 1.1
    f, real = make_days(lambda d, slot, w: w * 0.5, days=2)  # too few days
    f.learn(real, date(2026, 12, 3))
    assert f.day_factor == 1 and f.correct(datetime(2026, 12, 3, 12), 4000) == 4000
    f, real = make_days(lambda d, slot, w: 0 if d > 5 else w)  # snow on the panels, or switched off
    f.learn(real, date(2026, 12, 11))
    assert f.days_used == 5 and f.day_factor == pytest.approx(1)


def test_forecast_ignores_solar_reduced_by_a_full_battery():
    f, real = make_days(lambda d, slot, w: 300 if slot >= 52 and w else w)
    f.learn(real, date(2026, 12, 11))
    assert f.day_factor < 0.85  # what would happen without the marks
    for d in range(1, 11):
        for slot in range(52, 64):
            f.mark_reduced(datetime(2026, 12, d, slot // 4, slot % 4 * 15))
    f.learn(real, date(2026, 12, 11))
    assert f.day_factor == pytest.approx(1) and f.correct(datetime(2026, 12, 11, 14), 3000) == pytest.approx(3000)
    assert may_be_reduced(100, 0, 0, 6000) and may_be_reduced(60, -20, 0, 6000)
    assert not may_be_reduced(100, 1500, 0, 6000) and not may_be_reduced(60, 0, -3000, 6000)
    assert not may_be_reduced(100, -3000, 0, 6000)  # the surplus is sold, so the panels give all they can
    assert may_be_reduced(100, -5900, 0, 6000)  # the export is at its limit
    assert may_be_reduced(100, -5, 0, 0)  # selling is off


def test_marks_of_an_older_version_are_made_again():
    f = Forecast(days={"2026-12-01": {"48": [1, 1, 1]}}, reduced={"2026-12-01": [48], "2026-12-02": [50]}, panels="p", filled=True)
    assert f.reduced == {"2026-12-02": [50]} and not f.filled and f.days
    f.mark_reduced(datetime(2026, 12, 1, 12))
    f.filled = True
    again = Forecast(**json.loads(json.dumps(f.as_dict())))
    assert again.reduced == {"2026-12-01": [48], "2026-12-02": [50]} and again.filled


def test_a_correction_that_made_it_worse_is_not_used():
    f, real = make_days(lambda d, slot, w: w * (0.6 if d <= 7 else 1.3), days=10)  # other than before
    f.learn(real, date(2026, 12, 11))
    assert not f.better and f.days_used == 10
    assert f.correct(datetime(2026, 12, 11, 12), 4000) == 4000
    f, real = make_days(lambda d, slot, w: w * 0.6, days=10)
    f.learn(real, date(2026, 12, 11))
    assert f.better and f.correct(datetime(2026, 12, 11, 12), 4000) < 3000


def test_forecast_keeps_the_first_one_and_forgets_other_panels():
    f, when = Forecast(panels="a"), datetime(2026, 12, 1, 12)
    f.remember(when, None, 700, 500)
    f.remember(when, 1000, 900, 500)  # the service answered later: now it counts
    f.remember(when, 2000, 1800, 600)
    assert f.days["2026-12-01"][48] == [1000, 900, 500]
    f.filled = True
    f.set_panels("b")
    assert f.days["2026-12-01"][48] == [None, 900, 500] and not f.filled


def test_only_the_writer_can_write():
    """One single service call, in writer.py. No sockets, no Modbus anywhere, and only GET requests.

    One exception: the message "I am alive" to the watchdog of the proxy.
    """
    calls, posts = [], []
    banned_calls = {"call", "post", "put", "patch", "delete", "write_register", "write_registers", "async_set", "connect"}
    banned_modules = {"socket", "requests", "pymodbus", "pysolarmanv5", "subprocess", "telnetlib", "urllib", "http"}
    for path in ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "async_call":
                    calls.append((path.name, ast.unparse(node.func.value)))
                    continue
                if node.func.attr == "post":
                    posts.append((path.name, ast.unparse(node.args[0])))
                    continue
                assert node.func.attr not in banned_calls, f"{path.name}:{node.lineno}"
            if isinstance(node, ast.Attribute):
                assert node.attr != "services" or path.name == "writer.py", f"{path.name}:{node.lineno}"
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            assert not banned_modules & {n.split(".")[0] for n in names}, path.name
    assert calls == [("writer.py", "self.hass.services")]
    assert posts == [("coordinator.py", "url + '/alive'")]


def test_quarters_average_and_fill_from_the_older_data():
    q, t = Quarters(), datetime(2026, 12, 28, 12, 1)
    q.add(t, 1000, 500, -100, -400, 50, 40)
    q.add(t + timedelta(minutes=1), 3000, 500, -100, -2400, 52, 40)
    assert q.rows("2026-12-28")[48] == [2000, 500, -100, -1400, 51, 40, 2]
    assert Quarters(**json.loads(json.dumps(q.as_dict()))).days == q.days
    for d in range(5):
        q.add(t + timedelta(days=d), 0, 0, 0, 0, 50, 50)
    assert len(q.days) == 3

    track = [["2026-12-27T23:45:00+01:00", 40, 30, 0, 0, 0, 0], ["2026-12-28T00:00:01+01:00", 38, 30, 700, 0, 0, 0],
             ["2026-12-28T00:15:01+01:00", 36, 30, 900, 0, 0, 0], ["2026-12-28T03:00:01+01:00", 36, 30, 900, 0, 0, 0]]
    q = Quarters()
    q.seed(track, {"2026-12-28": {0: [1000, 200, 15]}}, "2026-12-28")
    q.days["2026-12-28"][0] = [round(v) for v in q.days["2026-12-28"][0]]
    assert q.days == {"2026-12-28": {0: [200, 1000, 900, -100, 37, 30, 1]}}  # the grid average belongs to the time before
    # A restart at 01:20: the lines are off the quarter, and nothing is known from 01:15 to 01:20
    track = [["2026-12-28T01:00:00+01:00", 40, 30, 0, 0, 0, 0], ["2026-12-28T01:15:00+01:00", 40, 30, 600, 0, 0, 0],
             ["2026-12-28T01:20:00+01:00", 40, 30, None, None, 0, 0], ["2026-12-28T01:24:00+01:00", 40, 30, 300, 0, 0, 0],
             ["2026-12-28T01:36:00+01:00", 40, 30, 900, 0, 0, 0]]
    q = Quarters({"2026-12-28": {4: [0, 0, 0, 0, 0, 0, 9]}})
    q.seed(track, {"2026-12-28": {k: [1000, 0, 15] for k in range(8)}}, "2026-12-28")
    assert set(q.rows("2026-12-28")) == {4, 5, 6} and q.rows("2026-12-28")[4][6] == 9  # what was measured is not replaced
    assert q.rows("2026-12-28")[5][2] == pytest.approx((4 * 300 + 6 * 900) / 10) and q.rows("2026-12-28")[6][2] == 900
    days = heat({"2026-12-27": {0: [1000, 0, 1], 1: [2000, 0, 1]}}, datetime(2026, 12, 28, 9))
    assert [d["day"] for d in days] == ["2026-12-27", "2026-12-28"] and days[0]["values"][:2] == [1500, None]


def test_block_times_for_the_page():
    winter, summer = network.block_times(2026, 12), network.block_times(2027, 7)
    assert list(winter) == [1, 2, 3, 4] and list(summer) == [3, 4, 5]
    assert winter[1] == {"workday": [[7, 14], [16, 20]], "off": []} and winter[4] == {"workday": [], "off": [[0, 6], [22, 24]]}
    assert summer[5]["workday"] == [[0, 6], [22, 24]]
    now = datetime(2026, 12, 29, 9)
    assert network.next_time(now, 4) is None  # no weekend or holiday night is left in December
    assert network.next_time(now, 3) == datetime(2026, 12, 29, 22) and network.next_time(now, 1) == now
    for month in range(1, 13):  # every hour of every month belongs to a block that the page lists
        for day in range(1, 29):
            assert {network.block(datetime(2027, month, day, h)) for h in range(24)} <= set(network.block_times(2027, month))


def test_usual_miss_needs_three_full_days():
    f, real = make_days(lambda d, slot, w: w * 0.8, days=3)
    assert f.usual_miss(real) is None
    f, real = make_days(lambda d, slot, w: w * 0.8, days=6)
    assert f.usual_miss(real) == pytest.approx(0.2)
    day = {k: [None, None, 1000] for k in range(96)}  # the house used a tenth more than expected
    f.days = {f"2027-01-{d:02d}": day for d in range(1, 6)}
    used = {d: {k: [1100, 0, 1] for k in range(96)} for d in f.days}
    assert f.usual_house_miss(used) == pytest.approx(0.1)
    assert f.usual_house_miss({d: v for d, v in used.items() if d < "2027-01-03"}) is None


def _evening(charge=(), extra=()):
    """12:00 to 24:00, 1 kW house use. `charge` and `extra`: {hour: value}."""
    start = datetime.fromisoformat("2027-01-13T12:00:00+01:00")
    out = []
    for i in range(48):
        t = start + timedelta(minutes=15 * i)
        more = dict(extra).get(t.hour, 0)
        out.append(Slot(t, 1000 + more, 0, False, dict(charge).get(t.hour), more))
    return out


def test_a_manual_charge_reaches_its_level_even_when_energy_is_expensive():
    plain = make_plan(50, _evening(), S, {"2027-01": {1: 5000, 2: 5000}})
    assert all(p.action != "charge" for p in plain if p.start[11:13] in ("18", "19"))
    plan = make_plan(50, _evening(charge={18: 70, 19: 70}), S, {"2027-01": {1: 5000, 2: 5000}})
    mine = [p for p in plan if p.manual]
    assert [p.start[11:16] for p in mine] == ["18:00", "18:15", "18:30", "18:45", "19:00", "19:15", "19:30", "19:45"]
    assert mine[-1].soc >= 69.5 and all(p.action == "charge" and p.grid_charge for p in mine)
    assert all(p.target_soc >= 70 and p.reason == f"Your manual charge to {p.target_soc:.0f} %" for p in mine)
    assert all(p.grid_w <= S.limit_weekday_w for p in plan)


def test_a_manual_charge_keeps_a_fuller_battery():
    mine = [p for p in make_plan(90, _evening(charge={13: 60}), S) if p.manual]
    assert len(mine) == 4 and mine[-1].soc >= 89


def test_extra_power_makes_the_plan_store_more_before_the_evening():
    peaks = {"2027-01": {1: 4000, 2: 4000}}
    plain = make_plan(40, _evening(), S, peaks)
    more = make_plan(40, _evening(extra={16: 2500, 17: 2500, 18: 2500, 19: 2500}), S, peaks)
    at = lambda plan: next(p.soc for p in plan if p.start[11:16] == "15:45")
    assert at(more) > at(plain) + 10 and next(p for p in more if p.start[11:16] == "18:00").extra_w == 2500


def test_own_changes_are_checked():
    now = datetime.fromisoformat("2027-01-13T14:07:30+00:00")
    a = own.make({"kind": "load", "watts": "2500", "hours": "4"}, now, [])
    assert (a["start"], a["end"], a["amount"]) == ("2027-01-13T14:00:00+00:00", "2027-01-13T18:00:00+00:00", 2500)
    b = own.make({"kind": "charge", "target": 80, "hours": 1, "start": "2027-01-13T17:00:00+01:00"}, now, [a])
    assert b["id"] == 2 and b["start"] == "2027-01-13T16:00:00+00:00"
    at = datetime.fromisoformat("2027-01-13T17:15:00+01:00")
    assert own.extra_watts([a, b, a], at) == 5000 and own.charge_to([a, b], at) == 80
    assert own.charge_to([a, b], at + timedelta(hours=1)) is None and own.running([a, b], at + timedelta(hours=1)) == [a]
    for wrong in ({}, {"kind": "sell", "watts": 1, "hours": 1}, {"kind": "load", "watts": "x", "hours": 1}, {"kind": "load", "watts": "nan", "hours": 1},
                  {"kind": "load", "watts": 100, "hours": "nan"}, {"kind": "load", "watts": 100, "hours": 99}, {"kind": "charge", "target": 120, "hours": 1},
                  {"kind": "load", "watts": 100, "hours": 1, "start": "2027-01-13T17:00:00"}, {"kind": "load", "watts": 100, "hours": 1, "start": "2027-01-20T17:00:00+01:00"}, []):
        with pytest.raises(ValueError):
            own.make(wrong, now, [])


def test_announced_power_is_not_counted_twice():
    h, now = History(), datetime.fromisoformat("2027-01-13T17:00:00+01:00")
    for t in (now - timedelta(minutes=15), now - timedelta(minutes=30)):
        h.add(t, 3500, 0)
    assert h.surprise(now, [1000.0] * 40)[0][0] > 2500
    assert h.surprise(now, [1000.0] * 40, planned=2500)[0][0] == pytest.approx(1000)
    assert h.surprise(now, [1000.0] * 40, planned=6000)[0][0] == pytest.approx(1000)  # announced more than it takes


def _minutes(values, start="2027-01-13T17:00:00+01:00"):
    """Feeds one value a minute. Returns the watcher and the minutes in which it saw something."""
    s, t = Sudden(), datetime.fromisoformat(start)
    return s, [i for i, w in enumerate(values) if s.add(t + timedelta(minutes=i), w)]


def test_a_sudden_change_is_seen_with_the_second_reading():
    s, seen = _minutes([800] * 10 + [4000] * 6)
    assert seen == [11] and s.present()[1] == 4000
    s, seen = _minutes([800] * 10 + [4000] * 40)
    assert seen == [11] and s.present() is None  # after half an hour it is the normal level
    assert _minutes([800] * 10 + [4000] * 25 + [900] * 5)[1] == [11, 36]  # switched off
    assert _minutes([800] * 10 + [4000] + [800] * 10)[1] == []  # one single high value
    assert _minutes([800, 1200, 2000, 1500, 2200, 1000, 900] * 4)[1] == []


def test_a_stove_that_goes_on_and_off_does_not_start_a_plan_each_time():
    s, seen = _minutes([800] * 20 + ([3400] * 4 + [900] * 4) * 6)
    assert seen[0] == 21 and len(seen) <= 5
    assert s.present() is None  # so the average of the last half hour counts


def test_after_a_gap_nothing_is_compared():
    s, t = Sudden(), datetime.fromisoformat("2027-01-13T17:00:00+01:00")
    for i in range(5):
        s.add(t + timedelta(minutes=i), 800)
    assert not s.add(t + timedelta(minutes=40), 5000) and not s.add(t + timedelta(minutes=41), 5000)


def test_warning_when_the_battery_is_too_low_for_the_expensive_hours():
    def check(clock, soc, load, limit=5000):
        s = replace(S, limit_weekday_w=limit, limit_weekend_w=limit)
        now = datetime.fromisoformat(f"2027-01-13T{clock}:00+01:00")
        day = slots(now.replace(minute=now.minute // 15 * 15), 96, load)
        return shortage(soc, day, make_plan(soc, day, s, {"2027-01": {1: limit, 2: limit}}), s, now)

    late = check("17:05", 38, 3000)
    assert late["late"] and late["at"][11:16] == "18:00" and late["until"][11:16] == "21:00"
    assert late["reached"] <= late["best"] < 60 < late["needed"]
    assert "not enough time" in sentence(late, True) and "switch something big off" in sentence(late, True)
    assert "not your real battery" in sentence(late, False)
    assert check("17:05", 95, 1500) is None  # full enough
    assert check("10:00", 38, 1000) is None  # time enough
    assert check("18:30", 38, 3000) is None  # the expensive hours are running, and the next ones are far away
    # The last minutes of a quarter hour count: less time, less energy
    assert check("17:14", 38, 3000)["best"] <= check("17:01", 38, 3000)["best"]


def test_warning_says_when_more_charging_would_not_pay():
    s, now = replace(S, limit_weekday_w=5000), datetime.fromisoformat("2027-01-13T16:00:00+01:00")
    day = slots(now, 96, 2000)
    plan = make_plan(50, day, s, {"2027-01": {1: 3400, 2: 3400}})
    x = shortage(50, day, [replace(p, soc=50) for p in plan], s, now)
    assert not x["late"] and "network power charge" in sentence(x, False)


def test_lost_readings_are_counted_and_only_a_long_gap_is_major():
    from custom_components.evenpeak.core.health import Health

    t = datetime.fromisoformat("2027-01-13T12:00:00+01:00")
    h, m = Health(), lambda i: t + timedelta(minutes=i)
    for i in range(5):
        h.reading(m(i), None)  # Home Assistant is starting
    h.reading(m(5), m(5))
    h.reading(m(6), None)
    h.reading(m(7), m(7))
    assert h.report(m(7), False)["state"] == "ok" and h.report(m(7), False)["today"]["gaps"] == 0
    for i in range(8, 14):
        h.reading(m(i), None)
    x = h.report(m(13), False)
    assert (x["state"], x["today"]["gaps"], x["today"]["gap_minutes"]) == ("minor", 1, 6) and x["gap_since"] == m(7).isoformat()
    h.reading(m(14), m(14))
    assert h.report(m(14), False)["gap_since"] is None and h.report(m(14), False)["state"] == "minor"
    for i in range(15, 36):
        h.reading(m(i), m(14))  # the sensors have a value, but an old one
    assert "since 12:14" in h.major(m(35)) and h.total["gaps"] == 2
    h = Health(**json.loads(json.dumps(h.as_dict())))
    tomorrow = m(24 * 60)
    h.reading(tomorrow, tomorrow)
    assert h.report(tomorrow, False)["state"] == "ok" and h.report(tomorrow, False)["total"]["gaps"] == 2


def test_never_a_reading_after_a_start_is_a_gap_too():
    from custom_components.evenpeak.core.health import Health

    h, t = Health(), datetime.fromisoformat("2027-01-13T12:00:00+01:00")
    for i in range(25):
        h.reading(t + timedelta(minutes=i), None)
    assert h.major(t + timedelta(minutes=25)) and h.total["gaps"] == 1


def test_counters_of_the_proxy():
    from custom_components.evenpeak.core.health import Health

    h, t = Health(), datetime.fromisoformat("2027-01-13T12:00:00+01:00")
    status = {"started": 100, "failed_tries": 9, "read_errors": 4, "write_errors": 0, "writes_refused": 1}
    h.from_proxy(t, status)
    assert not h.total and h.report(t, True)["proxy"] is True  # what was before has no known day
    h.from_proxy(t, {**status, "read_errors": 6, "failed_tries": 15})
    assert h.today == {"proxy_read_errors": 2, "proxy_failed_tries": 6} and not h.major(t)
    h.from_proxy(t, {**status, "started": 200, "read_errors": 3, "failed_tries": 0, "writes_refused": 0})  # the proxy started again
    assert h.total["proxy_read_errors"] == 5
    for bad in (None, {}, [], {"started": "x"}):
        h.from_proxy(t, bad)
        assert h.report(t, True)["proxy"] is False
    h.from_proxy(t, {"started": 200, "read_errors": 3, "failed_tries": 0, "writes_refused": 0, "write_errors": 3})
    assert "3 write errors" in h.major(t) and not h.major(t + timedelta(hours=1))
    assert h.report(t, False)["proxy"] is None


def test_which_settings_matter_when_somebody_else_changes_them():
    from custom_components.evenpeak.core.changes import important

    for name, new, matters in (
        ("Grid Peak shaving", "off", True), ("Grid Peak shaving", "3600", False), ("Battery Grid Charging", "off", True),
        ("Battery Grid Charging Current", "5", False), ("Program 1-6 SOC", "50", False), ("Program 1-6 Charging", "Grid", False),
        ("Program 2 Time", "05:00", True), ("Time of Use", "Disabled", True), ("Work Mode", "Zero Export", True),
        ("Battery Max Charging Current", "1", True), ("Export Surplus", "on", True), ("Generator Charging", "on", False), ("Beep", "on", False),
    ):
        assert important({"setting": name, "new": new}) is matters, name


def test_the_log_of_warnings_says_what_changed():
    zone = timezone(timedelta(hours=1))
    now = datetime(2027, 1, 15, 12, tzinfo=zone)

    def w(start, end, event="Wind", severity="severe"):
        return {"start": f"2027-01-{start}:00:00+00:00", "end": f"2027-01-{end}:00:00+00:00", "event": event, "area": "North", "severity": severity}

    what = lambda old, new: [(r["what"], r["event"]) for r in online.changes(old, new, now)]
    a = w("15T18", "16T08")
    assert what([], [a]) == [("new", "Wind")] and what([a], [dict(a)]) == [] and what([], [a, a]) == [("new", "Wind")]
    assert what([a], []) == [("removed early", "Wind")]
    assert what([w("14T18", "15T08")], []) == [("over", "Wind")]
    row = online.changes([a], [w("15T20", "16T10")], now)[0]
    assert row["what"] == "changed" and row["start"] == "2027-01-15T21:00+01:00" and row["old_start"] == "2027-01-15T19:00+01:00"
    assert what([a], [w("15T18", "16T08", severity="extreme")]) == [("changed", "Wind")]
    assert what([a], [w("17T18", "18T08"), a]) == [("new", "Wind")]  # one for another day
    assert sorted(what([a], [w("15T18", "16T08", "Snow")])) == [("new", "Snow"), ("removed early", "Wind")]
    assert what([{k: v for k, v in a.items() if k != "severity"}], [a]) == []  # saved by an older version


def sunny(start, count=144, cloud=1.0, load=500):
    """Made-up sun from 6 to 20, 7 kW at most."""
    def sun(t):
        h = t.hour + t.minute / 60
        return max(0.0, 7000 * cloud * (1 - ((h - 13) / 7) ** 2))
    return [Slot(t, load, sun(t)) for t in (start + i * SLOT for i in range(count))]


SELL = replace(S, sell_evening=True, sell_sun_first=True)


def test_selling_in_the_evening_leaves_enough_for_the_night():
    day = sunny(datetime(2027, 6, 16, 17))
    plan = make_plan(100, day, SELL)
    sold = [p for p in plan if p.action == "sell"]
    assert sold and all(18 <= datetime.fromisoformat(p.start).hour < 21 for p in sold)  # the best price
    assert all(p.grid_w >= -S.max_export_w - 1 for p in sold)
    night = [p for p in plan if p.start < "2027-06-17T07"]
    # 500 W until morning is about 6 kWh; what was sold did not cause buying, and the extra part is still there
    assert max(p.grid_w for p in night) <= 0 and min(p.soc for p in night) >= S.min_soc + 4
    assert not any(p.action in ("sell", "sun") for p in make_plan(100, day, S))  # off is off


def test_nothing_is_sold_from_the_battery_when_it_must_not_be():
    for start in (datetime(2027, 1, 16, 17), datetime(2027, 11, 1, 17)):  # winter, also on a sunny day
        assert make_plan(100, sunny(start), SELL) == make_plan(100, sunny(start), S)
    dark = sunny(datetime(2027, 6, 16, 17), cloud=0.05)  # no sun tomorrow: the battery is needed for the house
    assert not any(p.action == "sell" for p in make_plan(100, dark, SELL))
    storm = sunny(datetime(2027, 6, 16, 17))
    for x in storm[40:60]:
        x.alert = True
    assert not any(p.action in ("sell", "sun") for p in make_plan(100, storm, SELL)[:60])


def test_the_grid_never_charges_more_because_of_selling():
    for cloud in (0.2, 0.4, 0.7, 1.0):
        day = sunny(datetime(2027, 6, 16, 0), cloud=cloud)
        with_, without = make_plan(40, day, SELL), make_plan(40, day, S)
        for a, b in zip(with_, without):
            assert not a.grid_charge or b.grid_charge and a.grid_charge_current <= b.grid_charge_current


def test_the_morning_sun_is_sold_only_when_there_is_enough_sun_later():
    plan = make_plan(40, sunny(datetime(2027, 6, 16, 5)), SELL)
    early = [p for p in plan if p.action == "sun"]
    assert early and all(datetime.fromisoformat(p.start).hour < 9 for p in early)  # then the sun is worth almost nothing
    assert max(p.soc for p in plan[:60]) > 95  # and still full in the afternoon
    assert not any(p.action == "sun" for p in make_plan(40, sunny(datetime(2027, 6, 16, 5), cloud=0.3), SELL)[:60])


def test_the_battery_model_sells_down_to_the_level():
    c = Command(5000, 50, False, 0, 3000)
    r = step(80, 500, 0, c, 900, S)
    assert r.grid_w == 0 and r.unused_solar_w == 3000 and r.battery_w == pytest.approx(3540)
    assert step(50, 500, 0, c, 900, S).unused_solar_w == 0
    r = step(50, 500, 3000, Command(5000, 21, False, 0, 0, False), 900, S)
    assert r.soc == 50 - 0 and r.battery_w == 0 and r.unused_solar_w == pytest.approx(2460)
