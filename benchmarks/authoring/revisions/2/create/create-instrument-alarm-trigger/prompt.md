The instruments of the laboratory publish their alarms on the topic `lab.instruments.alarms` of the event bus. The package `instrument-watch` has the process `instrument-alarm`, which pages the engineer on duty. Write the trigger that starts it, in the new file `triggers/instrument-alarms.yaml`.

- The trigger is named `instrument-alarms`, of the type `event`, on the topic `lab.instruments.alarms`, and starts runs of `instrument-alarm` through the channel `stable`.
- Declare the type of the payload of a message: an object with the required members `instrumentId` (a string), `code` (a string) and `severity` (one of `info`, `warning` and `critical`), the optional member `acknowledged` (a boolean), and no others.
- Only some alarms start a run. An alarm starts a run when its severity is `critical`, or when its severity is `warning` and its code begins with `TEMP-` (exactly so, in upper case). In both cases an alarm that has been acknowledged starts no run; an alarm without `acknowledged` has not been acknowledged. Write this as the filter of the trigger.
- The input of a run is the instrument identifier, the code and the severity of the alarm, under the same names.
