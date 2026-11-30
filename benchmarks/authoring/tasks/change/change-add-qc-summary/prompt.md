The process `qc-run` (`processes/qc-run.yaml`) measures a quality-control sample; its step `measure` returns the readings of the run, each with the analyte, the value measured and the lower and upper limits of the control, and always at least one reading. The output of the run now has to summarise the readings. Change the process:

- Raise its version to `1.1.0`.
- Add three required members to the output type and to the output of `done`:
  - `outOfRange`, an integer of at least 0: the number of readings whose value is below the lower limit or above the upper limit. A value equal to a limit is in range.
  - `outOfRangeAnalytes`, a list of strings: the analytes of those readings, in the order of the readings; the empty list when there are none.
  - `highestValue`, a number: the largest value among all the readings.
- Nothing else changes.
