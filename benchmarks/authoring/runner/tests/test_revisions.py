"""Revisions of the task set: which directories make up a revision, how a run names the one it
measures, and that a run is re-scored with the revision it names."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from authoring_runner.config import ConfigError, parse_config
from authoring_runner.evidence import RunSpec
from authoring_runner.fake import FakeModel, FakeScript
from authoring_runner.jsonvalue import as_object, read_json
from authoring_runner.loop import RunError, rescore
from authoring_runner.model import CallContext, Message, ModelError
from authoring_runner.providers import Secrets
from authoring_runner.recording import Recorder
from authoring_runner.tasks import TaskError, discover_tasks, revisions, task_directories

from .conftest import StubChecker, fake_model, write_config
from .test_run import cells, run_cli

REVISED = "# revised in revision 2\n"


def _revise(bench: Path, family: str, task_id: str, number: int = 2) -> Path:
    """Copy a task of ``tasks/`` into revision ``number`` and change its reference solutions."""
    target = bench / "revisions" / str(number) / family / task_id
    shutil.copytree(bench / "tasks" / family / task_id, target)
    for solution in sorted((target / "solutions").rglob("*.yaml")):
        solution.write_text(solution.read_text(encoding="utf-8") + REVISED, encoding="utf-8")
    return target


def test_the_task_set_without_revisions_has_revision_1(bench: Path) -> None:
    assert revisions(bench) == (1,)
    directories = task_directories(bench, 1)
    assert list(directories) == ["rename-step", "route-sample", "fix-filter"]
    assert directories["rename-step"] == bench / "tasks" / "change" / "rename-step"


def test_a_revision_replaces_its_tasks_and_keeps_the_others(bench: Path) -> None:
    revised = _revise(bench, "change", "rename-step")
    assert revisions(bench) == (1, 2)
    first = task_directories(bench, 1)
    second = task_directories(bench, 2)
    assert first["rename-step"] == bench / "tasks" / "change" / "rename-step"
    assert second["rename-step"] == revised
    assert second["route-sample"] == first["route-sample"]
    assert list(second) == list(first)
    assert [t.directory for t in discover_tasks(bench, ("rename-step",), 2)] == [revised]
    assert [t.directory for t in discover_tasks(bench, ("rename-step",))] == [first["rename-step"]]


def test_a_revision_builds_on_the_one_before_and_may_add_a_task(bench: Path) -> None:
    _revise(bench, "change", "rename-step")
    added = bench / "revisions" / "3" / "create" / "new-task"
    shutil.copytree(bench / "tasks" / "create" / "route-sample", added)
    task = added / "task.yaml"
    task.write_text(
        task.read_text(encoding="utf-8").replace("id: route-sample", "id: new-task"),
        encoding="utf-8",
    )
    third = task_directories(bench, 3)
    assert third["rename-step"] == bench / "revisions" / "2" / "change" / "rename-step"
    assert third["new-task"] == added
    assert list(third) == ["rename-step", "new-task", "route-sample", "fix-filter"]
    assert "new-task" not in task_directories(bench, 2)


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ({"revisions/two/change/x/task.yaml": ""}, "not a revision"),
        ({"revisions/1/change/x/task.yaml": ""}, "not a revision"),
        ({"revisions/02/change/x/task.yaml": ""}, "not a revision"),
        ({"revisions/notes.md": ""}, "not a revision"),
        ({"revisions/3/change/x/task.yaml": ""}, r"are \[3\], not \[2\]"),
        ({"revisions/2/readme.md": ""}, "changes no task"),
        ({"revisions/2/other/rename-step/task.yaml": ""}, "family"),
        ({"revisions/2/create/rename-step/task.yaml": ""}, "another family"),
    ],
)
def test_a_badly_laid_out_revision_is_refused(
    bench: Path, layout: dict[str, str], message: str
) -> None:
    for name, text in layout.items():
        path = bench / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    with pytest.raises(TaskError, match=message):
        task_directories(bench, 2)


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
    _revise(bench, "change", "rename-step")
    assert len(task_directories(bench, 2)) == 3
    path = bench / layout
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id: x\n", encoding="utf-8")
    with pytest.raises(TaskError, match=message) as raised:
        task_directories(bench, 2)
    print(f"refused: {raised.value}")  # noqa: T201 - what was counted and refused


def test_a_revised_task_without_task_yaml_is_refused_not_replaced_silently(bench: Path) -> None:
    revised = _revise(bench, "change", "rename-step")
    (revised / "task.yaml").rename(revised / "task.yml")
    _revise(bench, "create", "route-sample")
    with pytest.raises(TaskError, match="rename-step is not a task directory"):
        task_directories(bench, 2)


def test_a_task_set_without_tasks_or_an_unknown_revision_is_refused(
    bench: Path, tmp_path: Path
) -> None:
    with pytest.raises(TaskError, match="no revision 2"):
        task_directories(bench, 2)
    with pytest.raises(TaskError, match="not a directory"):
        revisions(tmp_path / "nothing")
    shutil.copytree(bench / "tasks" / "change" / "rename-step", bench / "tasks" / "other" / "x")
    with pytest.raises(TaskError, match="family"):
        task_directories(bench, 1)


def test_two_tasks_of_one_identifier_are_refused(bench: Path) -> None:
    shutil.copytree(bench / "tasks" / "change" / "rename-step", bench / "tasks" / "create" / "r")
    shutil.move(bench / "tasks" / "create" / "r", bench / "tasks" / "create" / "rename-step")
    with pytest.raises(TaskError, match="share an identifier"):
        task_directories(bench, 1)


def test_a_configuration_names_its_revision() -> None:
    base: dict[str, object] = {"spend_cap_usd": 1, "models": [fake_model("m", "frontier")]}
    assert parse_config(base).task_set == 1
    config = parse_config({**base, "task_set": 2})
    assert config.task_set == 2
    assert config.snapshot()["task_set"] == 2
    for wrong in (0, -1, "2", 1.5):
        with pytest.raises(ConfigError, match="task_set"):
            parse_config({**base, "task_set": wrong})


def test_a_recorded_run_without_a_revision_measured_revision_1() -> None:
    run: dict[str, object] = {
        "config": {"languages": ["cel"], "correction_rounds": 0, "models": []},
        "plan": [],
        "status": "complete",
    }
    assert RunSpec.from_json(run).task_set == 1  # type: ignore[arg-type]
    run["config"] = {**run["config"], "task_set": 2}  # type: ignore[dict-item]
    assert RunSpec.from_json(run).task_set == 2  # type: ignore[arg-type]


def _config(directory: Path, task_set: int | None) -> Path:
    extra = {} if task_set is None else {"task_set": task_set}
    return write_config(directory, [fake_model("big", "frontier")], {}, **extra)


def test_a_run_measures_and_is_rescored_with_the_revision_it_names(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    _revise(bench, "change", "rename-step")
    results = tmp_path / "results"
    config = _config(tmp_path / "conf", 2)
    base = ("--bench", str(bench), "--results", str(results), "--task", "rename-step")
    code, _, err = run_cli("run", "--config", str(config), *base, check=checker)
    assert code == 0, err
    run = as_object(read_json(results / "run.json"), "run")
    assert as_object(run["config"], "config")["task_set"] == 2
    round_0 = results / "recordings" / "rename-step" / "big" / "cel" / "round-0.json"
    assert REVISED.strip() in json.dumps(read_json(round_0))
    scores = as_object(read_json(results / "scores.json"), "scores")
    assert [row["solved"] for row in cells(scores).values()] == [True, True, True]

    code, out, _ = run_cli(
        "rescore", "--check", "--results", str(results), "--bench", str(bench), check=checker
    )
    assert code == 0, out

    # The same recordings checked against revision 1 are not solved: the revision matters.
    config_of_run = as_object(run["config"], "config")
    del config_of_run["task_set"]
    (results / "run.json").write_text(json.dumps(run), encoding="utf-8")
    code, out, _ = run_cli(
        "rescore", "--check", "--results", str(results), "--bench", str(bench), check=checker
    )
    assert code == 1
    assert "differs" in out


def test_a_run_is_not_continued_with_another_revision(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    _revise(bench, "change", "rename-step")
    results = tmp_path / "results"
    base = ("--bench", str(bench), "--results", str(results), "--task", "rename-step")
    first = _config(tmp_path / "first", None)
    assert run_cli("run", "--config", str(first), *base, check=checker)[0] == 0
    named = _config(tmp_path / "named", 1)
    assert run_cli("run", "--config", str(named), *base, check=checker)[0] == 0
    second = _config(tmp_path / "second", 2)
    code, _, err = run_cli("run", "--config", str(second), *base, check=checker)
    assert code == 2
    assert "another run" in err


def test_a_run_of_a_revision_that_does_not_exist_is_refused_before_any_call(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = _config(tmp_path / "conf", 2)
    results = tmp_path / "results"
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        check=checker,
    )  # fmt: skip
    assert code == 2
    assert "no revision 2" in err
    assert checker.calls == 0
    assert not (results / "run.json").exists()


def test_the_scripted_model_answers_from_its_revision(bench: Path) -> None:
    _revise(bench, "change", "rename-step")
    message = (Message("user", "go"),)
    context = CallContext("rename-step", "cel", 0)
    assert REVISED in FakeModel(FakeScript.parse(None), bench, 2).complete(message, context).text
    assert REVISED not in FakeModel(FakeScript.parse(None), bench).complete(message, context).text
    with pytest.raises(ModelError, match="no revision 3"):
        FakeModel(FakeScript.parse(None), bench, 3).complete(message, context)


def test_a_run_whose_task_its_revision_lacks_is_not_rescored(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    results = tmp_path / "results"
    config = _config(tmp_path / "conf", None)
    base = ("--bench", str(bench), "--results", str(results), "--task", "rename-step")
    assert run_cli("run", "--config", str(config), *base, check=checker)[0] == 0
    shutil.move(bench / "tasks" / "change" / "rename-step", bench / "tasks" / "create")
    with pytest.raises(RunError, match="no task change/rename-step"):
        rescore(bench, checker, Recorder(results, Secrets()))
