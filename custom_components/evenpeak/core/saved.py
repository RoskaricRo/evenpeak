"""All settings of the inverter in a file, so that everything can be put back.

A file is never changed after it was written. Evenpeak itself changes only four settings, so only those can be put back with
the button. The others are compared, for changing by hand.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import yaml

from .changes import MEASURED, _plain

FOLDER = "inverter-settings"
WHY = {"first-run": "the first run", "before-control": "just before Evenpeak took control", "by-hand": "saved by hand"}
NAME = re.compile(r"\d{4}-\d\d-\d\d-\d{6}-(first-run|before-control|by-hand)\.yaml")
KEEP = 20  # of those saved by hand, and of those before control. The first one stays for ever
HEAD = """# Settings of the inverter, as Home Assistant showed them at this moment.
# "Put everything back" on Energy view uses this file. Do not change it.
"""


def save(folder: Path, now: datetime, why: str, settings: dict[str, tuple[str, str, str]], missing: list[str]) -> str:
    """`settings`: entity id -> (name, value, unit). Returns the name of the file."""
    place = folder / FOLDER
    place.mkdir(parents=True, exist_ok=True)
    name = f"{now:%Y-%m-%d-%H%M%S}-{why}.yaml"
    content = {
        "saved": now.isoformat(timespec="seconds"), "why": WHY[why], "not_available_then": sorted(missing),
        "settings": [{"name": n, "value": v, "unit": u, "entity": e} for e, (n, v, u) in sorted(settings.items(), key=lambda x: x[1][0])],
    }
    draft = place / (name + ".tmp")
    draft.write_text(HEAD + yaml.safe_dump(content, sort_keys=False, allow_unicode=True, width=200), encoding="utf-8")
    draft.replace(place / name)
    if why != "first-run":
        for old in [n for n in names(folder) if n.endswith(f"{why}.yaml")][KEEP:]:
            (place / old).unlink(missing_ok=True)
    return name


def names(folder: Path) -> list[str]:
    """The saved files, newest first."""
    return sorted((p.name for p in (folder / FOLDER).glob("*.yaml") if NAME.fullmatch(p.name)), reverse=True)


def load(folder: Path, name: str) -> dict[str, tuple[str, str, str]]:
    """Raises ValueError when there is no such file, or when it can't be read."""
    if not NAME.fullmatch(name):
        raise ValueError("There is no such file")
    try:
        data = yaml.safe_load((folder / FOLDER / name).read_text(encoding="utf-8-sig"))
        return {str(x["entity"]): (str(x["name"]), str(x["value"]), str(x["unit"])) for x in data["settings"]}
    except OSError:
        raise ValueError("There is no such file") from None
    except (yaml.YAMLError, KeyError, TypeError, UnicodeDecodeError):
        raise ValueError(f"{name} can't be read") from None


def differences(saved: dict[str, tuple[str, str, str]], now: dict[str, tuple[str, str, str]], ours: set[str]) -> list[dict]:
    """What is not as in the file. `ours`: what the button can put back."""
    out = []
    for entity, (name, value, unit) in saved.items():
        if MEASURED.search(name):
            continue
        present = now[entity][1] if entity in now else None
        if present is None or _plain(present) != _plain(value):
            out.append({"entity": entity, "name": name, "saved": value, "now": present, "unit": unit, "button": entity in ours})
    return sorted(out, key=lambda x: (not x["button"], x["name"]))
