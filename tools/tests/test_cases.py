"""Conformance cases: (c) cases."""

import pytest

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
