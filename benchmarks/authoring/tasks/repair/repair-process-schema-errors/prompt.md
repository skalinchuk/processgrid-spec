The process `sample-preparation` (`processes/sample-preparation.yaml`) was written by hand and does not pass the schema.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGS001",
    "severity": "error",
    "pointer": "/spec/steps/aliquots",
    "source": "processes/sample-preparation.yaml",
    "message": "'concurrency' is a required property"
  },
  {
    "code": "PGS003",
    "severity": "error",
    "pointer": "/spec/steps/assays/join",
    "source": "processes/sample-preparation.yaml",
    "message": "'any' is not one of ['all', 'first']"
  },
  {
    "code": "PGS005",
    "severity": "error",
    "pointer": "/spec/steps/confirm/retry",
    "source": "processes/sample-preparation.yaml",
    "message": "'retry' is not a member this object may have"
  }
]
```

The intent of its author: at most 4 aliquots are labelled at a time; the step `assays` completes when both of its branches have completed, which is to be written out explicitly; and the confirmation of a person is never retried by the engine.

Repair the package so that it is valid. Return `processes/sample-preparation.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
