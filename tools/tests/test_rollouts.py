"""Canaries: assignment and its test vectors, the coverage of their rules, and eval cases."""

import copy
from collections.abc import Callable
from decimal import Decimal
from typing import cast

import pytest

from pgspec.api import HTTP_CASES, Contract, load_contract
from pgspec.coverage import (
    CITING_TYPES_MARKER,
    CitingTypes,
    EngineTested,
    SuiteCase,
    citing_type,
    host_citations,
    host_rule_problems,
    miscited_rules,
    rule_citing_types,
)
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document, read_text
from pgspec.eval_cases import (
    EVAL_CASES,
    canary_verdict,
    check_eval_case,
    citation_findings,
    shown_by_types,
)
from pgspec.http_cases import check_http_case, fixed_run_ids, real_pins
from pgspec.repo import list_files
from pgspec.rollouts import (
    MINIMUM_VECTORS,
    VECTORS_MARKER,
    assigned_to_canary,
    assigned_version,
    bucket,
    channel_pointer,
    run_integer,
    vector_problems,
)
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

CHAPTER = REPOSITORY_ROOT / "semantics/host/rollouts.md"


def _chapter() -> str:
    return read_text(CHAPTER)


def test_the_bucket_is_the_hash_prefix_modulo_ten_thousand() -> None:
    # sha256("run-003551") begins with 7a0ab02614ef1b58, which is 8794034900000775000.
    assert run_integer("run-003551") == 8794034900000775000
    assert bucket("run-003551") == 5000


def test_a_bucket_at_the_threshold_runs_the_version_of_the_channel() -> None:
    assert not assigned_to_canary("run-003551", 50)
    assert assigned_to_canary("run-003743", 50)
    assert not assigned_to_canary("run-003617", 0)
    assert assigned_to_canary("run-025350", 100)
    assert assigned_to_canary("run-003026", Decimal("0.02"))
    assert not assigned_to_canary("run-003026", Decimal("0.01"))


def test_the_version_of_a_pointer() -> None:
    pointer: Json = {"version": "1.0.0", "canary": {"version": "1.1.0", "percentage": 50}}
    assert assigned_version(pointer, "run-003743") == "1.1.0"
    assert assigned_version(pointer, "run-003551") == "1.0.0"
    assert assigned_version("1.0.0", "run-003743") == "1.0.0"
    assert assigned_version({"version": "1.0.0", "shadow": "2.0.0"}, "run-003743") == "1.0.0"
    assert channel_pointer({"canary": {"percentage": True}}) == (None, None, None)


def test_the_table_of_the_chapter_is_computed_again() -> None:
    rows, problems = vector_problems(_chapter())
    assert problems == []
    assert rows >= MINIMUM_VECTORS


def _table(
    rows: list[str],
    header: str = "| Run | First eight bytes | Integer | Bucket | 0 % | 50 % | 100 % |",
) -> str:
    return "\n".join([VECTORS_MARKER, header, "| --- " * 7 + "|", *rows, ""])


def _row(run_id: str) -> str:
    integer = run_integer(run_id)
    cells = [
        f"`{run_id}`",
        f"`{integer:016x}`",
        str(integer),
        str(integer % 10_000),
        *("canary" if assigned_to_canary(run_id, p) else "version" for p in (0, 50, 100)),
    ]
    return "| " + " | ".join(cells) + " |"


_GOOD = [_row("run-003551")] + [_row(f"run-{n:06d}") for n in range(1, 10)]


def test_a_well_formed_table_has_no_problem() -> None:
    assert vector_problems(_table(_GOOD)) == (10, [])


@pytest.mark.parametrize(
    ("text", "cause"),
    [
        pytest.param("no table here", "no table of test vectors", id="missing"),
        pytest.param(VECTORS_MARKER + "\n\n", "has no header", id="empty"),
        pytest.param(_table([]), "0 test vectors", id="no-rows"),
        pytest.param(_table(_GOOD[:9]), "9 test vectors", id="too-few"),
        pytest.param(
            _table([*_GOOD[1:], _row("run-000011")]), "exactly at the threshold", id="no-threshold"
        ),
        pytest.param(
            _table([_GOOD[0].replace("| 5000 |", "| 5001 |"), *_GOOD[1:]]),
            "the bucket is 5001",
            id="wrong-bucket",
        ),
        pytest.param(
            _table([_GOOD[0].replace("8794034900000775000", "8794034900000775001"), *_GOOD[1:]]),
            "the integer is 8794034900000775001",
            id="wrong-integer",
        ),
        pytest.param(
            _table([_GOOD[0].replace("`7a0ab02614ef1b58`", "`7a0ab02614ef1b59`"), *_GOOD[1:]]),
            "the first eight bytes",
            id="wrong-bytes",
        ),
        pytest.param(
            _table([_GOOD[0].replace("| version | canary |", "| canary | canary |"), *_GOOD[1:]]),
            "run-003551 at 50 %: the table says canary, not version",
            id="wrong-assignment",
        ),
        pytest.param(
            _table(_GOOD, "| Run | First eight bytes | Integer | Bucket | 5 % | 50 % | 100 % |"),
            "no column for 0 %",
            id="no-zero-column",
        ),
        pytest.param(
            _table(_GOOD, "| Run | First eight bytes | Integer | Bucket | 0 % | 50 % | 99 % |"),
            "no column for 100 %",
            id="no-hundred-column",
        ),
        pytest.param(
            _table(_GOOD, "| Run | Bytes | Integer | Bucket | 0 % | 50 % | 100 % |"),
            "does not begin with the columns",
            id="wrong-header",
        ),
        pytest.param(
            _table(_GOOD, "| Run | First eight bytes | Integer | Bucket | 0 % | half | 100 % |"),
            "'half' is not a percentage",
            id="not-a-percentage",
        ),
        pytest.param(
            _table([_GOOD[0].rsplit("|", 2)[0] + "|", *_GOOD[1:]]),
            "does not have a cell for every column",
            id="short-row",
        ),
    ],
)
def test_each_fault_of_the_table_is_named(text: str, cause: str) -> None:
    _, problems = vector_problems(text)
    assert any(cause in problem for problem in problems), problems


# ------------------------------------------------------------------ coverage of the rules


def _suite_case(identifier: str, kind: str, rules: list[str]) -> SuiteCase:
    document: dict[str, JsonValue] = {"id": identifier, "type": kind, "rules": list(rules)}
    return SuiteCase(identifier, f"conformance/cases/{kind}/{identifier}.yaml", document)


def test_rules_of_rollouts_count_when_an_http_an_eval_or_a_decide_case_cites_them() -> None:
    cases = [
        _suite_case("http-a", "http", ["H-ROLL-1"]),
        _suite_case("eval-a", "eval", ["H-ROLL-2", "H-EVAL-1"]),
        _suite_case("decide-a", "decide", ["H-ROLL-3", "H-TRIG-1", "H-EVAL-2"]),
        _suite_case("validation-a", "validation", ["H-ROLL-4"]),
        _suite_case("expression-a", "expression", ["H-ROLL-5"]),
    ]
    assert host_citations(cases) == {
        "H-ROLL-1": ["http-a"],
        "H-ROLL-2": ["eval-a"],
        "H-EVAL-1": ["eval-a"],
        "H-ROLL-3": ["decide-a"],
    }


def test_a_rule_of_rollouts_without_a_case_is_a_problem() -> None:
    rules = {"H-ROLL-1": "semantics/host/rollouts.md", "H-ROLL-2": "semantics/host/rollouts.md"}
    citing = host_citations([_suite_case("decide-a", "decide", ["H-ROLL-1"])])
    problems = host_rule_problems(rules, EngineTested({}, []), citing)
    assert problems == [
        "H-ROLL-2 is cited by no http, eval or decide case and not listed as engine-tested"
    ]
    assert citing_type("H-EVAL-1") == "eval"
    assert citing_type("H-TRIG-1") == "http"


# ------------------------------------------------------------------ which cases show a rule

_ROLLOUTS = "semantics/host/rollouts.md"


def _shown_by() -> CitingTypes:
    return rule_citing_types({_ROLLOUTS: read_text(REPOSITORY_ROOT / _ROLLOUTS)})


def test_every_rule_of_rollouts_has_the_types_of_the_cases_that_show_it() -> None:
    shown_by = _shown_by()
    assert shown_by.problems == []
    assert set(shown_by.types) == {f"H-ROLL-{n}" for n in range(1, 14)}
    assert shown_by.types["H-ROLL-10"] == ("http",)
    assert shown_by.types["H-ROLL-2"] == ("http", "eval")
    assert shown_by.types["H-ROLL-12"] == ("decide",)
    assert shown_by_types(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT)) == shown_by.types


def test_a_rule_cited_by_a_case_that_cannot_show_it_does_not_count() -> None:
    """Moving the shadow rules of an http case to an eval case of a canary leaves them
    uncited, and the citation is reported."""
    shown_by = _shown_by()
    rules = dict.fromkeys(shown_by.types, _ROLLOUTS)
    moved = _suite_case("eval-canary", "eval", ["H-EVAL-7", "H-ROLL-7", "H-ROLL-10", "H-ROLL-11"])
    others = [_suite_case("http-a", "http", ["H-ROLL-1"])]
    citing = host_citations([moved, *others], shown_by.types)
    assert "H-ROLL-10" not in citing
    assert citing["H-ROLL-7"] == ["eval-canary"]
    problems = host_rule_problems(rules, EngineTested({}, []), citing, shown_by)
    assert "H-ROLL-10 is cited by no http case and not listed as engine-tested" in problems
    assert "H-ROLL-11 is cited by no http case and not listed as engine-tested" in problems
    assert miscited_rules([moved, *others], rules, shown_by.types) == [
        "eval-canary cites H-ROLL-10, which an eval case cannot show: http cases show it",
        "eval-canary cites H-ROLL-11, which an eval case cannot show: http cases show it",
    ]


def test_a_rule_of_rollouts_without_its_case_types_is_a_problem() -> None:
    rules = {"H-ROLL-1": _ROLLOUTS, "H-ROLL-2": _ROLLOUTS}
    shown_by = CitingTypes({"H-ROLL-1": ("http",), "H-ROLL-9": ("http",)}, [])
    citing = {"H-ROLL-1": ["http-a"], "H-ROLL-2": ["http-b"]}
    problems = host_rule_problems(rules, EngineTested({}, []), citing, shown_by)
    assert problems == [
        "H-ROLL-2 has no row in a table of the types of the cases that show it, which its "
        "chapter needs because cases of several types show its rules",
        "H-ROLL-9 is given the types of the cases that show it but defined nowhere",
    ]


def _citing_table(*rows: str) -> dict[str, str]:
    lines = ["**H-ROLL-1.** Text.", "", CITING_TYPES_MARKER, "| Rule | Cases |", "| --- | --- |"]
    return {_ROLLOUTS: "\n".join([*lines, *rows, "", "Text."]) + "\n"}


@pytest.mark.parametrize(
    ("rows", "problem"),
    [
        (["| `H-ROLL-1` | carrier pigeon |"], "a row of the case types that show a rule is"),
        (["| `H-ROLL-1` | http, ui |"], "a row of the case types that show a rule is"),
        (["| `H-ROLL-1` |  |"], "a row of the case types that show a rule is"),
        (["| `H-ROLL-1` | http |", "| `H-ROLL-1` | eval |"], "H-ROLL-1 is listed twice"),
        ([], "the table of the case types that show a rule is empty"),
    ],
)
def test_a_malformed_table_of_case_types_is_a_problem(rows: list[str], problem: str) -> None:
    read = rule_citing_types(_citing_table(*rows))
    assert any(found.startswith(f"{_ROLLOUTS}: {problem}") for found in read.problems), read


def test_an_eval_case_that_cites_a_rule_it_cannot_show_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """Read with the case types of the prefix, the citation passes; read with the table of
    the chapter, as `check_eval_cases` reads it, it is refused."""
    case = _load(_PROMOTES)
    rules = case["rules"]
    assert isinstance(rules, list)
    rules.extend(["H-ROLL-10", "H-ROLL-11"])
    every = _EVAL_RULES | {f"H-DRIFT-{n}" for n in range(1, 16)}
    assert check_eval_case("case.yaml", case, repository_schemas, repository_table, every) == []
    found = [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in citation_findings("case.yaml", case, every, _shown_by().types)
    ]
    n = len(rules)
    assert found == [
        f"PGC017 /rules/{n - 2} H-ROLL-10 is a rule that an eval case cannot show: http cases "
        "show it",
        f"PGC017 /rules/{n - 1} H-ROLL-11 is a rule that an eval case cannot show: http cases "
        "show it",
    ], found


# ------------------------------------------------------------------ eval cases of a canary

_EVAL = REPOSITORY_ROOT / EVAL_CASES
_PROMOTES = "eval-canary-window-promotes-a-passing-canary"
_EVAL_RULES = {f"H-EVAL-{n}" for n in range(1, 16)} | {f"H-ROLL-{n}" for n in range(1, 14)}

type Json = dict[str, JsonValue]


def _load(identifier: str) -> Json:
    document = load_document(_EVAL / f"{identifier}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(document)


def _at(case: Json, *path: str) -> Json:
    value: JsonValue = case
    for name in path:
        assert isinstance(value, dict)
        value = value[name]
    assert isinstance(value, dict)
    return value


def _eval_findings(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    return [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in check_eval_case("case.yaml", case, schemas, table, _EVAL_RULES)
    ]


def test_the_verdict_follows_the_runs_the_suite_and_the_error_rate() -> None:
    analysis: Json = {"minRuns": 4, "maxErrorRate": Decimal("0.25")}
    assert canary_verdict(analysis, {"runs": 3, "failedRuns": 0, "passed": True}) == "wait"
    assert canary_verdict(analysis, {"runs": 4, "failedRuns": 1, "passed": True}) == "promote"
    assert canary_verdict(analysis, {"runs": 4, "failedRuns": 2, "passed": True}) == "abort"
    assert canary_verdict(analysis, {"runs": 4, "failedRuns": 0, "passed": False}) == "abort"
    assert canary_verdict({"maxErrorRate": 0}, {"runs": 1, "failedRuns": 0, "passed": True}) == (
        "promote"
    )


def _drop_verdict(case: Json) -> None:
    del _at(case, "expect")["verdict"]


def _channel_without_that_canary(case: Json) -> None:
    _at(case, "given", "manifests", "environments/prod.yaml", "spec", "channels", "agents")[
        "ph-reader"
    ] = {"stable": "1.0.0"}


def _no_policy(case: Json) -> None:
    del _at(case, "given", "manifests")["policies/prod-canary.yaml"]


def _suite_not_listed(case: Json) -> None:
    _at(case, "given", "manifests", "policies/prod-canary.yaml", "spec", "canary")["suites"] = [
        "other-suite"
    ]


def _second_suite_for_the_canary(case: Json) -> None:
    manifests = _at(case, "given", "manifests")
    second = copy.deepcopy(_at(manifests, "evals/ph-live.yaml"))
    _at(second, "metadata")["name"] = "ph-live-too"
    manifests["evals/ph-live-too.yaml"] = second
    _at(manifests, "policies/prod-canary.yaml", "spec", "canary")["suites"] = [
        "ph-live",
        "ph-live-too",
    ]


def _record_with_expected(case: Json) -> None:
    dataset = _at(case, "given")["dataset"]
    assert isinstance(dataset, list) and isinstance(dataset[0], dict)
    dataset[0]["expected"] = {"ph": 6}


def _wrong_verdict(case: Json) -> None:
    _at(case, "expect")["verdict"] = "abort"


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        pytest.param(_drop_verdict, "PGC016 /given `expect.verdict` is missing", id="no-verdict"),
        pytest.param(
            _channel_without_that_canary,
            "PGC016 /given the channel 'stable' of 'ph-reader' has no canary of the version 1.1.0",
            id="no-canary",
        ),
        pytest.param(
            _no_policy, "PGC016 /given no one policy of the case with a canary", id="no-policy"
        ),
        pytest.param(
            _suite_not_listed,
            "PGC016 /given the canary analysis of the policy does not list the suite 'ph-live'",
            id="suite-not-listed",
        ),
        pytest.param(
            _suite_not_listed,
            "PGC016 /given the canary analysis lists 'other-suite', which is no suite",
            id="listed-suite-missing",
        ),
        pytest.param(
            _second_suite_for_the_canary,
            "PGC016 /given the canary analysis also runs 'ph-live-too' for the canary",
            id="second-suite",
        ),
        pytest.param(
            _record_with_expected,
            "PGC016 /given record 0 has `expected`",
            id="record-with-expected",
        ),
        pytest.param(
            _wrong_verdict,
            "PGC019 /expect/verdict `verdict` is not what the rules of canaries give: 'promote'",
            id="wrong-verdict",
        ),
    ],
)
def test_each_fault_of_a_canary_case_is_named(
    change: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = _load(_PROMOTES)
    assert _eval_findings(case, repository_schemas, repository_table) == []
    change(case)
    found = _eval_findings(case, repository_schemas, repository_table)
    assert any(line.startswith(fragment) for line in found), found


def _rename_run(case: Json, old: str, new: str) -> None:
    """Give the run ``old`` of a canary case the identifier ``new`` wherever the case names it."""
    given = _at(case, "given")
    dataset = given["dataset"]
    assert isinstance(dataset, list)
    for record in dataset:
        assert isinstance(record, dict)
        if record["id"] == old:
            record["id"] = new
    observations = _at(case, "given", "observations")
    observations[new] = observations.pop(old)
    answers = given["answers"]
    assert isinstance(answers, list)
    for answer in answers:
        assert isinstance(answer, dict)
        if answer["record"] == old:
            answer["record"] = new


def _first_record(case: Json) -> str:
    dataset = _at(case, "given")["dataset"]
    assert isinstance(dataset, list) and isinstance(dataset[0], dict)
    identifier = dataset[0]["id"]
    assert isinstance(identifier, str)
    return identifier


@pytest.mark.parametrize(
    ("run", "assigned"),
    [
        pytest.param("run-031524", True, id="bucket-999-below-the-cutoff"),
        pytest.param("run-031333", False, id="bucket-1000-at-the-cutoff"),
        pytest.param("run-025350", False, id="bucket-9999"),
    ],
)
def test_a_run_of_a_window_is_assigned_to_the_canary_by_its_bucket(
    run: str, assigned: bool, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The canary takes 10 %, so the cutoff is the bucket 1000: below it, the canary."""
    case = _load(_PROMOTES)
    assert bucket(run) in {999, 1000, 9999}
    _rename_run(case, _first_record(case), run)
    found = _eval_findings(case, repository_schemas, repository_table)
    expected = [
        f"PGC016 /given record 0, the run {run!r} of bucket {bucket(run)}, is assigned to the "
        "version of the channel at 10 %, not to its canary (H-ROLL-4)"
    ]
    assert found == ([] if assigned else expected)


def test_a_run_of_a_window_is_assigned_at_the_percentage_of_the_case(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """At 6.5 % the cutoff is the bucket 650: the runs of buckets 619 and 555 stay the
    canary's, and the run of bucket 962 is the version's."""
    case = _load(_PROMOTES)
    pointer = _at(
        case, "given", "manifests", "environments/prod.yaml", "spec", "channels", "agents"
    )["ph-reader"]
    assert isinstance(pointer, dict)
    _at(pointer, "stable", "canary")["percentage"] = Decimal("6.5")
    found = _eval_findings(case, repository_schemas, repository_table)
    assert [line for line in found if "assigned" in line] == [
        "PGC016 /given record 0, the run 'run-canary-143' of bucket 962, is assigned to the "
        "version of the channel at 6.5 %, not to its canary (H-ROLL-4)",
    ], found


def test_a_verdict_without_a_canary_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = _load("eval-mean-of-scores-is-an-exact-third")
    _at(case, "expect")["verdict"] = "promote"
    found = _eval_findings(case, repository_schemas, repository_table)
    assert found == ["PGC016 /given `expect.verdict` is given, but the case analyses no canary"]


# ------------------------------------------------------------------ http cases that fix a run


@pytest.fixture(scope="module")
def contract(repository_schemas: SchemaSet) -> Contract:
    loaded, problems = load_contract(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert problems == []
    assert loaded is not None
    loaded.schemas = repository_schemas
    return loaded


_ASSIGNED = "http-start-run-canary-assigned-by-the-bucket"


def _http(identifier: str) -> Json:
    document = load_document(REPOSITORY_ROOT / HTTP_CASES / f"{identifier}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(document)


def _http_findings(contract: Contract, case: Json) -> list[str]:
    found, _count, _cited = check_http_case(contract, "case.yaml", case)
    return [f"{f.code.value} {f.pointer} {f.message}" for f in found]


def _requests(case: Json) -> list[Json]:
    requests = _at(case, "given")["requests"]
    assert isinstance(requests, list) and all(isinstance(r, dict) for r in requests)
    return cast("list[Json]", requests)


def _responses(case: Json) -> list[Json]:
    responses = _at(case, "expect")["responses"]
    assert isinstance(responses, list) and all(isinstance(r, dict) for r in responses)
    return cast("list[Json]", responses)


def _on_another_operation(case: Json) -> None:
    get: Json = {"method": "GET", "path": "/runs", "as": "user:casey.lab", "runId": "run-000009"}
    _requests(case).append(get)
    _responses(case).append({"status": 200})


def _twice(case: Json) -> None:
    _requests(case)[1]["runId"] = "run-003743"


def _after_a_move(case: Json) -> None:
    move: Json = {
        "method": "PUT",
        "path": "/environments/prod/channels/process/sample-intake/stable",
        "as": "user:casey.lab",
        "body": {"version": "1.0.0"},
    }
    _requests(case).insert(0, move)
    _responses(case).insert(0, {"status": 200})


def _wrong_version(case: Json) -> None:
    _at(case, "expect")["responses"] = [_responses(case)[1], _responses(case)[0]]


def _schema_takes_either(case: Json) -> None:
    schema = _at(_responses(case)[0], "body", "schema", "properties")
    schema["process"] = {"type": "object"}


def _example_process(case: Json, position: int) -> Json:
    return _at(_responses(case)[position], "body", "example", "process")


def _schema_takes_both_real_pins(case: Json) -> None:
    """Both pins a host could answer with, each complete and real, in one `enum`."""
    both: list[JsonValue] = [_example_process(case, 0), _example_process(case, 1)]
    _at(_responses(case)[0], "body", "schema", "properties")["process"] = {"enum": both}


def _schema_takes_a_draft_too(case: Json) -> None:
    """The assigned pin and the real pin of 1.2.0, which no pointer of the channel names."""
    assigned = _example_process(case, 0)
    draft = _real_pins_of(case)["1.2.0"]
    _at(_responses(case)[0], "body", "schema", "properties")["process"] = {
        "enum": [assigned, draft]
    }


def _real_pins_of(case: Json) -> dict[str, Json]:
    path = str(_requests(case)[0]["path"])
    return real_pins(_at(case, "given"), path)


def _shows_a_pin_of_another_digest(case: Json) -> None:
    body = _at(_responses(case)[0], "body")
    fabricated = "sha256:" + "1" * 64
    _at(body, "schema", "properties", "process", "const")["digest"] = fabricated
    _at(body, "example", "process")["digest"] = fabricated


def _schema_takes_a_short_run(case: Json) -> None:
    """An identifier of at most ten characters: `run-003743`, and `run-003551` too."""
    properties = _at(_responses(case)[0], "body", "schema", "properties")
    properties["runId"] = {"type": "string", "maxLength": 10}


def _schema_pins_the_run_by_an_enum(case: Json) -> None:
    properties = _at(_responses(case)[0], "body", "schema", "properties")
    properties["runId"] = {"enum": ["run-003743"], "description": "The fixed run."}


def test_a_fixed_run_pinned_by_an_enum_of_one_value_is_no_finding(contract: Contract) -> None:
    case = _http(_ASSIGNED)
    _schema_pins_the_run_by_an_enum(case)
    assert _http_findings(contract, case) == []


def _unknown_channel(case: Json) -> None:
    request = _requests(case)[0]
    request["path"] = "/environments/prod/processes/sample-intake/channels/next/runs"


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        pytest.param(
            _on_another_operation,
            "PGC012 /given/requests/2/runId `runId` is given on a request to listRuns",
            id="not-a-start",
        ),
        pytest.param(
            _twice,
            "PGC012 /given/requests/1/runId the run 'run-003743' is a run of `given.runs` or of",
            id="twice",
        ),
        pytest.param(
            _after_a_move,
            "PGC012 /given/requests/1/runId the request follows a request that can move",
            id="after-a-move",
        ),
        pytest.param(
            _wrong_version,
            "PGC013 /expect/responses/0/body the run 'run-003743' is assigned to 1.1.0 by its "
            "bucket, but the body shows '1.0.0'",
            id="wrong-version",
        ),
        pytest.param(
            _schema_takes_either,
            "PGC013 /expect/responses/0/body/schema the schema of the body also accepts the "
            "other version 1.0.0",
            id="schema-takes-either",
        ),
        pytest.param(
            _unknown_channel,
            "PGC013 /expect/responses/0/body the given environment has no such channel",
            id="unknown-channel",
        ),
        pytest.param(
            _schema_takes_both_real_pins,
            "PGC013 /expect/responses/0/body/schema the schema of the body also accepts the pin "
            "of 1.0.0 of the registry",
            id="enum-of-both-real-pins",
        ),
        pytest.param(
            _schema_takes_a_draft_too,
            "PGC013 /expect/responses/0/body/schema the schema of the body also accepts the pin "
            "of 1.2.0 of the registry",
            id="enum-with-a-draft",
        ),
        pytest.param(
            _shows_a_pin_of_another_digest,
            "PGC013 /expect/responses/0/body the run 'run-003743' pins "
            '{"digest":"sha256:0faaa0e8',
            id="pin-of-another-digest",
        ),
        pytest.param(
            _schema_takes_a_short_run,
            "PGC013 /expect/responses/0/body/schema the schema of the body does not require "
            "`runId` to be 'run-003743' by `const`",
            id="run-id-of-at-most-ten-characters",
        ),
    ],
)
def test_each_fault_of_a_fixed_run_is_named(
    change: Callable[[Json], None], fragment: str, contract: Contract
) -> None:
    case = _http(_ASSIGNED)
    assert _http_findings(contract, case) == []
    change(case)
    found = _http_findings(contract, case)
    assert any(line.startswith(fragment) for line in found), found


_FRACTION = "http-start-run-canary-at-a-fraction-of-a-per-cent"


def _shows_another_run(case: Json) -> None:
    body = _at(_responses(case)[0], "body")
    _at(body, "schema", "properties")["runId"] = {"const": "run-777777"}
    _at(body, "example")["runId"] = "run-777777"


def _schema_takes_any_run(case: Json) -> None:
    _at(_responses(case)[0], "body", "schema", "properties")["runId"] = {"type": "string"}


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        pytest.param(
            _shows_another_run,
            "PGC013 /expect/responses/0/body the request fixes the run 'run-003026', but the "
            "body shows the run 'run-777777'",
            id="another-run",
        ),
        pytest.param(
            _schema_takes_any_run,
            "PGC013 /expect/responses/0/body/schema the schema of the body also accepts a run "
            "other than 'run-003026'",
            id="any-run",
        ),
    ],
)
def test_a_fixed_run_shows_its_identifier(
    change: Callable[[Json], None], fragment: str, contract: Contract
) -> None:
    case = _http(_FRACTION)
    assert _http_findings(contract, case) == []
    change(case)
    found = _http_findings(contract, case)
    assert any(line.startswith(fragment) for line in found), found


def _unfixed(case: Json) -> Json:
    """The case with the identifier of its first run left to the host."""
    del _requests(case)[0]["runId"]
    return _responses(case)[0]


def test_a_start_without_run_id_through_a_canary_expects_no_one_version(
    contract: Contract,
) -> None:
    """At 0.02 % the host's choice of the identifier decides the version, so a case that
    leaves the identifier to the host cannot expect the canary version."""
    case = _http(_FRACTION)
    _unfixed(case)
    found = _http_findings(contract, case)
    assert found == [
        "PGC013 /expect/responses/0/body/schema the request gives no `runId` and the canary "
        "takes 0.02 % of the runs, so the host's choice of the identifier decides between "
        "1.0.0 and 1.1.0, but the schema of the body rejects the other version 1.0.0"
    ], found


def test_a_start_without_run_id_with_an_equal_body_is_a_finding(contract: Contract) -> None:
    case = _http(_FRACTION)
    response = _unfixed(case)
    example = _at(response, "body", "example")
    response["body"] = {"match": "equal", "value": example}
    found = _http_findings(contract, case)
    assert any(
        line.startswith("PGC013 /expect/responses/0/body the request gives no `runId`")
        and line.endswith("the body shows 1.1.0 alone")
        for line in found
    ), found


def test_a_start_without_run_id_that_accepts_both_complete_pins_is_no_finding(
    contract: Contract,
) -> None:
    """An `enum` of the two real pins accepts whichever version the host's identifier gets."""
    case = _http(_FRACTION)
    response = _unfixed(case)
    pins = _real_pins_of(case)
    properties = _at(response, "body", "schema", "properties")
    properties["runId"] = {"type": "string"}
    properties["process"] = {"enum": [pins["1.0.0"], pins["1.1.0"]]}
    assert _http_findings(contract, case) == []


def test_a_start_without_run_id_that_fixes_the_digest_rejects_the_other_pin(
    contract: Contract,
) -> None:
    """A schema that admits any version with the canary's digest rejects the real pin of the
    version of the channel, whose digest is another."""
    case = _http(_FRACTION)
    response = _unfixed(case)
    properties = _at(response, "body", "schema", "properties")
    digest = _at(response, "body", "example", "process")["digest"]
    properties["runId"] = {"type": "string"}
    properties["process"] = {
        "type": "object",
        "properties": {"digest": {"const": digest}},
        "required": ["digest"],
    }
    found = _http_findings(contract, case)
    assert found == [
        "PGC013 /expect/responses/0/body/schema the request gives no `runId` and the canary "
        "takes 0.02 % of the runs, so the host's choice of the identifier decides between "
        "1.0.0 and 1.1.0, but the schema of the body rejects the other version 1.0.0"
    ], found


def test_a_start_without_run_id_that_accepts_either_version_is_no_finding(
    contract: Contract,
) -> None:
    case = _http(_FRACTION)
    response = _unfixed(case)
    properties = _at(response, "body", "schema", "properties")
    properties["runId"] = {"type": "string"}
    properties["process"] = {"type": "object"}
    assert _http_findings(contract, case) == []


@pytest.mark.parametrize("percentage", [0, 100])
def test_a_start_without_run_id_at_0_or_100_per_cent_may_show_its_version(
    percentage: int, contract: Contract
) -> None:
    """At 0 % and at 100 % no identifier changes the version, so the rule does not apply."""
    case = _http(_FRACTION)
    _unfixed(case)
    environment = _at(case, "given", "manifests", "environments/prod.yaml")
    channel = _at(environment, "spec", "channels", "processes", "sample-intake", "stable")
    _at(channel, "canary")["percentage"] = percentage
    found = _http_findings(contract, case)
    assert not any("the request gives no `runId`" in line for line in found), found


def test_a_run_of_the_given_runs_cannot_be_fixed_again(contract: Contract) -> None:
    case = _http(_ASSIGNED)
    _at(case, "given")["runs"] = [{"history": [{"type": "run.started", "runId": "run-003743"}]}]
    found = _http_findings(contract, case)
    assert any("PGC012 /given/requests/0/runId the run 'run-003743'" in line for line in found)


def test_the_requests_that_fix_a_run_are_counted() -> None:
    assert fixed_run_ids(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT)) >= 7
    assert fixed_run_ids(REPOSITORY_ROOT, []) == 0
