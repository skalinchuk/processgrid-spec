"""The validation cases of the suite that the checker executes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import jsonschema

from authoring_checker.conformance import DETAILS_PATH, RESULT_PATH, json_equal, render, run_suite
from authoring_checker.static import IMPLEMENTED_RULES

from .conftest import SPEC_ROOT

CASES = SPEC_ROOT / "conformance" / "cases"
RESULT_SCHEMA: Any = json.loads(
    (SPEC_ROOT / "conformance/result.schema.json").read_text(encoding="utf-8")
)


def test_every_executed_case_passes_and_the_files_are_current() -> None:
    run = run_suite(SPEC_ROOT)
    assert run.failed == []
    result = run.result()
    jsonschema.validate(result, RESULT_SCHEMA)
    assert (SPEC_ROOT / RESULT_PATH).read_text(encoding="utf-8") == render(result)
    assert (SPEC_ROOT / DETAILS_PATH).read_text(encoding="utf-8") == render(run.details())
    details: Any = run.details()
    executed = details["executed"]
    assert len(executed) >= 100
    for item in executed:
        for expected in item["expected"]:
            assert {"code", "pointer", "source"} <= set(expected)
    cited = {rule for item in run.executed for rule in item.rules}
    assert cited == IMPLEMENTED_RULES
    assert "PGV033" in details["notImplemented"]
    assert "PGV021" not in details["notImplemented"]
    edges = [o for o in run.executed if "PGV021" in o.rules]
    assert len(edges) > 250 and all(o.outcome == "pass" for o in edges)


def test_a_wrong_expected_code_fails_the_run(tmp_path: Path) -> None:
    cases = tmp_path / "cases"
    names = [
        "validation-reference-unresolved.yaml",
        "validation-schema-envelope-extra-member.yaml",
        "validation-graph-step-unreachable.yaml",
    ]
    (cases / "validation").mkdir(parents=True)
    for name in names:
        shutil.copy(CASES / "validation" / name, cases / "validation" / name)
    target = cases / "validation" / names[0]
    target.write_text(target.read_text("utf-8").replace("code: PGV015", "code: PGV016"), "utf-8")
    other = cases / "validation" / names[1]
    other.write_text(other.read_text("utf-8").replace("code: PGS005", "code: PGS001"), "utf-8")
    (cases / "validation" / "not-a-case.yaml").write_text("- 1\n", encoding="utf-8")
    run = run_suite(SPEC_ROOT, cases)
    failed = {o.id: o for o in run.failed}
    assert set(failed) == {
        "validation-reference-unresolved",
        "validation-schema-envelope-extra-member",
        "not-a-case",
    }
    entry: Any = failed["validation-reference-unresolved"].entry()
    assert entry["outcome"] == "fail"
    assert {d["code"] for d in entry["actual"]["diagnostics"]} == {"PGV015"}
    assert "PGV016" in entry["message"]


def test_a_wrong_expected_member_fails_the_run(tmp_path: Path) -> None:
    cases = tmp_path / "cases"
    (cases / "validation").mkdir(parents=True)
    name = "validation-schema-trigger-unknown-type.yaml"
    source = (CASES / "validation" / name).read_text("utf-8")
    assert "expected: " in source
    (cases / "validation" / name).write_text(source, "utf-8")
    assert run_suite(SPEC_ROOT, cases).failed == []
    wrong = source.replace("expected: 'type: one of ", "expected: 'kind: one of ")
    assert wrong != source
    (cases / "validation" / name).write_text(wrong, "utf-8")
    failed = run_suite(SPEC_ROOT, cases).failed
    assert [o.id for o in failed] == ["validation-schema-trigger-unknown-type"]
    assert failed[0].actual[0]["expected"] == (
        "type: one of api, channel, condition, event, manual, schedule, state, webhook"
    )


def test_json_equality() -> None:
    assert json_equal({"a": [1, 2.0]}, {"a": [1.0, 2]})
    assert not json_equal(True, 1)
    assert not json_equal(1, True)
    assert json_equal(False, False)
    assert not json_equal({"a": 1}, {"b": 1})
    assert not json_equal([1], [1, 2])
    assert not json_equal("1", 1)
    assert json_equal(None, None)
