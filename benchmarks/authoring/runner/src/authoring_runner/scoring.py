"""The numbers of a run, from the verdicts and the billed tokens of its rounds.

The same function scores a live run and a re-scoring, so the two can only differ where the
checker's verdicts differ.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .config import Price
from .jsonvalue import JsonObject, JsonValue
from .recording import Cell

DIGITS = 6


@dataclass(frozen=True)
class RoundScore:
    """What one round contributes: the verdict and the billed tokens."""

    solved: bool
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class CellScore:
    """The completed rounds of a cell, in order."""

    cell: Cell
    rounds: tuple[RoundScore, ...]


def _share(count: int, total: int) -> float | None:
    return None if total == 0 else round(count / total, DIGITS)


def _mean(values: Sequence[float]) -> float | None:
    return None if not values else round(sum(values) / len(values), DIGITS)


def _cell_row(score: CellScore, price: Price, correction_rounds: int) -> JsonObject:
    cell, rounds = score.cell, score.rounds
    allowed = rounds[: correction_rounds + 1]
    solving = next((i for i, r in enumerate(allowed) if r.solved), None)
    solved = not cell.inexpressible and solving is not None
    complete = cell.inexpressible or solving is not None or len(rounds) > correction_rounds
    input_tokens = sum(r.input_tokens for r in rounds)
    output_tokens = sum(r.output_tokens for r in rounds)
    rounds_used = solving if solving is not None else max(0, len(allowed) - 1)
    return {
        **cell.to_json(),
        "complete": complete,
        "attempts": len(rounds),
        "solved_first": solved and solving == 0,
        "solved": solved,
        "rounds_used": rounds_used,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": round(price.cost(input_tokens, output_tokens), DIGITS),
    }


def _int(row: JsonObject, key: str) -> int:
    value = row[key]
    return value if isinstance(value, int) else 0


def _float(row: JsonObject, key: str) -> float:
    value = row[key]
    return float(value) if isinstance(value, int | float) else 0.0


def score_run(
    scores: Sequence[CellScore],
    *,
    prices: Mapping[str, Price],
    tiers: Mapping[str, str],
    languages: Sequence[str],
    correction_rounds: int,
    status: str,
) -> JsonObject:
    """Every number of a run.

    - per cell: solved at the first attempt (F), solved within the correction rounds (P), the
      rounds used (index of the solving round, or every round allowed), tokens and cost;
    - per model and language: F and P as shares of the tasks, the mean rounds used over the
      cells that called the model, tokens and cost;
    - per language and tier: F and P averaged over the models of the tier. The frontier
      average is what the decision rule compares.

    A task a language cannot express counts as not solved; a cell the run did not complete
    counts as not solved and makes the run incomplete.
    """
    rows = [_cell_row(s, prices[s.cell.model], correction_rounds) for s in scores]
    models = list(dict.fromkeys(s.cell.model for s in scores))
    by_model_language: list[JsonValue] = []
    shares: dict[tuple[str, str], tuple[float | None, float | None]] = {}
    for model in models:
        for language in languages:
            group = [r for r in rows if r["model"] == model and r["language"] == language]
            if not group:
                continue
            called = [r for r in group if _int(r, "attempts") > 0]
            p = _share(sum(1 for r in group if r["solved"] is True), len(group))
            f = _share(sum(1 for r in group if r["solved_first"] is True), len(group))
            shares[(model, language)] = (p, f)
            by_model_language.append(
                {
                    "model": model,
                    "tier": tiers[model],
                    "language": language,
                    "tasks": len(group),
                    "complete": all(r["complete"] is True for r in group),
                    "solved": sum(1 for r in group if r["solved"] is True),
                    "solved_first": sum(1 for r in group if r["solved_first"] is True),
                    "P": p,
                    "F": f,
                    "mean_rounds_used": _mean([float(_int(r, "rounds_used")) for r in called]),
                    "input_tokens": sum(_int(r, "input_tokens") for r in group),
                    "output_tokens": sum(_int(r, "output_tokens") for r in group),
                    "cost_usd": round(sum(_float(r, "cost_usd") for r in group), DIGITS),
                }
            )
    by_language: JsonObject = {}
    for language in languages:
        per_tier: JsonObject = {}
        for tier in ("frontier", "small"):
            tier_models = [m for m in models if tiers[m] == tier and (m, language) in shares]
            p_values = [shares[(m, language)][0] for m in tier_models]
            f_values = [shares[(m, language)][1] for m in tier_models]
            per_tier[tier] = {
                "models": list[JsonValue](tier_models),
                "P": _mean([v for v in p_values if v is not None]),
                "F": _mean([v for v in f_values if v is not None]),
            }
        by_language[language] = per_tier
    complete = all(r["complete"] is True for r in rows)
    return {
        "status": status,
        "complete": complete,
        "correction_rounds": correction_rounds,
        "cells": list[JsonValue](rows),
        "by_model_language": by_model_language,
        "by_language": by_language,
        "totals": {
            "cells": len(rows),
            "complete_cells": sum(1 for r in rows if r["complete"] is True),
            "calls": sum(_int(r, "attempts") for r in rows),
            "input_tokens": sum(_int(r, "input_tokens") for r in rows),
            "output_tokens": sum(_int(r, "output_tokens") for r in rows),
            "cost_usd": round(sum(_float(r, "cost_usd") for r in rows), DIGITS),
        },
    }
