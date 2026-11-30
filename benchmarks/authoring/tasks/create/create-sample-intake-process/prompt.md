The package `sample-intake` of a testing laboratory has two code skills, `register-sample` and `schedule-analysis`, in `skills/`. Write the process that receives a sample, in the new file `processes/sample-intake.yaml`.

- The process is named `sample-intake`, version `1.0.0`.
- Its input has three required members and no others: `sampleId`, a string of the form `S-` followed by six digits; `matrix`, one of `blood`, `serum`, `urine`, `water` and `soil`; and `hazardClass`, an integer from 0 to 4.
- Its output has two required members and no others: `labNumber`, a string, and `quarantined`, a boolean.
- The run starts with the step `register`, which calls `register-sample` (any 1.x version) with the sample identifier and the matrix of the input.
- Then the branch step `screen` decides. A sample goes to quarantine when its matrix is `blood` or `serum`, or when its hazard class is 3 or more. Write this as the one case of `screen`, leading to the end step `quarantine`. Every other sample goes, by the default of `screen`, to the step `schedule`.
- `schedule` calls `schedule-analysis` (any 1.x version) with the lab number that `register` returned and the matrix of the input, and goes on to the end step `done`.
- `quarantine` ends the run with the lab number from `register` and `quarantined` true; `done` ends it with the lab number from `register` and `quarantined` false.
