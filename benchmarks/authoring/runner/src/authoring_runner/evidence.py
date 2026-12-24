"""What a recorded run proves: the answers and tokens read again from the recorded responses.

A round file keeps the response body of the call as it came over the wire, and beside it copies
of what the run read from it: the answer text, the stop reason and the billed tokens. The body
is the evidence; the copies are a convenience. Re-scoring reads every answer and every count
again from the body, through the same function of the provider that the run used, and refuses a
recording whose copies disagree with it, so that neither can be changed without the other.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Price
from .fake import read_fake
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
from .model import ModelError, ModelResponse
from .providers import READERS
from .recording import Cell, Recorder


class EvidenceError(RuntimeError):
    """Recordings whose copies of an answer disagree with the recorded response bodies."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"{len(problems)} recorded rounds disagree with their responses")
        self.problems = problems


@dataclass(frozen=True)
class RunSpec:
    """What ``run.json`` says about a recorded run: its plan, models and settings."""

    plan: tuple[Cell, ...]
    providers: dict[str, str]
    prices: dict[str, Price]
    tiers: dict[str, str]
    languages: tuple[str, ...]
    correction_rounds: int
    status: str
    task_set: int = 1
    """The revision of the task set the run measured; 1 for a run that records none."""

    @staticmethod
    def from_json(run: JsonObject) -> RunSpec:
        """Read the record of a run; raises ``DataError``."""
        config = as_object(run.get("config"), "config")
        plan = tuple(Cell.from_json(c) for c in as_list(run.get("plan"), "plan"))
        providers: dict[str, str] = {}
        prices: dict[str, Price] = {}
        tiers: dict[str, str] = {}
        for item in as_list(config.get("models"), "config.models"):
            model = as_object(item, "config.models[]")
            name = as_str(model.get("name"), "name")
            price = as_object(model.get("price"), "price")
            providers[name] = as_str(model.get("provider"), "provider")
            prices[name] = Price(
                as_number(price.get("input_per_million"), "input_per_million"),
                as_number(price.get("output_per_million"), "output_per_million"),
            )
            tiers[name] = as_str(model.get("tier"), "tier")
        languages = tuple(
            as_str(x, "languages[]") for x in as_list(config.get("languages"), "languages")
        )
        return RunSpec(
            plan=plan,
            providers=providers,
            prices=prices,
            tiers=tiers,
            languages=languages,
            correction_rounds=as_int(config.get("correction_rounds"), "correction_rounds"),
            status=as_str(run.get("status"), "status"),
            task_set=as_int(config.get("task_set", 1), "task_set"),
        )


def read_answer(provider: str, request: JsonValue, raw: JsonValue) -> ModelResponse:
    """The answer of one call, read from its response body as the provider's adapter reads it."""
    if provider == "fake":
        return read_fake(request, raw)
    reader = READERS.get(provider)
    if reader is None:
        raise ModelError(f"unknown provider {provider!r}")
    try:
        body = as_object(raw, "response")
    except DataError as error:
        raise ModelError(f"unexpected response: {error}") from error
    return reader(body)


def disagreements(record: JsonObject, provider: str, answer: ModelResponse) -> list[str]:
    """Where the copies kept in a round file differ from what its response body gives."""
    found: list[str] = []
    if record.get("provider") != provider:
        found.append(f"provider is {record.get('provider')!r}, the run configured {provider!r}")
    if record.get("text") != answer.text:
        found.append("text is not the answer of the recorded response")
    usage: JsonValue = {"input_tokens": answer.input_tokens, "output_tokens": answer.output_tokens}
    if record.get("usage") != usage:
        found.append(f"usage is {record.get('usage')!r}, the recorded response gives {usage!r}")
    if record.get("stop_reason") != answer.stop_reason:
        found.append(
            f"stop_reason is {record.get('stop_reason')!r}, "
            f"the recorded response gives {answer.stop_reason!r}"
        )
    return found


def recorded_answers(spec: RunSpec, recorder: Recorder) -> dict[Cell, tuple[ModelResponse, ...]]:
    """The answers of every completed round, from the recorded responses.

    Raises ``EvidenceError`` listing every round whose copies disagree with its response, or
    whose response cannot be read.
    """
    answers: dict[Cell, tuple[ModelResponse, ...]] = {}
    problems: list[str] = []
    for cell in spec.plan:
        provider = spec.providers.get(cell.model, "")
        read: list[ModelResponse] = []
        for index, record in enumerate(recorder.completed_rounds(cell)):
            where = recorder.round_path(cell, index).relative_to(recorder.root).as_posix()
            try:
                answer = read_answer(provider, record.get("request"), record.get("response"))
            except ModelError as error:
                problems.append(f"{where}: {error}")
                continue
            found = disagreements(record, provider, answer)
            problems.extend(f"{where}: {problem}" for problem in found)
            read.append(answer)
        answers[cell] = tuple(read)
    if problems:
        raise EvidenceError(problems)
    return answers
