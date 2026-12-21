"""The `processgrid` backend: validity and the behaviour of CEL expressions, decided by the engine.

The engine runs in the environment of its own uv project,
`benchmarks/authoring/backend-processgrid/`, which pins it by version and by the SHA-256 of its
wheel: its `uv.lock` holds both, and is the one place they are read from. The checker starts the
project's command once and speaks to it by the
protocol of JSON lines described in the benchmark's README: each request names a function of
`processgrid.checking` — `validate`, `scopes` or `evaluate` — and gives it the `given` of a
conformance case; the answer is what such a case expects of an engine.

With this backend a solution is checked so:

- **Validity.** Every file of the package goes to `validate` as a file of `given.files`, so that
  the engine reads the manifests itself, and its diagnostics, in the specification's format, are
  the diagnostics of validity. The descriptor at the root is given embedded as well, when it can
  be read (`validation_given`).
- **Behaviour.** The string a behaviour entry names is found among the places `scopes` gives for
  its file, the innermost place that holds it; the place gives the schema of each variable as
  static validation derives it. Each case goes to `evaluate` as an expression case of the form
  `member` when the string is the value of a member inside the place, and of the place's form
  otherwise, with the variables the case gives, typed by the place (and by the task's `types`
  where the engine does not know a type), `steps` narrowed to the steps the case gives.
- **Assertions** are this checker's, as with every backend.

Each request has a deadline, `AUTHORING_CHECKER_ENGINE_TIMEOUT` seconds (`DEFAULT_TIMEOUT` when
the variable is not set); starting the engine, its first request included, has
`START_TIMEOUT`. An engine that misses the deadline of a request is killed and started again for
the next one, and what it was asked is judged by `PGB007`: the checker could not decide, which is
not a mistake of the solution's. An engine that does not start in time is a `BackendError`.
"""

from __future__ import annotations

import atexit
import contextlib
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, cast

import yaml

from authoring_checker.check import (
    Checker,
    CheckResult,
    Validity,
    disagreement,
    narrow,
    rename_item,
    render,
)
from authoring_checker.jsondata import Json, json_equal, load_yaml, resolve
from authoring_checker.report import JsonDiagnostic, make
from authoring_checker.task import Behaviour, Case

ENGINE = "processgrid"
PROJECT = Path("benchmarks") / "authoring" / "backend-processgrid"
COMMAND = "authoring-backend-processgrid"
READING = frozenset({"PGV001", "PGV002", "PGV003"})
MANIFEST_SUFFIXES = (".yaml", ".yml")
DESCRIPTOR = "processgrid.yaml"
_REQUIREMENT = re.compile(r"^\s*processgrid\s*==\s*([^\s;,]+)\s*$")
TIMEOUT_VARIABLE = "AUTHORING_CHECKER_ENGINE_TIMEOUT"
DEFAULT_TIMEOUT = 5.0
"""Seconds the engine has to answer one request, unless `AUTHORING_CHECKER_ENGINE_TIMEOUT` says."""
START_TIMEOUT = 120.0
"""Seconds the engine has to start and describe itself: uv may install its environment first."""


class BackendError(RuntimeError):
    """The engine cannot be used: its pin, its wheel or its process is not as it must be."""


class EngineTimeoutError(BackendError):
    """The engine did not answer a request within its deadline; it has been killed."""


class RejectedError(ValueError):
    """The engine rejected a `given`, as its case format rejects it."""


@dataclass(frozen=True)
class Pin:
    """The engine a backend project pins: its version and the SHA-256 of its wheel."""

    version: str
    sha256: str
    wheel: Path | None
    """The local wheel the lock names, or None when the lock takes it from a package index."""

    def to_json(self) -> dict[str, Json]:
        """The pin as the runner records it."""
        return {
            "name": ENGINE,
            "version": self.version,
            "sha256": self.sha256,
            "source": "index" if self.wheel is None else "wheel",
        }


def project_of(spec_root: Path) -> Path:
    """The backend project of the specification's checkout."""
    return spec_root / PROJECT


def read_pin(project: Path) -> Pin:
    """The pin of a backend project, from its `uv.lock`, checked against its `pyproject.toml`.

    Raises `BackendError` when either file is missing or unreadable, when the lock does not hold
    the engine with exactly one wheel and its hash, or when the requirement of `pyproject.toml`
    names another version than the lock.
    """
    lock_path = project / "uv.lock"
    pyproject_path = project / "pyproject.toml"
    try:
        lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise BackendError(f"the pin of the engine cannot be read in {project}: {error}") from error
    packages = cast("list[Any]", lock.get("package", []))
    entries = [p for p in packages if _member(p, "name") == ENGINE]
    if len(entries) != 1:
        raise BackendError(f"{lock_path} pins {len(entries)} packages named {ENGINE}, not one")
    entry = cast("dict[str, Any]", entries[0])
    version: Any = entry.get("version")
    wheels: Any = entry.get("wheels")
    if (
        not isinstance(version, str)
        or not isinstance(wheels, list)
        or len(cast("Any", wheels)) != 1
    ):
        raise BackendError(f"{lock_path} does not pin one wheel of {ENGINE} with its version")
    wheel = cast("dict[str, Any]", wheels[0])
    digest = str(wheel.get("hash", ""))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise BackendError(f"{lock_path} gives no SHA-256 for the wheel of {ENGINE}")
    dependencies = cast(
        "list[Any]", cast("Any", pyproject).get("project", {}).get("dependencies", [])
    )
    requirements = [
        found.group(1)
        for item in dependencies
        if (found := _REQUIREMENT.match(str(item))) is not None
    ]
    if requirements != [version]:
        required = requirements[0] if requirements else "no exact version"
        raise BackendError(
            f"{pyproject_path} requires {ENGINE} {required} and {lock_path} pins {version}: "
            "run `uv lock` in the backend project"
        )
    source: Any = entry.get("source")
    path = _member(source, "path")
    local = project / path if isinstance(path, str) else None
    return Pin(version, digest.removeprefix("sha256:"), local)


def _member(value: object, name: str) -> Any:  # noqa: ANN401 - a member of TOML data
    """The member `name` of a table of TOML data, or None."""
    return cast("dict[str, Any]", value).get(name) if isinstance(value, dict) else None


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file, in hexadecimal."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def unavailable(project: Path) -> str | None:
    """Why the engine of a backend project cannot be used here, or None when it can.

    Only what this machine lacks is a reason: the wheel the lock names, or uv. A pin that cannot
    be read, and a wheel whose SHA-256 is not the one the lock pins, are a broken pin, and raise
    `BackendError`.
    """
    pin = read_pin(project)
    if pin.wheel is not None:
        if not pin.wheel.is_file():
            return (
                f"the wheel of {ENGINE} {pin.version} is not on this machine: put "
                f"{pin.wheel.name} into {pin.wheel.parent} (benchmarks/authoring/README.md, "
                "The processgrid backend)"
            )
        found = sha256_of(pin.wheel)
        if found != pin.sha256:
            raise BackendError(
                f"the pin is broken: {pin.wheel} has the SHA-256 {found}, and the lock pins "
                f"{pin.sha256}"
            )
    if shutil.which("uv") is None:
        return "uv is not installed"
    return None


def timeout_from(environment: Mapping[str, str]) -> float:
    """The deadline of a request, in seconds: `AUTHORING_CHECKER_ENGINE_TIMEOUT`, or the default.

    Raises `BackendError` when the variable is set to anything but a positive number.
    """
    text = environment.get(TIMEOUT_VARIABLE)
    if text is None or not text.strip():
        return DEFAULT_TIMEOUT
    try:
        seconds = float(text)
    except ValueError:
        seconds = 0.0
    if not 0 < seconds < float("inf"):
        raise BackendError(f"{TIMEOUT_VARIABLE} is {text!r}, not a positive number of seconds")
    return seconds


class Engine:
    """The engine's process: started once, asked one request at a time, each with a deadline.

    An engine that misses the deadline of a request is killed, `EngineTimeoutError` is raised,
    and the next request starts it again.
    """

    def __init__(
        self,
        command: list[str],
        pin: Pin,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        start_timeout: float = START_TIMEOUT,
    ) -> None:
        self.command = command
        self.pin = pin
        self.timeout = timeout
        self.start_timeout = start_timeout
        self._process: subprocess.Popen[str] | None = None
        self._errors: IO[str] | None = None
        self._lines: queue.Queue[str] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._next = 0
        self.version = ""

    def _start(self) -> subprocess.Popen[str]:
        if self._process is not None:
            return self._process
        self._errors = tempfile.TemporaryFile(mode="w+", encoding="utf-8")  # noqa: SIM115 - kept open with the process
        try:
            self._process = subprocess.Popen(  # noqa: S603 - the command of the backend project
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._errors,
                text=True,
                encoding="utf-8",
            )
        except OSError as error:
            raise BackendError(f"the engine cannot be started: {error}") from error
        self._lines = queue.Queue()
        self._reader = threading.Thread(
            target=_read_lines, args=(self._process.stdout, self._lines), daemon=True
        )
        self._reader.start()
        try:
            described = self._ask("describe", None, self.start_timeout)
        except EngineTimeoutError as error:
            raise BackendError(f"the engine did not start: {error}") from error
        version = described.get("version") if isinstance(described, dict) else None
        if version != self.pin.version:
            self.close()
            raise BackendError(
                f"the engine reports the version {version!r}, and the lock pins {self.pin.version}"
            )
        self.version = str(version)
        return self._process

    def call(self, function: str, given: Json) -> Json:
        """Call a function of `processgrid.checking` with a `given`; return its result.

        Raises `EngineTimeoutError` when the engine does not answer within `timeout` seconds.
        """
        self._start()
        return self._ask(function, given, self.timeout)

    def _ask(self, function: str, given: Json, deadline: float) -> Json:
        process = self._process
        assert process is not None
        assert process.stdin is not None
        self._next += 1
        request: dict[str, Json] = {"id": self._next, "function": function}
        if given is not None:
            request["given"] = given
        try:
            process.stdin.write(json.dumps(request, ensure_ascii=False, allow_nan=False) + "\n")
            process.stdin.flush()
        except (OSError, ValueError) as error:
            raise BackendError(f"the engine stopped: {error}; {self._stderr()}") from error
        try:
            line = self._lines.get(timeout=deadline)
        except queue.Empty:
            self._kill()
            raise EngineTimeoutError(
                f"the engine did not answer `{function}` within {deadline:g} seconds "
                f"({TIMEOUT_VARIABLE}) and was stopped"
            ) from None
        if not line:
            raise BackendError(f"the engine stopped without an answer; {self._stderr()}")
        try:
            response = cast("dict[str, Json]", json.loads(line))
        except json.JSONDecodeError as error:
            raise BackendError(
                f"the engine answered something that is not JSON: {line!r}"
            ) from error
        if response.get("id") != self._next:
            raise BackendError(
                f"the engine answered request {response.get('id')!r}, not {self._next}"
            )
        failure = response.get("error")
        if isinstance(failure, dict):
            message = str(failure.get("message"))
            if failure.get("kind") == "rejected":
                raise RejectedError(message)
            raise BackendError(f"the engine did not take the request: {message}")
        return response.get("result")

    def _stderr(self) -> str:
        if self._errors is None:  # pragma: no cover - set when the process is started
            return "no output"
        self._errors.seek(0)
        text = self._errors.read().strip()
        return f"its output: {text[-2000:]}" if text else "no output"

    def _kill(self) -> None:
        """Kill the process at once; the next request starts another."""
        process = self._process
        if process is not None:
            process.kill()
        self.close()

    def close(self) -> None:
        """End the process."""
        process, self._process = self._process, None
        if process is not None:
            if process.stdin is not None:
                # The pipe of a killed process may be broken.
                with contextlib.suppress(OSError):
                    process.stdin.close()
            try:
                process.wait(timeout=10)
            except (
                subprocess.TimeoutExpired
            ):  # pragma: no cover - the server ends at its input's end
                process.kill()
                process.wait()
            if self._reader is not None:
                self._reader.join(timeout=10)
                self._reader = None
            if process.stdout is not None:
                process.stdout.close()
        if self._errors is not None:
            self._errors.close()
            self._errors = None


def _read_lines(stream: IO[str] | None, lines: queue.Queue[str]) -> None:
    """Put every line of the engine's output on `lines`, and an empty string at its end."""
    if stream is not None:
        # The stream may be closed under the reader when its process is killed.
        with contextlib.suppress(OSError, ValueError):
            for line in stream:
                lines.put(line)
    lines.put("")


ENGINES: dict[Path, Engine] = {}
"""The engine of each backend project, started on first use; a test may put a stand-in here."""


def engine_for(spec_root: Path) -> Engine:
    """The engine of the checkout's backend project; raises `BackendError` when it is unusable."""
    project = project_of(spec_root).resolve()
    found = ENGINES.get(project)
    if found is not None:
        return found
    reason = unavailable(project)
    if reason is not None:
        raise BackendError(reason)
    command = ["uv", "run", "--quiet", "--locked", "--project", str(project), COMMAND]
    engine = Engine(command, read_pin(project), timeout=timeout_from(os.environ))
    ENGINES[project] = engine
    return engine


@atexit.register
def _close_all() -> None:  # pragma: no cover - runs when the interpreter ends
    for engine in ENGINES.values():
        engine.close()


def validation_given(files: Mapping[str, str]) -> dict[str, Json]:
    """The `given` of the validation of a package: every file, and the descriptor embedded too.

    Every file of the package goes in `files`. The descriptor at the root, `processgrid.yaml`,
    when it reads as one mapping of JSON data, is also given embedded in `manifests`, so that the
    rules of packages run with an engine that takes the descriptor only from there; one that
    cannot be read stays a file alone, for the engine's rules of reading.
    """
    manifests: dict[str, Json] = {}
    text = files.get(DESCRIPTOR)
    if text is not None:
        try:
            data = load_yaml(text)
            json.dumps(data, allow_nan=False)
        except (yaml.YAMLError, ValueError, TypeError):
            data = None
        if isinstance(data, dict):
            manifests[DESCRIPTOR] = data
    return {"manifests": manifests, "files": dict(files)}


@dataclass(frozen=True)
class Place:
    """A place of a manifest that holds expressions, as `scopes` gives it."""

    pointer: str
    variables: dict[str, Json]
    form: str


class EngineChecker(Checker):
    """The checks of a task with the engine deciding validity and behaviour."""

    places: dict[str, list[Place]]
    returned: frozenset[str] = frozenset()

    def check(self, start: Mapping[str, str], submitted: Mapping[str, str]) -> CheckResult:
        """Check the solution; the outputs it returned are where a timeout is reported."""
        self.returned = frozenset(p for p in self.task.outputs if p in submitted)
        return super().check(start, submitted)

    def timed_out(self, error: EngineTimeoutError) -> JsonDiagnostic:
        """`PGB007` for the package: the engine did not decide its validity in time."""
        source = next(
            (p for p in self.task.outputs if p in self.returned),
            self.task.outputs[0] if self.task.outputs else "task.yaml",
        )
        return make("PGB007", _undecided(error), source, "")

    def validity(self, files: Mapping[str, str]) -> Validity:
        """Validate the package with the engine and read its places of expressions.

        When the engine misses its deadline, the package is judged by `PGB007` alone: no
        manifest is taken as valid and no data is read, so no assertion or behaviour entry runs.
        """
        self.places = {}
        try:
            return self._validity(files)
        except EngineTimeoutError as error:
            out = Validity()
            out.diagnostics = [self.timed_out(error)]
            return out

    def _validity(self, files: Mapping[str, str]) -> Validity:
        engine = engine_for(self.spec_root)
        given = validation_given(files)
        report = engine.call("validate", given)
        found = report.get("diagnostics") if isinstance(report, dict) else None
        if not isinstance(found, list):
            raise BackendError(f"the engine's validation gave no diagnostics: {report!r}")
        out = Validity()
        out.diagnostics = [d for d in found if isinstance(d, dict)]
        unread = {str(d.get("source")) for d in out.diagnostics if d.get("code") in READING}
        invalid = {
            str(d.get("source")) for d in out.diagnostics if str(d.get("code")).startswith("PGS")
        }
        for path, text in sorted(files.items()):
            if path.endswith(MANIFEST_SUFFIXES):
                if path in unread:
                    continue
                try:
                    out.data[path] = load_yaml(text)
                except yaml.YAMLError:  # pragma: no cover - the engine reported it unreadable
                    continue
                if path not in invalid:
                    out.valid.add(path)
            elif path.endswith(".json"):
                try:
                    out.data[path] = cast("Json", json.loads(text))
                except json.JSONDecodeError:
                    out.data[path] = None
        places = engine.call("scopes", given)
        for place in places if isinstance(places, list) else []:
            if not isinstance(place, dict):
                continue
            variables = place.get("variables")
            self.places.setdefault(str(place.get("manifest")), []).append(
                Place(
                    str(place.get("pointer")),
                    dict(variables) if isinstance(variables, dict) else {},
                    str(place.get("form") or "manifest-string"),
                )
            )
        return out

    def behaviour_entry(self, entry: Behaviour, validity: Validity) -> list[JsonDiagnostic] | None:
        """The diagnostics of one entry; None when it fails for a reason already reported."""
        if entry.file not in validity.valid:
            return None
        document = validity.data[entry.file]
        present, value = resolve(document, entry.pointer)
        place = _innermost(self.places.get(entry.file, []), entry.pointer)
        if not present or not isinstance(value, str) or "${" not in value or place is None:
            return [
                make(
                    "PGB005",
                    "The location the task tests holds no expression.",
                    entry.file,
                    entry.pointer,
                )
            ]
        if any(
            d.get("source") == entry.file
            and d.get("pointer") == entry.pointer
            and str(d.get("code")).startswith("PGX")
            and d.get("severity") == "error"
            for d in validity.diagnostics
        ):
            return None
        # The types the engine derives come first; the task's types stand in only for a
        # variable whose type the engine does not know.
        derived = {name: schema for name, schema in place.variables.items() if schema != {}}
        schemas: dict[str, Json] = {**place.variables, **entry.types, **derived}
        for case in entry.cases:
            unfit = disagreement(case, schemas)
            if unfit is not None:
                return [make("PGB005", unfit, entry.file, entry.pointer)]
        form = place.form
        if entry.pointer != place.pointer:
            parent = entry.pointer.rsplit("/", 1)[0]
            _, container = resolve(document, parent)
            form = "member" if isinstance(container, dict) else "manifest-string"
        out: list[JsonDiagnostic] = []
        for case in entry.cases:
            problem = self.engine_case(value, form, schemas, case)
            if problem is not None:
                out.append(make(problem[0], problem[1], entry.file, entry.pointer))
        return out

    def engine_case(
        self, text: str, form: str, schemas: dict[str, Json], case: Case
    ) -> tuple[str, str] | None:
        """Evaluate one case with the engine: the code and message of a problem, or None."""
        values = rename_item(dict(case.scope), schemas)
        narrowed = narrow(schemas, values)
        variables: dict[str, Json] = {
            name: {"type": narrowed[name], "value": value} for name, value in values.items()
        }
        given: dict[str, Json] = {
            "language": self.language_name,
            "expression": text,
            "form": form,
            "variables": variables,
        }
        shown = render(case.scope)
        try:
            result = engine_for(self.spec_root).call("evaluate", given)
        except RejectedError as error:
            return ("PGB005", f"The case with {shown} cannot be checked: {error}")
        except EngineTimeoutError as error:
            return ("PGB007", _undecided(error))
        outcome = result.get("outcome") if isinstance(result, dict) else None
        if not isinstance(result, dict) or outcome not in (
            "value",
            "absent",
            "type-error",
            "evaluation-error",
        ):
            raise BackendError(f"the engine's evaluation gave no outcome: {result!r}")
        if outcome == "type-error":
            return ("PGB005", f"The case with {shown} cannot be checked: {_first(result)}")
        if outcome == "evaluation-error":
            if case.error:
                return None
            return ("PGB004", f"With {shown} the expression ends in an error: {_first(result)}")
        if case.error:
            found = "no value" if outcome == "absent" else render(result.get("value"))
            return ("PGB004", f"With {shown} the expression gives {found}, not an error.")
        if outcome == "absent":
            return ("PGB003", f"With {shown} the value is absent and the member is left out.")
        found_value = result.get("value")
        if not json_equal(found_value, case.expect):
            return (
                "PGB003",
                f"With {shown} the expression gives {render(found_value)}, "
                "which is not what the task requires.",
            )
        return None


def _innermost(places: list[Place], pointer: str) -> Place | None:
    """The innermost place that holds the location `pointer`."""
    holding = [p for p in places if pointer == p.pointer or pointer.startswith(p.pointer + "/")]
    return max(holding, key=lambda p: len(p.pointer), default=None)


def _undecided(error: EngineTimeoutError) -> str:
    """The message of `PGB007`: the checker, not the solution, failed to decide."""
    return f"The checker could not decide: {error}. This is not a mistake of the solution."


def _first(result: Mapping[str, Json]) -> str:
    diagnostics = result.get("diagnostics")
    if isinstance(diagnostics, list) and diagnostics and isinstance(diagnostics[0], dict):
        first = diagnostics[0]
        return f"{first.get('code')}: {first.get('message')}"
    return "the engine gave no diagnostic"
