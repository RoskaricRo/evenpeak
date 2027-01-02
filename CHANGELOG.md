# Changes

## 0.18.0

- **New page Compare**, a tab beside Battery plan, Energy view and Pranje. For each supplier it shows the cost of the next 24 hours, the whole plan with its prices (price, battery level, grid power, table with reasons), and a graph of what your real days so far would have cost more or less than with your supplier. The plan that the battery follows is the same as before.
- **Market prices**: a supplier can follow the market price of a sensor in Home Assistant, with an amount added when you buy and when you sell. Evenpeak keeps these prices, because a sensor forgets them.
- A monthly fee or an export price that you don't know yet can stay empty. It counts as 0, and the page says what is missing.
- The result table moved from Prices to Compare. Suppliers are still entered on Prices.

## 0.17.0

- **The first days of control go in three steps**: first only the grid limit, then also the battery level, then also charging from the grid. The button **Next step** allows the next one. See [control mode](docs/control-mode.md#switch-it-on-step-by-step).
- **Selling in summer**, off at first: sell in the evening what the night does not need, and sell the morning sun before the battery fills. Only planned and compared for now, never written. In winter the plan stays exactly as it was. See [how it plans](docs/how-it-plans.md#selling-in-summer).
- **House use: forecast and real** on Energy view, with the totals of the day and the usual miss.
- **Compare suppliers** on the page Prices: what would your real days have cost with the prices and the monthly fee of another supplier?

## 0.16.0

- **The technical name is now `evenpeak`**, before `battery_planner`: the folder in `custom_components`, the folder in `/config`, and the names of the sensors. To move from an older version, put the new folder beside the old one, restart, and add the integration Evenpeak. Settings, logs, learned data and the history of the sensors come over. The old files stay, so there is a way back. See the [README](README.md#from-version-015-or-older).
- **One entry in the left menu**, with the tabs Battery plan, Energy view and Pranje. Each browser opens the tab that was used last. Old bookmarks still work.
- After an update that changes only the pages, loading the page again is enough. Home Assistant needs no restart for that. Updating to this version still needs one.
- New log `warnings-YYYY-MM.csv`: when a severe weather warning came, changed, was over, or was removed early.
- The repository is checked with the HACS action.
- The plan and the rules for writing are the same as in 0.15.5.

## 0.15.5

- **Solar forecast.** Quarter hours with a full battery were left out of the learning, also while the surplus was sold. Those are the sunniest ones, and the panels were not reduced then, so the correction stayed too low. Now they count, unless the export is at its limit. The marks of past days are made again once from Home Assistant's recorder.
- The correction of the solar forecast is used only when it would have been better than the weather service alone on the last 5 days. The page Battery plan says so when it is not used.
- Fewer writes: the battery level is written in steps of 5 %, not for each percent of a slow charge. The current still decides how much is charged. On one logged day this was 115 values instead of 271.
- "Did it obey?": house use or sun other than expected is grey and not in the list of problems any more. Only real problems have a colour.
- Two reasons for holding the battery were wrong. "Keep the battery for more expensive hours" was also there when no later hour is more expensive, or when the battery is kept for bad weather. The plan itself is the same.

## 0.15.4

- The notification after an update is now off. You can turn it on in Configure > Notifications, or with `after_update: true` in the settings file. Notifications about problems stay. Without it, remember to load an open page again after an update.

## 0.15.3

- The proxy with the write door has a new name: [Evengate](https://github.com/RoskaricRo/evengate), before `pysolarmanproxy-write`. Only texts and links changed.

## 0.15.2

- The rain in the picture looks like rain: many short, thin, half-transparent drops, with small rings where they reach the ground. Light rain has fewer drops than heavy rain.

## 0.15.1

- The weather warning on both pages showed only its end, and in UTC instead of local time. Now it has the start and the end in local time, for example "from Friday 19:00 to Saturday 09:59". The plan always used the right times.

## 0.15.0

- **Watchdog.** With `mode: control`, Evenpeak tells [Evengate](https://github.com/RoskaricRo/evengate) 1.2.0 each minute that it is alive. When nothing comes for 15 minutes, the proxy writes safe settings: grid charging off, your grid limit, the reserve level. Afterwards Evenpeak says what happened and waits for "Resume control".
- **Saved inverter settings.** All settings of the inverter are saved in a file at the first run, and again just before Evenpeak takes control. Without that second file it writes nothing.
- **Put everything back**, on Energy view: compares the inverter with a saved file. With `mode: control` a button writes the settings back that Evenpeak may change, and stops control. The other differences are listed, to change by hand.
- The plan said "Bad weather is coming" for every charge before a weather warning, also when that energy is used again before the warning starts. Now only the energy that is kept for the warning has this reason. The plan itself is the same.
- Reports also have the solar and house forecast beside the real values of the same day, and since when Evenpeak is running. The names of the weather station and the warning area are taken out.

## 0.14.0

- "Did it obey?" on Energy view: after each quarter hour Evenpeak checks where something went wrong. Were the readings good? Is the setting in the inverter? Did the battery do what is set? Was the forecast right? With `observe` and `rehearse` the inverter is checked against the settings that another controller gave it.
- Button "Something is wrong", on Energy view and on the Evenpeak device: saves one file with the last hours, to find the reason later.
- The same file is saved by itself at each big problem: connection lost, control paused, an important setting changed by something else, or the battery does not do what is set.
- With `mode: control`: a notification when the battery does not do what is set for two quarter hours in a row.

## 0.13.0

- Energy view has a new part, "Connection to the inverter": gaps in the readings and failed writes, today and in total. The sensors "Lost readings" and "Failed writes" have the same numbers for graphs.
- A notification comes only for big problems: no readings for 20 minutes, or many errors in one hour. It goes away when the problem is over.
- With `mode: control`: a notification when somebody else changes an important setting that Evenpeak does not write itself, for example Work Mode or Time of Use.
- With [Evengate](https://github.com/RoskaricRo/evengate) 1.1.0 or newer: its exact numbers of read errors, write errors and refused writes. Set the address in Configure > Connection.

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
