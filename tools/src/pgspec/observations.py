"""The observation of a run of a record, derived from its history (H-EVAL-2).

semantics/host/evaluation.md says how a host builds the observation that a metric receives
from the history of the run of a record: the output or the error of the run, the path of
the steps that completed or failed, the calls of skills an agent dispatched — not those the
interpreter rejected — the latency, and the tokens of the model calls. The cost of the run
is not in its history: the engine accounts for it. This module derives everything but the
cost, from data alone, so that an eval case that gives a history can be checked against the
observation it gives.
"""

from dataclasses import dataclass

from pgspec.documents import JsonValue, whole_number
from pgspec.drift import instant_ns

type Json = dict[str, JsonValue]

_PER_MILLISECOND = 1_000_000
_ENDS = ("run.completed", "run.failed")
_STEP_ENDS = ("step.completed", "step.failed")
_CALL_ENDS = ("agent.tool-call-completed", "agent.tool-call-failed")


def _obj(value: JsonValue) -> Json:
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class Derived:
    """The observation a history gives, without its cost, or why it gives none."""

    observation: Json
    problems: list[str]


def step_of(activation: str) -> str:
    """The step an activation is of: the step of its last frame, without the visit (E-ID-4)."""
    return activation.rsplit("/", 1)[-1].split("#", 1)[0]


def _call_key(event: Json) -> tuple[JsonValue, JsonValue, JsonValue]:
    return event.get("activation"), event.get("turn"), event.get("index")


def _tool_call(event: Json, requested: Json) -> Json:
    """One call of a skill: the skill and arguments it was requested with, and its result."""
    skill = _obj(requested.get("skill"))
    call: Json = {
        "skill": skill.get("name"),
        "version": skill.get("version"),
        "input": requested.get("arguments"),
    }
    if event.get("type") == "agent.tool-call-completed":
        call["output"] = event.get("output")
    else:
        call["error"] = event.get("error")
    return call


def _tokens(events: list[Json]) -> Json:
    """The tokens of every model call of the run, added up."""
    read = written = 0
    for event in events:
        if event.get("type") == "agent.model-call-completed":
            usage = _obj(event.get("usage"))
            read += whole_number(usage.get("inputTokens")) or 0
            written += whole_number(usage.get("outputTokens")) or 0
    return {"input": read, "output": written}


def _latency(first: Json, last: Json) -> int | None:
    """The time from `run.started` to the final event, in whole milliseconds, rounded down."""
    start, end = instant_ns(str(first.get("time"))), instant_ns(str(last.get("time")))
    if start is None or end is None or end < start:
        return None
    return (end - start) // _PER_MILLISECOND


def _frame_problems(events: list[Json]) -> list[str]:
    """Whether a history begins with `run.started` and ends, with its last event only."""
    problems: list[str] = []
    if not events or events[0].get("type") != "run.started":
        problems.append("the history does not begin with `run.started`")
    if not events or events[-1].get("type") not in _ENDS:
        problems.append("the history does not end with `run.completed` or `run.failed`")
    elif any(event.get("type") in (*_ENDS, "run.cancelled") for event in events[:-1]):
        problems.append("the history ends before its last event")
    return problems


def derive(history: list[JsonValue], is_process: bool) -> Derived:
    """The observation of the run whose history is ``history``, without its cost.

    The history begins with `run.started` and ends with `run.completed` or `run.failed`; an
    `agent.tool-call-completed` follows the request of the same activation, turn and index.
    An `agent.tool-call-failed` without such a request is a call the interpreter rejected
    (`reject-tool-call`): it was never dispatched and gives no tool call. A history that is
    not so gives no observation, and the problems say why.
    """
    events = [_obj(event) for event in history]
    problems = _frame_problems(events)
    if problems:
        return Derived({}, problems)
    first, last = events[0], events[-1]
    latency = _latency(first, last)
    if latency is None:
        problems.append("the final event of the history is not at or after `run.started`")
    requested: dict[tuple[JsonValue, JsonValue, JsonValue], Json] = {}
    calls: list[JsonValue] = []
    path: list[JsonValue] = []
    for index, event in enumerate(events):
        kind = str(event.get("type"))
        if kind == "agent.tool-call-requested":
            requested[_call_key(event)] = event
        elif kind in _CALL_ENDS:
            request = requested.get(_call_key(event))
            if request is None and kind == "agent.tool-call-failed":
                continue
            if request is None:
                problems.append(f"event {index}, {kind}, follows no request of its call")
            else:
                calls.append(_tool_call(event, request))
        elif kind in _STEP_ENDS and is_process:
            path.append(step_of(str(event.get("activation"))))
    observation: Json = {}
    if last.get("type") == "run.completed":
        observation["output"] = last.get("output")
    else:
        observation["error"] = last.get("error")
    observation.update(
        {"path": path, "toolCalls": calls, "latency": latency, "tokens": _tokens(events)}
    )
    return Derived(observation, problems)
