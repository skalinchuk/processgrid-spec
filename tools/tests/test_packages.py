"""Packages: the worked example passes, and every kind of broken reference is reported.

The negative cases copy the worked example of this repository into a temporary repository
together with the schemas, break one thing and expect the finding for exactly that thing.
"""

import shutil

import pytest

from pgspec.check import run_check
from pgspec.documents import JsonValue, load_yaml

from .conftest import REPOSITORY_ROOT, Repo

PACKAGES = "examples/packages"
RECEPTION = f"{PACKAGES}/sample-reception"
RECORDS = f"{PACKAGES}/lab-records"


@pytest.fixture
def packages(repo: Repo) -> Repo:
    """Return a repository with the schemas, the profile and the packages of this one."""
    for directory in ("schemas", PACKAGES):
        shutil.copytree(REPOSITORY_ROOT / directory, repo.root / directory)
    profile = "profiles/json-schema-profile.schema.json"
    (repo.root / "profiles").mkdir()
    shutil.copyfile(REPOSITORY_ROOT / profile, repo.root / profile)
    return repo


def edit(repo: Repo, path: str, old: str, new: str) -> None:
    """Replace the one occurrence of ``old`` in a file."""
    text = repo.read(path)
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    repo.write(path, text.replace(old, new))


def package_findings(repo: Repo) -> list[str]:
    """Return the rendered findings about the packages."""
    return [
        f.render() for f in run_check(repo.root).sorted_findings() if f.path.startswith(PACKAGES)
    ]


def test_the_worked_packages_pass_in_this_repository() -> None:
    report = run_check(REPOSITORY_ROOT)
    assert [f.render() for f in report.sorted_findings() if f.path.startswith(PACKAGES)] == []
    checked = {o.path for o in report.outcomes if o.kind == "package-file"}
    assert f"{RECEPTION}/processgrid.yaml" in checked
    assert f"{RECEPTION}/processgrid.lock" in checked
    assert f"{RECORDS}/processgrid.yaml" in checked
    assert all(o.unevaluated is None for o in report.outcomes if o.kind == "package-file")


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


def test_a_copy_of_the_worked_packages_passes(packages: Repo) -> None:
    assert package_findings(packages) == []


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
REGISTER = f"{RECEPTION}/skills/register-request.yaml"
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
        "src/reception.js:registerRequest",
        "src/intake.js:registerRequest",
        f"{REGISTER}#/spec/implementation/entrypoint: {REF}",
        id="entrypoint-module-missing",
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
        "version: 1.2.0",
        "version: 1.2.1",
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
        "digest: sha256:",
        "digest: md5:",
        f"{LOCKFILE}#/packages/lab-records/digest: {SCHEMA}",
        id="lockfile-violates-its-schema",
    ),
    pytest.param(
        DESCRIPTOR,
        "lab-records: ^1.2",
        "lab-records: ^1.3",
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
    packages: Repo, path: str, old: str, new: str, expected: str
) -> None:
    edit(packages, path, old, new)
    found = package_findings(packages)
    assert any(line.startswith(expected + " ") for line in found), found


def test_a_dangling_reference_in_a_new_package_is_the_only_finding(packages: Repo) -> None:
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
    assert package_findings(packages) == [
        f"{base}/tare.yaml#/spec/output/$ref: {REF} the schema file "
        "'types/tare.schema.json' does not exist",
        f"{base}/tare.yaml#/spec/steps/tare/uses: {REF} 'tare-balance@^1' resolves to no Agent "
        "or Process or Skill of the package",
    ]


def test_an_ambiguous_reference_and_a_local_definition_are_reported(packages: Repo) -> None:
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
        "    runtime: python\n    entrypoint: bench.tare:tare\n",
    )
    assert package_findings(packages) == [
        f"{base}/agent.yaml#/spec/output/$ref: {REF} '#/$defs/Missing' names no definition of "
        "its schema",
        f"{base}/agent.yaml#/spec/skills/0: {REF} 'tare@^1' is ambiguous: it matches a Agent, "
        "Skill",
    ]


def test_a_package_inside_a_package_and_a_missing_lockfile_are_reported(packages: Repo) -> None:
    nested = f"{RECEPTION}/vendor/inner"
    packages.write(
        f"{nested}/processgrid.yaml",
        "apiVersion: processgrid/v1alpha1\nkind: Package\nmetadata:\n  name: inner\n"
        "  version: 0.1.0\nspec: {}\n",
    )
    (packages.root / LOCKFILE).unlink()
    found = package_findings(packages)
    assert f"{DESCRIPTOR}#: {SHAPE} a package does not contain another package: {nested}" in found
    assert (
        f"{DESCRIPTOR}#/spec/dependencies: {SHAPE} a package with dependencies has the lockfile "
        "processgrid.lock"
    ) in found


def test_a_lockfile_that_pins_an_unknown_package_is_reported(packages: Repo) -> None:
    packages.write(
        LOCKFILE,
        packages.read(LOCKFILE).replace(
            "references: []",
            "  lab-units:\n    version: 1.0.0\n    digest: sha256:" + "0" * 64 + "\nreferences: []",
        ),
    )
    found = package_findings(packages)
    assert f"{LOCKFILE}#/packages/lab-units: {SHAPE} 'lab-units' is not a package of the " in (
        " ".join(found)
    ) or any(line.startswith(f"{LOCKFILE}#/packages/lab-units: {SHAPE}") for line in found)
    assert any(line.startswith(f"{LOCKFILE}#/packages/lab-units/version: {REF}") for line in found)


DATASET = f"{RECEPTION}/evals/classification.jsonl"


def test_a_dataset_is_checked_record_by_record(packages: Repo) -> None:
    lines = packages.read(DATASET).splitlines()
    broken = [lines[0], lines[0], '{"input": {}}', "not json", "", *lines[1:]]
    packages.write(DATASET, "\n".join(broken) + "\n")
    found = package_findings(packages)
    assert f"{DATASET}:2: {SHAPE} the record id 'routine-01' is also that of line 1" in found
    assert any(line.startswith(f"{DATASET}:3: {SCHEMA} PGS001") for line in found)
    assert any(line.startswith(f"{DATASET}:4: PGD002") for line in found)
    assert any(line.startswith(f"{DATASET}: {SHAPE}") for line in found)


def test_a_manifest_that_cannot_be_read_is_reported(packages: Repo) -> None:
    packages.write(REGISTER, "kind: [unclosed\n")
    found = package_findings(packages)
    assert any(line.startswith(f"{REGISTER}:") and "PGD003" in line for line in found)


def test_without_a_manifests_list_every_yaml_file_of_the_package_is_a_manifest(
    packages: Repo,
) -> None:
    descriptor = packages.read(f"{RECORDS}/processgrid.yaml")
    packages.write(f"{RECORDS}/stray.yaml", "apiVersion: processgrid/v1alpha1\nkind: Stray\n")
    assert descriptor.count("manifests") == 0
    found = package_findings(packages)
    assert found == [
        f"{RECORDS}/stray.yaml#: {SCHEMA} the kind 'Stray' is not a manifest kind, "
        "so no schema applies"
    ]


def test_without_the_diagnostics_table_packages_are_unevaluated(packages: Repo) -> None:
    report = run_check(packages.root)
    assert all(o.unevaluated is None for o in report.outcomes if o.kind == "package-file")
    (packages.root / "schemas/common/schema-diagnostics.json").unlink()
    report = run_check(packages.root)
    outcomes = [o for o in report.outcomes if o.kind == "package-file"]
    assert outcomes
    assert all(o.unevaluated is not None for o in outcomes)


def test_a_package_without_its_kind_in_the_index_is_reported(packages: Repo) -> None:
    index = packages.read("schemas/index.json")
    packages.write(
        "schemas/index.json", index.replace('  "policy": "schemas/policy.schema.json",\n', "")
    )
    found = package_findings(packages)
    assert f"{POLICY}: {SCHEMA} no schema is registered for 'policy' in the index" in found
