"""The settings file. One table describes every setting: the file, its comments, the checks and the page all use it."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from difflib import get_close_matches

import yaml

from . import prices, suppliers
from .online import EVENTS, parse_panels
from .prices import EXAMPLE
from .settings import Settings

MODES = ("observe", "rehearse", "control")
D = Settings()


@dataclass(frozen=True)
class Field:
    section: str
    name: str  # in the file
    key: str  # inside the program
    kind: str  # amount, whole, yes, text, mode, panels, or the domains of an entity
    default: object
    note: str
    low: float = 0
    high: float = 100000


def _setting(section: str, name: str, key: str, note: str, low: float, high: float, kind: str = "amount") -> Field:
    return Field(section, name, key, kind, getattr(D, key), note, low, high)


SECTIONS = {
    "mode": "What Evenpeak may do.",
    "sensors": "What is read from the inverter. All five are needed. Positive battery power means discharging, positive grid power means buying.",
    "inverter": "Settings of the inverter. They are shown on the page. Only mode: control changes the first four.",
    "limits": "Power from the grid, in watts.",
    "battery": "",
    "prices": "Price lists of your energy supplier, in EUR per kWh without VAT. import: what you pay. export: what you get.\n"
    "# from and to: month-day for every year, or year-month-day. A list with years goes before a list for every year.\n"
    "# Network prices are built in and are added by the program. The page Prices in Home Assistant changes the same lists.",
    "compare": "Other suppliers, to see what the same days would have cost there. Fees in EUR per month without VAT.\n"
    "# A fee or an export price that you do not know yet: null. It counts as 0, and the page says so.\n"
    "# Easier: the page Prices in Home Assistant.",
    "selling": "For March to October. In winter nothing is sold from the battery. Only planned and compared for now: with mode: control it is not used.",
    "solar": "One line for each roof side. Direction is a compass direction: 90 east, 180 south, 270 west.",
    "weather": "Needs internet. Without it the plan still works.",
    "washing": "For the page with the traffic light.",
    "connection": "Only for the proxy Evengate. Leave it empty when you do not have it.",
    "notifications": "Notifications about problems always come. This is only for the others.",
}
FIELDS = (
    Field("mode", "mode", "mode", "mode", "observe", "observe: only read, plan and compare. rehearse: also log what would be written. control: write to the inverter"),
    Field("mode", "other_controller_is_off", "other_off", "yes", False, "control works only with true here. Set it after you stopped Deye Copilot, or any other program that changes the inverter"),
    Field("sensors", "battery_level", "soc", "sensor", "", "%"),
    Field("sensors", "battery_power", "battery_power", "sensor", "", "W"),
    Field("sensors", "grid_power", "grid_power", "sensor", "", "W"),
    Field("sensors", "house_power", "load_power", "sensor", "", "W"),
    Field("sensors", "solar_power", "pv_power", "sensor", "", "W"),
    Field("inverter", "grid_limit", "copilot_limit", "number,sensor", "", "Grid Peak shaving, the number in W"),
    Field("inverter", "program_1_level", "copilot_soc", "number,sensor", "", "Program 1 SOC. Programs 2 to 6 are found from this name"),
    Field("inverter", "program_1_charging", "copilot_charge", "select,sensor", "", "Program 1 Charging. Programs 2 to 6 are found from this name"),
    Field("inverter", "grid_charge_current", "copilot_current", "number,sensor", "", "Battery Grid Charging Current, in A"),
    Field("inverter", "peak_shaving_switch", "peak_switch", "switch", "", "Grid Peak shaving, the switch. control works only while it is on"),
    Field("inverter", "time_of_use", "time_of_use", "select", "", "Time of Use. control works only while it is on for the whole week"),
    Field("inverter", "grid_charging_switch", "grid_switch", "switch", "", "Battery Grid Charging, the switch. control works only while it is on"),
    Field("inverter", "max_charge_current", "max_charge", "number", "", "Battery Max Charging Current. Only read, to see that charging is possible"),
    _setting("limits", "monday_to_friday", "limit_weekday_w", "the plan never asks for more than this", 1000, 50000),
    _setting("limits", "saturday_and_sunday", "limit_weekend_w", "", 1000, 50000),
    _setting("limits", "highest_export", "max_export_w", "", 0, 50000),
    _setting("limits", "connection_kw", "connection_kw", "power of your house connection; it sets the lowest billed power", 1, 200),
    _setting("limits", "power_is_billed", "power_charge", "true when the highest 15 minutes of each block are billed", 0, 1, "yes"),
    _setting("battery", "capacity_kwh", "capacity_kwh", "", 0.5, 500),
    _setting("battery", "voltage", "battery_voltage", "used to turn amperes into watts", 20, 1000),
    _setting("battery", "highest_current", "max_battery_current", "A, solar and grid together", 1, 500),
    _setting("battery", "highest_grid_charge_current", "max_grid_charge_current", "A, the plan and control never use more", 1, 300, "whole"),
    _setting("battery", "lowest_level", "min_soc", "%", 5, 100),
    _setting("battery", "winter_reserve", "winter_reserve_soc", "%, November to February: below this only to stay under the grid limit", 5, 100),
    _setting("battery", "charge_efficiency", "charge_efficiency", "measured from a log of the tested system", 0.5, 1),
    _setting("battery", "discharge_efficiency", "discharge_efficiency", "", 0.5, 1),
    _setting("battery", "wear_cents_per_kwh", "wear_cents_per_kwh", "avoids using the battery for almost no gain", 0, 50),
    _setting("battery", "extra_house_use", "load_safety_percent", "%, plan for a little more than expected", 0, 100),
    Field("prices", "", "prices", "prices", EXAMPLE, ""),
    Field("compare", "own_monthly_fee", "own_fee", "amount", 0.0, "what your present supplier takes each month", 0, 200),
    Field("compare", "suppliers", "suppliers", "suppliers", [], ""),
    _setting("selling", "evening", "sell_evening", "sell from the battery, at the best price, what the night does not need", 0, 1, "yes"),
    _setting("selling", "sun_first", "sell_sun_first", "sell the morning sun while its price is good, and fill the battery from the sun later", 0, 1, "yes"),
    _setting("selling", "keep_for_night", "keep_for_night_percent", "% of the battery, kept on top of what the night is expected to need", 0, 80),
    _setting("selling", "trust_in_sun", "sun_trust_percent", "%, so much of the expected sun must be enough to fill the battery later", 10, 100),
    Field("solar", "panels", "panels", "panels", "", "with panels, your approximate location (about 1 km) is sent to open-meteo.com"),
    Field("weather", "entity", "weather_entity", "weather", "auto", 'for the picture on Energy view. auto: find one, "": no weather'),
    Field("weather", "warnings", "use_alerts", "yes", True, "fill the battery before severe weather (MeteoAlarm, Slovenia)"),
    Field("weather", "warning_area", "alert_area", "text", "", 'for example "Central"; empty for the whole country'),
    Field("weather", "warning_types", "alert_events", "text", EVENTS, ""),
    Field("washing", "washing_machine", "washer_power", "sensor", "", "power sensor of its plug; only read"),
    Field("washing", "dryer", "dryer_power", "sensor", "", "power sensor of its plug; only read"),
    _setting("washing", "hours", "laundry_hours", "until a run was measured: length of one run", 0.25, 12),
    _setting("washing", "highest_power", "laundry_power_w", "W, while it heats", 100, 10000),
    _setting("washing", "energy_kwh", "laundry_kwh", "", 0.1, 20),
    Field("connection", "proxy_status", "proxy_status", "text", "", "address and PROXY_STATUS_PORT of the proxy, for example 192.0.2.20:1504. It gives the exact numbers of Modbus errors"),
    Field("notifications", "after_update", "tell_update", "yes", False, "after an update of Evenpeak, a notification that the browser page must be loaded again"),
)
KNOWN = {(f.section, f.name): f for f in FIELDS}
CONTROLS = ("copilot_limit", "copilot_soc", "copilot_charge", "copilot_current", "peak_switch", "time_of_use", "grid_switch", "max_charge")


def defaults() -> dict:
    return {f.key: f.default for f in FIELDS}


def _panels(value) -> str:
    """A list of roof sides, as the text the program uses."""
    if value in (None, "", []):
        return ""
    if not isinstance(value, list):
        raise ValueError("must be a list, one line for each roof side")
    out = []
    for side in value:
        if not isinstance(side, dict) or set(side) != {"kwp", "tilt", "direction"}:
            raise ValueError("each roof side needs kwp, tilt and direction")
        out.append(",".join(f"{_number(side[k]):g}" for k in ("kwp", "tilt", "direction")))
    text = "; ".join(out)
    try:
        parse_panels(text)
    except ValueError:
        raise ValueError("kwp must be 0 to 100, tilt 0 to 90, direction 0 to 360") from None
    return text


def _number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("must be a number")
    return value


def check(field: Field, value):
    """The value as the program uses it, or ValueError with a reason a person can read."""
    kind = field.kind
    if kind in ("amount", "whole"):
        value = _number(value)
        if not field.low <= value <= field.high:
            raise ValueError(f"must be between {field.low:g} and {field.high:g}")
        if kind == "whole" and value != int(value):
            raise ValueError("must be a whole number")
        return int(value) if kind == "whole" else float(value)
    if kind == "yes":
        if not isinstance(value, bool):
            raise ValueError("must be true or false")
        return value
    if kind == "mode":
        if value not in MODES:
            raise ValueError("must be observe, rehearse or control")
        return value
    if kind == "panels":
        return _panels(value)
    if kind == "prices":
        if isinstance(value, dict):  # the file of 0.9.0
            if wrong := set(value) - set(prices.OLD_NAMES):
                raise ValueError(f"{sorted(map(str, wrong))[0]} is not known")
            value = prices.from_old({prices.OLD_NAMES[k]: v for k, v in value.items()})
        return prices.normal(value)
    if kind == "suppliers":
        return suppliers.check(value)
    value = "" if value is None else value
    if not isinstance(value, str):
        raise ValueError("must be a text")
    value = value.strip()
    if kind != "text" and value and value != field.default:
        if value.split(".")[0] not in kind.split(",") or value.count(".") != 1:
            raise ValueError(f"must be an entity id that starts with {' or '.join(d + '.' for d in kind.split(','))}")
    return value


def together(flat: dict) -> list[str]:
    """What is wrong with settings that must fit each other."""
    out = [f"sensors, {f.name}: is needed" for f in FIELDS if f.section == "sensors" and not flat[f.key]]
    if flat["winter_reserve_soc"] < flat["min_soc"]:
        out.append("battery, winter_reserve: must not be lower than lowest_level")
    if flat["mode"] == "control":
        if not flat["other_off"]:
            out.append("mode: control needs other_controller_is_off: true")
        out += [f"inverter, {f.name}: is needed for mode: control" for f in FIELDS if f.key in CONTROLS and not flat[f.key]]
        out += [
            f"inverter, {f.name}: must be a {f.kind.split(',')[0]}, not a sensor, for mode: control"
            for f in FIELDS if f.key in CONTROLS and flat[f.key].startswith("sensor.")
        ]
    return out


def parse(text: str) -> tuple[dict, list[str]]:
    """All settings, and everything that is wrong. With anything wrong, the file must not be used."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as err:
        mark = getattr(err, "problem_mark", None)
        return defaults(), [f"The file can't be read{f', look near line {mark.line + 1}' if mark else ''}"]
    if not isinstance(data, dict):
        return defaults(), ["The file is empty, or it has no sections"]
    flat, wrong = defaults(), []
    # The two lines about the mode stand at the top, without a section
    top = {f.name for f in FIELDS if f.section == "mode"}
    found = {("mode", k): v for k, v in data.items() if k in top}
    for section, values in data.items():
        if section in top:
            continue
        if section == "prices":
            found["prices", ""] = values
        elif section not in SECTIONS or section == "mode":
            near = get_close_matches(str(section), [*SECTIONS, *top], 1)
            wrong.append(f"{section}: is not known" + (f". Did you mean {near[0]}?" if near else ""))
        elif values is not None and not isinstance(values, dict):
            wrong.append(f"{section}: needs settings below it")
        else:
            found.update({(section, k): v for k, v in (values or {}).items()})
    for (section, name), value in found.items():
        field = KNOWN.get((section, name))
        if field is None:
            near = get_close_matches(str(name), [f.name for f in FIELDS if f.section == section], 1)
            wrong.append(f"{section}, {name}: is not known" + (f". Did you mean {near[0]}?" if near else ""))
            continue
        try:
            flat[field.key] = check(field, value)
        except ValueError as err:
            wrong.append(f"{name or section if section in ('mode', 'prices') else f'{section}, {name}'}: {err}")
    return flat, wrong or together(flat)


def _show(field: Field, value) -> str:
    if field.kind == "yes":
        return "true" if value else "false"
    if field.kind in ("amount", "whole"):
        return f"{value:.10g}"
    return value if field.kind == "mode" else json.dumps(value or "", ensure_ascii=False)


def _known(value: float | None) -> str:
    return "null" if value is None else f"{value:.10g}"


def _show_prices(lists: list[dict]) -> list[str]:
    out = []
    for p in lists:
        out += [
            f"  - name: {json.dumps(p['name'], ensure_ascii=False)}", f'    from: "{p["from"]}"', f'    to: "{p["to"]}"',
            f"    vat_percent: {p['vat_percent']:.10g}", "    times:",
        ]
        out += [f'      - {{from: "{t["from"]}", to: "{t["to"]}", import: {t["import"]:.10g}, export: {_known(t["export"])}}}' for t in p["times"]]
    return out


def is_old(text: str) -> bool:
    """The file still has the prices of 0.9.0."""
    data = yaml.safe_load(text)
    return isinstance(data, dict) and isinstance(data.get("prices"), dict)


def dump(flat: dict) -> str:
    """The whole file, with a comment for each setting."""
    out = [
        "# Settings of Evenpeak.",
        "# Change them here, or in Home Assistant: Settings > Devices & services > Evenpeak > Configure.",
        "# Both change this same file. A change here is used within a minute. When something is wrong, the last good",
        "# settings stay in use, and the Battery plan page says what is wrong.",
        "# Saving in Home Assistant writes the file again, so your own comments are lost then.",
    ]
    for section, note in SECTIONS.items():
        out += ["", *([f"# {note}"] if note else [])]
        indent = "" if section == "mode" else "  "
        if indent:
            out.append(f"{section}:")
        for f in (f for f in FIELDS if f.section == section):
            value, comment = flat.get(f.key, f.default), f"  # {f.note}" if f.note else ""
            if f.kind == "prices":
                out += _show_prices(value)
                continue
            if f.kind == "suppliers":
                out.append(f"{indent}{f.name}:{'' if value else ' []'}")
                for one in value or []:
                    out += [f"{indent}  - name: {json.dumps(one['name'], ensure_ascii=False)}", f"{indent}    monthly_fee: {_known(one['monthly_fee'])}"]
                    if market := one.get("market"):
                        out.append(f"{indent}    market: {{sensor: {market['sensor']}, step_minutes: {market['step_minutes']}, import_extra: {market['import_extra']:.10g}, export_extra: {_known(market['export_extra'])}, vat_percent: {market['vat_percent']:.10g}}}")
                        continue
                    out.append(f"{indent}    prices:")
                    out += [f"{indent}    {line}" for line in _show_prices(one["prices"])]
                continue
            if f.kind != "panels":
                out.append(f"{indent}{f.name}: {_show(f, value)}{comment}")
                continue
            sides = parse_panels(value or "")
            out.append(f"{indent}{f.name}:{comment}")
            out += [f"{indent}  - {{kwp: {k:g}, tilt: {t:g}, direction: {d:g}}}" for k, t, d in sides]
            if not sides:
                out.append(f"{indent}  # - {{kwp: 5, tilt: 30, direction: 180}}")
    return "\n".join(out) + "\n"


def clean(old: dict) -> dict:
    """Settings from before the file existed. A value that no longer fits is replaced by the default."""
    out = defaults()
    if "prices" not in old:
        old = {**old, "prices": prices.from_old(old)}
    for f in FIELDS:
        if old.get(f.key) is None:
            continue
        try:
            value = old[f.key]
            if f.kind == "panels":
                parse_panels(value)
                out[f.key] = value
            else:
                out[f.key] = check(f, value)
        except (ValueError, TypeError):
            pass
    out["winter_reserve_soc"] = max(out["winter_reserve_soc"], out["min_soc"])
    return out
