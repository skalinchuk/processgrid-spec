The process `instrument-booking` (`processes/instrument-booking.yaml`) books a slot on an instrument, retrying while the instrument cannot be reached, and records how many attempts the booking took.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV086",
    "severity": "error",
    "pointer": "/spec/steps/book/retry/backoff/maxDelay",
    "source": "processes/instrument-booking.yaml",
    "message": "maxDelay 5s is less than delay 30s.",
    "fix": {
      "description": "Make maxDelay at least 30s.",
      "replacement": {
        "pointer": "/spec/steps/book/retry/backoff/maxDelay",
        "value": "30s"
      }
    }
  },
  {
    "code": "PGV083",
    "severity": "error",
    "pointer": "/spec/steps/book/onError/error",
    "source": "processes/instrument-booking.yaml",
    "message": "The process does not declare the error type 'instrument-offline'.",
    "fix": {
      "description": "Declare 'instrument-offline' in errors, or use a declared type: none are declared."
    }
  },
  {
    "code": "PGV081",
    "severity": "error",
    "pointer": "/spec/steps/note/assign/retries",
    "source": "processes/instrument-booking.yaml",
    "message": "'retries' is not a field of the state.",
    "expected": [
      "attempts"
    ],
    "actual": "retries",
    "fix": {
      "description": "Assign a field of the state: attempts."
    }
  }
]
```

The intent of its author: no delay between attempts is ever longer than 5 minutes; when the booking fails for good the run fails with its own error type `instrument-offline`, described as the instrument being offline; and the number of attempts is recorded in the field of the state that exists for it.

Repair the package so that it is valid. Return `processes/instrument-booking.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
