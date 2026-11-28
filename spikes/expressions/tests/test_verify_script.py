"""The log handling of verify.sh, run with stand-ins for the tools so that no step does work."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

VERIFY = Path(__file__).resolve().parent.parent / "verify.sh"


@pytest.fixture
def stubs(tmp_path: Path) -> Path:
    """A directory with stand-ins for uv, node and npm that succeed and print one line."""
    directory = tmp_path / "stubs"
    directory.mkdir()
    for tool in ("uv", "node", "npm"):
        stub = directory / tool
        stub.write_text(f"#!/bin/sh\necho 'stand-in for {tool}'\n", encoding="utf-8")
        stub.chmod(0o755)
    return directory


def verify(stubs: Path, **environment: str) -> subprocess.CompletedProcess[str]:
    """Run verify.sh with the stand-ins first on the search path and no inherited log directory."""
    env = {name: value for name, value in os.environ.items() if name != "VERIFY_LOG_DIR"}
    env.update(environment, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")
    bash = shutil.which("bash")
    assert bash is not None
    # The command is this spike's own script, run with a fixed argument list.
    return subprocess.run(  # noqa: S603
        [bash, str(VERIFY)], env=env, capture_output=True, text=True, check=False, timeout=60
    )


def logs_of(completed: subprocess.CompletedProcess[str]) -> Path:
    found = re.search(r"^ +logs: (.+)$", completed.stdout, flags=re.MULTILINE)
    assert found, completed.stdout
    return Path(found.group(1))


def test_a_chosen_log_directory_keeps_the_files_of_others(stubs: Path, tmp_path: Path) -> None:
    chosen = tmp_path / "logs"
    chosen.mkdir()
    sentinel = chosen / "other.log"
    sentinel.write_text("not the spike's\n", encoding="utf-8")
    completed = verify(stubs, VERIFY_LOG_DIR=str(chosen))
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert sentinel.read_text(encoding="utf-8") == "not the spike's\n"
    logs = logs_of(completed)
    assert logs.parent == chosen
    assert (logs / "pytest.log").read_text(encoding="utf-8") == "stand-in for uv\n"


def test_two_runs_do_not_share_their_logs(stubs: Path, tmp_path: Path) -> None:
    first = verify(stubs, TMPDIR=str(tmp_path))
    second = verify(stubs, TMPDIR=str(tmp_path))
    assert first.returncode == second.returncode == 0
    assert logs_of(first) != logs_of(second)
    assert logs_of(first).parent == logs_of(second).parent == tmp_path
    assert (logs_of(first) / "sync.log").is_file()
