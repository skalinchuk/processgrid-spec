"""The verdicts of another backend on a recorded run, beside the verdicts the run recorded.

``authoring-run compare`` re-checks every recorded answer of the cells of the languages a backend
serves, with that backend, and scores each cell as ``rescore`` would. It changes nothing in the
run: the comparison is an informative file of its own. A correction round depends on the
diagnostics the model was shown, so a verdict of another backend on a recorded conversation is
not what a run with that backend would have measured; it says where the two checkers disagree on
the same answers.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .answers import extract_files
from .checking import CheckFunction, run_check
from .evidence import RunSpec, recorded_answers
from .jsonvalue import DataError, JsonObject, JsonValue, as_list, as_object, read_json
from .loop import PENDING, task_dir_of
from .model import ModelResponse
from .recording import Cell, Recorder
from .scoring import CellScore, RoundScore, score_run
from .tasks import task_directories

FORMAT = 1
VERDICT = ("solved_first", "solved", "rounds_used")


class CompareError(RuntimeError):
    """A run that cannot be compared: nothing to compare, or its files cannot be read."""


def _key(row: JsonObject) -> tuple[str, str, str]:
    return (str(row.get("task")), str(row.get("model")), str(row.get("language")))


def _codes(diagnostics: Sequence[JsonValue]) -> list[JsonValue]:
    """The codes of diagnostics, each once, in the order first reported."""
    seen: list[JsonValue] = []
    for item in diagnostics:
        code = item.get("code") if isinstance(item, dict) else None
        if isinstance(code, str) and code not in seen:
            seen.append(code)
    return seen


def _shown(key: tuple[str, str, str]) -> str:
    return "/".join(key)


def _verdict_problem(row: JsonObject) -> str | None:
    """What is wrong with the recorded verdict of a row, or None."""
    for name in ("solved_first", "solved"):
        if not isinstance(row.get(name), bool):
            return f"{name} is {row.get(name)!r}, not a boolean"
    used = row.get("rounds_used")
    if isinstance(used, bool) or not isinstance(used, int) or used < 0:
        return f"rounds_used is {used!r}, not a count of rounds"
    return None


def recorded_verdicts(
    path: Path,
    rows: Sequence[JsonValue],
    plan: Sequence[Cell],
    expected: Sequence[Cell],
) -> dict[tuple[str, str, str], JsonObject]:
    """The recorded verdict of every cell, from the ``cells`` of a run's ``scores.json``.

    Raises ``CompareError``, naming the row or the cell, unless the table is not empty, every
    row is a cell of the run's plan given once, with a well-typed verdict (``solved_first`` and
    ``solved`` booleans, ``rounds_used`` a count), and every cell of ``expected`` has its row.
    """
    if not rows:
        raise CompareError(f"{path}: the table of cells is empty: the run recorded no verdict")
    planned = {(c.task_id, c.model, c.language) for c in plan}
    found: dict[tuple[str, str, str], JsonObject] = {}
    for index, item in enumerate(rows):
        where = f"{path}: cells[{index}]"
        if not isinstance(item, dict):
            raise CompareError(f"{where} is not an object")
        names = [item.get(name) for name in ("task", "model", "language")]
        if not all(isinstance(name, str) for name in names):
            raise CompareError(f"{where} names no task, model and language")
        key = (str(names[0]), str(names[1]), str(names[2]))
        if key not in planned:
            raise CompareError(f"{where}: {_shown(key)} is not a cell of the run's plan")
        if key in found:
            raise CompareError(f"{where}: {_shown(key)} has more than one recorded verdict")
        problem = _verdict_problem(item)
        if problem is not None:
            raise CompareError(
                f"{where}: the recorded verdict of {_shown(key)} is malformed: {problem}"
            )
        found[key] = item
    missing = [
        _shown(k) for k in ((c.task_id, c.model, c.language) for c in expected) if k not in found
    ]
    if missing:
        raise CompareError(
            f"{path}: {len(missing)} cells have no recorded verdict: {', '.join(missing)}"
        )
    return found


def _pending(recorder: Recorder, cell: Cell, index: int) -> bool:
    """Whether the round after the completed ones holds an answer the run left without a
    verdict: unscored, or undecided by the checker that measured it."""
    path = recorder.round_path(cell, index)
    if not path.is_file():
        return False
    return as_object(read_json(path), path.name).get("status") in PENDING


def _recheck(
    directories: dict[str, Path],
    check: CheckFunction,
    recorder: Recorder,
    cell: Cell,
    answers: Sequence[ModelResponse],
) -> tuple[tuple[RoundScore, ...], list[JsonValue], bool]:
    """Check the recorded answers of a cell again: the scores of its rounds, each round beside
    its recorded verdict, and whether an answer of the cell has no verdict."""
    kept: list[RoundScore] = []
    rounds: list[JsonValue] = []
    recorded_rounds = recorder.completed_rounds(cell)
    undecided = _pending(recorder, cell, len(recorded_rounds))
    task_dir = task_dir_of(directories, cell)
    for index, answer in enumerate(answers):
        files = extract_files(answer.text).files
        outcome = run_check(check, task_dir, cell.language, files)
        undecided = undecided or outcome.undecided
        kept.append(RoundScore(outcome.solved, answer.input_tokens, answer.output_tokens))
        before = recorded_rounds[index].get("check") if index < len(recorded_rounds) else None
        found: JsonObject = {
            "round": index,
            "recorded": before.get("solved") is True if isinstance(before, dict) else None,
            "backend": None if outcome.undecided else outcome.solved,
            "codes": _codes(outcome.diagnostics),
        }
        if outcome.undecided:
            found["undecided"] = True
        rounds.append(found)
    return tuple(kept), rounds, undecided


def compare_run(
    bench: Path,
    check: CheckFunction,
    recorder: Recorder,
    *,
    checker: JsonObject,
    languages: Sequence[str],
) -> JsonObject:
    """Compare the verdicts of ``check`` with those recorded, cell by cell, for ``languages``.

    Raises ``CompareError``, before anything is checked, when the run has no cell in those
    languages or its recorded scores do not give exactly one well-typed verdict for each of its
    cells (``recorded_verdicts``).
    A cell with an answer that has no verdict, because the run left it undecided or unscored or
    because ``check`` cannot decide it now, is marked ``undecided`` and counted apart: it is
    neither the same nor different.
    """
    run = recorder.read_run()
    if run is None:
        raise CompareError(f"{recorder.root}: no run.json")
    scores_path = recorder.root / "scores.json"
    try:
        spec = RunSpec.from_json(run)
        recorded_rows = as_list(as_object(read_json(scores_path), "scores").get("cells"), "cells")
    except (OSError, ValueError, DataError) as error:
        raise CompareError(f"{recorder.root}: {error}") from error
    cells = [c for c in spec.plan if c.language in languages]
    if not cells:
        raise CompareError(
            f"{recorder.root}: the run has no cell in {', '.join(languages) or 'no language'}"
        )
    recorded = recorded_verdicts(scores_path, recorded_rows, spec.plan, cells)
    answers = recorded_answers(spec, recorder)
    directories = task_directories(bench, spec.task_set)
    scored: list[CellScore] = []
    rounds: dict[Cell, list[JsonValue]] = {}
    undecided: set[Cell] = set()
    for cell in cells:
        kept, rounds[cell], open_cell = _recheck(directories, check, recorder, cell, answers[cell])
        if open_cell:
            undecided.add(cell)
        scored.append(CellScore(cell, kept))
    scores = score_run(
        scored,
        prices=spec.prices,
        tiers=spec.tiers,
        languages=list(languages),
        correction_rounds=spec.correction_rounds,
        status=spec.status,
    )
    rows: list[JsonValue] = []
    differ = 0
    decided: list[JsonObject] = []
    for cell, row in zip(cells, as_list(scores.get("cells"), "cells"), strict=True):
        mine = as_object(row, "cell")
        theirs = recorded[_key(mine)]
        entry: JsonObject = {
            "task": cell.task_id,
            "model": cell.model,
            "language": cell.language,
            "recorded": {k: theirs.get(k) for k in VERDICT},
        }
        if cell in undecided:
            # An answer without a verdict, on either side, is left out of the comparison.
            entry.update(backend=None, same=None, undecided=True, rounds=rounds.get(cell, []))
            rows.append(entry)
            continue
        same = all(mine.get(k) == theirs.get(k) for k in VERDICT)
        differ += not same
        entry.update(backend={k: mine.get(k) for k in VERDICT}, same=same)
        if not same:
            entry["rounds"] = rounds.get(cell, [])
        rows.append(entry)
        decided.append(entry)
    counts: JsonObject = {
        "cells": len(rows),
        "same": len(decided) - differ,
        "differ": differ,
        "undecided": len(rows) - len(decided),
    }
    for name in ("solved", "solved_first"):
        counts[name] = {
            side: sum(1 for r in decided if as_object(r[side], side).get(name) is True)
            for side in ("recorded", "backend")
        }
    return {
        "format": FORMAT,
        "run": recorder.root.name,
        "checker": checker,
        "languages": list(languages),
        "note": (
            "Informative. The recorded answers of the run, checked again with another backend; "
            "the run's scores.json is unchanged and stands for the checker that measured it."
        ),
        "summary": counts,
        "by_language": scores.get("by_language"),
        "cells": rows,
    }
