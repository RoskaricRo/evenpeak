# How it plans

Every 15 minutes a new plan is made for the next 36 hours.

1. **House use** comes from your own last days. It follows the last 48 hours, so it rises on cold days. After a sudden change, half of the difference is expected to be gone after 1.5 hours.
2. **Solar** comes from Open-Meteo when panels are filled in, corrected with your real production of up to 28 days: one factor for the day and one for each hour, for example for morning shade. Without internet or panels it comes from your own past days.
3. **Three choices** for each quarter hour: use the battery, hold it, or charge it from the grid with 1 to 10 A. A search through all battery levels finds the cheapest order. A simulated inverter with peak shaving and losses gives the result of each step.
4. **Power charge:** one high quarter hour sets the charge for the whole month. So the plan is made for several grid limits, and the lowest total of energy and power wins. Power already reached this month costs nothing extra.
5. **Reserve:** the battery keeps enough that any of the last 28 days could come again without going over the limit. When the house suddenly takes much more than expected, the plan assumes this can last 4 hours and raises the grid limit early, so that the battery does not run empty.
6. **Severe weather:** the battery is filled before the warning starts and stays full until it ends. The Storm switch does the same by hand.

7. **Your own changes:** nothing can know that somebody will cook for four hours. With "Change the plan" on the page Battery plan you add extra power for some hours, and the plan stores energy for it. You can also ask for a battery charge at a chosen time. It has priority over price, but it never goes over your grid limit, and a weather warning goes first. The page says when the charge makes a new highest grid power for the month. With `observe` and `rehearse` this changes only the plan.

Small gains do not change the action, so the plan does not jump.

## Limits

- Efficiency and own use of the inverter come from 54 hours of one winter log.
- A surprise that never happened before can still empty the battery and go over the limit. In the simulation, 4.5 kW more than normal for 4 hours did.
- When the battery is full, an inverter can reduce solar. Nobody can see solar that was not produced.
- With snow on the panels the solar forecast is too high.
- Outside temperature and measured sunshine were tested for the forecasts and left out, because they gave almost no gain.

## Washing and drying

The page **Pranje** is advice only and switches nothing. Green: the price is near the lowest of the day, or the sun gives more than the house needs, and there is room under the grid limit. Yellow: a normal price, or room for one machine only. Red: an expensive hour, or no room. With a plug that measures power, it learns length and energy of each machine from finished runs. The plugs are only read, never switched.
