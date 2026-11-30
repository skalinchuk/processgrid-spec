"""Shared fixtures: temporary repositories and a guard against network access."""

import json
import os
import shutil
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from pgspec.check import Report, run_check
from pgspec.config import DIAGNOSTICS_PATH, JSON_SCHEMA_DIALECT, SPEC_BASE_URI
from pgspec.diagnostics import DiagnosticTable, load_table
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet, load_schemas

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def repository_schemas() -> SchemaSet:
    """Return the schemas of this repository, loaded once for every test that reads them.

    The tests only read them: the set is never changed, and the repository is not
    changed while the tests run.
    """
    loaded, findings, _ = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert findings == []
    return loaded


@pytest.fixture(scope="session")
def repository_table() -> DiagnosticTable:
    """Return the table of schema diagnostics of this repository, loaded once."""
    return load_table(REPOSITORY_ROOT)


@pytest.fixture(scope="session")
def repository_report() -> Report:
    """Return the whole check of this repository, run once for every test that reads it."""
    return run_check(REPOSITORY_ROOT)


class NetworkAccessError(AssertionError):
    """Raised when code under test tries to open a socket."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test whose code opens a socket: the checker must work offline."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise NetworkAccessError("network access attempted")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def clean_git_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drop variables a calling git hook exports, and any user or system git config."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.invalid")


def git(root: Path, *arguments: str) -> str:
    """Run git in ``root`` and return its output."""
    completed = subprocess.run(
        ["git", *arguments], cwd=root, check=True, capture_output=True, text=True
    )
    return completed.stdout


class Repo:
    """A temporary repository that tests fill with files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        git(root, "init", "--quiet", "--initial-branch=main")

    def write(self, path: str, content: str | bytes) -> Path:
        """Write a file as given."""
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        return target

    def write_json(self, path: str, data: object) -> Path:
        """Write data as canonical JSON."""
        return self.write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def read(self, path: str) -> str:
        """Read a file back."""
        return (self.root / path).read_bytes().decode("utf-8")

    def schema(self, path: str, body: dict[str, object] | None = None) -> Path:
        """Write a schema file that satisfies every schema rule unless ``body`` overrides it.

        A ``None`` value in ``body`` removes that keyword.
        """
        schema: dict[str, object] = {
            "$schema": JSON_SCHEMA_DIALECT,
            "$id": SPEC_BASE_URI + path,
            "title": "Sample",
            "description": "A sample schema.",
            **(body or {}),
        }
        return self.write_json(path, {k: v for k, v in schema.items() if v is not None})

    def diagnostics_table(self) -> Path:
        """Copy the real diagnostics table of this repository into the temporary one."""
        target = self.root / DIAGNOSTICS_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPOSITORY_ROOT / DIAGNOSTICS_PATH, target)
        return target

    def check(self) -> Report:
        """Run the whole check."""
        return run_check(self.root)

    def codes(self) -> list[str]:
        """Run the whole check and return the rendered findings."""
        return [finding.render() for finding in self.check().sorted_findings()]


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[Repo]:
    """Return an empty temporary repository."""
    root = tmp_path / "repo"
    root.mkdir()
    yield Repo(root)


WIDGET = "schemas/widget.schema.json"
WIDGET_BODY: dict[str, object] = {
    "type": "object",
    "required": ["kind", "spec"],
    "additionalProperties": False,
    "properties": {
        "kind": {"const": "Widget"},
        "spec": {
            "type": "object",
            "required": ["size"],
            "additionalProperties": False,
            "properties": {
                "size": {"type": "integer", "minimum": 1},
                "color": {"enum": ["red", "green"]},
            },
        },
    },
}


@pytest.fixture
def widget_repo(repo: Repo) -> Repo:
    """Return a repository with one schema, the example index and the diagnostics table."""
    repo.schema(WIDGET, WIDGET_BODY)
    repo.write_json("schemas/index.json", {"widget": WIDGET})
    repo.diagnostics_table()
    return repo
