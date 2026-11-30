"""Validation cases generated from the assignability pairs of the schema-profile spike.

Each pair of `spikes/schema-profile/pairs/*.yaml` gives a source schema, a target schema
and the verdict of the assignability algorithm. The generated case puts the pair on one
edge whose two sides are types and nothing else: the input type of an agent, the source,
and the input type of a guardrail that checks that input, the target. No expression
stands between them, so the verdict of the edge is the verdict of the algorithm for the
pair and nothing else: the case expects no diagnostic when the pair is assignable, and
`PGV021` at the guardrail's `uses` when it is not, conservative pairs included.

The pairs are inputs of the algorithm, compared in exact arithmetic, and some of their
numbers do not survive the round trip of canonical JSON that a manifest requires. A case
writes each such number as the nearest number that survives on the same side of every
other number of the pair, so that the order of the numbers, and with it the verdict, is
kept and the case stays about assignability alone; it says so in its description.
"""

import math
from decimal import Decimal
from pathlib import Path

from pgspec.canonical import Number, canonical_text, survives
from pgspec.documents import DocumentError, JsonDecimal, JsonValue, load_document
from pgspec.yamltext import dump

PAIRS_DIRECTORY = "spikes/schema-profile/pairs"
CASES_DIRECTORY = "conformance/cases/validation"
# Every case whose id begins with this prefix is generated, and no other.
ID_PREFIX = "validation-assignability-"

AGENT = "agents/check-value.yaml"
GUARDRAIL = "skills/screen-value.yaml"
GUARDRAIL_POINTER = "/spec/policy/guardrails/0/uses"

VERDICT: JsonValue = {
    "type": "object",
    "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["pass"],
    "additionalProperties": False,
}


class PairError(Exception):
    """A file of pairs that cannot be turned into cases."""


# How many doubles a representation moves away from the nearest one, at most.
_STEPS = 8


def _numbers(value: JsonValue) -> list[Number]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | Decimal):
        return [value]
    if isinstance(value, dict):
        return [number for member in value.values() for number in _numbers(member)]
    if isinstance(value, list):
        return [number for item in value for number in _numbers(item)]
    return []


def _has_key(value: JsonValue, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_has_key(member, key) for member in value.values())
    if isinstance(value, list):
        return any(_has_key(item, key) for item in value)
    return False


def _sign(value: Decimal) -> int:
    return (value > 0) - (value < 0)


def _integral(value: Number) -> bool:
    return Decimal(value) == Decimal(value).to_integral_value()


def _keeps_order(mapping: dict[Number, Number]) -> bool:
    values = [*mapping, 0]
    for a in values:
        for b in values:
            before = _sign(Decimal(a) - Decimal(b))
            after = _sign(Decimal(mapping.get(a, a)) - Decimal(mapping.get(b, b)))
            if before != after:
                return False
    return all(_integral(a) == _integral(b) for a, b in mapping.items())


def _surviving(number: Number, others: list[Number], origin: str) -> Number:
    """Return the number nearest ``number`` that survives, on its side of every other."""
    text = canonical_text(number)
    if text is None:
        raise PairError(f"{origin}: the number {number} is beyond the range of a double")
    value = float(text)
    for _ in range(_STEPS):
        written = Decimal(repr(value))
        candidate: Number = int(written) if isinstance(number, int) else JsonDecimal(repr(value))
        if _keeps_order({number: candidate, **{other: other for other in others}}):
            return candidate
        value = math.nextafter(value, math.inf if written < Decimal(number) else -math.inf)
    raise PairError(f"{origin}: no number that survives canonical JSON stands for {number}")


def representation(
    source: JsonValue, target: JsonValue, origin: str
) -> tuple[JsonValue, JsonValue, dict[Number, Number]]:
    """Return the two schemas of a pair as a manifest can hold them, and what was rewritten.

    Every number that does not survive the round trip of canonical JSON is replaced by the
    nearest one that does on the same side of every other number of the pair and of zero,
    and with the same integrality. A pair with `multipleOf` is not rewritten: divisibility
    is not kept by the order of the numbers.
    """
    numbers = _numbers(source) + _numbers(target)
    inexact = sorted({number for number in numbers if not survives(number)})
    if not inexact:
        return source, target, {}
    if _has_key(source, "multipleOf") or _has_key(target, "multipleOf"):
        raise PairError(f"{origin}: a pair with multipleOf holds a number canonical JSON changes")
    exact = sorted({number for number in numbers if survives(number)})
    mapping = {number: _surviving(number, exact, origin) for number in inexact}
    if not _keeps_order(mapping):
        raise PairError(f"{origin}: the numbers that survive canonical JSON change the order")

    def rewrite(value: JsonValue) -> JsonValue:
        if isinstance(value, bool):
            return value
        if isinstance(value, int | Decimal):
            return mapping.get(value, value)
        if isinstance(value, dict):
            return {key: rewrite(member) for key, member in value.items()}
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        return value

    return rewrite(source), rewrite(target), mapping


def _manifests(source: JsonValue, target: JsonValue) -> dict[str, JsonValue]:
    agent: JsonValue = {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Agent",
        "metadata": {"name": "check-value", "version": "1.0.0"},
        "spec": {
            "description": (
                "Reads a value of the source type; its guardrail screens the value first."
            ),
            "model": {"connection": "reader"},
            "instructions": "Say whether the value is complete.",
            "input": source,
            "output": {
                "type": "object",
                "properties": {"complete": {"type": "boolean"}},
                "required": ["complete"],
                "additionalProperties": False,
            },
            "policy": {
                "maxTurns": 1,
                "guardrails": [{"uses": "screen-value@^1", "check": "input"}],
            },
        },
    }
    guardrail: JsonValue = {
        "apiVersion": "processgrid/v1alpha1",
        "kind": "Skill",
        "metadata": {"name": "screen-value", "version": "1.0.0"},
        "spec": {
            "description": "Screens a value of the target type before the agent reads it.",
            "input": target,
            "output": VERDICT,
            "effects": ["model.invoke"],
            "connections": {"screener": "model-provider"},
            "implementation": {
                "kind": "prompt",
                "model": {"connection": "screener"},
                "template": "Decide whether the value may be given to the laboratory assistant.",
            },
        },
    }
    return {AGENT: agent, GUARDRAIL: guardrail}


def _case(group: str, pair: dict[str, JsonValue], origin: str) -> dict[str, JsonValue]:
    name = pair.get("name")
    expected = pair.get("expected")
    if not isinstance(name, str) or not isinstance(expected, bool):
        raise PairError(f"{origin}: every pair has a string `name` and a boolean `expected`")
    conservative = pair.get("conservative") is True
    note = pair.get("note")
    if expected:
        verdict = (
            "The algorithm answers that the source is assignable to the target, so the edge holds"
            " and no diagnostic is reported."
        )
    elif conservative:
        verdict = (
            "Every value of the source is valid against the target, but this is a conservative "
            "case of the algorithm: it answers that the source is not assignable, and "
            "assignability is what the algorithm answers, so the edge is reported."
        )
    else:
        verdict = (
            "The algorithm answers that the source is not assignable to the target, so the edge "
            "is reported."
        )
    description = (
        f"The assignability pair `{name}` ({group}) on one edge of type to type: the input "
        "type of the agent is the source, and the input type of its input guardrail the "
        f"target. {verdict}"
    )
    if isinstance(note, str):
        description += f" {note}"
    source, target, rewritten = representation(pair.get("source"), pair.get("target"), origin)
    if rewritten:
        written = "; ".join(f"{number} as {mapping}" for number, mapping in rewritten.items())
        description += (
            " A manifest holds only numbers that survive the round trip of canonical JSON, so "
            f"the manifests write {written}: the nearest number that survives on the same "
            "side of every other number of the pair, which keeps the verdict."
        )
    expect: dict[str, JsonValue] = {"outcome": "valid"}
    if not expected:
        diagnostic: JsonValue = {
            "code": "PGV021",
            "pointer": GUARDRAIL_POINTER,
            "source": AGENT,
            "severity": "error",
        }
        expect = {"outcome": "invalid", "diagnostics": [diagnostic]}
    tags: list[JsonValue] = ["assignability", group]
    if conservative:
        tags.append("conservative")
    manifests: dict[str, JsonValue] = dict(_manifests(source, target))
    return {
        "formatVersion": 1,
        "id": f"{ID_PREFIX}{group}-{name}",
        "type": "validation",
        "title": f"Assignability, {group}: {name}"[:100],
        "description": description,
        "tags": tags,
        "rules": ["PGV021"],
        "given": {"manifests": manifests},
        "expect": expect,
    }


def generate_pair_cases(root: Path) -> dict[str, str]:
    """Return the text of every generated case, by its path in the repository."""
    directory = root / PAIRS_DIRECTORY
    cases: dict[str, str] = {}
    for path in sorted(directory.glob("*.yaml")):
        origin = f"{PAIRS_DIRECTORY}/{path.name}"
        try:
            pairs = load_document(path)
        except DocumentError as error:
            raise PairError(f"{origin}: {error.message}") from error
        if not isinstance(pairs, list):
            raise PairError(f"{origin}: a file of pairs is a list")
        for pair in pairs:
            if not isinstance(pair, dict):
                raise PairError(f"{origin}: every pair is an object")
            case = _case(path.stem, pair, origin)
            target = f"{CASES_DIRECTORY}/{case['id']}.yaml"
            if target in cases:
                raise PairError(f"{origin}: the pair {pair.get('name')!r} is not unique")
            cases[target] = dump(case)
    return cases
