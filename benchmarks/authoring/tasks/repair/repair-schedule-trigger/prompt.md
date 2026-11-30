The trigger `nightly-inventory` (`triggers/nightly-inventory.yaml`) was copied from a scheduler that counts seconds, and does not pass the schema.

Checking the package reported these diagnostics:

```json
[
  {
    "code": "PGS003",
    "severity": "error",
    "pointer": "/spec/catchUp",
    "source": "triggers/nightly-inventory.yaml",
    "message": "'latest' is not one of ['skip', 'one', 'all']"
  },
  {
    "code": "PGS014",
    "severity": "error",
    "pointer": "/spec/schedule/cron",
    "source": "triggers/nightly-inventory.yaml",
    "message": "'0 30 3 * * *' does not match '^(?:[\\\\x2a\\\\x2c-\\\\x2d\\\\x2f-\\\\x39]){1,}(?:[\\\\x20](?:[\\\\x2a\\\\x2c-\\\\x2d\\\\x2f-\\\\x39]){1,}){4,4}\\\\Z'"
  },
  {
    "code": "PGS001",
    "severity": "error",
    "pointer": "/spec/target",
    "source": "triggers/nightly-inventory.yaml",
    "message": "'channel' is a required property"
  }
]
```

The intent of its author: the inventory of the sample store runs every day at 03:30 UTC, on the channel `stable` of the process; when firings were missed, one run makes up for all of them.

Repair the package so that it is valid. Return `triggers/nightly-inventory.yaml` with your changes; change nothing that the diagnostics and the intent above do not require.
