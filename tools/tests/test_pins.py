"""The pins of the decide cases, computed from the manifests each case gives.

The tests check the module that computes the pins against the worked examples of the
digest rule, show that a change to a manifest alone is found, and hold every decide case
of the suite to its manifests: the pins, and the static structure of the processes, which
a decide case may assume valid.
"""

import copy
import posixpath
from pathlib import Path

import pytest

from pgspec.cli import main
from pgspec.conformance import schema_of
from pgspec.diagnostics import DiagnosticTable, load_table
from pgspec.documents import JsonValue, load_yaml
from pgspec.findings import Code
from pgspec.pins import check_case, manifest_digest, rewrite_case, rewrite_pins
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet, load_schemas

from .conftest import REPOSITORY_ROOT, Repo
from .test_versioning import blocks

DECIDE = REPOSITORY_ROOT / "conformance" / "cases" / "decide"
CASES = sorted(DECIDE.glob("*.yaml"))
APPROVAL = DECIDE / "decide-agent-approval-granted-calls-the-tool.yaml"
CHILDREN = DECIDE / "decide-subprocess-children-resolve-a-private-name-apart.yaml"
CHILD = DECIDE / "decide-subprocess-child-uses-the-resolution-of-its-package.yaml"
# The kinds of steps that wait or work outside the graph (docs/validation.md, PGV034).
WAITING_KINDS = {"skill", "agent", "subprocess", "wait", "human"}

type Json = dict[str, JsonValue]


def read(path: Path) -> Json:
    case = load_yaml(path.read_text(encoding="utf-8"))
    assert isinstance(case, dict)
    return case


def at(value: JsonValue, *path: str | int) -> JsonValue:
    for part in path:
        if isinstance(value, dict):
            value = value[str(part)]
        else:
            assert isinstance(value, list)
            value = value[int(part)]
    return value


def codes(case: Json) -> list[tuple[str, str | None]]:
    return sorted((f.code.value, f.pointer) for f in check_case("case.yaml", case))


# --- The digest rule ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("example", "location"),
    [
        (1, "processes/check-sample-mass.yaml"),
        (2, "processes/check-sample-mass.yaml"),
        (3, "skills/tare-balance.yaml"),
    ],
)
def test_the_digest_is_that_of_the_worked_examples(example: int, location: str) -> None:
    marked = blocks()
    manifest = load_yaml(marked[(example, "manifest")][1])
    base = posixpath.dirname(location)
    files: Json = {
        posixpath.normpath(posixpath.join(base, path)): body
        for (number, part), (path, body) in marked.items()
        if number == example and part.startswith("file ") and path is not None
    }
    digest = manifest_digest(location, manifest, files)
    assert digest == marked[(example, "digest")][1].strip()


def test_a_file_the_case_does_not_give_has_no_digest() -> None:
    case = read(APPROVAL)
    manifest = at(case, "given", "manifests", "processes/sample-analysis.yaml")
    assert isinstance(manifest, dict)
    spec = manifest["spec"]
    assert isinstance(spec, dict)
    spec["output"] = {"$ref": "types/report.schema.json"}
    found = codes(case)
    assert ("PGC008", "/given/manifests/processes/sample-analysis.yaml") in found
    given = at(case, "given")
    assert isinstance(given, dict)
    given["files"] = {"processes/types/report.schema.json": '{"type": "object"}\n'}
    assert ("PGC008", "/given/manifests/processes/sample-analysis.yaml") not in codes(case)


# --- Every case of the suite ---------------------------------------------------------------


def test_there_are_decide_cases() -> None:
    assert len(CASES) > 80


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_every_pin_of_a_decide_case_is_what_its_manifests_give(path: Path) -> None:
    case = read(path)
    assert [f.render() for f in check_case(path.name, case)] == []


def _cycles_without_wait(graph: JsonValue) -> list[list[str]]:
    """Return the cycles of one graph, and of its sub-graphs, on which no step waits."""
    steps = graph.get("steps") if isinstance(graph, dict) else None
    if not isinstance(steps, dict):
        return []
    found: list[list[str]] = []
    edges: dict[str, list[str]] = {}
    for identifier, step in steps.items():
        assert isinstance(step, dict)
        targets = [step.get("next"), step.get("default"), step.get("onError")]
        cases = step.get("cases")
        for case in cases if isinstance(cases, list) else []:
            if isinstance(case, dict):
                targets.append(case.get("next"))
        edges[identifier] = [str(t) for t in targets if isinstance(t, str)]
        if step.get("kind") == "map":
            found += _cycles_without_wait(step.get("body"))
        branches = step.get("branches")
        if isinstance(branches, dict):
            for branch in branches.values():
                found += _cycles_without_wait(branch)
    idle = {
        name
        for name, step in steps.items()
        if isinstance(step, dict) and step.get("kind") not in WAITING_KINDS
    }

    def walk(path: list[str]) -> None:
        for target in edges.get(path[-1], []):
            if target == path[0]:
                found.append(list(path))
            elif target in idle and target not in path and target > path[0]:
                walk([*path, target])

    for start in sorted(idle):
        walk([start])
    return found


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_no_process_of_a_decide_case_has_a_loop_in_which_nothing_waits(path: Path) -> None:
    manifests = at(read(path), "given", "manifests")
    assert isinstance(manifests, dict)
    for manifest in manifests.values():
        if isinstance(manifest, dict) and manifest.get("kind") == "Process":
            assert _cycles_without_wait(manifest.get("spec")) == []


def test_the_loop_check_finds_a_loop_of_set_and_branch_steps() -> None:
    graph: JsonValue = {
        "steps": {
            "bump": {"kind": "set", "next": "again"},
            "again": {"kind": "branch", "cases": [{"next": "bump"}], "default": "done"},
            "done": {"kind": "end"},
        }
    }
    assert _cycles_without_wait(graph) == [["again", "bump"]]


@pytest.fixture(scope="module")
def schemas_and_table() -> tuple[SchemaSet, DiagnosticTable]:
    schemas, _, _ = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    return schemas, load_table(REPOSITORY_ROOT)


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_every_manifest_of_a_decide_case_is_valid_against_its_schema(
    path: Path,
    schemas_and_table: tuple[SchemaSet, DiagnosticTable],
) -> None:
    schemas, table = schemas_and_table
    manifests = at(read(path), "given", "manifests")
    assert isinstance(manifests, dict)
    for key, manifest in manifests.items():
        reported = schemas.diagnose(schema_of(manifest), manifest, table)
        assert reported == [], f"{key}: {reported}"


# --- What the check finds --------------------------------------------------------------------


def test_a_changed_process_body_alone_fails_the_check() -> None:
    case = read(APPROVAL)
    steps = at(case, "given", "manifests", "processes/sample-analysis.yaml", "spec", "steps")
    assert isinstance(steps, dict)
    first = next(iter(steps.values()))
    assert isinstance(first, dict)
    first["description"] = "A step that a later edit changed."
    assert ("PGC008", "/given/history/0/process") in codes(case)


def test_a_changed_body_of_a_pinned_skill_fails_the_check() -> None:
    case = read(APPROVAL)
    spec = at(case, "given", "manifests", "skills/notify-submitter.yaml", "spec")
    assert isinstance(spec, dict)
    spec["description"] = "Sends a message, differently."
    found = codes(case)
    assert any(
        code == "PGC008" and (pointer or "").startswith("/given/history/0/pins/")
        for code, pointer in found
    )


def test_a_command_that_uses_another_pin_fails_the_check() -> None:
    case = read(CHILDREN)
    commands = at(case, "expect", "commands")
    assert isinstance(commands, list)
    soil = at(case, "given", "history", 1, "uses")
    water = commands[1]
    assert isinstance(water, dict)
    water["uses"] = copy.deepcopy(soil)
    assert codes(case) == [("PGC009", "/expect/commands/1/uses")]


def test_resolutions_of_one_reference_are_told_apart_by_the_package_that_wrote_it() -> None:
    case = read(CHILDREN)
    pins = at(case, "given", "history", 0, "pins")
    assert isinstance(pins, list)
    normalise = [
        pin for pin in pins if isinstance(pin, dict) and pin["reference"] == "normalise@^1"
    ]
    assert sorted((str(p["from"]), str(p["version"])) for p in normalise) == [
        ("lab-soil", "1.1.0"),
        ("lab-water", "1.2.0"),
    ]
    for pin in normalise:
        pin["from"] = "lab-water" if pin["from"] == "lab-soil" else "lab-soil"
    assert {code for code, _ in codes(case)} == {"PGC008"}


def test_a_child_whose_pin_is_that_of_the_other_package_fails_the_check() -> None:
    case = read(CHILD)
    pin = at(case, "expect", "commands", 0, "uses")
    assert isinstance(pin, dict)
    pin["package"] = "lab-soil"
    pin["version"] = "1.1.0"
    assert codes(case) == [("PGC009", "/expect/commands/0/uses")]


def test_a_resolution_that_the_run_does_not_reach_fails_the_check() -> None:
    case = read(CHILD)
    pins = at(case, "given", "history", 0, "pins")
    assert isinstance(pins, list)
    extra = copy.deepcopy(pins[0])
    assert isinstance(extra, dict)
    extra["from"] = "lab-soil"
    pins.append(extra)
    assert codes(case) == [("PGC008", "/given/history/0/pins/1")]


def test_packages_that_do_not_partition_the_manifests_fail_the_check() -> None:
    case = read(CHILD)
    packages = at(case, "given", "packages")
    assert isinstance(packages, dict)
    soil = packages["lab-soil"]
    assert isinstance(soil, list)
    soil.append("lab-water/skills/normalise.yaml")
    soil.append("lab-soil/skills/missing.yaml")
    packages["lab-water"] = ["lab-water/skills/normalise.yaml"]
    found = {code for code, _ in codes(case)}
    assert Code.CASE_PACKAGES_INVALID.value in found


# --- Rewriting ---------------------------------------------------------------------------


def test_the_rewrite_gives_pins_that_pass_the_check() -> None:
    case = read(CHILDREN)
    spec = at(case, "given", "manifests", "lab-water/skills/normalise.yaml", "spec")
    assert isinstance(spec, dict)
    spec["description"] = "Normalises a reading of a water sample, now to 20 degrees."
    assert codes(case) != []
    assert codes(rewrite_case(case)) == []


def test_the_rewrite_keeps_the_version_a_run_pinned() -> None:
    path = DECIDE / "decide-run-start-uses-the-pinned-version.yaml"
    case = read(path)
    before = at(case, "given", "history", 0, "pins", 0, "version")
    assert (
        at(rewrite_case(copy.deepcopy(case)), "given", "history", 0, "pins", 0, "version") == before
    )


def test_the_rewrite_writes_only_a_case_whose_pins_change(tmp_path: Path) -> None:
    target = tmp_path / "conformance" / "cases" / "decide"
    target.mkdir(parents=True)
    for source in (APPROVAL, CHILD):
        (target / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    changed_path = target / CHILD.name
    text = changed_path.read_text(encoding="utf-8")
    changed_path.write_text(
        text.replace(
            "module: lab_water.normalise\n",
            "module: lab_water.intake\n",
        ),
        encoding="utf-8",
    )
    files = [f"conformance/cases/decide/{name}" for name in (APPROVAL.name, CHILD.name)]
    assert rewrite_pins(tmp_path, files, write=False) == [files[1]]
    assert rewrite_pins(tmp_path, files, write=True) == [files[1]]
    assert (target / APPROVAL.name).read_text(encoding="utf-8") == APPROVAL.read_text(
        encoding="utf-8"
    )
    assert rewrite_pins(tmp_path, files, write=False) == []
    assert check_case(files[1], read(changed_path)) == []


def test_pgspec_pins_reports_with_check_and_rewrites_without(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    path = f"conformance/cases/decide/{CHILD.name}"
    text = CHILD.read_text(encoding="utf-8")
    repo.write(
        path,
        text.replace(
            "module: lab_water.normalise\n",
            "module: lab_water.intake\n",
        ),
    )
    assert main(["--root", str(repo.root), "pins", "--check"]) == 1
    assert capsys.readouterr().out == f"differs {path}\npgspec pins: 1 cases with other pins\n"
    assert main(["--root", str(repo.root), "pins"]) == 0
    assert capsys.readouterr().out == f"rewrote {path}\npgspec pins: 1 cases with other pins\n"
    assert main(["--root", str(repo.root), "pins", "--check"]) == 0
    finding = Code.CASE_PIN_MISMATCH.value
    repo.write(
        path,
        text.replace(
            "module: lab_water.normalise\n",
            "module: lab_water.intake\n",
        ),
    )
    assert any(finding in line for line in repo.codes())
