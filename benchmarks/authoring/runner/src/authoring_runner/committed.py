"""The committed runs: the index that lists them, and the check that each one still holds.

The results directory of the benchmark holds one directory per committed run and an index,
``runs.json``, that names every one of them, the current baseline if there is one, and every
directory that is not a run::

    {
      "format": 1,
      "runs": ["2026-11-30-pilot", "2026-11-30"],
      "baseline": null,
      "not_runs": {"eligibility": "why this directory is not a run"}
    }

A run is found through the index, never through the files it holds: a run that loses a file
is then reported missing that file instead of dropping out of the check unseen.

Each run is checked three ways. Its recordings must agree with their response bodies, read by
the current runner, which needs no checker. It must re-score exactly when replayed at the tree
of the repository it was measured at (``provenance.json``), with the checker of that tree, so a
later change of the checker leaves it standing for what it measured. The baseline, if the index
names one, must also re-score exactly with the current checker: it is the run whose numbers the
repository stands behind now.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from .jsonvalue import DataError, as_int, as_list, as_object, as_str, read_json
from .provenance import AT_START, PROVENANCE, Provenance
from .spend import LEDGER

INDEX = "runs.json"
FORMAT = 1
REQUIRED_FILES = ("config.yaml", "run.json", "scores.json", PROVENANCE)
"""The files every committed run holds, beside its non-empty ``recordings`` directory."""


@dataclass(frozen=True)
class Index:
    """The committed runs, and the directories beside them that are not runs."""

    runs: tuple[str, ...]
    baseline: str | None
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
        unknown = sorted(set(data) - {"format", "runs", "baseline", "not_runs"})
        if unknown:
            raise DataError(f"{INDEX}: unknown members {', '.join(unknown)}")
        runs = tuple(as_str(r, "runs[]") for r in as_list(data.get("runs"), "runs"))
        if "baseline" not in data:
            raise DataError(f"{INDEX}: baseline is missing; null names no baseline")
        baseline = data["baseline"]
        if baseline is not None:
            baseline = as_str(baseline, "baseline")
        not_runs = as_object(data.get("not_runs", {}), "not_runs")
        for name, reason in not_runs.items():
            as_str(reason, f"not_runs.{name}")
        return Index(runs, baseline, tuple(not_runs))


def index_problems(results: Path, index: Index) -> list[str]:
    """Where the directories under ``results`` and the index disagree, or a run is incomplete."""
    problems: list[str] = []
    if not index.runs:
        problems.append(f"{INDEX} lists no run")
    for name in sorted({n for n in index.runs if index.runs.count(n) > 1}):
        problems.append(f"{INDEX} lists {name} more than once")
    for name in sorted(set(index.runs) & set(index.not_runs)):
        problems.append(f"{INDEX} lists {name} both as a run and as not a run")
    if index.baseline is not None and index.baseline not in index.runs:
        problems.append(f"{INDEX} names {index.baseline} as the baseline but not as a run")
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

type Replay = Callable[[Path, str], bool]
"""Re-scores one committed run at a tree, writes what it found, and says whether it holds."""


@dataclass(frozen=True)
class Checks:
    """The checks of a committed run."""

    audit: RunCheck
    """Its recordings agree with their response bodies (the current runner, no checker)."""
    replay: Replay
    """It re-scores exactly at the tree it was measured at."""
    rescore_here: RunCheck
    """It re-scores exactly at the current revision: for the baseline only."""
    not_replayed: Mapping[str, str] = field(default_factory=dict[str, str])
    """Why a run that failed ``replay`` was not re-scored at all, by its name; filled by the
    replay. A run named here was not replayed, so the verdict never says it differs."""
    not_rescored: Mapping[str, str] = field(default_factory=dict[str, str])
    """Why the baseline was not re-scored at the current revision, by its name; filled by
    ``rescore_here`` when the current checker cannot be used."""


def _provenance(results: Path, index: Index, problems: list[str]) -> dict[str, Provenance]:
    """The provenance of every listed run that has one; adds a problem for any unreadable."""
    provenance: dict[str, Provenance] = {}
    for name in index.runs:
        if (results / name / PROVENANCE).is_file():
            try:
                provenance[name] = Provenance.read(results / name)
            except DataError as error:
                problems.append(f"{name}/{error}")
                continue
            # A run that recorded its tree when it started was measured with the spend ledger;
            # the runs before both have neither.
            if provenance[name].recorded == AT_START and not (results / name / LEDGER).is_file():
                problems.append(f"{name}/{LEDGER} is missing")
    return provenance


def check_committed(results: Path, checks: Checks, out: TextIO) -> bool:
    """Check the index and every run it lists; the last line written is the verdict."""
    try:
        index = Index.read(results)
    except DataError as error:
        out.write(f"committed runs: {error}\n")
        return False
    problems = index_problems(results, index)
    provenance = _provenance(results, index, problems)
    for problem in problems:
        out.write(f"committed runs: {problem}\n")
    if problems:
        out.write(f"committed runs: {len(problems)} problems with the index or the runs\n")
        return False
    failed: list[str] = []
    for name in index.runs:
        run = results / name
        out.write(f"--> {name}: recordings, then a replay at tree {provenance[name].tree}\n")
        if not checks.audit(run) or not checks.replay(run, provenance[name].tree):
            why = checks.not_replayed.get(name)
            failed.append(f"{name} (not replayed: {why})" if why else name)
    trees = len({p.tree for p in provenance.values()})
    replayed = f"{len(index.runs)} runs replayed at their own trees ({trees} trees)"
    if index.baseline is None:
        baseline = "no baseline named, none re-scored at this revision"
    else:
        out.write(f"--> {index.baseline}: the baseline, re-scored at this revision\n")
        if checks.rescore_here(results / index.baseline):
            baseline = f"baseline {index.baseline} re-scored exactly at this revision"
        elif index.baseline in checks.not_rescored:
            why = checks.not_rescored[index.baseline]
            baseline = f"baseline {index.baseline} not re-scored at this revision: {why}"
            failed.append(f"{index.baseline} (as the baseline, not re-scored)")
        else:
            baseline = f"baseline {index.baseline} differs at this revision"
            failed.append(f"{index.baseline} (as the baseline)")
    if failed:
        out.write(f"committed runs: {len(failed)} failed: {', '.join(failed)}; {baseline}\n")
        return False
    out.write(f"committed runs: {replayed}; {baseline}\n")
    return True
