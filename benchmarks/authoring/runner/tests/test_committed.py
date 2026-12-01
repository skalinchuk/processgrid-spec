"""The index of the committed runs and the check of every run it lists."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from authoring_runner.jsonvalue import JsonValue

from .conftest import FIXTURE_BENCH, StubChecker
from .test_run import run_cli, setup_run

ELIGIBILITY: JsonValue = {"eligibility": "the eligibility of the expression languages, not a run"}


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One recorded run of the scripted models, made once for the module."""
    base = tmp_path_factory.mktemp("recorded")
    config = setup_run(base / "conf")
    results = base / "run"
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(FIXTURE_BENCH), "--results", str(results),
        check=StubChecker(),
    )  # fmt: skip
    assert code == 0, err
    shutil.copy(config, results / "config.yaml")
    return results


def write_index(results: Path, value: JsonValue) -> None:
    (results / "runs.json").write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def committed(tmp_path: Path, recorded: Path) -> Path:
    """A results directory with two committed runs, an eligibility directory and the index."""
    results = tmp_path / "results"
    for name in ("first", "second"):
        shutil.copytree(recorded, results / name)
    (results / "eligibility").mkdir()
    (results / "eligibility" / "python.json").write_text("{}\n", encoding="utf-8")
    write_index(results, {"format": 1, "runs": ["first", "second"], "not_runs": ELIGIBILITY})
    return results


def check(results: Path) -> tuple[int, list[str]]:
    code, out, _ = run_cli(
        "committed", "--results", str(results), "--bench", str(FIXTURE_BENCH), check=StubChecker()
    )
    return code, out.splitlines()


def test_every_listed_run_is_re_scored(committed: Path) -> None:
    code, out = check(committed)
    assert code == 0, out
    assert out[-1] == "committed runs: 2 re-scored exactly"
    assert sum("the recordings give the same numbers" in line for line in out) == 2


def test_a_run_without_its_manifest_fails(committed: Path) -> None:
    (committed / "second" / "run.json").unlink()
    code, out = check(committed)
    assert code == 1
    assert "committed runs: second/run.json is missing" in out
    assert out[-1] == "committed runs: 1 problems with the index or the runs"


@pytest.mark.parametrize("name", ["config.yaml", "scores.json"])
def test_a_run_without_a_required_file_fails(committed: Path, name: str) -> None:
    (committed / "first" / name).unlink()
    code, out = check(committed)
    assert (code, f"committed runs: first/{name} is missing" in out) == (1, True)


def test_a_run_without_recordings_fails(committed: Path) -> None:
    shutil.rmtree(committed / "first" / "recordings")
    code, out = check(committed)
    assert code == 1
    assert "committed runs: first/recordings/ is missing or holds no round" in out


def test_a_listed_run_that_is_missing_fails(committed: Path) -> None:
    shutil.rmtree(committed / "second")
    code, out = check(committed)
    assert code == 1
    assert "committed runs: second/ is listed in runs.json but missing" in out


def test_an_unlisted_directory_fails(committed: Path) -> None:
    (committed / "third").mkdir()
    (committed / "third" / "scores.json").write_text("{}\n", encoding="utf-8")
    code, out = check(committed)
    assert code == 1
    assert "committed runs: third/ is not listed in runs.json" in out


def test_the_eligibility_directory_must_be_named_as_not_a_run(committed: Path) -> None:
    write_index(committed, {"format": 1, "runs": ["first", "second"]})
    code, out = check(committed)
    assert (code, "committed runs: eligibility/ is not listed in runs.json" in out) == (1, True)


def test_an_empty_index_fails(committed: Path) -> None:
    shutil.rmtree(committed / "first")
    shutil.rmtree(committed / "second")
    write_index(committed, {"format": 1, "runs": [], "not_runs": ELIGIBILITY})
    code, out = check(committed)
    assert code == 1
    assert out == [
        "committed runs: runs.json lists no run",
        "committed runs: 1 problems with the index or the runs",
    ]


@pytest.mark.parametrize(
    ("index", "message"),
    [
        (None, "runs.json is missing"),
        ("not json", "runs.json: "),
        ([], "runs.json: expected an object"),
        ({"format": 2, "runs": []}, "format 2 is not 1"),
        ({"format": 1, "runs": [], "baseline": "x"}, "unknown members baseline"),
        ({"format": 1, "runs": "first"}, "runs: expected a list"),
        ({"format": 1, "runs": ["first"], "not_runs": {"eligibility": 1}}, "not_runs.eligibility"),
    ],
)
def test_an_unreadable_index_fails(committed: Path, index: JsonValue, message: str) -> None:
    path = committed / "runs.json"
    if index is None:
        path.unlink()
    elif isinstance(index, str):
        path.write_text(index, encoding="utf-8")
    else:
        write_index(committed, index)
    code, out = check(committed)
    assert code == 1
    assert out[-1].startswith("committed runs: ")
    assert message in out[-1]


def test_a_run_listed_twice_or_as_both_fails(committed: Path) -> None:
    write_index(
        committed,
        {"format": 1, "runs": ["first", "first", "second", "eligibility"], "not_runs": ELIGIBILITY},
    )
    code, out = check(committed)
    assert code == 1
    assert "committed runs: runs.json lists first more than once" in out
    assert "committed runs: runs.json lists eligibility both as a run and as not a run" in out


def test_a_run_whose_numbers_differ_fails_by_name(committed: Path) -> None:
    scores = committed / "second" / "scores.json"
    scores.write_text(scores.read_text(encoding="utf-8").replace('"calls": ', '"calls": 1'))
    code, out = check(committed)
    assert code == 1
    assert out[-1] == "committed runs: 1 of 2 fail: second"
