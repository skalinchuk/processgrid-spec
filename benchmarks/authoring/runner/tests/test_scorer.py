"""A scorer that cannot be used is refused before any model is called, and a scorer that fails
after a paid response keeps the response, which a continued run checks again without buying it
again."""

from __future__ import annotations

import hashlib
import importlib
import shutil
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from authoring_runner import checking
from authoring_runner.jsonvalue import as_object, read_json
from authoring_runner.providers import HttpResponse

from .conftest import FIXTURE_BENCH, StubChecker, StubResult
from .test_run import run_cli
from .test_spend import KEY, MeteredTransport, anthropic_config, run_metered

# The checker's engine module: the checker is untyped for the runner, which loads it by name.
engine: Any = importlib.import_module("authoring_checker.engine")

VERSION = "0.1.0a1"
WHEEL = f"processgrid-{VERSION}-py3-none-any.whl"
WHEEL_BYTES = b"a stand-in for the engine's wheel"

STAND_IN = """\
import json
import sys

version = sys.argv[1]
for line in sys.stdin:
    request = json.loads(line)
    answer = {"engine": "processgrid", "version": version}
    print(json.dumps({"id": request["id"], "result": answer}), flush=True)
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fake_checkout(root: Path, *, wheel: bytes | None, locked: str) -> Path:
    """A checkout of the specification with the benchmark and its backend project; the wheel
    the lock names holds ``wheel`` (absent when None) and the lock pins ``locked``. Returns the
    benchmark directory."""
    (root / "schemas").mkdir(parents=True)
    (root / "schemas" / "index.json").write_text("{}\n", encoding="utf-8")
    (root / "tools").mkdir()
    (root / "tools" / "pyproject.toml").write_text("", encoding="utf-8")
    bench = root / "benchmarks" / "authoring"
    shutil.copytree(FIXTURE_BENCH, bench)
    project = bench / "backend-processgrid"
    (project / "wheels").mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "backend"\ndependencies = ["processgrid=={VERSION}"]\n',
        encoding="utf-8",
    )
    (project / "uv.lock").write_text(
        "[[package]]\n"
        'name = "processgrid"\n'
        f'version = "{VERSION}"\n'
        f'source = {{ path = "wheels/{WHEEL}" }}\n'
        f'wheels = [{{ filename = "{WHEEL}", hash = "sha256:{locked}" }}]\n',
        encoding="utf-8",
    )
    if wheel is not None:
        (project / "wheels" / WHEEL).write_bytes(wheel)
    return bench


@pytest.fixture
def engines(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[Path, Any]]:
    """The checker's engines, empty for the test; every engine started is ended after it."""
    monkeypatch.delenv("AUTHORING_CHECKER_SPEC_ROOT", raising=False)
    started: dict[Path, Any] = {}
    monkeypatch.setattr(engine, "ENGINES", started)
    yield started
    for found in started.values():
        found.close()


def stand_in(bench: Path, engines: dict[Path, Any], tmp_path: Path, version: str) -> None:
    """Put an engine that answers ``describe`` with ``version`` in place of the backend's."""
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN, encoding="utf-8")
    project = (bench / "backend-processgrid").resolve()
    command = [sys.executable, str(script), version]
    engines[project] = engine.Engine(command, engine.read_pin(project))


def failed_start(bench: Path, engines: dict[Path, Any]) -> None:
    """Put an engine that ends at once, without a word, in place of the backend's."""
    project = (bench / "backend-processgrid").resolve()
    command = [sys.executable, "-c", "import sys; sys.exit(3)"]
    engines[project] = engine.Engine(command, engine.read_pin(project))


def run_engine(tmp_path: Path, bench: Path, transport: MeteredTransport) -> tuple[int, str, str]:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    return run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results",
        str(tmp_path / "runs" / "one"), "--backend", "processgrid", check=StubChecker(),
        env={"VENDOR_KEY": KEY}, transport=transport,
    )  # fmt: skip


def refused(tmp_path: Path, bench: Path) -> str:
    """Run with the engine; assert that nothing was sent or recorded; return the error."""
    transport = MeteredTransport(1.0, 1.0, 100)
    code, _, err = run_engine(tmp_path, bench, transport)
    assert code == 2, err
    assert transport.sent == []
    assert not (tmp_path / "runs" / "one").exists()
    assert "authoring-run: the processgrid backend cannot check answers here" in err
    return err


def test_a_missing_wheel_is_refused_before_any_call(
    tmp_path: Path, engines: dict[Path, Any]
) -> None:
    bench = fake_checkout(tmp_path / "spec", wheel=None, locked=sha256(WHEEL_BYTES))
    assert "is not on this machine" in refused(tmp_path, bench)
    assert engines == {}


def test_a_wheel_with_another_hash_is_refused_before_any_call(
    tmp_path: Path, engines: dict[Path, Any]
) -> None:
    bench = fake_checkout(tmp_path / "spec", wheel=b"other bytes", locked=sha256(WHEEL_BYTES))
    assert "the pin is broken" in refused(tmp_path, bench)
    assert engines == {}


def test_an_engine_that_does_not_start_is_refused_before_any_call(
    tmp_path: Path, engines: dict[Path, Any]
) -> None:
    bench = fake_checkout(tmp_path / "spec", wheel=WHEEL_BYTES, locked=sha256(WHEEL_BYTES))
    failed_start(bench, engines)
    assert "the engine stopped" in refused(tmp_path, bench)


def test_an_engine_of_another_version_is_refused_before_any_call(
    tmp_path: Path, engines: dict[Path, Any]
) -> None:
    bench = fake_checkout(tmp_path / "spec", wheel=WHEEL_BYTES, locked=sha256(WHEEL_BYTES))
    stand_in(bench, engines, tmp_path, "9.9.9")
    assert "reports the version '9.9.9'" in refused(tmp_path, bench)


def test_a_usable_engine_lets_the_run_call_the_models(
    tmp_path: Path, engines: dict[Path, Any]
) -> None:
    bench = fake_checkout(tmp_path / "spec", wheel=WHEEL_BYTES, locked=sha256(WHEEL_BYTES))
    stand_in(bench, engines, tmp_path, VERSION)
    assert checking.preflight_checker("processgrid", bench) == {
        "backend": "processgrid",
        "engine": {"engine": "processgrid", "version": VERSION},
    }
    transport = MeteredTransport(1.0, 1.0, 100)
    code, _, err = run_engine(tmp_path, bench, transport)
    assert code == 0, err
    assert len(transport.sent) == 3
    log = (tmp_path / "runs" / "one" / "run.log").read_text(encoding="utf-8")
    described = '{"backend": "processgrid", "engine": {"engine": "processgrid", "version": "%s"}}'
    assert f"checked by processgrid ({described % VERSION})" in log
    assert checking.preflight_checker("reference", bench) == {"backend": "reference"}


@dataclass
class FailingChecker(StubChecker):
    """The stub checker, except that call number ``fail_at`` (from 1) raises the error the
    processgrid backend raises for an engine that stopped."""

    fail_at: int = 0
    log: list[str] = field(default_factory=list[str])

    def __call__(self, task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        self.log.append(f"check {task_dir.name}")
        if self.calls + 1 == self.fail_at:
            self.calls += 1
            raise engine.BackendError("the engine stopped without an answer; no output")
        return super().__call__(task_dir, language, files)


@dataclass
class LoggingTransport(MeteredTransport):
    """The metered vendor, logging each request beside the checker's calls."""

    log: list[str] = field(default_factory=list[str])

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        self.log.append("call")
        return super().post(url, headers, body, timeout)


def test_a_scorer_failure_after_a_paid_answer_keeps_it_and_resumes_without_buying_it(
    tmp_path: Path, bench: Path
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    reference = MeteredTransport(1.0, 1.0, 100)
    expected = tmp_path / "elsewhere" / "reference"
    assert run_metered(config, bench, expected, reference, StubChecker())[0] == 0
    assert len(reference.sent) == 3

    log: list[str] = []
    transport = LoggingTransport(1.0, 1.0, 100, log=log)
    failing = FailingChecker(fail_at=2, log=log)
    results = tmp_path / "runs" / "one"
    code, out, err = run_metered(config, bench, results, transport, failing)
    assert code == 1, err
    assert "status error" in out
    assert "the checker failed at" in err and "BackendError" in err
    assert len(transport.sent) == 2
    unscored = [
        as_object(read_json(p), "round") for p in sorted((results / "recordings").rglob("*.json"))
    ]
    pending = [r for r in unscored if r["status"] == "unscored"]
    assert len(pending) == 1
    assert "BackendError" in str(pending[0]["scorer_error"])
    assert isinstance(pending[0]["response"], dict)
    assert "check" not in pending[0]
    run = as_object(read_json(results / "run.json"), "run")
    assert run["status"] == "error"

    before = len(log)
    checker = FailingChecker(log=log)
    code, _, err = run_metered(config, bench, results, transport, checker)
    assert code == 0, err
    # The stored answer is checked first, and is not bought again.
    assert log[before] == f"check {pending[0]['task']}"
    assert log[before + 1] == "call"
    assert len(transport.sent) == len(reference.sent)
    assert read_json(results / "scores.json") == read_json(expected / "scores.json")


def test_a_scorer_that_fails_again_on_resume_calls_no_model(tmp_path: Path, bench: Path) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    transport = MeteredTransport(1.0, 1.0, 100)
    results = tmp_path / "runs" / "one"
    assert run_metered(config, bench, results, transport, FailingChecker(fail_at=1))[0] == 1
    assert len(transport.sent) == 1
    code, _, err = run_metered(config, bench, results, transport, FailingChecker(fail_at=1))
    assert code == 1
    assert "the checker failed at" in err
    assert len(transport.sent) == 1


def test_the_command_line_reports_the_error_of_an_unusable_engine(
    tmp_path: Path, bench: Path
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    results = tmp_path / "runs" / "one"
    transport = MeteredTransport(1.0, 1.0, 100)
    assert run_metered(config, bench, results, transport, StubChecker())[0] == 0
    for command in ("rescore", "compare"):
        more = ["--backend", "reference", "--output", str(tmp_path / "c.json")]
        code, _, err = run_cli(
            command, "--results", str(results), "--bench", str(bench),
            *(more if command == "compare" else []), check=FailingChecker(fail_at=1),
        )  # fmt: skip
        assert code == 2, command
        assert "authoring-run: the engine stopped without an answer" in err
