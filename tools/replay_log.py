"""Replay a Copilot Modbus log: the real system next to the simulated plan. Reads files only.

The logger writes UTC. Checked against the inverter's own clock and the 15-minute electricity meter data.

python tools/replay_log.py --settings settings_changes.csv --telemetry telemetry.csv --baseline baseline.csv --out report.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "battery_planner"))
from core.battery import Command, step  # noqa: E402
from core.compare import Peaks, Totals, fair_cost  # noqa: E402
from core.history import History  # noqa: E402
from core.planner import SLOT, Slot, make_plan, slot_start  # noqa: E402
from core.settings import Settings  # noqa: E402
from core import network  # noqa: E402

HOME = ZoneInfo("Europe/Ljubljana")
NEEDED = {587, 588, 590, 625, 653, 672, 673, 674, 675}


def signed(v: int) -> int:
    return v - 65536 if v > 32767 else v


def local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).astimezone(HOME).replace(tzinfo=None)


def read_log(settings: str, telemetry: str, baseline: str):
    with open(baseline, newline="") as f:
        registers = {int(r["reg_dec"]): int(r["value"]) for r in csv.DictReader(f)}
    with open(settings, newline="") as f:
        changes = sorted((r["time"], int(r["reg_dec"]), int(r["new"])) for r in csv.DictReader(f))
    raw = defaultdict(dict)
    with open(telemetry, newline="") as f:
        for r in csv.DictReader(f):
            if int(r["reg_dec"]) in NEEDED:
                raw[r["time"]][int(r["reg_dec"])] = int(r["value"])
    rows, k = [], 0
    for stamp in sorted(raw):
        while k < len(changes) and changes[k][0] <= stamp:
            registers[changes[k][1]] = changes[k][2]
            k += 1
        x = raw[stamp]
        if not NEEDED <= x.keys():
            continue
        rows.append(
            {
                "time": local(stamp),
                "grid": signed(x[625]),
                "battery": signed(x[590]) * 10,
                "load": signed(x[653]),
                "pv": sum(x[j] for j in (672, 673, 674, 675)) * 10,
                "soc": x[588],
                "copilot": Command(registers[191] * 10, registers[166], registers[172] == 1, registers[128]),
            }
        )
    return rows


def replay(rows, s: Settings, mode: str):
    """mode: 'copilot' checks the model with Copilot's own settings, 'plan' uses only the past, 'perfect' knows the future."""
    history, future = History(), History()
    for r in rows:
        future.add(r["time"], r["load"], r["pv"])
    totals, soc, peaks = Totals(start_soc=rows[0]["soc"]), float(rows[0]["soc"]), Peaks()
    current, cmd, out, commands = None, None, [], []
    for r, nxt in zip(rows, rows[1:]):
        now, seconds = r["time"], min(300.0, (nxt["time"] - r["time"]).total_seconds())
        if mode == "copilot":
            cmd = r["copilot"]
        elif slot_start(now) != current:
            current = slot_start(now)
            slots, trend, past = [], history.trend(now), []
            for i in range(144):
                t = current + i * SLOT
                if mode == "perfect":
                    e = future.days.get(t.date().isoformat(), {}).get(t.hour * 4 + t.minute // 15)
                    load, pv = (e[0], e[1]) if e else (future.load(t, rows[-1]["time"], 1000), future.solar(t, rows[-1]["time"]))
                else:
                    load = history.load(t, now, s.default_load_w) * trend * (1 + s.load_safety_percent / 100)
                    pv = history.solar(t, now)
                slots.append(Slot(t, load, pv))
            if mode == "plan":
                likely, careful = history.surprise(now, [x.load_w for x in slots])
                for x, watts in zip(slots, likely):
                    x.load_w = watts
                past = [*history.past([x.start for x in slots]), [w - x.pv_w for w, x in zip(careful, slots)]]
            first = make_plan(
                soc, slots, s, {m: peaks.month(m) for m in peaks.months}, past, commands[-1]["action"] if commands else ""
            )[0]
            cmd = first.command()
            commands.append(first.as_dict())
        res = step(soc, r["load"], r["pv"], cmd, seconds, s)
        soc = res.soc
        totals.add(now, res.grid_w - res.unused_solar_w, seconds, soc, s)
        peaks.add(now, res.grid_w, seconds)
        out.append((now, res.grid_w, res.battery_w, soc))
        history.add(now, r["load"], r["pv"])
    return totals, out, commands, peaks


def measured(rows, s: Settings):
    t, peaks = Totals(start_soc=rows[0]["soc"]), Peaks()
    for r, nxt in zip(rows, rows[1:]):
        seconds = min(300.0, (nxt["time"] - r["time"]).total_seconds())
        t.add(r["time"], r["grid"], seconds, nxt["soc"], s)
        peaks.add(r["time"], r["grid"], seconds)
    return t, None, None, peaks


def main() -> None:
    p = argparse.ArgumentParser()
    for name in ("settings", "telemetry", "baseline"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--out")
    a = p.parse_args()
    s = Settings()
    rows = read_log(a.settings, a.telemetry, a.baseline)
    results = {"Copilot, measured": measured(rows, s)}
    for label, mode in (("Copilot, simulated (model check)", "copilot"), ("Our plan, simulated", "plan"), ("Our plan, simulated, future known", "perfect")):
        results[label] = replay(rows, s, mode)
    print(rows[0]["time"], "to", rows[-1]["time"], len(rows), "samples")
    print(f"{'':36}{'import':>8}{'cost':>8}{'fair':>8}{'18-21':>7}{'max W':>7}{'over':>6}{'end %':>7}")
    for label, (t, *_) in results.items():
        fair = fair_cost(t, s)
        print(f"{label:36}{t.import_kwh:8.1f}{t.cost_cents / 100:8.2f}{fair / 100:8.2f}{t.evening_kwh:7.2f}{t.max_grid_w:7.0f}{t.over_limit_minutes:6.0f}{t.soc:7.1f}")
    if a.out:
        Path(a.out).write_text(report(rows, results, s), encoding="utf-8")
        print("Report:", a.out)


def report(rows, results, s: Settings) -> str:
    """One HTML file with the same charts as the Home Assistant page."""
    (real, _, _, real_peaks), (sim, track, _, sim_peaks) = results["Copilot, measured"], results["Our plan, simulated"]
    month = f"{rows[0]['time']:%Y-%m}"
    data = {
        "title": "Copilot and our plan on your log",
        "subtitle": f"{rows[0]['time']:%d %B %H:%M} to {rows[-1]['time']:%d %B %Y %H:%M}. Our side is a simulation. Nothing was sent to the inverter.",
        "days": [{"day": rows[0]["time"].date().isoformat(), "real": real.as_dict(), "sim": sim.as_dict(),
                  "real_fair": fair_cost(real, s), "sim_fair": fair_cost(sim, s)}],
        "power": {"since": rows[0]["time"].isoformat(),
                  **network.power_table(month, {"real": real_peaks.month(month), "sim": sim_peaks.month(month)}, s)},
        "track": [[r["time"].isoformat(), r["soc"], round(x[3], 1), r["grid"], round(x[1])] for r, x in zip(rows, track)][::4],
    }
    js = (Path(__file__).resolve().parents[1] / "custom_components" / "battery_planner" / "panel.js").read_text(encoding="utf-8")
    js = js.replace("export function render", "function render")
    text = json.dumps(data).replace("<", "\\u003c")
    return ("<!DOCTYPE html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            "<title>Copilot and our plan</title><body style='margin:0'><div id='r' class='bp'></div>"
            f"<script type='module'>{js}\nrender(document.getElementById('r'), {text});</script></body></html>")


if __name__ == "__main__":
    main()
