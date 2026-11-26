"""Reading and writing JSON in the canonical form the repository enforces."""

from __future__ import annotations

import json
from pathlib import Path


def dumps(value: object) -> str:
    """Serialise to canonical JSON: two-space indent, literal non-ASCII, final newline."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_json(path: Path, value: object) -> None:
    """Write a value as a canonical JSON file."""
    path.write_text(dumps(value), encoding="utf-8")


def load_json(path: Path) -> object:
    """Load a JSON file. Numbers become int or float; emitters write floats in their shortest
    round-trip form, so `Decimal(repr(x))` recovers the number as written."""
    return json.loads(path.read_text(encoding="utf-8"))
