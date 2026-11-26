"""Profile membership: the meta-schema and the code rules together."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

import profile_lint
from canonical import load_json
from normalise import normalise
from shapes import EMITTERS, HERE

REPO = HERE.parent.parent
CASES: list[dict[str, Any]] = yaml.safe_load(
    (HERE / "tests" / "out-of-profile.yaml").read_text(encoding="utf-8")
)
EXAMPLES = REPO / "examples"


def corpus_schemas() -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    for emitter in EMITTERS:
        for path in sorted((HERE / "corpus" / emitter).glob("*.json")):
            if path.name != "inexpressible.json":
                found.append((f"{emitter}/{path.stem}", load_json(path)))
    return found


def test_at_least_twenty_out_of_profile_cases() -> None:
    assert len(CASES) >= 20
    assert len({c["name"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_out_of_profile_case_is_rejected_for_its_reason(case: dict[str, Any]) -> None:
    rules = {v.rule for v in profile_lint.lint(case["schema"])}
    assert case["rule"] in rules
    assert case["rule"] in profile_lint.META_RULES | profile_lint.CODE_RULES
    meta_rejects = bool(profile_lint.meta_schema_errors(case["schema"]))
    assert meta_rejects == bool(case.get("example", False))


def test_meta_schema_cases_are_invalid_examples() -> None:
    directory = EXAMPLES / "invalid" / "json-schema-profile"
    files = {p.stem: p for p in directory.glob("*.json") if not p.name.endswith(".expected.json")}
    expected = {c["name"]: c["schema"] for c in CASES if c.get("example")}
    assert set(files) == set(expected)
    for name, schema in expected.items():
        assert json.loads(files[name].read_text(encoding="utf-8")) == schema


def test_valid_examples_are_in_profile() -> None:
    paths = sorted((EXAMPLES / "valid" / "json-schema-profile").glob("*.json"))
    assert paths
    for path in paths:
        assert profile_lint.lint(load_json(path)) == [], path.name


def _agreement(schema: object) -> tuple[bool, bool]:
    """(meta-schema rejects, the walk finds a rule the meta-schema expresses)."""
    meta = bool(profile_lint.meta_schema_errors(schema))
    walk = any(v.rule in profile_lint.META_RULES for v in profile_lint.lint(schema))
    return meta, walk


def test_walk_explains_the_meta_schema_on_every_schema_seen() -> None:
    schemas: list[object] = [c["schema"] for c in CASES]
    for _name, schema in corpus_schemas():
        schemas += [schema, normalise(schema)[0]]
    for path in (EXAMPLES / "valid" / "json-schema-profile").glob("*.json"):
        schemas.append(load_json(path))
    for schema in schemas:
        meta, walk = _agreement(schema)
        assert meta == walk, json.dumps(schema)[:300]


def test_union_rule_accepts_nullable_discriminated_union() -> None:
    path = EXAMPLES / "valid" / "json-schema-profile" / "discriminated-union.json"
    schema = cast("dict[str, Any]", load_json(path))
    assert profile_lint.union_problem(schema, schema["anyOf"]) is None


def test_main_reports_violations(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"not": {"type": "string"}}', encoding="utf-8")
    good = tmp_path / "good.json"
    good.write_text('{"type": "string"}', encoding="utf-8")
    assert profile_lint.main(["profile_lint.py", str(good)]) == 0
    assert profile_lint.main(["profile_lint.py", str(bad)]) == 1
    assert "[keyword]" in capsys.readouterr().out
