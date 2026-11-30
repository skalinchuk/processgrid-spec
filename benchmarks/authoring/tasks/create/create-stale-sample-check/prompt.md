A sample that reaches the laboratory more than 48 hours after it was collected cannot be analysed. The package `sample-logging` has the code skill `log-sample`. Write the process that checks the age of a sample when it arrives, in the new file `processes/sample-logging.yaml`.

- The process is named `sample-logging`, version `1.0.0`.
- Its input has the required members `sampleId`, `collectedAt` and `receivedAt`, all strings, the last two in the format `date-time` (RFC 3339 times, which may carry any offset from UTC, such as `2026-05-01T10:00:00+02:00`), and no others.
- Its output has the required member `labNumber`, a string, and no others.
- It declares the error type `sample-too-old`, described as a sample that arrived more than 48 hours after it was collected.
- The run starts with the branch step `checkAge`. Its one case is true when the sample was received more than 48 hours after it was collected, measured as elapsed time whatever the offsets of the two times; exactly 48 hours is not more. The case leads to the end step `reject`, which fails the run with the error type `sample-too-old`. The default leads to the step `log`.
- `log` calls `log-sample` (any 1.x version) with the sample identifier and the two times, and goes on to the end step `done`, which ends the run with the lab number `log` returned.
