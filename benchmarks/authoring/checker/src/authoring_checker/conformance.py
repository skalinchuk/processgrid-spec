"""The validation cases of the conformance suite that the checker can execute.

A validation case is executed when it gives only manifests and either cites no rule beyond the
codes of the area S — then, as the specification's own checker does, only when every manifest
violates its schema — or cites only rules the checker implements and gives only manifests of the
kinds whose rules it checks. Every case is run with CEL, the expression language of the
specification. Which cases run depends on what they give and cite, never on what they expect.

The result is written in the format of `conformance/result.schema.json`, with every other case
of the suite as `skip`, and a companion file with the expected and actual code and pointer of
every executed case and the cases not executed, by rule. It is not a claim of conformance: the
checker is benchmark tooling, not an engine.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from authoring_checker import __version__
from authoring_checker.jsondata import Json, load_yaml
from authoring_checker.languages import language
from authoring_checker.spec import FileReport, validate_texts
from authoring_checker.static import COVERED_KINDS, IMPLEMENTED_RULES, check_static

ENGINE = "authoring-benchmark-reference-checker"
RESULT_PATH = "conformance/results/reference-checker.json"
DETAILS_PATH = "conformance/results/reference-checker.details.json"
SCHEMA_AREA = "PGS"


@dataclass
class Outcome:
    """The outcome of one case."""

    id: str
    outcome: str
    reason: str = ""
    expected: list[dict[str, Json]] = field(default_factory=list[dict[str, Json]])
    actual: list[dict[str, Json]] = field(default_factory=list[dict[str, Json]])
    differences: list[str] = field(default_factory=list[str])
    rules: tuple[str, ...] = ()

    def entry(self) -> dict[str, Json]:
        """The entry of the result file."""
        out: dict[str, Json] = {"id": self.id, "outcome": self.outcome}
        if self.outcome == "skip":
            out["reason"] = self.reason
        elif self.outcome == "fail":
            out["actual"] = {
                "outcome": "invalid" if self.actual else "valid",
                "diagnostics": cast("Json", self.actual),
            }
            out["message"] = "; ".join(self.differences)
        return out


@dataclass
class Run:
    """The outcomes of every case of the suite."""

    outcomes: list[Outcome]
    spec_version: str

    @property
    def failed(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.outcome not in {"pass", "skip"}]

    @property
    def executed(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.outcome != "skip"]

    def result(self) -> dict[str, Json]:
        """The result file, in the format of `conformance/result.schema.json`."""
        totals: dict[str, Json] = {"cases": len(self.outcomes)}
        for outcome in ("pass", "fail", "skip", "error"):
            totals[outcome] = sum(1 for o in self.outcomes if o.outcome == outcome)
        return {
            "formatVersion": 1,
            "engine": {"name": ENGINE, "version": __version__},
            "specVersion": self.spec_version,
            "cases": [o.entry() for o in self.outcomes],
            "totals": totals,
        }

    def details(self) -> dict[str, Json]:
        """The expected and actual diagnostics of the executed cases, and the cases skipped."""
        by_rule: dict[str, list[Json]] = {}
        other: dict[str, list[Json]] = {}
        for item in self.outcomes:
            if item.outcome != "skip":
                continue
            missing = sorted(r for r in item.rules if r not in IMPLEMENTED_RULES)
            if item.reason.startswith("cites rules") and missing:
                for rule in missing:
                    by_rule.setdefault(rule, []).append(item.id)
            else:
                other.setdefault(item.reason, []).append(item.id)
        return {
            "formatVersion": 1,
            "description": (
                "The validation cases the reference checker of the authoring benchmark executes, "
                "with the expected and the actual code and pointer of each, and the cases it does "
                "not execute: by the rule it does not implement, or by the reason."
            ),
            "implementedRules": cast("Json", sorted(IMPLEMENTED_RULES)),
            "executed": [
                {
                    "id": o.id,
                    "outcome": o.outcome,
                    "expected": cast("Json", o.expected),
                    "actual": cast("Json", o.actual),
                }
                for o in self.executed
            ],
            "notImplemented": {rule: by_rule[rule] for rule in sorted(by_rule)},
            "notExecuted": {reason: other[reason] for reason in sorted(other)},
        }


def _spec_version(root: Path) -> str:
    for line in (root / "tools" / "src" / "pgspec" / "config.py").read_text().splitlines():
        if line.startswith("SPEC_VERSION"):
            return line.split("=", 1)[1].strip().strip('"')
    return "0.0.0"  # pragma: no cover - the configuration always names it


def run_suite(root: Path, cases: Path | None = None) -> Run:
    """Run every case of the suite under `cases` (the suite of `root` by default)."""
    directory = cases or root / "conformance" / "cases"
    loaded: list[tuple[Path, dict[str, Json]]] = []
    outcomes: dict[str, Outcome] = {}
    for path in sorted(directory.rglob("*.yaml")):
        data = load_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            outcomes[path.stem] = Outcome(path.stem, "error", reason="not a case")
            continue
        loaded.append((path, data))
    candidates: list[tuple[str, dict[str, Json], tuple[str, ...], bool]] = []
    for _path, case in loaded:
        case_id = str(case.get("id"))
        rules = tuple(str(r) for r in cast("list[Json]", case.get("rules", []) or []))
        reason = _reason(case, rules)
        if reason is not None:
            outcomes[case_id] = Outcome(case_id, "skip", reason=reason, rules=rules)
            continue
        schema_level = all(r.startswith(SCHEMA_AREA) for r in rules)
        candidates.append((case_id, case, rules, schema_level))
    texts: dict[str, str] = {}
    for case_id, case, _rules, _level in candidates:
        for name, manifest in _manifests(case).items():
            texts[f"{case_id}/{name}"] = json.dumps(manifest, ensure_ascii=False) + "\n"
    reports = validate_texts(root, texts)
    for case_id, case, rules, schema_level in candidates:
        outcomes[case_id] = _execute(root, case_id, case, rules, schema_level, reports)
    ordered = [outcomes[key] for key in sorted(outcomes)]
    return Run(ordered, _spec_version(root))


def _manifests(case: dict[str, Json]) -> dict[str, Json]:
    given = case.get("given")
    manifests = given.get("manifests") if isinstance(given, dict) else None
    return manifests if isinstance(manifests, dict) else {}


def _reason(case: dict[str, Json], rules: tuple[str, ...]) -> str | None:
    kind = case.get("type")
    if kind != "validation":
        return f"a case of the type `{kind}`: the reference checker only executes validation cases"
    given = case.get("given")
    beyond = sorted(k for k in given if k != "manifests") if isinstance(given, dict) else []
    if beyond:
        return f"gives context beyond the manifests ({', '.join(beyond)}), which is not read"
    if all(r.startswith(SCHEMA_AREA) for r in rules):
        return None
    missing = sorted(
        r for r in rules if not r.startswith(SCHEMA_AREA) and r not in IMPLEMENTED_RULES
    )
    if missing:
        return f"cites rules the reference checker does not implement: {', '.join(missing)}"
    kinds = sorted(
        {
            str(m.get("kind")) if isinstance(m, dict) else "(not an object)"
            for m in _manifests(case).values()
        }
        - COVERED_KINDS
    )
    if kinds:
        return f"gives manifests of kinds whose rules are not checked: {', '.join(kinds)}"
    return None


def _execute(
    root: Path,
    case_id: str,
    case: dict[str, Json],
    rules: tuple[str, ...],
    schema_level: bool,
    reports: Mapping[str, FileReport],
) -> Outcome:
    manifests = _manifests(case)
    actual: list[dict[str, Json]] = []
    valid: dict[str, Json] = {}
    unchecked: set[str] = set()
    for name, manifest in manifests.items():
        report = reports[f"{case_id}/{name}"]
        for found in report.diagnostics:
            entry: dict[str, Json] = {
                "code": found["code"],
                "pointer": found.get("pointer", ""),
                "source": name,
                "severity": found.get("severity", "error"),
            }
            if "expected" in found:
                entry["expected"] = found["expected"]
            actual.append(entry)
        if report.diagnostics:
            metadata = manifest.get("metadata") if isinstance(manifest, dict) else None
            if isinstance(metadata, dict) and isinstance(metadata.get("name"), str):
                unchecked.add(str(metadata["name"]))
        else:
            valid[name] = manifest
    if schema_level and valid:
        return Outcome(
            case_id,
            "skip",
            reason="awaits an engine: a manifest is valid under its schema and the case cites "
            "no rule the reference checker implements",
            rules=rules,
        )
    static = check_static(valid, language("cel"), root, unchecked_names=frozenset(unchecked))
    for found in static.diagnostics:
        actual.append(
            {
                "code": found["code"],
                "pointer": found["pointer"],
                "source": found["source"],
                "severity": found["severity"],
            }
        )
    return _compare(case_id, case, manifests, actual, rules)


def json_equal(left: Json, right: Json) -> bool:
    """Equality of JSON data: numbers by value, a boolean never equal to a number."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_equal(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(map(json_equal, left, right))
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    return type(left) is type(right) and left == right


def _compare(
    case_id: str,
    case: dict[str, Json],
    manifests: dict[str, Json],
    actual: list[dict[str, Json]],
    rules: tuple[str, ...],
) -> Outcome:
    expect = case.get("expect")
    expect = expect if isinstance(expect, dict) else {}
    only = next(iter(manifests)) if len(manifests) == 1 else None
    expected: list[dict[str, Json]] = []
    for item in cast("list[Json]", expect.get("diagnostics", []) or []):
        if isinstance(item, dict):
            entry: dict[str, Json] = {
                "code": item.get("code"),
                "pointer": item.get("pointer"),
                "source": item.get("source", only),
            }
            if "severity" in item:
                entry["severity"] = item["severity"]
            if "expected" in item:
                entry["expected"] = item["expected"]
            expected.append(entry)
    unique: list[dict[str, Json]] = []
    for item in sorted(actual, key=lambda d: (str(d["source"]), str(d["pointer"]), str(d["code"]))):
        if item not in unique:
            unique.append(item)
    differences: list[str] = []
    errors = [d for d in unique if d["severity"] == "error"]
    if expect.get("outcome") == "valid" and errors:
        differences.append("the outcome is `valid`, but errors are reported")
    if expect.get("outcome") == "invalid" and not errors:
        differences.append("the outcome is `invalid`, but no error is reported")

    def matches(wanted: dict[str, Json], found: dict[str, Json]) -> bool:
        same = all(wanted[k] == found[k] for k in ("code", "pointer", "source"))
        if "expected" in wanted and not (
            "expected" in found and json_equal(wanted["expected"], found["expected"])
        ):
            return False
        return same and ("severity" not in wanted or wanted["severity"] == found["severity"])

    for wanted in expected:
        if not any(matches(wanted, found) for found in unique):
            differences.append(
                f"{wanted['code']} at {wanted['pointer']} of {wanted['source']} is not reported"
            )
    if expect.get("additionalDiagnostics", "forbidden") == "forbidden":
        for found in unique:
            if found["severity"] in ("error", "warning") and not any(
                matches(w, found) for w in expected
            ):
                differences.append(
                    f"{found['code']} at {found['pointer']} of {found['source']} is not expected"
                )
    return Outcome(
        case_id,
        "fail" if differences else "pass",
        expected=expected,
        actual=unique,
        differences=differences,
        rules=rules,
    )


def render(document: dict[str, Json]) -> str:
    """A JSON document in the canonical form of the repository."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"
