The policy `canary-promotion` (`policies/canary-promotion.yaml`) decides when a version of the agent `spectrum-reader` that has run on a canary channel may be promoted in `prod`. The suite `peak-identification` (`evals/peak-identification.yaml`) is part of the package.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV116",
    "severity": "error",
    "pointer": "/spec/gates/performance",
    "source": "policies/canary-promotion.yaml",
    "message": "The performance gate has no threshold.",
    "fix": {
      "description": "Add latency or maxErrorRate."
    }
  },
  {
    "code": "PGV117",
    "severity": "error",
    "pointer": "/spec/gates/drift",
    "source": "policies/canary-promotion.yaml",
    "message": "The drift gate's suite 'peak-identification' is not in an evaluation gate.",
    "fix": {
      "description": "List 'peak-identification' in the evaluation gate."
    }
  },
  {
    "code": "PGV115",
    "severity": "error",
    "pointer": "/spec/gates/drift/metrics/0",
    "source": "policies/canary-promotion.yaml",
    "message": "The suite 'peak-identification' has no metric 'peak-mach'.",
    "expected": [
      "explanation-sound",
      "peak-match"
    ],
    "actual": "peak-mach",
    "fix": {
      "description": "Name a metric of 'peak-identification': explanation-sound, peak-match."
    }
  },
  {
    "code": "PGV085",
    "severity": "error",
    "pointer": "/spec/gates/drift/window",
    "source": "policies/canary-promotion.yaml",
    "message": "The duration must be greater than zero.",
    "fix": {
      "description": "Write a positive duration."
    }
  }
]
```

The intent of its author: the version must pass `peak-identification`; with the inputs of that suite it must keep the 95th percentile of its latency within 15 seconds; and over the runs of the last 14 days in production it may drift on the metric that needs no expected output — runs in production have none — by at most 0.05.

Repair the package so that it is valid. Return `policies/canary-promotion.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
