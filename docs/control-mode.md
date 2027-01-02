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

All six time programs get the same value, so their times do not matter. Writing goes through Solarman's own entities; Evenpeak has no Modbus connection. The fast work is done by the inverter: it holds the grid limit by itself, second by second. If Home Assistant stops, the inverter goes on with the last settings, unless you use the [watchdog](#watchdog).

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

Other important settings, for example Work Mode, Time of Use, the times of the programs or Battery Max Charging Current, are never written by Evenpeak. When one of them changes, you get a notification, and Energy view counts it. Less important changes are only listed on the page Battery plan.

`sensor.evenpeak_control` is `observing`, `rehearsing`, `waiting`, `in control` or `paused`. Use it for your own warning.

## Watchdog

When Home Assistant stops while the battery is charging from the grid, nobody would stop the charging. The watchdog does. It is in the proxy [Evengate](https://github.com/RoskaricRo/evengate) 1.2.0 or newer, because it must work when Evenpeak does not. Run the proxy on another machine than Home Assistant.

- Evenpeak tells the proxy each minute that it is alive, but only while it really controls: not in `observe` or `rehearse`, not when it is paused, and not when there was no new plan for 20 minutes.
- When the proxy hears nothing for 15 minutes, it writes: grid charging off, the lower of your two grid limits, and the reserve level.
- Afterwards the proxy lets no write pass. When Evenpeak is back, it sends a notification, saves a report, and waits for **Resume control**.
- A restart of Home Assistant does not start it, if it takes less than 15 minutes.

Set it up with the address in Configure > Connection, for example `192.0.2.20:1504`. The last line of "Connection to the inverter" on Energy view must then say "The watchdog is on". It can't send you a message while Home Assistant is off.

## Saved inverter settings

Evenpeak saves all settings that Solarman shows, with their values, in `/config/evenpeak/inverter-settings`:

- at the first run, in every working mode (`...-first-run.yaml`, kept for ever),
- just before the first write of `mode: control` (`...-before-control.yaml`). If this file can't be saved, nothing is written,
- when you press "Save the settings now" (`...-by-hand.yaml`).

A file is never overwritten. The newest 20 are kept, and the first one.

"Saved inverter settings" at the bottom of Energy view compares a file with the inverter. **Put everything back** writes back Grid Peak shaving, the six Program SOC, the six Program Charging and Battery Grid Charging Current, each program with its own value, and stops control. It works only with `mode: control`, because in the other modes Evenpeak never writes. What Evenpeak must not write is listed, and you change it by hand in Solarman or on the inverter. Only administrators see this part.

The first file has the settings of the day when you installed this version. If another controller was active then, they are that controller's settings.

## Switch it on step by step

1. Run `observe` for one or two weeks and compare on the Battery plan page.
2. Run `rehearse` for a few days. Read `writes-YYYY-MM.csv`: does each line make sense?
3. Fill in all eight lines of `inverter:` in the settings. They must be the settings themselves, not sensors.
4. Open "Saved inverter settings" on Energy view, and see that there is a file. Set up the [watchdog](#watchdog).
5. Stop the other controller, for example Copilot, and check for a day that it changes nothing more.
6. Set Program 1 to 6 Charging to Disabled in Solarman, because the first two steps below do not change it.
7. Set `other_controller_is_off: true` and `mode: control`. Stay there and watch the first changes in the inverter's own display.

Control then begins with little, and only a person allows more, with the button **Next step** on the Evenpeak device:

| Step | Evenpeak writes | Not yet |
|---|---|---|
| 1 | the grid limit | the battery level and charging from the grid. The battery runs the house down to the level that is set in the inverter |
| 2 | also the battery level | charging from the grid, so there is also no filling before severe weather |
| 3 | all four settings | |

Press it when "Did it obey?" on Energy view showed no problems for some hours. The step is remembered, also after a restart. **Stop control, leave safe settings** and **Put everything back** always write all four settings.

In `control` there is nothing left to compare with, so the simulated comparison stops. The columns that say Copilot then show what is set in the inverter.

If a read-only proxy stands before your inverter (see [testing](copilot-and-testing.md)), it refuses every write, and Evenpeak pauses. [Evengate](https://github.com/RoskaricRo/evengate) can let through only the registers that Evenpeak needs.
