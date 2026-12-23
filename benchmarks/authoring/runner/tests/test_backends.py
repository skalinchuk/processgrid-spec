"""The backend of the checker: what a run records, how it is re-scored and compared."""

from __future__ import annotations

import json
import sys
import types
from collections.abc import Mapping
from pathlib import Path

import pytest

from authoring_runner import checking
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_list, as_object, read_json
from authoring_runner.provenance import PROVENANCE, Provenance

from .conftest import TREE, StubChecker, StubResult
from .test_run import run_cli, setup_run

ENGINE: JsonObject = {
    "backend": "processgrid",
    "languages": ["cel"],
    "engine": {"name": "processgrid", "version": "0.1.0", "sha256": "0" * 64, "source": "wheel"},
}


def describe(backend: str, _bench: Path) -> JsonObject:
    """A stand-in for ``describe_checker`` that needs no checkout."""
    return dict(ENGINE) if backend == "processgrid" else {"backend": "reference"}


def preflight(backend: str, _bench: Path) -> JsonObject:
    """A stand-in for ``preflight_checker`` that starts no engine."""
    return {"backend": backend}


class StrictChecker(StubChecker):
    """Like the stub, but rejects every answer of the task ``route-sample`` in CEL."""

    def __call__(self, task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        result = super().__call__(task_dir, language, files)
        if task_dir.name == "route-sample" and language == "cel":
            found: dict[str, JsonValue] = {
                "code": "PGV110",
                "message": "m",
                "source": "",
                "pointer": "",
            }
            return StubResult(False, (found,), {"validity": False})
        return result


def _run(tmp_path: Path, bench: Path, *more: str) -> Path:
    config = setup_run(tmp_path / "conf")
    results = tmp_path / "results"
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results), *more,
        check=StubChecker(), describe=describe, preflight=preflight,
    )  # fmt: skip
    assert code == 0, err
    return results


def test_a_run_with_the_engine_records_it(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench, "--backend", "processgrid")
    provenance = Provenance.read(results)
    assert (provenance.tree, provenance.backend, provenance.checker) == (
        TREE,
        "processgrid",
        ENGINE,
    )
    assert "checked by processgrid" in (results / "run.log").read_text(encoding="utf-8")


def test_rescore_uses_the_recorded_checker_unless_told(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench, "--backend", "processgrid")
    args = ("rescore", "--results", str(results), "--bench", str(bench))
    code, out, _ = run_cli(
        *args, "--check", check=StubChecker(), describe=describe, preflight=preflight
    )
    assert (code, "the same numbers" in out) == (0, True)
    code, out, _ = run_cli(*args, "--check", "--backend", "reference", check=StubChecker())
    assert (code, "re-scores it only with that checker" in out) == (2, True)
    code, _, _ = run_cli(*args, "--backend", "reference", check=StubChecker())
    assert code == 0
    assert (results / "rescore.json").is_file()


def test_rescore_refuses_another_engine_than_the_recorded_one(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench, "--backend", "processgrid")

    def newer(backend: str, bench: Path) -> JsonObject:
        found = describe(backend, bench)
        found["engine"] = {**as_object(found["engine"], "engine"), "version": "0.1.0a1"}
        return found

    args = ("rescore", "--results", str(results), "--bench", str(bench), "--check")
    code, out, _ = run_cli(*args, check=StubChecker(), describe=newer)
    assert (code, "re-scores it only with that checker" in out) == (2, True)


def test_a_run_without_provenance_is_rescored_with_the_reference(
    tmp_path: Path, bench: Path
) -> None:
    results = _run(tmp_path, bench)
    (results / PROVENANCE).unlink()
    args = ("rescore", "--results", str(results), "--bench", str(bench), "--check")
    assert run_cli(*args, check=StubChecker())[0] == 0


def test_compare_lists_every_cell_of_the_served_languages(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench)
    output = tmp_path / "comparison.json"
    code, out, err = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "processgrid", "--output", str(output),
        check=StrictChecker(), describe=describe, preflight=preflight,
    )  # fmt: skip
    assert code == 0, err
    comparison = as_object(read_json(output), "comparison")
    # The engine's revision: its version and the SHA-256 of its wheel, and the revision of its
    # sources, which this engine does not report.
    engine = as_object(ENGINE["engine"], "engine")
    assert comparison["checker"] == {**ENGINE, "engine": {**engine, "revision": None}}
    assert comparison["languages"] == ["cel"]
    rows = [as_object(r, "row") for r in as_list(comparison["cells"], "cells")]
    assert {str(r["language"]) for r in rows} == {"cel"}
    assert len(rows) == 3 * 2
    differ = [r for r in rows if r["same"] is not True]
    assert [(str(r["task"]), str(r["model"])) for r in differ] == [("route-sample", "big")]
    rounds = as_list(differ[0]["rounds"], "rounds")
    assert as_object(rounds[-1], "round") == {
        "round": 1,
        "recorded": True,
        "backend": False,
        "codes": ["PGV110"],
    }
    summary = as_object(comparison["summary"], "summary")
    assert (summary["cells"], summary["same"], summary["differ"]) == (6, 5, 1)
    assert "DIFFERS route-sample big cel" in out
    assert "compare results with processgrid (cel): 6 cells, 5 same, 1 differ" in out
    # The run itself is unchanged.
    assert not (results / "rescore.json").exists()
    scores = json.loads((results / "scores.json").read_text(encoding="utf-8"))
    assert scores["status"] == "complete"


def test_compare_records_the_revision_the_engine_reports(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench)
    output = tmp_path / "comparison.json"

    def reporting(backend: str, _bench: Path) -> JsonObject:
        described: JsonObject = {"engine": "processgrid", "version": "0.1.0", "revision": "abc123"}
        return {"backend": backend, "engine": described}

    code, _, err = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "processgrid", "--output", str(output),
        check=StubChecker(), describe=describe, preflight=reporting,
    )  # fmt: skip
    assert code == 0, err
    checker = as_object(as_object(read_json(output), "comparison")["checker"], "checker")
    engine = as_object(checker["engine"], "engine")
    assert (engine["version"], engine["sha256"], engine["revision"]) == (
        "0.1.0",
        "0" * 64,
        "abc123",
    )


def test_compare_refuses_an_engine_that_cannot_be_used(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench)
    output = tmp_path / "comparison.json"

    def unusable(backend: str, _bench: Path) -> JsonObject:
        raise checking.CheckerUnavailableError(f"the {backend} backend cannot check answers here")

    code, _, err = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "processgrid", "--output", str(output),
        check=StubChecker(), describe=describe, preflight=unusable,
    )  # fmt: skip
    assert (code, "cannot check answers here" in err) == (2, True)
    assert not output.exists()


def test_compare_with_the_reference_covers_every_language(tmp_path: Path, bench: Path) -> None:
    results = _run(tmp_path, bench)
    output = tmp_path / "comparison.json"
    code, out, _ = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "reference", "--output", str(output),
        check=StubChecker(), describe=describe, preflight=preflight,
    )  # fmt: skip
    assert code == 0
    assert "18 cells, 18 same, 0 differ" in out


def test_compare_fails_when_there_is_nothing_to_compare(tmp_path: Path, bench: Path) -> None:
    output = tmp_path / "comparison.json"
    args = ("compare", "--bench", str(bench), "--backend", "processgrid", "--output", str(output))
    code, out, _ = run_cli(
        *args,
        "--results",
        str(tmp_path / "none"),
        check=StubChecker(),
        describe=describe,
        preflight=preflight,
    )
    assert (code, "nothing to compare" in out and "no run.json" in out) == (1, True)

    results = _run(tmp_path, bench)
    run = as_object(read_json(results / "run.json"), "run")
    run["plan"] = [
        c for c in as_list(run["plan"], "plan") if as_object(c, "c")["language"] != "cel"
    ]
    (results / "run.json").write_text(json.dumps(run), encoding="utf-8")
    code, out, _ = run_cli(
        *args,
        "--results",
        str(results),
        check=StubChecker(),
        describe=describe,
        preflight=preflight,
    )
    assert (code, "the run has no cell in cel" in out) == (1, True)

    (results / "scores.json").unlink()
    code, out, _ = run_cli(
        *args,
        "--results",
        str(results),
        check=StubChecker(),
        describe=describe,
        preflight=preflight,
    )
    assert (code, "nothing to compare" in out) == (1, True)
    assert not output.exists()


def test_the_checker_of_a_backend_is_loaded_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []

    def check_solution(
        task_dir: Path, language: str, files: Mapping[str, str], *, backend: str = "reference"
    ) -> str:
        calls.append((language, backend))
        return "checked"

    module = types.ModuleType("stand_in_checker")
    module.check_solution = check_solution  # type: ignore[attr-defined]
    backends = types.ModuleType("stand_in_checker.backends")
    backends.backend_for = lambda b, lang: b if lang == "cel" else "reference"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "stand_in_checker", module)
    monkeypatch.setitem(sys.modules, "stand_in_checker.backends", backends)
    monkeypatch.setattr(checking, "CHECKER_MODULE", "stand_in_checker")
    assert checking.load_checker("reference") is check_solution
    check = checking.load_checker("processgrid")
    assert check(Path(), "cel", {}) == "checked"
    assert check(Path(), "jsonata", {}) == "checked"
    assert calls == [("cel", "processgrid"), ("jsonata", "reference")]
    with pytest.raises(checking.CheckerUnavailableError, match="unknown backend"):
        checking.load_checker("other")


def test_the_engine_is_described_from_the_pin_of_this_checkout() -> None:
    bench = Path(__file__).parents[2]
    found = checking.describe_checker("processgrid", bench)
    assert found["backend"] == "processgrid"
    assert found["languages"] == ["cel"]
    engine = as_object(found["engine"], "engine")
    assert engine["name"] == "processgrid"
    assert len(str(engine["sha256"])) == 64
    assert checking.describe_checker("reference", bench) == {"backend": "reference"}
    with pytest.raises(checking.CheckerUnavailableError, match="unknown backend"):
        checking.describe_checker("other", bench)


def test_an_engine_without_a_checkout_cannot_be_described(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTHORING_CHECKER_SPEC_ROOT", str(tmp_path))
    with pytest.raises(checking.CheckerUnavailableError, match="not a checkout"):
        checking.describe_checker("processgrid", tmp_path)
