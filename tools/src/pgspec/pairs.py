"""Validation cases generated from the assignability pairs of the schema-profile spike.

Each pair of `spikes/schema-profile/pairs/*.yaml` gives a source schema, a target schema
and the verdict of the assignability algorithm. The generated case puts the pair on one
edge whose two sides are types and nothing else: the input type of an agent, the source,
and the input type of a guardrail that checks that input, the target. No expression
stands between them, so the verdict of the edge is the verdict of the algorithm for the
pair and nothing else: the case expects no diagnostic when the pair is assignable, and
`PGV021` at the guardrail's `uses` when it is not, conservative pairs included.
"""

from pathlib import Path

from pgspec.documents import DocumentError, JsonValue, load_document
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
    manifests: dict[str, JsonValue] = dict(_manifests(pair.get("source"), pair.get("target")))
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
