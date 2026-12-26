"""Packages: the worked example passes, and every kind of broken reference is reported.

The negative cases copy the packages of this repository into a temporary repository, break
one thing and expect the finding for exactly that thing. The schemas, the example index and
the diagnostics table are read once, from this repository, and shared by every test that
does not change them; the few tests that change them work on a copy of their own.

The code of the worked packages is JavaScript. The tests that run it need Node.js.
"""

import json
import shutil
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest

from pgspec.check import Report, run_check, run_format
from pgspec.diagnostics import DiagnosticTable, load_table
from pgspec.documents import JsonValue, load_json, load_yaml
from pgspec.examples import Index, load_index
from pgspec.packages import check_packages
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet, load_schemas

from .conftest import REPOSITORY_ROOT, Repo
from .test_package_digests import package_digest
from .test_versioning import canonical, referenced_files, sha256

PACKAGES = "examples/packages"
RECEPTION = f"{PACKAGES}/sample-reception"
RECORDS = f"{PACKAGES}/lab-records"


@dataclass(frozen=True)
class Shared:
    """The schemas, the example index and the diagnostics table of this repository."""

    schemas: SchemaSet
    index: Index
    table: DiagnosticTable


@pytest.fixture(scope="session")
def shared() -> Shared:
    """Load what every package check needs once for the whole session; it is not changed."""
    schemas, _findings, _count = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    index, _ = load_index(REPOSITORY_ROOT, schemas)
    return Shared(schemas, index, load_table(REPOSITORY_ROOT))


@dataclass
class Packages:
    """A temporary repository that holds a copy of the packages of this one."""

    repo: Repo
    shared: Shared

    def findings(self) -> list[str]:
        """Return the rendered findings about the packages, in the order of the report."""
        root = self.repo.root
        report = Report()
        outcomes = check_packages(
            root, list_files(root), self.shared.schemas, self.shared.index, self.shared.table
        )
        report.findings = [f for o in outcomes for f in o.findings]
        return [f.render() for f in report.sorted_findings() if f.path.startswith(PACKAGES)]

    def read(self, path: str) -> str:
        """Read a file of the copy."""
        return self.repo.read(path)

    def write(self, path: str, content: str) -> None:
        """Write a file of the copy."""
        self.repo.write(path, content)

    def remove(self, path: str) -> None:
        """Remove a file of the copy."""
        (self.repo.root / path).unlink()


@pytest.fixture
def packages(repo: Repo, shared: Shared) -> Packages:
    """Return a repository with a copy of the packages of this one."""
    shutil.copytree(REPOSITORY_ROOT / PACKAGES, repo.root / PACKAGES)
    return Packages(repo, shared)


@pytest.fixture
def full_copy(repo: Repo) -> Repo:
    """Return a repository with its own schemas, profile and packages, for changing them."""
    for directory in ("schemas", PACKAGES):
        shutil.copytree(REPOSITORY_ROOT / directory, repo.root / directory)
    profile = "profiles/json-schema-profile.schema.json"
    (repo.root / "profiles").mkdir()
    shutil.copyfile(REPOSITORY_ROOT / profile, repo.root / profile)
    return repo


def edit(packages: Packages | Repo, path: str, old: str, new: str) -> None:
    """Replace the one occurrence of ``old`` in a file."""
    text = packages.read(path)
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    packages.write(path, text.replace(old, new))


def package_findings(repo: Repo) -> list[str]:
    """Return the rendered findings about the packages of the whole check of a repository."""
    return [
        f.render() for f in run_check(repo.root).sorted_findings() if f.path.startswith(PACKAGES)
    ]


def test_the_worked_packages_pass_in_this_repository(shared: Shared) -> None:
    outcomes = check_packages(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), shared.schemas, shared.index, shared.table
    )
    assert [f.render() for o in outcomes for f in o.findings] == []
    checked = {o.path for o in outcomes if o.kind == "package-file"}
    assert f"{RECEPTION}/processgrid.yaml" in checked
    assert f"{RECEPTION}/processgrid.lock" in checked
    assert f"{RECORDS}/processgrid.yaml" in checked
    assert f"{RECORDS}/skills/register-request.yaml" in checked
    assert all(o.unevaluated is None for o in outcomes if o.kind == "package-file")


def manifests_of_the_worked_package() -> list[dict[str, JsonValue]]:
    found: list[dict[str, JsonValue]] = []
    for path in sorted((REPOSITORY_ROOT / RECEPTION).rglob("*.yaml")):
        data = load_yaml(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        found.append(data)
    return found


def members(value: JsonValue) -> dict[str, JsonValue]:
    """Return an object, or the empty object for any other value."""
    return value if isinstance(value, dict) else {}


def step_kinds(steps: JsonValue) -> set[str]:
    """Return the kinds of the steps of a graph, sub-graphs included."""
    kinds: set[str] = set()
    for step in members(steps).values():
        kinds.add(str(members(step).get("kind")))
        kinds |= step_kinds(members(members(step).get("body")).get("steps"))
        for graph in members(members(step).get("branches")).values():
            kinds |= step_kinds(members(graph).get("steps"))
    return kinds


def test_the_worked_package_uses_every_kind_six_step_kinds_and_two_implementations() -> None:
    manifests = manifests_of_the_worked_package()
    assert {str(m["kind"]) for m in manifests} == {
        "Skill",
        "Agent",
        "Process",
        "Connection",
        "Trigger",
        "Environment",
        "Package",
        "EvalSuite",
        "Policy",
    }
    used: set[str] = set()
    implementations: set[str] = set()
    for manifest in manifests:
        spec = members(manifest["spec"])
        if manifest["kind"] == "Process":
            used |= step_kinds(spec["steps"])
        if manifest["kind"] == "Skill":
            implementations.add(str(members(spec["implementation"]).get("kind")))
    assert len(used) >= 6
    assert {"agent", "branch", "human"} <= used
    assert len(implementations) >= 2


def test_a_copy_of_the_worked_packages_passes(packages: Packages) -> None:
    assert packages.findings() == []


def test_a_full_copy_passes_the_whole_check(full_copy: Repo) -> None:
    assert package_findings(full_copy) == []


REF = "PGE011"
SCHEMA = "PGE010"
SHAPE = "PGE012"
PROCESS = f"{RECEPTION}/processes/sample-request.yaml"
ENVIRONMENT = f"{RECEPTION}/environments/prod.yaml"
SUITE = f"{RECEPTION}/evals/classification-accuracy.yaml"
POLICY = f"{RECEPTION}/policies/production-promotion.yaml"
TRIGGER = f"{RECEPTION}/triggers/portal-submission.yaml"
DESCRIPTOR = f"{RECEPTION}/processgrid.yaml"
LOCKFILE = f"{RECEPTION}/processgrid.lock"
WRITER = f"{RECEPTION}/agents/reply-writer.yaml"
REGISTER = f"{RECORDS}/skills/register-request.yaml"
RECORDS_DESCRIPTOR = f"{RECORDS}/processgrid.yaml"
CHECK_REPLY = f"{RECEPTION}/skills/check-reply.yaml"

BREAKS = [
    pytest.param(
        PROCESS,
        "uses: register-request@^1",
        "uses: register-request@^2",
        f"{PROCESS}#/spec/steps/register/uses: {REF}",
        id="dangling-name-and-range",
    ),
    pytest.param(
        PROCESS,
        "uses: check-sample-acceptance@^1",
        "uses: check-sample@^1",
        f"{PROCESS}#/spec/steps/checkSamples/body/steps/check/uses: {REF}",
        id="dangling-reference-in-a-map-body",
    ),
    pytest.param(
        PROCESS,
        "uses: request-classifier@^1",
        "uses: register-request@^1",
        f"{PROCESS}#/spec/steps/assess/uses: {REF}",
        id="reference-to-a-manifest-of-another-kind",
    ),
    pytest.param(
        WRITER,
        "check-reply@^1",
        "check-reply@^1.1",
        f"{WRITER}#/spec/policy/guardrails/0/uses: {REF}",
        id="guardrail-without-a-version-in-range",
    ),
    pytest.param(
        SUITE,
        "uses: judge-reason@^1",
        "uses: judge-reasons@^1",
        f"{SUITE}#/spec/metrics/reason-sound/uses: {REF}",
        id="metric-skill-missing",
    ),
    pytest.param(
        PROCESS,
        "#/$defs/Category",
        "#/$defs/Kategory",
        f"{PROCESS}#/spec/output/properties/category/$ref: {REF}",
        id="schema-definition-missing",
    ),
    pytest.param(
        TRIGGER,
        "../types/request.schema.json",
        "../types/requests.schema.json",
        f"{TRIGGER}#/spec/payload/$ref: {REF}",
        id="schema-file-missing",
    ),
    pytest.param(
        f"{RECEPTION}/types/evaluation.schema.json",
        '"$ref": "request.schema.json#/$defs/Quote"',
        '"$ref": "request.schema.json#/$defs/Money"',
        f"{RECEPTION}/skills/judge-reason.yaml#/spec/input/$ref: {REF}",
        id="definition-missing-in-a-schema-file-a-schema-file-refers-to",
    ),
    pytest.param(
        WRITER,
        "file: ../prompts/reply-writer.md",
        "file: ../prompts/writer.md",
        f"{WRITER}#/spec/instructions/file: {REF}",
        id="file-reference-missing",
    ),
    pytest.param(
        WRITER,
        "file: ../prompts/reply-writer.md",
        "file: ../../../README.md",
        f"{WRITER}#/spec/instructions/file: {REF}",
        id="file-reference-outside-the-package",
    ),
    pytest.param(
        REGISTER,
        "file: ../src/records.js",
        "file: ../src/intake.js",
        f"{REGISTER}#/spec/implementation/source/file: {REF}",
        id="code-source-missing",
    ),
    pytest.param(
        REGISTER,
        "file: ../src/records.js\n",
        "file: ../src/records.js\n      include:\n        - file: ../src/intake.js\n",
        f"{REGISTER}#/spec/implementation/source/include/0/file: {REF}",
        id="code-include-missing",
    ),
    pytest.param(
        CHECK_REPLY,
        "      connection: lab-model\n",
        "      connection: reply-model\n",
        f"{CHECK_REPLY}#/spec/implementation/model/connection: {REF}",
        id="model-connection-not-a-connection-of-the-skill",
    ),
    pytest.param(
        ENVIRONMENT,
        "connection: lims-reception",
        "connection: lims-archive",
        f"{ENVIRONMENT}#/spec/connections/lims/connection: {REF}",
        id="binding-to-a-missing-connection",
    ),
    pytest.param(
        ENVIRONMENT,
        "connection: judge-model\n",
        "connection: lims-reception\n",
        f"{ENVIRONMENT}#/spec/connections/judge-model/connection: {REF}",
        id="binding-to-a-connection-of-another-type",
    ),
    pytest.param(
        ENVIRONMENT,
        "    lims:\n      connection: lims-reception\n",
        "",
        f"{ENVIRONMENT}#/spec/connections: {REF}",
        id="local-name-not-bound",
    ),
    pytest.param(
        ENVIRONMENT,
        "      sample-request:\n        stable: 1.0.0",
        "      sample-request:\n        stable: 1.1.0",
        f"{ENVIRONMENT}#/spec/channels/processes/sample-request/stable: {REF}",
        id="channel-to-a-missing-version",
    ),
    pytest.param(
        ENVIRONMENT,
        "      sample-request:\n        stable: 1.0.0",
        "      sample-request:\n        stable:\n          version: 1.0.0\n"
        "          canary:\n            version: 1.2.0\n            percentage: 5",
        f"{ENVIRONMENT}#/spec/channels/processes/sample-request/stable/canary/version: {REF}",
        id="canary-of-a-missing-version",
    ),
    pytest.param(
        ENVIRONMENT,
        "      sample-request:\n        stable: 1.0.0",
        "      sample-request:\n        stable:\n          version: 1.0.0\n          shadow: 1.3.0",
        f"{ENVIRONMENT}#/spec/channels/processes/sample-request/stable/shadow: {REF}",
        id="shadow-of-a-missing-version",
    ),
    pytest.param(
        ENVIRONMENT,
        "      sample-request:\n        stable: 1.0.0",
        "      sample-request:\n        stable:\n          version: 1.4.0",
        f"{ENVIRONMENT}#/spec/channels/processes/sample-request/stable/version: {REF}",
        id="channel-object-to-a-missing-version",
    ),
    pytest.param(
        ENVIRONMENT,
        "      reply-writer:",
        "      reply-drafter:",
        f"{ENVIRONMENT}#/spec/channels/agents/reply-drafter: {REF}",
        id="channel-of-a-missing-agent",
    ),
    pytest.param(
        TRIGGER,
        "process: sample-request",
        "process: sample-intake",
        f"{TRIGGER}#/spec/target: {REF}",
        id="trigger-target-missing",
    ),
    pytest.param(
        TRIGGER,
        "channel: stable",
        "channel: canary",
        f"{TRIGGER}#/spec/target/channel: {REF}",
        id="trigger-channel-missing",
    ),
    pytest.param(
        SUITE,
        "channel: stable",
        "channel: canary",
        f"{SUITE}#/spec/baseline/channel: {REF}",
        id="baseline-channel-missing",
    ),
    pytest.param(
        POLICY,
        "    - prod\n",
        "    - staging\n",
        f"{POLICY}#/spec/environments/0: {REF}",
        id="policy-environment-missing",
    ),
    pytest.param(
        POLICY,
        "      suite: classification-accuracy",
        "      suite: reply-quality",
        f"{POLICY}#/spec/gates/drift/suite: {REF}",
        id="policy-suite-missing",
    ),
    pytest.param(
        POLICY,
        "        - reason-sound",
        "        - reason-quality",
        f"{POLICY}#/spec/gates/drift/metrics/0: {REF}",
        id="drift-metric-missing",
    ),
    pytest.param(
        DESCRIPTOR,
        "      - check-sample-acceptance",
        "      - check-sample",
        f"{DESCRIPTOR}#/spec/exports/skills/0: {REF}",
        id="export-missing",
    ),
    pytest.param(
        DESCRIPTOR,
        "    - policies\n",
        "    - policies\n    - tests\n",
        f"{DESCRIPTOR}#/spec/manifests/8: {SHAPE}",
        id="manifest-path-missing",
    ),
    pytest.param(
        LOCKFILE,
        "    version: 1.3.0",
        "    version: 1.3.1",
        f"{LOCKFILE}#/packages/lab-records/version: {REF}",
        id="locked-version-is-not-the-package",
    ),
    pytest.param(
        LOCKFILE,
        "package: sample-reception",
        "package: lab-reception",
        f"{LOCKFILE}#/package: {SHAPE}",
        id="lockfile-of-another-package",
    ),
    pytest.param(
        LOCKFILE,
        "packages:\n  lab-records:",
        "packages:\n  lab-units:",
        f"{LOCKFILE}#/packages: {SHAPE}",
        id="dependency-not-locked",
    ),
    pytest.param(
        LOCKFILE,
        "    version: 1.3.0\n    digest: sha256:",
        "    version: 1.3.0\n    digest: md5:",
        f"{LOCKFILE}#/packages/lab-records/digest: {SCHEMA}",
        id="lockfile-violates-its-schema",
    ),
    pytest.param(
        DESCRIPTOR,
        "lab-records: ^1.3",
        "lab-records: ^1.4",
        f"{LOCKFILE}#/packages/lab-records/version: {SHAPE}",
        id="locked-version-outside-the-range",
    ),
    pytest.param(
        REGISTER,
        "  effects:\n",
        "  effect:\n",
        f"{REGISTER}#/spec: {SCHEMA}",
        id="manifest-violates-the-schema-of-its-kind",
    ),
    pytest.param(
        REGISTER,
        "kind: Skill",
        "kind: Package",
        f"{REGISTER}#/kind: {SHAPE}",
        id="a-second-package-manifest",
    ),
    pytest.param(
        REGISTER,
        "kind: Skill",
        "kind: Gadget",
        f"{REGISTER}#: {SCHEMA}",
        id="kind-without-a-schema",
    ),
    pytest.param(
        DESCRIPTOR,
        "kind: Package",
        "kind: Skill",
        f"{DESCRIPTOR}#/kind: {SHAPE}",
        id="descriptor-of-another-kind",
    ),
]


@pytest.mark.parametrize(("path", "old", "new", "expected"), BREAKS)
def test_a_broken_reference_is_reported_where_it_is(
    packages: Packages, path: str, old: str, new: str, expected: str
) -> None:
    edit(packages, path, old, new)
    found = packages.findings()
    assert any(line.startswith(expected + " ") for line in found), found


CANARY_ANALYSIS = (
    "  canary:\n    suites:\n      - {suite}\n    window: 1h\n    maxErrorRate: 0.02\n"
)


def test_a_suite_of_the_canary_analysis_resolves(packages: Packages) -> None:
    """A canary analysis that names a suite of the package adds no finding."""
    text = packages.read(POLICY) + CANARY_ANALYSIS.format(suite="classification-accuracy")
    packages.write(POLICY, text)
    assert packages.findings() == []


def test_a_missing_suite_named_only_by_the_canary_analysis_is_reported(
    packages: Packages,
) -> None:
    """A suite that no gate names and the canary analysis names is resolved too."""
    packages.write(POLICY, packages.read(POLICY) + CANARY_ANALYSIS.format(suite="live-quality"))
    assert packages.findings() == [
        f"{POLICY}#/spec/canary/suites/0: {REF} 'live-quality' names no EvalSuite of the package"
    ]


def test_a_dangling_reference_in_a_new_package_is_the_only_finding(packages: Packages) -> None:
    base = f"{PACKAGES}/bench-tools"
    packages.write(
        f"{base}/processgrid.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: bench-tools\n"
        "  version: 0.1.0\nspec: {}\n",
    )
    packages.write(
        f"{base}/tare.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Process\nmetadata:\n  name: tare\n"
        "  version: 0.1.0\nspec:\n  input:\n    type: object\n    additionalProperties: false\n"
        "  output:\n    $ref: types/tare.schema.json#/$defs/Result\n  start: tare\n  steps:\n"
        "    tare:\n      kind: skill\n      uses: tare-balance@^1\n      next: done\n"
        "    done:\n      kind: end\n      output: {}\n",
    )
    assert packages.findings() == [
        f"{base}/tare.yaml#/spec/output/$ref: {REF} the schema file "
        "'types/tare.schema.json' does not exist",
        f"{base}/tare.yaml#/spec/steps/tare/uses: {REF} 'tare-balance@^1' resolves to no Agent "
        "or Process or Skill of the package or of the exports of its direct dependencies",
    ]


def test_an_ambiguous_reference_and_a_local_definition_are_reported(packages: Packages) -> None:
    base = f"{PACKAGES}/bench-tools"
    packages.write(
        f"{base}/processgrid.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: bench-tools\n"
        "  version: 0.1.0\nspec: {}\n",
    )
    agent = (
        "apiVersion: processgrid/v1alpha1\nkind: Agent\nmetadata:\n  name: tare\n"
        "  version: 1.0.0\nspec:\n  description: Tares.\n  model:\n    connection: m\n"
        "  instructions: Tare.\n  output:\n    $ref: '#/$defs/Missing'\n  skills:\n"
        "    - tare@^1\n  policy:\n    maxTurns: 1\n"
    )
    packages.write(f"{base}/agent.yaml", agent)
    packages.write(
        f"{base}/skill.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Skill\nmetadata:\n  name: tare\n"
        "  version: 1.1.0\nspec:\n  description: Tares.\n  output:\n    type: object\n"
        "    additionalProperties: false\n  effects: []\n  implementation:\n    kind: code\n"
        "    runtime: python\n    function: tare\n    artifact:\n      digest: sha256:"
        + "0" * 64
        + "\n      name: bench\n      version: 1.0.0\n      module: bench.tare\n",
    )
    assert packages.findings() == [
        f"{base}/agent.yaml#/spec/output/$ref: {REF} '#/$defs/Missing' names no definition of "
        "its schema",
        f"{base}/agent.yaml#/spec/skills/0: {REF} 'tare@^1' is ambiguous: it matches a Agent, "
        "Skill",
    ]


def test_a_package_inside_a_package_and_a_missing_lockfile_are_reported(packages: Packages) -> None:
    nested = f"{RECEPTION}/vendor/inner"
    packages.write(
        f"{nested}/processgrid.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: inner\n"
        "  version: 0.1.0\nspec: {}\n",
    )
    packages.remove(LOCKFILE)
    found = packages.findings()
    assert f"{DESCRIPTOR}#: {SHAPE} a package does not contain another package: {nested}" in found
    assert (
        f"{DESCRIPTOR}#/spec/dependencies: {SHAPE} a package with dependencies has the lockfile "
        "processgrid.lock"
    ) in found


def test_a_lockfile_that_pins_an_unknown_package_is_reported(packages: Packages) -> None:
    packages.write(
        LOCKFILE,
        packages.read(LOCKFILE).replace(
            "references:\n",
            "  lab-units:\n    version: 1.0.0\n    digest: sha256:" + "0" * 64 + "\nreferences:\n",
        ),
    )
    found = packages.findings()
    assert f"{LOCKFILE}#/packages/lab-units: {SHAPE} 'lab-units' is not a package of the " in (
        " ".join(found)
    ) or any(line.startswith(f"{LOCKFILE}#/packages/lab-units: {SHAPE}") for line in found)
    assert any(line.startswith(f"{LOCKFILE}#/packages/lab-units/version: {REF}") for line in found)


DATASET = f"{RECEPTION}/evals/classification.jsonl"


def test_a_dataset_is_checked_record_by_record(packages: Packages) -> None:
    lines = packages.read(DATASET).splitlines()
    broken = [lines[0], lines[0], '{"input": {}}', "not json", "", *lines[1:]]
    packages.write(DATASET, "\n".join(broken) + "\n")
    found = packages.findings()
    assert f"{DATASET}:2: {SHAPE} the record id 'routine-01' is also that of line 1" in found
    assert any(line.startswith(f"{DATASET}:3: {SCHEMA} PGS001") for line in found)
    assert any(line.startswith(f"{DATASET}:4: PGD002") for line in found)
    assert any(line.startswith(f"{DATASET}: {SHAPE}") for line in found)


def test_a_manifest_that_cannot_be_read_is_reported(packages: Packages) -> None:
    packages.write(REGISTER, "kind: [unclosed\n")
    found = packages.findings()
    assert any(line.startswith(f"{REGISTER}:") and "PGD003" in line for line in found)


def test_without_a_manifests_list_every_yaml_file_of_the_package_is_a_manifest(
    packages: Packages,
) -> None:
    descriptor = packages.read(f"{RECORDS}/processgrid.yaml")
    packages.write(f"{RECORDS}/stray.yaml", "apiVersion: processgrid/v1alpha1\nkind: Stray\n")
    assert descriptor.count("manifests") == 0
    found = packages.findings()
    # The new file is also content of the package, so the pinned digest no longer matches.
    assert [line for line in found if not line.startswith(LOCKFILE)] == [
        f"{RECORDS}/stray.yaml#: {SCHEMA} the kind 'Stray' is not a manifest kind, "
        "so no schema applies"
    ]
    assert [line.split(" the ")[0] for line in found if line.startswith(LOCKFILE)] == [
        f"{LOCKFILE}#/packages/lab-records/digest: {DIGEST}"
    ]


def test_without_the_diagnostics_table_packages_are_unevaluated(full_copy: Repo) -> None:
    report = run_check(full_copy.root)
    assert all(o.unevaluated is None for o in report.outcomes if o.kind == "package-file")
    (full_copy.root / "schemas/common/schema-diagnostics.json").unlink()
    report = run_check(full_copy.root)
    outcomes = [o for o in report.outcomes if o.kind == "package-file"]
    assert outcomes
    assert all(o.unevaluated is not None for o in outcomes)


def test_a_package_without_its_kind_in_the_index_is_reported(full_copy: Repo) -> None:
    index = full_copy.read("schemas/index.json")
    full_copy.write(
        "schemas/index.json", index.replace('  "policy": "schemas/policy.schema.json",\n', "")
    )
    found = package_findings(full_copy)
    assert f"{POLICY}: {SCHEMA} no schema is registered for 'policy' in the index" in found


# ------------------------------------------------------------- references between packages

LOCKED = "PGE013"
DIGEST = "PGE014"
ZERO = "sha256:" + "0" * 64
REGISTER_STEP = f"{PROCESS}#/spec/steps/register/uses"


def test_the_worked_lockfile_records_the_reference_into_its_dependency() -> None:
    lockfile = load_yaml((REPOSITORY_ROOT / LOCKFILE).read_text(encoding="utf-8"))
    assert isinstance(lockfile, dict)
    assert lockfile["references"] == [
        {
            "from": "sample-reception",
            "kind": "Skill",
            "reference": "register-request@^1",
            "package": "lab-records",
            "version": "1.0.0",
            "digest": lockfile_digest_of(REGISTER),
        }
    ]


def lockfile_digest_of(path: str) -> str:
    """Return the manifest digest of a manifest, computed apart from the checker."""
    manifest = load_yaml((REPOSITORY_ROOT / path).read_text(encoding="utf-8"))
    directory = (REPOSITORY_ROOT / path).parent
    files: dict[str, JsonValue] = {
        p: sha256((directory / p).read_bytes()) for p in sorted(referenced_files(manifest))
    }
    return sha256(canonical({"manifest": manifest, "files": files}).encode("utf-8"))


def test_a_name_the_dependency_does_not_export_does_not_resolve(packages: Packages) -> None:
    edit(packages, RECORDS_DESCRIPTOR, "  exports:\n    skills:\n      - register-request\n", "")
    found = packages.findings()
    assert (
        f"{REGISTER_STEP}: {REF} 'register-request@^1' names a manifest that the package "
        "'lab-records' does not export"
    ) in found
    # The lockfile now records a reference that no manifest makes.
    assert any(line.startswith(f"{LOCKFILE}#/references/0: {LOCKED} ") for line in found)


def test_a_dependency_of_a_dependency_is_not_visible(packages: Packages) -> None:
    edit(packages, DESCRIPTOR, "  dependencies:\n    lab-records: ^1.3\n", "")
    found = packages.findings()
    assert any(
        line.startswith(f"{REGISTER_STEP}: {REF} 'register-request@^1' resolves to no ")
        for line in found
    )


def test_a_missing_pin_is_reported(packages: Packages) -> None:
    text = packages.read(LOCKFILE)
    packages.write(LOCKFILE, text[: text.index("references:")] + "references: []\n")
    assert packages.findings() == [
        f"{LOCKFILE}#/references: {LOCKED} the lockfile does not record the reference "
        "'register-request@^1' of 'sample-reception', which resolves to Skill version 1.0.0 of "
        f"'lab-records' with the digest {lockfile_digest_of(REGISTER)}"
    ]


def test_a_fabricated_pin_is_reported(packages: Packages) -> None:
    packages.write(
        LOCKFILE,
        packages.read(LOCKFILE)
        + "  - from: sample-reception\n    kind: Skill\n    reference: absent@^1\n"
        f"    package: lab-records\n    version: 1.2.0\n    digest: {ZERO}\n",
    )
    assert packages.findings() == [
        f"{LOCKFILE}#/references/1: {LOCKED} no manifest of the graph makes the reference "
        "'absent@^1' to a Skill of another package from 'sample-reception'"
    ]


def zero_digest(text: str, after: str) -> str:
    """Replace the first digest that follows ``after`` with a digest of zeros."""
    start = text.index("digest: sha256:", text.index(after)) + len("digest: ")
    return text[:start] + ZERO + text[start + len(ZERO) :]


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        pytest.param(
            "  - from:",
            f"{LOCKFILE}#/references/0/digest: {DIGEST} the content of Skill 'register-request' "
            "version 1.0.0 has the digest sha256:",
            id="manifest",
        ),
        pytest.param(
            "  lab-records:",
            f"{LOCKFILE}#/packages/lab-records/digest: {DIGEST} the content of 'lab-records' has "
            "the digest sha256:",
            id="package",
        ),
    ],
)
def test_a_wrong_digest_is_reported(packages: Packages, after: str, expected: str) -> None:
    packages.write(LOCKFILE, zero_digest(packages.read(LOCKFILE), after))
    found = packages.findings()
    assert len(found) == 1, found
    assert found[0].startswith(expected), found
    assert found[0].endswith(f", not {ZERO}"), found


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        pytest.param(
            "    version: 1.0.0\n",
            "    version: 1.0.1\n",
            f"{LOCKFILE}#/references/0/version: {LOCKED} 'register-request@^1' of "
            "'sample-reception' resolves to version 1.0.0",
            id="wrong-version",
        ),
        pytest.param(
            "    package: lab-records\n",
            "    package: lab-units\n",
            f"{LOCKFILE}#/references/0/package: {LOCKED} 'register-request@^1' of "
            "'sample-reception' resolves into 'lab-records'",
            id="wrong-package",
        ),
        pytest.param(
            "    kind: Skill\n",
            "    kind: Agent\n",
            f"{LOCKFILE}#/references/0/kind: {LOCKED} 'register-request@^1' of "
            "'sample-reception' resolves to the kind Skill, not Agent",
            id="wrong-kind",
        ),
    ],
)
def test_a_wrong_pin_is_reported(packages: Packages, old: str, new: str, expected: str) -> None:
    edit(packages, LOCKFILE, old, new)
    found = packages.findings()
    assert len(found) == 1, found
    assert found[0].startswith(expected), found


def test_a_change_to_the_content_of_a_pinned_manifest_is_reported(packages: Packages) -> None:
    edit(packages, f"{RECORDS}/types/registration.schema.json", '"minItems": 1', '"minItems": 2')
    found = packages.findings()
    assert any(line.startswith(f"{LOCKFILE}#/references/0/digest: {DIGEST} ") for line in found)
    assert any(
        line.startswith(f"{LOCKFILE}#/packages/lab-records/digest: {DIGEST} ") for line in found
    )


def test_a_reference_recorded_twice_is_reported(packages: Packages) -> None:
    text = packages.read(LOCKFILE)
    entry = text[text.index("  - from:") :]
    packages.write(LOCKFILE, text + entry.replace("version: 1.0.0", "version: 1.0.1"))
    assert packages.findings() == [
        f"{LOCKFILE}#/references/1: {LOCKED} the reference 'register-request@^1' of "
        "'sample-reception' is also recorded at /references/0"
    ]


def test_a_name_visible_from_two_packages_is_ambiguous(packages: Packages) -> None:
    packages.write(f"{RECEPTION}/skills/register-request.yaml", packages.read(REGISTER))
    for path in ("types/registration.schema.json", "src/records.js"):
        packages.write(f"{RECEPTION}/{path}", packages.read(f"{RECORDS}/{path}"))
    found = packages.findings()
    assert (
        f"{REGISTER_STEP}: {REF} 'register-request@^1' is ambiguous: it is visible from "
        "lab-records, sample-reception"
    ) in found


def test_a_reference_made_by_a_dependency_is_recorded_too(packages: Packages) -> None:
    base = f"{PACKAGES}/reception-desk"
    packages.write(
        f"{base}/processgrid.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: reception-desk\n"
        "  version: 0.1.0\nspec:\n  dependencies:\n    sample-reception: ^1\n",
    )
    root = packages.repo.root / PACKAGES
    reception = package_digest(root / "sample-reception")
    records = package_digest(root / "lab-records")
    packages.write(
        f"{base}/processgrid.lock",
        "lockfileVersion: 1\npackage: reception-desk\npackages:\n  sample-reception:\n"
        f"    version: 1.0.0\n    digest: {reception}\n    dependencies:\n"
        f"      lab-records: 1.3.0\n  lab-records:\n    version: 1.3.0\n    digest: {records}\n"
        "references: []\n",
    )
    assert packages.findings() == [
        f"{base}/processgrid.lock#/references: {LOCKED} the lockfile does not record the "
        "reference 'register-request@^1' of 'sample-reception', which resolves to Skill version "
        f"1.0.0 of 'lab-records' with the digest {lockfile_digest_of(REGISTER)}"
    ]


def test_the_lockfile_of_a_package_has_a_canonical_form(repo: Repo) -> None:
    repo.write(LOCKFILE, (REPOSITORY_ROOT / LOCKFILE).read_text(encoding="utf-8"))
    assert [f.render() for f in run_format(repo.root, rewrite=False).sorted_findings()] == []
    repo.write(LOCKFILE, "lockfileVersion: 1\npackages:\n    lab-records: {}\nreferences: []  \n")
    found = [f.render() for f in run_format(repo.root, rewrite=True).sorted_findings()]
    # The trailing spaces are rewritten; the indentation is a finding to fix by hand.
    assert found == [
        f"{LOCKFILE}:3: PGF005 nested block is indented to column 5, expected column 3"
    ]
    assert repo.read(LOCKFILE).endswith("references: []\n")


# ------------------------------------------------------------- the code of the packages


def node(tmp_path: Path, modules: dict[str, str], script: str, data: JsonValue) -> JsonValue:
    """Run a script with Node.js beside copies of modules of the packages; return its output.

    Each module is copied under the name given, with the suffix ``.mjs`` that makes Node.js
    read it as an ECMAScript module. The script reads ``data`` as JSON on its standard input
    and writes its result as JSON on its standard output.
    """
    executable = shutil.which("node")
    if executable is None:
        pytest.fail("Node.js is needed to run the code of the worked packages: install node")
    for name, path in modules.items():
        shutil.copyfile(REPOSITORY_ROOT / path, tmp_path / f"{name}.mjs")
    (tmp_path / "script.mjs").write_text(script, encoding="utf-8")
    completed = subprocess.run(
        [executable, str(tmp_path / "script.mjs")],
        input=json.dumps(data, default=str),
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    return load_json(completed.stdout)


SCORE_ALL = """
import { matchCategory } from "./metrics.mjs";
let text = "";
for await (const chunk of process.stdin) text += chunk;
const scores = [];
for (const record of JSON.parse(text)) {
  const observation = {
    output: record.expected,
    path: [], toolCalls: [], latency: 1000,
    tokens: { input: 100, output: 20 }, cost: { amount: 1, currency: "EUR" },
  };
  scores.push((await matchCategory({ case: record, observation })).score);
}
process.stdout.write(JSON.stringify(scores));
"""


def test_the_deterministic_threshold_is_reached_by_an_ideal_classifier(tmp_path: Path) -> None:
    suite = load_yaml((REPOSITORY_ROOT / SUITE).read_text(encoding="utf-8"))
    assert isinstance(suite, dict)
    spec = members(suite["spec"])
    dataset = str(members(spec["dataset"])["file"])
    lines = (REPOSITORY_ROOT / SUITE).parent.joinpath(dataset).read_text(encoding="utf-8")
    records = [load_json(line) for line in lines.splitlines()]
    # Every metric scores every record: a deterministic one needs the expected output.
    assert all("expected" in members(record) for record in records)
    metric = members(members(spec["metrics"])["category-match"])
    assert metric["uses"] == "match-category@^1"
    scores = node(tmp_path, {"metrics": f"{RECEPTION}/src/metrics.js"}, SCORE_ALL, records)
    assert isinstance(scores, list)
    assert scores == [1] * len(records)
    assert metric.get("aggregate", "mean") == "mean"
    threshold = metric["threshold"]
    assert isinstance(threshold, Decimal)
    assert Decimal(sum(int(str(s)) for s in scores)) / len(scores) >= threshold


REGISTER_TWICE = """
import { registerRequest } from "./records.mjs";
let text = "";
for await (const chunk of process.stdin) text += chunk;
const input = JSON.parse(text);

// A fake of the records database: a table of requests with a unique idempotency key. The
// first reply of the database is lost once, after the insert has been committed.
const rows = [];
let loseReply = true;
const matches = (row, where) => Object.entries(where).every(([k, v]) => row[k] === v);
const lims = {
  async insertIfAbsent(table, key, row) {
    if (table !== "requests") throw new Error(`no table ${table}`);
    if (!rows.some((existing) => matches(existing, key))) {
      const number = `LR-2026-${String(rows.length + 1).padStart(5, "0")}`;
      rows.push({ ...row, ...key, number });
    }
    if (loseReply) {
      loseReply = false;
      throw new Error("connection reset");
    }
  },
  async select(table, where) {
    return rows.filter((row) => matches(row, where));
  },
};

const key = "run-5b2e9c/register#1";
const results = [];
for (const attempt of [1, 2, 3]) {
  try {
    results.push(await registerRequest(input, { lims }, { idempotencyKey: key, attempt }));
  } catch (error) {
    results.push({ error: error.message });
  }
}
const another = { idempotencyKey: "run-7d41aa/register#1", attempt: 1 };
const other = await registerRequest(input, { lims }, another);
process.stdout.write(JSON.stringify({ results, other, rows: rows.length }));
"""


def test_registering_a_request_again_returns_the_first_number(tmp_path: Path) -> None:
    registration: dict[str, JsonValue] = {
        "portalId": "R-000101",
        "submitter": "lab-requests@field.example",
        "sampleIds": ["S-100101"],
    }
    found = node(tmp_path, {"records": f"{RECORDS}/src/records.js"}, REGISTER_TWICE, registration)
    # The first delivery inserted, and its reply was lost; the second and the third deliveries
    # of the same invocation return the number of that one record and insert nothing.
    assert found == {
        "results": [
            {"error": "connection reset"},
            {"requestNumber": "LR-2026-00001"},
            {"requestNumber": "LR-2026-00001"},
        ],
        "other": {"requestNumber": "LR-2026-00002"},
        "rows": 2,
    }
