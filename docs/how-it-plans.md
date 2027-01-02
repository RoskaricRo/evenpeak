# How it plans

Every 15 minutes a new plan is made for the next 36 hours. When the house suddenly takes 1500 W more or less than before, in two readings one after the other, a new plan is made at once (at most one every 5 minutes).

1. **House use** comes from your own last days. It follows the last 48 hours, so it rises on cold days. After a sudden change, half of the difference is expected to be gone after 1.5 hours.
2. **Solar** comes from Open-Meteo when panels are filled in, corrected with your real production of up to 28 days: one factor for the day and one for each hour, for example for morning shade. The correction is used only when it would have been better than the service alone on the last 5 days. Without internet or panels it comes from your own past days.
3. **Three choices** for each quarter hour: use the battery, hold it, or charge it from the grid with 1 to 10 A. A search through all battery levels finds the cheapest order. A simulated inverter with peak shaving and losses gives the result of each step.
4. **Power charge:** one high quarter hour sets the charge for the whole month. So the plan is made for several grid limits, and the lowest total of energy and power wins. Power already reached this month costs nothing extra.
5. **Reserve:** the battery keeps enough that any of the last 28 days could come again without going over the limit. When the house suddenly takes much more than expected, the plan assumes this can last 4 hours and raises the grid limit early, so that the battery does not run empty.
6. **Severe weather:** the battery is filled before the warning starts and stays full until it ends. The Storm switch does the same by hand.

7. **Your own changes:** nothing can know that somebody will cook for four hours. With "Change the plan" on the page Battery plan you add extra power for some hours, and the plan stores energy for it. You can also ask for a battery charge at a chosen time. It has priority over price, but it never goes over your grid limit, and a weather warning goes first. The page says when the charge makes a new highest grid power for the month. With `observe` and `rehearse` this changes only the plan.

8. **Warning:** each plan compares the battery level at the start of the next expensive hours with what the house needs in them. When too much is missing, it also calculates how full the battery could be with full charging power. If that is not enough either, there is too little time, and you get a notification. Otherwise more charging would raise the network power charge by more than it saves, and only the pages say so.

Small gains do not change the action, so the plan does not jump.

## Selling in summer

Two switches in Configure > Selling in summer, both off at first. They work from March to October only, in `observe` and `rehearse`. With `mode: control` they are not used yet, because Evenpeak does not write the inverter settings that sell.

The plan for the house is always made first. Then it is made once more with these choices, under the same grid limits:

- **Evening:** sell from the battery at the best price what the night does not need. The night is the expected house use until the sun gives more than the house takes. On top of that stays `keep_for_night` (5 % of the battery at first; the expected house use already has `extra_house_use` on top), and the lowest level. When little sun is expected the next day, the night is longer, and less or nothing is sold.
- **Sun first:** while the export price is good, the morning sun is sold and the battery waits. Only when 70 % of the sun expected later that day is enough to fill the battery.

The grid never charges the battery to sell: it may charge only in the quarter hours, and with at most the current, of the plan without selling. Before a severe weather warning nothing is sold.

Selling uses the battery more. Compare the gain with what wear costs you; `wear_cents_per_kwh` counts in the plan.

## Limits

- Efficiency and own use of the inverter come from 54 hours of one winter log.
- A surprise that never happened before can still empty the battery and go over the limit. In the simulation, 4.5 kW more than normal for 4 hours did.
- When the battery is full, an inverter can reduce solar. Nobody can see solar that was not produced.
- With snow on the panels the solar forecast is too high.
- Outside temperature and measured sunshine were tested for the forecasts and left out, because they gave almost no gain.

## Washing and drying

The page **Pranje** is advice only and switches nothing. Green: the price is near the lowest of the day, or the sun gives more than the house needs, and there is room under the grid limit. Yellow: a normal price, or room for one machine only. Red: an expensive hour, or no room. With a plug that measures power, it learns length and energy of each machine from finished runs. The plugs are only read, never switched.

## The warning on your phone

Newer versions of Home Assistant can put the area of the device in front of the name, for example `sensor.garage_evenpeak_battery_warning`. Look for your names in Developer tools > States.

The sensor `sensor.evenpeak_battery_warning` is `none`, `too low` or `too late to charge`, and its attribute `message` has the whole sentence. An example automation, with the notify action of your own phone:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.evenpeak_battery_warning
    to: "too late to charge"
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: "{{ state_attr('sensor.evenpeak_battery_warning', 'message') }}"
```

If you installed the program before 0.10.0, look up the exact name of the sensor on the device page.
