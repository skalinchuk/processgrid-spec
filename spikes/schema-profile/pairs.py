"""The assignability pairs of `pairs/*.yaml`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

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
        entries = cast("list[dict[str, Any]]", yaml.safe_load(path.read_text(encoding="utf-8")))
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
