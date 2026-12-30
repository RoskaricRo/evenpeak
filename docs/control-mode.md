# Control mode

> Tested only against a made-up inverter in Home Assistant's own test system. **Not yet tested on a real inverter.** Stay near the inverter the first time.

## What it writes

Four settings, at most once in a quarter hour, and only when a value is different:

| Setting in Solarman | Used for | Allowed values |
|---|---|---|
| Grid Peak shaving (number) | highest power from the grid | 1000 W to your limit in `limits` |
| Program 1 to 6 SOC | how far the battery may be used, or up to where the grid charges it | `lowest_level` to 100 % |
| Program 1 to 6 Charging | charging from the grid | Disabled or Grid |
| Battery Grid Charging Current | how fast the grid charges | 1 A to `highest_grid_charge_current` |

All six time programs get the same value, so their times do not matter. Writing goes through Solarman's own entities; Evenpeak has no Modbus connection. The fast work is done by the inverter: it holds the grid limit by itself, second by second. If Home Assistant stops, the inverter goes on with the last settings.

| Plan | Grid charging | Program SOC |
|---|---|---|
| charge | Grid | the level to reach |
| hold | Disabled | the present level or a little more |
| use | Disabled | the reserve |

When charging starts, the limit, the current and the level are written first and charging last. When it stops, charging is written first.

## Before it writes

If one of these is not right, it waits, says why, and goes on by itself when it is right again:

- all sensors and settings have values, the sensors are fresh, and the readings add up,
- Grid Peak shaving is switched **on** in the inverter,
- Time of Use is on for the whole week, because on other days the six programs do nothing,
- Battery Grid Charging, the switch, is on,
- Battery Max Charging Current is at least your `highest_grid_charge_current`. (Deye Copilot can leave 1 A there after a night.)

## When it stops

It pauses, sends a notification, and stays paused, also after a restart, until you press **Resume control**:

- when a setting is no longer what it wrote. Then another program or a person changed it. Two controllers on one inverter must never happen.
- when a write fails or the value does not change.
- when more than 600 values are written in one day. In a replay of a real January, normal use needed about 150, and 383 on the busiest day.

The settings that are in the inverter then stay. **Stop control, leave safe settings** writes your grid limit, turns grid charging off, sets the lowest level, and then pauses. Press it before you change the mode back to `observe` or start another controller.

`sensor.evenpeak_control` (`sensor.battery_planner_control` if you installed it before 0.10.0) is `observing`, `rehearsing`, `waiting`, `in control` or `paused`. Use it for your own warning.

## Switch it on step by step

1. Run `observe` for one or two weeks and compare on the Battery plan page.
2. Run `rehearse` for a few days. Read `writes-YYYY-MM.csv`: does each line make sense?
3. Fill in all eight lines of `inverter:` in the settings. They must be the settings themselves, not sensors.
4. Write down all present settings of your inverter.
5. Stop the other controller, for example Copilot, and check for a day that it changes nothing more.
6. Set `other_controller_is_off: true` and `mode: control`. Stay there and watch the first changes in the inverter's own display.

In `control` there is nothing left to compare with, so the simulated comparison stops. The columns that say Copilot then show what is set in the inverter.

If a read-only proxy stands before your inverter (see [testing](copilot-and-testing.md)), it refuses every write, and Evenpeak pauses. Such a proxy must first allow function 0x10 for registers 128, 166 to 177 and 191 only. That change is not part of this project.
