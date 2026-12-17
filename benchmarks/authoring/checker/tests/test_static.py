"""The static rules, on manifests given as data."""

from __future__ import annotations

from typing import Any

import pytest

from authoring_checker.languages import language
from authoring_checker.static import StaticResult, check_static

from .conftest import SPEC_ROOT, assert_diagnostics

STRING: Any = {"type": "string"}
NUMBER: Any = {"type": "number"}


def record(**properties: Any) -> Any:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def process(steps: dict[str, Any], start: str = "first", **spec: Any) -> Any:
    return {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Process",
        "metadata": {"name": "main", "version": "1.0.0"},
        "spec": {
            "input": record(vialId=STRING, ph=NUMBER),
            "output": {},
            **spec,
            "start": start,
            "steps": steps,
        },
    }


def skill(name: str, output: Any, version: str = "1.0.0", **spec: Any) -> Any:
    return {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Skill",
        "metadata": {"name": name, "version": version},
        "spec": {"output": output, **spec},
    }


MEASURE = skill("measure", record(ph=NUMBER), input=record(vialId=STRING))


def run(manifests: dict[str, Any], lang: str = "cel", files: Any = None) -> StaticResult:
    result = check_static(manifests, language(lang), SPEC_ROOT, files=files)
    assert_diagnostics(result.diagnostics)
    return result


def codes(result: StaticResult) -> list[tuple[str, str]]:
    return sorted((str(d["code"]), str(d["pointer"])) for d in result.diagnostics)


def end(output: Any) -> Any:
    return {"kind": "end", "output": output}


def test_reference_to_another_kind_and_unresolved() -> None:
    steps = {
        "first": {"kind": "agent", "uses": "measure@^1", "next": "second"},
        "second": {"kind": "skill", "uses": "mesure@^1", "next": "third"},
        "third": {"kind": "skill", "uses": "measure@^2", "next": "done"},
        "done": end({"ok": True}),
    }
    result = run({"p.yaml": process(steps), "s.yaml": MEASURE})
    assert codes(result) == [
        ("PGV015", "/spec/steps/second/uses"),
        ("PGV015", "/spec/steps/third/uses"),
        ("PGV016", "/spec/steps/first/uses"),
    ]
    second = next(d for d in result.diagnostics if d["pointer"] == "/spec/steps/second/uses")
    assert second["fix"] == {
        "description": "Refer to 'measure'.",
        "replacement": {"pointer": "/spec/steps/second/uses", "value": "measure@^1"},
    }


def test_long_name_and_empty_range() -> None:
    name = "a" * 64
    steps = {
        "first": {"kind": "skill", "uses": f"{name}@^1", "next": "second"},
        "second": {"kind": "skill", "uses": "measure@>=2.0.0 <1.0.0", "next": "done"},
        "done": end({}),
    }
    assert codes(run({"p.yaml": process(steps), "s.yaml": MEASURE})) == [
        ("PGV013", "/spec/steps/first/uses"),
        ("PGV014", "/spec/steps/second/uses"),
        ("PGV015", "/spec/steps/first/uses"),
        ("PGV015", "/spec/steps/second/uses"),
    ]


@pytest.mark.parametrize("range_", [">1.0.0 <1.0.1", "<0.0.0"])
def test_a_range_without_an_admissible_version_is_empty_whatever_the_package_holds(
    range_: str,
) -> None:
    steps = {"first": {"kind": "skill", "uses": f"measure@{range_}", "next": "done"}}
    steps["done"] = end({})
    assert codes(run({"p.yaml": process(steps), "s.yaml": MEASURE})) == [
        ("PGV014", "/spec/steps/first/uses"),
        ("PGV015", "/spec/steps/first/uses"),
    ]


def test_a_range_with_an_admissible_version_is_not_empty() -> None:
    steps = {"first": {"kind": "skill", "uses": "measure@>1.0.0 <1.0.2", "next": "done"}}
    steps["done"] = end({})
    assert codes(run({"p.yaml": process(steps), "s.yaml": MEASURE})) == [
        ("PGV015", "/spec/steps/first/uses"),
    ]


def test_unchecked_manifest_is_not_reported() -> None:
    steps = {"first": {"kind": "skill", "uses": "measure@^1", "next": "done"}, "done": end({})}
    result = check_static(
        {"p.yaml": process(steps)},
        language("cel"),
        SPEC_ROOT,
        unchecked_names=frozenset({"measure"}),
    )
    assert result.diagnostics == []


def test_scope_rules() -> None:
    steps = {
        "first": {
            "kind": "skill",
            "uses": "measure@^1",
            "with": {"vialId": "${ input.vialId }"},
            "next": "route",
            "onError": "failed",
        },
        "route": {
            "kind": "branch",
            "cases": [{"when": "${ steps.first.output.ph > 7.0 }", "next": "confirm"}],
            "default": "done",
        },
        "confirm": {
            "kind": "human",
            "title": "Confirm",
            "form": record(ok={"type": "boolean"}),
            "assignees": ["group:lab"],
            "next": "done",
        },
        "done": end(
            {
                "ok": "${ steps.confirm.output.ok }",
                "fault": "${ steps.first.error.type }",
                "later": "${ steps.failed.output }",
            }
        ),
        "failed": end({"ph": "${ steps.first.output.ph }", "type": "${ steps.first.error.type }"}),
    }
    result = run({"p.yaml": process(steps), "s.yaml": MEASURE})
    assert codes(result) == [
        ("PGV025", "/spec/steps/done/output/later"),
        ("PGV025", "/spec/steps/done/output/ok"),
        ("PGV025", "/spec/steps/failed/output/ph"),
        ("PGV026", "/spec/steps/done/output/fault"),
    ]
    spans = {d["pointer"]: d["span"] for d in result.diagnostics}
    assert spans["/spec/steps/done/output/ok"] == {"start": 3, "end": 16}


def test_failure_of_a_step_not_in_scope_that_has_a_handler() -> None:
    steps = {
        "first": {
            "kind": "branch",
            "cases": [{"when": "${ true }", "next": "done"}],
            "default": "measure",
        },
        "measure": {
            "kind": "skill",
            "uses": "measure@^1",
            "with": {"vialId": "${ input.vialId }"},
            "next": "done",
            "onError": "done",
        },
        "done": end({"fault": "${ steps.measure.error.type }"}),
    }
    assert codes(run({"p.yaml": process(steps), "s.yaml": MEASURE})) == [
        ("PGV026", "/spec/steps/done/output/fault")
    ]


def test_failure_handler_reads_the_error() -> None:
    steps = {
        "first": {
            "kind": "skill",
            "uses": "measure@^1",
            "with": {"vialId": "${ input.vialId }"},
            "next": "done",
            "onError": {"error": "failed", "message": "Failed: ${ steps.first.error.type }"},
        },
        "done": end({}),
    }
    spec: dict[str, Any] = {"errors": {"failed": {"description": "It failed."}}}
    assert codes(run({"p.yaml": process(steps, **spec), "s.yaml": MEASURE})) == []


def test_graph_rules() -> None:
    steps = {
        "first": {
            "kind": "map",
            "items": "${ input.vialId }",
            "as": "vial",
            "concurrency": 1,
            "body": {"start": "inner", "steps": {"inner": end("${ vial }"), "done": end({})}},
            "next": "inner",
        },
        "done": end({}),
        "spare": end({}),
        "loop": {
            "kind": "branch",
            "cases": [{"when": "${ 1 }", "next": "nowhere"}],
            "default": "done",
        },
    }
    assert codes(run({"p.yaml": process(steps, start="first")})) == [
        ("PGV023", "/spec/steps/first/items"),
        ("PGV029", "/spec/steps/done"),
        ("PGV029", "/spec/steps/first/body/steps/done"),
        ("PGV030", "/spec/steps/loop/cases/0/next"),
        ("PGV031", "/spec/steps/first/next"),
        ("PGV032", "/spec/steps/done"),
        ("PGV032", "/spec/steps/first/body/steps/done"),
        ("PGV032", "/spec/steps/loop"),
        ("PGV032", "/spec/steps/spare"),
    ]


def test_position_types() -> None:
    steps = {
        "first": {
            "kind": "branch",
            "cases": [{"when": "${ input.ph }", "next": "wait"}],
            "default": "wait",
        },
        "wait": {
            "kind": "wait",
            "until": {"type": "timestamp", "timestamp": "${ input.vialId }"},
            "next": "cond",
        },
        "cond": {
            "kind": "wait",
            "until": {"type": "condition", "condition": "${ input.vialId }"},
            "next": "ask",
        },
        "ask": {
            "kind": "human",
            "title": "Ask",
            "form": record(),
            "assignees": ["${ input.ph }", "${ 'group:' + input.vialId }"],
            "next": "done",
        },
        "done": end({}),
    }
    assert codes(run({"p.yaml": process(steps)})) == [
        ("PGV023", "/spec/steps/ask/assignees/0"),
        ("PGV023", "/spec/steps/cond/until/condition"),
        ("PGV023", "/spec/steps/first/cases/0/when"),
        ("PGV023", "/spec/steps/wait/until/timestamp"),
    ]


def test_a_value_of_assign_may_be_absent_and_a_whole_position_may_not() -> None:
    note: Any = {**record(note=STRING), "required": []}
    steps = {
        "first": {
            "kind": "set",
            "assign": {"note": "${ input.note }", "size": "${ size(input.note) }"},
            "next": "done",
        },
        "done": end("${ input.note }"),
    }
    main = process(
        steps,
        input=note,
        state=record(note=STRING, size={"type": "integer"}),
        initialState={"note": "", "size": 0},
    )
    assert codes(run({"p.yaml": main})) == [
        ("PGX205", "/spec/steps/done/output"),
        ("PGX205", "/spec/steps/first/assign/size"),
    ]


def test_output_types_of_every_kind() -> None:
    sub = process({"first": end({"n": 1})})
    sub["metadata"]["name"] = "child"
    sub["spec"]["output"] = record(n={"type": "integer"})
    child_input = {"vialId": "${ input.vialId }", "ph": "${ input.ph }"}
    agent = {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Agent",
        "metadata": {"name": "helper", "version": "1.0.0"},
        "spec": {"output": record(answer=STRING), "instructions": "Say ${ input.x }"},
    }
    steps = {
        "first": {"kind": "agent", "uses": "helper@^1", "next": "sub"},
        "sub": {"kind": "subprocess", "uses": "child@^1", "with": child_input, "next": "detached"},
        "detached": {
            "kind": "subprocess",
            "uses": "child@^1",
            "with": child_input,
            "mode": "detached",
            "next": "both",
        },
        "both": {
            "kind": "parallel",
            "branches": {
                "left": {
                    "start": "l",
                    "steps": {"l": end({"v": "${ steps.first.output.answer }"})},
                },
                "right": {"start": "r", "steps": {"r": end({"v": "${ input.vialId }"})}},
            },
            "next": "race",
        },
        "race": {
            "kind": "parallel",
            "join": "first",
            "branches": {
                "a": {"start": "x", "steps": {"x": end(1)}},
                "b": {"start": "y", "steps": {"y": end(2)}},
            },
            "next": "signal",
        },
        "signal": {
            "kind": "wait",
            "until": {"type": "signal", "signal": "go", "payload": record(go={"type": "boolean"})},
            "next": "pause",
        },
        "pause": {"kind": "wait", "until": {"type": "duration", "duration": "PT1M"}, "next": "set"},
        "set": {"kind": "set", "assign": {"count": "${ steps.sub.output.n }"}, "next": "done"},
        "done": end(
            {
                "a": "${ steps.first.output.answer }",
                "n": "${ steps.sub.output.n + 1 }",
                "run": "${ steps.detached.output.runId }",
                "left": "${ steps.both.output.left.v }",
                "race": "${ steps.race.output.branch == 'a' }",
                "go": "${ steps.signal.output.go }",
                "state": "${ state.count }",
                "text": "Count ${ state.count } of ${ steps.sub.output.n }",
            }
        ),
    }
    spec: dict[str, Any] = {
        "state": record(count={"type": "integer"}),
        "initialState": {"count": "${ size(input.vialId) }"},
    }
    result = run({"p.yaml": process(steps, **spec), "c.yaml": sub, "a.yaml": agent})
    assert codes(result) == []


def test_map_results_and_unknown_types() -> None:
    steps = {
        "first": {
            "kind": "map",
            "items": "${ [input.vialId, input.vialId] }",
            "concurrency": 2,
            "body": {
                "start": "x",
                "steps": {
                    "x": {
                        "kind": "branch",
                        "cases": [{"when": "${ item == 'a' }", "next": "y"}],
                        "default": "z",
                    },
                    "y": end({"v": "${ item }", "list": ["${ item }", 1], "empty": [], "n": None}),
                    "z": end({"v": "${ item }", "list": ["${ item }", 1], "empty": [], "n": None}),
                },
            },
            "next": "second",
        },
        "second": {"kind": "skill", "uses": "missing@^1", "next": "third"},
        "third": {
            "kind": "map",
            "items": "${ input.unknown }",
            "concurrency": 1,
            "body": {"start": "w", "steps": {"w": end("${ item.anything }")}},
            "next": "done",
        },
        "done": end(
            {
                "v": "${ steps.first.output[0].v }",
                "flag": True,
                "ratio": 0.5,
                "unknown": "${ steps.second.output.whatever }",
                "after": "${ steps.third.output }",
            }
        ),
    }
    assert codes(run({"p.yaml": process(steps)})) == [
        ("PGV015", "/spec/steps/second/uses"),
        ("PGX202", "/spec/steps/third/items"),
    ]


def test_types_from_files_of_the_package() -> None:
    measure = skill(
        "measure",
        {"$ref": "../types/ph.schema.json#/$defs/reading"},
        input={"$ref": "#/$defs/in", "$defs": {"in": record(vialId=STRING)}},
    )
    broken = skill("broken", {"$ref": "../types/none.schema.json"})
    looped = skill("looped", {"$ref": "../types/ph.schema.json#/$defs/node"})
    files = {
        "types/ph.schema.json": (
            '{"$defs": {"reading": {"type": "object", "properties": {"ph": {"$ref": "#/$defs/ph"}},'
            ' "required": ["ph"], "additionalProperties": false}, "ph": {"type": "number"},'
            ' "node": {"type": "object", "properties": {"next": {"$ref": "#/$defs/node"}},'
            ' "additionalProperties": false}}}'
        ),
        "types/bad.schema.json": "{",
    }
    worse = skill("worse", {"$ref": "../types/bad.schema.json"})
    nothing = skill("nothing", {"$ref": "../types/ph.schema.json#/$defs/absent"})
    steps = {
        "first": {
            "kind": "skill",
            "uses": "measure@^1",
            "with": {"vialId": "${ input.vialId }"},
            "next": "b",
        },
        "b": {"kind": "skill", "uses": "broken@^1", "next": "c"},
        "c": {"kind": "skill", "uses": "looped@^1", "next": "d"},
        "d": {"kind": "skill", "uses": "worse@^1", "next": "e"},
        "e": {"kind": "skill", "uses": "nothing@^1", "next": "done"},
        "done": end(
            {
                "ph": "${ steps.first.output.ph }",
                "x": "${ steps.b.output.x }",
                "y": "${ steps.c.output.next }",
                "z": "${ steps.d.output }",
                "w": "${ steps.e.output }",
            }
        ),
    }
    manifests = {
        "processes/p.yaml": process(steps),
        "skills/m.yaml": measure,
        "skills/b.yaml": broken,
        "skills/l.yaml": looped,
        "skills/w.yaml": worse,
        "skills/n.yaml": nothing,
    }
    assert codes(run(manifests, files=files)) == []


def test_composite_skill() -> None:
    composite = skill(
        "pipeline",
        record(ph=NUMBER),
        input=record(vialId=STRING),
        implementation={
            "kind": "composite",
            "steps": [
                {"id": "a", "uses": "measure@^1", "with": {"vialId": "${ input.vialId }"}},
                {"id": "b", "uses": "measure@^1", "with": {"vialId": "${ steps.c.output.ph }"}},
                {"id": "c", "uses": "nothing@^1", "with": {"vialId": "${ steps.a.output.hp }"}},
            ],
            "result": "${ steps.c.output.ph }",
        },
    )
    assert codes(run({"s.yaml": composite, "m.yaml": MEASURE})) == [
        ("PGV015", "/spec/implementation/steps/2/uses"),
        ("PGV025", "/spec/implementation/steps/1/with/vialId"),
        ("PGX202", "/spec/implementation/steps/2/with/vialId"),
    ]


def test_prompt_skill_reads_its_input() -> None:
    prompt = skill(
        "ask",
        STRING,
        implementation={"kind": "prompt", "variables": {"v": "${ input.vialld }"}},
    )
    no_input = skill(
        "plain", STRING, implementation={"kind": "prompt", "variables": {"v": "${ 1 }"}}
    )
    assert codes(run({"s.yaml": prompt, "t.yaml": no_input})) == [
        ("PGX202", "/spec/implementation/variables/v")
    ]


def test_other_kinds_are_only_parsed() -> None:
    trigger = {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Trigger",
        "metadata": {"name": "t"},
        "spec": {"input": {"a": "${ trigger.anything }", "b": "${ 1 + }", "c": "${ open"}},
    }
    assert codes(run({"t.yaml": trigger})) == [
        ("PGX003", "/spec/input/b"),
        ("PGX007", "/spec/input/c"),
    ]


@pytest.mark.parametrize("lang", ["jsonata", "jmespath"])
def test_libraries_check_names_and_parse(lang: str) -> None:
    trigger = {
        "kind": "Trigger",
        "metadata": {"name": "t"},
        "spec": {"a": "${ trigger.x }", "b": "${ ( }"},
    }
    steps = {
        "first": {
            "kind": "branch",
            "cases": [{"when": "${ input.hp }", "next": "done"}],
            "default": "done",
        },
        "done": end({"t": "x ${ input.vialId } y", "bad": "${ input.vialId"}),
    }
    assert codes(run({"p.yaml": process(steps), "t.yaml": trigger}, lang)) == [
        ("PGX001", "/spec/b"),
        ("PGX007", "/spec/steps/done/output/bad"),
        ("PGX202", "/spec/steps/first/cases/0/when"),
    ]


EXTENSIONS: list[tuple[str, list[str]]] = [
    ("${ input.vialId.lowerAscii() + input.vialId.upperAscii() }", []),
    ("${ [1, 2].slice(0, 1).distinct() }", []),
    ("${ math.greatest(1, 2) + math.least([3, 4]) }", []),
    ("${ math.greatest(1.5, input.ph) }", []),
    ("${ math.greatest(1, 2.5) }", ["PGX115"]),
    ("${ math.least('a') }", ["PGX204"]),
    ("${ input.ph.lowerAscii() }", ["PGX204"]),
    ("${ [1].slice(0, 1.0) }", ["PGX204"]),
    ("${ math.greatest(input.nothing) }", ["PGX202"]),
    ("${ input.nothing.distinct() }", ["PGX202"]),
    ("${ [1].size() }", []),
]


@pytest.mark.parametrize(("expression", "expected"), EXTENSIONS)
def test_functions_of_the_extension_libraries(expression: str, expected: list[str]) -> None:
    steps = {"first": end({"v": expression})}
    found = run({"p.yaml": process(steps)})
    assert [str(d["code"]) for d in found.diagnostics] == expected


def test_given_scope_of_a_manifest_whose_scope_is_not_derived() -> None:
    trigger: Any = {
        "kind": "Trigger",
        "metadata": {"name": "t"},
        "spec": {"a": "${ trigger.vaule }"},
    }
    scope = {"t.yaml": {"trigger": record(value=NUMBER)}}
    result = check_static({"t.yaml": trigger}, language("cel"), SPEC_ROOT, given_scopes=scope)
    assert [d["code"] for d in result.diagnostics] == ["PGX202"]


def test_jsonata_paths_from_the_root_and_the_context() -> None:
    steps = {
        "first": end(
            {
                "a": "${ input[$$.input.vialld = 'x'] }",
                "b": "${ $.input.ph }",
                "c": "${ $$.input[$.hp > 1] }",
            }
        )
    }
    found = run({"p.yaml": process(steps)}, "jsonata")
    assert [(d["code"], d["actual"]) for d in found.diagnostics] == [
        ("PGX202", "vialld"),
        ("PGX202", "hp"),
    ]


def test_given_scope_types_an_item_that_is_not_derived() -> None:
    steps = {
        "first": {
            "kind": "map",
            "items": "${ input.vialId[$ != 'x'] }",
            "as": "vial",
            "concurrency": 1,
            "body": {"start": "inner", "steps": {"inner": end({"v": "${ vial.nmae }"})}},
            "next": "done",
        },
        "done": end({}),
    }
    scope = {"p.yaml": {"vial": record(name=STRING)}}
    result = check_static(
        {"p.yaml": process(steps)}, language("jsonata"), SPEC_ROOT, given_scopes=scope
    )
    assert [d["actual"] for d in result.diagnostics] == ["nmae"]
