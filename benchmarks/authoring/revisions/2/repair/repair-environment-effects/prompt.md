The environment `lab-dev` (`environments/lab-dev.yaml`) is where new versions of the intake are tried.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGV050",
    "severity": "error",
    "pointer": "/spec/effects/allow/3",
    "source": "environments/lab-dev.yaml",
    "message": "'databse.write' is neither a core effect nor declared by an available package.",
    "fix": {
      "description": "Use a declared effect: database.write.",
      "replacement": {
        "pointer": "/spec/effects/allow/3",
        "value": "database.write"
      }
    }
  },
  {
    "code": "PGV053",
    "severity": "error",
    "pointer": "/spec/effects/deny/0",
    "source": "environments/lab-dev.yaml",
    "message": "'network.write' is both allowed and denied.",
    "fix": {
      "description": "Remove 'network.write' from one of the lists."
    }
  }
]
```

The intent of its author: nothing that runs in `lab-dev` may write to the network or move money, while reading the network and reading and writing databases are allowed; inputs and outputs are kept in full for debugging.

Repair the package so that it is valid. Return `environments/lab-dev.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
