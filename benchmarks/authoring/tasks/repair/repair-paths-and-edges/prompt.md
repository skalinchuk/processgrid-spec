The process `mass-check` (`processes/mass-check.yaml`) weighs a sample, compares its mass with the mass the submitter declared, and asks a technician for a comment when they differ.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV021",
    "severity": "error",
    "pointer": "/spec/steps/compare/with",
    "source": "processes/mass-check.yaml",
    "message": "The value is not assignable to the input type of 'compare-mass': at /declaredGrams of the value and /properties/declaredGrams of the type, a string is not a number.",
    "fix": {
      "description": "Change the value or the type so that a string is not given where a number is required."
    }
  },
  {
    "code": "PGX202",
    "severity": "error",
    "pointer": "/spec/steps/route/cases/0/when",
    "source": "processes/mass-check.yaml",
    "span": {
      "start": 24,
      "end": 39
    },
    "message": "The field 'withinTolerence' does not exist on steps.compare.output; did you mean 'withinTolerance'?",
    "expected": [
      "withinTolerance"
    ],
    "actual": "withinTolerence",
    "fix": {
      "description": "Replace 'withinTolerence' with 'withinTolerance'.",
      "replacement": {
        "pointer": "/spec/steps/route/cases/0/when",
        "value": "${ steps.compare.output.withinTolerance }"
      }
    }
  },
  {
    "code": "PGV025",
    "severity": "error",
    "pointer": "/spec/steps/done/output/comment",
    "source": "processes/mass-check.yaml",
    "span": {
      "start": 3,
      "end": 15
    },
    "message": "The step 'review' is not certain to have completed here: the path through the default of 'route' does not pass through it.",
    "fix": {
      "description": "Read 'review' only after every path to this step passes through it, or move the expression."
    }
  }
]
```

The intent of its author: the submitter declares the mass as a number of grams, not as text; and a comment is part of the output only when a technician reviewed the sample.

Repair the package so that it is valid. Return `processes/mass-check.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
