"""The suite: schema-level cases executed, generated files, the coverage report."""

import copy
import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from pgspec.canonical import inexact_numbers, survives
from pgspec.cli import main
from pgspec.conformance import (
    ABSENT,
    ENVELOPE_SCHEMA,
    Absent,
    Entry,
    Reported,
    awaiting,
    compare,
    distinct,
    entry_for,
    execute,
    expected_codes,
    result_document,
    same_expected,
    schema_level_execution,
    schema_of,
)
from pgspec.coverage import rule_identifiers, unreachable_schema_codes
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document, load_yaml
from pgspec.generate import Generated, differences, generate, is_generated_case, write
from pgspec.pairs import (
    AGENT,
    GUARDRAIL_POINTER,
    PAIRS_DIRECTORY,
    PairError,
    generate_pair_cases,
    representation,
)
from pgspec.schemas import SchemaSet
from pgspec.yamltext import dump

from .conftest import REPOSITORY_ROOT, Repo

SUITE = REPOSITORY_ROOT / "conformance/cases"


@pytest.fixture
def schemas(repository_schemas: SchemaSet) -> SchemaSet:
    return repository_schemas


@pytest.fixture
def table(repository_table: DiagnosticTable) -> DiagnosticTable:
    return repository_table


ENVIRONMENT: dict[str, JsonValue] = {
    "apiVersion": "processgrid/v1alpha1",
    "kind": "Environment",
    "metadata": {"name": "bench"},
    "spec": {},
}


def validation(
    manifests: dict[str, JsonValue], expect: dict[str, JsonValue], **given: JsonValue
) -> dict[str, JsonValue]:
    return {
        "formatVersion": 1,
        "id": "validation-sample",
        "type": "validation",
        "title": "Sample",
        "description": "A sample.",
        "given": {"manifests": manifests, **given},
        "expect": expect,
    }


def wrong(pointer: str = "/spec/region", code: str = "PGS005") -> dict[str, JsonValue]:
    return {"outcome": "invalid", "diagnostics": [{"code": code, "pointer": pointer}]}


def with_region() -> dict[str, JsonValue]:
    manifest = copy.deepcopy(ENVIRONMENT)
    spec = manifest["spec"]
    assert isinstance(spec, dict)
    spec["region"] = "hall-b"
    return manifest


# ------------------------------------------------------------------ the YAML writer


YAML_VALUES: list[JsonValue] = [
    {"plain": "text with words", "quoted": "${ input.x }", "empty": "", "reserved": "true"},
    {"null": None, "yes": "yes", "number-like": "010", "Null": "Null", "key: colon": 1},
    {"decimals": [Decimal("0.10"), Decimal("1E+400"), 9007199254740993, -1]},
    {"lists": [[1, [2]], {"a": []}, {}, [], "- dash", " leading space"]},
    {"line breaks": "a\nb", "separator": "a\u2028b", "mark": "\ufeffx", "unicode": "°C"},
    ["top", "level"],
    "scalar",
    {},
]


@pytest.mark.parametrize("value", YAML_VALUES)
def test_yaml_text_reads_back_as_the_data_it_was_written_from(value: JsonValue) -> None:
    text = dump(value)
    assert load_yaml(text) == value
    assert text.endswith("\n")
    assert "\t" not in text


def test_yaml_text_rejects_what_is_not_json_data() -> None:
    with pytest.raises(TypeError):
        dump({"a": 1.5})  # type: ignore[dict-item]


# ------------------------------------------------------------------ execution


def test_the_schema_of_a_manifest_is_that_of_its_kind_or_the_envelope() -> None:
    assert schema_of(ENVIRONMENT) == "schemas/environment.schema.json"
    assert schema_of({"kind": "EvalSuite"}) == "schemas/eval-suite.schema.json"
    assert schema_of({"kind": "Workflow"}) == ENVELOPE_SCHEMA
    assert schema_of(["not", "an", "object"]) == ENVELOPE_SCHEMA


def test_a_case_whose_diagnostics_are_produced_passes(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    case = validation({"e.yaml": with_region()}, wrong())
    assert execute(case, schemas, table).passed
    assert entry_for("validation-sample", case, schemas, table) == Entry(
        "validation-sample", "pass"
    )


def test_a_wrong_expected_code_at_the_right_pointer_fails(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    case = validation({"e.yaml": with_region()}, wrong(code="PGS001"))
    execution = execute(case, schemas, table)
    assert not execution.passed
    assert execution.differences == (
        "expected PGS001 at '/spec/region' of e.yaml is not reported",
        "PGS005 at '/spec/region' of e.yaml is reported but not expected",
    )
    entry = entry_for("validation-sample", case, schemas, table)
    assert entry.outcome == "fail"
    record = entry.as_record()
    assert record["actual"] == {
        "outcome": "invalid",
        "diagnostics": [
            {
                "code": "PGS005",
                "severity": "error",
                "message": execution.reported[0].message,
                "pointer": "/spec/region",
                "source": "e.yaml",
            }
        ],
    }
    assert isinstance(record["message"], str)


def test_additional_diagnostics_allowed_makes_the_list_a_lower_bound(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    manifest = with_region()
    metadata = manifest["metadata"]
    assert isinstance(metadata, dict)
    metadata["owner"] = "bench-team"
    strict = validation({"e.yaml": manifest}, wrong())
    assert execute(strict, schemas, table).differences == (
        "PGS005 at '/metadata/owner' of e.yaml is reported but not expected",
    )
    lenient = validation({"e.yaml": manifest}, {**wrong(), "additionalDiagnostics": "allowed"})
    assert execute(lenient, schemas, table).passed


def test_outcome_source_and_severity_are_compared(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    valid = validation({"e.yaml": with_region()}, {"outcome": "valid"})
    assert "the outcome is `valid`, but errors are reported" in (
        execute(valid, schemas, table).differences
    )
    invalid = validation({"e.yaml": ENVIRONMENT}, wrong())
    assert "the outcome is `invalid`, but no error is reported" in (
        execute(invalid, schemas, table).differences
    )
    two: dict[str, JsonValue] = {"a.yaml": with_region(), "b.yaml": ENVIRONMENT}
    elsewhere: dict[str, JsonValue] = {"outcome": "invalid", "diagnostics": [
        {"code": "PGS005", "pointer": "/spec/region", "source": "b.yaml"}]}  # fmt: skip
    assert not execute(validation(two, elsewhere), schemas, table).passed
    warning: dict[str, JsonValue] = {"outcome": "invalid", "diagnostics": [
        {"code": "PGS005", "pointer": "/spec/region", "severity": "warning"}]}  # fmt: skip
    assert not execute(validation({"e.yaml": with_region()}, warning), schemas, table).passed


def schedule_trigger(schedule: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Trigger",
        "metadata": {"name": "nightly"},
        "spec": {
            "type": "schedule",
            "target": {"process": "calibrate", "channel": "stable"},
            "schedule": schedule,
        },
    }


SCHEDULE_EXPECTED = "type: one of cron, interval, once"


def test_a_stated_expected_member_is_compared_by_equality(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    manifest = schedule_trigger({"kind": "cron", "cron": "30 2 * * 1-5"})

    def case(**stated: JsonValue) -> dict[str, JsonValue]:
        item: dict[str, JsonValue] = {"code": "PGS019", "pointer": "/spec/schedule", **stated}
        return validation({"t.yaml": manifest}, {"outcome": "invalid", "diagnostics": [item]})

    assert execute(case(), schemas, table).passed
    execution = execute(case(expected=SCHEDULE_EXPECTED), schemas, table)
    assert execution.passed
    assert execution.reported[0].expected == SCHEDULE_EXPECTED
    assert execution.reported[0].as_record()["expected"] == SCHEDULE_EXPECTED
    wrong_member = execute(case(expected="kind: one of cron, interval, once"), schemas, table)
    assert wrong_member.differences == (
        "expected PGS019 at '/spec/schedule' of t.yaml is reported without `expected` equal "
        "to 'kind: one of cron, interval, once'",
        "PGS019 at '/spec/schedule' of t.yaml is reported but not expected",
    )
    assert not execute(case(expected=["cron", "interval", "once"]), schemas, table).passed


def test_the_self_test_of_the_expected_member_fails_a_runner_that_ignores_it() -> None:
    path = REPOSITORY_ROOT / "conformance/selftest/validation"
    case = load_document(path / "validation-selftest-expects-expected-member.yaml")
    assert isinstance(case, dict)

    def reported(expected: JsonValue) -> dict[str, list[Reported]]:
        found = Reported("selftest/only.yaml", "/selftestShape", "PGZ003", "", expected)
        return {"selftest/only.yaml": [found]}

    assert compare(case, reported("colour: one of blue, red")).passed
    assert not compare(case, reported("colour: one of red")).passed
    assert not compare(case, reported(None)).passed
    # Without the comparison of `expected`, the report the case rejects would pass.
    ignoring = copy.deepcopy(case)
    expect = ignoring["expect"]
    assert isinstance(expect, dict) and isinstance(expect["diagnostics"], list)
    stated = expect["diagnostics"][0]
    assert isinstance(stated, dict)
    del stated["expected"]
    assert compare(ignoring, reported("colour: one of red")).passed


def _stating(expected: JsonValue) -> dict[str, JsonValue]:
    """A case of one manifest that expects one diagnostic with the given `expected`."""
    item: dict[str, JsonValue] = {"code": "PGS019", "pointer": "/spec", "expected": expected}
    return validation({"m.yaml": {}}, {"outcome": "invalid", "diagnostics": [item]})


def _found(*expected: JsonValue | Absent) -> dict[str, list[Reported]]:
    """What a checker reports: one diagnostic at `/spec` of `m.yaml` for each `expected`."""
    return {"m.yaml": [Reported("m.yaml", "/spec", "PGS019", "", value) for value in expected]}


NESTED: JsonValue = {"kind": ["cron", {"every": Decimal("1.0"), "at": None}], "strict": True}


@pytest.mark.parametrize(
    ("stated", "reported"),
    [
        (None, None),
        ([], []),
        (["cron", 1, Decimal("2.5")], ["cron", Decimal("1.0"), Decimal("2.50")]),
        ({}, {}),
        ({"a": 1, "b": "x"}, {"b": "x", "a": Decimal("1.0")}),
        (NESTED, {"strict": True, "kind": ["cron", {"at": None, "every": 1}]}),
    ],
)
def test_a_stated_expected_of_any_json_value_matches_an_equal_one(
    stated: JsonValue, reported: JsonValue
) -> None:
    execution = compare(_stating(stated), _found(reported))
    assert execution.passed, execution.differences
    assert execution.reported[0].as_record()["expected"] == reported


@pytest.mark.parametrize(
    ("stated", "reported"),
    [
        (None, False),
        (None, ""),
        (None, []),
        ([], {}),
        (["a", "b"], ["b", "a"]),
        ([1], [1, 1]),
        ([True], [1]),
        ({"a": 1}, {"a": 1, "b": 2}),
        ({"a": 1}, {"a": Decimal("1.5")}),
        ({"a": None}, {}),
        (NESTED, {"strict": True, "kind": ["cron", {"every": 1}]}),
        (NESTED, {"strict": 1, "kind": ["cron", {"at": None, "every": 1}]}),
    ],
)
def test_a_stated_expected_does_not_match_an_unequal_one(
    stated: JsonValue, reported: JsonValue
) -> None:
    assert not compare(_stating(stated), _found(reported)).passed
    assert not compare(_stating(reported), _found(stated)).passed


def test_an_absent_expected_is_not_null_either_way() -> None:
    assert not same_expected(ABSENT, None)
    assert not same_expected(None, ABSENT)
    assert same_expected(ABSENT, ABSENT)
    assert same_expected(None, None)
    assert Reported("m.yaml", "/spec", "PGS019", "") != Reported(
        "m.yaml", "/spec", "PGS019", "", None
    )
    # The case states `null`: a diagnostic without `expected` does not match it.
    absent = compare(_stating(None), _found(ABSENT))
    assert not absent.passed
    assert "without `expected` equal to None" in absent.differences[0]
    # The diagnostic has `expected: null`; the case states another value, or none.
    assert not compare(_stating("colour: one of red"), _found(None)).passed
    unstated = validation(
        {"m.yaml": {}},
        {"outcome": "invalid", "diagnostics": [{"code": "PGS019", "pointer": "/spec"}]},
    )
    assert compare(unstated, _found(None)).passed
    assert compare(unstated, _found(ABSENT)).passed
    # Written out, an absent `expected` is left out and `null` is kept.
    assert "expected" not in Reported("m.yaml", "/spec", "PGS019", "").as_record()
    assert Reported("m.yaml", "/spec", "PGS019", "", None).as_record()["expected"] is None


def test_reported_diagnostics_are_a_set_whatever_their_expected() -> None:
    # An object or an array as `expected` cannot be hashed; the set of reported
    # diagnostics is formed without hashing it, and equal ones count once.
    twice = compare(_stating(NESTED), _found(NESTED, copy.deepcopy(NESTED), ["x"], ["x"]))
    assert [r.expected for r in twice.reported if r.expected == NESTED] == [NESTED]
    assert len(twice.reported) == 2
    # Equal as JSON data counts once; absent and `null` are two diagnostics.
    assert len(distinct([*_found({"a": 1}, {"a": Decimal("1.0")})["m.yaml"]])) == 1
    assert len(distinct([*_found(ABSENT, None, ABSENT, None)["m.yaml"]])) == 2
    assert len(distinct([*_found(1, True)["m.yaml"]])) == 2
    assert len({*_found({"a": [1]}, {"a": [1]})["m.yaml"]}) == 1


def test_only_schema_level_validation_cases_are_executed(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    assert awaiting(validation({"e.yaml": with_region()}, wrong()), schemas, table) is None
    accepted = validation({"e.yaml": ENVIRONMENT}, {"outcome": "valid"})
    assert awaiting(accepted, schemas, table) == (
        "a manifest valid under its schema takes part in the static rules, which only an "
        "engine checks: `e.yaml`"
    )
    cited = validation({"e.yaml": with_region()}, wrong())
    cited["rules"] = ["PGS005", "PGV012"]
    assert awaiting(cited, schemas, table) == "exercises rules beyond schema validity: PGV012"
    context = validation({"e.yaml": with_region()}, wrong(), files={}, now="x")
    assert awaiting(context, schemas, table) == (
        "gives context beyond the manifests, which only an engine applies: `files`, `now`"
    )
    assert awaiting(validation({}, {"outcome": "valid"}), schemas, table) == "gives no manifest"
    expression: dict[str, JsonValue] = {
        "type": "expression",
        "expect": {"outcome": "type-error", "code": "PGX201"},
    }
    assert awaiting(expression, schemas, table) == (
        "a case of the type `expression`: only an engine evaluates expressions and decides commands"
    )
    assert expected_codes(expression) == ["PGX201"]
    odd: dict[str, JsonValue] = {"expect": {"diagnostics": [{"code": 1}, "x"]}}
    assert expected_codes(odd) == []


EXPECTATIONS: list[dict[str, JsonValue]] = [
    {"outcome": "valid"},
    wrong(),
    wrong(code="PGV012"),
    {"outcome": "invalid", "diagnostics": [{"code": "PGV021", "pointer": GUARDRAIL_POINTER}]},
]


@pytest.mark.parametrize("expect", EXPECTATIONS)
def test_what_a_case_expects_never_decides_whether_it_is_executed(
    schemas: SchemaSet, table: DiagnosticTable, expect: dict[str, JsonValue]
) -> None:
    """A case that depends on a static rule is skipped whichever verdict it expects, and a
    case that schema validation decides is executed whichever it expects."""
    accepted = validation({"e.yaml": ENVIRONMENT}, expect)
    assert entry_for("validation-sample", accepted, schemas, table).outcome == "skip"
    rejected = validation({"e.yaml": with_region()}, expect)
    outcome = entry_for("validation-sample", rejected, schemas, table).outcome
    assert outcome == ("pass" if expect == wrong() else "fail")


def test_an_assignability_case_is_skipped_whatever_it_expects(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    path = (
        SUITE
        / "validation/validation-assignability-references-chain-of-64-references-into-integer.yaml"
    )
    case = load_document(path)
    assert isinstance(case, dict)
    assert entry_for("chain", case, schemas, table).outcome == "skip"
    assert entry_for("chain", {**case, "expect": {"outcome": "valid"}}, schemas, table).outcome == (
        "skip"
    )
    uncited = {key: value for key, value in case.items() if key != "rules"}
    valid: JsonValue = {"outcome": "valid"}
    for expect in (valid, case["expect"]):
        entry = entry_for("chain", {**uncited, "expect": expect}, schemas, table)
        assert entry.outcome == "skip"


def test_the_result_document_counts_every_outcome() -> None:
    entries = [
        Entry("b", "skip", "why"),
        Entry("a", "pass"),
        Entry("c", "fail", {"outcome": "valid"}, "differs"),
        Entry("d", "error"),
    ]
    document = result_document(entries, "0.1.0", "9.9.9")
    assert isinstance(document, dict)
    assert document["totals"] == {"cases": 4, "pass": 1, "fail": 1, "skip": 1, "error": 1}
    cases = document["cases"]
    assert isinstance(cases, list)
    assert [case["id"] for case in cases if isinstance(case, dict)] == ["a", "b", "c", "d"]
    assert cases[3] == {"id": "d", "outcome": "error", "message": "the case cannot be read"}


# ------------------------------------------------------------------ the suite itself


def suite_cases() -> list[Path]:
    return sorted(SUITE.glob("validation/*.yaml"))


def test_every_manifest_violates_its_schema_exactly_as_its_case_expects(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    """Also for the cases that await an engine: a static rule is checked only on manifests
    that are valid under their schemas, so each manifest has exactly the schema-level
    diagnostics its case lists for it, and every version in a registry has none."""
    problems: list[str] = []
    for path in suite_cases():
        case = load_document(path)
        assert isinstance(case, dict)
        given, expect = case["given"], case["expect"]
        assert isinstance(given, dict)
        assert isinstance(expect, dict)
        manifests = given["manifests"]
        assert isinstance(manifests, dict)
        files = given.get("files", {})
        assert isinstance(files, dict)
        only = next(iter(manifests)) if len(manifests) + len(files) == 1 else None
        listed = expect.get("diagnostics", [])
        assert isinstance(listed, list)
        for name, manifest in manifests.items():
            produced = {
                (d.code, d.pointer) for d in schemas.diagnose(schema_of(manifest), manifest, table)
            }
            wanted = {
                (item["code"], item["pointer"])
                for item in listed
                if isinstance(item, dict)
                and str(item["code"]).startswith("PGS")
                and item.get("source", only) == name
            }
            if produced != wanted:
                problems.append(f"{path.name} {name}: {sorted(produced)} != {sorted(wanted)}")
        registry = given.get("registry", {})
        assert isinstance(registry, dict)
        versions = registry.get("versions", [])
        assert isinstance(versions, list)
        for version in versions:
            assert isinstance(version, dict)
            manifest = version["manifest"]
            if schemas.diagnose(schema_of(manifest), manifest, table):
                problems.append(f"{path.name}: a version of the registry is not valid")
    assert problems == []


def test_at_least_sixty_schema_level_cases_are_executed_and_pass(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    executed = 0
    invalid = 0
    for path in suite_cases():
        case = load_document(path)
        assert isinstance(case, dict)
        execution = schema_level_execution(case, schemas, table)
        if execution is None:
            continue
        executed += 1
        expect = case["expect"]
        assert isinstance(expect, dict)
        invalid += expect["outcome"] == "invalid"
        assert execution.passed, path.name
    assert invalid >= 60
    assert executed >= invalid


# ------------------------------------------------------------------ generated files


@pytest.fixture(scope="module")
def generated_here() -> Generated:
    """Return what the generator writes for this repository, generated once for the module.

    A test that changes it changes a copy.
    """
    return generate(REPOSITORY_ROOT)


def test_the_generated_files_are_committed_as_the_generator_writes_them(
    generated_here: Generated,
) -> None:
    generated = generated_here
    assert differences(generated, REPOSITORY_ROOT) == []
    assert generated.stale == []


def test_the_assignability_cases_are_regenerated_from_the_pairs() -> None:
    """Every committed generated case is what its pair gives; the pairs are those of the spike
    when this tree has them, which a copy whose spikes were replaced does not."""
    committed = sorted(str(p.relative_to(REPOSITORY_ROOT)) for p in SUITE.glob("validation/*.yaml"))
    generated_paths = [path for path in committed if is_generated_case(path)]
    assert len(generated_paths) >= 249
    if not (REPOSITORY_ROOT / PAIRS_DIRECTORY).is_dir():
        return
    cases = generate_pair_cases(REPOSITORY_ROOT)
    assert sorted(cases) == generated_paths
    for path, text in cases.items():
        assert (REPOSITORY_ROOT / path).read_text(encoding="utf-8") == text


def test_the_generated_cases_include_the_long_chains_decimals_and_true_versus_one() -> None:
    directory = "conformance/cases/validation/validation-assignability-"
    case = load_document(
        REPOSITORY_ROOT / f"{directory}references-chain-of-64-references-into-integer.yaml"
    )
    assert isinstance(case, dict)
    assert case["expect"] == {
        "outcome": "invalid",
        "diagnostics": [
            {"code": "PGV021", "pointer": GUARDRAIL_POINTER, "source": AGENT, "severity": "error"}
        ],
    }
    for name in (
        "references-chain-of-65-references-into-string",
        "numbers-exact-decimal-bounds",
        "numbers-exact-decimal-bounds-reverse",
        "unions-tag-one-into-union-with-tags-true-and-one",
    ):
        assert (REPOSITORY_ROOT / f"{directory}{name}.yaml").is_file()


def test_pairs_become_cases_of_one_edge(repo: Repo) -> None:
    copy_pairs(
        repo,
        "- name: integer-into-number\n  source: {type: integer}\n  target: {type: number}\n"
        "  expected: true\n- name: number-into-integer\n  source: {type: number}\n"
        "  target: {type: integer}\n  expected: false\n  conservative: true\n  note: Shown.\n",
    )
    cases = generate_pair_cases(repo.root)
    assert sorted(cases) == [
        "conformance/cases/validation/validation-assignability-sample-integer-into-number.yaml",
        "conformance/cases/validation/validation-assignability-sample-number-into-integer.yaml",
    ]
    valid, invalid = (load_yaml(text) for _, text in sorted(cases.items()))
    assert isinstance(valid, dict)
    assert isinstance(invalid, dict)
    assert valid["expect"] == {"outcome": "valid"}
    assert invalid["tags"] == ["assignability", "sample", "conservative"]
    assert str(invalid["description"]).endswith("Shown.")
    manifests = valid["given"]
    assert isinstance(manifests, dict)


def test_survival_of_a_number_is_that_of_canonical_json() -> None:
    assert survives(Decimal("0.1"))
    assert survives(Decimal("2.50"))
    assert survives(9007199254740992)
    assert not survives(9007199254740993)
    assert not survives(Decimal("0.10000000000000000001"))
    assert not survives(Decimal("1E+400"))
    assert not survives(10**400)
    manifest: JsonValue = {"a/b": [True, 1, Decimal("1.00000000000000000000000000001")]}
    assert list(inexact_numbers(manifest)) == [
        ("/a~1b/2", Decimal("1.00000000000000000000000000001"))
    ]


def test_a_pair_is_written_with_numbers_that_survive_in_the_same_order() -> None:
    above = Decimal("1.00000000000000000000000000001")
    source: JsonValue = {"type": "number", "minimum": above, "maximum": above}
    target: JsonValue = {"type": "number", "minimum": 1}
    written, same, mapping = representation(source, target, "p")
    assert same == target
    assert mapping == {above: Decimal("1.0000000000000002")}
    assert written == {"type": "number", "minimum": mapping[above], "maximum": mapping[above]}
    wide: JsonValue = {"type": "integer", "maximum": 2**63 - 1}
    _, rewritten, mapping = representation({"type": "integer"}, wide, "p")
    assert rewritten == {"type": "integer", "maximum": 9223372036854776000}
    assert isinstance(mapping[2**63 - 1], int)
    exact: JsonValue = {"type": "number", "maximum": Decimal("0.5")}
    assert representation(exact, exact, "p") == (exact, exact, {})


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ({"multipleOf": Decimal("0.1"), "maximum": 9007199254740993}, "multipleOf"),
        ({"maximum": 10**400}, "beyond the range of a double"),
        # No double lies strictly between the two bounds, which differ in the 30th digit.
        (
            {"minimum": Decimal("1.00000000000000000000000000001"),
             "maximum": Decimal("1.00000000000000000000000000002")},
            "survive",
        ),
    ],
)  # fmt: skip
def test_a_pair_whose_numbers_cannot_be_written_is_an_error(
    source: dict[str, JsonValue], message: str
) -> None:
    with pytest.raises(PairError, match=message):
        representation(source, {"type": "number"}, "p")


def test_every_generated_case_holds_only_numbers_that_survive() -> None:
    """A conforming validator reports PGV058 for any other number, which no generated
    case expects: each is about assignability alone."""
    for path, text in generate_pair_cases(REPOSITORY_ROOT).items():
        case = load_yaml(text)
        assert isinstance(case, dict)
        assert list(inexact_numbers(case["given"])) == [], path


def copy_pairs(repo: Repo, text: str) -> None:
    repo.write("spikes/schema-profile/pairs/sample.yaml", text)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{}\n", "a file of pairs is a list"),
        ("- 1\n", "every pair is an object"),
        ("- name: a\n", "every pair has a string `name` and a boolean `expected`"),
        ("- name: a\n  expected: true\n- name: a\n  expected: false\n", "is not unique"),
        ("- [\n", "sample.yaml"),
    ],
)
def test_a_malformed_file_of_pairs_is_an_error(repo: Repo, text: str, message: str) -> None:
    copy_pairs(repo, text)
    with pytest.raises(PairError, match=message):
        generate_pair_cases(repo.root)


def test_generate_writes_checks_and_removes_stale_cases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], generated_here: Generated
) -> None:
    out = tmp_path / "out"
    assert main(["--root", str(REPOSITORY_ROOT), "generate", "--out", str(out)]) == 0
    written = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())
    assert "conformance/COVERAGE.md" in written
    assert "conformance/results/schema-level.json" in written
    assert main(["--root", str(REPOSITORY_ROOT), "generate", "--check"]) == 0
    assert (
        capsys.readouterr()
        .out.splitlines()[-1]
        .startswith("pgspec generate --check: 0 differences; ")
    )
    generated = copy.deepcopy(generated_here)
    generated.stale = ["conformance/cases/validation/validation-assignability-gone.yaml"]
    stale = out / generated.stale[0]
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("stale\n", encoding="utf-8")
    changed = write(generated, out, remove_stale=True)
    assert changed == [generated.stale[0]]
    assert not stale.exists()


def test_check_reports_a_generated_file_that_differs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], generated_here: Generated
) -> None:
    generated = generated_here
    root = tmp_path / "root"
    write(generated, root, remove_stale=False)
    results = root / "conformance/results/schema-level.json"
    results.write_text(results.read_text(encoding="utf-8").replace('"pass"', '"fail"', 1))
    (root / "conformance/COVERAGE.md").unlink()
    lines = differences(generated, root)
    assert lines[0] == "conformance/COVERAGE.md: missing; run pgspec generate"
    assert lines[1].startswith("conformance/results/schema-level.json: differs")
    assert any(line.startswith("    -") for line in lines)
    del capsys


def test_the_result_file_is_in_the_result_format(
    schemas: SchemaSet, table: DiagnosticTable
) -> None:
    document = json.loads(
        (REPOSITORY_ROOT / "conformance/results/schema-level.json").read_text(encoding="utf-8")
    )
    assert schemas.diagnose("conformance/result.schema.json", document, table) == []
    outcomes = [case["outcome"] for case in document["cases"]]
    assert "fail" not in outcomes
    assert "error" not in outcomes
    assert document["totals"]["cases"] == len(outcomes)


# ------------------------------------------------------------------ the coverage report


def test_rule_identifiers_are_read_from_their_definitions() -> None:
    chapters = {
        "semantics/b.md": "**I-MAP-2.** Second.\n**I-MAP-1.** First, cites [I-MAP-9](#x).\n",
        "semantics/a.md": "Text **E-KEY-1.** not at the start.\n**E-KEY-1.** The key.\n",
    }
    assert rule_identifiers(chapters) == {
        "E-KEY-1": "semantics/a.md",
        "I-MAP-2": "semantics/b.md",
        "I-MAP-1": "semantics/b.md",
    }


def test_unreachable_schema_codes_follow_the_keywords_the_schemas_use() -> None:
    keywords = {"required": "PGS001", "minItems": "PGS010", "items": "PGS009", "$ref": "PGS021"}
    schema: JsonValue = {
        "required": ["x"],
        "properties": {"minItems": {"type": "array", "items": {"type": "string"}}},
    }
    reasons = unreachable_schema_codes(keywords, "PGS099", [schema])
    assert sorted(reasons) == ["PGS009", "PGS010", "PGS021", "PGS099"]
    assert "`items: false`" in reasons["PGS009"]
    used = unreachable_schema_codes(
        keywords, "PGS099", [{"prefixItems": [{}], "items": False, "not": False}]
    )
    assert "PGS009" not in used
    assert "PGS099" not in used


def test_without_the_pairs_the_committed_generated_cases_stand(
    tmp_path: Path, generated_here: Generated
) -> None:
    assert generated_here.files
    # A tree without the pairs: the generated cases are neither written nor stale.
    root = tmp_path / "root"
    shutil.copytree(REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", "pairs"))
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    without = generate(root)
    assert without.stale == []
    assert not any(is_generated_case(path) for path in without.files)
    assert differences(without, root) == []
