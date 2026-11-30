The package `balance-care` has the process `balance-calibration`, which calibrates one analytical balance. Write a trigger that starts it on a schedule, in the new file `triggers/balance-b07-calibration.yaml`.

- The trigger is named `balance-b07-calibration`.
- It starts runs of `balance-calibration` through the channel `stable`.
- It fires at 06:15 on every day from Monday to Friday, local time in Berlin, written as a cron expression.
- Each firing may be delayed at random by up to two minutes.
- When firings were missed, for example while the engine was stopped, one run makes up for all of them.
- When a firing comes while an earlier run is still going, the firing is dropped.
- The input of every run is the balance `B-07`.
