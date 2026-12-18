"""The schema of a CEL expression that keeps the bounds its scopes declare.

`profiles/expression-cel.md` (The schema of an expression) gives a value read by a path the
schema of the field it reads, a list produced by `filter` the schema of the items of its
receiver, a list produced by `map` the `minItems` and `maxItems` of its receiver, and a count
`{"type": "integer", "minimum": 0}`; every other expression, arithmetic
included, has the schema of its CEL type, without bounds. The prototype's checker gives the
schema of the CEL type only, and the promoted copy stays the spike's code, so the refinement
lives here.
"""

from __future__ import annotations

from collections.abc import Mapping

from authoring_checker.celext import check
from authoring_checker.expressions.cel import api as cel
from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.cel.nodes import Call, Ident, Index, Node, Select, is_plain_path
from authoring_checker.jsondata import Json


def count() -> dict[str, Json]:
    """The schema of a count: a non-negative integer."""
    return {"type": "integer", "minimum": 0}


def bounded_schema(node: Node, schemas: Mapping[str, Json]) -> Json | None:
    """The schema of a well-typed expression where it is more precise than its CEL type.

    None means that the schema of the CEL type applies.
    """
    if isinstance(node, Call) and node.name == "size":
        if (node.target is None and len(node.args) == 1) or (
            node.target is not None and not node.args
        ):
            return count()
        return None
    if isinstance(node, Call) and node.name == "filter" and node.target is not None:
        receiver = _schema(node.target, schemas)
        if receiver is None or not _is_list(receiver):
            return None
        items = receiver.get("items")
        if not isinstance(items, dict):
            return None
        return {"type": "array", "items": _resolve(items, schemas, node.target)}
    if isinstance(node, Call) and node.name == "map" and node.target is not None:
        receiver = _schema(node.target, schemas) or _converted(node.target, schemas)
        result = _converted(node, schemas)
        if not _is_list(receiver) or not _is_list(result):
            return None
        kept: dict[str, Json] = {
            key: receiver[key] for key in ("minItems", "maxItems") if key in receiver
        }
        return {**result, **kept}
    return None


def _converted(node: Node, schemas: Mapping[str, Json]) -> dict[str, Json]:
    """The schema of the CEL type of an expression; `{}` when it has none."""
    found = check("", node, cel.scope_types(schemas))
    if found.diagnostics:
        return {}
    schema = t.to_schema(found.type)
    return schema if isinstance(schema, dict) else {}


def _schema(node: Node, schemas: Mapping[str, Json]) -> dict[str, Json] | None:
    if is_plain_path(node):
        found = cel.plain_path_schema(node, schemas)
        return found if isinstance(found, dict) else None
    found = bounded_schema(node, schemas)
    return found if isinstance(found, dict) else None


def _is_list(schema: dict[str, Json]) -> bool:
    kind = schema.get("type")
    return kind == "array" or (isinstance(kind, list) and "array" in kind)


def _root(node: Node) -> str | None:
    current = node
    while not isinstance(current, Ident):
        if isinstance(current, Select | Index):
            current = current.operand
        elif isinstance(current, Call) and current.target is not None:
            current = current.target
        else:
            return None
    return current.name


def _resolve(schema: dict[str, Json], schemas: Mapping[str, Json], node: Node) -> dict[str, Json]:
    """Resolve a reference to a definition of the scope the receiver is read from."""
    ref = schema.get("$ref")
    name = _root(node)
    if not isinstance(ref, str) or not ref.startswith("#/") or name is None:
        return schema
    target: Json = schemas.get(name)
    for part in ref[2:].split("/"):
        if not isinstance(target, dict):
            return schema
        target = target.get(part)
    return target if isinstance(target, dict) else schema
