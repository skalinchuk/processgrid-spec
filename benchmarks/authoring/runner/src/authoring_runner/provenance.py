"""Which revision of the repository measured a run, and the replay of a run at that revision.

A run's numbers stand for the code that produced them: the tasks, the guides and the preamble,
the checker, the runner, and the schemas and tooling of the specification that the checker
reads. The run names that code by the git tree id of the repository's root, in
``provenance.json`` beside its recordings. A tree id names content, so it survives a rewrite of
history that keeps the content, unlike a commit id.

The runner records the tree when a run starts, and refuses to start while any input differs
from ``HEAD``, so that the tree is the code that ran; it refuses to continue a run at another
tree. It records beside the tree what checked the run (``checker``): the backend of the checker
and, for the ``processgrid`` backend, the engine's version and the SHA-256 of its wheel, which
are not in the tree. A provenance without ``checker`` is of a run checked by the reference
checker. Verification replays each committed run at its tree: it extracts the tree into a
temporary directory and re-scores the run with the runner and the checker found there. The
engine's wheel is not in the tree while the engine is taken from a local wheel: for a run checked
by the ``processgrid`` backend the replay stages the wheel the tree's lock pins into the extracted
tree, found by its SHA-256 (``stage_engine_wheel``).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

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
REFERENCE_CHECKER: JsonObject = {"backend": "reference"}
BACKENDS = ("reference", "processgrid")
ENGINE = "processgrid"
BACKEND_PROJECT = Path("benchmarks") / "authoring" / "backend-processgrid"
"""The uv project of the ``processgrid`` backend, relative to the repository root."""
WHEELS_VARIABLE = "AUTHORING_ENGINE_WHEELS"
"""A directory that holds engine wheels for replays, beside the checkout's ``wheels/``."""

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
    checker: JsonObject | None = None
    """What checked the run; None for a provenance written before it was recorded."""

    @property
    def backend(self) -> str:
        """The backend of the checker that scored the run."""
        return as_str((self.checker or REFERENCE_CHECKER).get("backend"), "checker.backend")

    def to_json(self) -> JsonObject:
        """The provenance as JSON data."""
        data: JsonObject = {"format": FORMAT, "tree": self.tree, "recorded": self.recorded}
        if self.note:
            data["note"] = self.note
        if self.checker is not None:
            data["checker"] = self.checker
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
        checker = None
        if "checker" in data:
            checker = as_object(data["checker"], f"{PROVENANCE}: checker")
            backend = checker.get("backend")
            if backend not in BACKENDS:
                raise DataError(f"{PROVENANCE}: checker.backend {backend!r} is not a backend")
        return Provenance(tree, recorded, note, checker)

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
    bench: Path,
    results: Path,
    config: Path,
    *,
    resuming: bool,
    git: Git = run_git,
    checker: JsonObject | None = None,
) -> Provenance:
    """Record the tree a run starts at and what checks it, or check that a continued run is at
    its own tree and checked as it was.

    Raises ``ProvenanceError`` when an input differs from ``HEAD``, or when the run being
    continued was started at another tree, recorded none, or was checked by another checker.
    """
    checker = checker if checker is not None else REFERENCE_CHECKER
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
        if (previous.checker or REFERENCE_CHECKER) != checker:
            before = json.dumps(previous.checker or REFERENCE_CHECKER, sort_keys=True)
            now = json.dumps(checker, sort_keys=True)
            raise ProvenanceError(
                f"the run was checked by {before} and would now be checked by {now}: "
                "continue it with the same checker, or start a new run"
            )
        return previous
    provenance = Provenance(tree, AT_START, checker=checker)
    provenance.write(results)
    return provenance


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def _table(value: object) -> dict[str, object]:
    """A table of TOML data, or an empty one."""
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _items(value: object) -> list[object]:
    """An array of TOML data, or an empty one."""
    return cast(list[object], value) if isinstance(value, list) else []


def locked_wheel(project: Path) -> tuple[Path, str] | None:
    """The local wheel of the engine that the lock of a backend project names, and its SHA-256;
    None when the lock takes the engine from a package index. Raises ``ProvenanceError`` for a
    lock that does not pin one wheel of the engine with its hash."""
    path = project / "uv.lock"
    try:
        lock = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ProvenanceError(f"{path} cannot be read: {error}") from error
    packages = _items(lock.get("package"))
    entries = [p for p in map(_table, packages) if p.get("name") == ENGINE]
    wheels = _items(entries[0].get("wheels")) if len(entries) == 1 else []
    if len(wheels) != 1:
        raise ProvenanceError(f"{path} does not pin one wheel of {ENGINE}")
    digest = str(_table(wheels[0]).get("hash", ""))
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ProvenanceError(f"{path} gives no SHA-256 for the wheel of {ENGINE}")
    local = _table(entries[0].get("source")).get("path")
    if not isinstance(local, str):
        return None
    return project / local, digest.removeprefix("sha256:")


def wheel_directories(checkout: Path, environment: Mapping[str, str]) -> list[Path]:
    """Where a replay looks for the engine's wheel: the ``wheels/`` of the backend project of
    this checkout, and the directory ``AUTHORING_ENGINE_WHEELS`` names, if any."""
    found = [checkout / BACKEND_PROJECT / "wheels"]
    named = environment.get(WHEELS_VARIABLE, "").strip()
    if named:
        found.append(Path(named))
    return found


STAGING = 'benchmarks/authoring/README.md, section "Replaying a run checked with a local wheel"'
"""Where the procedure to stage an engine's wheel for a replay is written."""


class WheelMissingError(ProvenanceError):
    """No file with the SHA-256 of the engine's wheel a run was checked with is on this machine."""


class WheelRefusedError(ProvenanceError):
    """No file has the SHA-256 of the engine's wheel a run was checked with, and a file of its
    name has another: a different build, which is refused."""


def stage_engine_wheel(
    tree: Path, checkout: Path, environment: Mapping[str, str], *, recorded: str | None = None
) -> str | None:
    """Put the engine's wheel that the lock of an extracted ``tree`` pins where that lock names
    it, from a file with the pinned SHA-256 in one of ``wheel_directories``.

    The lock read is the tree's own, whatever the lock of this checkout says now, and it is never
    rewritten: the exact file the run was checked with is staged, found by its SHA-256 under any
    name. ``recorded`` is the SHA-256 the run's provenance records; the tree's lock must pin it.

    Returns the SHA-256 staged, or None when the lock takes the engine from a package index.
    Raises ``ProvenanceError`` when the tree's lock pins another SHA-256 than ``recorded``;
    ``WheelRefusedError`` when no file has the pinned SHA-256 but a file of the pinned name has
    another (a rebuild, not the file the run was checked with); ``WheelMissingError`` when no file
    of either kind is there.
    """
    pinned = locked_wheel(tree / BACKEND_PROJECT)
    if pinned is None:
        return None
    target, digest = pinned
    if recorded is not None and recorded != digest:
        raise ProvenanceError(
            f"the run's provenance records SHA-256 {recorded} for the wheel of {ENGINE} and the "
            f"lock of its tree pins SHA-256 {digest}: the run cannot be replayed with either"
        )
    directories = wheel_directories(checkout, environment)
    impostors: list[tuple[Path, str]] = []
    for directory in directories:
        candidates = sorted(directory.iterdir()) if directory.is_dir() else []
        for candidate in candidates:
            if not candidate.is_file():
                continue
            found = _sha256(candidate)
            if found == digest:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(candidate, target)
                if _sha256(target) != digest:  # pragma: no cover - a copy that changed on disk
                    raise ProvenanceError(f"{target}: the staged wheel changed while copied")
                return digest
            if candidate.name == target.name:
                impostors.append((candidate, found))
    searched = " or ".join(str(d) for d in directories)
    how = (
        f"to stage it, get that exact file (the file of the published package {ENGINE} or the "
        f"release asset of the engine), check it with `sha256sum {target.name}`, which must print "
        f"{digest}, and put it in {directories[0]} or in the directory {WHEELS_VARIABLE} names "
        f"({STAGING})"
    )
    if impostors:
        named = "; ".join(f"{path} has SHA-256 {found}" for path, found in impostors)
        raise WheelRefusedError(
            f"refused: {named}, but the run was checked with SHA-256 {digest} ({target.name}, "
            f"which the run's tree pins); no file in {searched} has that SHA-256: a file of the "
            f"same name built again is not the engine the run was checked with; {how}"
        )
    raise WheelMissingError(
        f"the wheel of {ENGINE} the run was checked with, {target.name}, SHA-256 {digest}, is "
        f"pinned by the run's tree but not held in it, and there is no file with SHA-256 "
        f"{digest} in {searched}: {how}"
    )


def recorded_wheel(provenance: Provenance) -> str | None:
    """The SHA-256 of the engine's wheel a run's provenance records, if it records one."""
    engine = (provenance.checker or {}).get("engine")
    digest = engine.get("sha256") if isinstance(engine, dict) else None
    return digest if isinstance(digest, str) else None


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
        self.not_replayed: dict[str, str] = {}
        """Why a run was not replayed, by the name of its directory: it was not re-scored at all,
        which is not the same as re-scored with other numbers."""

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
        of its scores.json.

        For a run checked by the ``processgrid`` backend, the engine's wheel the tree pins is
        staged into the extracted tree first.
        """
        try:
            directory = self.extract(tree)
            provenance = Provenance.read(run)
            if provenance.backend == ENGINE:
                staged = stage_engine_wheel(
                    directory, self.root, os.environ, recorded=recorded_wheel(provenance)
                )
                if staged is not None:
                    self.out.write(f"{run.name}: staged the wheel of {ENGINE} {staged}\n")
        except WheelMissingError as error:
            self.not_replayed[run.name] = (
                "the engine's wheel it was checked with is not on this machine"
            )
            self.out.write(f"{run.name}: not replayed: {error}\n")
            return False
        except WheelRefusedError as error:
            self.not_replayed[run.name] = "a file of its engine's wheel has another SHA-256"
            self.out.write(f"{run.name}: not replayed: {error}\n")
            return False
        except (ProvenanceError, DataError) as error:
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
