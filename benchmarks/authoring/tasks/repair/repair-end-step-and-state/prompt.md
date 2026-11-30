The process `stability-study` (`processes/stability-study.yaml`) measures a sample once a day until it is stable, and counts the attempts in its state.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV078",
    "severity": "error",
    "pointer": "/spec",
    "source": "processes/stability-study.yaml",
    "message": "The process has a state type but no initialState.",
    "fix": {
      "description": "Add initialState with a value of the state type."
    }
  },
  {
    "code": "PGV077",
    "severity": "error",
    "pointer": "/spec/steps/rejected",
    "source": "processes/stability-study.yaml",
    "message": "The end step has both output and fail.",
    "fix": {
      "description": "Give it either output or fail."
    }
  }
]
```

The intent of its author: a study starts with no attempt counted, and a sample that runs out of attempts fails the run with the error type `sample-rejected`.

Repair the package so that it is valid. Return `processes/stability-study.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
