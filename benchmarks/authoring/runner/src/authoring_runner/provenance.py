"""Which revision of the repository measured a run, and the replay of a run at that revision.

A run's numbers stand for the code that produced them: the tasks, the guides and the preamble,
the checker, the runner, and the schemas and tooling of the specification that the checker
reads. The run names that code by the git tree id of the repository's root, in
``provenance.json`` beside its recordings. A tree id names content, so it survives a rewrite of
history that keeps the content, unlike a commit id.

The runner records the tree when a run starts, and refuses to start while any input differs
from ``HEAD``, so that the tree is the code that ran; it refuses to continue a run at another
tree. Verification replays each committed run at its tree: it extracts the tree into a
temporary directory and re-scores the run with the runner and the checker found there.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .jsonvalue import DataError, JsonObject, as_int, as_object, as_str, dumps, read_json

PROVENANCE = "provenance.json"
FORMAT = 1
AT_START = "at-start"
ASSIGNED = "assigned"

INPUTS = ("benchmarks/authoring", "schemas", "profiles", "conformance", "tools")
"""What a run depends on, relative to the repository root.

The benchmark's tasks, guides, preamble, configurations, checkers and runner; and what the
checker reads from the rest of the repository: the schemas (under ``schemas``, ``profiles``,
``conformance`` and ``benchmarks``) and ``pgspec validate`` of ``tools``, which it runs.
"""

NOT_INPUTS = ("benchmarks/authoring/results",)
"""Inside the inputs but not read by a run: the committed results."""

TREE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

type Git = Callable[[Sequence[str], Path], bytes]
"""Runs git with arguments in a directory and returns its output; raises ``ProvenanceError``."""

type CommandRunner = Callable[[Sequence[str], Path, dict[str, str]], tuple[int, str]]
"""Runs a command in a directory with an environment; returns its status and its output."""


class ProvenanceError(RuntimeError):
    """A revision that cannot be recorded, found or replayed."""


def run_git(arguments: Sequence[str], cwd: Path) -> bytes:
    """Run git and return its standard output."""
    try:
        completed = subprocess.run(  # noqa: S603 - fixed program, arguments built here
            ["git", *arguments],  # noqa: S607 - git is looked up on PATH by design
            cwd=cwd,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise ProvenanceError(f"git cannot be run: {error.strerror}") from error
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise ProvenanceError(f"git {arguments[0]} failed: {detail or 'no output'}")
    return completed.stdout


def run_command(command: Sequence[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    """Run a command and return its status and its output, both streams together."""
    completed = subprocess.run(  # noqa: S603 - the runner's own command
        list(command), cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    return completed.returncode, completed.stdout + completed.stderr


@dataclass(frozen=True)
class Provenance:
    """The tree of the repository that measured and scored a run, and how it was recorded."""

    tree: str
    recorded: str
    note: str = ""

    def to_json(self) -> JsonObject:
        """The provenance as JSON data."""
        data: JsonObject = {"format": FORMAT, "tree": self.tree, "recorded": self.recorded}
        if self.note:
            data["note"] = self.note
        return data

    @staticmethod
    def read(run: Path) -> Provenance:
        """Read the provenance of a run; raises ``DataError``."""
        path = run / PROVENANCE
        if not path.is_file():
            raise DataError(f"{PROVENANCE} is missing")
        try:
            data = as_object(read_json(path), PROVENANCE)
        except (OSError, ValueError) as error:
            raise DataError(f"{PROVENANCE}: {error}") from error
        if as_int(data.get("format"), "format") != FORMAT:
            raise DataError(f"{PROVENANCE}: format {data.get('format')} is not {FORMAT}")
        tree = as_str(data.get("tree"), "tree")
        if not TREE.fullmatch(tree):
            raise DataError(f"{PROVENANCE}: tree {tree!r} is not a git object id")
        recorded = as_str(data.get("recorded"), "recorded")
        if recorded not in (AT_START, ASSIGNED):
            raise DataError(f"{PROVENANCE}: recorded is {recorded!r}, not {AT_START} or {ASSIGNED}")
        note = as_str(data.get("note", ""), "note")
        if recorded == ASSIGNED and not note:
            raise DataError(f"{PROVENANCE}: a tree assigned after the run needs a note saying why")
        return Provenance(tree, recorded, note)

    def write(self, run: Path) -> None:
        """Write the provenance beside the run's recordings."""
        run.mkdir(parents=True, exist_ok=True)
        (run / PROVENANCE).write_text(dumps(self.to_json()), encoding="utf-8")


def repository_root(start: Path, git: Git = run_git) -> Path:
    """The root of the git work tree that holds ``start``."""
    return Path(git(["rev-parse", "--show-toplevel"], start).decode().strip())


def changed_inputs(
    root: Path, git: Git = run_git, *, also_excluded: Sequence[Path] = ()
) -> list[str]:
    """The inputs of a run that differ from ``HEAD``: changed, staged, deleted or untracked."""
    excluded = [*NOT_INPUTS]
    for path in also_excluded:
        resolved = path.resolve()
        if resolved.is_relative_to(root.resolve()):
            excluded.append(resolved.relative_to(root.resolve()).as_posix())
    pathspec = [*INPUTS, *(f":(exclude){path}" for path in excluded)]
    output = git(
        ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *pathspec], root
    ).decode("utf-8", "surrogateescape")
    return sorted(entry[3:] for entry in output.split("\0") if len(entry) > 3)


def head_tree(root: Path, git: Git = run_git) -> str:
    """The tree id of the repository root at ``HEAD``."""
    return git(["rev-parse", "HEAD^{tree}"], root).decode().strip()


def record_start(
    bench: Path, results: Path, config: Path, *, resuming: bool, git: Git = run_git
) -> Provenance:
    """Record the tree a run starts at, or check that a continued run is at its own tree.

    Raises ``ProvenanceError`` when an input differs from ``HEAD``, or when the run being
    continued was started at another tree or recorded none.
    """
    root = repository_root(bench, git)
    changed = changed_inputs(root, git, also_excluded=(results, config))
    if changed:
        shown = ", ".join(changed[:10]) + (", ..." if len(changed) > 10 else "")
        raise ProvenanceError(
            f"{len(changed)} inputs of the run differ from HEAD ({shown}): commit or restore "
            "them, so that the run is recorded at the revision that measures it"
        )
    tree = head_tree(root, git)
    if resuming:
        try:
            previous = Provenance.read(results)
        except DataError as error:
            raise ProvenanceError(f"the run cannot be continued: {error}") from error
        if previous.tree != tree:
            raise ProvenanceError(
                f"the run was started at tree {previous.tree} and HEAD is tree {tree}: "
                "continue it at the revision it started at, or start a new run"
            )
        return previous
    provenance = Provenance(tree, AT_START)
    provenance.write(results)
    return provenance


def replay_environment() -> dict[str, str]:
    """The environment of a replayed runner: nothing that points into this checkout."""
    dropped = {"VIRTUAL_ENV", "AUTHORING_CHECKER_SPEC_ROOT", "UV_PROJECT_ENVIRONMENT"}
    return {k: v for k, v in os.environ.items() if k not in dropped and not k.startswith("GIT_")}


class Replayer:
    """Re-scores committed runs with the runner of the tree each was measured at."""

    def __init__(
        self,
        root: Path,
        out: TextIO,
        *,
        git: Git = run_git,
        command: CommandRunner = run_command,
    ) -> None:
        self.root = root
        self.out = out
        self.git = git
        self.command = command
        self._scratch = tempfile.TemporaryDirectory(prefix="authoring-replay-")
        self._trees: dict[str, Path] = {}

    def close(self) -> None:
        """Remove every extracted tree."""
        self._scratch.cleanup()

    def __enter__(self) -> Replayer:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def extract(self, tree: str) -> Path:
        """The files of a tree, extracted once into a temporary directory."""
        if tree in self._trees:
            return self._trees[tree]
        try:
            self.git(["cat-file", "-e", f"{tree}^{{tree}}"], self.root)
        except ProvenanceError as error:
            raise ProvenanceError(
                f"tree {tree} is not in this clone: fetch the whole history "
                "(a shallow clone holds only the latest revision)"
            ) from error
        archive = self.git(["archive", "--format=tar", tree], self.root)
        target = Path(self._scratch.name) / tree
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(target, filter="data")
        # The specification's tooling lists the files of its root with git: the extracted tree
        # is made a work tree of its own, so that git finds it and nothing around it.
        self.git(["init", "--quiet"], target)
        self._trees[tree] = target
        return target

    def __call__(self, run: Path, tree: str) -> bool:
        """Re-score ``run`` with the runner of ``tree``; True when its numbers are exactly those
        of its scores.json."""
        try:
            directory = self.extract(tree)
        except ProvenanceError as error:
            self.out.write(f"{run.name}: {error}\n")
            return False
        runner = directory / "benchmarks" / "authoring" / "runner"
        command = [
            "uv", "run", "--quiet", "--locked", "authoring-run", "rescore", "--check",
            "--results", str(run.resolve()), "--bench", "..",
        ]  # fmt: skip
        status, output = self.command(command, runner, replay_environment())
        self.out.write(output if output.endswith("\n") or not output else output + "\n")
        return status == 0
