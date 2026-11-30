The process `sample-archiving` (`processes/sample-archiving.yaml`) inspects what is left of an analysed sample and either archives or discards it.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV030",
    "severity": "error",
    "pointer": "/spec/steps/inspect/next",
    "source": "processes/sample-archiving.yaml",
    "message": "No step is named 'clasify'.",
    "expected": [
      "archive",
      "archived",
      "classify",
      "discard",
      "inspect"
    ],
    "actual": "clasify",
    "fix": {
      "description": "Name an existing step: classify.",
      "replacement": {
        "pointer": "/spec/steps/inspect/next",
        "value": "classify"
      }
    }
  },
  {
    "code": "PGV030",
    "severity": "error",
    "pointer": "/spec/steps/classify/default",
    "source": "processes/sample-archiving.yaml",
    "message": "No step is named 'discrad'.",
    "expected": [
      "archive",
      "archived",
      "classify",
      "discard",
      "inspect"
    ],
    "actual": "discrad",
    "fix": {
      "description": "Name an existing step: discard.",
      "replacement": {
        "pointer": "/spec/steps/classify/default",
        "value": "discard"
      }
    }
  },
  {
    "code": "PGV032",
    "severity": "error",
    "pointer": "/spec/steps/archive",
    "source": "processes/sample-archiving.yaml",
    "message": "The step 'archive' is never reached from 'inspect'.",
    "fix": {
      "description": "Route to 'archive' from a step of its graph, or remove it."
    }
  },
  {
    "code": "PGV032",
    "severity": "error",
    "pointer": "/spec/steps/archived",
    "source": "processes/sample-archiving.yaml",
    "message": "The step 'archived' is never reached from 'inspect'.",
    "fix": {
      "description": "Route to 'archived' from a step of its graph, or remove it."
    }
  },
  {
    "code": "PGV032",
    "severity": "error",
    "pointer": "/spec/steps/classify",
    "source": "processes/sample-archiving.yaml",
    "message": "The step 'classify' is never reached from 'inspect'.",
    "fix": {
      "description": "Route to 'classify' from a step of its graph, or remove it."
    }
  },
  {
    "code": "PGV032",
    "severity": "error",
    "pointer": "/spec/steps/discard",
    "source": "processes/sample-archiving.yaml",
    "message": "The step 'discard' is never reached from 'inspect'.",
    "fix": {
      "description": "Route to 'discard' from a step of its graph, or remove it."
    }
  }
]
```

Every step of the process is meant to be used.

Repair the package so that it is valid. Return `processes/sample-archiving.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
