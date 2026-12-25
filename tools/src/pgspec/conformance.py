"""Running the schema-level validation cases of the suite, as a runner of an engine would.

The checker of this repository is not an engine: it validates documents against their
schemas and implements no static rule. It therefore executes exactly the validation cases
whose result schema validation alone decides, and it selects them by what they exercise,
never by what they expect: a case that gives only manifests, cites no rule beyond the
schema-level codes of the area `S`, and each of whose manifests violates its schema. A
manifest that violates its schema takes part in no other rule (validation.md, How the
rules are applied), so its diagnostics are those of its schema and nothing more. A case
with a manifest that is valid under its schema depends on every static rule, whatever it
expects, and awaits an engine like every other case.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Final

from pgspec.canonical import inexact_numbers
from pgspec.config import MANIFEST_KINDS, SCHEMA_DIAGNOSTIC_AREA
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, json_equal
from pgspec.schemas import SchemaSet

# The schema each kind selects, and the envelope for a document that names no kind.
KIND_SCHEMAS = {
    kind: f"schemas/{re.sub(r'(?<!^)(?=[A-Z])', '-', kind).lower()}.schema.json"
    for kind in MANIFEST_KINDS
}
ENVELOPE_SCHEMA = "schemas/common/envelope.schema.json"

# The members of `given` beside the manifests: context that only an engine can apply.
CONTEXT_MEMBERS = ("files", "environment", "registry", "now")

ENGINE_NAME = "pgspec"

# Why a case of a type that only an engine can run awaits one, where the general reason
# does not say it.
_ENGINE_ONLY = {
    "http": (
        "a case of the type `http`: only a host of an engine answers requests to its control API"
    ),
    "eval": "a case of the type `eval`: only a host of an engine runs an evaluation suite",
}


def schema_of(manifest: JsonValue) -> str:
    """Return the schema a manifest is validated against: that of its kind, or the envelope.

    A document that is not an object, or whose `kind` is not one of the kinds, has no
    schema of its own; the envelope, which every manifest has, reports what is wrong.
    """
    kind = manifest.get("kind") if isinstance(manifest, dict) else None
    if isinstance(kind, str) and kind in KIND_SCHEMAS:
        return KIND_SCHEMAS[kind]
    return ENVELOPE_SCHEMA


def _expected(case: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    expect = case.get("expect")
    diagnostics = expect.get("diagnostics") if isinstance(expect, dict) else None
    if not isinstance(diagnostics, list):
        return []
    return [item for item in diagnostics if isinstance(item, dict)]


def expected_codes(case: dict[str, JsonValue]) -> list[str]:
    """Return the distinct codes a case expects, sorted.

    They are the diagnostics of a validation case, the code of an expression case, and the
    diagnostics of the error bodies of an http case.
    """
    codes: set[str] = set()
    for item in _expected(case):
        code = item.get("code")
        if isinstance(code, str):
            codes.add(code)
    expect = case.get("expect")
    code = expect.get("code") if isinstance(expect, dict) else None
    if isinstance(code, str):
        codes.add(code)
    codes.update(_response_codes(expect))
    return sorted(codes)


def _response_codes(expect: JsonValue) -> set[str]:
    """Return the codes of the error bodies an http case expects."""
    responses = expect.get("responses") if isinstance(expect, dict) else None
    codes: set[str] = set()
    for response in responses if isinstance(responses, list) else []:
        body = response.get("body") if isinstance(response, dict) else None
        listed = body.get("diagnostics") if isinstance(body, dict) else None
        for item in listed if isinstance(listed, list) else []:
            code = item.get("code") if isinstance(item, dict) else None
            if isinstance(code, str):
                codes.add(code)
    return codes


def context_of(case: dict[str, JsonValue]) -> list[str]:
    """Return the members of context that a case gives beside its manifests."""
    given = case.get("given")
    if not isinstance(given, dict):
        return []
    return [member for member in CONTEXT_MEMBERS if member in given]


def rules_of(case: dict[str, JsonValue]) -> list[str]:
    """Return the identifiers of the rules a case cites as the ones it exercises."""
    rules = case.get("rules")
    if not isinstance(rules, list):
        return []
    return [rule for rule in rules if isinstance(rule, str)]


def _manifests(case: dict[str, JsonValue]) -> dict[str, JsonValue]:
    given = case.get("given")
    manifests = given.get("manifests") if isinstance(given, dict) else None
    return manifests if isinstance(manifests, dict) else {}


def _is_schema_rule(rule: str) -> bool:
    return len(rule) > 2 and rule.startswith("PG") and rule[2] == SCHEMA_DIAGNOSTIC_AREA


def _diagnose(
    case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable
) -> dict[str, list["Reported"]]:
    """Return what schema validation reports for each manifest of ``case``, by its name."""
    reported: dict[str, list[Reported]] = {}
    for name, manifest in _manifests(case).items():
        found = distinct(
            Reported(
                name,
                diagnostic.pointer,
                diagnostic.code,
                diagnostic.message,
                ABSENT if diagnostic.expected is None else diagnostic.expected,
            )
            for diagnostic in schemas.diagnose(schema_of(manifest), manifest, table)
        )
        reported[name] = sorted(found, key=lambda r: (r.pointer, r.code, r.message))
    return reported


def _awaiting(case: dict[str, JsonValue], reported: dict[str, list["Reported"]]) -> str | None:
    kind = case.get("type")
    if kind != "validation":
        return _ENGINE_ONLY.get(
            str(kind),
            f"a case of the type `{kind}`: only an engine evaluates expressions and "
            "decides commands",
        )
    context = context_of(case)
    if context:
        return "gives context beyond the manifests, which only an engine applies: " + ", ".join(
            f"`{member}`" for member in context
        )
    beyond = [rule for rule in rules_of(case) if not _is_schema_rule(rule)]
    if beyond:
        return "exercises rules beyond schema validity: " + ", ".join(beyond)
    if not reported:
        return "gives no manifest"
    accepted = [name for name, found in reported.items() if not found]
    if accepted:
        return (
            "a manifest valid under its schema takes part in the static rules, which only an "
            "engine checks: " + ", ".join(f"`{name}`" for name in accepted)
        )
    return None


def awaiting(case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable) -> str | None:
    """Return why the checker cannot execute ``case``, or ``None`` when it can.

    The answer depends on what the case gives and cites, and on what schema validation
    finds in its manifests; never on what the case expects.
    """
    return _awaiting(case, _diagnose(case, schemas, table))


class Absent(Enum):
    """The type of `ABSENT`: a diagnostic that has no `expected` member at all."""

    ABSENT = "absent"

    def __repr__(self) -> str:
        """Show the marker as its name, as messages quote it."""
        return "ABSENT"


# A reported diagnostic without `expected`, which is not one whose `expected` is JSON `null`.
ABSENT: Final = Absent.ABSENT


@dataclass(frozen=True, eq=False)
class Reported:
    """A diagnostic the checker reports for one manifest of a case.

    Two reported diagnostics are the same diagnostic when their source, pointer, code and
    message are equal and their `expected` members are both absent or equal as JSON data.
    The hash leaves `expected` out, because a JSON object or array has none and because
    values that are equal as JSON data (`1` and `1.0`) need not hash alike in Python.
    """

    source: str
    pointer: str
    code: str
    message: str
    expected: JsonValue | Absent = ABSENT

    def _identity(self) -> tuple[str, str, str, str]:
        return (self.source, self.pointer, self.code, self.message)

    def __eq__(self, other: object) -> bool:
        """Compare as diagnostics: `expected` as JSON data, absent apart from `null`."""
        if not isinstance(other, Reported):
            return NotImplemented
        return self._identity() == other._identity() and same_expected(
            self.expected, other.expected
        )

    def __hash__(self) -> int:
        """Hash without `expected`, which equality compares as JSON data."""
        return hash(self._identity())

    def as_record(self) -> dict[str, JsonValue]:
        """Return the diagnostic in the format of the specification, with its source."""
        record: dict[str, JsonValue] = {
            "code": self.code,
            "severity": "error",
            "message": self.message or "the value violates its schema",
            "pointer": self.pointer,
            "source": self.source,
        }
        if not isinstance(self.expected, Absent):
            record["expected"] = self.expected
        return record


@dataclass(frozen=True)
class Execution:
    """The outcome of a case the checker executed."""

    passed: bool
    reported: tuple[Reported, ...]
    differences: tuple[str, ...]

    def actual(self) -> dict[str, JsonValue]:
        """Return what was produced, in the shape of the `expect` of a validation case."""
        diagnostics: list[JsonValue] = [item.as_record() for item in self.reported]
        outcome = "invalid" if self.reported else "valid"
        return {"outcome": outcome, "diagnostics": diagnostics}


def execute(case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable) -> Execution:
    """Validate every manifest of ``case`` against its schema and compare with the expectation.

    The comparison follows the rules of the case format: the outcome, every expected
    diagnostic matched by code, pointer, source and, where given, severity, and with
    additional diagnostics forbidden no reported error or warning that is not expected.
    Every diagnostic of a schema violation has the severity `error`.
    """
    return _compare(case, _diagnose(case, schemas, table))


def schema_level_execution(
    case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable
) -> Execution | None:
    """Execute ``case`` when the checker can, as `awaiting` decides; ``None`` otherwise."""
    found = _diagnose(case, schemas, table)
    return None if _awaiting(case, found) is not None else _compare(case, found)


def compare(case: dict[str, JsonValue], found: dict[str, list[Reported]]) -> Execution:
    """Compare what was reported for each manifest, by its name, with what ``case`` expects."""
    return _compare(case, found)


def _compare(case: dict[str, JsonValue], found: dict[str, list[Reported]]) -> Execution:
    manifests = _manifests(case)
    reported = distinct(item for items in found.values() for item in items)
    ordered = tuple(sorted(reported, key=lambda r: (r.source, r.pointer, r.code)))
    only = next(iter(manifests)) if len(manifests) == 1 else None
    expect = case.get("expect")
    expect = expect if isinstance(expect, dict) else {}
    differences: list[str] = []
    outcome = expect.get("outcome")
    if outcome == "valid" and ordered:
        differences.append("the outcome is `valid`, but errors are reported")
    if outcome == "invalid" and not ordered:
        differences.append("the outcome is `invalid`, but no error is reported")
    keys = {(r.source, r.pointer, r.code) for r in ordered}
    matched: set[tuple[str, str, str]] = set()
    for item in _expected(case):
        source = item.get("source", only)
        key = (str(source), str(item.get("pointer")), str(item.get("code")))
        if key in keys and item.get("severity", "error") == "error":
            if "expected" in item and not any(
                (r.source, r.pointer, r.code) == key and _same_expected(item["expected"], r)
                for r in ordered
            ):
                differences.append(
                    f"expected {key[2]} at {key[1]!r} of {key[0]} is reported without "
                    f"`expected` equal to {item['expected']!r}"
                )
                continue
            matched.add(key)
        else:
            differences.append(f"expected {key[2]} at {key[1]!r} of {key[0]} is not reported")
    if expect.get("additionalDiagnostics", "forbidden") == "forbidden":
        differences.extend(
            f"{r.code} at {r.pointer!r} of {r.source} is reported but not expected"
            for r in ordered
            if (r.source, r.pointer, r.code) not in matched
        )
    return Execution(not differences, ordered, tuple(differences))


def _same_expected(wanted: JsonValue, reported: Reported) -> bool:
    """Whether a reported diagnostic has the `expected` a case states, by JSON equality."""
    return same_expected(wanted, reported.expected)


def same_expected(one: JsonValue | Absent, two: JsonValue | Absent) -> bool:
    """Whether two `expected` members are both absent, or both present and equal as JSON data.

    Absent and `null` differ: a diagnostic without `expected` does not have the `expected`
    `null`, nor the reverse.
    """
    if isinstance(one, Absent) or isinstance(two, Absent):
        return one is two
    return json_equal(one, two)


def distinct(items: Iterable[Reported]) -> list[Reported]:
    """Return ``items`` without repetitions, in their order: a diagnostic reported twice
    counts once. Equality of `Reported` compares `expected` as JSON data, so a list of
    diagnostics whose `expected` is an object or an array is reduced as well.
    """
    kept: list[Reported] = []
    for item in items:
        if item not in kept:
            kept.append(item)
    return kept


# The code of a number that does not survive the round trip of canonical JSON.
INEXACT_NUMBER_CODE = "PGV058"


def unexpected_inexact_numbers(
    case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable
) -> list[tuple[str, str]]:
    """Return each number of a manifest that canonical JSON changes and the case omits.

    Every engine reports such a number with `PGV058` (versioning.md, Canonical JSON), so a
    validation case whose manifest holds one, valid under its schema, expects `PGV058` at
    it unless additional diagnostics are allowed. A manifest that violates its schema
    takes part in no other rule. Each item is the name of the manifest and the pointer.
    """
    expect = case.get("expect")
    expect = expect if isinstance(expect, dict) else {}
    if case.get("type") != "validation" or expect.get("additionalDiagnostics") == "allowed":
        return []
    manifests = _manifests(case)
    only = next(iter(manifests)) if len(manifests) == 1 else None
    expected = {
        (str(item.get("source", only)), str(item.get("pointer")))
        for item in _expected(case)
        if item.get("code") == INEXACT_NUMBER_CODE
    }
    missing: list[tuple[str, str]] = []
    for name, manifest in manifests.items():
        inexact = [pointer for pointer, _ in inexact_numbers(manifest)]
        if not inexact or schemas.diagnose(schema_of(manifest), manifest, table):
            continue
        missing.extend((name, p) for p in inexact if (name, p) not in expected)
    return missing


@dataclass(frozen=True)
class Entry:
    """The entry of one case of the suite in the result file."""

    identifier: str
    outcome: str
    detail: JsonValue = None
    message: str | None = None

    def as_record(self) -> dict[str, JsonValue]:
        """Return the entry in the conformance result format."""
        record: dict[str, JsonValue] = {"id": self.identifier, "outcome": self.outcome}
        if self.outcome == "fail":
            record["actual"] = self.detail
            if self.message:
                record["message"] = self.message
        elif self.outcome == "skip":
            record["reason"] = self.detail
        elif self.outcome == "error":
            record["message"] = self.message or "the case cannot be read"
        return record


def entry_for(
    identifier: str, case: dict[str, JsonValue], schemas: SchemaSet, table: DiagnosticTable
) -> Entry:
    """Run or skip one case of the suite and return its entry."""
    found = _diagnose(case, schemas, table)
    reason = _awaiting(case, found)
    if reason is not None:
        return Entry(identifier, "skip", f"awaits an engine: {reason}")
    execution = _compare(case, found)
    if execution.passed:
        return Entry(identifier, "pass")
    return Entry(identifier, "fail", execution.actual(), "; ".join(execution.differences))


def result_document(entries: list[Entry], spec_version: str, version: str) -> JsonValue:
    """Return the result file: one entry per case of the suite, in the order of the ids."""
    ordered = sorted(entries, key=lambda entry: entry.identifier)
    totals: dict[str, JsonValue] = {"cases": len(ordered)}
    for outcome in ("pass", "fail", "skip", "error"):
        totals[outcome] = sum(1 for entry in ordered if entry.outcome == outcome)
    cases: list[JsonValue] = [entry.as_record() for entry in ordered]
    return {
        "formatVersion": 1,
        "engine": {"name": ENGINE_NAME, "version": version},
        "specVersion": spec_version,
        "cases": cases,
        "totals": totals,
    }
