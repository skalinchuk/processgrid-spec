The spectrometer is shared, and the step `acquire` of the process `spectrum-acquisition` (`processes/spectrum-acquisition.yaml`) fails whenever the instrument cannot be reached for a moment. Change the process:

- Raise its version to `2.0.1`.
- `acquire` makes at most 4 attempts in all. The second attempt follows 10 seconds after the first, and each further delay is twice the one before, but never more than 2 minutes.
- It retries only failures of the core error type for a system that could not be reached, and no others.
- The whole step, all attempts together, may take at most 15 minutes.
- When `acquire` fails after its last attempt, the run fails with the new error type `acquisition-failed`, which the process declares and describes.
- Nothing else changes.
