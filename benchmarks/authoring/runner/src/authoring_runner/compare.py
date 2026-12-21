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
from .recording import Cell, Recorder
from .scoring import CellScore, RoundScore, score_run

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


def compare_run(
    bench: Path,
    check: CheckFunction,
    recorder: Recorder,
    *,
    checker: JsonObject,
    languages: Sequence[str],
) -> JsonObject:
    """Compare the verdicts of ``check`` with those recorded, cell by cell, for ``languages``.

    Raises ``CompareError`` when the run has no recorded scores or no cell in those languages.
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
    recorded = {_key(as_object(r, "cell")): as_object(r, "cell") for r in recorded_rows}
    cells = [c for c in spec.plan if c.language in languages]
    if not cells:
        raise CompareError(
            f"{recorder.root}: the run has no cell in {', '.join(languages) or 'no language'}"
        )
    answers = recorded_answers(spec, recorder)
    scored: list[CellScore] = []
    rounds: dict[Cell, list[JsonValue]] = {}
    for cell in cells:
        kept: list[RoundScore] = []
        recorded_rounds = recorder.completed_rounds(cell)
        for index, answer in enumerate(answers[cell]):
            task_dir = bench / "tasks" / cell.family / cell.task_id
            files = extract_files(answer.text).files
            outcome = run_check(check, task_dir, cell.language, files)
            kept.append(RoundScore(outcome.solved, answer.input_tokens, answer.output_tokens))
            before = recorded_rounds[index].get("check") if index < len(recorded_rounds) else None
            before_solved = before.get("solved") is True if isinstance(before, dict) else None
            rounds.setdefault(cell, []).append(
                {
                    "round": index,
                    "recorded": before_solved,
                    "backend": outcome.solved,
                    "codes": _codes(outcome.diagnostics),
                }
            )
        scored.append(CellScore(cell, tuple(kept)))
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
    for cell, row in zip(cells, as_list(scores.get("cells"), "cells"), strict=True):
        mine = as_object(row, "cell")
        theirs = recorded.get(_key(mine), {})
        same = all(mine.get(k) == theirs.get(k) for k in VERDICT)
        differ += not same
        entry: JsonObject = {
            "task": cell.task_id,
            "model": cell.model,
            "language": cell.language,
            "recorded": {k: theirs.get(k) for k in VERDICT},
            "backend": {k: mine.get(k) for k in VERDICT},
            "same": same,
        }
        if not same:
            entry["rounds"] = rounds.get(cell, [])
        rows.append(entry)
    counts: JsonObject = {"cells": len(rows), "same": len(rows) - differ, "differ": differ}
    for name in ("solved", "solved_first"):
        counts[name] = {
            side: sum(
                1 for r in rows if as_object(as_object(r, "row")[side], side).get(name) is True
            )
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
