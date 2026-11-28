"""Profile membership: the meta-schema and the code rules together."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from pgspec.config import (
    DATA_SUFFIXES,
    EXAMPLES_INVALID,
    EXAMPLES_VALID,
    INDEX_PATH,
    SIDECAR_SUFFIX,
)
from pgspec.documents import DocumentError, json_equal, load_document
from pgspec.repo import list_files

import profile_lint
from canonical import load_json, load_yaml_text
from normalise import normalise
from shapes import EMITTERS, HERE

REPO = HERE.parent.parent
CASES = cast(
    "list[dict[str, Any]]",
    load_yaml_text((HERE / "tests" / "out-of-profile.yaml").read_text(encoding="utf-8")),
)
EXAMPLES = REPO / "examples"
PROFILE_SCHEMA = "profiles/json-schema-profile.schema.json"


def profile_examples(root: Path) -> dict[str, list[str]]:
    """The valid and invalid examples of the profile's meta-schema, found as the checker
    finds examples: every repository file under examples/valid/<name>/ or
    examples/invalid/<name>/ with a data suffix the checker reads (JSON or YAML), other
    than a sidecar, where the index maps <name> to the meta-schema."""
    index = load_document(root / INDEX_PATH)
    assert isinstance(index, dict)
    names = {name for name, schema in index.items() if schema == PROFILE_SCHEMA}
    found: dict[str, list[str]] = {"valid": [], "invalid": []}
    for kind, base in (("valid", EXAMPLES_VALID), ("invalid", EXAMPLES_INVALID)):
        for path in list_files(root):
            if not path.startswith(base + "/"):
                continue
            if not path.endswith(DATA_SUFFIXES) or path.endswith(SIDECAR_SUFFIX):
                continue
            parts = path.removeprefix(base + "/").split("/")
            if len(parts) > 1 and parts[0] in names:
                found[kind].append(path)
    return found


def example_problems(root: Path) -> list[str]:
    """Every example of the profile that the profile check contradicts: a valid example
    with a violation (of the meta-schema or of a rule it cannot express), or an invalid
    example without one. Examples are loaded with the checker's own loader."""
    problems: list[str] = []
    examples = profile_examples(root)
    for kind, paths in examples.items():
        for path in paths:
            try:
                document = load_document(root / path)
            except DocumentError as error:
                problems.append(f"{path}: cannot be loaded: {error.message}")
                continue
            violations = profile_lint.lint(document)
            if kind == "valid" and violations:
                problems += [f"{path}: {violation}" for violation in violations]
            if kind == "invalid" and not violations:
                problems.append(f"{path}: an invalid example that is in the profile")
    return problems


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
    paths = profile_examples(REPO)["invalid"]
    files = {Path(p).name.rsplit(".", 1)[0]: REPO / p for p in paths}
    assert len(files) == len(paths)
    expected = {c["name"]: c for c in CASES if c.get("example")}
    assert set(files) == set(expected)
    for name, case in expected.items():
        document = load_document(files[name])
        assert json_equal(document, case["schema"]), name
        assert case["rule"] in {v.rule for v in profile_lint.lint(document)}, name


def test_valid_examples_are_in_profile_and_invalid_ones_are_not() -> None:
    examples = profile_examples(REPO)
    assert examples["valid"]
    assert examples["invalid"]
    assert example_problems(REPO) == []


def _repository(tmp_path: Path, files: dict[str, str]) -> Path:
    """A git work tree with the index of the profile's examples and the given files."""
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    (tmp_path / "schemas").mkdir()
    (tmp_path / INDEX_PATH).write_text(
        json.dumps({"json-schema-profile": PROFILE_SCHEMA}), encoding="utf-8"
    )
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("dangling.json", '{"$ref": "#/$defs/Nope"}\n'),
        ("dangling.yaml", '$ref: "#/$defs/Nope"\n'),
        ("dangling.yml", '$ref: "#/$defs/Nope"\n'),
        ("nested.yaml", 'type: array\nitems:\n  $ref: "#/$defs/Nope"\n'),
    ],
)
def test_a_valid_example_with_a_dangling_reference_is_reported(
    tmp_path: Path, name: str, text: str
) -> None:
    path = f"{EXAMPLES_VALID}/json-schema-profile/{name}"
    root = _repository(tmp_path, {path: text})
    # The meta-schema alone, which is all the checker applies, does not see it.
    assert profile_lint.meta_schema_errors(load_document(root / path)) == []
    assert profile_examples(root)["valid"] == [path]
    problems = example_problems(root)
    assert len(problems) == 1
    assert problems[0].startswith(f"{path}: ")
    assert "[ref-resolves]" in problems[0]


def test_an_invalid_example_in_the_profile_is_reported(tmp_path: Path) -> None:
    path = f"{EXAMPLES_INVALID}/json-schema-profile/fine.yaml"
    sidecar = path + SIDECAR_SUFFIX
    root = _repository(tmp_path, {path: "type: string\n", sidecar: "[]\n"})
    assert profile_examples(root)["invalid"] == [path]
    assert example_problems(root) == [f"{path}: an invalid example that is in the profile"]


def test_examples_of_other_schemas_and_sidecars_are_left_out(tmp_path: Path) -> None:
    root = _repository(
        tmp_path,
        {
            f"{EXAMPLES_VALID}/diagnostic/other.yaml": '$ref: "#/$defs/Nope"\n',
            f"{EXAMPLES_VALID}/json-schema-profile/notes.txt": "not data\n",
            f"{EXAMPLES_VALID}/json-schema-profile/ok.yaml": "type: string\n",
        },
    )
    assert profile_examples(root) == {
        "valid": [f"{EXAMPLES_VALID}/json-schema-profile/ok.yaml"],
        "invalid": [],
    }
    assert example_problems(root) == []


def _agreement(schema: object) -> tuple[bool, bool]:
    """(meta-schema rejects, the walk finds a rule the meta-schema expresses)."""
    meta = bool(profile_lint.meta_schema_errors(schema))
    walk = any(v.rule in profile_lint.META_RULES for v in profile_lint.lint(schema))
    return meta, walk


def test_walk_explains_the_meta_schema_on_every_schema_seen() -> None:
    schemas: list[object] = [c["schema"] for c in CASES]
    for _name, schema in corpus_schemas():
        schemas += [schema, normalise(schema)[0]]
    for path in profile_examples(REPO)["valid"]:
        schemas.append(load_document(REPO / path))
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
