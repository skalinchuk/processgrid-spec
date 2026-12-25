"""Revisions of the task set: which task directories make up each revision, and the command that
judges a revision."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from authoring_checker import cli
from authoring_checker.backends import REFERENCE
from authoring_checker.cli import main
from authoring_checker.jobs import task_directories as below
from authoring_checker.revisions import RevisionError, latest, revisions, task_directories
from authoring_checker.taskset import checker_of, judge_task_set

from .conftest import SPEC_ROOT, TASKS
from .test_taskset import _task_set  # pyright: ignore[reportPrivateUsage]

ACIDIC = ("change", "flag-acidic-vial")


@pytest.fixture
def bench(tmp_path: Path) -> Path:
    """A benchmark whose revision 1 is the tasks of the tests."""
    target = tmp_path / "bench"
    shutil.copytree(TASKS, target / "tasks")
    return target


def _revise(bench: Path, family: str, task_id: str, number: int = 2) -> Path:
    target = bench / "revisions" / str(number) / family / task_id
    shutil.copytree(bench / "tasks" / family / task_id, target)
    return target


def test_the_tasks_alone_are_revision_1(bench: Path) -> None:
    assert revisions(bench) == (1,)
    assert latest(bench) == 1
    assert task_directories(bench, 1) == list(below(bench / "tasks"))


def test_a_revision_replaces_its_tasks_and_keeps_the_others(bench: Path) -> None:
    revised = _revise(bench, *ACIDIC)
    assert latest(bench) == 2
    first = task_directories(bench, 1)
    second = task_directories(bench, 2)
    assert [d.name for d in second] == [d.name for d in first]
    assert revised in second
    assert bench / "tasks" / "change" / "flag-acidic-vial" in first
    assert [d for d in second if d != revised] == [d for d in first if d.name != ACIDIC[1]]


def test_a_later_revision_builds_on_the_one_before(bench: Path) -> None:
    second = _revise(bench, *ACIDIC)
    added = bench / "revisions" / "3" / "create" / "other"
    added.mkdir(parents=True)
    (added / "task.yaml").write_text("id: other\n", encoding="utf-8")
    third = task_directories(bench, 3)
    assert second in third
    assert added in third
    assert added not in task_directories(bench, 2)


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ("revisions/two/change/x/task.yaml", "not a revision"),
        ("revisions/1/change/x/task.yaml", "not a revision"),
        ("revisions/02/change/x/task.yaml", "not a revision"),
        ("revisions/notes.md", "not a revision"),
        ("revisions/3/change/x/task.yaml", r"are \[3\], not \[2\]"),
        ("revisions/2/readme.md", "changes no task"),
        ("revisions/2/other/x/task.yaml", "family"),
        ("revisions/2/create/flag-acidic-vial/task.yaml", "another family"),
        ("tasks/create/flag-acidic-vial/task.yaml", "share an identifier"),
    ],
)
def test_a_badly_laid_out_task_set_is_refused(bench: Path, layout: str, message: str) -> None:
    path = bench / layout
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id: x\n", encoding="utf-8")
    with pytest.raises(RevisionError, match=message):
        task_directories(bench, latest(bench) if "share" in message else 2)


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ("revisions/2/create/route-sample/task.yml", "not a task directory"),
        ("revisions/2/change/notes.md", "not a task directory"),
        ("revisions/2/notes.md", "not the directory of a family"),
        ("revisions/2/.hidden", "not the directory of a family"),
        ("tasks/create/half-written/prompt.md", "not a task directory"),
        ("tasks/notes.md", "not the directory of a family"),
    ],
)
def test_anything_but_task_directories_in_a_revision_is_refused(
    bench: Path, layout: str, message: str
) -> None:
    _revise(bench, *ACIDIC)
    assert len(task_directories(bench, 2)) == 3
    path = bench / layout
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id: x\n", encoding="utf-8")
    with pytest.raises(RevisionError, match=message) as raised:
        task_directories(bench, 2)
    print(f"refused: {raised.value}")  # noqa: T201 - what was counted and refused


def test_a_revised_task_without_task_yaml_is_refused_not_replaced_silently(bench: Path) -> None:
    revised = _revise(bench, *ACIDIC)
    (revised / "task.yaml").rename(revised / "task.yml")
    _revise(bench, "create", "route-sample")
    with pytest.raises(RevisionError, match="flag-acidic-vial is not a task directory"):
        task_directories(bench, 2)


def test_an_unknown_revision_or_no_tasks_is_refused(bench: Path, tmp_path: Path) -> None:
    with pytest.raises(RevisionError, match="no revision 2"):
        task_directories(bench, 2)
    with pytest.raises(RevisionError, match="not a directory"):
        revisions(tmp_path / "nothing")


def test_a_list_of_task_directories_is_judged(bench: Path) -> None:
    _revise(bench, *ACIDIC)
    table = judge_task_set(task_directories(bench, 2), "cel", checker_of(REFERENCE, SPEC_ROOT))
    summary = table["summary"]
    assert isinstance(summary, dict)
    assert summary["tasks"] == 3
    assert summary["disagreements"] == 0
    with pytest.raises(ValueError, match="list of task directories holds no task"):
        judge_task_set([], "cel", checker_of(REFERENCE, SPEC_ROOT))


def test_the_command_judges_a_revision(
    bench: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _revise(bench, *ACIDIC)
    asked: list[int] = []

    def directories(_: Path, revision: int) -> list[Path]:
        asked.append(revision)
        return task_directories(bench, revision)

    def newest(_: Path) -> int:
        return latest(bench)

    monkeypatch.setattr(cli, "latest", newest)
    monkeypatch.setattr(cli, "task_directories", directories)
    out_file = bench / "table.json"
    assert main(["task-set", "--language", "cel", "--out", str(out_file)]) == 0
    assert "task-set cel with reference at revision 2: 3 tasks" in capsys.readouterr().out
    assert '"revision": 2' in out_file.read_text(encoding="utf-8")
    assert main(["task-set", "--language", "cel", "--revision", "1"]) == 0
    assert "at revision 1: 3 tasks" in capsys.readouterr().out
    assert asked == [2, 1]


def test_the_command_refuses_an_unknown_revision_and_two_choices(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["task-set", "--language", "cel", "--revision", "999"])
    assert exit_.value.code == 2
    assert "no revision 999" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exit_:
        main(["task-set", "--language", "cel", "--revision", "1", "--tasks", str(TASKS)])
    assert exit_.value.code == 2
    assert "not allowed" in capsys.readouterr().err


def test_the_command_lists_the_disagreements_of_a_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tasks = _task_set(tmp_path, {"reference": ("not: [", {})})

    def directories(_: Path, revision: int) -> list[Path]:
        assert revision == 7
        return list(below(tasks))

    monkeypatch.setattr(cli, "task_directories", directories)
    assert main(["task-set", "--language", "cel", "--revision", "7"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "DISAGREES t solution reference: it does not solve the task"
    assert lines[-1].startswith("task-set cel with reference at revision 7: 1 tasks")


def _on_revisions(monkeypatch: pytest.MonkeyPatch, bench: Path) -> list[int]:
    """Make the commands read the revisions of `bench`; returns the revisions asked for."""
    asked: list[int] = []

    def directories(_: Path, revision: int) -> list[Path]:
        asked.append(revision)
        return task_directories(bench, revision)

    monkeypatch.setattr(cli, "task_directories", directories)
    return asked


def test_the_jobs_and_the_table_of_a_revision_name_it(
    bench: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    revised = _revise(bench, *ACIDIC)
    asked = _on_revisions(monkeypatch, bench)
    jobs_file, table_file = bench / "jobs.json", bench / "table.json"
    assert main(["expressions", "--revision", "2", "--out", str(jobs_file)]) == 0
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    assert jobs["revision"] == 2
    assert list(jobs)[:2] == ["formatVersion", "revision"]
    assert jobs["jobs"]
    assert "jobs of 3 tasks of revision 2" in capsys.readouterr().out
    assert main(
        ["eligibility", "--revision", "2", "--jobs", str(jobs_file), "--out", str(table_file)]
    ) in (0, 1)
    table = json.loads(table_file.read_text(encoding="utf-8"))
    assert table["revision"] == 2
    assert [row["task"] for row in table["tasks"]] == [d.name for d in task_directories(bench, 2)]
    assert f"revision 2: 3 tasks, {len(jobs['jobs'])} jobs" in capsys.readouterr().out
    assert asked == [2, 2]
    # The revised task is read from its revision: its jobs are of the revised directory.
    assert revised in task_directories(bench, 2)


def test_the_jobs_of_another_revision_are_refused(
    bench: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _revise(bench, *ACIDIC)
    _on_revisions(monkeypatch, bench)
    of_tasks = bench / "jobs.json"
    of_tasks.write_text(json.dumps({"formatVersion": 1, "jobs": []}), encoding="utf-8")
    of_two = bench / "jobs-2.json"
    of_two.write_text(json.dumps({"formatVersion": 1, "revision": 2, "jobs": []}), encoding="utf-8")
    out = str(bench / "x.json")
    for arguments, message in (
        (["--revision", "2", "--jobs", str(of_tasks)], "are of revision None, not of revision 2"),
        (["--tasks", str(TASKS), "--jobs", str(of_two)], "are of revision 2, not of revision None"),
        (["--revision", "2", "--tasks", str(TASKS)], "not allowed"),
    ):
        with pytest.raises(SystemExit) as exit_:
            main(["eligibility", *arguments, "--out", out])
        assert exit_.value.code == 2
        assert message in capsys.readouterr().err


def test_an_unknown_revision_or_an_empty_task_set_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = str(tmp_path / "x.json")
    for command in ("expressions", "eligibility"):
        with pytest.raises(SystemExit) as exit_:
            main([command, "--revision", "999", "--out", out])
        assert exit_.value.code == 2
        assert "no revision 999" in capsys.readouterr().err
        empty = tmp_path / f"empty-{command}"
        empty.mkdir()
        with pytest.raises(SystemExit) as exit_:
            main([command, "--tasks", str(empty), "--out", out])
        assert exit_.value.code == 2
        assert "there is no task" in capsys.readouterr().err
