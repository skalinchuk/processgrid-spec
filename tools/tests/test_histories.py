"""The events of decide histories are events of a run (PGC021)."""

import copy
import json
from pathlib import Path

import pytest

from pgspec.documents import JsonValue, load_yaml
from pgspec.findings import Code
from pgspec.histories import check_histories, holds_run_events
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

SCENARIO = "conformance/selftest/eval/independent/decide-independent-shadow-skill-suppressed.yaml"


def _started() -> dict[str, JsonValue]:
    case = load_yaml((REPOSITORY_ROOT / SCENARIO).read_text(encoding="utf-8"))
    assert isinstance(case, dict)
    given = case["given"]
    assert isinstance(given, dict)
    history = given["history"]
    assert isinstance(history, list) and isinstance(history[0], dict)
    return copy.deepcopy(history[0])


def _write(root: Path, path: str, history: list[JsonValue]) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"given": {"history": history}}), encoding="utf-8")


def test_every_event_of_the_repository_is_an_event_of_a_run(repository_schemas: SchemaSet) -> None:
    findings, events = check_histories(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), repository_schemas
    )
    assert findings == []
    assert events > 800


@pytest.mark.parametrize(
    ("path", "checked"),
    [
        ("conformance/cases/decide/decide-a.yaml", True),
        ("conformance/cases/decide/decide-a.json", True),
        (SCENARIO, True),
        ("conformance/selftest/eval/independent/eval-a.yaml", False),
        ("conformance/selftest/eval/independent/deeper/decide-a.yaml", False),
        ("conformance/selftest/decide/decide-selftest-a.yaml", False),
        ("conformance/cases/eval/decide-a.yaml", False),
        ("conformance/cases/decide/decide-a.txt", False),
    ],
)
def test_which_cases_hold_events_of_a_run(path: str, checked: bool) -> None:
    assert holds_run_events(path) is checked


def test_a_shadow_that_is_not_an_object_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet
) -> None:
    event = _started()
    event["shadow"] = "run-7c41a1"
    path = "conformance/cases/decide/decide-a.yaml"
    _write(tmp_path, path, [_started(), event])
    findings, events = check_histories(tmp_path, [path], repository_schemas)
    assert events == 2
    assert [(f.code, f.pointer) for f in findings] == [
        (Code.CASE_EVENT_INVALID, "/given/history/1")
    ]
    assert "'/shadow'" in findings[0].message


@pytest.mark.parametrize("event", [{"type": "run.invented"}, {"sequence": 1}, "run.started", [1]])
def test_an_event_of_no_type_of_a_run_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, event: JsonValue
) -> None:
    path = SCENARIO
    _write(tmp_path, path, [event])
    findings, _ = check_histories(tmp_path, [path], repository_schemas)
    assert [f.code for f in findings] == [Code.CASE_EVENT_INVALID]


def test_a_fictional_event_of_a_format_self_test_is_not_checked(
    tmp_path: Path, repository_schemas: SchemaSet
) -> None:
    path = "conformance/selftest/decide/decide-selftest-a.yaml"
    _write(tmp_path, path, [{"type": "selftest.fictional-started"}])
    assert check_histories(tmp_path, [path], repository_schemas) == ([], 0)


def test_decide_cases_without_any_event_are_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet
) -> None:
    path = "conformance/cases/decide/decide-a.yaml"
    _write(tmp_path, path, [])
    findings, events = check_histories(tmp_path, [path], repository_schemas)
    assert events == 0
    assert [(f.path, f.code) for f in findings] == [(".", Code.CASE_EVENT_INVALID)]


def test_a_missing_event_schema_makes_every_case_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet
) -> None:
    path = "conformance/cases/decide/decide-a.yaml"
    _write(tmp_path, path, [_started()])
    without = repository_schemas.without({"schemas/semantics/event.schema.json"})
    findings, events = check_histories(tmp_path, [path], without)
    assert events == 0
    assert [(f.path, f.code) for f in findings] == [(path, Code.CASE_EVENT_INVALID)]
