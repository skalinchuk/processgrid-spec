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
