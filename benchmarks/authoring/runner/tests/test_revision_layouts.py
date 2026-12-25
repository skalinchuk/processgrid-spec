"""The runner's resolver of task-set revisions on the layouts shared with both checkers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from authoring_runner.tasks import TaskError, revisions, task_directories

LAYOUTS = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "revision-layouts.json"
CASES: list[dict[str, Any]] = json.loads(LAYOUTS.read_text(encoding="utf-8"))["cases"]


def test_the_shared_layouts_are_there() -> None:
    names = [case["name"] for case in CASES]
    print(f"{len(names)} shared revision layouts")  # noqa: T201 - what was counted
    assert names
    assert len(set(names)) == len(names)
    assert {"error" in case for case in CASES} == {True, False}


def _lay_out(bench: Path, files: list[str]) -> None:
    for name in files:
        path = bench / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"id: {path.parent.name}\n" if path.name == "task.yaml" else "")


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_a_shared_layout_is_resolved_as_it_expects(tmp_path: Path, case: dict[str, Any]) -> None:
    bench = tmp_path / "bench"
    bench.mkdir()
    _lay_out(bench, case["files"])
    if "error" in case:
        with pytest.raises(TaskError) as raised:
            task_directories(bench, case["revision"])
        assert case["error"] in str(raised.value)
        return
    assert list(revisions(bench)) == case["revisions"]
    found = task_directories(bench, case["revision"])
    assert [p.relative_to(bench).as_posix() for p in found.values()] == case["tasks"]
    assert list(found) == [Path(t).name for t in case["tasks"]]
