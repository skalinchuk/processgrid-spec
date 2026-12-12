"""Conformance cases: (c) cases."""

import pytest

from pgspec.check import Report
from pgspec.cli import main

from .conftest import Repo

CASE_SCHEMA = "conformance/case.schema.json"
CASE_BODY: dict[str, object] = {
    "type": "object",
    "required": ["name", "expect"],
    "properties": {"name": {"type": "string"}, "expect": {"enum": ["pass", "fail"]}},
}


MISSING = "cannot be checked: conformance/case.schema.json is missing"


def test_cases_without_a_case_schema_are_findings_and_are_counted(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.diagnostics_table()
    repo.write("conformance/core/a.yaml", "anything: goes\n")
    repo.write("conformance/core/b.json", "{}\n")
    report = repo.check()
    assert [f.render() for f in report.sorted_findings()] == [
        f"conformance/core/a.yaml: PGC001 {MISSING}",
        f"conformance/core/b.json: PGC001 {MISSING}",
    ]
    assert report.count("case") == 2
    assert [(r["verdict"], r["reason"]) for r in report.records()] == [
        ("unevaluated", "conformance/case.schema.json is missing")
    ] * 2
    assert main(["--root", str(repo.root), "check"]) == 1
    assert (
        capsys.readouterr()
        .out.splitlines()[-1]
        .startswith(
            "pgspec check: 2 findings; 0 schemas, 0 valid examples, 0 invalid examples, 2 cases, "
        )
    )


def test_conformance_tree_without_cases_needs_no_case_schema(repo: Repo) -> None:
    repo.write("conformance/README.md", "notes\n")
    repo.write("conformance/results/run.json", '{\n  "not": "a case"\n}\n')
    repo.schema("conformance/other.schema.json", {"type": "object"})
    report = repo.check()
    assert report.sorted_findings() == []
    assert report.count("case") == 0


def test_cases_matching_the_case_schema_pass(repo: Repo) -> None:
    repo.schema(CASE_SCHEMA, CASE_BODY)
    repo.diagnostics_table()
    repo.write("conformance/core/a.yaml", "name: a\nexpect: pass\n")
    repo.write("conformance/core/deep/b.yml", "name: b\nexpect: fail\n")
    repo.write_json("conformance/c.json", {"name": "c", "expect": "pass"})
    repo.write("conformance/README.md", "notes\n")
    repo.write("conformance/results/run.json", '{\n  "not": "a case"\n}\n')
    repo.write("conformance/core/results/run.yaml", "not: a case\n")
    repo.schema("conformance/other.schema.json", {"type": "object"})
    report = repo.check()
    assert report.sorted_findings() == []
    assert report.count("case") == 3
    assert report.schemas == 2


def test_case_violating_the_case_schema_is_a_finding(repo: Repo) -> None:
    repo.schema(CASE_SCHEMA, CASE_BODY)
    repo.diagnostics_table()
    repo.write("conformance/core/a.yaml", "name: 7\nexpect: maybe\n")
    repo.write("conformance/core/b.yaml", "expect: pass\n")
    report = repo.check()
    assert [f.render() for f in report.sorted_findings()] == [
        "conformance/core/a.yaml#/expect: PGC001 PGS003 'maybe' is not one of ['pass', 'fail']",
        "conformance/core/a.yaml#/name: PGC001 PGS002 7 is not of type 'string'",
        "conformance/core/b.yaml#: PGC001 PGS001 'name' is a required property",
    ]
    records = {record["path"]: record["verdict"] for record in report.records()}
    assert records == {"conformance/core/a.yaml": "fail", "conformance/core/b.yaml": "fail"}


def test_case_file_named_results_is_still_a_case(repo: Repo) -> None:
    repo.schema(CASE_SCHEMA, CASE_BODY)
    repo.diagnostics_table()
    repo.write("conformance/core/results.yaml", "name: 1\nexpect: pass\n")
    assert [f.code.value for f in repo.check().sorted_findings()] == ["PGC001"]


def test_cases_cannot_be_checked_against_an_invalid_case_schema(repo: Repo) -> None:
    repo.schema(CASE_SCHEMA, {"type": 12})
    repo.diagnostics_table()
    repo.write("conformance/core/a.yaml", "name: a\nexpect: pass\n")
    assert [line.split(" ")[0:2] for line in repo.codes()] == [
        ["conformance/case.schema.json#/type:", "PGM001"],
        ["conformance/core/a.yaml:", "PGC001"],
    ]


def test_cases_without_the_diagnostics_table_are_a_finding(repo: Repo) -> None:
    repo.schema(CASE_SCHEMA, CASE_BODY)
    repo.write("conformance/core/a.yaml", "name: a\nexpect: pass\n")
    assert repo.codes() == [
        "schemas/common/schema-diagnostics.json#: PGT002 the diagnostics table is missing"
    ]


OPEN_CASE: dict[str, object] = {"type": "object", "required": ["id", "type"]}


def case(identifier: str, kind: str = "validation", extra: str = "") -> str:
    return f"id: {identifier}\ntype: {kind}\n{extra}"


def suite(repo: Repo) -> Repo:
    repo.schema(CASE_SCHEMA, OPEN_CASE)
    repo.diagnostics_table()
    return repo


def test_two_cases_with_one_id_are_findings_naming_each_other(repo: Repo) -> None:
    suite(repo)
    repo.write("conformance/cases/validation/validation-a.yaml", case("validation-a"))
    repo.write("conformance/selftest/validation/copy.yaml", case("validation-a"))
    repo.write("conformance/selftest/other/third.json", '{\n  "id": "validation-a"\n}\n')
    repo.write("conformance/cases/validation/validation-b.yaml", case("validation-b"))
    report = repo.check()
    assert [f.render() for f in report.sorted_findings()] == [
        "conformance/cases/validation/validation-a.yaml#/id: PGC002 case id 'validation-a' is "
        "also the id of conformance/selftest/other/third.json, "
        "conformance/selftest/validation/copy.yaml",
        "conformance/selftest/other/third.json#: PGC001 PGS001 'type' is a required property",
        "conformance/selftest/other/third.json#/id: PGC002 case id 'validation-a' is also the id "
        "of conformance/cases/validation/validation-a.yaml, "
        "conformance/selftest/validation/copy.yaml",
        "conformance/selftest/validation/copy.yaml#/id: PGC002 case id 'validation-a' is also "
        "the id of conformance/cases/validation/validation-a.yaml, "
        "conformance/selftest/other/third.json",
    ]
    verdicts = {record["path"]: record["verdict"] for record in report.records()}
    assert verdicts["conformance/cases/validation/validation-a.yaml"] == "fail"
    assert verdicts["conformance/cases/validation/validation-b.yaml"] == "pass"


def test_duplicate_ids_are_found_even_when_the_cases_cannot_be_validated(repo: Repo) -> None:
    repo.write("conformance/one/a.yaml", case("decide-a", "decide"))
    repo.write("conformance/two/a.yaml", case("decide-a", "decide"))
    codes = sorted(line.split(" ")[1] for line in repo.codes())
    assert codes == ["PGC001", "PGC001", "PGC002", "PGC002", "PGT002"]


@pytest.mark.parametrize(
    "path",
    [
        "conformance/cases/validation/validation-a.yaml",
        "conformance/selftest/anywhere/at/all.yaml",
        "conformance/elsewhere.yml",
    ],
)
def test_suite_case_at_its_place_and_cases_outside_the_suite_pass(repo: Repo, path: str) -> None:
    suite(repo).write(path, case("validation-a"))
    assert repo.codes() == []


@pytest.mark.parametrize(
    "path",
    [
        "conformance/cases/expression/validation-a.yaml",
        "conformance/cases/validation/a.yaml",
        "conformance/cases/validation/validation-a.yml",
        "conformance/cases/validation/validation-a.json",
        "conformance/cases/validation/deeper/validation-a.yaml",
        "conformance/cases/validation-a.yaml",
    ],
)
def test_suite_case_must_lie_at_its_type_and_id(repo: Repo, path: str) -> None:
    content = '{\n  "id": "validation-a",\n  "type": "validation"\n}\n'
    suite(repo).write(path, content if path.endswith(".json") else case("validation-a"))
    assert repo.codes() == [
        f"{path}: PGC003 a case of the suite lies at cases/<type>/<id>.yaml: expected "
        "conformance/cases/validation/validation-a.yaml"
    ]


def test_suite_case_without_id_or_type_is_left_to_the_case_schema(repo: Repo) -> None:
    suite(repo).write("conformance/cases/validation/x.yaml", "id: 7\ntype: validation\n")
    repo.write("conformance/cases/validation/y.yaml", "- not an object\n")
    assert [line.split(" ")[0:2] for line in repo.codes()] == [
        ["conformance/cases/validation/y.yaml#:", "PGC001"]
    ]


SOURCES = """given:
  manifests:
    one.yaml: {}
    two.yaml: {}
expect:
  outcome: invalid
  diagnostics:
    - code: PGZ001
      pointer: ""
      source: one.yaml
    - code: PGZ002
      pointer: ""
      source: three.yaml
    - code: PGZ003
      pointer: ""
    - not an object
"""


def test_expected_diagnostic_must_name_a_manifest_of_its_case(repo: Repo) -> None:
    path = "conformance/selftest/validation/validation-a.yaml"
    suite(repo).write(path, case("validation-a", extra=SOURCES))
    assert repo.codes() == [
        f"{path}#/expect/diagnostics/1/source: PGC004 'three.yaml' is not the name of a manifest "
        "or a file of the case",
        f"{path}#/expect/diagnostics/2: PGC004 `source` is required: the case gives more than "
        "one manifest or file",
    ]


def test_expected_diagnostic_of_a_single_manifest_needs_no_source(repo: Repo) -> None:
    single = SOURCES.replace("    two.yaml: {}\n", "")
    path = "conformance/selftest/validation/validation-a.yaml"
    suite(repo).write(path, case("validation-a", extra=single))
    assert repo.codes() == [
        f"{path}#/expect/diagnostics/1/source: PGC004 'three.yaml' is not the name of a manifest "
        "or a file of the case"
    ]
    # The rule belongs to validation cases; other types and other shapes are not looked at.
    repo.write(path, case("validation-a", extra="given: 1\nexpect:\n  diagnostics: {}\n"))
    assert repo.codes() == []
    repo.write(path, case("decide-a", "decide", extra=SOURCES))
    assert repo.codes() == []


def test_files_count_with_the_manifests_for_the_source_of_a_diagnostic(repo: Repo) -> None:
    # One manifest and one file are two documents: `source` is required, and may name either.
    given = "given:\n  manifests:\n    one.yaml: {}\n  files:\n    prompt.md: text\n"
    diagnostics = (
        "expect:\n  outcome: invalid\n  diagnostics:\n"
        "    - code: PGZ001\n      pointer: ''\n      source: prompt.md\n"
        "    - code: PGZ002\n      pointer: ''\n      source: one.yaml\n"
    )
    path = "conformance/selftest/validation/validation-a.yaml"
    suite(repo).write(path, case("validation-a", extra=given + diagnostics))
    assert repo.codes() == []
    without = diagnostics + "    - code: PGZ003\n      pointer: ''\n"
    repo.write(path, case("validation-a", extra=given + without))
    assert repo.codes() == [
        f"{path}#/expect/diagnostics/2: PGC004 `source` is required: the case gives more than "
        "one manifest or file"
    ]


@pytest.mark.parametrize("kind", ["validation", "decide"])
def test_case_must_give_at_least_one_manifest(repo: Repo, kind: str) -> None:
    path = f"conformance/selftest/{kind}/{kind}-a.yaml"
    suite(repo).write(path, case(f"{kind}-a", kind, extra="given:\n  manifests: {}\n"))
    assert repo.codes() == [
        f"{path}#/given/manifests: PGC005 a case gives at least one manifest",
    ]
    repo.write(path, case(f"{kind}-a", kind, extra="given:\n  manifests:\n    a.yaml: {}\n"))
    assert repo.codes() == []
    # Anything that is not a map of manifests is left to the case schema.
    repo.write(path, case(f"{kind}-a", kind, extra="given:\n  manifests: []\n"))
    assert repo.codes() == []


def test_case_that_cannot_be_read_is_counted_and_unevaluated(repo: Repo) -> None:
    suite(repo).write("conformance/cases/validation/broken.yaml", "id: [\n")
    report = repo.check()
    assert [f.code.value for f in report.sorted_findings()] == ["PGD003"]
    assert [(r["verdict"], r["reason"]) for r in report.records()] == [
        ("unevaluated", "the file cannot be read as JSON data")
    ]
    assert report.count("case") == 1


def test_cases_of_this_repository_follow_the_documented_rules(repository_report: Report) -> None:
    report = repository_report
    assert [f.render() for f in report.sorted_findings() if f.code.value.startswith("PGC")] == []


INEXACT = """given:
  manifests:
    e.yaml:
      kind: Environment
      spec:
        limit: 9007199254740993
        ratio: 0.5
"""


def test_a_number_that_canonical_json_changes_must_be_expected(repo: Repo) -> None:
    suite(repo).schema("schemas/environment.schema.json", {"type": "object"})
    path = "conformance/selftest/validation/validation-a.yaml"
    repo.write(path, case("validation-a", extra=INEXACT + "expect:\n  outcome: valid\n"))
    assert repo.codes() == [
        f"{path}#/expect: PGC010 the number at '/spec/limit' of e.yaml does not survive the "
        "round trip of canonical JSON, and the case does not expect PGV058 at it"
    ]
    expected = "expect:\n  outcome: invalid\n  diagnostics:\n"
    expected += "    - code: PGV058\n      pointer: /spec/limit\n"
    repo.write(path, case("validation-a", extra=INEXACT + expected))
    assert repo.codes() == []
    allowed = "expect:\n  outcome: invalid\n  additionalDiagnostics: allowed\n"
    repo.write(path, case("validation-a", extra=INEXACT + allowed))
    assert repo.codes() == []
    # A manifest that violates its schema takes part in no other rule.
    repo.schema("schemas/environment.schema.json", {"type": "array"})
    repo.write(path, case("validation-a", extra=INEXACT + "expect:\n  outcome: invalid\n"))
    assert repo.codes() == []
