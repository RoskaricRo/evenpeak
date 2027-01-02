<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/dark_logo.svg"><img src="docs/images/logo.svg" alt="Evenpeak" height="96"></picture>

**Cuts the top off the power peak, and keeps the grid line flat.**

Evenpeak is a home battery planner for Home Assistant that works without internet. It reads your inverter through [Solarman](https://github.com/davidrapan/ha-solarman), plans the next 36 hours, shows the plan and the reason for each step, and compares it with the controller you use now. If you want, it can also control the inverter.

![Energy view with example data](docs/images/energy-view.png)

*All pictures here show made-up example data.*

> **State of the project:** observing, planning and comparing run on one real system. The code that writes to the inverter is tested only against a made-up inverter, never against a real one. It is off until you switch it on. Use it at your own risk.

## Why

The inverter used here is normally controlled by Deye Copilot, which needs the cloud. Other planners did not fit a house where a heat pump starts when it wants and the electricity bill depends on the highest 15 minutes of the month. Evenpeak

- runs at home; internet only adds weather warnings and a solar forecast,
- plans with **grid peak shaving**: the inverter itself holds the grid under a limit, second by second, and the plan chooses the limit,
- counts the price of energy, the network charge and the power charge together,
- keeps a reserve in winter, and fills the battery before severe weather,
- uses the battery for the house first. In summer it can also plan to sell what the night does not need; this is off at first, and only planned, not written.

## Working modes

One line in the settings file, or one choice on the settings page:

| Mode | Reads | Plans and compares | Logs what it would write | Writes to the inverter |
|---|---|---|---|---|
| `observe` (default) | yes | yes | no | **no** |
| `rehearse` | yes | yes | yes | **no** |
| `control` | yes | plans | logs what it wrote | **yes** |

`control` needs a second line, `other_controller_is_off: true`, because only one program may control an inverter. Read [Control mode](docs/control-mode.md) first.

## Which inverters

| | Inverters | State |
|---|---|---|
| Tested | Deye SUN-15K-SG01HP3-EU-AM2 (three phase, high voltage battery), read through Solarman | reading, planning and comparing on a real system |
| Same Solarman profile (`deye_p3`) | Deye three phase hybrids SG04LP3 and SG01HP3 | should work, not tested |
| Solarman profile `deye_hybrid` | Deye single phase hybrids | has the settings that are needed, in other registers. Not tested |
| Other Solarman profiles | for example `afore_hybrid`, `invt_xd-tl`, `kstar_hybrid` | have the five sensors, so `observe` may work. `control` is not possible |

More in [Supported inverters](docs/inverters.md).

## Install

You need Home Assistant and a working Solarman integration.

1. **HACS:** add this repository as a custom repository of the type Integration, and download it. **By hand:** copy `custom_components/evenpeak` into the `custom_components` folder of your Home Assistant configuration.
2. Restart Home Assistant.
3. Settings > Devices & services > Add integration > **Evenpeak**. Solarman's sensors are found by themselves; check them.
4. Open **Configure** and fill in your limits, battery, prices and panels.
5. Open **Evenpeak** in the left menu.

### From version 0.15 or older

The technical name was `battery_planner` until 0.15. To move:

1. Keep the old folder `custom_components/battery_planner`, and put `custom_components/evenpeak` beside it. Restart Home Assistant.
2. Settings > Devices & services > Add integration > **Evenpeak**, and press Submit.

Settings, logs, learned data and the history of the sensors come over. The old version is turned off, and a notification lists the sensors that got a new name. Nothing moves while the old version has `mode: control`.

To go back: delete the entry Evenpeak that is on, and enable the old one. It continues with its own files from the day of the move. After some days without problems, delete the old entry, `custom_components/battery_planner` and `/config/battery_planner`.

## Settings

All settings are in one file, `/config/evenpeak/settings.yaml`, with a comment for each line. The **Configure** button changes the same file, so use what you like better. See [Settings](docs/settings.md) and [an example file](docs/settings.example.yaml).

Prices are price lists, as on your bill: each list has its days, and each time of the day an import and an export price. You change them in a table.

![Prices with example data](docs/images/prices.png)

**The network charges are Slovenian.** The network time blocks, the public holidays and the power charge for 2026 and 2027 are in the code (`core/network.py`). For another country this file must be changed. A new network table is needed for 2028.

## Pages

One entry in the left menu, with a tab for each page. Each browser opens the tab that was used last.

| Page | For |
|---|---|
| **Battery plan** | the plan with reasons, a place to change it by hand (extra power, or a battery charge), the comparison, forecast beside real, and every setting that was changed in the inverter |
| **Energy view** | the 3D picture with live power and weather, and graphs |
| **Compare** | what other suppliers would cost, with graphs, and the plan for the coming day with the prices of each one |
| **Pranje** (Slovenian for washing) | a traffic light: is now a good time for the washing machine or the dryer? This page is in Slovenian only |

![Battery plan with example data](docs/images/battery-plan.png)

![Washing page with example data](docs/images/washing.png)

### Compare suppliers

On the page Prices you add other suppliers, with fixed prices or with the market price of a sensor. The page Compare then shows two things for each of them:

- **The coming day**: a whole plan with its prices, made new each hour, and what the next 24 hours cost.
- **Your real days so far**: each finished day is calculated again with your real house use and sun, beginning with the last 28 days.

What you don't know yet, a monthly fee or an export price, can stay empty; the page then says that the comparison is not complete. The battery never follows these prices.

## Documentation

- [Settings](docs/settings.md)
- [How it plans](docs/how-it-plans.md)
- [Control mode](docs/control-mode.md)
- [Supported inverters](docs/inverters.md)
- [What we learned from Deye Copilot, and how it was tested](docs/copilot-and-testing.md)
- [When something is wrong](docs/when-something-is-wrong.md)
- [Changes](CHANGELOG.md)

## Your data

Everything stays in your Home Assistant, in `/config/evenpeak` and `.storage`. Two things use the internet, and both can be turned off: MeteoAlarm warnings, and, only when you fill in panels, the Open-Meteo solar forecast, which gets your approximate location (rounded to about 1 km). The recorded files, and the reports from the button "Something is wrong", show when somebody is at home. So do not attach them to a public issue. Reports have no passwords, serial numbers, network addresses or location, but do not publish them. The same is true for the files in `inverter-settings`.

## Develop

```
pip install pytest-homeassistant-custom-component
pip install -r requirements-test.txt -c "$(python -c 'import homeassistant; print(homeassistant.__path__[0])')/package_constraints.txt"
pytest
```

`core/` is plain Python without Home Assistant. Only `writer.py` may call a service of Home Assistant, and a test checks that.

## Licence

MIT, see [LICENSE](LICENSE). The 3D library [three.js](https://threejs.org) (MIT) is included, see `custom_components/evenpeak/show/THREE-LICENSE`. Created by [RoskaricRo](https://github.com/RoskaricRo), built with Claude. This project does not belong to Deye, Solarman or Home Assistant.
