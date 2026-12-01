"""Fixtures: a small benchmark of three tasks, a stand-in checker and configurations."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from authoring_runner.jsonvalue import JsonValue
from authoring_runner.tasks import load_task, read_tree

FIXTURE_BENCH = Path(__file__).parent / "fixtures" / "bench"
EXAMPLE_CONFIG = Path(__file__).parents[2] / "config.example.yaml"


@dataclass(frozen=True)
class StubResult:
    """Shaped as the checker's ``CheckResult``."""

    solved: bool
    diagnostics: tuple[dict[str, JsonValue], ...]
    checks: Mapping[str, bool] = field(default_factory=dict[str, bool])


@dataclass
class StubChecker:
    """Solved when every output equals the reference solution; counts its calls."""

    calls: int = 0

    def __call__(self, task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        self.calls += 1
        task = load_task(task_dir)
        merged = {**read_tree(task_dir / "start"), **files}
        reference = read_tree(task_dir / "solutions" / language)
        diagnostics: list[dict[str, JsonValue]] = []
        if language in task.inexpressible:
            diagnostics.append(
                {"code": "PGZ001", "message": "inexpressible", "source": "", "pointer": ""}
            )
        for path in task.outputs:
            if path not in merged:
                diagnostics.append(
                    {"code": "PGZ002", "message": f"missing {path}", "source": path, "pointer": ""}
                )
            elif merged[path] != reference.get(path):
                diagnostics.append(
                    {"code": "PGZ003", "message": f"wrong {path}", "source": path, "pointer": ""}
                )
        ok = not diagnostics
        return StubResult(ok, tuple(diagnostics), {"validity": ok, "assertions": ok})


TREE = "0123456789abcdef0123456789abcdef01234567"


def clean_git(arguments: Sequence[str], cwd: Path) -> bytes:
    """A stand-in for git: a repository at ``cwd`` with no change, at the tree ``TREE``."""
    if list(arguments) == ["rev-parse", "--show-toplevel"]:
        return f"{cwd}\n".encode()
    if list(arguments) == ["rev-parse", "HEAD^{tree}"]:
        return f"{TREE}\n".encode()
    assert arguments[0] == "status", arguments
    return b""


@pytest.fixture
def bench(tmp_path: Path) -> Path:
    """A private copy of the fixture benchmark."""
    target = tmp_path / "bench"
    shutil.copytree(FIXTURE_BENCH, target)
    return target


@pytest.fixture
def checker() -> StubChecker:
    """A fresh stand-in checker."""
    return StubChecker()


def fake_model(name: str, tier: str, script: str = "script.yaml") -> dict[str, object]:
    """A configuration entry of a scripted model."""
    return {
        "name": name,
        "provider": "fake",
        "model": f"fake-{name}",
        "tier": tier,
        "price": {"input_per_million": 3.0, "output_per_million": 15.0},
        "max_output_tokens": 1000,
        "script": script,
    }


def write_config(
    directory: Path,
    models: list[dict[str, object]],
    script: object = None,
    cap: float = 150.0,
    **extra: object,
) -> Path:
    """Write a configuration, and the fake script beside it, into ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "script.yaml").write_text(json.dumps(script or {}), encoding="utf-8")
    path = directory / "config.yaml"
    data = {"spend_cap_usd": cap, "models": models, **extra}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
