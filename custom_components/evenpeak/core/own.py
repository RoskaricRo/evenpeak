"""What a person adds to the plan by hand: extra power in the house, or a battery charge at a chosen time.

Nothing here can know that somebody will cook for four hours. The person can.
"""
from __future__ import annotations

from datetime import datetime, timedelta

QUARTER = timedelta(minutes=15)
AHEAD = timedelta(hours=36)  # as far as the plan goes
MOST = 20  # changes at the same time


def make(new: dict, now: datetime, kept: list[dict]) -> dict:
    """A checked change. `now` is in UTC. Raises ValueError with a sentence for the person."""
    if len(kept) >= MOST:
        raise ValueError("There are too many changes. Remove one first.")
    present = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    try:
        kind, hours = new["kind"], float(new["hours"])
        start = datetime.fromisoformat(new["start"]) if new.get("start") else present
        if start.tzinfo is None:
            raise ValueError
        start = start.astimezone(now.tzinfo)
        amount = float(new["watts" if kind == "load" else "target"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("Fill in all fields with numbers and times.") from None
    if kind not in ("load", "charge"):
        raise ValueError("Choose extra power or battery charge.")
    start = max(present, start.replace(minute=start.minute // 15 * 15, second=0, microsecond=0))
    if start > present + AHEAD:
        raise ValueError("The start must be in the next 36 hours.")
    if not 0.25 <= hours <= 24:
        raise ValueError("The length must be between 15 minutes and 24 hours.")
    if kind == "load" and not 50 <= amount <= 20000:
        raise ValueError("The extra power must be between 50 and 20000 W.")
    if kind == "charge" and not 20 <= amount <= 100:
        raise ValueError("The battery level must be between 20 and 100 %.")
    return {
        "id": max((c["id"] for c in kept), default=0) + 1, "kind": kind, "amount": round(amount),
        "start": start.isoformat(), "end": (start + round(hours * 4) * QUARTER).isoformat(),
    }


def _now(changes: list[dict], kind: str, when: datetime) -> list[int]:
    return [
        c["amount"] for c in changes
        if c["kind"] == kind and datetime.fromisoformat(c["start"]) <= when < datetime.fromisoformat(c["end"])
    ]


def extra_watts(changes: list[dict], when: datetime) -> float:
    return float(sum(_now(changes, "load", when)))


def charge_to(changes: list[dict], when: datetime) -> float | None:
    return max((float(t) for t in _now(changes, "charge", when)), default=None)


def running(changes: list[dict], now: datetime) -> list[dict]:
    """Without the ones that are over."""
    return [c for c in changes if datetime.fromisoformat(c["end"]) > now]
