"""The observation of a run derived from its history (H-EVAL-2)."""

import pytest

from pgspec.documents import JsonValue
from pgspec.observations import derive, step_of

type Json = dict[str, JsonValue]


def started(time: str = "2026-03-02T09:00:00Z") -> Json:
    return {"type": "run.started", "sequence": 1, "time": time, "input": {}}


def ended(time: str, kind: str = "run.completed") -> Json:
    event: Json = {"type": kind, "sequence": 9, "time": time}
    if kind == "run.completed":
        event["output"] = {"ok": True}
    else:
        event["error"] = {"type": "timeout"}
    return event


@pytest.mark.parametrize(
    ("activation", "step"),
    [
        ("weigh#1", "weigh"),
        ("review#2", "review"),
        ("measureAliquots#1[2]/titrate#1", "titrate"),
        ("checks#1.microbiology/culture#1", "culture"),
    ],
)
def test_the_step_of_an_activation_is_that_of_its_last_frame(activation: str, step: str) -> None:
    assert step_of(activation) == step


def test_the_latency_is_rounded_down_to_whole_milliseconds() -> None:
    history: list[JsonValue] = [started(), ended("2026-03-02T09:00:01.999999999Z")]
    derived = derive(history, is_process=True)
    assert derived.problems == []
    assert derived.observation["latency"] == 1999


def test_an_agent_has_no_path_and_a_process_one() -> None:
    step: Json = {"type": "step.completed", "sequence": 2, "time": "2026-03-02T09:00:00Z"}
    step["activation"] = "weigh#1"
    history: list[JsonValue] = [started(), step, ended("2026-03-02T09:00:01Z")]
    assert derive(history, is_process=True).observation["path"] == ["weigh"]
    assert derive(history, is_process=False).observation["path"] == []


def test_a_failed_run_gives_its_error_and_tokens_of_completed_calls_only() -> None:
    completed: Json = {
        "type": "agent.model-call-completed",
        "usage": {"inputTokens": 5, "outputTokens": 2},
    }
    failed: Json = {"type": "agent.model-call-failed", "error": {"type": "timeout"}}
    history: list[JsonValue] = [
        started(),
        completed,
        failed,
        ended("2026-03-02T09:00:01Z", "run.failed"),
    ]
    observation = derive(history, is_process=False).observation
    assert observation["error"] == {"type": "timeout"}
    assert "output" not in observation
    assert observation["tokens"] == {"input": 5, "output": 2}


@pytest.mark.parametrize(
    ("history", "problem"),
    [
        ([], "the history does not begin with `run.started`"),
        ([started()], "the history does not end with `run.completed` or `run.failed`"),
        (
            [started(), ended("2026-03-02T09:00:01Z", "run.cancelled")],
            "the history does not end with `run.completed` or `run.failed`",
        ),
        (
            [started(), ended("2026-03-02T09:00:01Z"), ended("2026-03-02T09:00:02Z")],
            "the history ends before its last event",
        ),
        (
            [started("2026-03-02T09:00:02Z"), ended("2026-03-02T09:00:01Z")],
            "the final event of the history is not at or after `run.started`",
        ),
        (
            [
                started(),
                {"type": "agent.tool-call-completed", "activation": "a#1", "turn": 1, "index": 0},
                ended("2026-03-02T09:00:01Z"),
            ],
            "event 1, agent.tool-call-completed, follows no request of its call",
        ),
    ],
)
def test_a_history_an_observation_cannot_be_derived_from_says_why(
    history: list[JsonValue], problem: str
) -> None:
    assert problem in derive(history, is_process=True).problems


def _requested(sequence: int, index: int) -> Json:
    return {
        "type": "agent.tool-call-requested",
        "sequence": sequence,
        "activation": "a#1",
        "turn": 1,
        "index": index,
        "skill": {"name": "lookup", "version": "1.0.0"},
        "arguments": {"index": index},
    }


def _result(sequence: int, index: int, kind: str) -> Json:
    event: Json = {"type": kind, "sequence": sequence, "activation": "a#1", "turn": 1}
    event["index"] = index
    if kind == "agent.tool-call-completed":
        event["output"] = {"found": True}
    else:
        event["error"] = {"type": "tool-not-allowed"}
    return event


def test_a_rejected_tool_call_gives_no_tool_call_and_a_dispatched_one_does() -> None:
    rejected = _result(2, 0, "agent.tool-call-failed")
    rejected["cause"] = 1
    history: list[JsonValue] = [
        started(),
        rejected,
        _requested(3, 1),
        _result(4, 1, "agent.tool-call-completed"),
        ended("2026-03-02T09:00:01Z"),
    ]
    derived = derive(history, is_process=False)
    assert derived.problems == []
    assert derived.observation["toolCalls"] == [
        {
            "skill": "lookup",
            "version": "1.0.0",
            "input": {"index": 1},
            "output": {"found": True},
        }
    ]


def test_a_completed_tool_call_without_a_request_is_still_a_problem() -> None:
    history: list[JsonValue] = [
        started(),
        _result(2, 0, "agent.tool-call-failed"),
        _result(3, 0, "agent.tool-call-completed"),
        ended("2026-03-02T09:00:01Z"),
    ]
    problems = derive(history, is_process=False).problems
    assert problems == ["event 2, agent.tool-call-completed, follows no request of its call"]
