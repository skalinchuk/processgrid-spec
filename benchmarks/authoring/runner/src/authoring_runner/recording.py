"""The results directory of a run: what was planned, every call, the log and the scores.

Layout::

    run.json                                         configuration, plan, status
    run.log                                          one line per event
    scores.json                                      the numbers of the run
    recordings/<task>/<model>/<language>/round-<n>.json

A round file records one call: the conversation sent, the request body, the response body,
the answer, the billed tokens and the cost, the extracted files and the checker's verdict. A
call the spend cap or an error kept from completing leaves a round file with the status
``stopped`` or ``error``.

Every value is redacted before it is serialised: each string, object keys included, is passed
through the secrets, so JSON escaping cannot hide a key from the search. The serialised text and
its decoded strings are then checked once more, and a file or log line that would still hold a
key is not written at all.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .jsonvalue import JsonObject, JsonValue, as_bool, as_object, as_str, dumps, read_json
from .providers import Secrets

FORMAT = 1


@dataclass(frozen=True)
class Cell:
    """One task given to one model in one language."""

    task_id: str
    family: str
    expressions: bool
    model: str
    tier: str
    language: str
    inexpressible: bool

    def to_json(self) -> JsonObject:
        """The cell as JSON data."""
        return {
            "task": self.task_id,
            "family": self.family,
            "expressions": self.expressions,
            "model": self.model,
            "tier": self.tier,
            "language": self.language,
            "inexpressible": self.inexpressible,
        }

    @staticmethod
    def from_json(value: JsonValue) -> Cell:
        """Read a cell written by ``to_json``."""
        data = as_object(value, "plan[]")
        return Cell(
            task_id=as_str(data.get("task"), "task"),
            family=as_str(data.get("family"), "family"),
            expressions=as_bool(data.get("expressions"), "expressions"),
            model=as_str(data.get("model"), "model"),
            tier=as_str(data.get("tier"), "tier"),
            language=as_str(data.get("language"), "language"),
            inexpressible=as_bool(data.get("inexpressible"), "inexpressible"),
        )


class SecretLeakError(RuntimeError):
    """A record that would hold a secret despite the redaction; it is not written."""


def _strings(value: JsonValue) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)


class Recorder:
    """Writes and reads the results directory of one run."""

    def __init__(
        self,
        root: Path,
        secrets: Secrets,
        stream: TextIO | None = None,
        clock: Callable[[], str] | None = None,
    ) -> None:
        self.root = root
        self.secrets = secrets
        self.stream = stream if stream is not None else sys.stderr
        self.clock = clock

    def serialise(self, value: JsonValue, what: str) -> str:
        """``value`` redacted and serialised, after checking that the text and its decoded
        strings hold no secret. Raises ``SecretLeakError`` otherwise."""
        text = dumps(self.secrets.redact_value(value))
        decoded: JsonValue = json.loads(text)
        if self.secrets.leaks(text) or any(self.secrets.leaks(s) for s in _strings(decoded)):
            raise SecretLeakError(f"{what}: a secret survived the redaction; nothing was written")
        return text

    def _write(self, path: Path, value: JsonValue) -> None:
        text = self.serialise(value, path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written aside and renamed: a crash leaves the old file or the new one, never a part.
        partial = path.with_name(f".{path.name}.partial")
        with partial.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        partial.replace(path)

    def log(self, line: str) -> None:
        """Append an event to the log and show it."""
        stamp = f"{self.clock()} " if self.clock else ""
        text = self.secrets.redact(f"{stamp}{line}")
        if self.secrets.leaks(text):
            raise SecretLeakError("run.log: a secret survived the redaction; nothing was written")
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "run.log").open("a", encoding="utf-8") as log:
            log.write(text + "\n")
        self.stream.write(text + "\n")

    def cell_dir(self, cell: Cell) -> Path:
        """Where the rounds of a cell are recorded."""
        return self.root / "recordings" / cell.task_id / cell.model / cell.language

    def round_path(self, cell: Cell, round_index: int) -> Path:
        """The file of one round of a cell."""
        return self.cell_dir(cell) / f"round-{round_index}.json"

    def write_round(self, cell: Cell, round_index: int, record: JsonObject) -> None:
        """Record one round."""
        self._write(
            self.round_path(cell, round_index),
            {"format": FORMAT, **cell.to_json(), "round": round_index, **record},
        )

    def completed_rounds(self, cell: Cell) -> list[JsonObject]:
        """The rounds of a cell that completed, from round 0 up to the first that did not."""
        rounds: list[JsonObject] = []
        while True:
            path = self.round_path(cell, len(rounds))
            if not path.is_file():
                return rounds
            record = as_object(read_json(path), path.name)
            if record.get("status") != "ok":
                return rounds
            rounds.append(record)

    def run_path(self) -> Path:
        """The record of the run."""
        return self.root / "run.json"

    def read_run(self) -> JsonObject | None:
        """The record of the run, if there is one."""
        path = self.run_path()
        return as_object(read_json(path), "run.json") if path.is_file() else None

    def write_run(self, record: JsonObject) -> None:
        """Record the run."""
        self._write(self.run_path(), {"format": FORMAT, **record})

    def write_scores(self, scores: JsonObject, name: str = "scores.json") -> Path:
        """Write the scores of the run."""
        path = self.root / name
        self._write(path, scores)
        return path
