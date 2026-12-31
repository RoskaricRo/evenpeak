"""One file with the hours before a problem, so that nobody has to search in many logs and guess the minute.

It stays in Home Assistant, in /config/battery_planner/reports. It has no passwords, serial numbers, network addresses or
location, but it shows when somebody was at home. So it never belongs in a public place.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

FOLDER = "reports"
HOURS = 48  # of the logs
KEEP = {"by-hand": 20, "by-itself": 10}  # apart, so that a bad night never pushes out what a person saved
NAME = re.compile(r"evenpeak-\d{4}-\d\d-\d\d-\d{6}-(by-hand|by-itself)\.zip")
ADDRESS = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")
PLACE = re.compile(r"""\bweather\.\w+|(?<=area: )".*?"|(?<="area": )".*?\"""")  # a weather station has the name of a town
NUMBER = re.compile(r"(?<![\d.])\d{8,}(?![\d.])")  # serial numbers
LOGS = ("checks", "decisions", "writes", "setting-changes", "quick-plans", "plan-changes", "forecast")


def private(text: str) -> str:
    return PLACE.sub('"(place removed)"', NUMBER.sub("(number removed)", ADDRESS.sub("(address removed)", text)))


def _table(rows: list[dict]) -> str:
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return out.getvalue()


def _since(path: Path, first: str) -> str:
    """The head of a log, and its lines from `first` on. Each log begins with the time."""
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([*rows[:1], *(r for r in rows[1:] if r and r[0][:16] >= first[: len(r[0][:16])])])
    return out.getvalue()


def _summary(now: datetime, by: str, why: str, words: str, facts: dict, checks: list[dict]) -> str:
    lines = ["EVENPEAK REPORT", "", f"Made:     {now:%A, %d %B %Y, %H:%M}, {'by a person' if by == 'by-hand' else 'by itself'}", f"Reason:   {why}"]
    if words:
        lines.append(f"In words: {words}")
    lines += ["", *(f"{k}: {v}" for k, v in facts.items()), "", "DID IT OBEY? The last quarter hours, newest first", ""]
    lines += [f"{c['time'][:10]} {c['time'][11:16]}  {c['where']:<9} {c['what']}".rstrip() for c in reversed(checks[-24:])] or ["Nothing checked yet"]
    return "\n".join(lines + [
        "", "FILES", "", "minutes.csv       each minute: measured, and what was set in the inverter", "checks-*.csv      did it obey? each quarter hour",
        "forecast-and-real.csv  yesterday, today and tomorrow: solar and house use, expected and real", "decisions-*.csv   each quarter hour: measured, set and planned, with the reason", "plans.json        the plans of the last hours, as they were then",
        "now.json          everything Evenpeak knows now", "settings.yaml     your settings", "home-assistant-log.json  warnings of Evenpeak and Solarman",
        "", "This file shows when somebody was at home. Do not put it in a public place.", "",
    ])


def save(folder: Path, now: datetime, by: str, why: str, words: str, facts: dict, checks: list[dict], tables: dict[str, list[dict]], data: dict) -> str:
    """Writes the file and removes the oldest ones. Returns its name. `tables`: name -> lines. `data`: name -> anything that JSON can hold."""
    place = folder / FOLDER
    place.mkdir(parents=True, exist_ok=True)
    name = f"evenpeak-{now:%Y-%m-%d-%H%M%S}-{by}.zip"
    first, wrong = (now - timedelta(hours=HOURS)), []
    draft = place / (name + ".tmp")
    with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED) as z:
        for title, rows in tables.items():
            z.writestr(f"{title}.csv", _table(rows))
        for title, content in data.items():
            z.writestr(f"{title}.json", private(json.dumps(content, indent=1, ensure_ascii=False, default=str)))
        for log in LOGS:
            for month in sorted({f"{first:%Y-%m}", f"{now:%Y-%m}"}):
                for path in folder.glob(f"{log}-{month}*.csv"):
                    try:
                        z.writestr(path.name, _since(path, first.isoformat()[:16]))
                    except (OSError, ValueError, csv.Error) as err:  # one bad log must not cost the report
                        wrong.append(f"{path.name}: {err}")
        try:
            z.writestr("settings.yaml", private((folder / "settings.yaml").read_text(encoding="utf-8-sig")))
        except (OSError, ValueError) as err:
            wrong.append(f"settings.yaml: {err}")
        z.writestr("summary.txt", private(_summary(now, by, why, words, {**facts, **({"Not in this file": "; ".join(wrong)} if wrong else {})}, checks)))
    draft.replace(place / name)
    for old in names(folder, by)[KEEP[by]:]:
        (place / old).unlink(missing_ok=True)
    return name


def names(folder: Path, by: str = "") -> list[str]:
    """The saved files, newest first."""
    found = [p.name for p in (folder / FOLDER).glob("*.zip") if NAME.fullmatch(p.name)]
    return sorted((n for n in found if n.endswith(f"{by}.zip")), reverse=True)
