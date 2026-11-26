"""Examples: (b) examples."""

import json
from pathlib import Path

import pytest

from pgspec.check import write_results
from pgspec.cli import main

from .conftest import WIDGET, Repo

GOOD = "kind: Widget\nspec:\n  size: 2\n  color: red\n"
BAD = "kind: Widget\nspec:\n  size: 0\n"
BAD_PATH = "examples/invalid/widget/small.yaml"


def sidecar(repo: Repo, expected: object, path: str = BAD_PATH) -> None:
    repo.write_json(path + ".expected.json", expected)


def test_valid_and_invalid_examples_pass(widget_repo: Repo) -> None:
    widget_repo.write("examples/valid/widget/good.yaml", GOOD)
    widget_repo.write("examples/valid/widget/nested/also.yml", GOOD)
    widget_repo.write_json(
        "examples/valid/widget/good.json", {"kind": "Widget", "spec": {"size": 1}}
    )
    widget_repo.write("examples/valid/widget/README.md", "notes\n")
    widget_repo.write(BAD_PATH, BAD)
    sidecar(widget_repo, [{"code": "PGS016", "pointer": "/spec/size"}])
    report = widget_repo.check()
    assert report.sorted_findings() == []
    assert (report.count("valid-example"), report.count("invalid-example")) == (3, 1)


def test_valid_example_that_violates_its_schema_is_a_finding(widget_repo: Repo) -> None:
    widget_repo.write("examples/valid/widget/bad.yaml", "kind: Gadget\nspec: {}\nextra: 1\n")
    assert widget_repo.codes() == [
        "examples/valid/widget/bad.yaml#: PGE003 PGS005 Additional properties are not allowed "
        "('extra' was unexpected)",
        "examples/valid/widget/bad.yaml#/kind: PGE003 PGS004 'Widget' was expected",
        "examples/valid/widget/bad.yaml#/spec: PGE003 PGS001 'size' is a required property",
    ]


def test_invalid_example_with_right_pointer_and_wrong_code_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, BAD)
    sidecar(widget_repo, [{"code": "PGS002", "pointer": "/spec/size"}])
    assert widget_repo.codes() == [
        f"{BAD_PATH}#/spec/size: PGE007 expected diagnostic PGS002 was not produced here",
        f"{BAD_PATH}#/spec/size: PGE008 diagnostic not listed in the sidecar: PGS016 0 is less "
        "than the minimum of 1",
    ]


def test_invalid_example_with_right_code_at_wrong_pointer_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, BAD)
    sidecar(widget_repo, [{"code": "PGS016", "pointer": "/spec"}])
    assert widget_repo.codes() == [
        f"{BAD_PATH}#/spec: PGE007 expected diagnostic PGS016 was not produced here",
        f"{BAD_PATH}#/spec/size: PGE008 diagnostic not listed in the sidecar: PGS016 0 is less "
        "than the minimum of 1",
    ]


def test_invalid_example_missing_an_expected_diagnostic_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, BAD)
    sidecar(
        widget_repo,
        [{"code": "PGS016", "pointer": "/spec/size"}, {"code": "PGS001", "pointer": ""}],
    )
    assert widget_repo.codes() == [
        f"{BAD_PATH}#: PGE007 expected diagnostic PGS001 was not produced here"
    ]


def test_invalid_example_producing_an_extra_diagnostic_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, "kind: Widget\nspec:\n  size: 0\n  color: blue\n")
    sidecar(widget_repo, [{"code": "PGS016", "pointer": "/spec/size"}])
    assert widget_repo.codes() == [
        f"{BAD_PATH}#/spec/color: PGE008 diagnostic not listed in the sidecar: PGS003 'blue' is "
        "not one of ['red', 'green']"
    ]


def test_invalid_example_without_a_sidecar_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, BAD)
    assert widget_repo.codes() == [
        f"{BAD_PATH}: PGE005 an invalid example needs the sidecar small.yaml.expected.json"
    ]


def test_invalid_example_that_is_valid_fails(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, GOOD)
    sidecar(widget_repo, [{"code": "PGS016", "pointer": "/spec/size"}])
    assert widget_repo.codes() == [
        f"{BAD_PATH}: PGE004 an invalid example must fail validation, but it is valid"
    ]


@pytest.mark.parametrize(
    ("content", "pointer"),
    [
        ([], ""),
        ({"code": "PGS016", "pointer": "/spec/size"}, ""),
        ([{"code": "PGS016"}], "/0"),
        ([{"code": "S16", "pointer": "/spec/size"}], "/0"),
        ([{"code": "PGS016", "pointer": "spec/size"}], "/0"),
        ([{"code": "PGS016", "pointer": "/spec/size", "note": "x"}], "/0"),
        ([{"code": "PGS016", "pointer": "/spec/size"}, "PGS016"], "/1"),
    ],
)
def test_malformed_sidecar_is_a_finding(widget_repo: Repo, content: object, pointer: str) -> None:
    widget_repo.write(BAD_PATH, BAD)
    sidecar(widget_repo, content)
    findings = widget_repo.codes()
    assert findings[0].startswith(f"{BAD_PATH}.expected.json#{pointer}: PGE006 ")
    assert all("PGE006" in line for line in findings)


def test_sidecar_that_is_not_json_is_a_finding(widget_repo: Repo) -> None:
    widget_repo.write(BAD_PATH, BAD)
    widget_repo.write(BAD_PATH + ".expected.json", "[\n")
    assert [line.split(" ")[1] for line in widget_repo.codes()] == ["PGD002"]


def test_sidecar_without_its_example_is_a_finding(widget_repo: Repo) -> None:
    sidecar(widget_repo, [{"code": "PGS016", "pointer": ""}])
    sidecar(widget_repo, [{"code": "PGS016", "pointer": ""}], "examples/valid/widget/good.yaml")
    widget_repo.write("examples/valid/widget/good.yaml", GOOD)
    assert widget_repo.codes() == [
        f"{BAD_PATH}.expected.json: PGE009 sidecar without an invalid example beside it",
        "examples/valid/widget/good.yaml.expected.json: PGE009 sidecar without an invalid "
        "example beside it",
    ]


def test_example_directory_missing_from_the_index_is_a_finding(widget_repo: Repo) -> None:
    widget_repo.write("examples/valid/gadget/a.yaml", GOOD)
    widget_repo.write("examples/valid/loose.yaml", GOOD)
    report = widget_repo.check()
    assert [f.render() for f in report.sorted_findings()] == [
        "examples/valid/gadget/a.yaml: PGE001 example directory 'gadget' is not in "
        "schemas/index.json",
        "examples/valid/loose.yaml: PGE001 an example must be in a directory named after its "
        "schema",
    ]
    assert report.count("valid-example") == 2


def test_missing_index_is_an_empty_index(repo: Repo) -> None:
    repo.diagnostics_table()
    assert repo.codes() == []
    repo.write("examples/valid/widget/a.yaml", GOOD)
    assert repo.codes() == [
        "examples/valid/widget/a.yaml: PGE001 example directory 'widget' is not in "
        "schemas/index.json"
    ]


@pytest.mark.parametrize(
    ("index", "expected"),
    [
        ("[]\n", "schemas/index.json#: PGE002 the index must be an object"),
        ('{\n  "widget": "schemas/absent.schema.json"\n}\n', "schemas/index.json#/widget: PGE002 "),
        ('{\n  "widget": 3\n}\n', "schemas/index.json#/widget: PGE002 "),
        ("{\n", "schemas/index.json:2: PGD002 "),
    ],
)
def test_malformed_index_is_a_finding(widget_repo: Repo, index: str, expected: str) -> None:
    widget_repo.write("schemas/index.json", index)
    assert widget_repo.codes()[0].startswith(expected)


def test_index_entry_naming_an_invalid_schema_is_a_finding(widget_repo: Repo) -> None:
    widget_repo.schema(WIDGET, {"type": "nonsense"})
    widget_repo.write("examples/valid/widget/a.yaml", GOOD)
    assert [line.split(" ")[1] for line in widget_repo.codes()] == ["PGE001", "PGE002", "PGM001"]


def test_example_that_does_not_parse_is_a_finding(widget_repo: Repo) -> None:
    widget_repo.write("examples/valid/widget/a.yaml", "kind: Widget\nkind: Widget\n")
    assert widget_repo.codes() == ["examples/valid/widget/a.yaml:2: PGD004 duplicate key 'kind'"]


def test_examples_without_the_diagnostics_table_are_a_finding(widget_repo: Repo) -> None:
    (widget_repo.root / "schemas/common/schema-diagnostics.json").unlink()
    assert widget_repo.codes() == []
    widget_repo.write("examples/valid/widget/a.yaml", GOOD)
    assert widget_repo.codes() == [
        "schemas/common/schema-diagnostics.json#: PGT002 the diagnostics table is missing"
    ]


def test_malformed_diagnostics_table_is_a_finding_even_without_examples(widget_repo: Repo) -> None:
    widget_repo.write_json("schemas/common/schema-diagnostics.json", {"fallback": "PGS099"})
    assert {line.split(" ")[1] for line in widget_repo.codes()} == {"PGT002"}


def test_results_hold_expected_and_actual_for_each_example(
    widget_repo: Repo, tmp_path: Path
) -> None:
    widget_repo.write("examples/valid/widget/good.yaml", GOOD)
    widget_repo.write(BAD_PATH, BAD)
    sidecar(widget_repo, [{"code": "PGS016", "pointer": "/spec"}])
    target = tmp_path / "out" / "results.json"
    write_results(widget_repo.check(), target)
    assert json.loads(target.read_text(encoding="utf-8")) == [
        {
            "kind": "valid-example",
            "path": "examples/valid/widget/good.yaml",
            "schema": WIDGET,
            "expected": [],
            "actual": [],
            "findings": [],
            "verdict": "pass",
        },
        {
            "kind": "invalid-example",
            "path": BAD_PATH,
            "schema": WIDGET,
            "expected": [{"code": "PGS016", "pointer": "/spec"}],
            "actual": [
                {
                    "code": "PGS016",
                    "pointer": "/spec/size",
                    "message": "0 is less than the minimum of 1",
                }
            ],
            "findings": ["PGE007", "PGE008"],
            "verdict": "fail",
        },
    ]


def verdicts(repo: Repo, tmp_path: Path, status: int = 1) -> dict[str, tuple[object, object]]:
    """Run the command line with ``--results``; return verdict and reason by path."""
    target = tmp_path / "results.json"
    assert main(["--root", str(repo.root), "check", "--results", str(target)]) == status
    records = json.loads(target.read_text(encoding="utf-8"))
    return {record["path"]: (record["verdict"], record.get("reason")) for record in records}


def corpus(repo: Repo) -> list[str]:
    """Write a valid example, an invalid one with its sidecar, and a case; return the paths."""
    repo.write("examples/valid/widget/good.yaml", GOOD)
    repo.write(BAD_PATH, BAD)
    sidecar(repo, [{"code": "PGS016", "pointer": "/spec/size"}])
    repo.schema("conformance/case.schema.json", {"type": "object"})
    repo.write("conformance/cases/a.yaml", "name: a\n")
    return ["examples/valid/widget/good.yaml", BAD_PATH, "conformance/cases/a.yaml"]


def test_results_say_pass_only_for_what_was_compared(
    widget_repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = corpus(widget_repo)
    assert verdicts(widget_repo, tmp_path, status=0) == dict.fromkeys(paths, ("pass", None))
    capsys.readouterr()


@pytest.mark.parametrize("table", [None, '{\n  "fallback": "PGS099"\n}\n', "{\n"])
def test_results_without_a_usable_diagnostics_table_are_unevaluated(
    widget_repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], table: str | None
) -> None:
    paths = corpus(widget_repo)
    if table is None:
        (widget_repo.root / "schemas/common/schema-diagnostics.json").unlink()
    else:
        widget_repo.write("schemas/common/schema-diagnostics.json", table)
    reason = "the diagnostics table schemas/common/schema-diagnostics.json could not be loaded"
    assert verdicts(widget_repo, tmp_path) == dict.fromkeys(paths, ("unevaluated", reason))
    assert " PGT002 " in capsys.readouterr().out or table == "{\n"


def test_results_of_examples_that_could_not_be_compared_are_unevaluated(
    widget_repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    widget_repo.schema("schemas/broken.schema.json", {"type": "nonsense"})
    widget_repo.write_json(
        "schemas/index.json", {"widget": WIDGET, "broken": "schemas/broken.schema.json"}
    )
    widget_repo.write("examples/valid/gadget/unindexed.yaml", GOOD)
    widget_repo.write("examples/valid/loose.yaml", GOOD)
    widget_repo.write("examples/valid/broken/any.yaml", GOOD)
    widget_repo.write("examples/valid/widget/unparsable.yaml", "kind: [\n")
    widget_repo.write("examples/invalid/widget/no-sidecar.yaml", BAD)
    widget_repo.write("examples/invalid/widget/bad-sidecar.yaml", BAD)
    sidecar(widget_repo, [{"code": "nope"}], "examples/invalid/widget/bad-sidecar.yaml")
    widget_repo.write("examples/invalid/widget/valid-no-sidecar.yaml", GOOD)
    widget_repo.write("examples/invalid/widget/half-sidecar.yaml", BAD)
    sidecar(
        widget_repo,
        [{"code": "PGS016", "pointer": "/spec/size"}, "junk"],
        "examples/invalid/widget/half-sidecar.yaml",
    )
    assert verdicts(widget_repo, tmp_path) == {
        "examples/valid/gadget/unindexed.yaml": (
            "unevaluated",
            "example directory 'gadget' is not in schemas/index.json",
        ),
        "examples/valid/loose.yaml": (
            "unevaluated",
            "an example must be in a directory named after its schema",
        ),
        "examples/valid/broken/any.yaml": (
            "unevaluated",
            "schemas/broken.schema.json is not a valid schema file of this repository",
        ),
        "examples/valid/widget/unparsable.yaml": (
            "unevaluated",
            "the file cannot be read as JSON data",
        ),
        "examples/invalid/widget/no-sidecar.yaml": (
            "unevaluated",
            "the sidecar is missing: there is nothing to compare the diagnostics with",
        ),
        "examples/invalid/widget/bad-sidecar.yaml": (
            "unevaluated",
            "the sidecar is malformed: there is nothing to compare the diagnostics with",
        ),
        # Decided without a sidecar: an invalid example that is valid has failed.
        "examples/invalid/widget/valid-no-sidecar.yaml": ("fail", None),
        # Compared with the entries of the sidecar that are well-formed.
        "examples/invalid/widget/half-sidecar.yaml": ("fail", None),
    }
    capsys.readouterr()


def test_result_of_a_case_without_a_usable_case_schema_is_unevaluated(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.diagnostics_table()
    repo.schema("conformance/case.schema.json", {"type": 12})
    repo.write("conformance/cases/a.yaml", "name: a\n")
    assert verdicts(repo, tmp_path) == {
        "conformance/cases/a.yaml": (
            "unevaluated",
            "conformance/case.schema.json is not a valid schema",
        )
    }
    capsys.readouterr()
