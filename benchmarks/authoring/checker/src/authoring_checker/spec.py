"""The specification the checker reads: its schemas, and `pgspec validate` for schema validity.

Schema validity is decided by the specification's own command, `pgspec validate`, which is its
interface for validating documents from outside; the checker does not validate schemas itself.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from authoring_checker.jsondata import Json

ROOT_VARIABLE = "AUTHORING_CHECKER_SPEC_ROOT"

# The finding codes of `pgspec validate` for a file that cannot be read as JSON data, and the
# codes of static validation that name the same problems for a file of manifests.
READING_CODES = {
    "PGD001": "PGV001",
    "PGD002": "PGV001",
    "PGD003": "PGV001",
    "PGD004": "PGV002",
    "PGD005": "PGV003",
}


class SpecError(Exception):
    """The specification cannot be found or its command failed."""


def is_spec_root(directory: Path) -> bool:
    """Whether a directory is the root of a checkout of the specification."""
    return (directory / "schemas" / "index.json").is_file() and (
        directory / "tools" / "pyproject.toml"
    ).is_file()


def find_spec_root(*starts: Path) -> Path:
    """The root of the specification: from the environment, or above a start or this file."""
    named = os.environ.get(ROOT_VARIABLE)
    if named:
        if is_spec_root(Path(named)):
            return Path(named).resolve()
        raise SpecError(f"{ROOT_VARIABLE}={named} is not a checkout of the specification")
    for start in (*starts, Path.cwd(), Path(__file__)):
        resolved = start.resolve()
        for candidate in (resolved, *resolved.parents):
            if is_spec_root(candidate):
                return candidate
    raise SpecError(f"no checkout of the specification found; set {ROOT_VARIABLE}")


@dataclass(frozen=True)
class FileReport:
    """What `pgspec validate` reported for one file."""

    readable: bool
    diagnostics: tuple[dict[str, Json], ...]


_CACHE: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, FileReport]] = {}


def validate_texts(root: Path, texts: Mapping[str, str]) -> dict[str, FileReport]:
    """Validate files, given by name and text, each against the schema of its kind."""
    key = (str(root), tuple(sorted(texts.items())))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    with tempfile.TemporaryDirectory(prefix="authoring-check-") as directory:
        paths: dict[str, Path] = {}
        for index, (name, text) in enumerate(sorted(texts.items())):
            # Each file in a directory of its own, under its own name, so that the suffix is kept.
            target = Path(directory) / str(index) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            paths[name] = target
        reports = _run_validate(root, list(paths.values()))
    out: dict[str, FileReport] = {}
    for name, path in paths.items():
        out[name] = reports[str(path)]
    _CACHE[key] = out
    return out


def _run_validate(root: Path, paths: list[Path]) -> dict[str, FileReport]:
    if not paths:
        return {}
    command = [
        "uv",
        "run",
        "--quiet",
        "--locked",
        "--project",
        str(root / "tools"),
        "pgspec",
        "--root",
        str(root),
        "validate",
        *(str(path) for path in paths),
    ]
    completed = subprocess.run(  # noqa: S603 - a fixed command of the specification
        command, capture_output=True, text=True, check=False
    )
    if completed.returncode not in (0, 1):
        raise SpecError(f"pgspec validate failed ({completed.returncode}): {completed.stderr}")
    report = cast("dict[str, Json]", json.loads(completed.stdout))
    out: dict[str, FileReport] = {}
    for entry in cast("list[dict[str, Json]]", report["files"]):
        diagnostics = cast("list[dict[str, Json]]", entry["diagnostics"])
        readable = entry.get("schema") is not None
        out[str(entry["path"])] = FileReport(readable, tuple(diagnostics))
    return out


def load_json(root: Path, path: str) -> Json:
    """Read a JSON file of the specification."""
    return cast("Json", json.loads((root / path).read_text(encoding="utf-8")))
