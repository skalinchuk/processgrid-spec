"""The run: every task, model and language, with up to the configured correction rounds.

A run is resumable: it continues from the rounds already recorded in its results directory,
so a run stopped by the spend cap or by an error goes on where it stopped once restarted.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .answers import extract_files
from .checking import CheckFunction, CheckOutcome, run_check
from .config import ModelConfig, Price, RunConfig, readiness_problems
from .jsonvalue import (
    DataError,
    JsonObject,
    JsonValue,
    as_int,
    as_list,
    as_number,
    as_object,
    as_str,
)
from .model import CallContext, Message, Model, ModelError, worst_case_input_tokens
from .recording import Cell, Recorder
from .scoring import CellScore, RoundScore, score_run
from .tasks import Task, assemble_prompt

FEEDBACK = (
    "Your answer did not pass the checks. These are the diagnostics, as JSON:\n\n"
    "```json\n{diagnostics}\n```\n\n"
    "Correct the files and return every file to return again, in full, in the same format."
)


class RunError(RuntimeError):
    """A run that cannot start or continue."""


def utc_now() -> str:
    """The current time, for records."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def feedback(outcome: CheckOutcome) -> str:
    """The message of a correction round: exactly the diagnostics of the checker."""
    return FEEDBACK.format(diagnostics=json.dumps(outcome.diagnostics, indent=2, sort_keys=True))


def plan_cells(config: RunConfig, tasks: Sequence[Task]) -> list[Cell]:
    """The cells of a run, task by task, so that a stop leaves every model and language even."""
    return [
        Cell(
            task_id=task.id,
            family=task.family,
            expressions=task.expressions,
            model=model.name,
            tier=model.tier,
            language=language,
            inexpressible=language in task.inexpressible,
        )
        for task in tasks
        for model in config.models
        for language in config.languages
    ]


def _price(model: ModelConfig) -> Price:
    if model.price is None:
        raise RunError(f"model {model.name}: the price is not set")
    return model.price


def _messages(record: JsonObject) -> tuple[Message, ...]:
    messages: list[Message] = []
    for item in as_list(record.get("messages"), "messages"):
        data = as_object(item, "messages[]")
        role = as_str(data.get("role"), "role")
        content = as_str(data.get("content"), "content")
        messages.append(Message("assistant" if role == "assistant" else "user", content))
    return tuple(messages)


def _round_score(record: JsonObject, solved: bool) -> RoundScore:
    usage = as_object(record.get("usage"), "usage")
    return RoundScore(
        solved=solved,
        input_tokens=as_int(usage.get("input_tokens"), "usage.input_tokens"),
        output_tokens=as_int(usage.get("output_tokens"), "usage.output_tokens"),
    )


@dataclass(frozen=True)
class RunOutcome:
    """How a run ended, and its numbers."""

    status: str
    message: str
    scores: JsonObject


class _Stop(Exception):  # noqa: N818 - a signal, not an error
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Runner:
    """Runs the cells of a plan and records every call."""

    config: RunConfig
    bench: Path
    tasks: Mapping[str, Task]
    models: Mapping[str, Model]
    check: CheckFunction
    recorder: Recorder
    now: Callable[[], str] = utc_now
    spent: float = 0.0

    def cost_of(self, cell: Cell, record: JsonObject) -> float:
        """The cost of a recorded round."""
        score = _round_score(record, solved=False)
        return _price(self.config.model(cell.model)).cost(score.input_tokens, score.output_tokens)

    def _next_messages(self, cell: Cell, rounds: list[JsonObject]) -> tuple[Message, ...]:
        if not rounds:
            prompt = assemble_prompt(self.bench, self.tasks[cell.task_id], cell.language)
            return (Message("user", prompt),)
        last = rounds[-1]
        outcome = CheckOutcome.from_json(last.get("check"))
        return (
            *_messages(last),
            Message("assistant", as_str(last.get("text"), "text")),
            Message("user", feedback(outcome)),
        )

    def run_cell(self, cell: Cell) -> None:
        """Call the model of a cell until it solves the task or the rounds run out."""
        model_config = self.config.model(cell.model)
        price = _price(model_config)
        task = self.tasks[cell.task_id]
        rounds = self.recorder.completed_rounds(cell)
        while len(rounds) <= self.config.correction_rounds:
            index = len(rounds)
            if rounds and CheckOutcome.from_json(rounds[-1].get("check")).solved:
                return
            messages = self._next_messages(cell, rounds)
            bound = worst_case_input_tokens(messages)
            worst = price.cost(bound, model_config.max_output_tokens)
            if self.spent + worst > self.config.spend_cap_usd:
                message = (
                    f"spend cap reached before {cell.task_id}/{cell.model}/{cell.language} "
                    f"round {index}: spent {self.spent:.6f} USD, the next call may cost up to "
                    f"{worst:.6f} USD, the cap is {self.config.spend_cap_usd:.2f} USD"
                )
                self.recorder.write_round(
                    cell,
                    index,
                    {
                        "status": "stopped",
                        "at": self.now(),
                        "reason": message,
                        "spend": {
                            "spent_usd": round(self.spent, 6),
                            "worst_case_usd": round(worst, 6),
                            "worst_case_input_tokens": bound,
                            "worst_case_output_tokens": model_config.max_output_tokens,
                            "cap_usd": self.config.spend_cap_usd,
                        },
                    },
                )
                raise _Stop("stopped", message)
            context = CallContext(cell.task_id, cell.language, index)
            started = self.now()
            try:
                response = self.models[cell.model].complete(messages, context)
            except ModelError as error:
                message = (
                    f"call failed at {cell.task_id}/{cell.model}/{cell.language} "
                    f"round {index}: {error}"
                )
                self.recorder.write_round(
                    cell,
                    index,
                    {
                        "status": "error",
                        "at": started,
                        "error": str(error),
                        "http_status": error.status,
                        "transient": error.transient,
                        "messages": [m.to_json() for m in messages],
                    },
                )
                raise _Stop("error", message) from error
            cost = price.cost(response.input_tokens, response.output_tokens)
            self.spent += cost
            extraction = extract_files(response.text)
            outcome = run_check(self.check, task.directory, cell.language, extraction.files)
            record: JsonObject = {
                "status": "ok",
                "started_at": started,
                "finished_at": self.now(),
                "provider": model_config.provider,
                "model_id": model_config.model,
                "messages": [m.to_json() for m in messages],
                "request": response.request,
                "response": response.raw,
                "attempts": response.attempts,
                "text": response.text,
                "stop_reason": response.stop_reason,
                "usage": {
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                },
                "cost_usd": round(cost, 6),
                "extraction": {
                    "files": dict[str, JsonValue](extraction.files),
                    "ignored": list[JsonValue](extraction.ignored),
                },
                "check": outcome.to_json(),
            }
            self.recorder.write_round(cell, index, record)
            self.recorder.log(
                f"{cell.task_id}/{cell.model}/{cell.language} round {index}: "
                f"{'solved' if outcome.solved else 'not solved'}, "
                f"{response.input_tokens}+{response.output_tokens} tokens, "
                f"{cost:.6f} USD, {self.spent:.6f} USD so far"
            )
            rounds.append(record)

    def scores(self, plan: Sequence[Cell], status: str) -> JsonObject:
        """The numbers of the run from the verdicts recorded with its rounds."""
        cell_scores = [
            CellScore(
                cell,
                tuple(
                    _round_score(r, CheckOutcome.from_json(r.get("check")).solved)
                    for r in self.recorder.completed_rounds(cell)
                ),
            )
            for cell in plan
        ]
        return score_run(
            cell_scores,
            prices={m.name: _price(m) for m in self.config.models},
            tiers={m.name: m.tier for m in self.config.models},
            languages=self.config.languages,
            correction_rounds=self.config.correction_rounds,
            status=status,
        )


def _comparable(snapshot: JsonValue) -> JsonValue:
    if isinstance(snapshot, dict):
        return {k: v for k, v in snapshot.items() if k != "spend_cap_usd"}
    return snapshot


def run_benchmark(
    config: RunConfig,
    bench: Path,
    *,
    tasks: Sequence[Task],
    models: Mapping[str, Model],
    check: CheckFunction,
    recorder: Recorder,
    now: Callable[[], str] = utc_now,
) -> RunOutcome:
    """Run every cell of the plan, or continue a run recorded in the same directory."""
    problems = readiness_problems(config)
    if problems:
        raise RunError("the configuration is not ready: " + "; ".join(problems))
    plan = plan_cells(config, tasks)
    snapshot = config.snapshot()
    plan_json: list[JsonValue] = [c.to_json() for c in plan]
    previous = recorder.read_run()
    if previous is not None and (
        _comparable(previous.get("config")) != _comparable(snapshot)
        or previous.get("plan") != plan_json
    ):
        raise RunError(
            "the results directory holds another run: use a new directory, or the same "
            "configuration and tasks to continue it"
        )
    runner = Runner(config, bench, {t.id: t for t in tasks}, models, check, recorder, now)
    runner.spent = sum(
        runner.cost_of(cell, record) for cell in plan for record in recorder.completed_rounds(cell)
    )
    started = previous.get("started_at") if previous else None
    record: JsonObject = {
        "started_at": started if isinstance(started, str) else now(),
        "config": snapshot,
        "plan": plan_json,
    }
    recorder.write_run({**record, "status": "running"})
    recorder.log(
        f"run of {len(plan)} cells, {runner.spent:.6f} USD already spent, "
        f"cap {config.spend_cap_usd:.2f} USD"
    )
    status, message = "complete", "every cell completed"
    try:
        for cell in plan:
            if not cell.inexpressible:
                runner.run_cell(cell)
    except _Stop as stop:
        status, message = stop.status, stop.message
    recorder.log(f"run {status}: {message}")
    scores = runner.scores(plan, status)
    recorder.write_scores(scores)
    recorder.write_run(
        {
            **record,
            "status": status,
            "message": message,
            "finished_at": now(),
            "spent_usd": round(runner.spent, 6),
        }
    )
    return RunOutcome(status, message, scores)


def _task_dir(bench: Path, cell: Cell) -> Path:
    return bench / "tasks" / cell.family / cell.task_id


def rescore(bench: Path, check: CheckFunction, recorder: Recorder) -> JsonObject:
    """Recompute every number of a recorded run: re-extract and re-check every recorded answer.

    No model is called. Costs are recomputed from the recorded tokens and the prices the run
    was configured with.
    """
    run = recorder.read_run()
    if run is None:
        raise RunError("no run.json in the results directory")
    try:
        config = as_object(run.get("config"), "config")
        plan = [Cell.from_json(c) for c in as_list(run.get("plan"), "plan")]
        prices: dict[str, Price] = {}
        tiers: dict[str, str] = {}
        for item in as_list(config.get("models"), "config.models"):
            model = as_object(item, "config.models[]")
            name = as_str(model.get("name"), "name")
            price = as_object(model.get("price"), "price")
            prices[name] = Price(
                as_number(price.get("input_per_million"), "input_per_million"),
                as_number(price.get("output_per_million"), "output_per_million"),
            )
            tiers[name] = as_str(model.get("tier"), "tier")
        languages = [as_str(x, "languages[]") for x in as_list(config.get("languages"), "langs")]
        rounds = as_int(config.get("correction_rounds"), "correction_rounds")
        status = as_str(run.get("status"), "status")
    except DataError as error:
        raise RunError(f"run.json: {error}") from error
    cell_scores: list[CellScore] = []
    for cell in plan:
        scored: list[RoundScore] = []
        for record in recorder.completed_rounds(cell):
            files = extract_files(as_str(record.get("text"), "text")).files
            outcome = run_check(check, _task_dir(bench, cell), cell.language, files)
            scored.append(_round_score(record, outcome.solved))
        cell_scores.append(CellScore(cell, tuple(scored)))
    return score_run(
        cell_scores,
        prices=prices,
        tiers=tiers,
        languages=languages,
        correction_rounds=rounds,
        status=status,
    )
