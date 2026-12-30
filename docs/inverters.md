# Supported inverters

Evenpeak has no driver of its own. It uses the entities of the Home Assistant integration [Solarman by davidrapan](https://github.com/davidrapan/ha-solarman). So the question is which entities the Solarman profile of your inverter has.

**Tested on real hardware: only the Deye SUN-15K-SG01HP3-EU-AM2** with a 20 kWh high voltage battery, reading only.

## What is needed

- **To observe and plan:** battery level, battery power, grid power, house power and solar power. Positive must mean discharging for the battery and buying for the grid. Other integrations that give these five sensors can work too.
- **To control:** also the four settings in [Control mode](control-mode.md), the switches Grid Peak shaving and Battery Grid Charging, Time of Use, and Battery Max Charging Current. The inverter must do peak shaving **from the grid, while it charges the battery**, by itself.

## Solarman profiles

From reading the profiles in December 2026, not from tests:

| Profile | Five sensors | Settings for control |
|---|---|---|
| `deye_p3` (Deye three phase, SG04LP3 and SG01HP3) | yes | yes |
| `deye_hybrid` (Deye single phase) | yes | yes, in other registers. It is not known if peak shaving behaves the same |
| `afore_hybrid`, `invt_xd-tl`, `kstar_hybrid` | yes | no |
| `sofar_hybrid`, `swatten_sih-th`, `solis_hybrid` and others | one or more missing | no |

Low voltage batteries need other values for `voltage`, `highest_current` and `highest_grid_charge_current`.

If you try another inverter, start with `observe`, then `rehearse`. Please open an issue and say what worked. Leave out serial numbers and addresses.
