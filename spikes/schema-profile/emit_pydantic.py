"""Emit JSON Schema 2020-12 from the Pydantic definitions of the shapes.

Usage: python emit_pydantic.py [OUTPUT-DIRECTORY]

Writes `<shape>.json` for every expressible shape and `inexpressible.json` for the rest,
in the canonical JSON form of the repository. The default output directory is
`corpus/pydantic` next to this file.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, cast

from pydantic import TypeAdapter

from canonical import write_json
from pydantic_shapes import SHAPES, Inexpressible

HERE = Path(__file__).resolve().parent


def emit(shape: object) -> dict[str, Any]:
    """The JSON Schema Pydantic generates for a type, in validation mode."""
    adapter: TypeAdapter[Any] = TypeAdapter(cast("Any", shape))
    return adapter.json_schema(mode="validation")


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else HERE / "corpus" / "pydantic"
    out.mkdir(parents=True, exist_ok=True)
    inexpressible: dict[str, str] = {}
    for name, shape in SHAPES.items():
        if isinstance(shape, Inexpressible):
            inexpressible[name] = shape.reason
            continue
        write_json(out / f"{name}.json", emit(shape))
    write_json(out / "inexpressible.json", inexpressible)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
