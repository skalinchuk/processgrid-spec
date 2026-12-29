"""The repository scripts: verification, the forbidden-terms check and the release build."""

import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tarfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from pgspec.config import JSON_SCHEMA_DIALECT, SCHEMA_ROOTS, SCHEMA_SUFFIX, SPEC_BASE_URI

from .conftest import REPOSITORY_ROOT, Repo, git

VERIFY = "scripts/verify.sh"
RENAMED_VERIFY = "scripts/verify"
FORBIDDEN_TERMS = REPOSITORY_ROOT / "scripts" / "forbidden-terms.sh"
CHECKS = ["lint", "types", "tests", "spec", "shell", "workflows", "spikes", "benchmarks"]
CHECKER = "benchmarks/authoring/checker"
BACKEND = "benchmarks/authoring/backend-processgrid"

# The tests of the verification script run it on a copy of this repository, and one of
# its checks runs these tests: the marker in the environment stops the recursion there.
NESTED = "VERIFY_NESTED"
outermost = pytest.mark.skipif(
    os.environ.get(NESTED) == "1", reason="already inside a verification run started by a test"
)


def script_environment(**extra: str) -> dict[str, str]:
    """Return an environment for a script: no inherited git or virtualenv variables."""
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("GIT_") and name not in ("VIRTUAL_ENV", "FORBIDDEN_TERMS")
    }
    environment.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
    )
    environment.update(extra)
    return environment


def run(root: Path, *command: str, environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command), cwd=root, env=environment, capture_output=True, text=True, check=False
    )


# ------------------------------------------------------------------ verification script


# Stand-ins for the tools that the spikes need, at the end of the search path: they make the
# check find its tools where the machine has none, and the fake spikes of the tests never call
# them. A test of a missing tool sets a search path of its own, without them.
STUB_TOOLS = ("node", "npm")


def stub_tools(directory: Path) -> Path:
    directory.mkdir(parents=True)
    for tool in STUB_TOOLS:
        stub = directory / tool
        stub.write_text(f"#!/bin/sh\necho 'stand-in for {tool}' >&2\nexit 1\n", encoding="utf-8")
        stub.chmod(0o755)
    return directory


class Checkout:
    """A committed copy of this repository in which checks can be made to fail."""

    def __init__(self, root: Path, logs: Path, stubs: Path) -> None:
        self.root = root
        self.environment = script_environment(
            **{
                NESTED: "1",
                "VERIFY_LOG_DIR": str(logs),
                "PATH": os.pathsep.join([os.environ["PATH"], str(stubs)]),
            }
        )

    def verify(self, *checks: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
        environment = self.environment if path is None else {**self.environment, "PATH": path}
        return run(self.root, str(self.root / VERIFY), *checks, environment=environment)

    def write(self, path: str, content: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def remove(self, *patterns: str) -> None:
        """Delete the files that match the glob patterns, which are relative to the root."""
        for pattern in patterns:
            for target in sorted(self.root.glob(pattern)):
                if target.is_file():
                    target.unlink()

    def spikes(self, *, required: list[str] | None = None, **scripts: str | None) -> None:
        """Replace the spikes with fakes: a name and its verify.sh, or None for none.

        The list of required spikes names every fake unless ``required`` is given.
        """
        for directory in sorted((self.root / "spikes").glob("*/")):
            shutil.rmtree(directory)
        names = list(scripts) if required is None else required
        self.write("spikes/required.txt", "# fakes\n" + "".join(f"{name}\n" for name in names))
        for name, script in scripts.items():
            self.write(f"spikes/{name}/README.md", f"# Spike: {name}\n")
            if script is not None:
                self.write(f"spikes/{name}/verify.sh", f"#!/usr/bin/env bash\n{script}\n")
                (self.root / f"spikes/{name}/verify.sh").chmod(0o755)

    def restore(self) -> None:
        run(self.root, "git", "checkout", "--quiet", "--", ".", environment=self.environment)
        run(self.root, "git", "clean", "--quiet", "-fd", environment=self.environment)


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> Checkout:
    """Copy the files of this repository into a fresh one and commit them."""
    base = tmp_path_factory.mktemp("verify")
    root = base / "repo"
    environment = script_environment()
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPOSITORY_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    for name in filter(None, listed.stdout.split("\0")):
        source = REPOSITORY_ROOT / name
        if source.is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, root / name)
    for arguments in (
        ["init", "--quiet", "--initial-branch=main"],
        ["add", "--all"],
        ["commit", "--quiet", "--message", "chore: snapshot"],
    ):
        subprocess.run(["git", *arguments], cwd=root, env=environment, check=True)
    return Checkout(root, base / "logs", stub_tools(base / "stubs"))


@pytest.fixture
def seeded(checkout: Checkout) -> Iterator[Checkout]:
    """Hand out the copy and put it back as committed afterwards."""
    yield checkout
    checkout.restore()


def path_without(tool: str, directory: Path) -> str:
    """Return a PATH on which ``tool`` is missing and every other program still is found."""
    entries: list[str] = []
    for index, entry in enumerate(filter(None, os.environ["PATH"].split(os.pathsep))):
        if not (Path(entry) / tool).exists():
            entries.append(entry)
            continue
        farm = directory / f"path-{index}"
        farm.mkdir(parents=True)
        for program in Path(entry).iterdir():
            if program.name != tool:
                (farm / program.name).symlink_to(program)
        entries.append(str(farm))
    return os.pathsep.join(entries)


def lines(completed: subprocess.CompletedProcess[str]) -> list[str]:
    return completed.stdout.splitlines()


# A fake spike that passes, and checks that it was started in its own directory.
PASSING_SPIKE = 'test "$(basename "$PWD")" = passing && echo "==> PASS  passing spike"'
FAILING_SPIKE = 'echo "==> FAIL  failing spike"\nexit 1'


# The checks `tests` and `benchmarks` are left out: each runs for many minutes and CI runs each
# once on this tree in a job of its own. Their logic is tested below on a repository of stand-ins
# (`stubbed`). A copy of this repository has the same content as the tree CI checks, so running
# them here again proved nothing more, and `tests` running inside `tests` doubled the stage.
SLOW_CHECKS = ("tests", "benchmarks")


@outermost
def test_committed_tree_is_green(seeded: Checkout) -> None:
    seeded.spikes(passing=PASSING_SPIKE)
    others = [name for name in CHECKS if name not in SLOW_CHECKS]
    completed = seeded.verify(*others)
    output = lines(completed)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert [line.split()[:2] for line in output[:-1]] == [["PASS", name] for name in others]
    assert output[-2].endswith("  passing PASS")
    assert re.fullmatch(r"==> PASS  [0-9a-f]{7,40}-dirty  6 passed, 0 failed", output[-1])
    for name in others:
        assert (Path(seeded.environment["VERIFY_LOG_DIR"]) / f"{name}.log").is_file()


def seed_lint(checkout: Checkout) -> None:
    checkout.write("tools/src/pgspec/seeded.py", '"""Seeded."""\n\nimport os\n')


def seed_format(checkout: Checkout) -> None:
    checkout.write("tools/src/pgspec/seeded.py", '"""Seeded."""\n\nVALUE = {  "a":1 }\n')


def seed_pyright_and_mypy(checkout: Checkout) -> None:
    checkout.write("tools/src/pgspec/seeded.py", '"""Seeded."""\n\nVALUE: int = "text"\n')


def seed_spec(checkout: Checkout) -> None:
    checkout.write("schemas/seeded.schema.json", "{}\n")


def seed_out_of_profile(checkout: Checkout) -> None:
    # A schema that breaks no rule but one of the type profile: it uses `allOf`.
    checkout.write(
        "schemas/seeded.schema.json",
        json.dumps(
            {
                "$schema": JSON_SCHEMA_DIALECT,
                "$id": SPEC_BASE_URI + "schemas/seeded.schema.json",
                "title": "Seeded",
                "description": "A schema outside the type profile.",
                "allOf": [{"type": "string"}, {"type": "string", "minLength": 1}],
            },
            indent=2,
        )
        + "\n",
    )


SCHEMA_LEVEL_CASE = "conformance/cases/validation/validation-schema-envelope-extra-member.yaml"
SCHEMA_LEVEL_RESULTS = "conformance/results/schema-level.json"


def seed_wrong_expected_code(checkout: Checkout) -> None:
    # The right pointer with the wrong code: the case is executed by the checker and fails.
    case = (checkout.root / SCHEMA_LEVEL_CASE).read_text(encoding="utf-8")
    assert '    - code: PGS005\n      pointer: "/status"\n' in case
    checkout.write(SCHEMA_LEVEL_CASE, case.replace("code: PGS005", "code: PGS001"))


def seed_stale_result_file(checkout: Checkout) -> None:
    results = (checkout.root / SCHEMA_LEVEL_RESULTS).read_text(encoding="utf-8")
    checkout.write(SCHEMA_LEVEL_RESULTS, results.replace('"version": "', '"version": "0', 1))


CONTRACT = "api/control-api.openapi.yaml"


def seed_operation_without_id(checkout: Checkout) -> None:
    contract = (checkout.root / CONTRACT).read_text(encoding="utf-8")
    assert "      operationId: getRun\n" in contract
    checkout.write(CONTRACT, contract.replace("      operationId: getRun\n", "", 1))


EVAL_CASE = "conformance/cases/eval/eval-threshold-reached-exactly.yaml"
# The summary counts every eval case of the suite, so the count is read from the repository.
EVAL_CASES = len(list((REPOSITORY_ROOT / "conformance/cases/eval").glob("*.yaml")))


def seed_wrong_eval_expectation(checkout: Checkout) -> None:
    case = (checkout.root / EVAL_CASE).read_text(encoding="utf-8")
    assert "expect:\n  passed: true\n" in case
    checkout.write(
        EVAL_CASE, case.replace("expect:\n  passed: true\n", "expect:\n  passed: false\n")
    )


def seed_shell(checkout: Checkout) -> None:
    checkout.write("scripts/seeded.sh", "#!/usr/bin/env bash\necho $1\n")


def seed_workflows(checkout: Checkout) -> None:
    checkout.write(".github/workflows/seeded.yml", "on: push\njobs:\n  broken:\n    steps: []\n")


def seed_spikes(checkout: Checkout) -> None:
    checkout.spikes(failing=FAILING_SPIKE, passing=PASSING_SPIKE)


SEEDS: list[tuple[str, Callable[[Checkout], None], str]] = [
    ("lint", seed_lint, "failed: ruff check"),
    ("lint", seed_format, "failed: ruff format --check"),
    ("types", seed_pyright_and_mypy, "failed: pyright, mypy"),
    ("spec", seed_spec, "pgspec check: 4 findings"),
    ("spec", seed_out_of_profile, "pgspec check: 1 findings"),
    ("spec", seed_wrong_expected_code, "pgspec check: 2 findings"),
    (
        "spec",
        seed_stale_result_file,
        "generated files are out of date: pgspec generate --check: 1 differences",
    ),
    (
        "spec",
        seed_operation_without_id,
        "control-API contract: pgspec api: 1 findings; 23 operations",
    ),
    (
        "spec",
        seed_wrong_eval_expectation,
        f"eval cases: pgspec evals: 1 findings; {EVAL_CASES} eval cases",
    ),
    ("shell", seed_shell, "shellcheck reported problems"),
    ("workflows", seed_workflows, "actionlint reported problems"),
    ("spikes", seed_spikes, "  failing FAIL, passing PASS"),
]


# The checks `tests` and `benchmarks` run whole test suites and re-score every committed run of
# the benchmark: each takes many minutes, and CI runs each of them once, on the real tree, in a
# job of its own. Their logic in verify.sh (reading the result line and the coverage, naming the
# failed steps, refusing a run where nothing passed) is tested here on a small repository of
# stand-ins instead: a `uv` and a `node` that answer each command the checks run.
STUB_UV = r"""#!/usr/bin/env bash
# A stand-in for uv and node: answers by the directory it runs in and the command.
call="${PWD#"$STUB_ROOT"/} :: $*"
printf '%s\n' "$call" >>"$STUB_ROOT/calls.log"
if [[ -n "${STUB_FAIL:-}" && "$call" == $STUB_FAIL ]]; then
  printf '%s\n' "${STUB_FAIL_OUTPUT:-failed}"
  exit "${STUB_FAIL_STATUS:-1}"
fi
out="" previous=""
for argument in "$@"; do
  [[ "$previous" == --out ]] && out="$argument"
  previous="$argument"
done
case "$call" in
  *"authoring-check expressions"* | *"authoring-check eligibility"* | *" eligibility --jobs"*)
    cp "$STUB_ROOT/benchmarks/authoring/results/eligibility/$(basename "$out")" "$out"
    [[ -n "${STUB_ELIGIBILITY_DIFFERS:-}" && "$out" == *typescript.json ]] && echo changed >>"$out"
    ;;
  *"authoring-run committed"*) printf '%s\n' "$STUB_COMMITTED" ;;
  *"authoring-check conformance"*) echo "conformance: 12 cases agree" ;;
  *pytest*) printf '%s\n' "${STUB_PYTEST:-3 passed in 0.01s}" ;;
esac
exit "${STUB_STATUS:-0}"
"""
COMMITTED_VERDICT = (
    "committed runs: 2 runs replayed at their own trees (1 trees); "
    "no baseline named, none re-scored at this revision"
)


class Stubbed:
    """A repository of only verify.sh and the files its checks look for, with stand-in tools."""

    def __init__(self, root: Path) -> None:
        self.root = root
        stubs = root / ".stubs"
        stubs.mkdir()
        for tool in ("uv", "node"):
            (stubs / tool).write_text(STUB_UV, encoding="utf-8")
            (stubs / tool).chmod(0o755)
        self.environment = script_environment(
            **{
                NESTED: "1",
                "VERIFY_LOG_DIR": str(root / ".logs"),
                "PATH": os.pathsep.join([str(stubs), os.environ["PATH"]]),
                "STUB_ROOT": str(root),
                "STUB_COMMITTED": COMMITTED_VERDICT,
            }
        )

    def verify(self, check: str, **stub: str) -> tuple[int, str]:
        completed = run(
            self.root, str(self.root / VERIFY), check, environment={**self.environment, **stub}
        )
        output = lines(completed)
        assert len(output) == 2, completed.stdout + completed.stderr
        return completed.returncode, output[0]

    def calls(self) -> list[str]:
        return (self.root / "calls.log").read_text(encoding="utf-8").splitlines()


@pytest.fixture
def stubbed(tmp_path: Path) -> Stubbed:
    root = tmp_path / "repo"
    files = {
        VERIFY: (REPOSITORY_ROOT / VERIFY).read_text(encoding="utf-8"),
        "tools/pyproject.toml": "",
        f"{CHECKER}/pyproject.toml": "",
        "benchmarks/authoring/runner/pyproject.toml": "",
        f"{BACKEND}/pyproject.toml": "",
        "benchmarks/authoring/checker-ts/verify.sh": (
            '#!/usr/bin/env bash\nexit "${STUB_CHECKER_TS_STATUS:-0}"\n'
        ),
    }
    for name in ("expression-jobs", "python", "typescript"):
        files[f"benchmarks/authoring/results/eligibility/{name}.json"] = f'{{"{name}": 1}}\n'
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    for script in (VERIFY, "benchmarks/authoring/checker-ts/verify.sh"):
        (root / script).chmod(0o755)
    for arguments in (["init", "--quiet"], ["add", "--all"], ["commit", "--quiet", "-m", "s"]):
        subprocess.run(["git", *arguments], cwd=root, env=script_environment(), check=True)
    return Stubbed(root)


PYTEST_PASSED = "TOTAL  10  0  100%\nTotal coverage: 99.50%\n12 passed in 1.00s"


def test_tests_check_reports_the_result_line_and_the_coverage(stubbed: Stubbed) -> None:
    assert stubbed.verify("tests", STUB_PYTEST=PYTEST_PASSED) == (
        0,
        "PASS  tests      12 passed in 1.00s; coverage 99.50%",
    )
    assert stubbed.calls() == ["tools :: run --locked pytest"]


@pytest.mark.parametrize(
    ("pytest_output", "status", "summary"),
    [
        # Was covered by seeding a failing test into a copy of the repository and running the
        # whole suite in it: verify.sh only reads the exit status and the result line.
        ("FAILED tests/test_a.py::test_a\n1 failed, 11 passed in 1.00s", "1", "1 failed, 11"),
        ("1 skipped in 0.01s", "0", "no tests passed: 1 skipped in 0.01s"),
        ("no tests ran in 0.01s", "5", "no tests passed: no tests ran"),
    ],
)
def test_tests_check_fails_on_a_failed_or_empty_run(
    stubbed: Stubbed, pytest_output: str, status: str, summary: str
) -> None:
    code, line = stubbed.verify("tests", STUB_PYTEST=pytest_output, STUB_STATUS=status)
    assert code == 1
    assert line.startswith("FAIL  tests      ")
    assert summary in line


def test_benchmarks_check_runs_every_step(stubbed: Stubbed) -> None:
    code, line = stubbed.verify("benchmarks", STUB_PYTEST=PYTEST_PASSED)
    assert code == 0, line
    assert line.startswith("PASS  benchmarks  12 passed in 1.00s; coverage 99.50%; ")
    assert "conformance: 12 cases agree" in line
    # How many committed runs were replayed, and whether a baseline was checked.
    assert line.endswith(f"; {COMMITTED_VERDICT}")
    calls = stubbed.calls()
    for step in (
        f"{CHECKER} :: run --locked ruff check .",
        f"{CHECKER} :: run --locked mypy",
        f"{CHECKER} :: run --locked pytest",
        "benchmarks/authoring/runner :: run --locked pytest -q",
        f"{CHECKER} :: run --locked authoring-check engine",
        f"{BACKEND} :: run --locked ruff check .",
        f"{BACKEND} :: run --locked mypy",
        f"{BACKEND} :: run --locked pytest",
        "benchmarks/authoring/runner :: run --quiet --locked authoring-run committed "
        "--results ../results --bench ..",
        f"{CHECKER} :: run --locked authoring-check conformance --check",
    ):
        assert step in calls
    assert "; processgrid backend: 12 passed in 1.00s; " in line


def test_benchmarks_check_skips_the_backend_without_its_engine(stubbed: Stubbed) -> None:
    code, line = stubbed.verify(
        "benchmarks",
        STUB_PYTEST=PYTEST_PASSED,
        STUB_FAIL=f"{CHECKER} :: run --locked authoring-check engine",
        STUB_FAIL_OUTPUT="the engine's wheel is not on this machine",
    )
    assert code == 0, line
    assert "; processgrid backend skipped: the engine's wheel is not on this machine; " in line
    assert not [call for call in stubbed.calls() if call.startswith(f"{BACKEND} :: ")]


# Each step of the benchmarks check, made to fail alone, and the name the summary gives it. The
# failing checker test and the wrong expected code were seeded into a copy of the repository
# before, which ran every step of the check for real, re-scoring of the committed runs included.
BENCHMARK_STEPS: list[tuple[dict[str, str], str]] = [
    ({"STUB_FAIL": f"{CHECKER} :: run --locked ruff check ."}, "failed: ruff check"),
    ({"STUB_FAIL": f"{CHECKER} :: run --locked ruff format --check ."}, "ruff format --check"),
    ({"STUB_FAIL": f"{CHECKER} :: run --locked pyright"}, "failed: pyright"),
    ({"STUB_FAIL": f"{CHECKER} :: run --locked mypy"}, "failed: mypy"),
    ({"STUB_FAIL": f"{CHECKER} :: run --locked pytest"}, "failed: pytest"),
    ({"STUB_PYTEST": "no tests ran in 0.01s"}, "failed: pytest"),
    ({"STUB_FAIL": "benchmarks/authoring/runner :: run --locked mypy"}, "failed: runner"),
    ({"STUB_FAIL": "benchmarks/authoring/runner :: run --locked pytest -q"}, "failed: runner"),
    (
        {
            "STUB_FAIL": f"{CHECKER} :: run --locked authoring-check engine",
            "STUB_FAIL_STATUS": "2",
            "STUB_FAIL_OUTPUT": "authoring-check: requires processgrid 0.2.0 and pins 0.1.0",
        },
        "failed: backend (processgrid backend failed: authoring-check: requires processgrid 0.2.0",
    ),
    # A wheel whose SHA-256 is not the one the lock pins is a broken pin, not a reason to skip.
    (
        {
            "STUB_FAIL": f"{CHECKER} :: run --locked authoring-check engine",
            "STUB_FAIL_STATUS": "2",
            "STUB_FAIL_OUTPUT": "authoring-check: the pin is broken: the wheel has another SHA-256",
        },
        "failed: backend (processgrid backend failed: authoring-check: the pin is broken: the "
        "wheel has another SHA-256)",
    ),
    ({"STUB_FAIL": f"{BACKEND} :: run --locked mypy"}, "failed: backend (processgrid backend"),
    ({"STUB_FAIL": f"{BACKEND} :: run --locked pytest"}, "failed: backend (processgrid backend"),
    ({"STUB_FAIL": "* --no-cov benchmarks/authoring/tests"}, "failed: task set"),
    ({"STUB_CHECKER_TS_STATUS": "1"}, "failed: checker-ts"),
    ({"STUB_FAIL": "* authoring-check expressions *"}, "failed: eligibility"),
    ({"STUB_ELIGIBILITY_DIFFERS": "1"}, "failed: eligibility"),
    (
        {
            "STUB_FAIL": "* authoring-run committed *",
            "STUB_FAIL_OUTPUT": "committed runs: 1 failed",
        },
        "failed: recorded runs (committed runs: 1 failed)",
    ),
    ({"STUB_FAIL": "* authoring-check conformance --check"}, "failed: conformance"),
]


@pytest.mark.parametrize(("stub", "summary"), BENCHMARK_STEPS)
def test_benchmarks_check_names_the_step_that_failed(
    stubbed: Stubbed, stub: dict[str, str], summary: str
) -> None:
    code, line = stubbed.verify("benchmarks", **{"STUB_PYTEST": PYTEST_PASSED, **stub})
    assert code == 1
    assert line.startswith("FAIL  benchmarks  ")
    assert summary in line


@outermost
@pytest.mark.parametrize(
    ("check", "seed", "summary"), SEEDS, ids=[seed[1].__name__ for seed in SEEDS]
)
def test_seeded_failure_fails_the_check_by_name(
    seeded: Checkout, check: str, seed: Callable[[Checkout], None], summary: str
) -> None:
    seed(seeded)
    completed = seeded.verify(check)
    output = lines(completed)
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert len(output) == 2
    assert output[0].startswith(f"FAIL  {check:<9}  ")
    assert summary in output[0]
    assert f"(log: {seeded.environment['VERIFY_LOG_DIR']}/{check}.log)" in output[0]
    assert re.fullmatch(r"==> FAIL  [0-9a-f]{7,40}-dirty  0 passed, 1 failed", output[1])


@outermost
def test_one_failing_check_fails_the_whole_run_and_the_others_still_run(seeded: Checkout) -> None:
    seed_shell(seeded)
    completed = seeded.verify("workflows", "shell", "spec")
    output = lines(completed)
    assert completed.returncode == 1
    assert [line.split()[:2] for line in output[:-1]] == [
        ["PASS", "workflows"],
        ["FAIL", "shell"],
        ["PASS", "spec"],
    ]
    assert output[-1].endswith("-dirty  2 passed, 1 failed")


def empty_lint(checkout: Checkout) -> None:
    checkout.remove("tools/src/**/*.py", "tools/tests/**/*.py")


def empty_tests(checkout: Checkout) -> None:
    checkout.remove("tools/tests/**/test_*.py")


def only_skipped_tests(checkout: Checkout) -> None:
    checkout.remove("tools/tests/**/test_*.py")
    checkout.write(
        "tools/tests/test_seeded.py",
        '"""Seeded."""\n\nimport pytest\n\n\n'
        '@pytest.mark.skip(reason="seeded")\ndef test_seeded() -> None:\n    """Seeded."""\n',
    )


def empty_spec(checkout: Checkout) -> None:
    # Every directory the checker takes schemas from, so that it counts none.
    checkout.remove(*(f"{root}/**/*{SCHEMA_SUFFIX}" for root in SCHEMA_ROOTS))
    checkout.remove(
        "schemas/**/*.json",
        "conformance/**/*.json",
        "conformance/**/*.yaml",
        "examples/**/*.json",
        "examples/**/*.yaml",
        "library/**/*",
    )
    # The normalisation pairs and the chapter that numbers their rules, the data of the
    # check of the pairs, which requires both once either is present.
    checkout.remove("profiles/normalisation-pairs.yaml", "profiles/normalisation.md")


def spec_without_cases(checkout: Checkout) -> None:
    checkout.remove("conformance/selftest/**/*.yaml", "conformance/cases/**/*.yaml")


def spec_without_library(checkout: Checkout) -> None:
    checkout.remove("library/**/*")


def spec_without_invalid_examples(checkout: Checkout) -> None:
    checkout.remove("examples/invalid/**/*.json", "examples/invalid/**/*.yaml")


def empty_shell(checkout: Checkout) -> None:
    checkout.remove(
        "scripts/build-release.sh",
        "scripts/ci-install-tools.sh",
        "scripts/forbidden-terms.sh",
        "scripts/stage-engine-wheels.sh",
    )
    # The script still has to run: under a name the check does not look for.
    (checkout.root / "scripts/verify.sh").rename(checkout.root / RENAMED_VERIFY)


def empty_workflows(checkout: Checkout) -> None:
    checkout.remove(".github/workflows/*")


def missing_workflow_directory(checkout: Checkout) -> None:
    shutil.rmtree(checkout.root / ".github")


def workflows_without_the_ci_workflow(checkout: Checkout) -> None:
    (checkout.root / ".github/workflows/ci.yml").rename(
        checkout.root / ".github/workflows/other.yml"
    )


def empty_ci_workflow(checkout: Checkout) -> None:
    checkout.write(".github/workflows/ci.yml", "")


def malformed_ci_workflow(checkout: Checkout) -> None:
    checkout.write(".github/workflows/ci.yml", "name: ci\non: [push\njobs:\n  - {\n")


def no_spikes(checkout: Checkout) -> None:
    checkout.spikes()


def spike_without_verify(checkout: Checkout) -> None:
    checkout.spikes(passing=PASSING_SPIKE, unverified=None)


def first_required_spike_missing(checkout: Checkout) -> None:
    checkout.spikes(required=["first", "second"], second=PASSING_SPIKE)


def second_required_spike_missing(checkout: Checkout) -> None:
    checkout.spikes(required=["first", "second"], first=PASSING_SPIKE)


def no_required_spike_list(checkout: Checkout) -> None:
    checkout.spikes(passing=PASSING_SPIKE)
    (checkout.root / "spikes/required.txt").unlink()


def empty_required_spike_list(checkout: Checkout) -> None:
    checkout.spikes(required=[], passing=PASSING_SPIKE)


def no_checker(checkout: Checkout) -> None:
    shutil.rmtree(checkout.root / CHECKER)


EMPTY: list[tuple[str, Callable[[Checkout], None], str]] = [
    ("lint", empty_lint, "no Python sources found under tools/src"),
    ("types", empty_lint, "no Python sources found under tools/src"),
    ("tests", empty_tests, "no tests passed"),
    ("tests", only_skipped_tests, "no tests passed"),
    ("spec", empty_spec, "nothing to check: 0 schemas"),
    ("spec", spec_without_cases, "nothing to check: 0 cases"),
    ("spec", spec_without_invalid_examples, "nothing to check: 0 invalid examples"),
    ("spec", spec_without_library, "nothing to check: 0 library files"),
    ("shell", empty_shell, "no scripts found under scripts/"),
    ("workflows", empty_workflows, ".github/workflows/ci.yml is missing"),
    ("workflows", missing_workflow_directory, ".github/workflows/ci.yml is missing"),
    ("workflows", workflows_without_the_ci_workflow, ".github/workflows/ci.yml is missing"),
    ("workflows", empty_ci_workflow, "actionlint reported problems"),
    ("workflows", malformed_ci_workflow, "actionlint reported problems"),
    ("spikes", no_spikes, "nothing to check: no spikes/*/verify.sh"),
    ("spikes", spike_without_verify, "  passing PASS, unverified FAIL (no verify.sh)"),
    ("spikes", first_required_spike_missing, "missing: first"),
    ("spikes", second_required_spike_missing, "missing: second"),
    ("spikes", no_required_spike_list, "spikes/required.txt is missing"),
    ("spikes", empty_required_spike_list, "nothing to check: spikes/required.txt lists no spikes"),
    ("benchmarks", no_checker, f"nothing to check: no {CHECKER}"),
]


@outermost
@pytest.mark.parametrize(
    ("check", "empty", "summary"), EMPTY, ids=[f"{case[0]}-{case[1].__name__}" for case in EMPTY]
)
def test_check_with_nothing_to_check_fails(
    seeded: Checkout, check: str, empty: Callable[[Checkout], None], summary: str
) -> None:
    """A check never passes because it found nothing to look at."""
    empty(seeded)
    script = seeded.root / RENAMED_VERIFY
    completed = (
        run(seeded.root, str(script), check, environment=seeded.environment)
        if script.is_file()
        else seeded.verify(check)
    )
    output = lines(completed)
    assert completed.returncode == 1, completed.stdout + completed.stderr
    assert len(output) == 2
    assert output[0].startswith(f"FAIL  {check:<9}  ")
    assert summary in output[0]
    assert re.fullmatch(r"==> FAIL  [0-9a-f]{7,40}-dirty  0 passed, 1 failed", output[1])


@outermost
@pytest.mark.parametrize(
    ("tool", "checks"),
    [
        ("uv", ["lint", "types", "tests", "spec", "spikes", "benchmarks"]),
        ("shellcheck", ["shell"]),
        ("actionlint", ["workflows"]),
        ("node", ["spikes"]),
        ("npm", ["spikes"]),
    ],
)
def test_missing_tool_fails_the_checks_that_need_it(
    checkout: Checkout, tmp_path: Path, tool: str, checks: list[str]
) -> None:
    completed = checkout.verify(*checks, path=path_without(tool, tmp_path))
    output = lines(completed)
    assert completed.returncode == 1
    assert [line.split(" (log:")[0] for line in output[:-1]] == [
        f"FAIL  {check:<9}  {tool} is not installed" for check in checks
    ]
    assert f"0 passed, {len(checks)} failed" in output[-1]


@outermost
@pytest.mark.parametrize("arguments", [["nope"], ["lint", "nope"], ["LINT"], [""]])
def test_unknown_check_is_a_usage_error_and_runs_nothing(
    checkout: Checkout, arguments: list[str]
) -> None:
    completed = checkout.verify(*arguments)
    assert completed.returncode == 2
    assert completed.stdout == ""
    assert f"unknown check '{arguments[-1]}'" in completed.stderr


@outermost
def test_help_lists_every_check(checkout: Checkout) -> None:
    completed = checkout.verify("--help")
    assert completed.returncode == 0
    for name in CHECKS:
        assert re.search(rf"^  {name}\s", completed.stdout, re.MULTILINE)


def test_workflow_jobs_only_check_out_install_and_call_a_script() -> None:
    """Every `run:` in the workflow is one call of a repository script, nothing else."""
    workflow = (REPOSITORY_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    commands = re.findall(r"^\s+run: (.*)$", workflow, re.MULTILINE)
    assert commands
    for command in commands:
        assert re.fullmatch(r"scripts/[a-z-]+\.sh( \$\{\{ matrix\.check \}\})?", command)
    assert "run: |" not in workflow
    for action in re.findall(r"^\s+- uses: (.*)$", workflow, re.MULTILINE):
        assert re.fullmatch(r"[\w-]+/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)
    listed = re.findall(r"^          - check: ([a-z]+)\b", workflow, re.MULTILINE)
    assert listed == CHECKS
    # Every check has a timeout of its own, in whole minutes, and the job uses it.
    entry = r"^          - check: [a-z]+.*\n            timeout: (\d+)$"
    timeouts = re.findall(entry, workflow, re.MULTILINE)
    assert len(timeouts) == len(CHECKS)
    assert all(10 <= int(minutes) <= 120 for minutes in timeouts)
    assert "    timeout-minutes: ${{ matrix.timeout }}\n" in workflow


def test_hooks_call_the_verification_script_for_every_check() -> None:
    config = (REPOSITORY_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    entries = re.findall(r"^\s+entry: (.*)$", config, re.MULTILINE)
    assert sorted(entries) == sorted(f"scripts/verify.sh {name}" for name in CHECKS)


# --------------------------------------------------------------- forbidden-terms script

TERM = "Zebra Crossing"
OTHER = "quokka.9"


def forbidden(repo: Repo, terms: str | None, *revisions: str) -> subprocess.CompletedProcess[str]:
    extra = {} if terms is None else {"FORBIDDEN_TERMS": terms}
    return run(repo.root, str(FORBIDDEN_TERMS), *revisions, environment=script_environment(**extra))


def commit(repo: Repo, message: str) -> str:
    git(repo.root, "add", "--all")
    git(repo.root, "commit", "--quiet", "--allow-empty", "--message", message)
    return git(repo.root, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize("terms", [None, "", "\n\n", "  \n\t\n\r\n"])
def test_without_terms_nothing_is_checked(repo: Repo, terms: str | None) -> None:
    repo.write("a.txt", f"{TERM}\n")
    commit(repo, f"docs: {TERM}")
    completed = forbidden(repo, terms)
    assert completed.returncode == 0
    assert completed.stdout == "forbidden-terms: no terms supplied, nothing checked\n"


def test_clean_repository_passes(repo: Repo) -> None:
    repo.write("a.txt", "nothing to see\n")
    commit(repo, "docs: add a file")
    completed = forbidden(repo, f"{TERM}\n{OTHER}\n")
    assert completed.returncode == 0
    assert completed.stdout == "forbidden-terms: nothing found\n"


def test_term_in_file_content_is_reported_as_path_and_line(repo: Repo) -> None:
    repo.write("docs/a file.md", f"first\nsecond\nabout the zebra crossing here\n{TERM.upper()}\n")
    repo.write("b.txt", "fine\n")
    commit(repo, "docs: add files")
    completed = forbidden(repo, f"{OTHER}\r\n  {TERM}  \n")
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["docs/a file.md:3", "docs/a file.md:4"]


def test_output_never_shows_the_terms(repo: Repo) -> None:
    repo.write("a.txt", f"{TERM} and {OTHER}\n")
    commit(repo, f"docs: mention {TERM}")
    completed = forbidden(repo, f"{TERM}\n{OTHER}\nunrelated-term\n")
    assert completed.returncode == 1
    shown = (completed.stdout + completed.stderr).lower()
    for term in (TERM, OTHER, "unrelated-term"):
        assert term.lower() not in shown


def shown(completed: subprocess.CompletedProcess[str]) -> str:
    """Return everything the script printed, on both streams, in lower case."""
    return (completed.stdout + completed.stderr).lower()


def test_term_in_file_name_is_reported_as_the_path_with_the_term_redacted(repo: Repo) -> None:
    repo.write("notes/zebra crossing.txt", "fine\n")
    commit(repo, "docs: add a file")
    completed = forbidden(repo, TERM)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["notes/[redacted].txt"]
    assert TERM.lower() not in shown(completed)


@pytest.mark.parametrize(
    ("path", "content", "reported"),
    [
        ("notes/ZeBrA cRoSsInG.txt", "fine\n", ["notes/[redacted].txt"]),
        ("ZEBRA CROSSING/b.txt", "fine\n", ["[redacted]/b.txt"]),
        ("a/zebra Crossing/Quokka.9/c.txt", "fine\n", ["a/[redacted]/[redacted]/c.txt"]),
        (
            "Zebra crossing/the zebra CROSSING.txt",
            "fine\n",
            ["[redacted]/the [redacted].txt"],
        ),
        (
            "ZEBRA crossing/d.txt",
            "fine\nquokka.9\n",
            ["[redacted]/d.txt:2", "[redacted]/d.txt"],
        ),
    ],
)
def test_term_in_a_path_is_never_shown_in_any_capitalisation(
    repo: Repo, path: str, content: str, reported: list[str]
) -> None:
    repo.write(path, content)
    commit(repo, "docs: add a file")
    completed = forbidden(repo, f"{TERM}\n{OTHER}\n")
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == reported
    for term in (TERM, OTHER):
        assert term.lower() not in shown(completed)


def test_term_in_a_revision_argument_is_never_shown(repo: Repo) -> None:
    repo.write("a.txt", "fine\n")
    commit(repo, "docs: add a file")
    completed = forbidden(repo, OTHER, f"no-such-{OTHER.upper()}-revision")
    assert completed.returncode == 2
    assert completed.stderr != ""
    assert OTHER.lower() not in shown(completed)


def test_term_in_the_path_of_the_repository_is_never_shown(tmp_path: Path) -> None:
    root = tmp_path / "Zebra CROSSING"
    root.mkdir()
    repo = Repo(root)
    repo.write("a.txt", "fine\n")
    commit(repo, f"docs: {TERM}")
    completed = forbidden(repo, TERM)
    assert completed.returncode == 1
    assert TERM.lower() not in shown(completed)


def test_command_tracing_does_not_show_the_terms(repo: Repo) -> None:
    repo.write("notes/zebra crossing.txt", f"{OTHER}\n")
    commit(repo, f"docs: {TERM}")
    completed = run(
        repo.root,
        "bash",
        "-x",
        str(FORBIDDEN_TERMS),
        environment=script_environment(FORBIDDEN_TERMS=f"{TERM}\n{OTHER}"),
    )
    assert completed.returncode == 1
    for term in (TERM, OTHER):
        assert term.lower() not in shown(completed)


@pytest.mark.parametrize("term", ["redacted", "[", "found", "forbidden-terms", ".txt", "a"])
def test_term_that_occurs_in_the_text_of_the_script_itself_is_not_shown(
    repo: Repo, term: str
) -> None:
    repo.write("notes/a [redacted] file.txt", f"nothing found: {term}\n")
    commit(repo, "docs: add a file")
    completed = forbidden(repo, term)
    assert completed.returncode == 1
    assert term not in shown(completed)


def test_term_in_commit_message_is_reported_as_the_commit_hash(repo: Repo) -> None:
    repo.write("a.txt", "fine\n")
    clean = commit(repo, "docs: add a file")
    dirty = commit(repo, "docs: more\n\nSee the ZEBRA crossing notes.")
    completed = forbidden(repo, TERM)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == [dirty]
    assert clean not in completed.stdout


def test_revision_range_limits_the_commits_but_not_the_files(repo: Repo) -> None:
    repo.write("a.txt", "fine\n")
    old = commit(repo, f"docs: {TERM}")
    commit(repo, "docs: second")
    recent = commit(repo, f"docs: third {TERM}")
    assert forbidden(repo, TERM).stdout.splitlines() == [recent, old]
    assert forbidden(repo, TERM, "HEAD~1..HEAD").stdout.splitlines() == [recent]
    in_range = forbidden(repo, TERM, "HEAD~2..HEAD~1")
    assert in_range.returncode == 0
    assert in_range.stdout == "forbidden-terms: nothing found\n"
    bad_range = forbidden(repo, TERM, "no-such-revision")
    assert bad_range.returncode == 2


def test_terms_are_fixed_strings_not_patterns(repo: Repo) -> None:
    repo.write("a.txt", "quokkaX9\n")
    commit(repo, "docs: add a file")
    assert forbidden(repo, OTHER).returncode == 0
    repo.write("a.txt", "QUOKKA.9\n")
    commit(repo, "docs: change a file")
    assert forbidden(repo, OTHER).stdout.splitlines() == ["a.txt:1"]


def test_only_tracked_files_are_checked(repo: Repo) -> None:
    repo.write("tracked.txt", "fine\n")
    commit(repo, "docs: add a file")
    repo.write("untracked.txt", f"{TERM}\n")
    assert forbidden(repo, TERM).returncode == 0


def test_repository_without_commits_checks_the_staged_files(repo: Repo) -> None:
    repo.write("a.txt", f"{TERM}\n")
    git(repo.root, "add", "--all")
    completed = forbidden(repo, TERM)
    assert completed.returncode == 1
    assert completed.stdout.splitlines() == ["a.txt:1"]


def test_outside_a_repository_is_an_error(tmp_path: Path) -> None:
    completed = run(
        tmp_path, str(FORBIDDEN_TERMS), environment=script_environment(FORBIDDEN_TERMS=TERM)
    )
    assert completed.returncode == 2


def test_scripts_and_workflow_name_no_terms_of_their_own() -> None:
    """The secret is the only source of terms: the files carry none and explain none."""
    script = FORBIDDEN_TERMS.read_text(encoding="utf-8")
    assert "terms the maintainers do not want in the repository" in script.replace("\n# ", " ")
    assert "FORBIDDEN_TERMS: ${{ secrets.FORBIDDEN_TERMS }}" in (
        REPOSITORY_ROOT / ".github/workflows/ci.yml"
    ).read_text(encoding="utf-8")


# ------------------------------------------------------------------- release script

BUILD_RELEASE = "scripts/build-release.sh"
RELEASE_CONTENTS = "scripts/release-contents.txt"
RELEASE_VERSION = re.compile(
    r"^## \[(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)\](?:[^0-9A-Za-z].*)?$", re.M
)


def release_paths(root: Path) -> list[str]:
    """Return the paths that the list of the release artefact names."""
    text = (root / RELEASE_CONTENTS).read_text(encoding="utf-8")
    return [
        line.split("#", 1)[0].strip() for line in text.splitlines() if line.split("#", 1)[0].strip()
    ]


def release_name(root: Path) -> str:
    match = RELEASE_VERSION.search((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert match is not None
    return f"processgrid-spec-{match.group(1)}"


CONSUMING = "docs/consuming-the-spec.md"
HOLDS = "## What the artefact holds"
BACKTICKED = re.compile(r"`([^`]+)`")


def documented_roots(chapter: str) -> tuple[set[str], set[str]]:
    """Return the paths that the chapter on consuming documents as included and as left out.

    Both come from the section on what the artefact holds: the included ones from the first
    column of its table, the left-out ones from its list. A directory loses its trailing slash.
    """
    section = chapter.split(f"\n{HOLDS}\n", 1)[1].split("\n## ", 1)[0]
    included: set[str] = set()
    excluded: set[str] = set()
    for line in section.splitlines():
        if line.startswith("| ") and not line.startswith("| Path |"):
            first = line.split("|")[1]
            included.update(path.rstrip("/") for path in BACKTICKED.findall(first))
        elif line.startswith("- "):
            excluded.update(path.rstrip("/") for path in BACKTICKED.findall(line))
    return included, excluded


def undocumented_release_paths(chapter: str, paths: list[str]) -> list[str]:
    """Return what is wrong with the list of the artefact against the chapter on consuming.

    The top-level roots of the list must be exactly the paths of the table of what is included,
    and no path of the list may be, or lie under, a path that the chapter leaves out.
    """
    included, excluded = documented_roots(chapter)
    roots = {path.split("/")[0] for path in paths}
    problems = [f"documented but not listed: {root}" for root in sorted(included - roots)]
    problems += [f"listed but not documented: {root}" for root in sorted(roots - included)]
    problems += [
        f"listed but left out: {path}"
        for path in paths
        if any(path == left or path.startswith(f"{left}/") for left in excluded)
    ]
    problems += [f"both included and left out: {path}" for path in sorted(included & excluded)]
    return problems


def clone(checkout: Checkout, target: Path) -> Path:
    """Clone the committed copy of this repository, sharing no files with it."""
    run(
        target.parent,
        "git",
        "clone",
        "--quiet",
        "--no-hardlinks",
        str(checkout.root),
        str(target),
        environment=script_environment(),
    ).check_returncode()
    return target


def build(
    root: Path, out: Path, *, umask: str = "022", **extra: str
) -> subprocess.CompletedProcess[str]:
    return run(
        root,
        "sh",
        "-c",
        f'umask {umask} && exec "$0" "$@"',
        str(root / BUILD_RELEASE),
        "--out",
        str(out),
        environment=script_environment(**extra),
    )


def built(root: Path, out: Path, **extra: str) -> tuple[Path, str]:
    """Build the artefact and return the archive and the line the script printed."""
    completed = build(root, out, **extra)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return out / f"{release_name(root)}.tar.gz", completed.stdout


@pytest.fixture(scope="module")
def release(checkout: Checkout, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, str]:
    """Build the artefact once from a clone of the committed copy; the tests only read it."""
    base = tmp_path_factory.mktemp("release")
    root = clone(checkout, base / "repo")
    archive, line = built(root, base / "out")
    return root, archive, line


def test_two_builds_from_separate_clones_are_identical_whatever_the_machine(
    release: tuple[Path, Path, str], checkout: Checkout, tmp_path: Path
) -> None:
    _, first, first_line = release
    root = clone(checkout, tmp_path / "other")
    # Another time zone, umask, user, home and git configuration, options of the compressor in
    # the environment, and other modification times.
    for path in root.rglob("*"):
        if ".git" not in path.parts and path.is_file():
            os.utime(path, (1_000_000_000, 1_000_000_000))
    config = tmp_path / "gitconfig"
    config.write_text("[core]\n\tautocrlf = true\n[tar]\n\tumask = user\n", encoding="utf-8")
    second, second_line = built(
        root,
        tmp_path / "out",
        umask="077",
        TZ="Pacific/Kiritimati",
        USER="someone-else",
        LOGNAME="someone-else",
        HOME=str(tmp_path),
        GIT_CONFIG_GLOBAL=str(config),
        GZIP="--rsyncable",
        PIGZ="--rsyncable",
    )
    assert second.read_bytes() == first.read_bytes()
    assert second_line == first_line
    digest = hashlib.sha256(first.read_bytes()).hexdigest()
    assert first_line == f"{digest}  {first.name}\n"
    assert (first.parent / f"{first.name}.sha256").read_text(encoding="utf-8") == first_line
    assert (tmp_path / "out" / f"{first.name}.sha256").read_text(encoding="utf-8") == first_line


def test_the_digest_is_64_hexadecimal_digits_whatever_the_output_directory(
    release: tuple[Path, Path, str], tmp_path: Path
) -> None:
    root, first, first_line = release
    out = tmp_path / "release\\candidate dir"
    second, second_line = built(root, out)
    assert second.read_bytes() == first.read_bytes()
    assert second_line == first_line
    assert re.fullmatch(rf"[0-9a-f]{{64}}  {re.escape(first.name)}\n", second_line)
    assert (out / f"{first.name}.sha256").read_text(encoding="utf-8") == first_line
    checked = run(
        out,
        "sha256sum",
        "--check",
        "--strict",
        f"{first.name}.sha256",
        environment=script_environment(),
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_the_artefact_holds_exactly_the_listed_files_and_their_manifest(
    release: tuple[Path, Path, str],
) -> None:
    root, archive, _ = release
    name = release_name(root)
    tracked = git(
        root,
        "ls-tree",
        "-r",
        "-z",
        "--name-only",
        "--full-tree",
        "HEAD",
        "--",
        *release_paths(root),
    )
    expected = sorted([*filter(None, tracked.split("\0")), "SHA256SUMS"])
    with tarfile.open(archive, "r:gz") as opened:
        members = opened.getmembers()
        contents: dict[str, bytes] = {}
        for member in members:
            extracted = opened.extractfile(member) if member.isfile() else None
            if extracted is not None:
                contents[member.name.removeprefix(f"{name}/")] = extracted.read()
    assert {member.name.split("/")[0] for member in members} == {name}
    assert all(member.isfile() or member.isdir() for member in members)
    assert sorted(contents) == expected
    # The roots of the archive against the chapter, which does not depend on the list.
    included, _ = documented_roots((root / CONSUMING).read_text(encoding="utf-8"))
    assert {path.split("/")[0] for path in contents if path != "SHA256SUMS"} == included
    for path in release_paths(root):
        assert path in contents or any(file.startswith(f"{path}/") for file in contents), path
    manifest = contents.pop("SHA256SUMS").decode("utf-8").splitlines()
    assert manifest == [
        f"{hashlib.sha256(data).hexdigest()}  {path}" for path, data in sorted(contents.items())
    ]
    for path, data in contents.items():
        assert data == (root / path).read_bytes(), path
    # What an engine's CI needs, and what is left out.
    assert "conformance/result.schema.json" in contents
    assert any(path.startswith("conformance/cases/") for path in contents)
    for left_out in (
        "benchmarks/",
        "spikes/",
        "rfcs/",
        "tools/",
        "scripts/",
        ".github/",
        "AGENTS.md",
        "Makefile",
    ):
        assert not any(path.startswith(left_out) for path in contents), left_out


def test_files_that_are_not_committed_never_enter_the_artefact(
    release: tuple[Path, Path, str], checkout: Checkout, tmp_path: Path
) -> None:
    _, first, _ = release
    root = clone(checkout, tmp_path / "dirty")
    (root / "schemas" / "untracked.schema.json").write_text("{}\n", encoding="utf-8")
    with (root / "README.md").open("a", encoding="utf-8") as readme:
        readme.write("\nA change that is not committed.\n")
    with (root / RELEASE_CONTENTS).open("a", encoding="utf-8") as listing:
        listing.write("benchmarks\n")
    second, _ = built(root, tmp_path / "out")
    assert second.read_bytes() == first.read_bytes()


def committed_change(root: Path, path: str, pattern: str, replacement: str) -> None:
    """Replace what ``pattern`` matches in a file of ``root`` and commit the change."""
    target = root / path
    changed = re.sub(pattern, replacement, target.read_text(encoding="utf-8"))
    target.write_text(changed, encoding="utf-8")
    environment = script_environment()
    run(
        root,
        "git",
        "commit",
        "--quiet",
        "--all",
        "--message",
        "chore: change",
        environment=environment,
    ).check_returncode()


@pytest.mark.parametrize(
    ("path", "pattern", "replacement", "message"),
    [
        (RELEASE_CONTENTS, r"\Z", "no-such-path\n", "'no-such-path' does not exist"),
        (RELEASE_CONTENTS, r"\Z", "../outside\n", "not a plain relative path"),
        (RELEASE_CONTENTS, r"(?m)^[^#\n].*$", "", "lists no path"),
        ("CHANGELOG.md", r"(?m)^## \[", "## ", "has no heading"),
    ],
)
def test_a_build_that_cannot_be_right_fails(
    checkout: Checkout,
    tmp_path: Path,
    *,
    path: str,
    pattern: str,
    replacement: str,
    message: str,
) -> None:
    root = clone(checkout, tmp_path / "repo")
    committed_change(root, path, pattern, replacement)
    completed = build(root, tmp_path / "out")
    assert completed.returncode == 1
    assert message in completed.stderr
    assert not (tmp_path / "out").exists() or list((tmp_path / "out").iterdir()) == []


def test_build_release_usage_errors(tmp_path: Path) -> None:
    script = str(REPOSITORY_ROOT / BUILD_RELEASE)
    for arguments in (["--unknown"], ["--out"], ["HEAD", "HEAD"]):
        completed = run(tmp_path, script, *arguments, environment=script_environment())
        assert completed.returncode == 2, arguments
        assert "Usage: scripts/build-release.sh" in completed.stderr


def test_the_list_of_the_artefact_is_the_documented_inclusion_table() -> None:
    chapter = (REPOSITORY_ROOT / CONSUMING).read_text(encoding="utf-8")
    included, excluded = documented_roots(chapter)
    # The table and the list of what is left out are found, and say what they say today.
    assert {"schemas", "conformance", "LICENSE"} <= included
    assert {"tools", "scripts", "Makefile", "benchmarks"} <= excluded
    assert undocumented_release_paths(chapter, release_paths(REPOSITORY_ROOT)) == []


@pytest.mark.parametrize(
    ("removed", "added", "problem"),
    [
        ("schemas", None, "documented but not listed: schemas"),
        (None, "Makefile", "listed but not documented: Makefile"),
        (None, "tools/src", "listed but left out: tools/src"),
        ("schemas", "Makefile", "documented but not listed: schemas"),
        ("schemas", "Makefile", "listed but not documented: Makefile"),
    ],
)
def test_a_list_of_the_artefact_that_is_not_the_documented_one_is_reported(
    removed: str | None, added: str | None, problem: str
) -> None:
    chapter = (REPOSITORY_ROOT / CONSUMING).read_text(encoding="utf-8")
    paths = [path for path in release_paths(REPOSITORY_ROOT) if path != removed]
    paths += [added] if added is not None else []
    assert problem in undocumented_release_paths(chapter, paths)


def test_a_path_in_the_left_out_list_is_not_counted_as_included() -> None:
    chapter = (REPOSITORY_ROOT / CONSUMING).read_text(encoding="utf-8")
    included, excluded = documented_roots(chapter)
    assert "Makefile" not in included
    assert "Makefile" in excluded


VERIFYING = "## Verifying and unpacking"


def verifying_block(chapter: str) -> str:
    """Return the shell block of the section on verifying and unpacking, whole."""
    section = chapter.split(f"\n{VERIFYING}\n", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"^```sh\n(.*?)^```$", section, flags=re.MULTILINE | re.DOTALL)
    assert len(blocks) == 1
    return str(blocks[0])


def pinned(block: str, **values: str) -> str:
    """Return the block with the pinned values put in place of its placeholders."""
    for name, value in values.items():
        block, count = re.subn(
            rf"^{name}=.*$", f"{name}={shlex.quote(value)}".replace("\\", "\\\\"), block, flags=re.M
        )
        assert count == 1, name
    return block


def repacked(archive: Path, target: Path, change: Callable[[str, bytes], bytes | None]) -> Path:
    """Write a copy of the archive in which ``change`` replaces or (with None) drops each entry.

    A directory is passed to ``change`` as its path with a trailing slash and no bytes.
    """
    with tarfile.open(archive, "r:gz") as source, tarfile.open(target, "w:gz") as copy:
        for member in source.getmembers():
            path = member.name.rstrip("/").partition("/")[2]
            extracted = source.extractfile(member) if member.isfile() else None
            if extracted is None:
                if change(f"{path}/", b"") is not None:
                    copy.addfile(member)
                continue
            data = change(path, extracted.read())
            if data is not None:
                member.size = len(data)
                copy.addfile(member, io.BytesIO(data))
    return target


def tampered(path: str, data: bytes) -> bytes:
    return data + b"\n" if path == "conformance/result.schema.json" else data


def is_removed(path: str, removed: str) -> bool:
    """Tell whether ``path`` is the file ``removed`` or lies under the directory ``removed``."""
    return path == removed or (removed.endswith("/") and path.startswith(removed))


def without(removed: str) -> Callable[[str, bytes], bytes | None]:
    """Return a change that drops a file, or a directory with a trailing slash, and its sums."""

    def change(path: str, data: bytes) -> bytes | None:
        if is_removed(path, removed):
            return None
        if path == "SHA256SUMS":
            kept = [
                line
                for line in data.splitlines()
                if not is_removed(line.decode("utf-8").split("  ", 1)[1], removed)
            ]
            return b"".join(line + b"\n" for line in kept)
        return data

    return change


@pytest.mark.parametrize(
    ("case", "succeeds"),
    [
        ("the release", True),
        ("a wrong digest", False),
        ("another version", False),
        ("no archive at the address", False),
        ("a file that differs from SHA256SUMS", False),
        ("no conformance cases", False),
        ("no result schema", False),
        ("spec already there", False),
    ],
)
def test_the_consuming_chapter_unpacks_only_a_verified_release(
    release: tuple[Path, Path, str], tmp_path: Path, *, case: str, succeeds: bool
) -> None:
    """Run the shell block of the chapter, whole, as an engine would, against a built archive.

    It succeeds with the release pinned right; on every other case it stops with a non-zero
    status before ``spec`` is created, and leaves nothing behind.
    """
    root, archive, _ = release
    version = release_name(root).removeprefix("processgrid-spec-")
    if case == "a file that differs from SHA256SUMS":
        archive = repacked(archive, tmp_path / "tampered.tar.gz", tampered)
    elif case == "no conformance cases":
        archive = repacked(archive, tmp_path / "changed.tar.gz", without("conformance/cases/"))
    elif case == "no result schema":
        archive = repacked(
            archive, tmp_path / "changed.tar.gz", without("conformance/result.schema.json")
        )
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    url = archive.as_uri()
    if case == "a wrong digest":
        digest = f"{(int(digest[0], 16) + 1) % 16:x}{digest[1:]}"
    elif case == "another version":
        version = "0.0.0-other"
    elif case == "no archive at the address":
        url = (tmp_path / "missing.tar.gz").as_uri()
    chapter = (REPOSITORY_ROOT / CONSUMING).read_text(encoding="utf-8")
    script = tmp_path / "script" / "verify.sh"
    script.parent.mkdir()
    script.write_text(
        pinned(verifying_block(chapter), version=version, url=url, sha256=digest), encoding="utf-8"
    )
    consumer, temporary = tmp_path / "consumer", tmp_path / "tmp"
    consumer.mkdir()
    temporary.mkdir()
    if case == "spec already there":
        (consumer / "spec").mkdir()
        (consumer / "spec" / "mine").write_text("kept\n", encoding="utf-8")
    completed = run(
        consumer, "sh", str(script), environment=script_environment(TMPDIR=str(temporary))
    )
    left = sorted(str(path.relative_to(consumer)) for path in consumer.rglob("*"))
    assert list(temporary.iterdir()) == []
    if succeeds:
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert (consumer / "spec" / "conformance" / "cases").is_dir()
        assert (consumer / "spec" / "conformance" / "result.schema.json").is_file()
        assert (consumer / "spec" / "SHA256SUMS").is_file()
        assert [path for path in left if "/" not in path] == ["spec"]
    else:
        assert completed.returncode != 0, completed.stdout + completed.stderr
        assert left == (["spec", "spec/mine"] if case == "spec already there" else [])


# ------------------------------------------------------------------- scripts directory


def test_every_top_level_directory_has_a_readme() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPOSITORY_ROOT,
        env=script_environment(),
        capture_output=True,
        text=True,
        check=True,
    )
    names = [name for name in listed.stdout.split("\0") if name]
    directories = {name.split("/")[0] for name in names if "/" in name and name[0] != "."}
    assert "scripts" in directories
    assert [d for d in sorted(directories) if f"{d}/README.md" not in names] == []


def test_scripts_readme_describes_every_script_and_every_check() -> None:
    readme = (REPOSITORY_ROOT / "scripts/README.md").read_text(encoding="utf-8")
    assert "## What belongs here" in readme
    assert "## What does not belong here" in readme
    for script in sorted((REPOSITORY_ROOT / "scripts").glob("*.sh")):
        assert f"[`{script.name}`]({script.name})" in readme
    for name in CHECKS:
        assert re.search(rf"^\| `{name}` \|", readme, re.MULTILINE)
    assert "terms the maintainers do not want in the repository" in readme
