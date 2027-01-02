"""Reads the answers of two public services. Both are optional; planning works without them."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ALERT_URL = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-slovenia"
SOLAR_URL = "https://api.open-meteo.com/v1/forecast"
CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"
SEVERITIES = ("severe", "extreme")  # the same two as in Copilot's Weather Shield
CERTAINTIES = ("possible", "likely", "expected", "observed", "")  # empty: the warning does not say
EVENTS = "Wind, Thunderstorm, Snow, Ice"
REGIONS = ("northeast", "northwest", "southeast", "southwest", "central", "middle", "sea")  # ARSO's warning regions


def _words(text: str) -> list[str]:
    return [w.strip().lower() for w in text.split(",") if w.strip()]


def _plain(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def _elsewhere(area: str, chosen: list[str]) -> bool:
    """True only when the warning clearly names other regions. When it is unclear, the warning counts."""
    named = {r for r in REGIONS if r in _plain(area)}
    mine = {r for r in REGIONS if any(r in _plain(c) for c in chosen)}
    return bool(named and mine and not named & mine)


def parse_alerts(xml: str, area: str = "", events: str = EVENTS) -> list[dict]:
    """Severe and extreme warnings as {start, end, event, area}, times in ISO format.

    `area` and `events` are lists with commas. An empty area means every area, and "all" means every event type.
    """
    areas, kinds, out = _words(area), _words(events), []
    wanted = None if "all" in kinds or not kinds else re.compile(r"\b(" + "|".join(map(re.escape, kinds)) + ")", re.I)
    for entry in ET.fromstring(xml).iter("{http://www.w3.org/2005/Atom}entry"):
        def text(name: str) -> str:
            node = entry.find(CAP + name)
            return (node.text or "").strip() if node is not None else ""

        if text("severity").lower() not in SEVERITIES or text("message_type").lower() == "cancel":
            continue
        if text("certainty").lower() not in CERTAINTIES or (wanted and not wanted.search(text("event"))):
            continue
        if _elsewhere(text("areaDesc"), areas):
            continue
        start, end = text("onset") or text("effective"), text("expires")
        if start and end:
            out.append({"start": start, "end": end, "event": text("event"), "area": text("areaDesc"), "severity": text("severity").lower()})
    return out


def changes(old: list[dict], new: list[dict], now: datetime) -> list[dict]:
    """What is different from the last answer, for the log: new, changed, removed early, or over."""
    def same(a: dict, b: dict) -> bool:
        return all(a.get(k) == b.get(k) for k in ("start", "end", "event", "area"))

    def times(a: dict) -> tuple[datetime, datetime]:
        return datetime.fromisoformat(a["start"]), datetime.fromisoformat(a["end"])

    def row(what: str, a: dict, before: dict | None = None) -> dict:
        def local(x: dict | None, k: str) -> str:
            return datetime.fromisoformat(x[k]).astimezone(now.tzinfo).isoformat(timespec="minutes") if x else ""

        return {"time": now.isoformat(timespec="seconds"), "what": what, "event": a["event"], "severity": a.get("severity", ""),
                "start": local(a, "start"), "end": local(a, "end"), "old_start": local(before, "start"), "old_end": local(before, "end"),
                "old_severity": (before or {}).get("severity", ""), "area": a["area"]}

    def unique(alerts: list[dict]) -> list[dict]:
        return [a for i, a in enumerate(alerts) if not any(same(a, b) for b in alerts[:i])]

    old, new = unique(old), unique(new)
    gone, came = [a for a in old if not any(same(a, b) for b in new)], [b for b in new if not any(same(a, b) for a in old)]
    out = []
    for a in old:  # the same times, but another severity
        b = next((b for b in new if same(a, b)), None)
        if b and a.get("severity") and a["severity"] != b.get("severity"):
            out.append(row("changed", b, a))
    for a in gone:
        b = next((b for b in came if (a["event"], a["area"]) == (b["event"], b["area"]) and times(a)[0] < times(b)[1] and times(b)[0] < times(a)[1]), None)
        if b:  # the same warning with other times
            came.remove(b)
            out.append(row("changed", b, a))
        else:
            out.append(row("over" if times(a)[1] <= now else "removed early", a))
    return out + [row("new", b) for b in came]


def shown(alerts: list[dict], now: datetime) -> list[dict]:
    """The warnings that are not over yet, with their time in words. `now` gives the time zone; the feed has UTC."""
    out = []
    for a in alerts:
        start, end = (datetime.fromisoformat(a[k]).astimezone(now.tzinfo) for k in ("start", "end"))
        if end > now:
            out.append({**a, "when": f"until {end:%A %H:%M}" if start <= now else f"from {start:%A %H:%M} to {end:%A %H:%M}"})
    return out


def alert_at(alerts: list[dict], when: datetime) -> bool:
    return any(datetime.fromisoformat(a["start"]) <= when < datetime.fromisoformat(a["end"]) for a in alerts)


def parse_panels(text: str) -> list[tuple[float, float, float]]:
    """'5.4,30,180; 3.2,30,90' -> kWp, tilt, compass direction (180 = south) for each roof side."""
    out = []
    for part in text.split(";"):
        if part.strip():
            kwp, tilt, direction = (float(x) for x in part.split(","))
            if not (0 < kwp <= 100 and 0 <= tilt <= 90 and 0 <= direction <= 360):
                raise ValueError(part)
            out.append((kwp, tilt, direction))
    return out


def solar_params(latitude: float, longitude: float, tilt: float, direction: float, past_days: int = 0) -> dict:
    # Two decimals is about 1 km: enough for weather, without giving away the exact address.
    return {
        "latitude": round(latitude, 2), "longitude": round(longitude, 2), "hourly": "global_tilted_irradiance",
        "tilt": tilt, "azimuth": direction - 180, "timezone": "UTC",
        "forecast_days": 1 if past_days else 4, "past_days": past_days,
    }


def parse_solar(data: dict, kwp: float, performance: float = 0.85) -> dict[str, float]:
    """Watts for each UTC hour, keyed by the hour's start. The service gives the mean of the hour before each time."""
    hourly = data["hourly"]
    out = {}
    for stamp, value in zip(hourly["time"], hourly["global_tilted_irradiance"]):
        if value is None:
            continue
        start = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc) - timedelta(hours=1)
        out[start.isoformat()] = value * kwp * performance
    return out
