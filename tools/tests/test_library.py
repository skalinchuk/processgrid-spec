"""The standard library under library/: checked as a package, and complete as it says.

The package check of the worked packages applies to the library too; every kind of finding
it reports is seeded once into a copy of the library, which has none of them. The rest
checks what the library promises: eight deterministic metrics computed by the adapter of the
package, five judges, and a calibration suite for each judge over at least 20 hand-labelled
records whose labels span three bands.
"""

import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from pgspec.check import Report, run_check
from pgspec.config import LIBRARY_ROOT
from pgspec.diagnostics import load_table
from pgspec.documents import JsonValue, load_document
from pgspec.examples import load_index
from pgspec.packages import check_packages
from pgspec.repo import list_files
from pgspec.schemas import load_schemas

from .conftest import REPOSITORY_ROOT, Repo

type Json = dict[str, JsonValue]

STD = f"{LIBRARY_ROOT}/std"
METRICS = (
    "exact-match",
    "fuzzy-match",
    "schema-validity",
    "tool-correctness",
    "path-match",
    "latency",
    "tokens",
    "cost",
)
JUDGES = ("answer-relevancy", "faithfulness", "rubric", "hallucination", "tone")
BANDS = (("high", Decimal("0.7")), ("medium", Decimal("0.4")), ("low", Decimal(0)))


def manifest(path: str) -> Json:
    document = load_document(REPOSITORY_ROOT / path)
    assert isinstance(document, dict)
    return document


def obj(value: JsonValue) -> Json:
    assert isinstance(value, dict)
    return value


def band(label: Decimal) -> str:
    return next(name for name, lowest in BANDS if label >= lowest)


def library_findings(root: Path) -> list[str]:
    """Return the rendered findings of the package check about the library at ``root``."""
    schemas, _findings, _count = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    index, _ = load_index(REPOSITORY_ROOT, schemas)
    outcomes = check_packages(root, list_files(root), schemas, index, load_table(REPOSITORY_ROOT))
    report = Report(findings=[f for o in outcomes for f in o.findings])
    return [f.render() for f in report.sorted_findings() if f.path.startswith(LIBRARY_ROOT)]


@pytest.fixture
def library(repo: Repo) -> Repo:
    """Return a repository with a copy of the library of this one."""
    shutil.copytree(REPOSITORY_ROOT / LIBRARY_ROOT, repo.root / LIBRARY_ROOT)
    return repo


def edit(repo: Repo, path: str, old: str, new: str) -> None:
    text = repo.read(path)
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    repo.write(path, text.replace(old, new))


# --------------------------------------------------------------------------- the check


def test_the_library_passes_and_is_counted(repository_report: Report) -> None:
    library = [f.render() for f in repository_report.findings if f.path.startswith(LIBRARY_ROOT)]
    assert library == []
    # The descriptor, eight metrics, five judges, five processes and five suites.
    assert repository_report.library_files() == 24
    assert ", 24 library files" in repository_report.summary()


def test_a_copy_of_the_library_passes(library: Repo) -> None:
    assert library_findings(library.root) == []


def test_a_repository_without_the_library_counts_no_library_file(repo: Repo) -> None:
    assert ", 0 library files" in run_check(repo.root).summary()


def test_a_metric_that_violates_its_schema_is_reported(library: Repo) -> None:
    path = f"{STD}/skills/latency.yaml"
    edit(library, path, "  effects: []\n", "  effects: none\n")
    assert library_findings(library.root) == [
        f"{path}#/spec/effects: PGE010 PGS002 'none' is not of type 'array'"
    ]


def test_a_reference_to_a_metric_outside_its_range_is_reported(library: Repo) -> None:
    path = f"{STD}/evals/tone-calibration.yaml"
    edit(library, path, "uses: exact-match@^0.1", "uses: exact-match@^1")
    found = library_findings(library.root)
    assert len(found) == 1
    assert found[0].startswith(f"{path}#/spec/metrics/band-agreement/uses: PGE011 ")


def test_a_missing_prompt_and_a_missing_definition_are_reported(library: Repo) -> None:
    (library.root / STD / "prompts/rubric.md").unlink()
    edit(library, f"{STD}/judges/tone.yaml", "#/$defs/ToneInput", "#/$defs/NoSuchInput")
    found = library_findings(library.root)
    assert len(found) == 2
    template = f"{STD}/judges/rubric.yaml#/spec/implementation/template/file"
    assert found[0].startswith(f"{template}: PGE011 the file '../prompts/rubric.md' does not exist")
    assert found[1].startswith(f"{STD}/judges/tone.yaml#/spec/input/$ref: PGE011 ")


def test_a_calibration_record_is_checked_line_by_line(library: Repo) -> None:
    path = f"{STD}/calibration/faithfulness.jsonl"
    lines = library.read(path).splitlines()
    library.write(path, "\n".join([lines[0], lines[0], '{"input": {}}', *lines[1:]]) + "\n")
    found = library_findings(library.root)
    assert any(line.startswith(f"{path}:2: PGE012 ") for line in found)
    assert any(line.startswith(f"{path}:3: PGE010 PGS001") for line in found)


def test_an_export_of_no_manifest_is_reported(library: Repo) -> None:
    (library.root / STD / "skills/cost.yaml").unlink()
    found = library_findings(library.root)
    assert len(found) == 1
    assert found[0].startswith(f"{STD}/processgrid.yaml#/spec/exports/skills/7: PGE011")


# --------------------------------------------------------------------------- the content


def test_the_package_is_std_at_its_own_version() -> None:
    descriptor = manifest(f"{STD}/processgrid.yaml")
    assert obj(descriptor["metadata"])["name"] == "std"
    assert obj(descriptor["metadata"])["version"] == "0.1.0"
    readme = (REPOSITORY_ROOT / LIBRARY_ROOT / "README.md").read_text(encoding="utf-8")
    assert "`std` **0.1.0**" in readme
    exported = obj(obj(descriptor["spec"])["exports"])["skills"]
    assert exported == [*METRICS, *JUDGES]


def test_eight_metrics_are_computed_by_the_adapter_by_their_definitions() -> None:
    definitions = (REPOSITORY_ROOT / STD / "metrics.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## `([a-z-]+)`$", definitions, flags=re.MULTILINE)
    assert tuple(headings) == METRICS
    descriptor = manifest(f"{STD}/processgrid.yaml")
    adapter = obj(obj(obj(descriptor["spec"])["adapters"])["std/metric"])
    enum = obj(obj(obj(adapter["configuration"])["properties"])["metric"])["enum"]
    assert enum == list(METRICS)
    skills = sorted(p.stem for p in (REPOSITORY_ROOT / STD / "skills").glob("*.yaml"))
    assert skills == sorted(METRICS)
    for name in METRICS:
        spec = obj(manifest(f"{STD}/skills/{name}.yaml")["spec"])
        implementation = obj(spec["implementation"])
        assert spec["effects"] == []
        assert implementation["adapter"] == "std/metric"
        assert implementation["configuration"] == {"metric": name}
        assert implementation["endpoint"] == (
            f"https://processgrid.ai/spec/library/std/metrics.md#{name}"
        )
        assert obj(spec["output"])["required"] == ["score"]


def test_five_judges_are_prompt_skills_with_a_verdict() -> None:
    judges = sorted(p.stem for p in (REPOSITORY_ROOT / STD / "judges").glob("*.yaml"))
    assert judges == sorted(JUDGES)
    for name in JUDGES:
        spec = obj(manifest(f"{STD}/judges/{name}.yaml")["spec"])
        implementation = obj(spec["implementation"])
        assert implementation["kind"] == "prompt"
        assert spec["effects"] == ["model.invoke"]
        assert spec["output"] == {"$ref": "../types/judges.schema.json#/$defs/Verdict"}
        prompt = (REPOSITORY_ROOT / STD / "prompts" / f"{name}.md").read_text(encoding="utf-8")
        placeholders = set(re.findall(r"\{\{ ?([a-z][a-zA-Z0-9]*) ?\}\}", prompt))
        assert placeholders == set(obj(implementation["variables"]))


@pytest.mark.parametrize("name", JUDGES)
def test_each_judge_has_a_calibration_over_twenty_labels_in_three_bands(name: str) -> None:
    suite = obj(manifest(f"{STD}/evals/{name}-calibration.yaml")["spec"])
    assert suite["target"] == {"kind": "process", "uses": f"calibrate-{name}@^0.1"}
    process = obj(manifest(f"{STD}/calibration/{name}.yaml")["spec"])
    assert obj(obj(process["steps"])["judge"])["uses"] == f"{name}@^0.1"
    metric = obj(obj(suite["metrics"])["band-agreement"])
    assert metric["uses"] == "exact-match@^0.1"
    dataset = REPOSITORY_ROOT / STD / "calibration" / f"{name}.jsonl"
    records = [
        json.loads(line, parse_float=Decimal)
        for line in dataset.read_text(encoding="utf-8").splitlines()
    ]
    assert len(records) >= 20
    bands: set[str] = set()
    for record in records:
        label = Decimal(record["metadata"]["label"])
        assert 0 <= label <= 1
        assert record["expected"] == {"band": band(label)}, record["id"]
        bands.add(band(label))
    assert bands == {"low", "medium", "high"}
