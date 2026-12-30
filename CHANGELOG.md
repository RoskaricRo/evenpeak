# Changes

## 0.12.0

- Sudden house use: when more than 1500 W is switched on or off, a new plan is made with the second reading, so within about two minutes. Before, it waited for the next quarter hour. These plans are in `quick-plans-YYYY-MM.csv`; `decisions-YYYY-MM-v3.csv` still has one line for each quarter hour.
- Warning when the battery will be too low for the expensive hours: on the pages, as a notification when there is too little time left to charge, and as the sensor "Battery warning" for your own automation.

## 0.11.0

- "Change the plan" on the page Battery plan: add extra power for some hours (for example a long time of cooking), or charge the battery at a time you choose. The plan is made again at once.
- These changes are only for the plan, unless Evenpeak controls the battery (`mode: control`). They end by themselves, survive a restart, and are kept in `plan-changes-YYYY-MM.csv`.

## 0.10.1

- The way to the prices is easier to see: a big link in Configure > Prices, a button on Energy view, and the link on the device page.
- After an update a notification asks you to reload the browser page, because an open page keeps the old texts.

## 0.10.0

- The project is now called **Evenpeak** and has a logo. The folder, the settings, the recorded data and the entity ids of an existing installation stay as they were.
- Prices are price lists with days and times, with an import and an export price for each time. They are changed in a table on the new page Prices, or in the settings file. The old prices move over by themselves, and the old file is kept as `settings-before-0.10.yaml`.
- A list can be for every year or for exact dates. When no list is valid any more, the last one for the same season is used, and the page says so.
- The grid never charges the battery in the dearest hours of the price list. Before, these hours were fixed.

## 0.9.0

- All settings are in one file, `/config/battery_planner/settings.yaml`. The Configure button changes the same file and has one part for each section. Older settings move over by themselves.
- Working modes: `observe` (default, reads only), `rehearse` (logs what it would write) and `control` (writes to the inverter). `control` was tested only against a made-up inverter.
- New sensor Control, and two buttons for `control`: Resume control, and Stop control, leave safe settings.
- Sensors of Solarman are found by their names, whatever you called the inverter.
- First public version, with documentation.

## Before 0.9.0

Not public: planning with the power charge, Energy view with weather, a forecast that corrects itself, and the washing page.
