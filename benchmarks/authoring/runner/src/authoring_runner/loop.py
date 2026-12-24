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
from .checking import UNDECIDED as UNDECIDED_CODE
from .checking import CheckFunction, CheckOutcome, run_check
from .config import ModelConfig, Price, RunConfig, readiness_problems
from .evidence import RunSpec, recorded_answers
from .jsonvalue import (
    DataError,
    JsonObject,
    JsonValue,
    as_int,
    as_list,
    as_object,
    as_str,
    read_json,
)
from .model import CallContext, Message, Model, ModelError
from .recording import Cell, Recorder
from .scoring import CellScore, RoundScore, score_run
from .spend import Budget, SpendCapReachedError, SpendError
from .tasks import Task, assemble_prompt, task_directories

FEEDBACK = (
    "Your answer did not pass the checks. These are the diagnostics, as JSON:\n\n"
    "```json\n{diagnostics}\n```\n\n"
    "Correct the files and return every file to return again, in full, in the same format."
)


UNSCORED = "unscored"
"""The status of a round whose answer is recorded and not yet checked."""
UNDECIDED = "undecided"
"""The status of a round whose answer the checker could not decide."""
PENDING = (UNSCORED, UNDECIDED)
"""The statuses of a round that holds a paid answer without a verdict."""
SUSPENDED = "suspended"
"""The status of a run stopped because the checker could not decide an answer."""


class RunError(RuntimeError):
    """A run that cannot start or continue."""


class UndecidedError(RunError):
    """A re-scoring in which the checker could not decide some recorded answers."""

    def __init__(self, rounds: list[str]) -> None:
        super().__init__(
            f"the checker could not decide {len(rounds)} recorded answers ({UNDECIDED_CODE}): "
            + ", ".join(rounds)
            + "; no number is given for an undecided answer"
        )
        self.rounds = rounds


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
    budget: Budget
    now: Callable[[], str] = utc_now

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
        rounds = self.recorder.completed_rounds(cell)
        while len(rounds) <= self.config.correction_rounds:
            index = len(rounds)
            if rounds and CheckOutcome.from_json(rounds[-1].get("check")).solved:
                return
            messages = self._next_messages(cell, rounds)
            meter = self.budget.meter(
                where={
                    "task": cell.task_id,
                    "model": cell.model,
                    "language": cell.language,
                    "round": index,
                },
                price=price,
                max_output_tokens=model_config.max_output_tokens,
                messages=len(messages),
            )
            context = CallContext(cell.task_id, cell.language, index, meter)
            started = self.now()
            try:
                response = self.models[cell.model].complete(messages, context)
            except SpendCapReachedError as refused:
                message = (
                    f"{refused} (before {cell.task_id}/{cell.model}/{cell.language} round {index})"
                )
                self.recorder.write_round(
                    cell,
                    index,
                    {
                        "status": "stopped",
                        "at": self.now(),
                        "reason": message,
                        "spend": refused.details,
                    },
                )
                raise _Stop("stopped", message) from refused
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
            cost = meter.settle(response.input_tokens, response.output_tokens)
            extraction = extract_files(response.text)
            record: JsonObject = {
                "status": UNSCORED,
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
            }
            # The answer is paid for: it is recorded before the checker sees it, so that no
            # failure of the checker can lose it, and a continued run checks it again.
            self.recorder.write_round(cell, index, record)
            scored = self._score(cell, index, record, extraction.files)
            self.recorder.log(
                f"{cell.task_id}/{cell.model}/{cell.language} round {index}: "
                f"{'solved' if CheckOutcome.from_json(scored['check']).solved else 'not solved'}, "
                f"{response.input_tokens}+{response.output_tokens} tokens, "
                f"{cost:.6f} USD, {self.budget.total_usd:.6f} USD so far over every run"
            )
            rounds.append(scored)

    def _score(
        self, cell: Cell, index: int, record: JsonObject, files: Mapping[str, str]
    ) -> JsonObject:
        """Check a recorded answer and record the verdict; the round as now recorded.

        A checker that fails, or that cannot decide the answer, stops the run before any further
        call: the answer stays recorded, unscored or undecided, and counts in no number until a
        continued run checks it again; it is never bought again.
        """
        where = f"{cell.task_id}/{cell.model}/{cell.language} round {index}"
        task = self.tasks[cell.task_id]
        base = {k: v for k, v in record.items() if k not in ("check", "status", "scorer_error")}
        try:
            outcome = run_check(self.check, task.directory, cell.language, files)
        except Exception as error:  # whatever fails in the checker, the paid answer is kept
            message = (
                f"the checker failed at {where}: {type(error).__name__}: {error}; the answer is "
                "recorded and is checked again when the run is continued"
            )
            self.recorder.write_round(
                cell, index, {**base, "status": UNSCORED, "scorer_error": message}
            )
            raise _Stop("error", message) from error
        if outcome.undecided:
            self.recorder.write_round(
                cell, index, {**base, "status": UNDECIDED, "check": outcome.to_json()}
            )
            raise _Stop(
                SUSPENDED,
                f"the checker could not decide the answer of {where} ({UNDECIDED_CODE}); the "
                "answer is recorded and counts in no number, and no further call is made: "
                "continue the run to check it again",
            )
        scored: JsonObject = {**base, "status": "ok", "check": outcome.to_json()}
        self.recorder.write_round(cell, index, scored)
        return scored

    def settle_pending(self, plan: Sequence[Cell]) -> int:
        """Check again every recorded answer that has no verdict yet, before any call.

        Returns how many were checked; stops the run as ``_score`` does when one still cannot be
        decided or the checker fails.
        """
        settled = 0
        for cell in plan:
            if cell.inexpressible:
                continue
            index = len(self.recorder.completed_rounds(cell))
            path = self.recorder.round_path(cell, index)
            if not path.is_file():
                continue
            record = as_object(read_json(path), path.name)
            if record.get("status") not in PENDING:
                continue
            self.recorder.log(
                f"{cell.task_id}/{cell.model}/{cell.language} round {index}: the recorded answer "
                f"is {record.get('status')}; checking it again before any call"
            )
            files = extract_files(as_str(record.get("text"), "text")).files
            self._score(cell, index, record, files)
            settled += 1
        return settled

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
    """A configuration as a continued run compares it: without the cap, which may grow, and with
    the revision 1 of the task set where a run recorded before revisions names none."""
    if isinstance(snapshot, dict):
        return {"task_set": 1, **{k: v for k, v in snapshot.items() if k != "spend_cap_usd"}}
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
    try:
        budget = Budget.open(config.spend_cap_usd, recorder.root, recorder.secrets, now)
    except SpendError as error:
        raise RunError(str(error)) from error
    runner = Runner(config, bench, {t.id: t for t in tasks}, models, check, recorder, budget, now)
    started = previous.get("started_at") if previous else None
    record: JsonObject = {
        "started_at": started if isinstance(started, str) else now(),
        "config": snapshot,
        "plan": plan_json,
    }
    recorder.write_run({**record, "status": "running"})
    recorder.log(
        f"run of {len(plan)} cells, {budget.run_usd:.6f} USD already spent by this run "
        f"({budget.ledger.state.open_usd:.6f} USD in open reservations), "
        f"{budget.others_usd:.6f} USD by {len(budget.others)} other runs, "
        f"cap {config.spend_cap_usd:.2f} USD over every run"
    )
    status, message = "complete", "every cell completed"
    try:
        runner.settle_pending(plan)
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
            "spent_usd": round(budget.run_usd, 6),
            "budget": budget.summary(),
        }
    )
    return RunOutcome(status, message, scores)


def task_dir_of(directories: dict[str, Path], cell: Cell) -> Path:
    """The directory of the task of a cell in the revision of its run."""
    directory = directories.get(cell.task_id)
    if directory is None or directory.parent.name != cell.family:
        raise RunError(f"the task set of the run has no task {cell.family}/{cell.task_id}")
    return directory


def rescore(bench: Path, check: CheckFunction, recorder: Recorder) -> JsonObject:
    """Recompute every number of a recorded run: re-extract and re-check every recorded answer.

    No model is called. Every answer and every token count is read again from the recorded
    response body, as the run read it; a round whose recorded copies disagree with its body
    raises ``EvidenceError``. Costs are recomputed from those tokens and the prices the run was
    configured with. A round the checker cannot decide now raises ``UndecidedError``: an
    undecided answer has no verdict, so no number is given. A round the run itself recorded
    without a verdict (unscored or undecided) is not a completed round and is not re-scored.
    """
    run = recorder.read_run()
    if run is None:
        raise RunError("no run.json in the results directory")
    try:
        spec = RunSpec.from_json(run)
    except DataError as error:
        raise RunError(f"run.json: {error}") from error
    answers = recorded_answers(spec, recorder)
    directories = task_directories(bench, spec.task_set)
    cell_scores: list[CellScore] = []
    undecided: list[str] = []
    for cell in spec.plan:
        scored: list[RoundScore] = []
        for index, answer in enumerate(answers[cell]):
            files = extract_files(answer.text).files
            outcome = run_check(check, task_dir_of(directories, cell), cell.language, files)
            if outcome.undecided:
                undecided.append(f"{cell.task_id}/{cell.model}/{cell.language} round {index}")
            scored.append(RoundScore(outcome.solved, answer.input_tokens, answer.output_tokens))
        cell_scores.append(CellScore(cell, tuple(scored)))
    if undecided:
        raise UndecidedError(undecided)
    return score_run(
        cell_scores,
        prices=spec.prices,
        tiers=spec.tiers,
        languages=list(spec.languages),
        correction_rounds=spec.correction_rounds,
        status=spec.status,
    )
