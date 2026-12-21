"""A run records the tree of the repository it starts at, and refuses inputs that differ."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from authoring_runner.jsonvalue import DataError, read_json
from authoring_runner.provenance import (
    ASSIGNED,
    AT_START,
    INPUTS,
    PROVENANCE,
    REFERENCE_CHECKER,
    Provenance,
    ProvenanceError,
    record_start,
    run_command,
    run_git,
)

from .conftest import FIXTURE_BENCH, StubChecker
from .test_committed import commit, git
from .test_run import run_cli, setup_run


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository holding the fixture benchmark at its usual place, and a schema."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE_BENCH, root / "benchmarks" / "authoring")
    (root / "schemas").mkdir()
    (root / "schemas" / "index.json").write_text("{}\n", encoding="utf-8")
    (root / "README.md").write_text("readme\n", encoding="utf-8")
    git(root, "init", "--quiet")
    commit(root, "the benchmark")
    return root


def start(root: Path, *, resuming: bool = False) -> Provenance:
    bench = root / "benchmarks" / "authoring"
    return record_start(
        bench, bench / "results" / "run", bench / "my-config.yaml", resuming=resuming
    )


def test_a_clean_checkout_records_its_tree(repo: Path) -> None:
    provenance = start(repo)
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    assert provenance == Provenance(tree, AT_START, checker=REFERENCE_CHECKER)
    assert provenance.backend == "reference"
    written = read_json(repo / "benchmarks" / "authoring" / "results" / "run" / PROVENANCE)
    assert written == {
        "format": 1,
        "tree": tree,
        "recorded": AT_START,
        "checker": {"backend": "reference"},
    }


@pytest.mark.parametrize(
    "change",
    [
        "benchmarks/authoring/preamble.md",
        "benchmarks/authoring/tasks/change/rename-step/prompt.md",
        "benchmarks/authoring/checker/new_rule.py",
        "schemas/index.json",
        "tools/src/pgspec/validate.py",
    ],
)
def test_a_changed_or_new_input_refuses_the_run(repo: Path, change: str) -> None:
    path = repo / change
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("changed\n", encoding="utf-8")
    with pytest.raises(
        ProvenanceError, match=rf"1 inputs of the run differ from HEAD \({re.escape(change)}\)"
    ):
        start(repo)
    assert not (repo / "benchmarks" / "authoring" / "results" / "run" / PROVENANCE).exists()


def test_a_staged_or_deleted_input_refuses_the_run(repo: Path) -> None:
    (repo / "benchmarks" / "authoring" / "preamble.md").unlink()
    with pytest.raises(ProvenanceError, match=r"preamble\.md"):
        start(repo)
    git(repo, "add", "--all")
    with pytest.raises(ProvenanceError, match=r"preamble\.md"):
        start(repo)


def test_many_changed_inputs_are_shortened(repo: Path) -> None:
    for index in range(12):
        (repo / "schemas" / f"new-{index}.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(ProvenanceError, match=r"12 inputs .*, \.\.\.\)"):
        start(repo)


def test_results_configuration_and_other_files_are_not_inputs(repo: Path) -> None:
    bench = repo / "benchmarks" / "authoring"
    (bench / "results" / "older").mkdir(parents=True)
    (bench / "results" / "older" / "run.json").write_text("{}\n", encoding="utf-8")
    (bench / "my-config.yaml").write_text("models: []\n", encoding="utf-8")
    (repo / "README.md").write_text("changed\n", encoding="utf-8")
    assert start(repo).recorded == AT_START
    assert {"benchmarks/authoring", "schemas", "tools"} <= set(INPUTS)


def test_a_continued_run_must_be_at_its_own_tree(repo: Path) -> None:
    first = start(repo)
    assert start(repo, resuming=True) == first
    (repo / "benchmarks" / "authoring" / "preamble.md").write_text("new\n", encoding="utf-8")
    commit(repo, "a new preamble")
    with pytest.raises(ProvenanceError, match=f"started at tree {first.tree} and HEAD is tree"):
        start(repo, resuming=True)


def test_a_continued_run_without_provenance_is_refused(repo: Path) -> None:
    with pytest.raises(ProvenanceError, match=r"cannot be continued: provenance\.json is missing"):
        start(repo, resuming=True)


def test_git_failures_are_reported(tmp_path: Path) -> None:
    with pytest.raises(ProvenanceError, match=r"git rev-parse failed: .*not a git repository"):
        run_git(["rev-parse", "--show-toplevel"], tmp_path)
    with pytest.raises(ProvenanceError, match="git cannot be run"):
        run_git(["status"], tmp_path / "absent")


def test_commands_report_status_and_both_streams(tmp_path: Path) -> None:
    script = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    status, output = run_command([sys.executable, "-c", script], tmp_path, {})
    assert status == 3
    assert output.splitlines() == ["out", "err"]


def test_the_command_records_the_tree_and_refuses_changed_inputs(
    tmp_path: Path, repo: Path
) -> None:
    bench = repo / "benchmarks" / "authoring"
    config = setup_run(tmp_path / "conf")
    results = bench / "results" / "run"
    arguments = ("run", "--config", str(config), "--bench", str(bench), "--results", str(results))
    (bench / "preamble.md").write_text("changed\n", encoding="utf-8")
    code, _, err = run_cli(*arguments, check=StubChecker(), git=run_git)
    assert code == 2
    assert "1 inputs of the run differ from HEAD (benchmarks/authoring/preamble.md)" in err
    assert not results.exists()

    commit(repo, "a new preamble")
    code, _, err = run_cli(*arguments, check=StubChecker(), git=run_git)
    assert code == 0, err
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    assert Provenance.read(results) == Provenance(tree, AT_START, checker=REFERENCE_CHECKER)
    log = (results / "run.log").read_text()
    assert f"run at tree {tree} of the repository, checked by reference" in log

    (bench / "preamble.md").write_text("again\n", encoding="utf-8")
    commit(repo, "another preamble")
    code, _, err = run_cli(*arguments, check=StubChecker(), git=run_git)
    assert (code, f"started at tree {tree}" in err) == (2, True)


def test_an_assigned_tree_carries_its_note(tmp_path: Path) -> None:
    assigned = Provenance("a" * 40, ASSIGNED, "measured before trees were recorded")
    assigned.write(tmp_path)
    assert Provenance.read(tmp_path) == assigned
    assert read_json(tmp_path / PROVENANCE) == {
        "format": 1,
        "tree": "a" * 40,
        "recorded": ASSIGNED,
        "note": "measured before trees were recorded",
    }


ENGINE: dict[str, object] = {
    "backend": "processgrid",
    "languages": ["cel"],
    "engine": {"name": "processgrid", "version": "0.1.0", "sha256": "0" * 64, "source": "wheel"},
}


def test_a_run_records_what_checks_it(repo: Path) -> None:
    bench = repo / "benchmarks" / "authoring"
    results = bench / "results" / "run"
    config = bench / "my-config.yaml"
    provenance = record_start(bench, results, config, resuming=False, checker=ENGINE)  # type: ignore[arg-type]
    assert provenance.backend == "processgrid"
    assert Provenance.read(results).checker == ENGINE
    again = record_start(bench, results, config, resuming=True, checker=ENGINE)  # type: ignore[arg-type]
    assert again == provenance


@pytest.mark.parametrize(
    "other",
    [
        {"backend": "reference"},
        {**ENGINE, "engine": {**ENGINE["engine"], "version": "0.1.0a1"}},  # type: ignore[dict-item]
    ],
)
def test_a_continued_run_must_be_checked_as_it_started(repo: Path, other: object) -> None:
    bench = repo / "benchmarks" / "authoring"
    results = bench / "results" / "run"
    config = bench / "my-config.yaml"
    record_start(bench, results, config, resuming=False, checker=ENGINE)  # type: ignore[arg-type]
    with pytest.raises(ProvenanceError, match="continue it with the same checker"):
        record_start(bench, results, config, resuming=True, checker=other)  # type: ignore[arg-type]


def test_a_provenance_without_a_checker_is_of_the_reference_checker(tmp_path: Path) -> None:
    Provenance("a" * 40, AT_START).write(tmp_path)
    found = Provenance.read(tmp_path)
    assert (found.checker, found.backend) == (None, "reference")


@pytest.mark.parametrize(
    ("checker", "message"),
    [({"backend": "other"}, "is not a backend"), ("reference", "checker")],
)
def test_an_unknown_checker_is_refused(tmp_path: Path, checker: object, message: str) -> None:
    (tmp_path / PROVENANCE).write_text(
        json.dumps({"format": 1, "tree": "a" * 40, "recorded": AT_START, "checker": checker}),
        encoding="utf-8",
    )
    with pytest.raises(DataError, match=message):
        Provenance.read(tmp_path)
