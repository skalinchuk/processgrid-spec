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
    assert report.rules == 15 + 13 + 15
    # Of the rules of canaries, H-ROLL-2 and H-ROLL-5 to H-ROLL-7.
    assert report.cited == 15 + 4 + 13
    assert report.analyses >= 8
    assert report.canary_windows >= 4
    assert report.assigned >= 24
    assert report.timelines >= 10
    assert report.windows > report.timelines
    assert report.breaches > 0
    assert report.unsampled > 0
    assert report.reevaluations > 0
    assert report.distributions > 0
    assert report.independent >= 20


def test_the_command_prints_what_it_counted(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(REPOSITORY_ROOT), "evals"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith("pgspec evals: 0 findings; ")
    assert " eval cases, " in last
    assert " runs of a canary assigned to it by their buckets, " in last
    assert " timelines of drift with " in last
    assert " rules of evaluation, of canaries and of drift cited, " in last
    assert last.endswith(" independent eval scenarios checked")


def test_the_rules_of_evaluation_are_read_from_the_chapters() -> None:
    rollouts = {f"H-ROLL-{n}" for n in range(1, 14)}
    drift = {f"H-DRIFT-{n}" for n in range(1, 16)}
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


PATHS = "eval-std-path-match-substitution-and-reorder"
TRIAGE = "bench/processes/triage.yaml"


def _steps_of(case: Json) -> Json:
    return at(given(case), "manifests", TRIAGE, "spec", "steps")


def _skill_step_calls_an_agent(case: Json) -> None:
    at(_steps_of(case), "draft")["kind"] = "skill"


def _step_calls_nothing(case: Json) -> None:
    at(_steps_of(case), "revise")["uses"] = "rewriter@^1"


def _step_outside_its_range(case: Json) -> None:
    at(_steps_of(case), "revise")["uses"] = "answerer@^2"


def _nested_step_calls_an_agent(case: Json) -> None:
    """A step inside the body of a `map` is a step of the process as well."""
    steps = _steps_of(case)
    again = {**at(steps, "revise"), "kind": "skill", "next": "done"}
    steps["revise"] = {
        "kind": "map",
        "items": "${ [input.question] }",
        "as": "question",
        "concurrency": 1,
        "body": {
            "start": "again",
            "steps": {
                "again": again,
                "done": {"kind": "end", "output": {"answer": "${ steps.again.output.answer }"}},
            },
        },
        "next": "reply",
    }


def _subprocess_with_a_wrong_step(case: Json) -> None:
    """What a reference of the target leads to is checked as the target is."""
    manifests = at(given(case), "manifests")
    child = copy.deepcopy(at(manifests, TRIAGE))
    at(child, "metadata")["name"] = "reviser"
    at(child, "spec", "steps", "draft")["kind"] = "skill"
    manifests["bench/processes/reviser.yaml"] = child
    revise = at(_steps_of(case), "revise")
    revise["kind"] = "subprocess"
    revise["uses"] = "reviser@^1"


def _path_through_no_step(case: Json) -> None:
    path = at(given(case), "observations", "reordered")["path"]
    assert isinstance(path, list)
    path.insert(1, "escalate")


@pytest.mark.parametrize(
    ("seed", "fragment"),
    [
        (
            _skill_step_calls_an_agent,
            "the step 'draft' of the Process 'triage' 1.0.0 uses 'answerer@^1', which is no "
            "Skill of the case, but an Agent (PGV016)",
        ),
        (_step_calls_nothing, "uses 'rewriter@^1', which is no Agent of the case (PGV015)"),
        (_step_outside_its_range, "uses 'answerer@^2', which is no Agent of the case (PGV015)"),
        (_nested_step_calls_an_agent, "the step 'again' of the Process 'triage' 1.0.0"),
        (_subprocess_with_a_wrong_step, "the step 'draft' of the Process 'reviser' 1.0.0"),
        (_path_through_no_step, "visits 'escalate', which is no step of the target"),
    ],
)
def test_a_target_whose_references_or_path_do_not_hold_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """A host runs only a target whose references resolve to manifests of the kinds their
    places take (PGV015, PGV016), and a path holds only steps of the process (H-EVAL-2)."""
    case = load(PATHS)
    assert findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


BRANCHES = "eval-drift-distribution-branch-shift-at-constant-score-breaches"


def drift_findings(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    """The findings about a case with a timeline, which cites the rules of drift that
    `findings` does not read."""
    rules = RULES | {f"H-DRIFT-{n}" for n in range(1, 16)}
    return [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in check_eval_case("case.yaml", case, schemas, table, rules)
    ]


def _live_run_through_no_step(case: Json) -> None:
    path = at(given(case), "timeline", "runs", 5, "observation")["path"]
    assert isinstance(path, list)
    path.insert(1, "escalate")


def _re_evaluated_run_through_no_step(case: Json) -> None:
    revised = copy.deepcopy(at(given(case), "observations", "revised"))
    revised["path"] = ["draft", "escalate", "reply"]
    at(given(case), "timeline")["reevaluations"] = [{"observations": {"revised": revised}}]


@pytest.mark.parametrize(
    ("seed", "fragment"),
    [
        (
            _live_run_through_no_step,
            "the path of run 5 of the timeline visits 'escalate', which is no step of the target",
        ),
        (
            _re_evaluated_run_through_no_step,
            "the path of the run of 'revised' in scheduled re-evaluation 0 visits 'escalate'",
        ),
    ],
)
def test_a_path_of_a_run_of_a_timeline_through_no_step_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """The live runs of a timeline and the runs of a scheduled re-evaluation are runs of the
    target too: their paths, which the measure `branches` reads, hold only its steps."""
    case = load(BRANCHES)
    assert drift_findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = drift_findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def _agent_with_a_missing_skill(case: Json) -> None:
    agent = at(given(case), "manifests", "agents/ph-reader-1.1.0.yaml", "spec")
    agent["skills"] = ["weigh-sample@^1"]


def test_a_skill_of_an_agent_target_that_does_not_resolve_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    _agent_with_a_missing_skill(case)
    found = findings(case, repository_schemas, repository_table)
    fragment = "skill 0 of the Agent 'ph-reader' 1.1.0 uses 'weigh-sample@^1', which is no Skill"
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


# ------------------------------------------------------------- runs that fail, gates, histories

CANCELLED = "eval-interrupted-cancelled-run-withdraws-an-earlier-pass"
UNOBTAINABLE = "eval-baseline-that-cannot-be-obtained-fails-the-suite"
TWO_SUITES = "eval-evaluation-gate-holds-the-verdict-of-each-suite"
SLOW = "eval-performance-gate-slow-successful-run-fails-it"
HISTORY = "eval-observation-derived-from-the-history-of-a-run"


def _gate(case: Json) -> Json:
    return at(given(case), "gate")


def _history(case: Json, record: str) -> list[JsonValue]:
    history = at(given(case), "histories")[record]
    assert isinstance(history, list)
    return history


def _interrupted_unknown(case: Json) -> None:
    at(given(case), "interrupted")["vial-9"] = "cancelled"


def _interrupted_observed(case: Json) -> None:
    observations = at(given(case), "observations")
    observations["vial-2"] = copy.deepcopy(observations["vial-1"])


def _interrupted_answered(case: Json) -> None:
    answers = given(case)["answers"]
    assert isinstance(answers, list)
    answers.append({"metric": "reading-matches", "record": "vial-2", "output": {"score": 1}})


def _interrupted_in_a_window(case: Json) -> None:
    given(case)["canary"] = {"channel": "stable"}


def _baseline_both(case: Json) -> None:
    at(given(case), "baseline")["scores"] = {"reading-matches": "1"}


def _baseline_part(case: Json) -> None:
    del at(given(case), "baseline", "interrupted")["vial-3"]


def _baseline_candidate_observed(case: Json) -> None:
    observation: Json = {
        "output": {"ph": Decimal("6.5")},
        "path": [],
        "toolCalls": [],
        "latency": 1,
        "tokens": {"input": 0, "output": 0},
        "cost": {"amount": 1, "currency": "EUR"},
    }
    at(given(case), "observations")["vial-1"] = observation


def _no_expected_gate(case: Json) -> None:
    del at(case, "expect")["gate"]


def _earlier_of_another_gate(case: Json) -> None:
    at(_gate(case), "earlier")["gate"] = "performance"


def _gate_not_required(case: Json) -> None:
    del at(_policy(case), "gates")["evaluation"]


def _gate_lists_no_suite_of_the_case(case: Json) -> None:
    suites = at(_policy(case), "gates", "evaluation")["suites"]
    assert isinstance(suites, list)
    suites.append("ph-missing")


def _gate_lists_a_suite_not_run(case: Json) -> None:
    del _gate(case)["suites"]


def _further_suite_does_not_hold(case: Json) -> None:
    del at(_gate(case), "suites", 0, "observations")["s-1"]


def _further_suite_with_a_baseline(case: Json) -> None:
    speed = at(given(case), "manifests", "evals/ph-speed.yaml", "spec")
    speed["baseline"] = {"channel": "stable"}


def _gate_with_a_timeline(case: Json) -> None:
    given(case)["timeline"] = {"from": "2026-03-02T00:00:00Z", "until": "2026-03-03T00:00:00Z"}


def _history_of_no_record(case: Json) -> None:
    histories = at(given(case), "histories")
    histories["vial-9"] = copy.deepcopy(histories["vial-1"])


def _history_of_another_input(case: Json) -> None:
    at(_history(case, "vial-1")[0], "input")["vial"] = "V-9"


def _history_without_an_end(case: Json) -> None:
    _history(case, "vial-1").pop()


def _history_that_ends_twice(case: Json) -> None:
    history = _history(case, "vial-1")
    history.insert(1, copy.deepcopy(history[-1]))


def _history_with_a_result_without_request(case: Json) -> None:
    history = _history(case, "vial-1")
    history[:] = [at(e) for e in history if at(e)["type"] != "agent.tool-call-requested"]


def _history_that_fails_a_completed_run(case: Json) -> None:
    _history(case, "vial-1")[-1] = {
        "type": "run.failed",
        "sequence": 12,
        "time": "2026-03-02T09:00:02.7499Z",
        "cause": 9,
        "error": {"type": "timeout"},
    }


SEEDS_FAILING = [
    (CANCELLED, _interrupted_unknown, "`interrupted` names 'vial-9', which is no record"),
    (CANCELLED, _interrupted_observed, "missing [], extra ['vial-2']"),
    (CANCELLED, _interrupted_answered, "an answer of 'reading-matches' for 'vial-2', which"),
    (CANCELLED, _interrupted_in_a_window, "the run of the suite fails, which a window of a"),
    (UNOBTAINABLE, _baseline_both, "`baseline` has not exactly one of `scores` and `interrupted`"),
    (UNOBTAINABLE, _baseline_part, "`baseline.interrupted` does not name every record"),
    (UNOBTAINABLE, _baseline_candidate_observed, "missing [], extra ['vial-1']"),
    (CANCELLED, _no_expected_gate, "`expect.gate` is missing: the case runs a gate"),
    (CANCELLED, _earlier_of_another_gate, "`gate.earlier` is no result of the evaluation gate"),
    (CANCELLED, _gate_not_required, "no one policy of the case with a evaluation gate"),
    (TWO_SUITES, _gate_lists_no_suite_of_the_case, "lists 'ph-missing', which is no suite"),
    (TWO_SUITES, _gate_lists_a_suite_not_run, "but the case runs ['ph-accuracy']"),
    (TWO_SUITES, _further_suite_does_not_hold, "the run of suite 0 of `gate.suites`: the"),
    (TWO_SUITES, _further_suite_with_a_baseline, "the further suite 'ph-speed' has a baseline"),
    (TWO_SUITES, _gate_with_a_timeline, "a case runs a gate, or gives a canary or a timeline"),
    (HISTORY, _history_of_no_record, "`histories` gives a history of 'vial-9', which is no"),
    (HISTORY, _history_of_another_input, "starts its run with another input than the record's"),
    (HISTORY, _history_without_an_end, "does not end with `run.completed` or `run.failed`"),
    (HISTORY, _history_that_ends_twice, "the history ends before its last event"),
    (HISTORY, _history_with_a_result_without_request, "follows no request of its call"),
    (HISTORY, _history_that_fails_a_completed_run, "ends with run.failed, which its observation"),
]


@pytest.mark.parametrize(("identifier", "seed", "fragment"), SEEDS_FAILING)
def test_a_run_that_fails_a_gate_or_a_history_that_does_not_hold_is_a_finding(
    identifier: str,
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(identifier)
    assert findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def test_an_expected_gate_without_a_gate_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    at(case, "expect")["gate"] = {"result": {"gate": "evaluation", "suites": {}}, "passes": False}
    found = findings(case, repository_schemas, repository_table)
    assert found == ["PGC016 /given `expect.gate` is given, but the case runs no gate"]


def _passed(case: Json) -> None:
    at(case, "expect")["passed"] = True


def _metrics_of_a_failed_run(case: Json) -> None:
    at(case, "expect")["metrics"] = {"reading-matches": {"score": "0.5", "passed": True}}


def _record_of_a_failed_run(case: Json) -> None:
    at(case, "expect")["record"] = {"runs": 2}


def _gate_that_passes(case: Json) -> None:
    at(case, "expect", "gate")["passes"] = True


def _gate_keeping_the_pass(case: Json) -> None:
    at(case, "expect", "gate", "result", "suites")["ph-accuracy"] = True


@pytest.mark.parametrize(
    ("seed", "pointer"),
    [
        (_passed, "/expect/passed"),
        (_metrics_of_a_failed_run, "/expect/metrics"),
        (_record_of_a_failed_run, "/expect/record"),
        (_gate_that_passes, "/expect/gate"),
        (_gate_keeping_the_pass, "/expect/gate"),
    ],
)
def test_a_run_that_fails_expected_to_score_is_a_finding(
    seed: Callable[[Json], None],
    pointer: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    """A run of a suite that fails has no score record, does not pass, and the gate stores
    `false` for it, which withdraws the earlier pass (H-EVAL-1, H-EVAL-15)."""
    case = load(CANCELLED)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert [line.split(" ", 2)[:2] for line in found] == [["PGC019", pointer]], found


def test_a_run_that_completes_without_its_metrics_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(THIRD)
    del at(case, "expect")["metrics"]
    found = findings(case, repository_schemas, repository_table)
    assert found == [
        "PGC019 /expect/metrics `metrics` is missing: the run of the suite completes with a "
        "score record"
    ]


def _counts_alone(case: Json) -> None:
    """The reading the review found: the failed runs within the rate, the latency ignored."""
    at(case, "expect", "gate")["passes"] = True


def _latency_unlimited(case: Json) -> None:
    del at(_policy(case), "gates", "performance")["latency"]


def _error_rate_unlimited(case: Json) -> None:
    del at(_policy(case), "gates", "performance")["maxErrorRate"]


def test_a_slow_run_that_succeeded_fails_the_performance_gate(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """Every threshold the gate gives must hold, and one it does not give limits nothing."""
    case = load(SLOW)
    _counts_alone(case)
    found = findings(case, repository_schemas, repository_table)
    assert [line.split(" ", 2)[:2] for line in found] == [["PGC019", "/expect/gate"]], found
    case = load(SLOW)
    _latency_unlimited(case)
    found = findings(case, repository_schemas, repository_table)
    assert any("'passes': True" in line for line in found), found
    case = load(SLOW)
    _error_rate_unlimited(case)
    assert findings(case, repository_schemas, repository_table) == []


@pytest.mark.parametrize(
    ("member", "value"),
    [
        ("latency", 2750),
        ("path", ["read"]),
        ("tokens", {"input": 650, "output": 27}),
        ("toolCalls", []),
    ],
)
def test_an_observation_that_is_not_derived_from_its_history_is_a_finding(
    member: str, value: JsonValue, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(HISTORY)
    at(given(case), "observations", "vial-1")[member] = value
    found = findings(case, repository_schemas, repository_table)
    assert any(
        line.startswith("PGC019 /given/observations/vial-1 the observation of 'vial-1' is not")
        for line in found
    ), found


def test_the_cost_of_a_run_is_not_derived_from_its_history(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The engine accounts for the cost; the history does not hold it (H-EVAL-2)."""
    case = load(HISTORY)
    at(given(case), "observations", "vial-1", "cost")["amount"] = 30
    found = findings(case, repository_schemas, repository_table)
    assert all(line.startswith("PGC019 /expect/record") for line in found), found


def test_a_history_with_a_wrong_pin_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(HISTORY)
    at(_history(case, "vial-2")[0], "process")["digest"] = "sha256:" + "0" * 64
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC008 /given/histories/vial-2/0") for line in found), found


def test_no_history_no_gate_and_no_failing_run_are_findings(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The checks of histories, gates and runs that fail count what they check, and a count
    of zero is a finding."""
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).iterdir():
        text = path.read_text(encoding="utf-8")
        if "\n  histories:" in text or "\n  gate:" in text or "interrupted:" in text:
            path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert (report.histories, report.gates, report.failed) == (0, 0, 0)
    rendered = _rendered(report.findings)
    for what in (
        "derives an observation from a history",
        "runs a gate",
        "has a run of a suite that fails",
    ):
        assert f"{EVAL_CASES}: PGC016 no eval case {what}" in rendered, rendered


# ------------------------------------------------------------------ canary histories

CHANGE = "eval-canary-history-change-ends-the-open-window"
REENABLED = "eval-canary-history-re-enabled-after-a-gap"


def history_findings(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    """The findings about a case with a canary history, which cites the rules of canaries
    that `findings` does not read."""
    rules = RULES | {f"H-ROLL-{n}" for n in range(1, 14)}
    return [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in check_eval_case("case.yaml", case, schemas, table, rules)
    ]


def _canary_history_of(case: Json) -> Json:
    return at(given(case), "canary", "history")


def _changes(case: Json) -> list[JsonValue]:
    changes = _canary_history_of(case)["analyses"]
    assert isinstance(changes, list)
    return changes


def _runs(case: Json) -> list[JsonValue]:
    runs = _canary_history_of(case)["runs"]
    assert isinstance(runs, list)
    return runs


def _windows_missing(case: Json) -> None:
    del case_expect(case)["windows"]


def _windows_without_history(case: Json) -> None:
    del at(given(case), "canary")["history"]


def _change_not_later(case: Json) -> None:
    at(_changes(case)[1])["at"] = "2026-03-02T09:00:00Z"


def _change_after_until(case: Json) -> None:
    at(_changes(case)[1])["at"] = "2026-03-02T11:00:00Z"


def _change_that_changes_nothing(case: Json) -> None:
    at(_changes(case)[1])["canary"] = copy.deepcopy(at(_changes(case)[0])["canary"])


def _first_change_removes(case: Json) -> None:
    del at(_changes(case)[0])["canary"]


def _change_without_the_suite(case: Json) -> None:
    at(_changes(case)[0], "canary")["suites"] = ["other-suite"]


def _policy_not_as_last_applied(case: Json) -> None:
    policy = at(given(case), "manifests", "policies/prod-canary.yaml", "spec")
    at(policy, "canary")["minRuns"] = 3


def _run_twice(case: Json) -> None:
    _runs(case).append(copy.deepcopy(_runs(case)[0]))


def _run_before_the_move(case: Json) -> None:
    at(_runs(case)[0])["at"] = "2026-03-02T08:59:00Z"


def _run_not_a_record(case: Json) -> None:
    at(_runs(case)[0])["run"] = "run-canary-371"


def _until_before_the_move(case: Json) -> None:
    _canary_history_of(case)["until"] = "2026-03-02T08:00:00Z"


def _leap_second(case: Json) -> None:
    _canary_history_of(case)["until"] = "2026-03-02T23:59:60Z"


@pytest.mark.parametrize(
    ("seed", "fragment"),
    [
        (_windows_missing, "`expect.windows` is missing: the canary has a history"),
        (_windows_without_history, "`expect.windows` is given, but the canary has no history"),
        (_change_not_later, "change 1 of the analysis is not later than the one before"),
        (_change_after_until, "change 1 of the analysis is not before `until`"),
        (_change_that_changes_nothing, "change 1 of the analysis changes nothing"),
        (_first_change_removes, "change 0 of the analysis changes nothing"),
        (_change_without_the_suite, "the analysis of change 0: the canary analysis of the"),
        (_policy_not_as_last_applied, "is not the policy as last applied"),
        (_run_twice, "the run 'run-canary-310' is given twice in the history"),
        (_run_before_the_move, "the run 'run-canary-310' ended at 2026-03-02T08:59:00Z, outside"),
        (_run_not_a_record, "the runs of the history are not the records of the dataset"),
        (_until_before_the_move, "the history does not end after the canary was set"),
        (_leap_second, "`history.until`, 2026-03-02T23:59:60Z, is a time within a leap second"),
    ],
)
def test_a_canary_history_that_does_not_hold_is_a_finding(
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(CHANGE)
    assert history_findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = history_findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def case_expect(case: Json) -> Json:
    value = case["expect"]
    assert isinstance(value, dict)
    return value


def _expected_windows(case: Json) -> list[JsonValue]:
    windows = case_expect(case)["windows"]
    assert isinstance(windows, list)
    return windows


def _window_anchored_at_the_move(case: Json) -> None:
    """The window the open one would have been had the change not ended it."""
    at(_expected_windows(case)[1], "window")["start"] = "2026-03-02T10:00:00Z"


def _discarded_run_counted(case: Json) -> None:
    runs = at(_expected_windows(case)[1])["runs"]
    assert isinstance(runs, list)
    runs.insert(0, "run-canary-338")


def _wrong_verdict(case: Json) -> None:
    at(_expected_windows(case)[0])["verdict"] = "promote"


def _window_left_out(case: Json) -> None:
    _expected_windows(case).pop(0)


@pytest.mark.parametrize(
    "seed",
    [_window_anchored_at_the_move, _discarded_run_counted, _wrong_verdict, _window_left_out],
)
def test_wrong_windows_of_a_canary_history_are_a_finding(
    seed: Callable[[Json], None],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(CHANGE)
    seed(case)
    found = history_findings(case, repository_schemas, repository_table)
    assert any(
        line.startswith("PGC019 /expect/windows `windows` is not what the rules") for line in found
    ), found


def test_the_top_expectation_is_that_of_the_last_window_with_runs(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The score record and verdict of `expect` are those of the last window with runs: the
    score of all the runs of the history is a finding."""
    case = load(CHANGE)
    at(case_expect(case), "metrics", "reading-plausible")["score"] = "19/20"
    found = history_findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC019 /expect/metrics") for line in found), found


def test_a_run_after_the_canary_ended_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """A window that aborts removes the canary: no run assigned to it ends afterwards."""
    case = load(REENABLED)
    _canary_history_of(case)["until"] = "2026-03-02T13:00:00Z"
    _runs(case).append({"run": "run-canary-371", "at": "2026-03-02T12:30:00Z"})
    dataset = given(case)["dataset"]
    assert isinstance(dataset, list)
    dataset.append({"id": "run-canary-371", "input": {}})
    observations = at(given(case), "observations")
    observations["run-canary-371"] = copy.deepcopy(observations["run-canary-364"])
    answers = given(case)["answers"]
    assert isinstance(answers, list)
    answers.append(
        {"metric": "reading-plausible", "record": "run-canary-371", "output": {"score": 1}}
    )
    found = history_findings(case, repository_schemas, repository_table)
    fragment = "the runs ['run-canary-371'] ended after the window that ended at"
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def test_a_history_whose_analysed_windows_have_no_run_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(REENABLED)
    _canary_history_of(case)["until"] = "2026-03-02T11:30:00Z"
    for run in _runs(case)[2:]:
        at(run)["at"] = "2026-03-02T11:20:00Z"
    case_expect(case)["windows"] = []
    found = history_findings(case, repository_schemas, repository_table)
    fragment = "no window of the history that the host analyses has a run to score"
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def test_no_canary_history_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).iterdir():
        if "\n    history:" in path.read_text(encoding="utf-8"):
            path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.canary_windows == 0
    rendered = _rendered(report.findings)
    message = "PGC016 no eval case gives a canary history whose windows could be derived"
    assert f"{EVAL_CASES}: {message}" in rendered, rendered
