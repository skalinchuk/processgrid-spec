In the process `titration` (`processes/titration.yaml`) the step `read` returns one of two kinds of result, told apart by `status`: with `status` `ok` it carries `endpointMl`, the end point in millilitres; with `status` `fault` it carries `faultCode`, a string. At present the step `record` is called whatever `read` returned. Change the process:

- Raise its version to `1.1.0`.
- After `read`, a new branch step `checkReading` routes the run, with two cases in this order:
  1. a fault whose code begins with `E9` (exactly so, in upper case) is a hardware fault and leads to the new step `callService`;
  2. any other fault leads to the new end step `failRun`.
  A result with `status` `ok` goes by default to `record`, as before.
- `callService` is a task for the group `instrument-service`, titled `Service the titrator: hardware fault for <sample>` with the sample identifier of the input put in, whose form has the required boolean `serviced` and nothing else; after it the run goes to `failRun`.
- `failRun` fails the run with the error type `titration-failed`, which the process already declares.
- Nothing else changes.
