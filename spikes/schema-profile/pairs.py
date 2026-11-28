"""The assignability pairs of `pairs/*.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from canonical import load_yaml_text

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Pair:
    file: str
    name: str
    source: object
    target: object
    expected: bool
    conservative: bool
    note: str

    @property
    def id(self) -> str:
        return f"{self.file}:{self.name}"


def load_pairs() -> list[Pair]:
    found: list[Pair] = []
    for path in sorted((HERE / "pairs").glob("*.yaml")):
        # Numbers are read exactly: a bound written with 29 decimal places keeps them all.
        entries = cast("list[dict[str, Any]]", load_yaml_text(path.read_text(encoding="utf-8")))
        for entry in entries:
            found.append(
                Pair(
                    path.stem,
                    entry["name"],
                    entry["source"],
                    entry["target"],
                    bool(entry["expected"]),
                    bool(entry.get("conservative", False)),
                    str(entry.get("note", "")),
                )
            )
    return found
