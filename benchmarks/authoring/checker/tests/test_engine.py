"""The `processgrid` backend without the engine: its pin, its protocol and how a check uses it.

The engine itself is replaced here, by a stand-in process for the protocol and by a stand-in
object for the checks, so that these tests run on a machine without the engine's wheel. The tests
that ask the engine are in `test_engine_live.py`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from authoring_checker import check_solution, instances
from authoring_checker import engine as engine_module
from authoring_checker.backends import PROCESSGRID, REFERENCE, backend_for, serves
from authoring_checker.cli import main
from authoring_checker.engine import (
    DEFAULT_TIMEOUT,
    ENGINES,
    TIMEOUT_VARIABLE,
    BackendError,
    Engine,
    EngineChecker,
    EngineTimeoutError,
    Pin,
    RejectedError,
    engine_for,
    project_of,
    read_pin,
    timeout_from,
    unavailable,
    validation_given,
)
from authoring_checker.instances import problem
from authoring_checker.jsondata import Json, dumps, load_json, load_yaml, plain
from authoring_checker.task import Case, load_task
from authoring_checker.taskset import checker_of, judge_task_set

from .conftest import (
    PROBE,
    SLOW_PATTERN,
    SLOW_VALUE,
    SPEC_ROOT,
    TASKS,
    assert_diagnostics,
    probe_task,
)

FAKE = Path(__file__).with_name("fake_engine.py")
VIAL = TASKS / "change" / "flag-acidic-vial"
DIGEST = "0" * 64
WHEEL = "processgrid-0.1.0-py3-none-any.whl"


def _project(
    directory: Path,
    *,
    required: str = "processgrid==0.1.0",
    version: str = "0.1.0",
    digest: str = DIGEST,
    source: str = f'{{ path = "wheels/{WHEEL}" }}',
    entries: int = 1,
) -> Path:
    """A backend project with a pyproject.toml and a uv.lock that pin the engine."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pyproject.toml").write_text(
        f'[project]\nname = "backend"\nversion = "0.1.0"\ndependencies = ["{required}"]\n',
        encoding="utf-8",
    )
    entry = (
        f'[[package]]\nname = "processgrid"\nversion = "{version}"\nsource = {source}\n'
        f'wheels = [\n    {{ filename = "{WHEEL}", hash = "sha256:{digest}" }},\n]\n'
    )
    (directory / "uv.lock").write_text("version = 1\n\n" + "\n".join([entry] * entries))
    return directory


# The backends.


def test_each_backend_serves_its_languages() -> None:
    serves(REFERENCE, "jmespath")
    serves(PROCESSGRID, "cel")
    with pytest.raises(ValueError, match="serves cel, not 'jsonata'"):
        serves(PROCESSGRID, "jsonata")
    with pytest.raises(ValueError, match="unknown backend 'other'"):
        serves("other", "cel")


def test_a_run_with_the_engine_checks_the_other_arms_with_the_reference() -> None:
    assert backend_for(PROCESSGRID, "cel") == PROCESSGRID
    assert backend_for(PROCESSGRID, "jsonata") == REFERENCE
    assert backend_for(REFERENCE, "cel") == REFERENCE
    with pytest.raises(ValueError, match="unknown backend"):
        backend_for("other", "cel")


def test_check_solution_refuses_a_language_the_backend_does_not_serve() -> None:
    task = load_task(VIAL)
    with pytest.raises(ValueError, match="serves cel"):
        check_solution(VIAL, "jsonata", task.solution("jsonata"), backend=PROCESSGRID)


# The pin.


def test_the_pin_of_this_checkout_is_readable_without_the_wheel() -> None:
    pin = read_pin(project_of(SPEC_ROOT))
    assert pin.version
    assert len(pin.sha256) == 64
    assert pin.to_json()["name"] == "processgrid"


def test_a_pin_names_its_version_its_hash_and_its_wheel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(TIMEOUT_VARIABLE, raising=False)
    pin = read_pin(_project(tmp_path))
    assert pin == Pin("0.1.0", DIGEST, tmp_path / "wheels" / WHEEL, DEFAULT_TIMEOUT)
    assert pin.to_json() == {
        "name": "processgrid",
        "version": "0.1.0",
        "sha256": DIGEST,
        "source": "wheel",
        "timeout": DEFAULT_TIMEOUT,
    }


def test_the_description_of_the_engine_records_its_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    assert read_pin(project, {TIMEOUT_VARIABLE: "12.5"}).to_json()["timeout"] == 12.5
    monkeypatch.setenv(TIMEOUT_VARIABLE, "7")
    assert read_pin(project).to_json()["timeout"] == 7
    with pytest.raises(BackendError, match=TIMEOUT_VARIABLE):
        read_pin(project, {TIMEOUT_VARIABLE: "soon"})


def test_a_pin_from_an_index_has_no_local_wheel(tmp_path: Path) -> None:
    source = '{ registry = "https://pypi.org/simple" }'
    pin = read_pin(_project(tmp_path, source=source, required="processgrid == 0.1.0"))
    assert pin.wheel is None
    assert pin.to_json()["source"] == "index"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"required": "processgrid>=0.1"}, "requires processgrid no exact version"),
        ({"required": "processgrid==0.2.0"}, "requires processgrid 0.2.0 and .* pins 0.1.0"),
        ({"digest": "abc"}, "gives no SHA-256"),
        ({"entries": 2}, "pins 2 packages named processgrid"),
        ({"entries": 0}, "pins 0 packages named processgrid"),
    ],
)
def test_a_broken_pin_is_refused(tmp_path: Path, change: dict[str, object], message: str) -> None:
    project = _project(tmp_path, **change)  # type: ignore[arg-type]
    with pytest.raises(BackendError, match=message):
        read_pin(project)
    with pytest.raises(BackendError, match=message):
        unavailable(project)


def test_a_project_without_a_lock_has_no_pin(tmp_path: Path) -> None:
    with pytest.raises(BackendError, match="cannot be read"):
        read_pin(tmp_path)


def test_a_missing_wheel_makes_the_engine_unavailable(tmp_path: Path) -> None:
    reason = unavailable(_project(tmp_path))
    assert reason is not None
    assert "is not on this machine" in reason
    assert WHEEL in reason


def test_a_wheel_with_another_hash_is_a_broken_pin(tmp_path: Path) -> None:
    root = tmp_path / "spec"
    project = _project(project_of(root))
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(b"another wheel")
    found = hashlib.sha256(b"another wheel").hexdigest()
    with pytest.raises(BackendError, match=f"the pin is broken: .* has the SHA-256 {found}, and"):
        unavailable(project)
    with pytest.raises(BackendError, match="the pin is broken"):
        engine_for(root)


def test_without_uv_the_engine_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"the pinned wheel"
    project = _project(tmp_path, digest=hashlib.sha256(content).hexdigest())
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(content)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert unavailable(project) == "uv is not installed"


def test_the_wheel_the_lock_pins_makes_the_engine_available(tmp_path: Path) -> None:
    content = b"the pinned wheel"
    project = _project(tmp_path, digest=hashlib.sha256(content).hexdigest())
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(content)
    assert unavailable(project) is None


def test_an_unavailable_engine_is_not_started(tmp_path: Path) -> None:
    root = tmp_path / "spec"
    _project(project_of(root))
    with pytest.raises(BackendError, match="is not on this machine"):
        engine_for(root)


# The protocol.


def _fake(mode: str) -> Engine:
    return Engine([sys.executable, str(FAKE), mode], Pin("0.1.0", DIGEST, None))


def test_the_engine_answers_requests_in_turn() -> None:
    engine = _fake("serve")
    try:
        given: Json = {"manifests": {}, "files": {"a.yaml": "x: 1.5"}, "now": 0.25}
        assert engine.call("validate", given) == given
        assert engine.version == "0.1.0"
        with pytest.raises(RejectedError, match="not a case"):
            engine.call("evaluate", {})
        with pytest.raises(BackendError, match="did not take the request"):
            engine.call("scopes", {})
    finally:
        engine.close()
    engine.close()


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("old", "reports the version '9.9.9'"),
        ("die", "stopped without an answer; its output: the engine failed"),
        ("garbage", "not JSON"),
        ("lost", "answered request 9, not 2"),
    ],
)
def test_an_engine_that_breaks_the_protocol_is_refused(mode: str, message: str) -> None:
    engine = _fake(mode)
    try:
        with pytest.raises(BackendError, match=message):
            engine.call("validate", {})
    finally:
        engine.close()


def test_an_engine_that_cannot_start_is_refused(tmp_path: Path) -> None:
    engine = Engine([str(tmp_path / "missing")], Pin("0.1.0", DIGEST, None))
    with pytest.raises(BackendError, match="cannot be started"):
        engine.call("validate", {})


def test_an_engine_that_does_not_answer_is_killed_and_started_again() -> None:
    engine = Engine([sys.executable, str(FAKE), "hang"], Pin("0.1.0", DIGEST, None), timeout=0.5)
    try:
        assert engine.call("scopes", {}) == []
        first = engine._process  # pyright: ignore[reportPrivateUsage]
        assert first is not None
        late = r"did not answer `validate` within 0\.5 seconds"
        with pytest.raises(EngineTimeoutError, match=late):
            engine.call("validate", {})
        assert first.poll() is not None
        assert engine._process is None  # pyright: ignore[reportPrivateUsage]
        assert engine.call("scopes", {}) == []
        assert engine._process is not first  # pyright: ignore[reportPrivateUsage]
    finally:
        engine.close()


def _living(group: int) -> list[int]:
    """The processes of a process group that have not ended, zombies counted as ended."""
    proc = Path("/proc")
    if not proc.is_dir():  # pragma: no cover - a system without /proc
        try:
            os.killpg(group, 0)
        except ProcessLookupError:
            return []
        return [group]
    found: list[int] = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8")
        except OSError:
            continue
        fields = stat[stat.rindex(")") + 2 :].split()
        if int(fields[2]) == group and fields[0] != "Z":
            found.append(int(entry.name))
    return found


def _ended(group: int) -> bool:
    """Whether every process of a group ends within a few seconds."""
    deadline = time.monotonic() + 5
    while _living(group):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _timed_out_then_served(engine: Engine, given: Json) -> None:
    """The engine misses the deadline of `validate`, its whole group ends, and it serves again."""
    try:
        assert engine.call("scopes", {}) == []
        first = engine._process  # pyright: ignore[reportPrivateUsage]
        assert first is not None
        began = time.monotonic()
        with pytest.raises(EngineTimeoutError, match=r"did not answer `validate` within 0\.5"):
            engine.call("validate", given)
        assert time.monotonic() - began < 3
        assert _ended(first.pid), _living(first.pid)
        assert engine.call("scopes", {}) == []
        assert engine._process is not first  # pyright: ignore[reportPrivateUsage]
    finally:
        engine.close()


def test_an_engine_behind_a_wrapper_is_stopped_with_its_whole_group() -> None:
    # The wrapper starts the engine as its child, as uv does; the child computes with its output
    # still open. Stopping the wrapper alone would leave the child running and the pipe open.
    engine = Engine(
        [sys.executable, str(FAKE), "wrap", "busy"], Pin("0.1.0", DIGEST, None), timeout=0.5
    )
    _timed_out_then_served(engine, {})


def test_an_engine_that_does_not_read_its_input_is_stopped_at_the_deadline(
    tmp_path: Path,
) -> None:
    # The request is larger than a pipe holds: writing it blocks until the engine reads it.
    engine = Engine(
        [sys.executable, str(FAKE), "deaf", str(tmp_path / "deafened")],
        Pin("0.1.0", DIGEST, None),
        timeout=0.5,
    )
    _timed_out_then_served(engine, {"files": {"a.yaml": "x" * (4 << 20)}})


def test_an_engine_that_ends_at_the_end_of_its_input_leaves_no_process() -> None:
    engine = Engine([sys.executable, str(FAKE), "wrap", "serve"], Pin("0.1.0", DIGEST, None))
    assert engine.call("validate", {}) == {}
    process = engine._process  # pyright: ignore[reportPrivateUsage]
    assert process is not None
    engine.close()
    assert process.returncode == 0
    assert _ended(process.pid)


def test_an_engine_that_closes_its_input_has_stopped() -> None:
    engine = _fake("shut")
    try:
        with pytest.raises(BackendError, match=r"the engine stopped: .*Broken pipe") as caught:
            engine.call("validate", {})
        assert not isinstance(caught.value, EngineTimeoutError)
        process = engine._process  # pyright: ignore[reportPrivateUsage]
        assert process is not None
    finally:
        engine.close()
    assert _ended(process.pid)


def test_a_request_that_is_not_json_is_refused() -> None:
    engine = _fake("serve")
    try:
        with pytest.raises(BackendError, match="cannot be written as JSON"):
            engine.call("validate", {"n": float("nan")})
    finally:
        engine.close()


def test_an_engine_that_does_not_start_in_time_is_refused() -> None:
    engine = Engine(
        [sys.executable, str(FAKE), "asleep"],
        Pin("0.1.0", DIGEST, None),
        timeout=5,
        start_timeout=0.5,
    )
    try:
        late = r"did not start: .* `describe` within 0\.5 seconds"
        with pytest.raises(BackendError, match=late) as caught:
            engine.call("validate", {})
        assert not isinstance(caught.value, EngineTimeoutError)
    finally:
        engine.close()


@pytest.mark.parametrize(
    ("text", "seconds"), [(None, DEFAULT_TIMEOUT), ("", DEFAULT_TIMEOUT), ("12.5", 12.5)]
)
def test_the_deadline_of_a_request_can_be_set(text: str | None, seconds: float) -> None:
    environment = {} if text is None else {TIMEOUT_VARIABLE: text}
    assert timeout_from(environment) == seconds


@pytest.mark.parametrize("text", ["0", "-1", "soon", "inf", "nan"])
def test_a_deadline_that_is_not_a_positive_number_is_refused(text: str) -> None:
    with pytest.raises(BackendError, match=TIMEOUT_VARIABLE):
        timeout_from({TIMEOUT_VARIABLE: text})


def test_the_engine_of_a_checkout_has_the_deadline_of_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = project_of(SPEC_ROOT).resolve()
    monkeypatch.setenv(TIMEOUT_VARIABLE, "7")

    def available(_: Path) -> str | None:
        return None

    monkeypatch.setattr(engine_module, "unavailable", available)
    monkeypatch.delitem(ENGINES, project, raising=False)
    try:
        assert engine_for(SPEC_ROOT).timeout == 7
    finally:
        ENGINES.pop(project, None)


# A check with the engine, the engine replaced by a stand-in.


type Evaluate = Callable[[dict[str, Json]], Json]
type Admits = Callable[[Json, Json], Json]


class StandIn(Engine):
    """Answers as the engine would, from fixed validation, places and an evaluation function."""

    def __init__(
        self,
        diagnostics: list[Json],
        places: Json,
        evaluate: Evaluate,
        admits: Admits | None = None,
    ) -> None:
        super().__init__([], Pin("0.1.0", DIGEST, None))
        self.diagnostics = diagnostics
        self.places = places
        self.evaluate = evaluate
        self.admits = admits or self.reference
        self.requests: list[tuple[str, Json]] = []

    @staticmethod
    def reference(value: Json, schema: Json) -> Json:
        """The engine's membership, decided here by the reference's."""
        found = problem(value, schema)
        if found is None:
            return {"valid": True, "diagnostics": []}
        return {
            "valid": False,
            "diagnostics": [
                {
                    "code": "PGS099",
                    "severity": "error",
                    "pointer": found.pointer,
                    "message": f"{found.reason}.",
                }
            ],
        }

    def call(self, function: str, given: Json) -> Json:
        self.requests.append((function, given))
        if function == "admits":
            assert isinstance(given, dict)
            return self.admits(given["value"], given["schema"])
        if function == "validate":
            outcome = "invalid" if self.diagnostics else "valid"
            return {"outcome": outcome, "diagnostics": self.diagnostics}
        if function == "scopes":
            return self.places
        assert isinstance(given, dict)
        return self.evaluate(given)


STEPS: Json = {
    "type": "object",
    "properties": {
        "measure": {
            "type": "object",
            "properties": {
                "output": {
                    "type": "object",
                    "properties": {"vialId": {"type": "string"}, "ph": {"type": "number"}},
                    "required": ["vialId", "ph"],
                    "additionalProperties": False,
                }
            },
            "required": ["output"],
            "additionalProperties": False,
        }
    },
    "required": ["measure"],
    "additionalProperties": False,
}
PLACES: Json = [
    {
        "manifest": "processes/check-vial.yaml",
        "pointer": "/spec/steps/measure/with",
        "variables": {"input": {}, "steps": {}},
        "requires": None,
        "form": "manifest-string",
    },
    {
        "manifest": "processes/check-vial.yaml",
        "pointer": "/spec/steps/done/output",
        "variables": {"input": {"type": "object"}, "steps": STEPS},
        "requires": None,
        "form": "manifest-string",
    },
]


def _by_ph(given: dict[str, Json]) -> Json:
    """The engine's evaluation of `steps.measure.output.ph < 7.0`."""
    variables = given["variables"]
    assert isinstance(variables, dict)
    steps = variables["steps"]
    assert isinstance(steps, dict)
    value = steps["value"]
    assert isinstance(value, dict)
    ph = value["measure"]["output"]["ph"]  # type: ignore[index, call-overload]
    return {"outcome": "value", "value": ph < 7, "type": {"type": "boolean"}}  # type: ignore[operator]


def _check(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: Engine,
    files: dict[str, str] | None = None,
) -> tuple[bool, dict[str, bool | None], list[dict[str, Json]]]:
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    task = load_task(VIAL)
    result = check_solution(
        VIAL, "cel", files or task.solution("cel"), spec_root=SPEC_ROOT, backend=PROCESSGRID
    )
    assert_diagnostics(result.diagnostics)
    return result.solved, dict(result.checks), list(result.diagnostics)


def test_a_solution_the_engine_accepts_and_evaluates_right_is_solved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stand_in = StandIn([], PLACES, _by_ph)
    solved, _, diagnostics = _check(monkeypatch, stand_in)
    assert (solved, diagnostics) == (True, [])
    validate = stand_in.requests[0]
    assert validate[0] == "validate"
    assert isinstance(validate[1], dict)
    assert validate[1]["manifests"] == {}
    files = validate[1]["files"]
    assert isinstance(files, dict)
    assert sorted(files) == ["processes/check-vial.yaml", "skills/measure-ph.yaml"]
    evaluations = [g for f, g in stand_in.requests if f == "evaluate"]
    assert len(evaluations) == 3
    first = evaluations[0]
    assert isinstance(first, dict)
    assert first["form"] == "member"
    assert first["expression"] == "${ steps.measure.output.ph < 7.0 }"
    variables = first["variables"]
    assert isinstance(variables, dict)
    assert sorted(variables) == ["steps"]


DESCRIPTOR_TEXT = (
    "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: lab\n"
    "  version: 1.0.0\nspec: {}\n"
)


def test_a_descriptor_at_the_root_is_given_as_a_file_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stand_in = StandIn([], PLACES, _by_ph)
    files = {**load_task(VIAL).solution("cel"), "processgrid.yaml": DESCRIPTOR_TEXT}
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    EngineChecker(load_task(VIAL), "cel", SPEC_ROOT).validity(files)
    function, given = stand_in.requests[0]
    assert function == "validate"
    assert given == {"manifests": {}, "files": files}


@pytest.mark.parametrize(
    "text",
    [
        "metadata: [unclosed\n",  # not YAML
        "- a list\n",  # not a mapping
        "value: .nan\n",  # not JSON data
        "---\na: 1\n---\nb: 2\n",  # two documents
    ],
)
def test_a_descriptor_that_cannot_be_read_is_a_file_alone(text: str) -> None:
    files = {"processgrid.yaml": text, "processes/p.yaml": "kind: Process\n"}
    assert validation_given(files) == {"manifests": {}, "files": files}


def test_only_the_descriptor_at_the_root_is_embedded() -> None:
    files = {"lab/processgrid.yaml": DESCRIPTOR_TEXT, "processes/processgrid.yaml": DESCRIPTOR_TEXT}
    assert validation_given(files) == {"manifests": {}, "files": files}


def test_the_engines_diagnostics_are_the_diagnostics_of_validity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found: Json = {
        "code": "PGX202",
        "severity": "error",
        "pointer": "/spec/steps/done/output/acidic",
        "source": "processes/check-vial.yaml",
        "message": "The field 'hp' does not exist.",
        "actual": "hp",
        "span": {"start": 23, "end": 25},
    }
    solved, checks, diagnostics = _check(monkeypatch, StandIn([found], PLACES, _by_ph))
    assert not solved
    assert checks == {"validity": False, "assertions": True, "behaviour": False}
    # The entry on the string the engine rejected is not run again: its mistake is reported.
    assert diagnostics == [found]


def test_a_manifest_the_engine_cannot_read_has_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    unreadable: Json = {
        "code": "PGV001",
        "severity": "error",
        "pointer": "",
        "source": "processes/check-vial.yaml",
        "message": "Line 3: the file is not YAML.",
    }
    files = {"processes/check-vial.yaml": "a: [", "notes.json": "{", "data.json": '{"a": 1}'}
    solved, checks, diagnostics = _check(monkeypatch, StandIn([unreadable], [], _by_ph), files)
    assert not solved
    assert checks == {"validity": False, "assertions": False, "behaviour": False}
    assert diagnostics == [unreadable]


def test_a_schema_violation_keeps_the_data_for_the_assertions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid: Json = {
        "code": "PGS005",
        "severity": "error",
        "pointer": "/spec/x",
        "source": "processes/check-vial.yaml",
        "message": "x is not allowed.",
    }
    solved, checks, _ = _check(monkeypatch, StandIn([invalid], [], _by_ph))
    assert not solved
    assert checks == {"validity": False, "assertions": True, "behaviour": False}


def _codes(diagnostics: list[dict[str, Json]]) -> list[Json]:
    return [d["code"] for d in diagnostics]


@pytest.mark.parametrize(
    ("answer", "code", "message"),
    [
        ({"outcome": "value", "value": True, "type": {}}, "PGB003", "gives true, which is not"),
        ({"outcome": "absent", "type": {}}, "PGB003", "the value is absent"),
        (
            {"outcome": "evaluation-error", "diagnostics": [{"code": "PGX301", "message": "no"}]},
            "PGB004",
            "ends in an error: PGX301: no",
        ),
        (
            {"outcome": "type-error", "diagnostics": [{"code": "PGX202", "message": "no x"}]},
            "PGB005",
            "cannot be checked: PGX202: no x",
        ),
        ({"outcome": "type-error", "diagnostics": []}, "PGB005", "gave no diagnostic"),
    ],
)
def test_each_outcome_of_an_evaluation_is_judged(
    monkeypatch: pytest.MonkeyPatch, answer: Json, code: str, message: str
) -> None:
    solved, checks, diagnostics = _check(monkeypatch, StandIn([], PLACES, lambda _: answer))
    assert not solved
    assert checks["behaviour"] is False
    assert code in _codes(diagnostics)
    assert any(message in str(d["message"]) for d in diagnostics), diagnostics


def test_a_given_the_engine_rejects_cannot_be_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    def rejected(_: dict[str, Json]) -> Json:
        raise RejectedError("the value is not of its type")

    _, _, diagnostics = _check(monkeypatch, StandIn([], PLACES, rejected))
    assert _codes(diagnostics) == ["PGB005", "PGB005", "PGB005"]
    assert "the value is not of its type" in str(diagnostics[0]["message"])


def test_an_evaluation_without_an_outcome_is_a_broken_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(BackendError, match="gave no outcome"):
        _check(monkeypatch, StandIn([], PLACES, lambda _: {"outcome": "maybe"}))


def test_validation_without_diagnostics_is_a_broken_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(StandIn):
        def call(self, function: str, given: Json) -> Json:
            return {} if function == "validate" else super().call(function, given)

    with pytest.raises(BackendError, match="gave no diagnostics"):
        _check(monkeypatch, Broken([], PLACES, _by_ph))


def test_a_string_outside_every_place_holds_no_expression(monkeypatch: pytest.MonkeyPatch) -> None:
    solved, _, diagnostics = _check(monkeypatch, StandIn([], [PLACES[0], "junk"], _by_ph))  # type: ignore[index]
    assert not solved
    assert _codes(diagnostics) == ["PGB005"]
    assert "holds no expression" in str(diagnostics[0]["message"])


def test_case_values_that_do_not_fit_the_derived_types_cannot_be_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    places: Json = [
        {
            "manifest": "processes/check-vial.yaml",
            "pointer": "/spec/steps/done/output/acidic",
            "variables": {"steps": json.loads(json.dumps(STEPS).replace('"number"', '"string"'))},
            "requires": None,
            "form": "manifest-string",
        }
    ]
    _, _, diagnostics = _check(monkeypatch, StandIn([], places, _by_ph))
    assert _codes(diagnostics) == ["PGB005"]
    assert "does not fit the types" in str(diagnostics[0]["message"])


def test_a_whole_place_is_read_in_the_form_the_engine_gives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    places: Json = [
        {
            "manifest": "processes/check-vial.yaml",
            "pointer": "/spec/steps/done/output/acidic",
            "variables": {"steps": STEPS},
            "requires": "bool",
            "form": "manifest-string",
        }
    ]
    stand_in = StandIn([], places, _by_ph)
    solved, _, _ = _check(monkeypatch, stand_in)
    assert solved
    forms = [g["form"] for f, g in stand_in.requests if f == "evaluate" and isinstance(g, dict)]
    assert forms == ["manifest-string"] * 3


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ({"outcome": "evaluation-error", "diagnostics": []}, None),
        ({"outcome": "value", "value": 1, "type": {}}, "gives 1, not an error"),
        ({"outcome": "absent", "type": {}}, "gives no value, not an error"),
    ],
)
def test_a_case_that_requires_an_error(
    monkeypatch: pytest.MonkeyPatch, answer: Json, problem: str | None
) -> None:
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), StandIn([], [], lambda _: answer))
    checker = EngineChecker(load_task(VIAL), "cel", SPEC_ROOT)
    found = checker.engine_case("${ x }", "manifest-string", {}, Case({"x": 1}, None, True))
    if problem is None:
        assert found is None
    else:
        assert found is not None
        assert found[0] == "PGB004"
        assert problem in found[1]


def test_a_package_the_engine_does_not_decide_in_time_is_judged_by_pgb007(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hanging = Engine([sys.executable, str(FAKE), "hang"], Pin("0.1.0", DIGEST, None), timeout=0.5)
    try:
        solved, checks, diagnostics = _check(monkeypatch, hanging)
    finally:
        hanging.close()
    assert not solved
    assert checks == {"validity": None, "assertions": None, "behaviour": None}
    assert [(d["code"], d["source"], d["pointer"]) for d in diagnostics] == [
        ("PGB007", "processes/check-vial.yaml", "")
    ]
    message = str(diagnostics[0]["message"])
    assert "The checker could not decide: the engine did not answer `validate`" in message
    assert "not a mistake of the solution" in message


def test_a_timeout_is_reported_on_an_output_the_solution_returned() -> None:
    task = load_task(VIAL)
    checker = EngineChecker(task, "cel", SPEC_ROOT)
    checker.task = replace(task, outputs=("processes/other.yaml", *task.outputs))
    checker.returned = frozenset(task.outputs)
    assert checker.timed_out(EngineTimeoutError("late"))["source"] == task.outputs[0]
    checker.returned = frozenset()
    assert checker.timed_out(EngineTimeoutError("late"))["source"] == "processes/other.yaml"
    checker.task = replace(task, outputs=())
    assert checker.timed_out(EngineTimeoutError("late"))["source"] == "task.yaml"


def test_a_case_the_engine_does_not_evaluate_in_time_is_pgb007(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def late(_: dict[str, Json]) -> Json:
        raise EngineTimeoutError("the engine did not answer `evaluate` within 5 s")

    solved, checks, diagnostics = _check(monkeypatch, StandIn([], PLACES, late))
    assert not solved
    assert checks == {"validity": True, "assertions": True, "behaviour": None}
    assert {str(d["code"]) for d in diagnostics} == {"PGB007"}
    assert all("The checker could not decide" in str(d["message"]) for d in diagnostics)


# Membership: the engine decides whether a value is valid against a type.

PATTERN_INPUT: dict[str, Json] = {
    "type": "object",
    "properties": {"code": {"type": "string", "pattern": SLOW_PATTERN}},
    "required": ["code"],
    "additionalProperties": False,
}
PROBE_PLACES: Json = [
    {
        "manifest": PROBE,
        "pointer": "/spec/steps/done/output",
        "variables": {"input": PATTERN_INPUT, "steps": {}},
        "requires": None,
        "form": "manifest-string",
    }
]


def _probe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stand_in: StandIn, scope: dict[str, Json]
) -> tuple[bool, dict[str, bool | None], list[dict[str, Json]]]:
    task, solution = probe_task(tmp_path / "probe", PATTERN_INPUT, scope)
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    files = {PROBE: (solution / PROBE).read_text(encoding="utf-8")}
    result = check_solution(task, "cel", files, spec_root=SPEC_ROOT, backend=PROCESSGRID)
    assert_diagnostics(result.diagnostics)
    return result.solved, dict(result.checks), list(result.diagnostics)


def _no_pattern_here(pattern: str) -> str:
    raise AssertionError(f"the pattern {pattern} was matched outside the engine")


def test_the_engine_decides_every_membership_and_no_pattern_is_matched_here(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked: list[tuple[Json, Json]] = []

    def admits(value: Json, schema: Json) -> Json:
        asked.append((value, schema))
        valid = not (isinstance(value, dict) and value.get("code") == SLOW_VALUE)
        return {
            "valid": valid,
            "diagnostics": []
            if valid
            else [
                {
                    "code": "PGS014",
                    "severity": "error",
                    "pointer": "/code",
                    "message": "String does not match the required pattern.",
                }
            ],
        }

    stand_in = StandIn([], PROBE_PLACES, lambda _: {"outcome": "value", "value": True}, admits)
    monkeypatch.setattr(instances, "portable_regex", _no_pattern_here)
    solved, checks, diagnostics = _probe(monkeypatch, tmp_path, stand_in, {"input": {"code": "a"}})
    assert (solved, checks, diagnostics) == (
        True,
        {"validity": True, "assertions": True, "behaviour": True},
        [],
    )
    # The assertion `rejects` and the case's input, each against the type of the solution.
    assert asked == [({"code": SLOW_VALUE}, PATTERN_INPUT), ({"code": "a"}, PATTERN_INPUT)]
    solved, _, diagnostics = _probe(
        monkeypatch, tmp_path, stand_in, {"input": {"code": SLOW_VALUE}}
    )
    assert not solved
    assert [(d["code"], d["pointer"]) for d in diagnostics] == [
        ("PGB005", "/spec/steps/done/output/ok")
    ]
    message = str(diagnostics[0]["message"])
    assert "at input.code, PGS014: String does not match the required pattern." in message


def test_a_membership_the_engine_does_not_decide_in_time_is_pgb007(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def late(_value: Json, _schema: Json) -> Json:
        raise EngineTimeoutError("the engine did not answer `admits` within 5 seconds")

    stand_in = StandIn([], PROBE_PLACES, lambda _: {"outcome": "value", "value": True}, late)
    solved, checks, diagnostics = _probe(monkeypatch, tmp_path, stand_in, {"input": {"code": "a"}})
    assert not solved
    assert checks == {"validity": True, "assertions": None, "behaviour": None}
    assert [(d["code"], d["pointer"]) for d in diagnostics] == [
        ("PGB007", "/spec/input"),
        ("PGB007", "/spec/steps/done/output/ok"),
    ]
    assert all("did not answer `admits`" in str(d["message"]) for d in diagnostics)
    assert not any(f == "evaluate" for f, _ in stand_in.requests)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"valid": False, "diagnostics": []}, "the engine does not admit the value"),
        (
            {"valid": False, "diagnostics": [{"code": "PGS016", "message": "Too small."}]},
            "PGS016: Too small",
        ),
    ],
)
def test_a_value_the_engine_does_not_admit_has_its_reason(
    monkeypatch: pytest.MonkeyPatch, answer: Json, reason: str
) -> None:
    stand_in = StandIn([], [], _by_ph, lambda _value, _schema: answer)
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    found = EngineChecker(load_task(VIAL), "cel", SPEC_ROOT).member(1, {"minimum": 2})
    assert found is not None
    assert (found.pointer, found.reason) == ("", reason)


def test_a_type_the_engine_rejects_admits_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def rejected(_value: Json, _schema: Json) -> Json:
        raise RejectedError("a reference does not resolve")

    stand_in = StandIn([], [], _by_ph, rejected)
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    found = EngineChecker(load_task(VIAL), "cel", SPEC_ROOT).member(1, {"$ref": "#/x"})
    assert found is not None
    assert found.reason == "the type cannot be checked: a reference does not resolve"


def test_a_membership_without_a_verdict_is_a_broken_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in = StandIn([], [], _by_ph, lambda _value, _schema: {"valid": "maybe"})
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), stand_in)
    with pytest.raises(BackendError, match="membership gave no verdict"):
        EngineChecker(load_task(VIAL), "cel", SPEC_ROOT).member(1, {})


# Exact numbers between the checker and the engine.

EXACT = "1.0000000000000001"
"""A number that a binary float rounds to 1."""


def test_jsondata_reads_and_writes_numbers_exactly_when_asked() -> None:
    assert load_yaml("a: 1.0000000000000001\nb: 2\nc: .5\n", exact=True) == {
        "a": Decimal(EXACT),
        "b": 2,
        "c": Decimal("0.5"),
    }
    assert load_yaml("a: 1.0000000000000001\n") == {"a": 1.0}
    infinite = load_yaml("a: -.inf\nb: .NaN\n", exact=True)
    assert isinstance(infinite, dict)
    assert infinite["a"] == float("-inf")
    assert isinstance(infinite["b"], float)
    exact: object = load_json('{"a": 1.0000000000000001}', exact=True)
    assert exact == {"a": Decimal(EXACT)}
    assert load_json('{"a": 1.0000000000000001}') == {"a": 1.0}


@pytest.mark.parametrize(
    "value",
    [{"b": [1, 2.5, None, True, "é"], "a": {"x": "y"}}, [], {}, "text", 0.1, {1: "x", None: "y"}],
)
def test_dumps_writes_data_without_decimals_as_json_does(value: object) -> None:
    for sort_keys in (False, True):
        for ensure_ascii in (False, True):
            if sort_keys and value == {1: "x", None: "y"}:
                continue  # keys of two types cannot be sorted
            expected = json.dumps(value, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
            assert dumps(value, sort_keys=sort_keys, ensure_ascii=ensure_ascii) == expected


def test_dumps_writes_decimals_as_they_are_written() -> None:
    value = {"b": [Decimal(EXACT), 1, "é"], "a": Decimal("1E+3"), 2: (Decimal("0.5"),)}
    assert dumps(value) == '{"b": [1.0000000000000001, 1, "é"], "a": 1E+3, "2": [0.5]}'
    assert dumps(value, sort_keys=True, ensure_ascii=True) == (
        '{"2": [0.5], "a": 1E+3, "b": [1.0000000000000001, 1, "\\u00e9"]}'
    )
    with pytest.raises(ValueError, match="not a JSON number"):
        dumps([Decimal("NaN")])
    assert plain({"a": [Decimal(EXACT), (Decimal("2.5"),)], "b": 1}) == {"a": [1.0, (2.5,)], "b": 1}


def test_numbers_pass_between_the_checker_and_the_engine_exactly() -> None:
    engine = _fake("serve")
    try:
        given: Json = {"files": {}, "now": Decimal(EXACT)}  # type: ignore[dict-item]
        echoed = engine.call("validate", given)
        assert isinstance(echoed, dict)
        assert str(echoed["now"]) == EXACT
        with pytest.raises(BackendError, match="cannot be written as JSON"):
            engine.call("validate", {"now": Decimal("Infinity")})  # type: ignore[dict-item]
    finally:
        engine.close()


@pytest.mark.parametrize(
    ("value", "solved"),
    [
        # Rounded, the bound would be 1, and 1 would fit it.
        ("1", False),
        # Rounded, the value would be 1, and would not fit the bound.
        (EXACT, True),
    ],
)
def test_a_scope_keeps_the_engines_exact_bound_to_the_evaluation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str, solved: bool
) -> None:
    input_type: dict[str, Json] = {
        "type": "object",
        "properties": {"n": {"type": "number", "minimum": "MINIMUM"}},
        "required": ["n"],
    }
    task, solution = probe_task(
        tmp_path / "probe",
        input_type,
        {"input": {"n": "VALUE"}},
        literals={"MINIMUM": EXACT, "VALUE": value},
    )
    engine = Engine([sys.executable, str(FAKE), "exact"], Pin("0.1.0", DIGEST, None))
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), engine)
    try:
        files = {PROBE: (solution / PROBE).read_text(encoding="utf-8")}
        result = check_solution(task, "cel", files, spec_root=SPEC_ROOT, backend=PROCESSGRID)
    finally:
        engine.close()
    assert_diagnostics(result.diagnostics)
    assert result.solved is solved, result.diagnostics
    if not solved:
        assert [d["code"] for d in result.diagnostics] == ["PGB005"]
        assert f"at input.n, PGS016: Number is out of range: less than {EXACT}" in str(
            result.diagnostics[0]["message"]
        )


@pytest.mark.parametrize(("expect", "problem"), [(EXACT, None), ("1", "PGB003")])
def test_a_value_of_the_engine_is_compared_exactly(
    monkeypatch: pytest.MonkeyPatch, expect: str, problem: str | None
) -> None:
    answer: Json = {"outcome": "value", "value": Decimal(EXACT)}  # type: ignore[dict-item]
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), StandIn([], [], lambda _: answer))
    checker = EngineChecker(load_task(VIAL), "cel", SPEC_ROOT)
    case = Case({"x": 1}, Decimal(expect), False)  # type: ignore[arg-type]
    found = checker.engine_case("${ x }", "manifest-string", {}, case)
    assert (found[0] if found else None) == problem
    if found is not None:
        assert f"gives {EXACT}, which" in found[1]


def test_the_diagnostics_of_a_result_are_plain_data(monkeypatch: pytest.MonkeyPatch) -> None:
    found: Json = {
        "code": "PGS016",
        "severity": "error",
        "pointer": "/spec/x",
        "source": "processes/check-vial.yaml",
        "message": "Too small.",
        "expected": Decimal("6.5"),  # type: ignore[dict-item]
    }
    _, _, diagnostics = _check(monkeypatch, StandIn([found], PLACES, _by_ph))
    assert diagnostics[0]["expected"] == 6.5
    assert type(diagnostics[0]["expected"]) is float


# An undecided check proves nothing.


def test_a_decided_failure_decides_a_check_that_has_an_undecided_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[None] = []

    def evaluate(given: dict[str, Json]) -> Json:
        calls.append(None)
        if len(calls) == 1:
            raise EngineTimeoutError("late")
        if len(calls) == 2:
            return {"outcome": "value", "value": True}
        return _by_ph(given)

    solved, checks, diagnostics = _check(monkeypatch, StandIn([], PLACES, evaluate))
    assert not solved
    assert checks == {"validity": True, "assertions": True, "behaviour": False}
    assert _codes(diagnostics) == ["PGB007", "PGB003"]


def test_an_undecided_result_says_so_in_its_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def late(_: dict[str, Json]) -> Json:
        raise EngineTimeoutError("late")

    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), StandIn([], PLACES, late))
    task = load_task(VIAL)
    result = check_solution(
        VIAL, "cel", task.solution("cel"), spec_root=SPEC_ROOT, backend=PROCESSGRID
    )
    assert result.undecided
    data = result.to_json()
    assert data["undecided"] is True
    assert data["solved"] is False
    assert data["checks"] == {"validity": True, "assertions": True, "behaviour": None}


MARK = "# the checker cannot decide this member\n"


class Undecided(StandIn):
    """The stand-in, missing its deadline on a member whose files hold `MARK`."""

    def __init__(self, phase: str) -> None:
        super().__init__([], PLACES, self.vial)
        self.phase = phase
        self.marked = False

    def call(self, function: str, given: Json) -> Json:
        if function == "validate":
            assert isinstance(given, dict)
            files = given["files"]
            assert isinstance(files, dict)
            self.marked = any(MARK in str(text) for text in files.values())
            if self.marked and self.phase == "validity":
                raise EngineTimeoutError("the engine did not answer `validate` within 5 seconds")
        if function == "evaluate" and self.marked and self.phase == "evaluation":
            raise EngineTimeoutError("the engine did not answer `evaluate` within 5 seconds")
        return super().call(function, given)

    @staticmethod
    def vial(given: dict[str, Json]) -> Json:
        """`ph < 7.0`, or `ph <= 7.0` where the expression says so."""
        variables = given["variables"]
        assert isinstance(variables, dict)
        ph = variables["steps"]["value"]["measure"]["output"]["ph"]  # type: ignore[call-overload, index]
        value = ph <= 7 if "<=" in str(given["expression"]) else ph < 7  # type: ignore[operator]
        return {"outcome": "value", "value": value, "type": {"type": "boolean"}}


def _undecided_task_set(tmp_path: Path, target: str) -> Path:
    """The vial task with a reference, an alternative and a wrong solution expecting only a
    failed behaviour; the files of `target` hold `MARK`."""
    tasks = tmp_path / "tasks"
    directory = tasks / "change" / VIAL.name
    shutil.copytree(VIAL, directory)
    shutil.rmtree(directory / "wrong" / "misspelt-field")
    alternative = directory / "alternatives" / "alternative"
    shutil.copytree(directory / "solutions" / "cel", alternative / "cel")
    (alternative / "expect.yaml").write_text("check: none\n", encoding="utf-8")
    members = {
        "reference": directory / "solutions" / "cel",
        "alternative": alternative / "cel",
        "boundary": directory / "wrong" / "boundary" / "cel",
    }
    assert (directory / "wrong" / "boundary" / "expect.yaml").read_text() == "check: behaviour\n"
    path = members[target] / "processes" / "check-vial.yaml"
    path.write_text(path.read_text(encoding="utf-8") + MARK, encoding="utf-8")
    return tasks


@pytest.mark.parametrize("phase", ["validity", "evaluation"])
@pytest.mark.parametrize("target", ["reference", "alternative", "boundary"])
def test_an_undecided_member_is_never_a_verdict_of_the_task_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, phase: str, target: str
) -> None:
    tasks = _undecided_task_set(tmp_path, target)
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), Undecided(phase))
    table = judge_task_set(tasks, "cel", checker_of(PROCESSGRID, SPEC_ROOT))
    summary = cast("dict[str, Json]", table["summary"])
    assert (summary["disagreements"], summary["undecided"], summary["eligible"]) == (1, 1, False)
    rows = cast("list[dict[str, Any]]", table["tasks"])
    members = {member["name"]: member for member in rows[0]["members"]}
    assert sorted(members) == ["alternative", "boundary", "reference"]
    undecided = members[target]
    assert undecided["undecided"] is True
    assert undecided["agrees"] is False
    assert str(undecided["problem"]).startswith("undecided: the checker could not decide")
    expected = (
        {"validity": None, "assertions": None, "behaviour": None}
        if phase == "validity"
        else {"validity": True, "assertions": True, "behaviour": None}
    )
    assert undecided["checks"] == expected
    assert all(m["agrees"] and "undecided" not in m for n, m in members.items() if n != target)


def test_the_task_set_command_names_an_undecided_member(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tasks = _undecided_task_set(tmp_path, "boundary")
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(SPEC_ROOT))
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), Undecided("evaluation"))
    arguments = ["task-set", "--language", "cel", "--backend", "processgrid", "--tasks", str(tasks)]
    assert main(arguments) == 1
    out = capsys.readouterr().out
    assert (
        "UNDECIDED flag-acidic-vial wrong boundary: "
        "undecided: the checker could not decide behaviour (PGB007)"
    ) in out
    assert "1 disagreements, 1 of them undecided" in out


# The command.


def _root(tmp_path: Path) -> Path:
    """A directory the checker takes for a checkout of the specification."""
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "index.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "pyproject.toml").write_text("", encoding="utf-8")
    return tmp_path


def test_the_command_says_whether_the_engine_is_available(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(root))
    content = b"the pinned wheel"
    project = _project(project_of(root), digest=hashlib.sha256(content).hexdigest())
    monkeypatch.setenv(TIMEOUT_VARIABLE, "2.5")
    assert main(["engine"]) == 1
    out = capsys.readouterr().out
    assert "processgrid 0.1.0, sha256" in out
    assert "from wheel, a deadline of 2.5 seconds a request" in out
    assert "not available: the wheel of processgrid 0.1.0 is not on this machine" in out
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(content)
    assert main(["engine"]) == 0
    assert capsys.readouterr().out.endswith("available\n")


def test_the_command_fails_on_a_broken_pin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(root))
    _project(project_of(root), required="processgrid==0.2.0")
    assert main(["engine"]) == 2
    assert "requires processgrid 0.2.0" in capsys.readouterr().err


def test_the_command_fails_on_a_wheel_with_another_hash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(root))
    project = _project(project_of(root))
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(b"another wheel")
    assert main(["engine"]) == 2
    captured = capsys.readouterr()
    assert "processgrid 0.1.0, sha256" in captured.out
    assert "not available" not in captured.out
    assert "the pin is broken: " in captured.err
    assert f"and the lock pins {DIGEST}" in captured.err


def test_the_command_skips_without_uv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _root(tmp_path)
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(root))
    content = b"the pinned wheel"
    project = _project(project_of(root), digest=hashlib.sha256(content).hexdigest())
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(content)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert main(["engine"]) == 1
    assert capsys.readouterr().out.endswith("not available: uv is not installed\n")


def test_a_check_with_the_engine_from_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(ENGINES, project_of(SPEC_ROOT).resolve(), StandIn([], PLACES, _by_ph))
    assert main([str(VIAL), "--language", "cel", "--backend", "processgrid"]) == 0
    assert '"solved": true' in capsys.readouterr().out
