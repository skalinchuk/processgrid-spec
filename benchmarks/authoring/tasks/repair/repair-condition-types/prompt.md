The process `shipment-inspection` (`processes/shipment-inspection.yaml`) inspects a shipment of samples when it arrives, quarantines it when it may be compromised and otherwise labels every container.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV023",
    "severity": "error",
    "pointer": "/spec/steps/route/cases/0/when",
    "source": "processes/shipment-inspection.yaml",
    "span": {
      "start": 3,
      "end": 41
    },
    "message": "The expression has the type integer, but boolean is required here.",
    "expected": "boolean",
    "actual": "integer",
    "fix": {
      "description": "Write an expression of type boolean."
    }
  },
  {
    "code": "PGV023",
    "severity": "error",
    "pointer": "/spec/steps/labelAll/items",
    "source": "processes/shipment-inspection.yaml",
    "span": {
      "start": 3,
      "end": 17
    },
    "message": "The expression has the type object, but array is required here.",
    "expected": "array",
    "actual": "object",
    "fix": {
      "description": "Write an expression of type array: the field containers of the value is one."
    }
  }
]
```

The intent of its author: a shipment is quarantined when at least one of its containers is damaged, or when the warmest temperature recorded during transport was above 8.0 °C (exactly 8.0 °C is acceptable). Otherwise every container of the shipment is labelled.

Repair the package so that it is valid. Return `processes/shipment-inspection.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
