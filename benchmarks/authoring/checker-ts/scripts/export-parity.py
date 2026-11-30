"""Export what the Python prototype of the expression spike reports, as the parity fixture.

The TypeScript checker must report the same diagnostics, member for member, on every static
case of the spike's test tables and intents, and on the misspelt names derived from them. This
script runs the prototype on those inputs and writes the results as JSON. It is run with the
spike's own project, which it imports:

    cd spikes/expressions && PYTHONSAFEPATH=1 PYTHONPATH=.. uv run --locked python \
        ../../benchmarks/authoring/checker-ts/scripts/export-parity.py \
        ../../benchmarks/authoring/checker-ts/test/fixtures/parity.json
"""

from __future__ import annotations

import json
import re
import sys
from itertools import permutations
from pathlib import Path
from typing import Any

import yaml
from expressions.cel import api, regex_subset
from expressions.cel import celtypes as t
from expressions.common.diagnostics import Diagnostic, Json
from expressions.common.intents import load_all
from expressions.jmespath import adapter as jmespath
from expressions.jsonata import adapter as jsonata
from expressions.tests import test_adapters, test_cel_cases, test_mistakes, test_paths, test_syntax
from expressions.tests import test_unions as unions
from expressions.tests.fixtures import SCHEMAS

TESTS = Path(test_cel_cases.__file__).parent


def dump(found: Diagnostic) -> dict[str, Json]:
    out: dict[str, Json] = {
        "code": found.code,
        "message": found.message,
        "start": found.start,
        "end": found.end,
    }
    if found.has_expected:
        out["expected"] = found.expected
    if found.has_actual:
        out["actual"] = found.actual
    if found.fix is not None:
        out["fix"] = found.fix
    if found.replacement is not None:
        out["replacement"] = found.replacement
    return out


class Collector:
    def __init__(self) -> None:
        self.schemas: dict[str, Json] = {}
        self.cases: list[dict[str, Json]] = []
        self.seen: set[tuple[str, str, str, str]] = set()

    def scope(self, name: str, schemas: dict[str, Json]) -> str:
        self.schemas.setdefault(name, schemas)
        return name

    def add(self, origin: str, language: str, kind: str, scope: str, text: str) -> None:
        key = (language, kind, scope, text)
        if key in self.seen:
            return
        self.seen.add(key)
        schemas: Any = self.schemas[scope]
        case: dict[str, Json] = {
            "origin": origin,
            "language": language,
            "kind": kind,
            "scope": scope,
            "text": text,
        }
        if language == "cel" and kind == "expression":
            checked = api.check(text, schemas)
            case["diagnostics"] = [dump(d) for d in checked.diagnostics]
            if checked.ok:
                case["type"] = t.name(checked.type)
        elif language == "cel":
            manifest = api.check_manifest_string(text, schemas)
            case["diagnostics"] = [dump(d) for d in manifest.diagnostics]
        else:
            module = jsonata if language == "jsonata" else jmespath
            case["diagnostics"] = [dump(d) for d in module.check_names(text, schemas)]
        self.cases.append(case)


def property_names(schema: Json) -> set[str]:
    """Every property name declared anywhere in a schema."""
    names: set[str] = set()
    if isinstance(schema, dict):
        properties = schema.get("properties")
        if isinstance(properties, dict):
            names.update(properties)
        for value in schema.values():
            names |= property_names(value)
    elif isinstance(schema, list):
        for item in schema:
            names |= property_names(item)
    return names


def misspell(name: str) -> str:
    """A plausible typing mistake: the last two letters swapped, or a letter doubled."""
    if len(name) >= 3 and name[-1] != name[-2]:
        return name[:-2] + name[-1] + name[-2]
    return name + name[-1]


def misspelt_variants(text: str, names: set[str]) -> list[str]:
    """The expression with one occurrence of one property name misspelt, for each occurrence."""
    out: list[str] = []
    for name in sorted(names):
        for match in re.finditer(
            rf"(?<![A-Za-z0-9_'\"$]){re.escape(name)}(?![A-Za-z0-9_'\"])", text
        ):
            out.append(text[: match.start()] + misspell(name) + text[match.end() :])
    return out


def main(target: Path) -> None:
    c = Collector()
    order = c.scope("order", SCHEMAS)
    for expression, _, _ in test_cel_cases.VALUES_CASES:
        c.add("cel value table", "cel", "expression", order, expression)
    for expression, _ in test_cel_cases.TYPE_ERRORS:
        c.add("cel type errors", "cel", "expression", order, expression)
    for expression, _ in test_cel_cases.EVALUATION_ERRORS:
        c.add("cel evaluation errors", "cel", "expression", order, expression)
    for expression, _ in test_syntax.SYNTAX_ERRORS:
        c.add("cel syntax errors", "cel", "expression", order, expression)
    for written, _, _ in test_mistakes.CATALOGUE:
        c.add("mistakes catalogue", "cel", "manifest", order, written)
    for value in [
        "Hi ${ steps.checkout.output.stauts }",
        "${ input.items.size() > 1 }",
        "${ input.status }",
        "Order ${ input.id } of ${input.totalCents} cents, vip ${ input.vip }, "
        "weight ${ input.weight }",
        "Costs $5, write $${ x } for an expression",
        "${ {'a': '}'}.a }",
        "${ input.id",
        "${   }",
        "x ${ 'a}",
        "List ${ input.tags }",
        "Customer ${ input.customer }",
        "Closed ${ input.closedAt }",
        "Item ${ input.items[9].sku }",
        "${ 'é' + input.idd } and ${ input.stauts }",
    ]:
        c.add("embedding", "cel", "manifest", order, value)

    paths = c.scope("paths", test_paths.SCHEMAS)
    for expression in [
        "input['a.b']",
        "has(input.a.b) ? input['a.b'] : 0",
        "has(input['a'].b) ? input['a.b'] : 0",
        "has(input['list[0]'].x) ? input.list[0].x : 0",
        "has(input.list[0].x) ? input['list[0]'].x : 0",
        "input.a.c != null ? input['a.c'] + 1 : 0",
        "input['a.c'] != null ? input.a.c + 1 : 0",
        "has(input.a.b) ? input.a.b : 0",
        "has(input['a'].b) ? input.a['b'] : 0",
        "has(input.list[0].x) ? input['list'][0].x : 0",
        "has(input['list[0]'].x) ? input['list[0]'].x : 0",
        "input.a.c != null ? input['a']['c'] + 1 : 0",
        "input['a.c'] != null ? input['a.c'] + 1 : 0",
        "input.a.b",
    ]:
        c.add("paths", "cel", "expression", paths, expression)

    for order_ in permutations("abc"):
        schema = unions.union(
            *(unions.variant(tag, {"value": unions.VALUE_TYPES[tag]}) for tag in order_)
        )
        name = c.scope("union-" + "".join(order_), {"input": schema})
        c.add("unions", "cel", "expression", name, "input.value + 1")
        for tag in "abc":
            c.add("unions", "cel", "expression", name, f"input.kind == '{tag}' ? input.value : 0")
    mixed: dict[str, Json] = {
        **unions.VALUE_TYPES,
        "a": {"type": "integer"},
        "d": {"type": "string"},
    }
    for order_ in permutations("abcd"):
        schema = unions.union(*(unions.variant(tag, {"value": mixed[tag]}) for tag in order_))
        c.add(
            "unions",
            "cel",
            "expression",
            c.scope("mixed-" + "".join(order_), {"input": schema}),
            "input.value",
        )
    compatible = c.scope(
        "compatible",
        {
            "input": unions.union(
                unions.variant("a", {"value": {"type": "string", "enum": ["x"]}}),
                unions.variant("b", {"value": {"type": "string", "enum": ["y"]}}),
                unions.variant("c", {"value": {"type": "string"}}),
            )
        },
    )
    c.add("unions", "cel", "expression", compatible, "input.value + '!'")
    only = c.scope("only", unions.ONLY_SCHEMAS)
    for expression in [
        "input.kind in ['a', input.kind] ? input.onlyA : 0",
        "input.kind in [input.kind, 'a'] ? input.onlyA : 0",
        "input.kind in ['a', 'a' + ''] ? input.onlyA : 0",
        "input.kind in state.kinds ? input.onlyA : 0",
        "input.kind in ['a'] + state.kinds ? input.onlyA : 0",
        "input.kind in ['a'] ? input.onlyA : 0",
        "input.kind in ['b'] ? input.onlyB : 0",
        "input.kind in ['a', \"a\"] ? input.onlyA : 0",
        "input.kind != 'a' ? input.onlyB : input.onlyA",
        "!(input.kind == 'a') ? input.onlyB : 0",
        "input.kind == 'a' && input.onlyA > 1",
        "input.kind != 'a' || input.onlyA > 1",
        "input.onlyC",
    ]:
        c.add("unions", "cel", "expression", only, expression)

    for emitter in ["pydantic", "zod", "typebox"]:
        loaded: Json = json.loads(
            (TESTS / "schemas" / f"discriminated-union-{emitter}.json").read_text(encoding="utf-8")
        )
        name = c.scope(f"emitter-{emitter}", {"input": loaded})
        for expression in ["input.kind", "input.kind == 'cat' ? input.lives : 0", "input.lives"]:
            c.add("schema mapping", "cel", "expression", name, expression)
    for keyword in ["anyOf", "oneOf"]:
        branches: list[Json] = [
            {
                "type": "object",
                "properties": {"kind": {"type": "string", "const": tag}, "n": {"type": "integer"}},
                "required": ["kind", "n"],
                "additionalProperties": False,
            }
            for tag in ("a", "b")
        ]
        c.add(
            "schema mapping",
            "cel",
            "expression",
            c.scope(f"tagged-{keyword}", {"input": {keyword: branches}}),
            "input.kind",
        )
        if keyword == "anyOf":
            both = c.scope("both-keywords", {"input": {"anyOf": branches, "oneOf": branches}})
            c.add("schema mapping", "cel", "expression", both, "input.kind")
    untagged = c.scope("untagged", {"input": {"anyOf": [{"type": "string"}, {"type": "integer"}]}})
    c.add("schema mapping", "cel", "expression", untagged, "input")
    for additional in (True, False):
        record: Json = {
            "type": "object",
            "properties": {"n": {"type": "integer"}},
            "required": ["n"],
            "additionalProperties": additional,
        }
        name = c.scope(f"record-{str(additional).lower()}", {"input": record})
        for expression in ["input.n", "input", "input.extra"]:
            c.add("schema mapping", "cel", "expression", name, expression)

    for language, table in (
        ("jsonata", test_adapters.JSONATA_MISSPELT),
        ("jmespath", test_adapters.JMESPATH_MISSPELT),
    ):
        for expression, _ in table:
            c.add("adapters misspelt", language, "expression", order, expression)
    for expression in test_adapters.JSONATA_MISSED:
        c.add("adapters missed", "jsonata", "expression", order, expression)
    for expression in test_adapters.JMESPATH_MISSED:
        c.add("adapters missed", "jmespath", "expression", order, expression)
    for in_jsonata, in_jmespath in test_adapters.NOT_DETECTED:
        c.add("adapters not detected", "jsonata", "expression", order, in_jsonata)
        c.add("adapters not detected", "jmespath", "expression", order, in_jmespath)
    c.add("adapters", "jmespath", "expression", order, "input.items.sku")

    for intent in load_all():
        name = c.scope(f"intent-{intent.id}", intent.schemas)
        names = property_names(intent.schemas)
        for language in ("cel", "jsonata", "jmespath"):
            entry = intent.entries[language]
            if not intent.expressible(language):
                continue
            if "template" in entry:
                texts = [("manifest", str(entry["template"]))]
            else:
                texts = [("expression", str(entry["expression"]))]
            naive = entry.get("naive")
            if isinstance(naive, dict):
                texts.append(("expression", str(naive["expression"])))
            for kind, text in texts:
                c.add(f"intent {intent.id}", language, kind, name, text)
                for wrong in misspelt_variants(text, names):
                    c.add(f"intent {intent.id}, misspelt", language, kind, name, wrong)

    listed: Any = yaml.safe_load(
        (TESTS.parents[1] / "regex-subset-cases.yaml").read_text(encoding="utf-8")
    )
    patterns: list[Json] = [
        {"pattern": pattern, "problem": regex_subset.check(pattern)}
        for pattern in [*listed["accepted"], *listed["rejected"]]
    ]

    document = {
        "description": (
            "What the Python prototype of the expression spike reports on the static cases "
            "of its tables and intents; generated by scripts/export-parity.py."
        ),
        "schemas": c.schemas,
        "cases": c.cases,
        "patterns": patterns,
    }
    target.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(c.cases)} cases written to {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
