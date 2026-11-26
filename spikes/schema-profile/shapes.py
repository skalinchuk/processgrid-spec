"""The shape identifiers of `shapes.md`, read from its table."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
EMITTERS = ("pydantic", "zod", "typebox")

_ROW = re.compile(r"^\| `([a-z0-9-]+)` \|")


def shape_ids() -> list[str]:
    """The identifiers of the shapes, in the order of the table."""
    text = (HERE / "shapes.md").read_text(encoding="utf-8")
    return [m.group(1) for line in text.splitlines() if (m := _ROW.match(line))]
