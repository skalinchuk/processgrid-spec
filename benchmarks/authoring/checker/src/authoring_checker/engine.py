"""The `processgrid` backend: validity and the behaviour of CEL expressions, decided by the engine.

The engine runs in the environment of its own uv project,
`benchmarks/authoring/backend-processgrid/`, which pins it by version and by the SHA-256 of its
wheel: its `uv.lock` holds both, and is the one place they are read from. The checker starts the
project's command once and speaks to it by the
protocol of JSON lines described in the benchmark's README: each request names a function of
`processgrid.checking` — `validate`, `scopes` or `evaluate` — and gives it the `given` of a
conformance case, and the answer is what such a case expects of an engine; or it asks `admits`
whether the engine's validation admits a value under a type.

With this backend a solution is checked so:

- **Validity.** Every file of the package goes to `validate` as a file of `given.files`, so that
  the engine reads the manifests itself, and its diagnostics, in the specification's format, are
  the diagnostics of validity, the descriptor at the root included (`validation_given`).
- **Behaviour.** The string a behaviour entry names is found among the places `scopes` gives for
  its file, the innermost place that holds it; the place gives the schema of each variable as
  static validation derives it. Each case goes to `evaluate` as an expression case of the form
  `member` when the string is the value of a member inside the place, and of the place's form
  otherwise, with the variables the case gives, typed by the place (and by the task's `types`
  where the engine does not know a type), `steps` narrowed to the steps the case gives.
- **Membership.** Whether a value is valid against a type — the values of a case against the
  types of their scopes, and the values of the assertions `accepts` and `rejects` against a type
  of the solution — is asked of the engine (`admits`), so that no pattern of a solution is ever
  matched outside it and its deadline.
- **Assertions** are this checker's, as with every backend; the membership they need is the
  engine's.
- **Numbers** are exact from end to end, as the engine's are: the task, the files of the
  solution and the engine's answers are read with every number that has a fraction or an
  exponent as a decimal, compared as decimals and written to the engine as they are written.

Each request has a deadline, `AUTHORING_CHECKER_ENGINE_TIMEOUT` seconds (`DEFAULT_TIMEOUT` when
the variable is not set); starting the engine, its first request included, has
`START_TIMEOUT`. The engine runs in a process group of its own; one that misses the deadline of a
request, writing it included, is killed with its whole group and started again for the next
one, and what it was asked is judged by `PGB007`: the checker could not decide, which is not a
mistake of the solution's. An engine that does not start in time is a `BackendError`.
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
import signal
import subprocess
import tempfile
import threading
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any, cast

import yaml

from authoring_checker.check import (
    Checker,
    CheckResult,
    UndecidedError,
    Validity,
    disagreement,
    narrow,
    rename_item,
    render,
    undecided,
)
from authoring_checker.instances import Problem
from authoring_checker.jsondata import Json, dumps, json_equal, load_json, load_yaml, plain, resolve
from authoring_checker.report import JsonDiagnostic, make
from authoring_checker.task import Behaviour, Case

ENGINE = "processgrid"
PROJECT = Path("benchmarks") / "authoring" / "backend-processgrid"
COMMAND = "authoring-backend-processgrid"
READING = frozenset({"PGV001", "PGV002", "PGV003"})
MANIFEST_SUFFIXES = (".yaml", ".yml")
_REQUIREMENT = re.compile(r"^\s*processgrid\s*==\s*([^\s;,]+)\s*$")
TIMEOUT_VARIABLE = "AUTHORING_CHECKER_ENGINE_TIMEOUT"
DEFAULT_TIMEOUT = 5.0
"""Seconds the engine has to answer one request, unless `AUTHORING_CHECKER_ENGINE_TIMEOUT` says."""
START_TIMEOUT = 120.0
"""Seconds the engine has to start and describe itself: uv may install its environment first."""


class BackendError(RuntimeError):
    """The engine cannot be used: its pin, its wheel or its process is not as it must be."""


class EngineTimeoutError(BackendError, UndecidedError):
    """The engine did not answer a request within its deadline; it has been killed."""


class RejectedError(ValueError):
    """The engine rejected a `given`, as its case format rejects it."""


@dataclass(frozen=True)
class Pin:
    """The engine a backend project pins: its version and the SHA-256 of its wheel, and the
    deadline of a request it is asked with here."""

    version: str
    sha256: str
    wheel: Path | None
    """The local wheel the lock names, or None when the lock takes it from a package index."""
    timeout: float = DEFAULT_TIMEOUT
    """The deadline of a request, in seconds, as the environment sets it (`timeout_from`)."""

    def to_json(self) -> dict[str, Json]:
        """The engine as the runner records it in the provenance of a run, its deadline included:
        a deadline that changes the verdicts is seen on resume and on replay."""
        return {
            "name": ENGINE,
            "version": self.version,
            "sha256": self.sha256,
            "source": "index" if self.wheel is None else "wheel",
            "timeout": self.timeout,
        }


def project_of(spec_root: Path) -> Path:
    """The backend project of the specification's checkout."""
    return spec_root / PROJECT


def read_pin(project: Path, environment: Mapping[str, str] | None = None) -> Pin:
    """The pin of a backend project, from its `uv.lock`, checked against its `pyproject.toml`,
    with the deadline `environment` (by default the process's) sets.

    Raises `BackendError` when either file is missing or unreadable, when the lock does not hold
    the engine with exactly one wheel and its hash, when the requirement of `pyproject.toml`
    names another version than the lock, or when the deadline is not a positive number.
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
    timeout = timeout_from(os.environ if environment is None else environment)
    return Pin(version, digest.removeprefix("sha256:"), local, timeout)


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

    The command runs in a process group of its own, so that the engine is stopped with whatever
    started it: uv, say, and the server uv starts. An engine that misses the deadline of a
    request, writing the request included, is stopped with its whole group,
    `EngineTimeoutError` is raised, and the next request starts it again.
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
        self._lines: queue.Queue[str | BaseException] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._writer: threading.Thread | None = None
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
                start_new_session=_GROUPS,
            )
        except OSError as error:
            self._errors.close()
            self._errors = None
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

        Raises `EngineTimeoutError` when the engine does not take the request and answer it
        within `timeout` seconds.
        """
        self._start()
        return self._ask(function, given, self.timeout)

    def _ask(self, function: str, given: Json, seconds: float) -> Json:
        process = self._process
        assert process is not None
        self._next += 1
        request: dict[str, Json] = {"id": self._next, "function": function}
        if given is not None:
            request["given"] = given
        try:
            text = dumps(request, allow_nan=False) + "\n"
        except ValueError as error:
            raise BackendError(f"the request cannot be written as JSON: {error}") from error
        # One deadline for the request: the engine may stop reading its input, so the request is
        # written by a thread of its own while the answer is awaited, and both end at the
        # deadline.
        deadline = time.monotonic() + seconds
        self._writer = threading.Thread(
            target=_write, args=(process.stdin, text, self._lines), daemon=True
        )
        self._writer.start()
        try:
            line = self._lines.get(timeout=max(deadline - time.monotonic(), 0.0))
        except queue.Empty:
            self._kill()
            raise EngineTimeoutError(
                f"the engine did not answer `{function}` within {seconds:g} seconds "
                f"({TIMEOUT_VARIABLE}) and was stopped"
            ) from None
        if isinstance(line, BaseException):
            raise BackendError(f"the engine stopped: {line}; {self._stderr()}")
        if not line:
            raise BackendError(f"the engine stopped without an answer; {self._stderr()}")
        try:
            response = cast("dict[str, Json]", load_json(line, exact=True))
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
        """Stop the process and its whole group at once; the next request starts another."""
        process = self._process
        if process is not None:
            _stop_group(process)
        self.close()

    def close(self) -> None:
        """End the process: at the end of its input, or stopped with its group.

        No step waits without a bound, and a stream that a thread of this engine may still be
        using is never closed under it: closing it would wait for that thread.
        """
        process, self._process = self._process, None
        writer, self._writer = self._writer, None
        reader, self._reader = self._reader, None
        if process is not None:
            if writer is not None:
                # Done with its request, or failing once the group is stopped.
                writer.join(timeout=CLOSE_TIMEOUT)
            if writer is None or not writer.is_alive():
                # The end of its input ends the server; the pipe of a stopped one may be broken.
                with contextlib.suppress(OSError, ValueError):
                    _close(process.stdin)
            _exited(process, CLOSE_TIMEOUT)
            # Whatever is left of the group goes with it, before the process is reaped so that
            # its number still names this group alone.
            _stop_group(process)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=CLOSE_TIMEOUT)
            for thread, stream in ((writer, process.stdin), (reader, process.stdout)):
                if thread is not None:
                    thread.join(timeout=CLOSE_TIMEOUT)
                if thread is None or not thread.is_alive():
                    with contextlib.suppress(OSError, ValueError):
                        _close(stream)
        if self._errors is not None:
            self._errors.close()
            self._errors = None


CLOSE_TIMEOUT = 5.0
"""Seconds a closing engine has to end at the end of its input, and each step of closing."""

_GROUPS = hasattr(os, "killpg") and hasattr(os, "waitid")
"""Whether the engine runs in a process group of its own, which is stopped as a whole."""


def _stop_group(process: subprocess.Popen[str]) -> None:
    """Kill the process and every process of its group; the process is not reaped yet."""
    if _GROUPS:
        # The group bears the number of the process, which is not reaped yet: no other group
        # can have it.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    else:  # pragma: no cover - a platform without process groups
        with contextlib.suppress(OSError):
            process.kill()


def _exited(process: subprocess.Popen[str], seconds: float) -> bool:
    """Wait up to `seconds` for the process to end, without reaping it."""
    deadline = time.monotonic() + seconds
    while True:
        if process.returncode is not None:  # pragma: no cover - this module does not reap early
            return True
        if _GROUPS:
            found = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if found is not None:
                return True
        else:  # pragma: no cover - a platform without process groups
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=seconds)
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def _close(stream: IO[str] | None) -> None:
    if stream is not None:
        stream.close()


def _write(stream: IO[str] | None, text: str, lines: queue.Queue[str | BaseException]) -> None:
    """Write a request to the engine's input; a failure is put on `lines`, as the answer."""
    try:
        assert stream is not None
        stream.write(text)
        stream.flush()
    except (OSError, ValueError) as error:
        lines.put(error)


def _read_lines(stream: IO[str] | None, lines: queue.Queue[str | BaseException]) -> None:
    """Put every line of the engine's output on `lines`, and an empty string at its end."""
    if stream is not None:
        # The stream may end under the reader when its process is stopped.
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
    pin = read_pin(project)
    engine = Engine(command, pin, timeout=pin.timeout)
    ENGINES[project] = engine
    return engine


@atexit.register
def _close_all() -> None:  # pragma: no cover - runs when the interpreter ends
    for engine in ENGINES.values():
        engine.close()


def validation_given(files: Mapping[str, str]) -> dict[str, Json]:
    """The `given` of the validation of a package: every file of it, the descriptor included.

    The engine reads every manifest itself, the descriptor `processgrid.yaml` at the root as well:
    a descriptor given as a file is the descriptor, exactly as one embedded would be, and one that
    cannot be read is a reading error. Nothing is embedded, so a name is never given twice.
    """
    return {"manifests": {}, "files": dict(files)}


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
    exact = True

    def check(self, start: Mapping[str, str], submitted: Mapping[str, str]) -> CheckResult:
        """Check the solution; the outputs it returned are where a timeout is reported.

        The checks read every number exactly; the diagnostics of the result give a number with
        a fraction as a binary float, as JSON is read by default, so that they are plain data.
        """
        self.returned = frozenset(p for p in self.task.outputs if p in submitted)
        result = super().check(start, submitted)
        return replace(result, diagnostics=tuple(plain(list(result.diagnostics))))

    def timed_out(self, error: EngineTimeoutError) -> JsonDiagnostic:
        """`PGB007` for the package: the engine did not decide its validity in time."""
        source = next(
            (p for p in self.task.outputs if p in self.returned),
            self.task.outputs[0] if self.task.outputs else "task.yaml",
        )
        return make("PGB007", undecided(error), source, "")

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
                    out.data[path] = load_yaml(text, exact=True)
                except yaml.YAMLError:  # pragma: no cover - the engine reported it unreadable
                    continue
                if path not in invalid:
                    out.valid.add(path)
            elif path.endswith(".json"):
                try:
                    out.data[path] = load_json(text, exact=True)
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

    def member(self, value: Json, schema: Json) -> Problem | None:
        """Whether the engine admits a value under a type: where and why not, or None.

        Raises `EngineTimeoutError` when the engine does not decide within its deadline.
        """
        try:
            result = engine_for(self.spec_root).call("admits", {"schema": schema, "value": value})
        except RejectedError as error:
            return Problem("", f"the type cannot be checked: {error}")
        valid = result.get("valid") if isinstance(result, dict) else None
        if not isinstance(valid, bool) or not isinstance(result, dict):
            raise BackendError(f"the engine's membership gave no verdict: {result!r}")
        if valid:
            return None
        found = result.get("diagnostics")
        first = found[0] if isinstance(found, list) and found else None
        if not isinstance(first, dict):
            return Problem("", "the engine does not admit the value")
        message = str(first.get("message")).rstrip(".")
        return Problem(str(first.get("pointer") or ""), f"{first.get('code')}: {message}")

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
        try:
            for case in entry.cases:
                unfit = disagreement(case, schemas, self.member)
                if unfit is not None:
                    return [make("PGB005", unfit, entry.file, entry.pointer)]
        except EngineTimeoutError as error:
            return [make("PGB007", undecided(error), entry.file, entry.pointer)]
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
            return ("PGB007", undecided(error))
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


def _first(result: Mapping[str, Json]) -> str:
    diagnostics = result.get("diagnostics")
    if isinstance(diagnostics, list) and diagnostics and isinstance(diagnostics[0], dict):
        first = diagnostics[0]
        return f"{first.get('code')}: {first.get('message')}"
    return "the engine gave no diagnostic"
