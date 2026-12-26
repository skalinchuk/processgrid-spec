"""The eval cases: the checker of their given, their rules, their scores and their expectation.

Every kind of finding is seeded once into a copy of a committed case; the committed cases
have none of them.
"""

import copy
import json
import shutil
import subprocess
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from pgspec.cli import main
from pgspec.coverage import (
    EngineTested,
    SuiteCase,
    host_citations,
    host_rule_problems,
)
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document, load_json
from pgspec.eval_cases import (
    EVAL_CASES,
    INDEPENDENT_EVALS,
    aggregate,
    check_eval_case,
    check_eval_cases,
    duration_ms,
    evaluation_rules,
    exact_text,
    is_independent_eval,
    nearest_rank,
    parse_exact,
)
from pgspec.findings import Finding
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

type Json = dict[str, JsonValue]

THIRD = "eval-mean-of-scores-is-an-exact-third"
BASELINE = "eval-baseline-regression-beyond-its-limit"
RULES = {f"H-EVAL-{n}" for n in range(1, 16)}


def load(identifier: str) -> Json:
    document = load_document(REPOSITORY_ROOT / EVAL_CASES / f"{identifier}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(document)


def given(case: Json) -> Json:
    value = case["given"]
    assert isinstance(value, dict)
    return value


def at(value: JsonValue, *path: str | int) -> Json:
    """The object at ``path`` inside ``value``; a test fails when it is not one."""
    for part in path:
        if isinstance(part, int):
            assert isinstance(value, list)
            value = value[part]
        else:
            assert isinstance(value, dict)
            value = value[part]
    assert isinstance(value, dict)
    return value


def findings(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    return [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in check_eval_case("case.yaml", case, schemas, table, RULES)
    ]


# ------------------------------------------------------------------ the committed cases


def test_the_committed_eval_cases_have_no_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    report = check_eval_cases(
        REPOSITORY_ROOT, list_files(REPOSITORY_ROOT), repository_schemas, repository_table
    )
    assert report.findings == []
    assert report.cases >= 12
    assert report.records > 0
    assert report.answers > 0
    assert report.rules == 15 + 13 + 11
    assert report.cited == 12 + 3 + 9
    assert report.analyses >= 8
    assert report.timelines >= 10
    assert report.windows > report.timelines
    assert report.breaches > 0
    assert report.independent >= 20


def test_the_command_prints_what_it_counted(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(REPOSITORY_ROOT), "evals"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith("pgspec evals: 0 findings; ")
    assert " eval cases, " in last
    assert " timelines of drift with " in last
    assert " rules of evaluation, of canaries and of drift cited, " in last
    assert last.endswith(" independent eval scenarios checked")


def test_the_rules_of_evaluation_are_read_from_the_chapters() -> None:
    rollouts = {f"H-ROLL-{n}" for n in range(1, 14)}
    drift = {f"H-DRIFT-{n}" for n in range(1, 12)}
    assert evaluation_rules(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT)) == (
        RULES | rollouts | drift
    )


# ------------------------------------------------------------------ the arithmetic


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Fraction(0), "0"),
        (Fraction(1), "1"),
        (Fraction(1, 3), "1/3"),
        (Fraction(3, 4), "0.75"),
        (Fraction(1, 2), "0.5"),
        (Fraction(1, 80), "0.0125"),
        (Fraction(7, 30), "7/30"),
    ],
)
def test_an_exact_score_has_one_form(value: Fraction, text: str) -> None:
    assert exact_text(value) == text
    assert parse_exact(text) == value


@pytest.mark.parametrize("text", ["0.50", "3/4", "2/6", "4/3", "1.0", "01", ".5", "1/1", "0/3"])
def test_other_forms_are_not_exact_scores(text: str) -> None:
    assert parse_exact(text) is None


EXACT_SCORE = "schemas/common/exact-score.schema.json"


@pytest.mark.parametrize(
    ("value", "length"),
    [
        # An answer whose text was over the old limit of 256 characters.
        (Fraction(1, 10**260), 262),
        # A mean whose denominator grows with the number of scores: 1e-260, 0 and 0.
        (Fraction(1, 3 * 10**260), 263),
        # The mean of seven scores of 1e-300 and 1/7: the denominator grows again.
        ((7 * Fraction(1, 10**300) + Fraction(1, 7)) / 8, None),
    ],
)
def test_a_long_exact_score_is_valid_and_has_one_form(
    value: Fraction,
    length: int | None,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """Every admitted score and aggregate has a text the schema accepts, however long."""
    text = exact_text(value)
    if length is not None:
        assert len(text) == length
    assert len(text) > 256
    assert parse_exact(text) == value
    assert repository_schemas.diagnose(EXACT_SCORE, text, repository_table) == []


def test_the_worked_example_of_the_nearest_rank() -> None:
    twenty = [100 * n for n in range(20, 0, -1)]
    assert nearest_rank(twenty, 95) == 1900
    assert nearest_rank(twenty, 50) == 1000
    assert nearest_rank(twenty, 99) == 2000
    three = [8000, 1840, 2210]
    assert nearest_rank(three, 50) == 2210
    assert [nearest_rank(three, p) for p in (90, 95, 99)] == [8000, 8000, 8000]


def test_aggregation_is_exact() -> None:
    scores = [Fraction(1), Fraction(0), Fraction(0)]
    assert aggregate("mean", scores) == Fraction(1, 3)
    four = [Fraction(2, 10), Fraction(9, 10), Fraction(6, 10), Fraction(4, 10)]
    assert aggregate("median", four) == Fraction(1, 2)
    assert aggregate("median", four[:3]) == Fraction(6, 10)
    assert aggregate("min", four) == Fraction(1, 5)


@pytest.mark.parametrize(
    ("text", "ms"), [("1s", 1000), ("4s999ms", 4999), ("1d1h1m1s1ms", 90_061_001), ("x", None)]
)
def test_a_duration_is_read_in_milliseconds(text: str, ms: int | None) -> None:
    assert duration_ms(text) == ms


# ------------------------------------------------------------------ PGC016


def _no_suite(case: Json) -> None:
    given(case)["suite"] = "other-suite"


def _no_environment(case: Json) -> None:
    given(case)["environment"] = "elsewhere"


def _unknown_target(case: Json) -> None:
    given(case)["target"] = "1.2.0"


def _target_outside_range(case: Json) -> None:
    manifests = at(given(case), "manifests")
    agent = copy.deepcopy(at(manifests, "agents/ph-reader-1.1.0.yaml"))
    at(agent, "metadata")["version"] = "2.0.0"
    manifests["agents/ph-reader-2.0.0.yaml"] = agent
    given(case)["target"] = "2.0.0"


def _unresolved_skill(case: Json) -> None:
    del at(given(case), "manifests")["skills/match-reading.yaml"]


def _invalid_manifest(case: Json) -> None:
    at(given(case), "manifests", "environments/bench.yaml", "spec")["colour"] = "blue"


def _duplicate_record(case: Json) -> None:
    dataset = given(case)["dataset"]
    assert isinstance(dataset, list)
    at(dataset, 1)["id"] = "vial-1"


def _empty_dataset(case: Json) -> None:
    """Behind the schema's `minItems: 1`: no record, so no mean and no percentile."""
    given(case)["dataset"] = []
    given(case)["observations"] = {}
    given(case)["answers"] = []


def _missing_observation(case: Json) -> None:
    del at(given(case), "observations")["vial-2"]


def _observation_with_both(case: Json) -> None:
    at(given(case), "observations", "vial-1")["error"] = {"type": "unavailable"}


def _observation_with_neither(case: Json) -> None:
    del at(given(case), "observations", "vial-2")["output"]


def _missing_answer(case: Json) -> None:
    answers = given(case)["answers"]
    assert isinstance(answers, list)
    answers.pop()


def _answer_twice(case: Json) -> None:
    answers = given(case)["answers"]
    assert isinstance(answers, list)
    answers.append(copy.deepcopy(answers[0]))


def _answer_with_both(case: Json) -> None:
    at(given(case), "answers", 0)["error"] = {"type": "unavailable"}


def _answer_of_no_metric(case: Json) -> None:
    answers = given(case)["answers"]
    assert isinstance(answers, list)
    answers.append({"metric": "reading-other", "record": "vial-1", "output": {"score": 1}})


def _output_of_another_type(case: Json) -> None:
    at(given(case), "observations", "vial-1")["output"] = {"colour": "red"}


def _input_of_another_type(case: Json) -> None:
    at(given(case), "dataset", 0)["input"] = {"anything": [1, 2]}


def _expected_of_another_type(case: Json) -> None:
    at(given(case), "dataset", 1)["expected"] = {"ph": "seven"}


def _target_type_that_does_not_resolve(case: Json) -> None:
    agent = at(given(case), "manifests", "agents/ph-reader-1.1.0.yaml", "spec")
    agent["output"] = {"$ref": "../types/reading.schema.json"}


SEEDS_016 = [
    (_output_of_another_type, "the output of the run of 'vial-1' is not valid against the type"),
    (_input_of_another_type, "the `input` of record 0 is not valid against the type"),
    (_expected_of_another_type, "the `expected` of record 1 is not valid against the type"),
    (_target_type_that_does_not_resolve, "the output type of the target cannot be used"),
    (_no_suite, "`suite` names 0 EvalSuite manifests"),
    (_no_environment, "`environment` names 0 Environment manifests"),
    (_unknown_target, "`target` 1.2.0 is no agent 'ph-reader'"),
    (_target_outside_range, "does not satisfy the range"),
    (_unresolved_skill, "is no skill of the case"),
    (_invalid_manifest, "is not valid under its schema: PGS005"),
    (_duplicate_record, "are not unique"),
    (_empty_dataset, "the dataset has no record, so the suite scores nothing"),
    (_missing_observation, "the observations are not one for each record"),
    (_observation_with_both, "observation of 'vial-1' has not exactly one of `output`"),
    (_observation_with_neither, "observation of 'vial-2' has not exactly one of `output`"),
    (_missing_answer, "no answer of the metric 'reading-matches' for the record 'vial-3'"),
    (_answer_twice, "answers the metric 'reading-matches' for 'vial-1' again"),
    (_answer_with_both, "has not exactly one of `output` and `error`"),
    (_answer_of_no_metric, "which the suite does not call"),
]


@pytest.mark.parametrize(("seed", "fragment"), SEEDS_016)
def test_a_given_that_does_not_hold_together_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(THIRD)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


JUDGE = "eval-judge-call-failure-keeps-its-typed-error"


def _judge_unbound(case: Json) -> None:
    environment = at(given(case), "manifests", "environments/bench.yaml", "spec")
    del at(environment, "connections")["judge"]


def _judge_bound_to_nothing(case: Json) -> None:
    environment = at(given(case), "manifests", "environments/bench.yaml", "spec")
    at(environment, "connections", "judge")["connection"] = "missing-model"


@pytest.mark.parametrize(
    ("seed", "fragment"),
    [
        (_judge_unbound, "the judge connection 'judge' of the suite is not bound"),
        (_judge_bound_to_nothing, "is bound to 'missing-model', which is no connection"),
    ],
)
def test_a_judge_without_its_binding_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """Without the binding a host rejects the suite (PGV047); the record could name no judge."""
    case = load(JUDGE)
    assert findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def _metric_made_model_judged(case: Json) -> None:
    """Only the class changes: the skill stays a code skill and the suite has no judge."""
    suite = at(given(case), "manifests", "evals/ph-accuracy.yaml", "spec")
    at(suite, "metrics", "reading-matches")["class"] = "model-judged"


def _judge_removed(case: Json) -> None:
    del at(given(case), "manifests", "evals/ph-accuracy.yaml", "spec")["judge"]


def _judge_skill_of_code(case: Json) -> None:
    code = at(load(THIRD), "given", "manifests", "skills/match-reading.yaml", "spec")
    skill = at(given(case), "manifests", "skills/judge-reading.yaml", "spec")
    for member in ("effects", "implementation"):
        skill[member] = copy.deepcopy(code[member])
    del skill["connections"]


def _canary_window_of_zero(case: Json) -> None:
    at(_policy(case), "canary")["window"] = "0s"


def _drift_window_of_zero(case: Json) -> None:
    at(_policy(case), "gates", "drift")["window"] = "0ms"


@pytest.mark.parametrize(
    ("identifier", "seed", "fragments"),
    [
        (
            THIRD,
            _metric_made_model_judged,
            [
                "the metric 'reading-matches' is model-judged, but its skill is a code skill, "
                "not a prompt skill (PGV111)",
                "the suite has the model-judged metrics ['reading-matches'] but no `judge`",
            ],
        ),
        (JUDGE, _judge_removed, ["but no `judge` to call their model through (PGV112)"]),
        (JUDGE, _judge_skill_of_code, ["its skill is a code skill, not a prompt skill"]),
        (
            "eval-canary-window-at-every-threshold-promotes",
            _canary_window_of_zero,
            ["the window '0s' of the canary analysis is not a duration greater than zero"],
        ),
        (
            "eval-drift-fall-beyond-max-drift-breaches",
            _drift_window_of_zero,
            ["the window '0ms' of the drift gate is not a duration greater than zero"],
        ),
    ],
)
def test_a_case_a_host_could_not_run_is_a_finding(
    identifier: str,
    seed: Callable[[Json], None],
    fragments: list[str],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """A model-judged metric needs a prompt skill and a judge (H-EVAL-5), and a window of a
    canary or of drift must end (H-ROLL-5, H-DRIFT-4): a case that breaks one is reported
    before its expectation is computed, not scored as if a host could run it."""
    case = load(identifier)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    for fragment in fragments:
        assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found
    assert not any(line.startswith("PGC019") for line in found), found


def _baseline_missing(case: Json) -> None:
    del given(case)["baseline"]


def _baseline_other_version(case: Json) -> None:
    at(given(case), "baseline")["version"] = "1.1.0"


def _baseline_other_metrics(case: Json) -> None:
    del at(given(case), "baseline", "scores")["reading-close"]


def _baseline_version_not_a_manifest(case: Json) -> None:
    del at(given(case), "manifests")["agents/ph-reader-1.0.0.yaml"]


def _baseline_not_needed(case: Json) -> None:
    channels = at(given(case), "manifests", "environments/bench.yaml", "spec", "channels")
    at(channels, "agents", "ph-reader")["stable"] = "1.1.0"


def _baseline_channel_missing(case: Json) -> None:
    channels = at(given(case), "manifests", "environments/bench.yaml", "spec", "channels")
    del at(channels, "agents", "ph-reader")["stable"]


@pytest.mark.parametrize(
    ("seed", "fragment"),
    [
        (_baseline_missing, "`baseline` is missing"),
        (_baseline_other_version, "`baseline.version` is not 1.0.0"),
        (_baseline_other_metrics, "does not give exactly the metrics"),
        (_baseline_version_not_a_manifest, "the baseline version 1.0.0 is no manifest"),
        (_baseline_not_needed, "`baseline` is given, but the run of the suite has no baseline"),
        (_baseline_channel_missing, "points to no version"),
    ],
)
def test_a_baseline_that_does_not_fit_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(BASELINE)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016") and fragment in line for line in found), found


def _copy_repository(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs")
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    return root


def _rendered(report_findings: list[Finding]) -> list[str]:
    return [f.render() for f in report_findings]


def test_a_suite_without_eval_cases_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    shutil.rmtree(root / EVAL_CASES)
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.cases == 0
    assert _rendered(report.findings) == [f"{EVAL_CASES}: PGC016 the suite has no eval case"]
    assert main(["--root", str(root), "evals"]) == 1


# ------------------------------------------------------------------ PGC017


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        (["H-TRIG-1"], ["PGC017 /rules the case cites no rule", "PGC017 /rules/0 H-TRIG-1"]),
        (["H-EVAL-7", "H-EVAL-99"], ["PGC017 /rules/1 H-EVAL-99 is no rule of evaluation"]),
        (
            ["H-EVAL-7", "H-DRIFT-9"],
            ["PGC017 /rules/1 H-DRIFT-9 is a rule of drift, but the case gives no timeline"],
        ),
        (
            ["H-EVAL-7", "H-ROLL-7"],
            ["PGC017 /rules/1 H-ROLL-7 is a rule of canaries, but the case analyses no canary"],
        ),
        ([], ["PGC017 /rules the case cites no rule of evaluation"]),
    ],
)
def test_rules_that_are_not_rules_of_evaluation_are_findings(
    rules: list[JsonValue],
    expected: list[str],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(THIRD)
    case["rules"] = rules
    found = [
        line for line in findings(case, repository_schemas, repository_table) if "PGC017" in line
    ]
    assert len(found) == len(expected)
    for line, fragment in zip(found, expected, strict=True):
        assert line.startswith(fragment), found


def test_chapters_without_rules_of_evaluation_are_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    (root / "semantics/host/evaluation.md").unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = _rendered(report.findings)
    assert "semantics/host/: PGC017 the chapters of the host define no rule of evaluation" in (
        rendered
    )
    assert report.rules == len(evaluation_rules(root, list_files(root)))
    assert all(
        rule.startswith(("H-ROLL-", "H-DRIFT-"))
        for rule in evaluation_rules(root, list_files(root))
    )


# ------------------------------------------------------------------ PGC018


@pytest.mark.parametrize(
    ("place", "text"),
    [
        ("/expect/metrics/reading-matches/score", "2/6"),
        ("/given/baseline/scores/reading-close", "0.90"),
        ("/expect/metrics/reading-close/baseline", "9/10"),
    ],
)
def test_a_score_in_another_form_is_a_finding(
    place: str, text: str, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(BASELINE)
    *parents, last = place.strip("/").split("/")
    at(case, *parents)[last] = text
    found = findings(case, repository_schemas, repository_table)
    assert f"PGC018 {place} {text!r} is not an exact score from 0 to 1 in its one form" in found


def test_a_score_of_a_case_in_the_record_in_another_form_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    at(case, "expect", "record", "cases", 0, "scores", "reading-matches")["score"] = "1/1"
    found = findings(case, repository_schemas, repository_table)
    pointer = "/expect/record/cases/0/scores/reading-matches/score"
    assert any(line.startswith(f"PGC018 {pointer} ") for line in found), found


# ------------------------------------------------------------------ PGC019


def test_a_wrong_verdict_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    at(case, "expect")["passed"] = False
    found = findings(case, repository_schemas, repository_table)
    assert found == ["PGC019 /expect/passed `passed` is not what the rules give: True"]


def test_a_wrong_score_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    at(case, "expect", "metrics", "reading-matches")["score"] = "0.3"
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1
    assert found[0].startswith("PGC019 /expect/metrics `metrics` is not what the rules give")


def test_a_wrong_member_of_the_record_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    at(case, "expect", "record")["failedRuns"] = 1
    found = findings(case, repository_schemas, repository_table)
    assert found == [
        "PGC019 /expect/record/failedRuns the record's `failedRuns` is not what the rules give: 0"
    ]


def test_a_case_score_with_the_wrong_outcome_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """A score of 0 that a metric answered is not a failed metric, and the record says which."""
    case = load(THIRD)
    kept = at(case, "expect", "record", "cases", 1, "scores", "reading-matches")
    assert kept == {"outcome": "answered", "score": "0", "output": {"score": 0}}
    kept["outcome"] = "failed"
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1
    assert found[0].startswith("PGC019 /expect/record/cases the record's `cases` is not"), found


def test_a_regression_at_exactly_its_limit_is_not_one(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The committed case holds a metric 0.05 below its baseline; claiming it regressed fails."""
    case = load(BASELINE)
    at(case, "expect", "metrics", "reading-close")["regressed"] = True
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1
    assert found[0].startswith("PGC019 /expect/metrics")


# ------------------------------------------------------------------ integral decimals


def _policy(case: Json) -> Json:
    manifests = at(given(case), "manifests")
    found = [at(m) for m in manifests.values() if at(m).get("kind") == "Policy"]
    assert len(found) == 1
    return at(found[0], "spec")


def _latency(case: Json, value: JsonValue) -> None:
    at(given(case), "observations", "vial-1")["latency"] = value


def _cost(case: Json, value: JsonValue) -> None:
    at(given(case), "observations", "vial-1", "cost")["amount"] = value


def _cost_budget(case: Json, value: JsonValue) -> None:
    suite = at(given(case), "manifests", "evals/ph-accuracy.yaml", "spec")
    at(suite, "budgets", "costPerCase")["amount"] = value


def _canary_minimum(case: Json, value: JsonValue) -> None:
    at(_policy(case), "canary")["minRuns"] = value


def _drift_minimum(case: Json, value: JsonValue) -> None:
    at(_policy(case), "gates", "drift")["minRuns"] = value


# Each field with the case it is set in, the value the case gives, and a value that changes
# what the rules give: the second must make the same finding however it is written.
INTEGRAL = [
    (THIRD, _latency, 1200, 1600),
    (THIRD, _cost, 2, 5),
    ("eval-cost-budget-compared-without-dividing", _cost_budget, 2, 100),
    ("eval-canary-window-at-every-threshold-promotes", _canary_minimum, 4, 5),
    (DRIFT_BREACH := "eval-drift-fall-beyond-max-drift-breaches", _drift_minimum, 2, 3),
]


@pytest.mark.parametrize("integral", INTEGRAL)
def test_an_integral_decimal_means_what_its_integer_means(
    integral: tuple[str, Callable[[Json, JsonValue], None], int, int],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """`750` and `750.0` are the same JSON number: a latency, a cost, a budget and a minimum
    count of a canary window or a drift window mean the same either way.

    Read as an integer only, `750.0` was a latency of 0, a cost of 0, a budget that never
    held and a minimum of one run, so that a wrong expectation passed.
    """
    identifier, seed, given_value, other = integral
    case = load(identifier)

    def places(value: JsonValue) -> list[str]:
        """Where the findings are, apart from the rules a case of canaries or drift cites."""
        seed(case, value)
        found = findings(case, repository_schemas, repository_table)
        return [" ".join(line.split()[:2]) for line in found if not line.startswith("PGC017")]

    assert places(given_value) == []
    assert places(Decimal(f"{given_value}.0")) == []
    as_integer = places(other)
    assert as_integer, f"{other} changes nothing in {identifier}"
    assert places(Decimal(f"{other}.0")) == as_integer


# ------------------------------------------------------------------ leap seconds


def _run_in_a_leap_second(case: Json) -> None:
    runs = at(given(case), "timeline")["runs"]
    assert isinstance(runs, list)
    run = next(at(item) for item in runs if at(item)["run"] == "run-0004")
    run["at"] = "2026-03-02T23:59:60Z"


def _from_in_a_leap_second(case: Json) -> None:
    at(given(case), "timeline")["from"] = "2026-03-01T23:59:60Z"


def _until_in_a_leap_second(case: Json) -> None:
    at(given(case), "timeline")["until"] = "2026-03-04T23:59:60Z"


def _window_in_a_leap_second(case: Json) -> None:
    at(case, "expect", "breaches", 0, "window")["start"] = "2026-03-02T23:59:60Z"


@pytest.mark.parametrize(
    ("seed", "place"),
    [
        (_run_in_a_leap_second, "`at` of run "),
        (_from_in_a_leap_second, "`timeline.from`"),
        (_until_in_a_leap_second, "`timeline.until`"),
        (_window_in_a_leap_second, "the `start` of the window of breach 0"),
    ],
)
def test_a_time_within_a_leap_second_is_a_finding(
    seed: Callable[[Json], None],
    place: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """A leap second, which the schema of a timestamp admits, is refused, not misplaced.

    Read as the next midnight, a run that ended at 23:59:60 fell into the next window, so
    that the expectation of the unchanged case still passed.
    """
    case = load(DRIFT_BREACH)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(
        line.startswith(f"PGC016 /given {place}")
        and "is a time within a leap second, which a case does not give" in line
        for line in found
    ), found
    assert not any("does not end after it begins" in line for line in found), found


# ------------------------------------------------------------------ types in files

SCORE_TYPE = (
    '{"type": "object", "properties": {"score": {"type": "number", "minimum": 0, '
    '"maximum": 1}}, "required": ["score"], "additionalProperties": false}'
)


def _output_in_a_file(case: Json, files: Json) -> None:
    """The skill of the metric declares its output by a reference to a schema file."""
    skill = at(given(case), "manifests", "skills/match-reading.yaml", "spec")
    skill["output"] = {"$ref": "../types/score.schema.json"}
    given(case)["files"] = files


def test_an_output_type_in_a_schema_file_is_resolved_among_the_files(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The answers are valid against the type the reference leads to, so they score."""
    case = load(THIRD)
    _output_in_a_file(case, {"types/score.schema.json": SCORE_TYPE})
    assert findings(case, repository_schemas, repository_table) == []


def test_an_output_type_in_a_schema_file_still_rejects_an_invalid_answer(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """An answer the type in the file rejects is `output-invalid`, scored 0."""
    case = load(THIRD)
    _output_in_a_file(case, {"types/score.schema.json": SCORE_TYPE})
    at(given(case), "answers", 0)["output"] = {"score": 1, "colour": "red"}
    found = findings(case, repository_schemas, repository_table)
    assert found and all(line.startswith("PGC019") for line in found), found


@pytest.mark.parametrize(
    "files",
    [
        {},
        {"types/score.schema.json": "not json"},
        {"types/score.schema.json": "[]"},
        {"types/score.schema.json": {"type": "bytes", "base64": "e30="}},
        {"types/other.schema.json": SCORE_TYPE},
    ],
)
def test_an_output_type_that_does_not_resolve_is_a_finding(
    files: Json, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """A reference that leads to no schema file of the case is reported, not scored 0."""
    case = load(THIRD)
    _output_in_a_file(case, files)
    found = findings(case, repository_schemas, repository_table)
    assert found == [
        "PGC016 /given the output type of the skill of the metric 'reading-matches' cannot be "
        "used: the reference '../types/score.schema.json' does not resolve among the files"
    ]


def test_a_reference_inside_a_schema_file_is_resolved_relative_to_it(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    outer = '{"$ref": "parts/score.schema.json#/$defs/Score"}'
    inner = '{"$defs": {"Score": ' + SCORE_TYPE + "}}"
    files: Json = {"types/score.schema.json": outer, "types/parts/score.schema.json": inner}
    _output_in_a_file(case, files)
    assert findings(case, repository_schemas, repository_table) == []
    del files["types/parts/score.schema.json"]
    found = findings(case, repository_schemas, repository_table)
    assert (
        len(found) == 1 and "'parts/score.schema.json#/$defs/Score' does not resolve" in (found[0])
    ), found


SCHEMA_FILE = "eval-judge-output-type-in-a-schema-file"


def _type_file(case: Json) -> Json:
    files = at(given(case), "files")
    text = files["types/verdict.schema.json"]
    assert isinstance(text, str)
    document = load_json(text)
    assert isinstance(document, dict)
    return document


def _unusable_member(case: Json) -> None:
    """A member the answers never give has a type that does not exist."""
    document = _type_file(case)
    at(document, "properties")["missing"] = {"type": "invalid-type"}
    at(given(case), "files")["types/verdict.schema.json"] = json.dumps(document)


def _unusable_file(case: Json) -> None:
    at(given(case), "files")["types/verdict.schema.json"] = '{"type": "invalid-type"}'


def _unusable_definition(case: Json) -> None:
    """The reference names a definition of the file, and another definition is broken."""
    skill = at(given(case), "manifests", "skills/judge-reading.yaml", "spec")
    skill["output"] = {"$ref": "../types/verdict.schema.json#/$defs/verdict"}
    document = _type_file(case)
    defs: Json = {"verdict": copy.deepcopy(document), "other": {"minimum": "zero"}}
    at(given(case), "files")["types/verdict.schema.json"] = json.dumps({"$defs": defs})


@pytest.mark.parametrize("seed", [_unusable_member, _unusable_file, _unusable_definition])
def test_a_schema_file_that_is_not_a_schema_is_a_finding(
    seed: Callable[[Json], None],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """A file a type refers to is checked as a schema itself, whether or not an answer ever
    reaches its broken part; checking it before applying it keeps the checker from failing.

    Followed but not checked, the first file let every answer through and the second made
    the checker stop on an unknown type.
    """
    case = load(SCHEMA_FILE)
    assert findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    prefix = (
        "PGC016 /given the output type of the skill of the metric 'reading-plausible' cannot "
        "be used: the file the reference '../types/verdict.schema.json"
    )
    assert len(found) == 1, found
    assert found[0].startswith(prefix), found
    assert "leads to is not a usable schema: not a JSON Schema 2020-12: " in found[0], found


def test_a_cycle_of_references_ends(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """References that lead back to each other are followed once each, and a type that
    never ends rejects every answer, which then scores 0, rather than stopping the checker."""
    case = load(SCHEMA_FILE)
    defs = {"a": {"$ref": "#/$defs/b"}, "b": {"$ref": "#/$defs/a"}}
    cycle = json.dumps({"$defs": defs, "$ref": "#/$defs/a"})
    at(given(case), "files")["types/verdict.schema.json"] = cycle
    found = findings(case, repository_schemas, repository_table)
    assert found, found
    assert all(line.startswith("PGC019 /expect/") for line in found), found


# ------------------------------------------------------------------ coverage


def suite_case(identifier: str, kind: str, rules: list[str]) -> SuiteCase:
    document: Json = {"id": identifier, "type": kind, "rules": list(rules)}
    return SuiteCase(identifier, f"conformance/cases/{kind}/{identifier}.yaml", document)


def test_rules_of_evaluation_count_only_when_an_eval_case_cites_them() -> None:
    cases = [
        suite_case("eval-a", "eval", ["H-EVAL-1", "H-TRIG-1"]),
        suite_case("http-a", "http", ["H-EVAL-2", "H-TRIG-2"]),
    ]
    assert host_citations(cases) == {"H-EVAL-1": ["eval-a"], "H-TRIG-2": ["http-a"]}


def test_a_rule_of_evaluation_without_an_eval_case_is_a_problem() -> None:
    rules = {"H-EVAL-1": "semantics/host/evaluation.md", "H-EVAL-2": "semantics/host/x.md"}
    citing = host_citations([suite_case("eval-a", "eval", ["H-EVAL-1"])])
    problems = host_rule_problems(rules, EngineTested({}, []), citing)
    assert problems == ["H-EVAL-2 is cited by no eval case and not listed as engine-tested"]


def test_unreadable_cases_and_cases_without_records_are_findings(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    shutil.rmtree(root / EVAL_CASES)
    (root / EVAL_CASES).mkdir()
    (root / EVAL_CASES / "eval-broken.yaml").write_text("a: [\n", encoding="utf-8")
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = _rendered(report.findings)
    assert report.cases == 1
    assert any(line.startswith(f"{EVAL_CASES}eval-broken.yaml") for line in rendered), rendered
    assert f"{EVAL_CASES}: PGC016 the 1 eval cases give no record or no answer" in rendered


# ------------------------------------------------------------------ independent scenarios


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("eval-independent-mean-one-third.yaml", True),
        ("http-independent-canary-zero-percent.yaml", False),
        ("decide-independent-shadow-skill-suppressed.yaml", False),
        ("README.md", False),
        ("nested/eval-independent-x.yaml", False),
    ],
)
def test_independent_eval_scenarios_are_found_by_name(name: str, expected: bool) -> None:
    assert is_independent_eval(INDEPENDENT_EVALS + name) is expected
    assert not is_independent_eval(EVAL_CASES + "eval-independent-mean-one-third.yaml")


def test_no_independent_eval_scenario_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    shutil.rmtree(root / INDEPENDENT_EVALS)
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.independent == 0
    assert _rendered(report.findings) == [
        f"{INDEPENDENT_EVALS}: PGC016 there is no independent eval scenario"
    ]
    assert main(["--root", str(root), "evals"]) == 1


def test_a_wrong_independent_expectation_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    path = INDEPENDENT_EVALS + "eval-independent-mean-one-third.yaml"
    text = (root / path).read_text(encoding="utf-8")
    assert text.count("      score: 1/3\n") == 1
    (root / path).write_text(text.replace("      score: 1/3\n", "      score: 1/4\n"), "utf-8")
    broken = INDEPENDENT_EVALS + "eval-independent-broken.yaml"
    (root / broken).write_text("a: [\n", encoding="utf-8")
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = _rendered(report.findings)
    assert any(line.startswith(f"{path}#/expect/metrics: PGC019") for line in rendered), rendered
    assert any(line.startswith(broken) for line in rendered), rendered
    assert report.independent >= 2


def test_a_wrong_standard_answer_of_an_independent_scenario_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    path = INDEPENDENT_EVALS + "eval-independent-std-path-match-similarity.yaml"
    text = (root / path).read_text(encoding="utf-8")
    assert text.count("        score: 0.666666\n") == 1
    (root / path).write_text(
        text.replace("        score: 0.666666\n", "        score: 0.5\n"), "utf-8"
    )
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert any(f.path == path and f.code.value == "PGC020" for f in report.findings), _rendered(
        report.findings
    )
