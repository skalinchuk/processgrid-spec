"""A stand-in for the engine's command, speaking the protocol of JSON lines in one of several ways.

    python fake_engine.py MODE

`MODE` is `serve` (answers as the protocol says: `validate` echoes its `given`, `evaluate` is
rejected, any other function is not a request), `old` (reports another version), `die` (ends
without an answer), `garbage` (answers what is not JSON after describing itself), `lost`
(answers another request after describing itself), `hang` (serves, but never answers `validate`)
or `asleep` (never answers at all, not even `describe`).
"""

from __future__ import annotations

import json
import sys


def main() -> int:
    """Answer the requests of standard input."""
    mode = sys.argv[1]
    for line in sys.stdin:
        request = json.loads(line)
        ident = request["id"]
        function = request["function"]
        if mode == "asleep" or (mode == "hang" and function == "validate"):
            continue
        if mode == "die":
            sys.stderr.write("the engine failed\n")
            return 3
        if function == "describe":
            version = "9.9.9" if mode == "old" else "0.1.0"
            answer: object = {"id": ident, "result": {"engine": "processgrid", "version": version}}
        elif mode == "garbage":
            sys.stdout.write("not json\n")
            sys.stdout.flush()
            continue
        elif mode == "lost":
            answer = {"id": ident + 7, "result": None}
        elif function in ("validate", "scopes") and mode == "hang":
            answer = {"id": ident, "result": []}
        elif function == "validate":
            answer = {"id": ident, "result": request.get("given")}
        elif function == "evaluate":
            answer = {"id": ident, "error": {"kind": "rejected", "message": "not a case"}}
        else:
            answer = {"id": ident, "error": {"kind": "request", "message": "unknown function"}}
        sys.stdout.write(json.dumps(answer) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
