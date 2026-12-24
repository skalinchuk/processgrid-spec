"""Check the reference and wrong solutions of the tasks with the prototypes of the expression spike.

This is not the reference checker of the benchmark. It is an independent check, run while the
tasks are written, that every behaviour case of every task gives its expected value with each
language's reference expression, and that every wrong solution fails the check its
`expect.yaml` names. It evaluates CEL with the prototype in `spikes/expressions/cel` and
JSONata and JMESPath with the adapters in `spikes/expressions/jsonata` and
`spikes/expressions/jmespath`, so it runs in the environment of that spike:

    PYTHONSAFEPATH=1 PYTHONPATH=spikes uv run --project spikes/expressions --locked \
        python benchmarks/authoring/tests/reference_check.py

It prints a JSON report and exits 0 when everything holds, 1 otherwise. Schema validity is
checked with `pgspec validate`, through its command line.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from expressions.cel import api as cel
from expressions.common.embedding import Embedded, EmbeddingError, split
from expressions.common.jsonequal import json_equal
from expressions.jmespath import adapter as jmespath
from expressions.jsonata import adapter as jsonata

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "benchmarks" / "authoring" / "tasks"
# The directories of the later revisions of the task set, each laid out as `tasks/`.
REVISIONS = ROOT / "benchmarks" / "authoring" / "revisions"
LANGUAGES = ("cel", "jsonata", "jmespath")
MISSING = object()
# A plain path, the one form of expression that reads the same in every language.
PLAIN_PATH = re.compile(r"\$\{ *[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*|\[[0-9]+\])* *\}")
# The CEL prototype of the spike predates the extension functions the profile adopted. A whole
# value that applies math.greatest or math.least to one list is checked by checking and
# evaluating the list with the prototype and taking its greatest or least element.
EXTREMUM = re.compile(r"^\$\{ *math\.(greatest|least)\((.*)\) *\}$")


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def resolve(document: Any, pointer: str) -> Any:
    """The value at a JSON pointer, or MISSING."""
    if pointer == "":
        return document
    current = document
    for raw in pointer.split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            return MISSING
    return current


# The assertions that test what a value means: a type that accepts or rejects a value, a cron
# expression with the same times, a reference that admits the same versions. They are decided by
# the reference checker, whose tests run every solution of the task set; this script leaves them
# out and counts them.
CHECKER_OPERATIONS = ("accepts", "rejects", "cron", "reference")


def assertion_holds(files: Mapping[str, Any], assertion: Mapping[str, Any]) -> bool:
    if assertion["op"] in CHECKER_OPERATIONS:
        return True
    document = files.get(assertion["file"], MISSING)
    found = MISSING if document is MISSING else resolve(document, assertion["pointer"])
    op = assertion["op"]
    value = assertion.get("value")
    if op == "exists":
        return found is not MISSING
    if op == "absent":
        return found is MISSING
    if found is MISSING and op == "equals" and "default" in assertion:
        # An absent member means the default the specification gives it.
        found = assertion["default"]
    if found is MISSING:
        return False
    if op == "equals":
        return json_equal(found, value)
    if op == "contains":
        if isinstance(found, list):
            return any(json_equal(item, value) for item in found)
        return isinstance(found, str) and isinstance(value, str) and value in found
    if op == "matches":
        return isinstance(found, str) and re.search(value, found) is not None
    if op == "count":
        return isinstance(found, list | dict) and len(found) == value
    raise ValueError(f"unknown op {op}")


def to_text(value: Any) -> str:
    """A value put into a template, as the embedding converts it."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class Static(Exception):
    """An expression that a static check rejects."""

    def __init__(self, diagnostics: list[dict[str, Any]]) -> None:
        super().__init__(json.dumps(diagnostics))
        self.diagnostics = diagnostics


def static_check(language: str, text: str, types: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The diagnostics of the static check of a manifest string, before anything runs."""
    if language == "cel":
        extremum = EXTREMUM.match(text)
        if extremum:
            text = "${ " + extremum.group(2) + " }"
        return cel.check_manifest_string(text, types).to_json("")
    try:
        parts = split(text)
    except EmbeddingError as error:
        return [error.diagnostic.to_json("")]
    module = jsonata if language == "jsonata" else jmespath
    found: list[dict[str, Any]] = []
    for part in parts.parts:
        if isinstance(part, Embedded):
            found.extend(d.to_json("") for d in module.check_names(part.expression, types))
    return found


def evaluate(
    language: str, text: str, types: Mapping[str, Any], scope: Mapping[str, Any]
) -> tuple[bool, Any]:
    """Evaluate a manifest string: (True, value) or (False, the error)."""
    if language == "cel":
        extremum = EXTREMUM.match(text)
        if extremum:
            text = "${ " + extremum.group(2) + " }"
        checked = cel.check_manifest_string(text, types)
        if checked.diagnostics:
            raise Static(checked.to_json(""))
        outcome = cel.run_manifest_string(checked, types, scope)
        if outcome.error is not None:
            return False, outcome.error.to_json("")
        if extremum:
            items = outcome.value
            if not isinstance(items, list) or not items:
                return False, "math.greatest or math.least of an empty list"
            return True, max(items) if extremum.group(1) == "greatest" else min(items)
        return True, outcome.value
    module = jsonata if language == "jsonata" else jmespath
    parts = split(text)
    values = []
    for part in parts.parts:
        if isinstance(part, Embedded):
            try:
                values.append(module.evaluate(part.expression, scope))
            except (jsonata.JsonataError, jmespath.JmespathError) as error:
                return False, str(error)
        else:
            values.append(part.text)
    if parts.whole:
        return True, values[0]
    return True, "".join(to_text(v) for v in values)


def read_files(directory: Path, outputs: list[str]) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for path in outputs:
        target = directory / path
        if target.exists():
            files[path] = (
                load(target)
                if path.endswith((".yaml", ".yml", ".json"))
                else target.read_text(encoding="utf-8")
            )
    return files


def behaviour_failures(
    language: str, files: Mapping[str, Any], behaviour: list[dict[str, Any]]
) -> tuple[list[str], list[str]]:
    """(static failures, behaviour failures) of a solution."""
    static: list[str] = []
    failed: list[str] = []
    for entry in behaviour:
        where = f"{entry['file']}#{entry['pointer']}"
        text = (
            resolve(files.get(entry["file"], MISSING), entry["pointer"])
            if entry["file"] in files
            else MISSING
        )
        if not isinstance(text, str):
            failed.append(f"{where}: no string there")
            continue
        types = entry["types"]
        diagnostics = static_check(language, text, types)
        if diagnostics:
            static.append(f"{where}: {[d['code'] for d in diagnostics]}")
            continue
        for index, case in enumerate(entry["cases"]):
            ok, value = evaluate(language, text, types, case["scope"])
            if case.get("error") is True:
                if ok:
                    failed.append(f"{where} case {index}: expected an error, got {value!r}")
            elif not ok:
                failed.append(f"{where} case {index}: error {value}")
            elif not json_equal(value, case["expect"]):
                failed.append(f"{where} case {index}: got {value!r}, expected {case['expect']!r}")
    return static, failed


def strings_that_differ(a: Any, b: Any, pointer: str = "") -> list[tuple[str, Any, Any]]:
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return [d for key in a for d in strings_that_differ(a[key], b[key], f"{pointer}/{key}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [
            d
            for i, (x, y) in enumerate(zip(a, b, strict=True))
            for d in strings_that_differ(x, y, f"{pointer}/{i}")
        ]
    if json_equal(a, b):
        return []
    return [(pointer, a, b)]


def schema_invalid(paths: list[Path]) -> set[Path]:
    """The files that `pgspec validate` reports a diagnostic for, all in one run."""
    if not paths:
        return set()
    run = subprocess.run(
        ["uv", "run", "--project", "tools", "pgspec", "validate", *[str(p) for p in paths]],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(run.stdout)
    return {Path(f["path"]) for f in report["files"] if not f["valid"]}


def check_task(
    task_dir: Path,
    problems: list[str],
    notes: list[str],
    counts: dict[str, int],
    invalid: set[Path],
) -> None:
    task = load(task_dir / "task.yaml")
    name = f"{task['family']}/{task['id']}"
    outputs: list[str] = task["outputs"]
    checks = task["checks"]
    behaviour = checks.get("behaviour", [])
    languages = [lang for lang in LANGUAGES if lang not in task.get("inexpressible", [])]
    prompt = (task_dir / "prompt.md").read_text(encoding="utf-8")
    if "${" in PLAIN_PATH.sub("", prompt) or ("${" in prompt and task["family"] != "repair"):
        problems.append(f"{name}: the prompt holds an expression of some language")

    for entry in behaviour:
        for index, case in enumerate(entry["cases"]):
            for scope, value in case["scope"].items():
                schema = entry["types"].get(scope)
                if schema is None:
                    problems.append(
                        f"{name}: {entry['pointer']} case {index}: no type for the scope {scope}"
                    )
                    continue
                errors = list(Draft202012Validator(schema).iter_errors(value))
                if errors:
                    problems.append(
                        f"{name}: {entry['pointer']} case {index}: {scope} is not of its type: "
                        f"{errors[0].message}"
                    )

    references: dict[str, dict[str, Any]] = {}
    for language in languages:
        directory = task_dir / "solutions" / language
        files = read_files(directory, outputs)
        references[language] = files
        present = sorted(str(p.relative_to(directory)) for p in directory.rglob("*") if p.is_file())
        if present != sorted(outputs):
            problems.append(
                f"{name}: solutions/{language} holds {present}, not the outputs {outputs}"
            )
        for assertion in checks["assertions"]:
            if not assertion_holds(files, assertion):
                problems.append(
                    f"{name}: solutions/{language}: assertion fails: "
                    f"{assertion['pointer']} {assertion['op']}"
                )
        static, failed = behaviour_failures(language, files, behaviour)
        problems.extend(f"{name}: solutions/{language}: static: {s}" for s in static)
        problems.extend(f"{name}: solutions/{language}: {f}" for f in failed)
        counts["reference solutions"] += 1
        counts["behaviour cases"] += sum(len(e["cases"]) for e in behaviour)
    for language in task.get("inexpressible", []):
        if (task_dir / "solutions" / language).exists():
            problems.append(f"{name}: {language} is inexpressible but has a solution")

    wrong_root = task_dir / "wrong"
    wrongs = sorted(p for p in wrong_root.iterdir() if p.is_dir()) if wrong_root.exists() else []
    if not wrongs:
        problems.append(f"{name}: no wrong solution")
    names = {w.name for w in wrongs}
    holds_expression = any(
        "${" in (task_dir / "solutions" / language / path).read_text(encoding="utf-8")
        for language in languages
        for path in outputs
        if (task_dir / "solutions" / language / path).is_file()
    )
    if (task["expressions"] or holds_expression) and "misspelt-field" not in names:
        problems.append(f"{name}: no misspelt-field control")
    alternatives_root = task_dir / "alternatives"
    alternatives = (
        sorted(p for p in alternatives_root.iterdir() if p.is_dir())
        if alternatives_root.exists()
        else []
    )
    for alternative in alternatives:
        if load(alternative / "expect.yaml").get("check") != "none":
            problems.append(f"{name}: alternatives/{alternative.name}: check is not none")
        for language_dir in sorted(p for p in alternative.iterdir() if p.is_dir()):
            language = language_dir.name
            label = f"{name}: alternatives/{alternative.name}/{language}"
            if language not in languages:
                problems.append(f"{label}: not a language of the task")
                continue
            files = {**references[language], **read_files(language_dir, outputs)}
            counts["alternative solutions"] += 1
            if any(language_dir / p in invalid for p in outputs):
                problems.append(f"{label}: invalid against the schemas")
            failing = [a["pointer"] for a in checks["assertions"] if not assertion_holds(files, a)]
            if failing:
                problems.append(f"{label}: assertions fail: {failing}")
            static, failed = behaviour_failures(language, files, behaviour)
            problems.extend(f"{label}: static: {x}" for x in static)
            problems.extend(f"{label}: {x}" for x in failed)
    for wrong in wrongs:
        expect = load(wrong / "expect.yaml")
        check = expect["check"]
        for language_dir in sorted(p for p in wrong.iterdir() if p.is_dir()):
            language = language_dir.name
            label = f"{name}: wrong/{wrong.name}/{language}"
            if language not in languages:
                problems.append(f"{label}: not a language of the task")
                continue
            files = {**references[language], **read_files(language_dir, outputs)}
            counts["wrong solutions"] += 1
            invalid_schema = any(language_dir / p in invalid for p in outputs)
            static, failed = behaviour_failures(language, files, behaviour)
            assertions_fail = [a for a in checks["assertions"] if not assertion_holds(files, a)]
            if check == "assertions":
                if not assertions_fail and any(
                    a["op"] in CHECKER_OPERATIONS for a in checks["assertions"]
                ):
                    counts["wrong solutions the reference checker decides"] += 1
                elif not assertions_fail:
                    problems.append(f"{label}: every assertion holds")
            elif check == "behaviour":
                if invalid_schema or static:
                    problems.append(f"{label}: rejected before behaviour: {static}")
                elif not failed:
                    problems.append(f"{label}: every behaviour case holds")
            elif check == "validity":
                if wrong.name == "misspelt-field":
                    field = expect["field"]
                    differ = strings_that_differ(references[language], files)
                    if len(differ) != 1:
                        problems.append(
                            f"{label}: differs from the reference in {len(differ)} places, not one"
                        )
                        continue
                    pointer, old, new = differ[0]
                    if not (isinstance(old, str) and isinstance(new, str)):
                        problems.append(f"{label}: the difference is not in a string")
                        continue
                    entries = [e for e in behaviour if f"/{e['file']}{e['pointer']}" == pointer]
                    if not entries:
                        problems.append(
                            f"{label}: the misspelt string {pointer} has no behaviour entry"
                        )
                        continue
                    diagnostics = static_check(language, new, entries[0]["types"])
                    if any(d.get("actual") == field for d in diagnostics):
                        counts["paired controls the spike detects"] += 1
                    else:
                        notes.append(f"{label}: the spike's static check does not report '{field}'")
                    if static_check(language, old, entries[0]["types"]):
                        problems.append(f"{label}: the reference string has a diagnostic")
                    counts["paired controls"] += 1
                elif "code" in expect and str(expect["code"])[2] not in "SX":
                    # A rule of static validation beyond expressions: the reference checker's.
                    counts["wrong solutions the reference checker decides"] += 1
                elif not (invalid_schema or static):
                    problems.append(f"{label}: neither the schema nor the static check rejects it")
            else:
                problems.append(f"{label}: unknown check {check}")


def main() -> int:
    problems: list[str] = []
    notes: list[str] = []
    counts = {
        "tasks": 0,
        "reference solutions": 0,
        "behaviour cases": 0,
        "wrong solutions": 0,
        "paired controls": 0,
        "paired controls the spike detects": 0,
        "alternative solutions": 0,
        "wrong solutions the reference checker decides": 0,
    }
    roots = [TASKS, *sorted(p for p in REVISIONS.glob("*") if p.is_dir())]
    task_dirs = sorted(p.parent for root in roots for p in root.glob("*/*/task.yaml"))
    manifests = sorted(
        p
        for d in task_dirs
        for kind in ("wrong", "alternatives")
        for p in (d / kind).rglob("*.yaml")
        if p.name != "expect.yaml"
    )
    invalid = schema_invalid(manifests)
    for task_dir in task_dirs:
        counts["tasks"] += 1
        check_task(task_dir, problems, notes, counts, invalid)
    print(json.dumps({"counts": counts, "problems": problems, "notes": notes}, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
