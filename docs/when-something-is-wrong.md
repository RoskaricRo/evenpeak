# When something is wrong

Press **Something is wrong** at the bottom of Energy view, and write what you saw. This saves one file with the hours before it. It changes nothing.

The file is in `/config/evenpeak/reports`, and administrators can download it from the page. Open `summary.txt` in it first.

## Did it obey?

After each quarter hour Evenpeak looks for the first place where something went wrong:

| Place | Question | What to look at |
|---|---|---|
| Readings | Are they there, and do they add up? | Solarman, the data logger, the network, the chosen sensors |
| Writing | Is the setting that Evenpeak wrote in the inverter? | only with `mode: control`: the proxy, another controller |
| Inverter | Did the battery do what is set? | work mode, Time of Use, current limits, a cold or full battery |
| Plan | Were house use and solar as expected? | cooking or heating that nobody could know, a wrong solar forecast. This is normal, so it is grey and not in the list |

The inverter is checked with the same battery model that makes the plan. It gets the settings that the inverter really has, so this also works while another controller is active. The battery may differ by 500 W or 25 %, and the grid may be 300 W over its limit. In a 54-hour log of the tested system there was no false alarm in 218 quarter hours. Summer and other inverters were not tested.

Not checked: quarter hours with fewer than 10 minutes of data, when the settings changed in the last 5 minutes, and when the six programs have different values.

"Writing" says OK when the inverter shows the value. It is not proof that the inverter uses it. That is why the next question exists.

## Files that are saved by itself

One at each big problem, and at most one per hour for the same reason: no readings, control paused, an important setting changed by something else, or a battery that does not do what is set (the last two only with `mode: control`).

## Safe settings by the watchdog

When Evenpeak was silent for 15 minutes, the proxy wrote safe settings, and Evenpeak is paused. Look first why Home Assistant or Evenpeak stopped. Then press **Resume control**. If the proxy does not answer, resuming is not possible. See [Control mode](control-mode.md#watchdog).
