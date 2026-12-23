"""Shared helpers of the tests."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from authoring_checker.jsondata import Json
from authoring_checker.spec import find_spec_root

TESTS = Path(__file__).resolve().parent
TASKS = TESTS / "tasks"
SPEC_ROOT = find_spec_root(TESTS)
LANGUAGES = ("cel", "jsonata", "jmespath")

_DIAGNOSTIC: Any = json.loads(
    (SPEC_ROOT / "schemas/common/diagnostic.schema.json").read_text(encoding="utf-8")
)
_VALIDATOR: Any = jsonschema.Draft202012Validator(_DIAGNOSTIC)


def assert_diagnostics(diagnostics: Sequence[Any]) -> None:
    """Every diagnostic is valid under the schema and names a file and a location."""
    for item in diagnostics:
        errors = [str(e.message) for e in _VALIDATOR.iter_errors(item)]
        assert not errors, (item, errors)
        assert isinstance(item, dict)
        found: dict[str, Any] = item  # pyright: ignore[reportUnknownVariableType]
        assert found.get("source"), item
        assert isinstance(found.get("pointer"), str), item


def dump(data: Any) -> str:
    """A manifest as YAML text."""
    text: str = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)  # pyright: ignore[reportUnknownMemberType]
    return text


def write_task(directory: Path, task: Mapping[str, Json], files: Mapping[str, str]) -> Path:
    """Write a task directory: `task.yaml` and the files, by path relative to it."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "task.yaml").write_text(dump(dict(task)), encoding="utf-8")
    for path, text in files.items():
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return directory


SLOW_PATTERN = "^(a+)+$"
"""A nested repetition: a backtracking matcher takes exponential time on a string it rejects."""
SLOW_VALUE = "a" * 40 + "!"
"""A string the slow pattern rejects only after exponential time in a backtracking matcher."""
PROBE = "processes/probe.yaml"


def probe_task(
    directory: Path,
    input_type: Mapping[str, Json],
    scope: Mapping[str, Json],
    *,
    expression: str = "${ input.code == 'a' }",
    literals: Mapping[str, str] | None = None,
) -> tuple[Path, Path]:
    """A task whose process has the input type `input_type` and a behaviour case of `scope`.

    The process gives `ok: <expression>`; the case expects `true`, and the task asserts that the
    input type rejects `{"code": SLOW_VALUE}`. Each key of `literals`, written as a string in the
    task or the type, is replaced in their text by its value, a number that YAML from Python
    would round. Returns the task directory and the directory of its solution.
    """
    process = {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Process",
        "metadata": {"name": "probe", "version": "1.0.0"},
        "spec": {
            "input": dict(input_type),
            "output": {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
            "start": "done",
            "steps": {"done": {"kind": "end", "output": {"ok": expression}}},
        },
    }
    task: dict[str, Json] = {
        "id": "probe",
        "family": "create",
        "title": "A probe of the checker",
        "expressions": True,
        "outputs": [PROBE],
        "checks": {
            "assertions": [
                {
                    "file": PROBE,
                    "pointer": "/spec/input",
                    "op": "rejects",
                    "value": {"code": SLOW_VALUE},
                    "because": "The input type rejects a code that is not all a",
                }
            ],
            "behaviour": [
                {
                    "file": PROBE,
                    "pointer": "/spec/steps/done/output/ok",
                    "cases": [{"scope": dict(scope), "expect": True}],
                }
            ],
        },
    }
    solution = f"solutions/cel/{PROBE}"
    root = write_task(directory, task, {solution: dump(process)})
    for path in (root / "task.yaml", root / solution):
        text = path.read_text(encoding="utf-8")
        for placeholder, literal in (literals or {}).items():
            text = text.replace(placeholder, literal)
        path.write_text(text, encoding="utf-8")
    return root, root / "solutions" / "cel"
