"""Locating the repository and listing the files the checks look at."""

import os
import subprocess
from pathlib import Path


class RepositoryError(Exception):
    """The repository root or its file list cannot be determined."""


def _git(arguments: list[str], cwd: Path) -> str:
    # Variables a calling git hook exports would redirect git away from ``cwd``.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")
    }
    try:
        completed = subprocess.run(  # noqa: S603 - fixed program, arguments built here
            ["git", *arguments],  # noqa: S607 - git is looked up on PATH by design
            cwd=cwd,
            env=environment,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise RepositoryError(f"git cannot be run: {error.strerror}") from error
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RepositoryError(f"git {arguments[0]} failed: {detail[-1] if detail else 'no output'}")
    return completed.stdout.decode("utf-8", "surrogateescape")


def find_root(package_dir: Path, cwd: Path) -> Path:
    """Return the repository root.

    The root is the directory whose ``tools/src/pgspec`` is ``package_dir`` (a source
    checkout); for an installed copy it is the top level of the git work tree at ``cwd``.
    """
    resolved = package_dir.resolve()
    candidate = resolved.parent.parent.parent
    if candidate / "tools" / "src" / "pgspec" == resolved:
        return candidate
    return Path(_git(["rev-parse", "--show-toplevel"], cwd).strip())


def list_files(root: Path) -> list[str]:
    """Return the repository files as sorted root-relative POSIX paths.

    These are the tracked files plus the untracked files git does not ignore, so that a
    new file is checked before it is added. Files deleted from the work tree are left out.
    """
    if not root.is_dir():
        raise RepositoryError(f"{root} is not a directory")
    output = _git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], root)
    names = {name for name in output.split("\0") if name}
    return sorted(name for name in names if (root / name).is_file())
