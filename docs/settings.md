# Settings

All settings are in `/config/evenpeak/settings.yaml`. The first start writes this file, with everything that was set or found before.

## Two ways to change them

- **In the file.** A change is used within one minute, without a restart.
- **In Home Assistant:** Settings > Devices & services > Evenpeak > Configure. The page has one part for each section of the file, and saves into the same file.

Saving in Home Assistant writes the whole file again. The explanations stay, but your own comments are lost.

## When something is wrong

A file with a mistake is never used. The last good settings stay, the mode becomes `observe` until the file is good again, and the Battery plan page and a notification say what is wrong, for example:

```
limits, monday_to_fryday: is not known. Did you mean monday_to_friday?
```

If you then save on the settings page, your file is kept as `settings-with-mistakes.yaml`. If you delete the file, it is made again from the last good settings.

## The file

[settings.example.yaml](settings.example.yaml) shows every setting with its default and an explanation. Some that need more words:

- **mode**: see [Control mode](control-mode.md).
- **sensors**: use the PV Power *sensor*, not a power limit. The page warns when house, grid, solar and battery do not add up.
- **inverter**: in `observe` and `rehearse` these are only read and shown.
- **limits**: this is the highest limit the plan may use. It often uses a lower one. Set it to what your main fuse and your contract allow.
- **battery, winter_reserve**: from November to February the house uses energy below this level only when the grid power would go over the limit. Set it to `lowest_level` to turn it off.
- **battery, charge_efficiency and discharge_efficiency**: measured on the tested system. Yours can differ.
- **prices**: one or more price lists, in EUR per kWh without VAT. Use only the prices of your energy supplier; the network charges are added by the program.
  - `from` and `to` are month-day, like `"11-01"`, for a list that repeats every year, or year-month-day, like `"2026-11-01"`.
  - A list with years goes before a list for every year. So you can add new prices early, and they start on their first day.
  - When a list with years has ended and nothing follows it, the last list for that season is used, and the pages say so.
  - The times go from 00:00 to 24:00 without gaps, in full quarter hours. `import` is what you pay, `export` is what you get.
  - Easier: Configure > Prices > "Open the price table", the button "Change prices" on Energy view, or "Visit" on the Evenpeak device page. That page has a table, and only administrators can use it.
- **compare**: other suppliers for the page Compare. `prices` below each one has the same form as your own. Every supplier gets its own simulated battery. For past days the plan knows the day beforehand, so these sums are a little too good, but equally for everybody.
  - `monthly_fee` and `export` can be `null` when you don't know them. They count as 0, and the page says so.
  - For a supplier that follows the market write `market` in place of `prices`, like `market: {sensor: sensor.example_price, step_minutes: 15, import_extra: 0.01, export_extra: -0.01, vat_percent: 22}`. The extras are in EUR per kWh without VAT and are added to the price of the sensor.
  - The sensor needs a list of coming prices in an attribute: each with its own start time, or lists named `today` and `tomorrow`, or one list of numbers that begins at the last update. `step_minutes` (15 or 60) is only for lists of numbers. Prices per MWh are recognised.
- **selling**: see [Selling in summer](how-it-plans.md#selling-in-summer).
- **solar, panels**: 180 is south, 90 east, 270 west. Predbat counts the other way: use 360 minus Predbat's number, and for a minus number leave out the minus.
- **connection, proxy_status**: only for the proxy [Evengate](https://github.com/RoskaricRo/evengate) with `PROXY_STATUS_PORT`. Enter its address and that port, for example `192.0.2.20:1504`. Evenpeak then shows its numbers of Modbus errors on Energy view. Without it, Evenpeak counts only gaps in the readings and its own failed writes.
- **notifications, after_update**: `true` gives a notification after each update of Evenpeak, because a browser page that is still open keeps the old texts until you load it again. Notifications about problems always come.
- **limits, power_is_billed**: `true` when your network charge uses the highest 15 minutes of each time block.

## Other files in this folder

| File | What |
|---|---|
| `decisions-YYYY-MM-v3.csv` | one line for each quarter hour: measured, set in the inverter, and planned |
| `writes-YYYY-MM.csv` | what was written, or with `rehearse` what would be written |
| `plan-changes-YYYY-MM.csv` | what somebody added with "Change the plan", or removed |
| `quick-plans-YYYY-MM.csv` | plans that were made at once after a sudden change of house use |
| `setting-changes-YYYY-MM.csv` | every setting of the inverter that anybody changed |
| `warnings-YYYY-MM.csv` | each severe weather warning that came, changed, was over, or was removed early (also when it is not severe any more) |
| `forecast-YYYY-MM.csv` | forecast beside real |
| `checks-YYYY-MM.csv` | "Did it obey?", one line for each quarter hour |
| `reports/` | files from the button "Something is wrong", and those saved by itself. The newest 20 and 10 are kept |
| `inverter-settings/` | all settings of the inverter: from the first run, before control, and saved by hand. See [Control mode](control-mode.md#saved-inverter-settings) |
| `past-hours.csv` | hourly averages that Home Assistant still knows, for tests with your own data |
