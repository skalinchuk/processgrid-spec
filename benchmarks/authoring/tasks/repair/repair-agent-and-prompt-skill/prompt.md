The agent `offer-chooser` (`agents/offer-chooser.yaml`) chooses an offer for a reagent; one of its skills is the prompt skill `summarise-offers` (`skills/summarise-offers.yaml`).

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV094",
    "severity": "error",
    "pointer": "/spec/skills/2",
    "source": "agents/offer-chooser.yaml",
    "message": "'search-catalogue' is listed more than once.",
    "fix": {
      "description": "Keep one entry for 'search-catalogue'."
    }
  },
  {
    "code": "PGV043",
    "severity": "error",
    "pointer": "/spec/implementation/model/connection",
    "source": "skills/summarise-offers.yaml",
    "message": "'llm' is not a connection of this skill.",
    "expected": [
      "lab-model"
    ],
    "actual": "llm",
    "fix": {
      "description": "Add 'llm' to connections, or use one of: lab-model."
    }
  },
  {
    "code": "PGV051",
    "severity": "error",
    "pointer": "/spec/effects",
    "source": "skills/summarise-offers.yaml",
    "message": "A prompt skill calls a model but does not declare 'model.invoke'.",
    "fix": {
      "description": "Add 'model.invoke' to effects.",
      "replacement": {
        "pointer": "/spec/effects",
        "value": [
          "model.invoke"
        ]
      }
    }
  }
]
```

The intent of their author: the agent may call the catalogue search in any 1.x version from 1.2 on, which the newer of its two entries says, and it may call `summarise-offers`; the prompt skill calls its model through the connection it declares.

Repair the package so that it is valid. Return `agents/offer-chooser.yaml`, `skills/summarise-offers.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
