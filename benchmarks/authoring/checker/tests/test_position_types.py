"""PGV023 in every language: the type a position requires of its expression."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from authoring_checker import check_solution
from authoring_checker.inference import fits, infer, kind_of_result
from authoring_checker.languages import language
from authoring_checker.static import check_static

from .conftest import LANGUAGES, SPEC_ROOT, assert_diagnostics, dump, write_task

STRING: Any = {"type": "string"}
NUMBER: Any = {"type": "number"}
INPUT: Any = {
    "type": "object",
    "properties": {
        "ph": NUMBER,
        "vialId": STRING,
        "group": STRING,
        "at": {"type": "string", "format": "date-time"},
        "vials": {"type": "array", "items": STRING},
        "flags": {"type": "array", "items": {"type": "boolean"}},
        "sampler": {
            "type": "object",
            "properties": {"name": STRING},
            "required": ["name"],
            "additionalProperties": False,
        },
        "remark": {"type": ["string", "null"]},
        "note": STRING,
    },
    "required": ["ph", "vialId", "group", "at", "vials", "flags", "sampler", "remark"],
    "additionalProperties": False,
}

# The same expression written in each language.
EXPRESSIONS: dict[str, dict[str, str]] = {
    "comparison": {
        "cel": "${ input.ph < 7.0 }",
        "jsonata": "${ input.ph < 7 }",
        "jmespath": "${ input.ph < `7` }",
    },
    "conjunction": {
        "cel": '${ input.ph < 7.0 && input.vialId == "V-1" }',
        "jsonata": '${ input.ph < 7 and input.vialId = "V-1" }',
        "jmespath": "${ input.ph < `7` && input.vialId == 'V-1' }",
    },
    "number": {"cel": "${ 7 }", "jsonata": "${ 7 }", "jmespath": "${ `7` }"},
    "string": {"cel": '${ "x" }', "jsonata": '${ "x" }', "jmespath": "${ 'x' }"},
    "list": {"cel": "${ [1, 2] }", "jsonata": "${ [1, 2] }", "jmespath": "${ `[1, 2]` }"},
    "sum": {"cel": "${ input.ph + 1.0 }", "jsonata": "${ input.ph + 1 }", "jmespath": ""},
}


def expression(name: str, lang: str) -> str:
    return EXPRESSIONS[name][lang]


def plain(path: str) -> str:
    return f"${{ {path} }}"


def process(steps: dict[str, Any]) -> Any:
    return {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Process",
        "metadata": {"name": "main", "version": "1.0.0"},
        "spec": {"input": INPUT, "output": {}, "start": "first", "steps": steps},
    }


def branch(when: str) -> Any:
    return {
        "first": {
            "kind": "branch",
            "cases": [{"when": when, "next": "done"}],
            "default": "done",
        },
        "done": {"kind": "end", "output": {}},
    }


def map_items(items: str) -> Any:
    body: Any = {"start": "inner", "steps": {"inner": {"kind": "end", "output": {}}}}
    return {
        "first": {"kind": "map", "items": items, "body": body, "next": "done"},
        "done": {"kind": "end", "output": {}},
    }


def wait(until: dict[str, Any]) -> Any:
    return {
        "first": {"kind": "wait", "until": until, "next": "done"},
        "done": {"kind": "end", "output": {}},
    }


def human(assignee: str) -> Any:
    return {
        "first": {
            "kind": "human",
            "title": "Check",
            "form": {"type": "object", "additionalProperties": False},
            "assignees": [assignee],
            "next": "done",
        },
        "done": {"kind": "end", "output": {}},
    }


def title(expression: str) -> Any:
    steps = human("group:lab-technicians")
    steps["first"]["title"] = expression
    return steps


def instructions(expression: str) -> Any:
    steps = human("group:lab-technicians")
    steps["first"]["instructions"] = expression
    return steps


def end_message(expression: str) -> Any:
    return {"first": {"kind": "end", "fail": {"error": "rejected", "message": expression}}}


def on_error_message(expression: str) -> Any:
    steps = wait({"type": "duration", "duration": "1m"})
    steps["first"]["onError"] = {"error": "rejected", "message": expression}
    return steps


def wait_condition(expression: str) -> Any:
    return wait({"type": "condition", "condition": expression, "every": "1m"})


def wait_timestamp(expression: str) -> Any:
    return wait({"type": "timestamp", "timestamp": expression})


POSITIONS: list[tuple[str, Any, str]] = [
    ("branch", branch, "/spec/steps/first/cases/0/when"),
    ("map", map_items, "/spec/steps/first/items"),
    ("wait-condition", wait_condition, "/spec/steps/first/until/condition"),
    ("wait-timestamp", wait_timestamp, "/spec/steps/first/until/timestamp"),
    ("assignee", human, "/spec/steps/first/assignees/0"),
    ("title", title, "/spec/steps/first/title"),
    ("instructions", instructions, "/spec/steps/first/instructions"),
    ("end-message", end_message, "/spec/steps/first/fail/message"),
    ("on-error-message", on_error_message, "/spec/steps/first/onError/message"),
]
TEXTS = ("title", "instructions", "end-message", "on-error-message")

# For each position: expressions that have the type it requires, and expressions that do not.
FITTING = {
    "branch": ["comparison", "conjunction", "@true"],
    "map": ["input.vials", "list"],
    "wait-condition": ["comparison", "@false"],
    "wait-timestamp": ["input.at"],
    "assignee": ["input.group", "string"],
    **{key: ["input.vialId", "string", "input.ph", "number", "comparison"] for key in TEXTS},
}
NOT_FITTING = {
    "branch": ["number", "string", "input.ph", "input.vialId", "list", "sum"],
    "map": ["input.vialId", "number", "comparison"],
    "wait-condition": ["number", "input.ph", "string"],
    "wait-timestamp": ["input.vialId", "string", "number"],
    "assignee": ["input.ph", "number", "comparison"],
    **{key: ["input.vials", "list", "input.sampler", "@null"] for key in TEXTS},
}


def written(name: str, lang: str) -> str:
    if name.startswith("@"):
        literal = name[1:]
        return f"${{ `{literal}` }}" if lang == "jmespath" else f"${{ {literal} }}"
    if name in EXPRESSIONS:
        return EXPRESSIONS[name][lang]
    return plain(name)


def run(manifest: Any, lang: str, given: Any = None) -> list[tuple[str, str]]:
    result = check_static(
        {"p.yaml": manifest},
        language(lang),
        SPEC_ROOT,
        given_scopes={"p.yaml": given} if given else None,
    )
    assert_diagnostics(result.diagnostics)
    return sorted((str(d["code"]), str(d["pointer"])) for d in result.diagnostics)


CASES = [
    (position, build, pointer, name, fitting)
    for position, build, pointer in POSITIONS
    for fitting, names in ((True, FITTING[position]), (False, NOT_FITTING[position]))
    for name in names
]


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize(
    ("position", "build", "pointer", "name", "fitting"),
    CASES,
    ids=[f"{c[0]}-{c[3]}-{'fits' if c[4] else 'does-not-fit'}" for c in CASES],
)
def test_the_type_a_position_requires(
    lang: str, position: str, build: Any, pointer: str, name: str, fitting: bool
) -> None:
    text = written(name, lang)
    if not text:  # JMESPath has no arithmetic.
        assert lang == "jmespath"
        return
    found = run(process(build(text)), lang)
    if fitting:
        assert found == [], (position, text)
    else:
        assert found == [("PGV023", pointer)], (position, text)


TEXT_POSITIONS = [(build, pointer) for name, build, pointer in POSITIONS if name in TEXTS]


@pytest.mark.parametrize(("build", "pointer"), TEXT_POSITIONS, ids=TEXTS)
@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Vial ${ input.vialId } at ${ input.ph }", None),
        ("Vials ${ input.vials }", "PGX216"),
        ("${ input.remark }", "PGV023"),
        ("${ input.remark == null ? 'none' : input.remark }", None),
        ("${ timestamp(input.at) }", "PGV023"),
        ("${ string(timestamp(input.at)) }", None),
        ("${ input.note }", "PGX205"),
        ("${ has(input.note) ? input.note : 'none' }", None),
    ],
)
def test_the_types_a_text_admits(build: Any, pointer: str, text: str, code: str | None) -> None:
    assert run(process(build(text)), "cel") == ([(code, pointer)] if code else [])


def test_a_member_of_the_payload_of_a_failure_may_be_absent() -> None:
    failure = {"error": "rejected", "payload": {"note": "${ input.note }"}}
    assert run(process({"first": {"kind": "end", "fail": failure}}), "cel") == []


TRIGGER_SCOPE: Any = {
    "trigger": {
        "type": "object",
        "properties": {
            "payload": {
                "type": "object",
                "properties": {"ph": NUMBER},
                "required": ["ph"],
                "additionalProperties": False,
            }
        },
        "required": ["payload"],
        "additionalProperties": False,
    }
}


def trigger(filter_: str) -> Any:
    return {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Trigger",
        "metadata": {"name": "t"},
        "spec": {
            "type": "event",
            "target": {"process": "main", "channel": "stable"},
            "topic": "lab.readings",
            "payload": TRIGGER_SCOPE["trigger"]["properties"]["payload"],
            "filter": filter_,
            "input": {"ph": "${ trigger.payload.ph }"},
        },
    }


TRIGGER_FILTERS = {
    "cel": ("${ trigger.payload.ph < 7.0 }", "${ trigger.payload.ph }"),
    "jsonata": ("${ trigger.payload.ph < 7 }", "${ trigger.payload.ph }"),
    "jmespath": ("${ trigger.payload.ph < `7` }", "${ trigger.payload.ph }"),
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_a_trigger_filter_is_a_bool(lang: str) -> None:
    good, bad = TRIGGER_FILTERS[lang]
    assert run(trigger(good), lang, TRIGGER_SCOPE) == []
    assert run(trigger(bad), lang, TRIGGER_SCOPE) == [("PGV023", "/spec/filter")]
    assert run(trigger(expression("number", lang)), lang, TRIGGER_SCOPE) == [
        ("PGV023", "/spec/filter")
    ]


# An expression whose type is not inferred: its values are checked on the behaviour cases.
UNKNOWN = {"jsonata": "${ $lookup(input, input.field)[0] }", "jmespath": "${ input.flags | [0] }"}
OUT = "processes/p.yaml"


def deferred_task(tmp_path: Path, value: Any) -> Path:
    data: Any = {
        "id": "t",
        "family": "create",
        "title": "A branch task",
        "expressions": True,
        "outputs": [OUT],
        "checks": {
            "behaviour": [
                {
                    "file": OUT,
                    "pointer": "/spec/steps/first/cases/0/when",
                    "types": dict[str, Any](),
                    "cases": [
                        {
                            "scope": {"input": {"flags": [value], "field": "flags"}},
                            "expect": value,
                        }
                    ],
                }
            ]
        },
    }
    return write_task(tmp_path / "task", data, {})


def deferred_manifest(lang: str, item: Any) -> str:
    properties = {"flags": {"type": "array", "items": item}, "field": STRING}
    data: Any = process(branch(UNKNOWN[lang]))
    data["spec"]["input"] = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    return dump(data)


@pytest.mark.parametrize("lang", ["jsonata", "jmespath"])
def test_a_condition_whose_type_is_not_inferred_is_checked_on_its_values(
    tmp_path: Path, lang: str
) -> None:
    good = check_solution(
        deferred_task(tmp_path / "good", True),
        lang,
        {OUT: deferred_manifest(lang, {"type": "boolean"})},
    )
    assert good.diagnostics == ()
    assert good.solved
    bad = check_solution(
        deferred_task(tmp_path / "bad", 7), lang, {OUT: deferred_manifest(lang, NUMBER)}
    )
    assert_diagnostics(list(bad.diagnostics))
    assert not bad.solved
    assert [(d["code"], d["pointer"]) for d in bad.diagnostics] == [
        ("PGV023", "/spec/steps/first/cases/0/when")
    ]
    assert "7" in str(bad.diagnostics[0]["message"])


@pytest.mark.parametrize(
    ("lang", "text", "kind"),
    [
        ("jsonata", '"a" & "b"', "string"),
        ("jsonata", "-input.ph", "number"),
        ("jsonata", '{"a": 1}', "object"),
        ("jsonata", "null", "null"),
        ("jsonata", "$not(input.x)", "bool"),
        ("jsonata", "$count(input.x)", "number"),
        ("jsonata", "$now()", "timestamp"),
        ("jsonata", "input.x ? 1 : 2", "number"),
        ("jsonata", "input.x ? 1 : 'a'", None),
        ("jsonata", "input.x ? 1", None),
        ("jsonata", "(1; true)", "bool"),
        ("jsonata", "input.x[0]", None),
        ("jsonata", "/a/", None),
        ("jsonata", "$unknown(1)", None),
        ("jsonata", "input.x ~> $string()", None),
        ("jsonata", "1 +", None),
        ("jmespath", "!(input.x)", "bool"),
        ("jmespath", "input.x && input.y", None),
        ("jmespath", "`true` && `false`", "bool"),
        ("jmespath", "length(input.x)", "number"),
        ("jmespath", "input.x[*].y", "list"),
        ("jmespath", "{a: input.x}", "object"),
        ("jmespath", "`null`", "null"),
        ("jmespath", "input.x | input.y", None),
        ("jmespath", "input.x[", None),
        ("cel", "1", None),
    ],
)
def test_inference(lang: str, text: str, kind: str | None) -> None:
    assert infer(lang, text, None) == kind


def test_kinds_of_schemas_and_values() -> None:
    assert infer("jsonata", "x", {"const": True}) == "bool"
    assert infer("jsonata", "x", {"type": "integer"}) == "number"
    assert infer("jsonata", "x", {"type": "object"}) == "object"
    assert infer("jsonata", "x", {"type": "null"}) == "null"
    assert infer("jsonata", "x", {"anyOf": []}) is None
    assert infer("jsonata", "x", True) is None
    assert kind_of_result("2026-01-02T03:04:05Z") == "timestamp"
    assert kind_of_result("2026-01-02") == "string"
    assert kind_of_result({"a": 1}) == "object"
    assert kind_of_result(None) == "null"
    assert fits("timestamp", "string")
    assert not fits("string", "timestamp")
