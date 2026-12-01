"""The index of the committed runs and the check of every run it lists."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from authoring_runner.cli import _audit, main  # pyright: ignore[reportPrivateUsage]
from authoring_runner.jsonvalue import JsonValue, as_object, read_json
from authoring_runner.provenance import ASSIGNED, AT_START, Provenance, run_git
from authoring_runner.providers import Secrets

from .conftest import FIXTURE_BENCH, StubChecker, clean_git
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


def git(root: Path, *arguments: str) -> str:
    """Run git in a test repository, without the configuration of the machine."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *arguments]
    completed = subprocess.run(  # noqa: S603
        command, cwd=root, env=environment, capture_output=True, text=True, check=True
    )
    return completed.stdout.strip()


def commit(root: Path, message: str) -> str:
    """Commit everything and return the tree of the new revision."""
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "--message", message)
    return git(root, "rev-parse", "HEAD^{tree}")


def replay_in_process(command: Sequence[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    """Stands in for the runner of an extracted tree: this runner, on that tree's benchmark."""
    assert "VIRTUAL_ENV" not in env
    assert git(cwd, "rev-parse", "--show-toplevel") == str(cwd.parents[2])
    assert list(command[:4]) == ["uv", "run", "--quiet", "--locked"]
    arguments = [str((cwd / a).resolve()) if a == ".." else a for a in command[5:]]
    out = io.StringIO()
    code = main(arguments, check=StubChecker(), out=out, err=out, git=clean_git)
    return code, out.getvalue()


@pytest.fixture
def committed(tmp_path: Path, recorded: Path) -> Path:
    """A repository whose benchmark measured two runs, committed after it with the index."""
    root = tmp_path / "repo"
    bench = root / "benchmarks" / "authoring"
    shutil.copytree(FIXTURE_BENCH, bench)
    (bench / "runner").mkdir()
    (bench / "runner" / "README.md").write_text("runner\n", encoding="utf-8")
    git(root, "init", "--quiet")
    tree = commit(root, "the benchmark")
    results = bench / "results"
    for name in ("first", "second"):
        shutil.copytree(recorded, results / name)
        Provenance(tree, AT_START).write(results / name)
    (results / "eligibility").mkdir()
    (results / "eligibility" / "python.json").write_text("{}\n", encoding="utf-8")
    write_index(
        results,
        {"format": 1, "runs": ["first", "second"], "baseline": None, "not_runs": ELIGIBILITY},
    )
    commit(root, "the runs")
    return results


def check(results: Path) -> tuple[int, list[str]]:
    code, out, _ = run_cli(
        "committed", "--results", str(results), "--bench", str(results.parent),
        check=StubChecker(), git=run_git, command=replay_in_process,
    )  # fmt: skip
    return code, out.splitlines()


def set_baseline(results: Path, baseline: str | None) -> None:
    index = as_object(read_json(results / "runs.json"), "index")
    write_index(results, {**index, "baseline": baseline})


def test_every_listed_run_is_replayed_at_its_tree(committed: Path) -> None:
    code, out = check(committed)
    assert code == 0, out
    assert out[-1] == (
        "committed runs: 2 runs replayed at their own trees (1 trees); "
        "no baseline named, none re-scored at this revision"
    )
    assert sum("the recordings agree with their responses" in line for line in out) == 2
    assert sum("the recordings give the same numbers" in line for line in out) == 2


def test_the_baseline_is_also_re_scored_at_this_revision(committed: Path) -> None:
    set_baseline(committed, "second")
    code, out = check(committed)
    assert code == 0, out
    assert sum("the recordings give the same numbers" in line for line in out) == 3
    assert out[-1].endswith("; baseline second re-scored exactly at this revision")


def change_a_verdict(results: Path) -> None:
    """Change the reference solution the stand-in checker compares with, and commit it."""
    solution = results.parent / "tasks" / "change" / "rename-step" / "solutions" / "cel"
    for path in sorted(solution.rglob("*.yaml")):
        path.write_text(path.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    commit(results.parents[2], "a change of the checker's verdicts")


def test_a_change_of_verdicts_leaves_the_runs_standing_at_their_trees(committed: Path) -> None:
    change_a_verdict(committed)
    code, out = check(committed)
    assert code == 0, out
    assert out[-1].startswith("committed runs: 2 runs replayed at their own trees")


def test_a_change_of_verdicts_fails_the_baseline(committed: Path) -> None:
    set_baseline(committed, "first")
    change_a_verdict(committed)
    code, out = check(committed)
    assert code == 1
    assert out[-1] == (
        "committed runs: 1 failed: first (as the baseline); baseline first differs at this revision"
    )


def test_a_tree_missing_from_the_clone_fails(committed: Path) -> None:
    other = "f" * 40
    Provenance(other, AT_START).write(committed / "second")
    code, out = check(committed)
    assert code == 1
    assert f"second: tree {other} is not in this clone: fetch the whole history" in "\n".join(out)
    assert out[-1].startswith("committed runs: 1 failed: second; ")


def test_a_run_whose_response_was_changed_fails_before_its_replay(committed: Path) -> None:
    path = committed / "first" / "recordings" / "rename-step" / "big" / "cel" / "round-0.json"
    record = as_object(read_json(path), "round")
    record["response"] = {"text": "No manifest returned."}
    path.write_text(json.dumps(record), encoding="utf-8")
    code, out = check(committed)
    assert code == 1
    assert any("text is not the answer of the recorded response" in line for line in out)
    assert out[-1].startswith("committed runs: 1 failed: first; ")


def test_a_run_measured_with_its_tree_needs_its_spend_ledger(committed: Path) -> None:
    assert (committed / "first" / "spend.jsonl").is_file()
    (committed / "first" / "spend.jsonl").unlink()
    code, out = check(committed)
    assert (code, "committed runs: first/spend.jsonl is missing" in out) == (1, True)
    tree = Provenance.read(committed / "first").tree
    Provenance(tree, ASSIGNED, "measured before the ledger").write(committed / "first")
    assert check(committed)[0] == 0


def test_a_run_without_its_provenance_fails(committed: Path) -> None:
    (committed / "first" / "provenance.json").unlink()
    code, out = check(committed)
    assert (code, "committed runs: first/provenance.json is missing" in out) == (1, True)


@pytest.mark.parametrize(
    ("provenance", "message"),
    [
        ("not json", "provenance.json: "),
        ({"format": 2}, "format 2 is not 1"),
        ({"format": 1, "tree": "HEAD", "recorded": AT_START}, "tree 'HEAD' is not a git object"),
        ({"format": 1, "tree": "a" * 40, "recorded": "later"}, "recorded is 'later'"),
        ({"format": 1, "tree": "a" * 40, "recorded": ASSIGNED}, "needs a note saying why"),
    ],
)
def test_an_unreadable_provenance_fails(
    committed: Path, provenance: JsonValue, message: str
) -> None:
    path = committed / "first" / "provenance.json"
    path.write_text(provenance if isinstance(provenance, str) else json.dumps(provenance))
    code, out = check(committed)
    assert code == 1
    assert any(line.startswith("committed runs: first/provenance.json") for line in out), out
    assert message in "\n".join(out)


def test_a_run_without_its_manifest_is_not_audited(committed: Path) -> None:
    out = io.StringIO()
    assert _audit(committed / "eligibility", Secrets(), out) is False
    assert "no run.json" in out.getvalue()
    (committed / "first" / "run.json").write_text('{"plan": 1}', encoding="utf-8")
    assert _audit(committed / "first", Secrets(), out) is False
    assert "config: expected an object" in out.getvalue()


def test_the_baseline_must_be_a_listed_run(committed: Path) -> None:
    set_baseline(committed, "eligibility")
    code, out = check(committed)
    assert code == 1
    assert "committed runs: runs.json names eligibility as the baseline but not as a run" in out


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
    write_index(committed, {"format": 1, "runs": ["first", "second"], "baseline": None})
    code, out = check(committed)
    assert (code, "committed runs: eligibility/ is not listed in runs.json" in out) == (1, True)


def test_an_empty_index_fails(committed: Path) -> None:
    shutil.rmtree(committed / "first")
    shutil.rmtree(committed / "second")
    write_index(committed, {"format": 1, "runs": [], "baseline": None, "not_runs": ELIGIBILITY})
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
        ({"format": 1, "runs": [], "baseline": None, "base": "x"}, "unknown members base"),
        ({"format": 1, "runs": "first", "baseline": None}, "runs: expected a list"),
        ({"format": 1, "runs": ["first"]}, "baseline is missing; null names no baseline"),
        ({"format": 1, "runs": ["first"], "baseline": 1}, "baseline: expected a string"),
        (
            {"format": 1, "runs": ["first"], "baseline": None, "not_runs": {"eligibility": 1}},
            "not_runs.eligibility",
        ),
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
        {
            "format": 1,
            "runs": ["first", "first", "second", "eligibility"],
            "baseline": None,
            "not_runs": ELIGIBILITY,
        },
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
    assert out[-1].startswith("committed runs: 1 failed: second; no baseline named")
