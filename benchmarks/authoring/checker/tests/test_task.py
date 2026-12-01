"""Reading `task.yaml`."""

from __future__ import annotations

from pathlib import Path

import pytest

from authoring_checker.task import TaskError, load_task

GOOD = "id: t\nfamily: create\noutputs: [a.yaml]\n"


@pytest.mark.parametrize(
    "text",
    [
        "- 1\n",
        "id: t\nfamily: other\noutputs: []\n",
        "id: t\nfamily: create\n",
        GOOD + "inexpressible: [python]\n",
        GOOD + "checks: []\n",
        GOOD + "checks: {assertions: [1]}\n",
        GOOD + "checks: {assertions: [{file: a.yaml, pointer: /a, op: near}]}\n",
        GOOD + "checks: {assertions: [{file: a.yaml, pointer: a, op: exists}]}\n",
        GOOD + "checks: {assertions: [{file: a.yaml, pointer: /a, op: exists, default: 1}]}\n",
        GOOD + "checks: {behaviour: [1]}\n",
        GOOD + "checks: {behaviour: [{file: a.yaml, pointer: /a, cases: [1]}]}\n",
        GOOD + "checks: {behaviour: [{file: a.yaml, pointer: /a, cases: [{scope: 1}]}]}\n",
        GOOD + "checks: {behaviour: [{file: a.yaml, pointer: /a, cases: [{scope: {}}]}]}\n",
        GOOD + "checks: {behaviour: [{file: a.yaml, pointer: /a, types: 1, cases: []}]}\n",
    ],
)
def test_malformed_tasks_are_rejected(tmp_path: Path, text: str) -> None:
    (tmp_path / "task.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(TaskError):
        load_task(tmp_path)


def test_missing_task_file_and_empty_parts(tmp_path: Path) -> None:
    with pytest.raises(TaskError):
        load_task(tmp_path)
    (tmp_path / "task.yaml").write_text(GOOD, encoding="utf-8")
    task = load_task(tmp_path)
    assert task.start_files() == {}
    assert task.wrong_expectation("x") == {}
    assert task.assertions == ()
