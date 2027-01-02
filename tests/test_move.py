"""From battery_planner (up to 0.15) to evenpeak. The old version is only an entry here, not its program."""
import json
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.evenpeak import move, pages
from custom_components.evenpeak.const import DOMAIN, GUESSES, MEASUREMENTS

from homeassistant.components.persistent_notification import _async_get_or_create_notifications as notes
from test_home_assistant import house  # noqa: F401 - the fixture

SETTINGS = {**{k: GUESSES[k] for k in MEASUREMENTS}, "copilot_limit": GUESSES["copilot_limit"]}


@pytest.fixture
async def old(hass, house, hass_storage):  # noqa: F811
    """Everything that an old version leaves behind."""
    e = MockConfigEntry(domain=move.OLD, title="Evenpeak", data=SETTINGS, options={"mode": "rehearse"})
    e.add_to_hass(hass)
    registry = er.async_get(hass)
    for key, name in (("plan_action", "battery_planner_plan_now"), ("control", "evenpeak_control"), ("plan_target", "my_own_name")):
        registry.async_get_or_create("sensor", move.OLD, f"{move.OLD}_{key}", suggested_object_id=name, config_entry=e)
    hass_storage[move.OLD] = {"version": 1, "minor_version": 1, "key": move.OLD, "data": {"version": "0.15.5", "sim_soc": 61.5, "peaks_since": "2026-12-28"}}
    folder = Path(hass.config.path(move.OLD))
    (folder / "inverter-settings").mkdir(parents=True)
    (folder / "inverter-settings" / "a.json").write_text("{}")
    (folder / "decisions-2026-12-v3.csv").write_text("time\n1\n")
    return e


async def add(hass):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    if flow["type"] == "form":
        assert flow["step_id"] == "move"
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done(wait_background_tasks=True)
    return flow


@pytest.mark.freeze_time("2027-01-02T12:00:30+00:00")
async def test_everything_comes_over_and_the_old_files_stay(hass, old, hass_storage):
    await add(hass)
    c, registry = hass.data[DOMAIN], er.async_get(hass)
    new = hass.config_entries.async_entries(DOMAIN)[0]
    assert c.peaks_since == "2026-12-28" and c.config["mode"] == "rehearse" and c.config["soc"] == SETTINGS["soc"]
    assert c.sim_soc == pytest.approx(61.5, abs=1)
    for name in (DOMAIN, move.OLD):  # a copy, so there is a way back
        folder = Path(hass.config.path(name))
        assert (folder / "decisions-2026-12-v3.csv").read_text() == "time\n1\n" or name == DOMAIN
        assert (folder / "inverter-settings" / "a.json").exists()
    assert hass_storage[move.OLD]["data"]["sim_soc"] == 61.5
    assert old.disabled_by is ConfigEntryDisabler.USER
    assert not er.async_entries_for_config_entry(registry, old.entry_id)
    for name in ("sensor.evenpeak_plan_now", "sensor.evenpeak_control", "sensor.my_own_name"):  # a person's own name stays
        e = registry.async_get(name)
        assert e.platform == DOMAIN and e.config_entry_id == new.entry_id and e.unique_id.startswith("evenpeak_") and hass.states.get(name).state != "unavailable"
    assert registry.async_get("sensor.battery_planner_plan_now") is None
    told = notes(hass)["evenpeak_moved"]["message"]
    assert "`sensor.battery_planner_plan_now` is now `sensor.evenpeak_plan_now`" in told and "my_own_name" not in told
    # A second start moves nothing, and deleting the old entry takes nothing away
    assert await hass.config_entries.async_reload(new.entry_id)
    await hass.config_entries.async_remove(old.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get("sensor.evenpeak_plan_now") and hass.states.get("sensor.evenpeak_plan_now").state != "unavailable"


@pytest.mark.freeze_time("2027-01-02T12:00:30+00:00")
async def test_nothing_moves_while_the_old_version_controls(hass, old):
    hass.config_entries.async_update_entry(old, options={"mode": "control"})
    flow = await add(hass)
    assert flow["type"] == "abort" and flow["reason"] == "controls"
    assert not old.disabled_by and not Path(hass.config.path(DOMAIN)).exists()


def test_a_copy_that_was_interrupted_is_made_again(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    (a / "x").write_text("1")
    (tmp_path / "b.moving").mkdir()
    move._copy(a, b)
    assert (b / "x").read_text() == "1" and not (tmp_path / "b.moving").exists()
    (a / "x").write_text("2")
    move._copy(a, b)
    assert (b / "x").read_text() == "1"  # never over what is there


def test_the_mark_changes_with_each_page_file(tmp_path, monkeypatch):
    (tmp_path / "a.js").write_text("1")
    monkeypatch.setattr(pages, "FOLDER", tmp_path)
    first = pages.mark()
    assert first == pages.mark()
    (tmp_path / "a.js").write_text("2")
    assert pages.mark() != first
