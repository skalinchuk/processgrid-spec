"""A stand-in for the engine's command, speaking the protocol of JSON lines in one of several ways.

    python fake_engine.py MODE [ARGUMENT]

`MODE` is `serve` (answers as the protocol says: `validate` echoes its `given`, `evaluate` is
rejected, any other function is not a request), `exact` (the engine of a package whose input has
a member `n` of at least `MINIMUM`: `scopes` gives that type, `admits` decides it exactly and
`evaluate` gives true), `old` (reports another version), `die` (ends
without an answer), `garbage` (answers what is not JSON after describing itself), `lost`
(answers another request after describing itself), `hang` (serves, but never answers `validate`),
`asleep` (never answers at all, not even `describe`), `busy` (serves, but computes for ever on
`validate`, its output still open), `wrap` (starts this script with the mode `ARGUMENT` as its
child, sharing its input and output, as uv starts the server, and waits for it) or `deaf` (once
the file `ARGUMENT` exists, serves; before, creates it and serves one request after `describe`,
then never reads its input again) or `shut` (closes its input, describes itself and computes
for ever, its output still open).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

MINIMUM = "1.0000000000000001"
"""A bound that a binary float rounds to 1."""
EXACT_PLACES = (
    '[{"manifest": "processes/probe.yaml", "pointer": "/spec/steps/done/output", "variables": '
    '{"input": {"type": "object", "properties": {"n": {"type": "number", "minimum": '
    + MINIMUM
    + '}}, "required": ["n"]}, "steps": {}}, "requires": null, "form": "manifest-string"}]'
)


def dumps(value: Any) -> str:
    """JSON text with every decimal as it is written."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        members = cast("dict[str, Any]", value)
        return "{" + ", ".join(f"{json.dumps(k)}: {dumps(v)}" for k, v in members.items()) + "}"
    if isinstance(value, list):
        items = cast("list[object]", value)
        return "[" + ", ".join(dumps(v) for v in items) + "]"
    return json.dumps(value)


def admits(given: Any) -> object:
    """Whether the value has a member `n` of at least the schema's minimum of `n`, exactly."""
    schema: Any = given["schema"]
    value: Any = given["value"]
    bound: Decimal = schema["properties"]["n"]["minimum"]
    valid: bool = "n" in value and value["n"] >= bound
    diagnostics = (
        []
        if valid
        else [
            {
                "code": "PGS016",
                "severity": "error",
                "pointer": "/n",
                "message": f"Number is out of range: less than {bound}.",
            }
        ]
    )
    return {"valid": valid, "diagnostics": diagnostics}


def main() -> int:
    """Answer the requests of standard input."""
    mode = sys.argv[1]
    if mode == "wrap":
        return subprocess.call([sys.executable, __file__, *sys.argv[2:]])
    deaf = mode == "deaf" and not Path(sys.argv[2]).exists()
    if deaf:
        Path(sys.argv[2]).touch()
    for line in sys.stdin:
        request = json.loads(line, parse_float=Decimal)
        ident = request["id"]
        function = request["function"]
        if mode == "asleep" or (mode == "hang" and function == "validate"):
            continue
        if mode == "busy" and function == "validate":
            time.sleep(3600)
        if mode == "die":
            sys.stderr.write("the engine failed\n")
            return 3
        if mode == "shut":
            os.close(sys.stdin.fileno())
        if function == "describe":
            version = "9.9.9" if mode == "old" else "0.1.0"
            answer: object = {"id": ident, "result": {"engine": "processgrid", "version": version}}
        elif mode == "garbage":
            sys.stdout.write("not json\n")
            sys.stdout.flush()
            continue
        elif mode == "lost":
            answer = {"id": ident + 7, "result": None}
        elif mode == "exact" and function == "scopes":
            sys.stdout.write('{"id": ' + str(ident) + ', "result": ' + EXACT_PLACES + "}\n")
            sys.stdout.flush()
            continue
        elif mode == "exact" and function == "validate":
            answer = {"id": ident, "result": {"outcome": "valid", "diagnostics": []}}
        elif mode == "exact" and function == "admits":
            answer = {"id": ident, "result": admits(request["given"])}
        elif mode == "exact" and function == "evaluate":
            result = {"outcome": "value", "value": True, "type": {"type": "boolean"}}
            answer = {"id": ident, "result": result}
        elif function in ("validate", "scopes") and mode in ("hang", "busy", "deaf"):
            answer = {"id": ident, "result": []}
        elif function == "validate":
            answer = {"id": ident, "result": request.get("given")}
        elif function == "evaluate":
            answer = {"id": ident, "error": {"kind": "rejected", "message": "not a case"}}
        else:
            answer = {"id": ident, "error": {"kind": "request", "message": "unknown function"}}
        sys.stdout.write(dumps(answer) + "\n")
        sys.stdout.flush()
        if (deaf and function != "describe") or mode == "shut":
            time.sleep(3600)
    return 0


if __name__ == "__main__":
    sys.exit(main())
