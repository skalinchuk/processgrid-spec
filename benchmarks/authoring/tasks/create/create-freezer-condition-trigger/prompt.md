The package `cold-storage` has the skill `read-freezer`, which reads the temperature of a freezer and how long its door has been open, and the process `freezer-alarm`. Write the trigger that watches the freezer `F-12`, in the new file `triggers/freezer-f12-warm.yaml`.

- The trigger is named `freezer-f12-warm`, of the type `condition`, and starts runs of `freezer-alarm` through the channel `stable`.
- Every minute it reads the freezer by calling `read-freezer` (any 1.x version) with the freezer `F-12`.
- It fires when the temperature is above −70.0 °C, or when the door has been open for 120 seconds or more. A temperature of exactly −70.0 °C is not above it.
- The condition must hold for 3 minutes before the trigger fires, and the trigger fires again only after the condition has been false.
- The input of a run is the freezer `F-12` and the temperature that was read.
