# What we learned from Deye Copilot, and how it was tested

Before writing any code, we wanted to know what Deye Copilot really does to the inverter. So its work was watched for some days on one real system: SUN-15K-SG01HP3-EU-AM2, winter, heat pump, solar.

## Watching safely: a read-only proxy

The logger stick of the inverter sits in the home network. A small Modbus proxy stands between it and Home Assistant. It passes on only function codes 0x03 and 0x04, which read registers, and refuses everything else. All 254 other function codes were tried against its filter, and all were refused.

- Solarman in Home Assistant and a logger read through the proxy.
- Copilot works through the cloud and the logger stick, not through the proxy, so it went on as always.
- No program at home could change the inverter by mistake while it was being studied.

The logger kept the settings about every 30 seconds and the measurements about every 2 minutes. Changes that are shorter than that were not seen.

## Which registers, and why

Numbers are decimal. The names are from Solarman's `deye_p3` profile. The meanings were checked against Deye's own document for three phase storage inverters (MODBUS RTU V105.1, 2023). It agrees with everything in these tables, except that it gives no unit for 191. The unit of 10 W comes from the log: the grid stayed just under ten times the value. The document belongs to Deye, so it is not in this repository.

**Settings: what does Copilot change?**

| Register | Name | Unit | Seen | Why it matters |
|---|---|---|---|---|
| 191 | Grid Peak shaving | 10 W | changed often | highest power from the grid |
| 178, bit 4 | Grid Peak shaving, the switch | on, off | never changed, on | without it, 191 does nothing |
| 128 | Battery Grid Charging Current | A | 1 to 10 | how fast the grid charges |
| 166 to 171 | Program 1 to 6 SOC | % | changed, all six the same | how far the battery may be used, or where charging ends |
| 172 to 177 | Program 1 to 6 Charging | 0, 1 | changed, all six the same | charging from the grid |
| 130 | Battery Grid Charging, the switch | on, off | on | without it, the grid can't charge the battery |
| 146 | Time of Use | one bit to switch it on, and one for each day | on, every day | on a day without its bit, programs 1 to 6 do nothing |
| 108 | Battery Max Charging Current | A | 20, and 1 while the battery was held at night | with 1 A almost nothing can charge |

**Measurements: what did the inverter do then?**

| Register | Name | Why it was watched |
|---|---|---|
| 625 | Grid Power | does the grid stay under the limit? |
| 653 | Load Power | the heat pump and stove that nobody controls |
| 590 | Battery Power | does charging give way when the house takes more? |
| 588 | Battery level | when does it charge, hold and use? |
| 672 to 675 | PV 1 to 4 Power | the solar part |

## What we saw

1. **The inverter does the fast peak shaving itself.** While no setting changed, the house moved between 2.2 and 5.7 kW, and the inverter changed the battery charging to stay just under the limit. A controller at home does not need to be fast. It only has to choose good settings.
2. **Copilot needs only four settings:** limit, level, charging and current. All six time programs always got the same value.
3. **It changes them only about 2 minutes after a quarter hour.** All 48 checked changes were there. So planning in quarter hours is enough.
4. **It charges in the cheap hours as fast as the limit allows, holds the battery, and uses it in the expensive hours.**
5. **It kept a reserve only until midnight,** in every night we saw. After that the battery ran empty, and the morning, when power is most expensive in winter, was bought from the grid.
6. **Once the limit was still very low when the battery was empty.** So our plan raises the limit before that.

These are a few winter days of one system with one set of Copilot settings. The rules are our reading of the data, not something Deye has published. Copilot can behave differently for you.

## How Evenpeak was tested

- **Automatic tests** for prices, planning, forecasts, settings and pages, inside a real Home Assistant core.
- **Replay of the log:** the plan got the same house use and solar as the real days, and the two results were compared.
- **Two winter months of real 15-minute meter data**, with a simulated battery. All savings from this are simulated. With the rounded values that `control` writes, the result stayed the same (January, 0.1 € apart).
- **Live beside Copilot** in `observe`: the plan runs on real sensors and the result is simulated next to what really happened.
- **Control mode against a made-up inverter:** right order of writing, never outside the limits, no write in `observe` and `rehearse`, and a stop when a write is refused, when a value does not change, and when another program changes a setting.

**Not tested:** writing to a real inverter, summer, other inverters, and selling.

## Do the same with your own controller

You do not need a separate logger. In `observe`, Evenpeak writes every changed setting of the inverter, with the battery, house use, solar and price at that moment, into `setting-changes-YYYY-MM.csv`. `tools/replay_log.py` compares a raw register log with the plan.
