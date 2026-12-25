"""A run checked by the engine of a local wheel replays from its committed tree: the replay
stages the wheel the tree pins, found by its SHA-256, into the extracted tree."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from authoring_runner import checking
from authoring_runner.cli import main
from authoring_runner.jsonvalue import JsonObject
from authoring_runner.provenance import (
    WHEELS_VARIABLE,
    Provenance,
    ProvenanceError,
    locked_wheel,
    run_git,
    stage_engine_wheel,
)

from .conftest import FIXTURE_BENCH, StubChecker, StubResult, fake_model, write_config
from .test_committed import commit, git
from .test_run import run_cli

VERSION = "0.1.0a1"
WHEEL = f"processgrid-{VERSION}-py3-none-any.whl"
WHEEL_BYTES = b"a stand-in for the engine's wheel, built before its publication"
DIGEST = hashlib.sha256(WHEEL_BYTES).hexdigest()
PROJECT = Path("benchmarks/authoring/backend-processgrid")


def write_backend(root: Path, digest: str = DIGEST, *, local: bool = True) -> Path:
    """The backend project of a checkout: its requirement, its lock, its ignored wheels."""
    project = root / PROJECT
    project.mkdir(parents=True, exist_ok=True)
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "backend"\ndependencies = ["processgrid=={VERSION}"]\n',
        encoding="utf-8",
    )
    source = f'{{ path = "wheels/{WHEEL}" }}' if local else '{ registry = "https://pypi.org" }'
    (project / "uv.lock").write_text(
        "[[package]]\n"
        'name = "processgrid"\n'
        f'version = "{VERSION}"\n'
        f"source = {source}\n"
        f'wheels = [{{ filename = "{WHEEL}", hash = "sha256:{digest}" }}]\n',
        encoding="utf-8",
    )
    (project / ".gitignore").write_text("/wheels/\n", encoding="utf-8")
    return project


@dataclass
class WheelChecker(StubChecker):
    """The stub checker, which, like the engine, cannot check without the pinned wheel in the
    backend project of the benchmark it checks."""

    seen: list[Path] = field(default_factory=list[Path])

    def __call__(self, task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        bench = task_dir.parents[2]
        wheel = bench / "backend-processgrid" / "wheels" / WHEEL
        if not wheel.is_file() or hashlib.sha256(wheel.read_bytes()).hexdigest() != DIGEST:
            raise checking.CheckerUnavailableError(f"the wheel is not in {wheel.parent}")
        self.seen.append(bench)
        return super().__call__(task_dir, language, files)


def preflight(backend: str, _bench: Path) -> JsonObject:
    return {"backend": backend}


@dataclass
class InProcess:
    """Stands in for the runner of an extracted tree: this runner, on that tree's benchmark,
    with the checker that needs the wheel."""

    checker: WheelChecker = field(default_factory=WheelChecker)
    calls: list[Path] = field(default_factory=list[Path])

    def __call__(self, command: Sequence[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
        del env
        self.calls.append(cwd)
        arguments = [str((cwd / a).resolve()) if a == ".." else a for a in command[5:]]
        out = io.StringIO()
        code = main(arguments, check=self.checker, out=out, err=out, git=run_git)
        return code, out.getvalue()


@pytest.fixture
def committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A checkout whose benchmark measured a run with the engine of a local wheel, committed on
    top of the revision it measured; the wheel is in the checkout's ignored ``wheels/``."""
    monkeypatch.delenv("AUTHORING_CHECKER_SPEC_ROOT", raising=False)
    monkeypatch.delenv(WHEELS_VARIABLE, raising=False)
    monkeypatch.delenv("AUTHORING_CHECKER_ENGINE_TIMEOUT", raising=False)
    root = tmp_path / "repo"
    (root / "schemas").mkdir(parents=True)
    (root / "schemas" / "index.json").write_text("{}\n", encoding="utf-8")
    (root / "tools").mkdir()
    (root / "tools" / "pyproject.toml").write_text("", encoding="utf-8")
    bench = root / "benchmarks" / "authoring"
    shutil.copytree(FIXTURE_BENCH, bench)
    (bench / "runner").mkdir()
    (bench / "runner" / "README.md").write_text("runner\n", encoding="utf-8")
    project = write_backend(root)
    (project / "wheels").mkdir()
    (project / "wheels" / WHEEL).write_bytes(WHEEL_BYTES)
    git(root, "init", "--quiet")
    commit(root, "the benchmark")

    config = write_config(tmp_path / "conf", [fake_model("big", "frontier")], languages=["cel"])
    results = bench / "results"
    code, _, err = run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results",
        str(results / "measured"), "--backend", "processgrid", check=WheelChecker(),
        git=run_git, describe=checking.describe_checker, preflight=preflight,
    )  # fmt: skip
    assert code == 0, err
    shutil.copy(config, results / "measured" / "config.yaml")
    (results / "runs.json").write_text(
        json.dumps({"format": 1, "runs": ["measured"], "baseline": None, "not_runs": {}}),
        encoding="utf-8",
    )
    commit(root, "the run")
    checker = Provenance.read(results / "measured").checker
    assert checker is not None
    assert checker["engine"] == {
        "name": "processgrid",
        "version": VERSION,
        "sha256": DIGEST,
        "source": "wheel",
        "timeout": 5.0,  # the checker's default deadline, recorded with the engine
    }
    assert git(root, "status", "--porcelain", "--ignored").splitlines() == [
        f"!! {PROJECT.as_posix()}/wheels/"
    ]
    return results


def replay(results: Path, replayer: InProcess) -> tuple[int, str]:
    out = io.StringIO()
    code = main(
        ["committed", "--results", str(results), "--bench", str(results.parent)],
        check=StubChecker(), out=out, err=out, git=run_git, command=replayer,
    )  # fmt: skip
    return code, out.getvalue()


def test_a_run_on_a_local_wheel_replays_from_a_clean_extraction(committed: Path) -> None:
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert code == 0, out
    assert f"measured: staged the wheel of processgrid {DIGEST}" in out
    assert "the same numbers" in out
    assert out.splitlines()[-1].startswith("committed runs: 1 runs replayed at their own trees")
    # The replay ran in the extracted tree, and its checker found the staged wheel there.
    (extracted,) = {cwd.parents[2] for cwd in replayer.calls}
    assert not extracted.is_relative_to(committed.parents[2])
    assert replayer.checker.seen
    assert {bench.parents[1] for bench in replayer.checker.seen} == {extracted}


def test_a_replay_without_the_wheel_fails_and_names_its_digest(committed: Path) -> None:
    root = committed.parents[2]
    (root / PROJECT / "wheels" / WHEEL).unlink()
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert code == 1
    assert f"SHA-256 {DIGEST}" in out
    assert WHEELS_VARIABLE in out
    assert replayer.calls == []


def test_a_file_with_another_digest_is_not_staged(
    committed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = committed.parents[2]
    (root / PROJECT / "wheels" / WHEEL).write_bytes(b"another build")
    elsewhere = tmp_path / "kept-wheels"
    elsewhere.mkdir()
    (elsewhere / WHEEL).write_bytes(b"yet another build")
    monkeypatch.setenv(WHEELS_VARIABLE, str(elsewhere))
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert (code, f"no file in {root / PROJECT / 'wheels'} or {elsewhere}" in out) == (1, True)
    assert replayer.calls == []

    # The directory the variable names holds the wheel, under any name: it is found by digest.
    (elsewhere / "kept.whl").write_bytes(WHEEL_BYTES)
    code, out = replay(committed, InProcess())
    assert code == 0, out


def test_staging_reads_the_lock_of_the_tree(tmp_path: Path) -> None:
    tree, checkout = tmp_path / "tree", tmp_path / "checkout"
    write_backend(tree, local=False)
    assert locked_wheel(tree / PROJECT) is None
    assert stage_engine_wheel(tree, checkout, {}) is None

    write_backend(tree)
    (checkout / PROJECT / "wheels").mkdir(parents=True)
    (checkout / PROJECT / "wheels" / WHEEL).write_bytes(WHEEL_BYTES)
    assert stage_engine_wheel(tree, checkout, {}) == DIGEST
    assert (tree / PROJECT / "wheels" / WHEEL).read_bytes() == WHEEL_BYTES

    for lock, message in (
        ("not toml [", "cannot be read"),
        ('[[package]]\nname = "processgrid"\n', "does not pin one wheel"),
        (
            '[[package]]\nname = "processgrid"\nwheels = [{ hash = "md5:x" }]\n',
            "gives no SHA-256",
        ),
    ):
        (tree / PROJECT / "uv.lock").write_text(lock, encoding="utf-8")
        with pytest.raises(ProvenanceError, match=message):
            stage_engine_wheel(tree, checkout, {})


# Replay of a run whose tree pins a local wheel, after the checkout's own pin has moved on: the
# run's recorded lock is the one read, never rewritten, and the exact file is staged by its digest.

INDEX_LOCK_DIGEST = hashlib.sha256(b"the wheel as a package index serves it").hexdigest()


def test_a_historical_path_lock_replays_from_a_staged_file_after_the_pin_moves_to_an_index(
    committed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = committed.parents[2]
    # The engine is published: the checkout's lock now takes it from an index, wheels/ is gone.
    write_backend(root, INDEX_LOCK_DIGEST, local=False)
    shutil.rmtree(root / PROJECT / "wheels")
    commit(root, "take the engine from a package index")
    assert locked_wheel(root / PROJECT) is None
    tree = Provenance.read(committed / "measured").tree
    recorded_lock = git(root, "show", f"{tree}:{PROJECT.as_posix()}/uv.lock")
    assert f'path = "wheels/{WHEEL}"' in recorded_lock

    kept = tmp_path / "kept-wheels"
    kept.mkdir()
    (kept / "downloaded.whl").write_bytes(WHEEL_BYTES)  # the exact file, under any name
    monkeypatch.setenv(WHEELS_VARIABLE, str(kept))
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert code == 0, out
    assert f"measured: staged the wheel of processgrid {DIGEST}" in out
    assert replayer.checker.seen
    # The recorded lock is read, never rewritten.
    assert git(root, "show", f"{tree}:{PROJECT.as_posix()}/uv.lock") == recorded_lock


def test_a_file_of_the_pinned_name_with_another_digest_is_refused_naming_both(
    committed: Path,
) -> None:
    root = committed.parents[2]
    wrong = root / PROJECT / "wheels" / WHEEL
    wrong.write_bytes(b"a rebuild of the same version")
    found = hashlib.sha256(b"a rebuild of the same version").hexdigest()
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert code == 1
    assert replayer.calls == []
    assert f"{wrong} has SHA-256 {found}" in out
    assert f"the run was checked with SHA-256 {DIGEST}" in out
    assert out.splitlines()[-1].startswith("committed runs: 1 failed: measured (not replayed: ")


def test_a_missing_wheel_fails_with_how_to_stage_it(committed: Path, tmp_path: Path) -> None:
    root = committed.parents[2]
    (root / PROJECT / "wheels" / WHEEL).unlink()
    replayer = InProcess()
    code, out = replay(committed, replayer)
    assert code == 1
    assert replayer.calls == []
    assert f"no file with SHA-256 {DIGEST}" in out
    assert f"sha256sum {WHEEL}" in out
    assert (
        f"put it in {root / PROJECT / 'wheels'} or in the directory {WHEELS_VARIABLE} names" in out
    )
    assert "benchmarks/authoring/README.md" in out
    verdict = out.splitlines()[-1]
    assert verdict.startswith("committed runs: 1 failed: measured (not replayed: ")
    assert "replayed at their own trees" not in verdict


def test_the_lock_of_the_tree_must_pin_the_digest_the_run_recorded(tmp_path: Path) -> None:
    tree, checkout = tmp_path / "tree", tmp_path / "checkout"
    write_backend(tree)
    (checkout / PROJECT / "wheels").mkdir(parents=True)
    (checkout / PROJECT / "wheels" / WHEEL).write_bytes(WHEEL_BYTES)
    assert stage_engine_wheel(tree, checkout, {}, recorded=DIGEST) == DIGEST
    with pytest.raises(
        ProvenanceError, match=f"records SHA-256 {INDEX_LOCK_DIGEST}.*pins SHA-256 {DIGEST}"
    ):
        stage_engine_wheel(tree, checkout, {}, recorded=INDEX_LOCK_DIGEST)


def test_a_baseline_without_its_engine_is_reported_not_re_scored_never_as_differing(
    committed: Path,
) -> None:
    root = committed.parents[2]
    (committed / "runs.json").write_text(
        json.dumps({"format": 1, "runs": ["measured"], "baseline": "measured", "not_runs": {}}),
        encoding="utf-8",
    )
    commit(root, "name the baseline")
    (root / PROJECT / "wheels" / WHEEL).unlink()

    def unavailable(task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        del task_dir, language, files
        raise checking.CheckerUnavailableError("the engine's wheel is not on this machine")

    out = io.StringIO()
    code = main(
        ["committed", "--results", str(committed), "--bench", str(committed.parent)],
        check=unavailable, out=out, err=out, git=run_git, command=InProcess(),
    )  # fmt: skip
    verdict = out.getvalue().splitlines()[-1]
    assert code == 1
    assert verdict == (
        "committed runs: 2 failed: measured (not replayed: the engine's wheel it was checked "
        "with is not on this machine), measured (as the baseline, not re-scored); baseline "
        "measured not re-scored at this revision: its checker cannot be used here: the engine's "
        "wheel is not on this machine"
    )
    assert "differs" not in verdict
