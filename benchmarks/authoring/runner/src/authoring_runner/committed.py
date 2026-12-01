"""The committed runs: the index that lists them, and the check that each one still holds.

The results directory of the benchmark holds one directory per committed run and an index,
``runs.json``, that names every one of them and every directory that is not a run::

    {
      "format": 1,
      "runs": ["2026-11-30-pilot", "2026-11-30"],
      "not_runs": {"eligibility": "why this directory is not a run"}
    }

A run is found through the index, never through the files it holds: a run that loses a file
is then reported missing that file instead of dropping out of the check unseen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .jsonvalue import DataError, as_int, as_list, as_object, as_str, read_json

INDEX = "runs.json"
FORMAT = 1
REQUIRED_FILES = ("config.yaml", "run.json", "scores.json")
"""The files every committed run holds, beside its non-empty ``recordings`` directory."""


@dataclass(frozen=True)
class Index:
    """The committed runs, and the directories beside them that are not runs."""

    runs: tuple[str, ...]
    not_runs: tuple[str, ...]

    @staticmethod
    def read(results: Path) -> Index:
        """Read the index of a results directory; raises ``DataError``."""
        path = results / INDEX
        if not path.is_file():
            raise DataError(f"{INDEX} is missing")
        try:
            data = as_object(read_json(path), INDEX)
        except (OSError, ValueError) as error:
            raise DataError(f"{INDEX}: {error}") from error
        if as_int(data.get("format"), "format") != FORMAT:
            raise DataError(f"{INDEX}: format {data.get('format')} is not {FORMAT}")
        unknown = sorted(set(data) - {"format", "runs", "not_runs"})
        if unknown:
            raise DataError(f"{INDEX}: unknown members {', '.join(unknown)}")
        runs = tuple(as_str(r, "runs[]") for r in as_list(data.get("runs"), "runs"))
        not_runs = as_object(data.get("not_runs", {}), "not_runs")
        for name, reason in not_runs.items():
            as_str(reason, f"not_runs.{name}")
        return Index(runs, tuple(not_runs))


def index_problems(results: Path, index: Index) -> list[str]:
    """Where the directories under ``results`` and the index disagree, or a run is incomplete."""
    problems: list[str] = []
    if not index.runs:
        problems.append(f"{INDEX} lists no run")
    for name in sorted({n for n in index.runs if index.runs.count(n) > 1}):
        problems.append(f"{INDEX} lists {name} more than once")
    for name in sorted(set(index.runs) & set(index.not_runs)):
        problems.append(f"{INDEX} lists {name} both as a run and as not a run")
    present = {p.name for p in results.iterdir() if p.is_dir()}
    listed = set(index.runs) | set(index.not_runs)
    for name in sorted(present - listed):
        problems.append(f"{name}/ is not listed in {INDEX}")
    for name in sorted(listed - present):
        problems.append(f"{name}/ is listed in {INDEX} but missing")
    for name in index.runs:
        run = results / name
        if not run.is_dir():
            continue
        for file in REQUIRED_FILES:
            if not (run / file).is_file():
                problems.append(f"{name}/{file} is missing")
        recordings = run / "recordings"
        if not recordings.is_dir() or not any(recordings.rglob("round-*.json")):
            problems.append(f"{name}/recordings/ is missing or holds no round")
    return problems


type RunCheck = Callable[[Path], bool]
"""Checks one committed run, writes what it found, and says whether it holds."""


def check_committed(results: Path, check_run: RunCheck, out: TextIO) -> bool:
    """Check the index and every run it lists; the last line written is the verdict."""
    try:
        index = Index.read(results)
    except DataError as error:
        out.write(f"committed runs: {error}\n")
        return False
    problems = index_problems(results, index)
    for problem in problems:
        out.write(f"committed runs: {problem}\n")
    if problems:
        out.write(f"committed runs: {len(problems)} problems with the index or the runs\n")
        return False
    failed = [name for name in index.runs if not check_run(results / name)]
    if failed:
        out.write(f"committed runs: {len(failed)} of {len(index.runs)} fail: {', '.join(failed)}\n")
        return False
    out.write(f"committed runs: {len(index.runs)} re-scored exactly\n")
    return True
