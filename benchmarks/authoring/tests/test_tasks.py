"""Tests of the task set of the authoring benchmark that need no checker.

Run from the root of the repository with `uv run --project tools pytest benchmarks/authoring/tests`.
Documents are validated with `pgspec validate`, through its command line.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
BENCH = ROOT / "benchmarks" / "authoring"
TASKS = BENCH / "tasks"
ROOTS = [TASKS, *sorted(p for p in (BENCH / "revisions").glob("*") if p.is_dir())]
"""Where task directories lie: `tasks/`, revision 1, and the directory of every later revision."""
LANGUAGES = ("cel", "jsonata", "jmespath")
FAMILIES = ("create", "change", "repair")


def every(pattern: str) -> list[Path]:
    """The paths that match a pattern below any root of task directories."""
    return sorted(p for root in ROOTS for p in root.glob(pattern))


TASK_DIRS = [p.parent for p in every("*/*/task.yaml")]


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def pgspec_validate(*args: str) -> dict[str, Any]:
    run = subprocess.run(
        ["uv", "run", "--project", "tools", "pgspec", "validate", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode in (0, 1), run.stderr
    report: dict[str, Any] = json.loads(run.stdout)
    return report


def invalid_files(report: dict[str, Any]) -> list[str]:
    return [
        f"{f['path']}: {[d['code'] + ' ' + d['pointer'] for d in f['diagnostics']]}"
        for f in report["files"]
        if not f["valid"]
    ]


def task_id(task_dir: Path) -> str:
    root = task_dir.parents[1]
    return task_dir.name if root == TASKS else f"{root.name}/{task_dir.name}"


# The format ---------------------------------------------------------------------------


def test_the_task_schema_validates_every_task() -> None:
    report = pgspec_validate(
        "--schema",
        "benchmarks/authoring/task.schema.json",
        *[str(d / "task.yaml") for d in TASK_DIRS],
    )
    assert report["valid"], invalid_files(report)


def test_the_expect_schema_validates_every_wrong_solution() -> None:
    files = sorted(
        str(p)
        for kind in ("wrong", "alternatives")
        for p in every(f"*/*/{kind}/*/expect.yaml")
    )
    assert files
    report = pgspec_validate("--schema", "benchmarks/authoring/expect.schema.json", *files)
    assert report["valid"], invalid_files(report)


BROKEN_TASKS = {
    "unknown-family": {"family": "rewrite"},
    "matches-with-a-number": {
        "checks": {
            "assertions": [
                {"file": "a.yaml", "pointer": "/kind", "op": "matches", "value": 3, "because": "x"}
            ]
        }
    },
    "assertion-without-because": {
        "checks": {"assertions": [{"file": "a.yaml", "pointer": "/kind", "op": "exists"}]}
    },
    "exists-with-a-value": {
        "checks": {
            "assertions": [
                {"file": "a.yaml", "pointer": "/kind", "op": "exists", "value": 1, "because": "x"}
            ]
        }
    },
    "unknown-op": {
        "checks": {
            "assertions": [
                {"file": "a.yaml", "pointer": "/kind", "op": "greater", "value": 1, "because": "x"}
            ]
        }
    },
    "pointer-without-slash": {
        "checks": {
            "assertions": [{"file": "a.yaml", "pointer": "kind", "op": "exists", "because": "x"}]
        }
    },
    "path-climbing-out": {"outputs": ["../a.yaml"]},
    "unknown-language": {"inexpressible": ["xpath"]},
    "error-false": {
        "checks": {
            "assertions": [{"file": "a.yaml", "pointer": "", "op": "exists", "because": "x"}],
            "behaviour": [
                {"file": "a.yaml", "pointer": "/w", "cases": [{"scope": {}, "error": False}]}
            ],
        }
    },
    "unknown-member": {"weight": 2},
}


@pytest.mark.parametrize("name", sorted(BROKEN_TASKS))
def test_the_task_schema_rejects_a_broken_task(name: str, tmp_path: Path) -> None:
    task: dict[str, Any] = {
        "id": "broken",
        "family": "create",
        "title": "A broken task",
        "difficulty": "easy",
        "kinds": ["Process"],
        "expressions": False,
        "outputs": ["a.yaml"],
        "checks": {
            "assertions": [{"file": "a.yaml", "pointer": "", "op": "exists", "because": "x"}]
        },
    }
    task.update(BROKEN_TASKS[name])
    path = tmp_path / "task.yaml"
    path.write_text(yaml.safe_dump(task), encoding="utf-8")
    assert not pgspec_validate("--schema", "benchmarks/authoring/task.schema.json", str(path))[
        "valid"
    ]


# The set ------------------------------------------------------------------------------


def test_the_set_has_enough_tasks_in_every_family() -> None:
    tasks = [load(d / "task.yaml") for d in TASK_DIRS]
    assert len(tasks) >= 30
    assert sum(1 for t in tasks if t["expressions"]) >= 12
    for family in FAMILIES:
        assert sum(1 for t in tasks if t["family"] == family) >= 8, family
    kinds = {k for t in tasks for k in t["kinds"]}
    assert {
        "Process",
        "Skill",
        "Agent",
        "Trigger",
        "Environment",
        "EvalSuite",
        "Policy",
        "Connection",
    } <= kinds


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=task_id)
def test_a_task_is_complete(task_dir: Path) -> None:
    task = load(task_dir / "task.yaml")
    assert task["id"] == task_dir.name
    assert task["family"] == task_dir.parent.name
    assert (task_dir / "prompt.md").read_text(encoding="utf-8").strip()
    outputs = task["outputs"]
    checks = task["checks"]
    for entry in [*checks["assertions"], *checks.get("behaviour", [])]:
        assert entry["file"] in outputs, entry
    for entry in checks.get("behaviour", []):
        assert "types" in entry, "every behaviour entry of this set states its types"
        for case in entry["cases"]:
            assert ("expect" in case) != ("error" in case), case
    inexpressible = task.get("inexpressible", [])
    languages = [lang for lang in LANGUAGES if lang not in inexpressible]
    assert languages, "a task that no language can express measures nothing"
    for language in LANGUAGES:
        directory = task_dir / "solutions" / language
        if language in inexpressible:
            assert not directory.exists()
            continue
        present = sorted(str(p.relative_to(directory)) for p in directory.rglob("*") if p.is_file())
        assert present == sorted(outputs), language
    wrongs = sorted(p for p in (task_dir / "wrong").iterdir() if p.is_dir())
    assert wrongs, "every task has a wrong solution"
    for wrong in wrongs:
        expect = load(wrong / "expect.yaml")
        dirs = sorted(p.name for p in wrong.iterdir() if p.is_dir())
        assert dirs and set(dirs) <= set(languages), (wrong.name, dirs)
        for language in dirs:
            for path in (wrong / language).rglob("*"):
                if path.is_file():
                    assert str(path.relative_to(wrong / language)) in outputs
        if wrong.name == "misspelt-field":
            assert expect["check"] == "validity" and expect.get("field")
            assert dirs == sorted(languages), (
                "the paired control exists for every language of the task"
            )
    with_expression = [
        lang
        for lang in languages
        if any("${" in (task_dir / "solutions" / lang / p).read_text(encoding="utf-8") for p in outputs)
    ]
    if with_expression:
        assert (task_dir / "wrong" / "misspelt-field").is_dir(), (
            "a task whose reference holds an expression has the paired control"
        )
        assert sorted(with_expression) == sorted(languages)
    root = task_dir / "alternatives"
    alternatives = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    for alternative in alternatives:
        assert load(alternative / "expect.yaml")["check"] == "none", alternative.name
        dirs = sorted(p.name for p in alternative.iterdir() if p.is_dir())
        assert dirs and set(dirs) <= set(languages), (alternative.name, dirs)
        for language in dirs:
            for path in (alternative / language).rglob("*"):
                if path.is_file():
                    assert str(path.relative_to(alternative / language)) in outputs
    if task["expressions"]:
        assert checks.get("behaviour"), "a task with expressions has behaviour checks"
        assert (task_dir / "wrong" / "misspelt-field").is_dir()
    else:
        texts = {
            lang: {
                p: (task_dir / "solutions" / lang / p).read_text(encoding="utf-8") for p in outputs
            }
            for lang in languages
        }
        assert all(texts[lang] == texts[languages[0]] for lang in languages), (
            "without expressions every arm has the same solution"
        )


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=task_id)
def test_a_prompt_holds_no_expression_of_any_language(task_dir: Path) -> None:
    prompt = (task_dir / "prompt.md").read_text(encoding="utf-8")
    plain_path = re.compile(
        r"\$\{ *[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*|\[[0-9]+\])* *\}"
    )
    if task_dir.parent.name != "repair":
        assert "${" not in prompt
    # A repair prompt quotes diagnostics, whose replacements may be plain paths: those read the
    # same in every language. Nothing else may appear.
    assert "${" not in plain_path.sub("", prompt)
    for token in ("&&", "||", "has(", "$exists", "!=", "=="):
        assert token not in prompt, token


def test_every_reference_solution_is_valid_against_the_schemas() -> None:
    files = sorted(str(p) for p in every("*/*/solutions/*/**/*.yaml"))
    assert files
    report = pgspec_validate(*files)
    assert report["valid"], invalid_files(report)


def test_every_start_file_of_create_and_change_is_valid() -> None:
    files = sorted(
        str(p)
        for family in ("create", "change")
        for p in every(f"{family}/*/start/**/*.yaml")
    )
    report = pgspec_validate(*files)
    assert report["valid"], invalid_files(report)


REGISTRY = json.loads(
    (ROOT / "schemas" / "common" / "diagnostic-codes.json").read_text(encoding="utf-8")
)["codes"]


@pytest.mark.parametrize("task_dir", every("repair/*"), ids=task_id)
def test_a_repair_prompt_gives_real_diagnostics(task_dir: Path, tmp_path: Path) -> None:
    prompt = (task_dir / "prompt.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)\n```", prompt, flags=re.DOTALL)
    assert len(blocks) == 1
    diagnostics = json.loads(blocks[0])
    assert diagnostics
    task = load(task_dir / "task.yaml")
    paths = []
    for index, d in enumerate(diagnostics):
        assert d["code"] in REGISTRY, d["code"]
        assert d["code"][2] in "SVX", "only the codes an engine reports"
        assert d["source"] in task["outputs"], "every diagnostic is about a file the model returns"
        start = load(task_dir / "start" / d["source"])
        pointer = d["pointer"]
        node: Any = start
        for token in pointer.split("/")[1:] if pointer else []:
            token = token.replace("~1", "/").replace("~0", "~")
            if isinstance(node, list):
                node = node[int(token)]
            else:
                assert token in node or d["code"] in ("PGS001",), (d["code"], pointer)
                node = node.get(token) if isinstance(node, dict) else None
        if "span" in d:
            assert isinstance(node, str) and 0 <= d["span"]["start"] <= d["span"]["end"] <= len(
                node
            )
        path = tmp_path / f"d{index}.json"
        path.write_text(json.dumps(d), encoding="utf-8")
        paths.append(str(path))
    report = pgspec_validate("--schema", "schemas/common/diagnostic.schema.json", *paths)
    assert report["valid"], invalid_files(report)
    # The schema diagnostics are exactly those the reference validator reports for the start files.
    schema_codes = sorted(
        (d["source"], d["code"], d["pointer"]) for d in diagnostics if d["code"].startswith("PGS")
    )
    if schema_codes:
        sources = sorted({s for s, _, _ in schema_codes})
        report = pgspec_validate(*[str(task_dir / "start" / s) for s in sources])
        found = sorted(
            (str(Path(f["path"]).relative_to(task_dir / "start")), d["code"], d["pointer"])
            for f in report["files"]
            for d in f["diagnostics"]
        )
        assert found == schema_codes


def test_the_guides_are_of_comparable_length() -> None:
    words = {
        lang: len((BENCH / "guides" / f"{lang}.md").read_text(encoding="utf-8").split())
        for lang in LANGUAGES
    }
    assert max(words.values()) <= 1.2 * min(words.values()), words


_EXPRESSION = re.compile(r"\$\{\s*(.+?)\s*\}(?!\})")
_PLAIN_PATH = re.compile(r"[A-Za-z_][\w.\[\]]*")


def answers_in(text: str, expressions: set[str]) -> list[str]:
    """The expressions that appear in ``text``, spaces ignored."""
    flat = re.sub(r"\s+", "", text)
    return sorted(e for e in expressions if re.sub(r"\s+", "", e) in flat)


def reference_expressions(lang: str) -> set[str]:
    """Every expression of a reference solution in ``lang`` that is more than a plain path."""
    found: set[str] = set()
    for path in every(f"*/*/solutions/{lang}/**/*.yaml"):
        for match in _EXPRESSION.finditer(path.read_text(encoding="utf-8")):
            expression = match.group(1)
            if not _PLAIN_PATH.fullmatch(expression):
                found.add(expression)
    return found


def test_answers_in_finds_an_expression_whatever_its_spacing() -> None:
    expressions = {"a - b > 172800000", "c == d"}
    assert answers_in("Elapsed: `a -  b >172800000`.", expressions) == ["a - b > 172800000"]
    assert answers_in("Elapsed: `a - b > 86400000`.", expressions) == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_guide_holds_an_answer_of_a_task(lang: str) -> None:
    guide = (BENCH / "guides" / f"{lang}.md").read_text(encoding="utf-8")
    assert answers_in(guide, reference_expressions(lang)) == []


def test_the_guides_have_the_same_sections() -> None:
    def headings(lang: str) -> list[str]:
        text = (BENCH / "guides" / f"{lang}.md").read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line.startswith("## ")]

    assert headings("cel") == headings("jsonata") == headings("jmespath")


# The expressions ----------------------------------------------------------------------


def test_every_expected_value_holds_for_the_reference_expressions() -> None:
    """Every behaviour case and wrong solution, run with the prototypes of the expression spike."""
    env = {**os.environ, "PYTHONSAFEPATH": "1", "PYTHONPATH": str(ROOT / "spikes")}
    env.pop("VIRTUAL_ENV", None)
    run = subprocess.run(
        [
            "uv",
            "run",
            "--project",
            "spikes/expressions",
            "--locked",
            "python",
            "benchmarks/authoring/tests/reference_check.py",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    report = json.loads(run.stdout)
    assert report["counts"]["behaviour cases"] > 0
    assert report["counts"]["paired controls"] > 0
