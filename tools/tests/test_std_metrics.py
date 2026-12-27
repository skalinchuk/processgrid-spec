"""The metrics of the standard library: their definitions, and the answers eval cases record.

The definitions are tested on the worked values of library/std/metrics.md and on their
edges. Every eval case that uses a metric of `std` records the answer of each call; the
checker computes the definition for the record and its observation and reports a recorded
answer that differs (`PGC020`). For each of the eight metrics a wrong answer is seeded into
a committed case and reported; a skill that is not the library's, a library that is missing
or incomplete, and a suite in which no answer of a metric of `std` is recomputed are
reported too.
"""

import copy
import shutil
import subprocess
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from pgspec.cli import main
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document
from pgspec.eval_cases import EVAL_CASES, check_eval_cases, check_standard_answers
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet
from pgspec.std_metrics import (
    METRICS,
    STD_SKILLS,
    UndecidedError,
    edit_distance,
    load_library,
    score,
    score_text,
    similarity,
    value,
)

from .conftest import REPOSITORY_ROOT

type Json = dict[str, JsonValue]

# For each metric, a committed case whose first answer is an output of that metric.
SEEDED = {
    "exact-match": "eval-std-exact-match-equal-and-unequal-outputs",
    "fuzzy-match": "eval-std-fuzzy-match-edit-distance",
    "schema-validity": "eval-std-schema-validity-valid-and-invalid",
    "tool-correctness": "eval-std-tool-correctness-expected-tools-called",
    "path-match": "eval-std-path-match-same-and-shorter-path",
    "latency": "eval-std-latency-within-and-beyond-limit",
    "tokens": "eval-std-tokens-within-and-beyond-limit",
    "cost": "eval-std-cost-within-and-beyond-limit",
}


def load(identifier: str) -> Json:
    document = load_document(REPOSITORY_ROOT / EVAL_CASES / f"{identifier}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(document)


def obj(value: JsonValue) -> Json:
    assert isinstance(value, dict)
    return value


def items(value: JsonValue) -> list[JsonValue]:
    assert isinstance(value, list)
    return value


def observation(**members: JsonValue) -> Json:
    base: Json = {
        "output": {"answer": "Paris"},
        "path": [],
        "toolCalls": [],
        "latency": 1000,
        "tokens": {"input": 300, "output": 100},
        "cost": {"amount": 2, "currency": "EUR"},
    }
    base.update(members)
    return base


def failed(**members: JsonValue) -> Json:
    base = observation(**members)
    del base["output"]
    base["error"] = {"type": "timeout"}
    return base


# ------------------------------------------------------------------ the definitions


def test_the_edit_distance_and_the_similarity() -> None:
    assert edit_distance("kitten", "sitting") == 3
    assert edit_distance("flaw", "lawn") == 2
    assert edit_distance(["a", "b"], ["b", "a"]) == 2
    assert similarity("", "") == 1
    assert similarity("", "abc") == 0
    assert similarity("kitten", "sitting") == Fraction(4, 7)


@pytest.mark.parametrize(
    ("metric", "case", "observed", "expected"),
    [
        (
            "exact-match",
            {"expected": {"ph": Decimal("7.2")}},
            observation(output={"ph": Decimal("7.20")}),
            1,
        ),
        ("exact-match", {"expected": "caf\u00e9"}, observation(output="cafe\u0301"), 0),
        ("exact-match", {}, observation(), 0),
        ("exact-match", {"expected": {"answer": "Paris"}}, failed(), 0),
        ("fuzzy-match", {"expected": "kitten"}, observation(output="sitting"), Fraction(4, 7)),
        # One code point each beyond the BMP: two UTF-16 code units, one edit.
        (
            "fuzzy-match",
            {"expected": "\U0001f9ea a"},
            observation(output="\U0001f9eb a"),
            Fraction(2, 3),
        ),
        ("fuzzy-match", {"expected": ""}, observation(output=""), 1),
        # Not a string: canonical JSON on both sides, keys sorted.
        ("fuzzy-match", {"expected": {"b": 1, "a": 2}}, observation(output={"a": 2, "b": 1}), 1),
        ("fuzzy-match", {}, observation(output="x"), 0),
        # A number that does not survive the round trip of canonical JSON: no text, value 0.
        (
            "fuzzy-match",
            {"expected": {"reading": Decimal("7.2500000000000000001")}},
            observation(output={"reading": Decimal("7.25")}),
            0,
        ),
        (
            "fuzzy-match",
            {"expected": {"reading": Decimal("7.25")}},
            observation(output={"reading": Decimal("7.2500000000000000001")}),
            0,
        ),
        ("fuzzy-match", {"expected": "7.25"}, observation(output="7.25"), 1),
        ("schema-validity", {"metadata": {"outputSchema": {"type": "object"}}}, observation(), 1),
        ("schema-validity", {"metadata": {"outputSchema": {"type": "array"}}}, observation(), 0),
        ("schema-validity", {"metadata": {"outputSchema": {"type": "strin"}}}, observation(), 0),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"$ref": "other.json"}}},
            observation(),
            0,
        ),
        # Every reference at a schema position must resolve, used by this output or not.
        (
            "schema-validity",
            {
                "metadata": {
                    "outputSchema": {
                        "type": "object",
                        "properties": {"optional": {"$ref": "#/$defs/missing"}},
                    }
                }
            },
            observation(),
            0,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"anyOf": [{"type": "object"}, {"$ref": "#nowhere"}]}}},
            observation(),
            0,
        ),
        (
            "schema-validity",
            {
                "metadata": {
                    "outputSchema": {
                        "$defs": {"answer": {"type": "string"}},
                        "properties": {"answer": {"$ref": "#/$defs/answer"}},
                    }
                }
            },
            observation(),
            1,
        ),
        # A reference to itself resolves; the walk does not follow it into a loop.
        (
            "schema-validity",
            {
                "metadata": {
                    "outputSchema": {
                        "$defs": {"node": {"properties": {"next": {"$ref": "#/$defs/node"}}}},
                        "$ref": "#/$defs/node",
                    }
                }
            },
            observation(),
            1,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"$defs": {"s": {"$anchor": "s"}}, "$ref": "#s"}}},
            observation(),
            1,
        ),
        # A boolean schema holds no reference; one inside an embedded resource resolves there.
        (
            "schema-validity",
            {
                "metadata": {
                    "outputSchema": {
                        "items": True,
                        "$defs": {"inner": {"$id": "inner.json", "$ref": "#/$defs/leaf"}},
                    }
                }
            },
            observation(),
            0,
        ),
        (
            "schema-validity",
            {
                "metadata": {
                    "outputSchema": {
                        "items": True,
                        "$defs": {
                            "inner": {
                                "$id": "inner.json",
                                "$defs": {"leaf": {}},
                                "$ref": "#/$defs/leaf",
                            }
                        },
                    }
                }
            },
            observation(),
            1,
        ),
        # A reference that resolves to a value that is not a schema.
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"required": ["answer"], "$ref": "#/required/0"}}},
            observation(),
            0,
        ),
        # `examples` and `const` hold values, not schemas: a `$ref` there is data.
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "object", "examples": [{"$ref": "#/x"}]}}},
            observation(),
            1,
        ),
        ("schema-validity", {"metadata": {"outputSchema": {}}}, failed(), 0),
        ("schema-validity", {}, observation(), 0),
        # Every format is an annotation: `Paris` is no e-mail address, and the output is valid.
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"properties": {"answer": {"format": "email"}}}}},
            observation(),
            1,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "string", "format": "date-time"}}},
            observation(output="not-a-date"),
            1,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "string", "format": "regex"}}},
            observation(output="("),
            1,
        ),
        # A pattern is ECMA-262: a lookahead is allowed, and `\s` matches U+00A0.
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "string", "pattern": "^(?=a)a"}}},
            observation(output="a"),
            1,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "string", "pattern": "^(?=a)a"}}},
            observation(output="b"),
            0,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"type": "string", "pattern": "^\\s$"}}},
            observation(output="\u00a0"),
            1,
        ),
        (
            "schema-validity",
            {"metadata": {"outputSchema": {"patternProperties": {"^(?!x)": {"type": "integer"}}}}},
            observation(output={"answer": "Paris"}),
            0,
        ),
        ("tool-correctness", {"metadata": {"expectedTools": []}}, observation(), 1),
        (
            "tool-correctness",
            {"metadata": {"expectedTools": ["a", "b", "c"]}},
            observation(toolCalls=[{"skill": "a"}, {"skill": "d"}, {"skill": "a"}]),
            Fraction(1, 4),
        ),
        ("tool-correctness", {"metadata": {"expectedTools": "a"}}, observation(), 0),
        # An item `{skill, input}` matches only a call of the skill with an equal input.
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": "a", "input": {"q": "nitrate"}}]}},
            observation(toolCalls=[{"skill": "a", "input": {"q": "unrelated"}}]),
            0,
        ),
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": "a", "input": {"q": "x", "n": 10}}]}},
            observation(toolCalls=[{"skill": "a", "input": {"n": Decimal("10.0"), "q": "x"}}]),
            1,
        ),
        # A name alone still matches any call of the skill, whatever its input.
        (
            "tool-correctness",
            {"metadata": {"expectedTools": ["a"]}},
            observation(toolCalls=[{"skill": "a", "input": {"q": "unrelated"}}]),
            1,
        ),
        # Two items of one skill: one matched, one not, and the skill is no unexpected call.
        (
            "tool-correctness",
            {
                "metadata": {
                    "expectedTools": [
                        {"skill": "a", "input": {"q": "x"}},
                        {"skill": "a", "input": {"q": "y"}},
                        {"skill": "a", "input": {"q": "x"}},
                    ]
                }
            },
            observation(toolCalls=[{"skill": "a", "input": {"q": "x"}}]),
            Fraction(1, 2),
        ),
        # Calls that match no item count once for each skill, as with names alone.
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": "a", "input": {"q": 0}}, "b"]}},
            observation(
                toolCalls=[
                    {"skill": "a", "input": {"q": 1}},
                    {"skill": "a", "input": {"q": 2}},
                    {"skill": "b", "input": {"q": 0}},
                ]
            ),
            Fraction(1, 3),
        ),
        # A call without an input matches no item that names one.
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": "a", "input": None}]}},
            observation(toolCalls=[{"skill": "a"}]),
            0,
        ),
        ("tool-correctness", {"metadata": {"expectedTools": [{"skill": "a"}]}}, observation(), 0),
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": 1, "input": {"q": 0}}]}},
            observation(),
            0,
        ),
        (
            "tool-correctness",
            {"metadata": {"expectedTools": [{"skill": "a", "input": 0, "version": "1"}]}},
            observation(),
            0,
        ),
        ("tool-correctness", {"metadata": {"expectedTools": [1]}}, observation(), 0),
        (
            "path-match",
            {"metadata": {"expectedPath": ["a", "b", "c"]}},
            observation(path=["a", "c"]),
            Fraction(2, 3),
        ),
        ("path-match", {"metadata": {"expectedPath": []}}, observation(), 1),
        ("path-match", {"metadata": {"expectedPath": [1]}}, observation(), 0),
        ("latency", {"metadata": {"latencyLimit": 1000}}, observation(latency=1000), 1),
        (
            "latency",
            {"metadata": {"latencyLimit": 1000}},
            observation(latency=1001),
            Fraction(1000, 1001),
        ),
        ("latency", {"metadata": {"latencyLimit": -1}}, observation(), 0),
        ("latency", {"metadata": {"latencyLimit": Decimal("1000.5")}}, observation(), 0),
        ("tokens", {"metadata": {"tokenLimit": 300}}, observation(), Fraction(3, 4)),
        (
            "tokens",
            {"metadata": {"tokenLimit": 0}},
            observation(tokens={"input": 0, "output": 0}),
            1,
        ),
        ("tokens", {"metadata": {"tokenLimit": True}}, observation(), 0),
        (
            "cost",
            {"metadata": {"costLimit": {"amount": 1, "currency": "EUR"}}},
            observation(),
            Fraction(1, 2),
        ),
        ("cost", {"metadata": {"costLimit": {"amount": 9, "currency": "USD"}}}, observation(), 0),
        ("cost", {"metadata": {"costLimit": {"amount": 9}}}, observation(), 0),
    ],
)
def test_each_definition_gives_its_exact_value(
    metric: str, case: Json, observed: Json, expected: int | Fraction
) -> None:
    assert value(metric, case, observed) == expected


@pytest.mark.parametrize("pattern", ["(?<n>a)", "\\p{L}", "\\bword", "(a)\\1", "(?<=a+)b"])
def test_a_pattern_whose_ecma_meaning_is_not_decided_here_is_undecided(pattern: str) -> None:
    # Valid ECMA-262, but beyond what the checker can give its ECMA-262 meaning in `re`: it
    # neither computes a value by the meaning `re` gives the pattern nor fails on it.
    schema: Json = {"type": "string", "pattern": pattern}
    with pytest.raises(UndecidedError, match="cannot be decided here"):
        value("schema-validity", {"metadata": {"outputSchema": schema}}, observation(output="a"))


@pytest.mark.parametrize(
    ("exact", "text"),
    [
        (Fraction(1), "1"),
        (Fraction(0, 5), "0"),
        (Fraction(1, 2), "0.5"),
        (Fraction(4, 7), "0.571428"),
        (Fraction(2, 3), "0.666666"),
        (Fraction(1000, 1001), "0.999"),
        (Fraction(1, 10**7), "0"),
    ],
)
def test_a_score_is_cut_to_six_places_toward_zero(exact: Fraction, text: str) -> None:
    # The latency metric gives limit / latency beyond the limit, so any value can be made.
    case: Json = {"metadata": {"latencyLimit": exact.numerator}}
    computed = score("latency", case, observation(latency=exact.denominator))
    assert score_text(computed) == text
    assert computed <= exact


def test_the_definitions_are_the_eight_metrics_of_the_library() -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert library.problems == []
    assert sorted(name for name, _version in library.skills) == sorted(METRICS)


# ------------------------------------------------------------------ the committed cases


def test_every_metric_has_three_cases_and_every_answer_is_recomputed(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    report = check_eval_cases(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), repository_schemas, repository_table
    )
    assert report.findings == []
    cases = sorted(p.name for p in (REPOSITORY_ROOT / EVAL_CASES).glob("eval-std-*.yaml"))
    assert len(cases) >= 24
    for metric in METRICS:
        assert len([name for name in cases if name.startswith(f"eval-std-{metric}-")]) >= 3
    answers = 0
    for name in cases:
        case = load(name.removesuffix(".yaml"))
        answers += len(items(obj(case["given"])["answers"]))
    assert report.standard == answers


def test_the_command_prints_the_answers_recomputed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(REPOSITORY_ROOT), "evals"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert " answers of standard metrics recomputed, " in last


# ------------------------------------------------------------------ PGC020


@pytest.mark.parametrize("metric", METRICS)
def test_a_wrong_recorded_answer_of_each_metric_is_a_finding(
    metric: str, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    case = load(SEEDED[metric])
    answer = obj(items(obj(case["given"])["answers"])[0])
    right = obj(answer["output"])["score"]
    assert isinstance(right, int | Decimal)
    wrong = Decimal("0.123456")
    answer["output"] = {"score": wrong}
    found, recomputed = check_standard_answers(
        "case.yaml", case, repository_schemas, repository_table, library
    )
    assert recomputed >= 2
    assert [f.render() for f in found] == [
        f"case.yaml#/given/answers/0/output: PGC020 the definition of {metric} gives the output "
        f'{{"score":{score_text(Decimal(right))}}} for the record {answer["record"]!r}, '
        f'not {{"score":0.123456}}'
    ]


def test_an_answer_the_checker_cannot_compute_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    case = load(SEEDED["schema-validity"])
    given = obj(case["given"])
    record = obj(items(given["dataset"])[0])
    answer = obj(items(given["answers"])[0])
    assert answer["record"] == record["id"]
    obj(record["metadata"])["outputSchema"] = {"type": "object", "pattern": "(?<n>a)"}
    found, _ = check_standard_answers(
        "case.yaml", case, repository_schemas, repository_table, library
    )
    assert [f.render() for f in found] == [
        "case.yaml#/given/answers/0/output: PGC020 the definition of schema-validity cannot be "
        f"computed here for the record {record['id']!r}: the pattern '(?<n>a)' cannot be decided "
        "here: at offset 0: named groups are not in the subset"
    ]


def test_an_answer_with_a_member_beyond_the_score_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    case = load(SEEDED["exact-match"])
    answer = obj(items(obj(case["given"])["answers"])[0])
    obj(answer["output"])["explanation"] = "Equal."
    found, _ = check_standard_answers(
        "case.yaml", case, repository_schemas, repository_table, library
    )
    assert [f.code.value for f in found] == ["PGC020"]


def test_a_failed_call_is_an_answer_the_definition_does_not_decide(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    case = load(SEEDED["latency"])
    answer = obj(items(obj(case["given"])["answers"])[0])
    del answer["output"]
    answer["error"] = {"type": "unavailable"}
    found, recomputed = check_standard_answers(
        "case.yaml", case, repository_schemas, repository_table, library
    )
    assert found == []
    assert recomputed == 1


def test_a_skill_of_std_that_is_not_the_library_s_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    library = load_library(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    case = load(SEEDED["cost"])
    skill = obj(obj(obj(case["given"])["manifests"])["std/skills/cost.yaml"])
    obj(skill["spec"])["description"] = "Another cost."
    found, recomputed = check_standard_answers(
        "case.yaml", case, repository_schemas, repository_table, library
    )
    assert recomputed == 0
    assert [f.render() for f in found] == [
        "case.yaml#/given/manifests/std~1skills~1cost.yaml: PGC020 the skill 'cost' 0.1.0 of "
        "the metric 'cost-score' names the adapter of std but is not the skill of that name and "
        f"version under {STD_SKILLS}"
    ]


def _copy_repository(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs")
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    return root


def test_a_missing_or_incomplete_library_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    (root / STD_SKILLS / "tokens.yaml").unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = [f.render() for f in report.findings]
    assert f"{STD_SKILLS}: PGC020 the standard library under {STD_SKILLS} lacks ['tokens']" in (
        rendered
    )
    # The cases that use it are reported, and the others are still recomputed.
    assert any("PGC020 the skill 'tokens' 0.1.0" in line for line in rendered)
    assert report.standard > 0
    shutil.rmtree(root / "library")
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = [f.render() for f in report.findings]
    lacks = f"{STD_SKILLS}: PGC020 the standard library under {STD_SKILLS} lacks {sorted(METRICS)}"
    assert lacks in rendered
    assert report.standard == 0
    none = "PGC020 no eval case records an answer of a metric of the standard library"
    assert f"{EVAL_CASES}: {none}" in rendered
    assert main(["--root", str(root), "evals"]) == 1


def test_a_suite_without_an_answer_of_std_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).glob("eval-std-*.yaml"):
        path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.cases > 0
    assert report.standard == 0
    assert [f.render() for f in report.findings] == [
        f"{EVAL_CASES}: PGC020 no eval case records an answer of a metric of the standard library"
    ]
