"""Assignability of two schemas of the type profile, decided by the specification's prototype.

`profiles/assignability.md` defines the relation by an algorithm whose prototype lives in
`spikes/schema-profile/assignable.py` of the specification, with its own environment. As schema
validity is decided by `pgspec validate`, assignability is decided by that prototype in its
environment: the pairs of one check are sent to it at once, and its verdicts read back. The
checker does not implement the algorithm itself, so that its answers are the prototype's.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from authoring_checker.jsondata import Json
from authoring_checker.spec import SpecError

SPIKE = "spikes/schema-profile"

# Run in the prototype's environment: read the pairs, answer one verdict for each. Numbers are
# read with every digit they are written with, as the prototype requires.
_DRIVER = """
import json, sys
sys.path.insert(0, sys.argv[1])
from assignable import is_assignable
from canonical import loads
out = []
for source, target in loads(sys.stdin.read()):
    v = is_assignable(source, target)
    out.append({"assignable": v.assignable, "source": v.source_pointer,
                "target": v.target_pointer, "reason": v.reason})
sys.stdout.write(json.dumps(out))
"""


@dataclass(frozen=True)
class Verdict:
    """The answer for one pair: assignable, or where and why not."""

    assignable: bool
    source_pointer: str = ""
    target_pointer: str = ""
    reason: str = ""


_CACHE: dict[tuple[str, str], Verdict] = {}


def _key(schema: Json) -> str:
    return json.dumps(schema, sort_keys=True, ensure_ascii=False)


def decide(root: Path, pairs: Sequence[tuple[Json, Json]]) -> list[Verdict]:
    """The verdict for each pair (source, target), in order."""
    keys = [(_key(s), _key(t)) for s, t in pairs]
    unknown = sorted({k for k in keys if k not in _CACHE})
    if unknown:
        for key, verdict in zip(unknown, _run(root, unknown), strict=True):
            _CACHE[key] = verdict
    return [_CACHE[k] for k in keys]


def _run(root: Path, pairs: list[tuple[str, str]]) -> list[Verdict]:
    spike = root / SPIKE
    command = [
        "uv",
        "run",
        "--quiet",
        "--locked",
        "--project",
        str(spike),
        "python",
        "-I",
        "-c",
        _DRIVER,
        str(spike),
    ]
    payload = "[" + ",".join(f"[{s},{t}]" for s, t in pairs) + "]"
    completed = subprocess.run(  # noqa: S603 - a fixed command of the specification
        command, input=payload, capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        raise SpecError(
            f"the assignability prototype failed ({completed.returncode}): {completed.stderr}"
        )
    answers = cast("list[dict[str, Json]]", json.loads(completed.stdout))
    return [
        Verdict(bool(a["assignable"]), str(a["source"]), str(a["target"]), str(a["reason"]))
        for a in answers
    ]
