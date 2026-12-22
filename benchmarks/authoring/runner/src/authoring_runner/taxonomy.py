"""The failure taxonomy of a recorded run: what its diagnostics were, counted from the recordings.

Every count of a run's report about failures comes from here, so that it can be checked against
the recordings rather than taken on trust. The diagnostics counted are those the run recorded,
which are the verdicts of the checker that measured the run.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from .jsonvalue import DataError, JsonValue, as_list, as_object, as_str

LANGUAGES = ("cel", "jsonata", "jmespath")
TIERS = ("frontier", "small")

# Kinds of diagnostic, in the order of the tables.
KINDS: tuple[tuple[str, str], ...] = (
    ("yaml-expression", "YAML not readable: `: ` inside an unquoted expression (`PGV001`)"),
    ("yaml-template", "YAML not readable: `: ` in the text of an unquoted template (`PGV001`)"),
    ("yaml-other", "YAML not readable: another cause (`PGV001`)"),
    ("missing-file", "a required file not returned (`PGB001`)"),
    ("schema", "schema (`PGS…`)"),
    ("static", "another static rule (`PGV…`)"),
    ("assertion", "assertion (`PGB002`)"),
    ("unknown-variable", "expression: unknown variable (`PGX201`)"),
    ("unknown-field", "expression: unknown field (`PGX202`)"),
    ("expression-other", "expression: another syntax or type error (`PGX…`)"),
    ("wrong-value", "expression: a wrong value on a case (`PGB003`)"),
    ("case-error", "expression: an error or no value on a case (`PGB004`, `PGB005`)"),
    ("undecided", "not a mistake: the checker could not decide (`PGB007`)"),
    ("other", "another code"),
)
EXPRESSION_KINDS = frozenset(
    {"unknown-variable", "unknown-field", "expression-other", "wrong-value", "case-error"}
)

_LINE = re.compile(r"\bLine (\d+):")
# The value of a line: what follows a key or a list dash.
_VALUE = re.compile(r"^\s*(?:-\s+)?(?:[^\s#'\"\[{$][^:#]*?:\s+)?(.*)$")


class TaxonomyError(Exception):
    """The recordings cannot be read."""


def yaml_kind(message: str, files: dict[str, str], source: str) -> str:
    """Whether a YAML error sits on a line holding an unquoted expression that contains `: `."""
    match = _LINE.search(message)
    text = files.get(source)
    if match is None or text is None:
        return "yaml-other"
    lines = text.splitlines()
    number = int(match.group(1))
    if not 1 <= number <= len(lines):
        return "yaml-other"
    value = _VALUE.match(lines[number - 1])
    text_value = value.group(1) if value is not None else ""
    start = text_value.find("${")
    if start < 0 or text_value[:1] in ("'", '"'):
        return "yaml-other"
    if ": " in text_value[start:]:
        return "yaml-expression" if text_value.startswith("${") else "yaml-template"
    if ": " in text_value[:start]:
        return "yaml-template"
    return "yaml-other"


def kind_of(diagnostic: Mapping[str, object], files: dict[str, str]) -> str:
    """The kind of one recorded diagnostic."""
    code = str(diagnostic.get("code", ""))
    if code == "PGV001":
        return yaml_kind(
            str(diagnostic.get("message", "")), files, str(diagnostic.get("source", ""))
        )
    fixed = {
        "PGB001": "missing-file",
        "PGB002": "assertion",
        "PGB003": "wrong-value",
        "PGB004": "case-error",
        "PGB005": "case-error",
        "PGB007": "undecided",
        "PGX201": "unknown-variable",
        "PGX202": "unknown-field",
    }
    if code in fixed:
        return fixed[code]
    for prefix, kind in (("PGS", "schema"), ("PGV", "static"), ("PGX", "expression-other")):
        if code.startswith(prefix):
            return kind
    return "other"


@dataclass(frozen=True)
class Round:
    task: str
    model: str
    language: str
    tier: str
    number: int
    solved: bool
    returned_files: bool
    kinds: tuple[str, ...]


def _no_rounds() -> list[Round]:
    return []


@dataclass
class Cell:
    task: str
    model: str
    language: str
    tier: str
    rounds: list[Round] = field(default_factory=_no_rounds)

    @property
    def solved(self) -> bool:
        return any(r.solved for r in self.rounds)


def _round_number(path: Path) -> int:
    return int(path.stem.split("-", 1)[1])


def read_round(path: Path) -> Round:
    try:
        record = as_object(json.loads(path.read_text(encoding="utf-8")), str(path))
        check = as_object(record["check"], "check")
        extraction = as_object(record.get("extraction") or {}, "extraction")
        answer = as_object(extraction.get("files") or {}, "files")
        files = {name: as_str(text, name) for name, text in answer.items()}
        diagnostics = as_list(check.get("diagnostics", []), "diagnostics")
        kinds = tuple(kind_of(as_object(d, "diagnostic"), files) for d in diagnostics)
        return Round(
            task=str(record["task"]),
            model=str(record["model"]),
            language=str(record["language"]),
            tier=str(record["tier"]),
            number=_round_number(path),
            solved=bool(check["solved"]),
            returned_files=bool(files),
            kinds=kinds,
        )
    except (OSError, ValueError, KeyError, DataError) as error:
        raise TaxonomyError(f"{path}: cannot be read: {error}") from error


def _has_verdict(path: Path) -> bool:
    """Whether a round file holds a completed round: a stopped or failed call, or an answer the
    checker has not decided, holds no verdict to count."""
    try:
        record: JsonValue = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise TaxonomyError(f"{path}: cannot be read: {error}") from error
    return not isinstance(record, dict) or record.get("status", "ok") == "ok"


def read_cells(results: Path) -> list[Cell]:
    """Every cell of the run that made a call, with its completed rounds in order."""
    recordings = results / "recordings"
    if not recordings.is_dir():
        raise TaxonomyError(f"{recordings}: no recordings")
    cells: dict[tuple[str, str, str], Cell] = {}
    for path in sorted(
        recordings.glob("*/*/*/round-*.json"), key=lambda p: (p.parent, _round_number(p))
    ):
        if not _has_verdict(path):
            continue
        found = read_round(path)
        key = (found.task, found.model, found.language)
        cell = cells.setdefault(key, Cell(found.task, found.model, found.language, found.tier))
        cell.rounds.append(found)
    return list(cells.values())


def _row(label: str, values: Iterable[object]) -> str:
    return f"| {label} | " + " | ".join(str(v) for v in values) + " |"


def _header(first: str, columns: Iterable[str]) -> list[str]:
    names = list(columns)
    return [
        "| " + first + " | " + " | ".join(names) + " |",
        "| --- | " + " | ".join("---:" for _ in names) + " |",
    ]


def _count_by_language(rounds: Iterator[Round]) -> dict[str, Counter[str]]:
    counts: dict[str, Counter[str]] = {language: Counter() for language in LANGUAGES}
    for found in rounds:
        counts.setdefault(found.language, Counter()).update(found.kinds)
    return counts


def _table(out: TextIO, title: str, first: str, languages: list[str]) -> None:
    out.write(f"\n### {title}\n\n")
    for line in _header(first, (f"`{language}`" for language in languages)):
        out.write(line + "\n")


def _diagnostics(cells: list[Cell], languages: list[str], out: TextIO) -> None:
    every = _count_by_language(r for c in cells for r in c.rounds)
    first = _count_by_language(c.rounds[0] for c in cells)
    _table(out, "Diagnostics by kind, all rounds (first attempts in brackets)", "Kind", languages)
    for kind, label in KINDS:
        out.write(_row(label, (f"{every[g][kind]} ({first[g][kind]})" for g in languages)) + "\n")


def _first_attempts(cells: list[Cell], languages: list[str], out: TextIO) -> None:
    _table(out, "First attempts with an expression diagnostic", "Tier", languages)
    for tier in TIERS:
        values: list[str] = []
        for language in languages:
            rounds = [c.rounds[0] for c in cells if c.tier == tier and c.language == language]
            with_one = sum(1 for r in rounds if EXPRESSION_KINDS & set(r.kinds))
            values.append(f"{with_one} of {len(rounds)}")
        out.write(_row(tier, values) + "\n")


def _recovery(cells: list[Cell], languages: list[str], out: TextIO) -> None:
    title = "Cells solved in a correction round, of those whose first attempt failed"
    _table(out, title, "Tier", languages)
    for tier in TIERS:
        values: list[str] = []
        for language in languages:
            failed = [
                c
                for c in cells
                if c.tier == tier and c.language == language and not c.rounds[0].solved
            ]
            values.append(f"{sum(1 for c in failed if c.solved)} of {len(failed)}")
        out.write(_row(tier, values) + "\n")


def _unsolved(cells: list[Cell], languages: list[str], out: TextIO) -> None:
    _table(
        out, "Unsolved cells that made a call, by the kinds of their last round", "Kind", languages
    )
    unsolved = [c for c in cells if not c.solved]
    last = {g: [c.rounds[-1] for c in unsolved if c.language == g] for g in languages}
    out.write(
        _row(
            "no file returned", (sum(1 for r in last[g] if not r.returned_files) for g in languages)
        )
        + "\n"
    )
    for kind, label in KINDS:
        out.write(
            _row(label, (sum(1 for r in last[g] if kind in r.kinds) for g in languages)) + "\n"
        )
    out.write(_row("**unsolved cells**", (len(last[g]) for g in languages)) + "\n")
    out.write("\nA cell can fall under several kinds.\n")


def write_taxonomy(results: Path, out: TextIO) -> None:
    """Write the failure tables of the run in ``results`` as Markdown."""
    cells = read_cells(results)
    languages = [language for language in LANGUAGES if any(c.language == language for c in cells)]
    rounds = sum(len(c.rounds) for c in cells)
    out.write(f"Counted from {rounds} recorded rounds of {len(cells)} cells that made a call.\n")
    _diagnostics(cells, languages, out)
    _first_attempts(cells, languages, out)
    _recovery(cells, languages, out)
    _unsolved(cells, languages, out)
