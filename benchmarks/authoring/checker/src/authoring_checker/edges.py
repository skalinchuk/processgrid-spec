"""The edge rule, PGV021: the type of a value written at a position, and the target it meets.

`docs/validation.md` (The type of a value) defines the type of a value from the value itself,
without evaluating it: a closed record for an object, a tuple for an array, `{"const": v}` for a
literal, `{"type": "string"}` for a template, the schema of the location a plain path reads, and
the type of any other expression. An expression whose type is not known — one that failed its
check, or, in JSONata and JMESPath, one whose type cannot be inferred — takes no part: in its
place the source has the schema the target has at the same place, so that the rest of the value
is still compared. Where the target has no single schema at that place (a union or a reference),
the edge is not checked.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from authoring_checker.expressions.cel.nodes import path_of
from authoring_checker.inference import schema_of
from authoring_checker.jsondata import Json, child
from authoring_checker.languages import plain_path_node


class UncheckedError(Exception):
    """The edge cannot be compared: the target has no single schema where a type is unknown."""


@dataclass(frozen=True)
class Written:
    """What the type of a value needs to know of an expression string at a pointer."""

    ok: bool
    whole: bool
    plain_path: bool
    schema: Json
    text: str
    scope: Mapping[str, Json] | None


def value_type(
    value: Json,
    pointer: str,
    target: Json,
    sites: Mapping[str, Written],
    language: str,
) -> Json:
    """The type of the value at `pointer`; raise UncheckedError when it cannot be compared."""
    if isinstance(value, dict):
        properties: dict[str, Json] = {}
        required: list[Json] = []
        for key, item in value.items():
            where = child(pointer, key)
            properties[key] = value_type(item, where, _member(target, key), sites, language)
            site = sites.get(where)
            if not (isinstance(item, str) and site is not None and _may_be_absent(site)):
                required.append(key)
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
    if isinstance(value, list):
        if not value:
            return {"type": "array", "maxItems": 0}
        items = [
            value_type(item, child(pointer, index), _item(target, index), sites, language)
            for index, item in enumerate(value)
        ]
        return {"type": "array", "prefixItems": items, "items": False, "minItems": len(items)}
    if isinstance(value, str):
        site = sites.get(pointer)
        if site is None:
            return {"const": value}
        found = _expression_type(site, language)
        if found is not None:
            return found
        if target is None:
            raise UncheckedError
        return {} if target is True else target
    return {"const": value}


def _expression_type(site: Written, language: str) -> Json | None:
    if not site.ok:
        return None
    if not site.whole:
        return {"type": "string"}
    if site.plain_path or language == "cel":
        return site.schema
    return schema_of(language, _inner(site.text))


def _inner(text: str) -> str:
    stripped = text.strip()
    return stripped[2:-1] if stripped.startswith("${") and stripped.endswith("}") else stripped


def _plain(target: Json) -> dict[str, Json] | None:
    if target is True or target == {}:
        return {}
    if not isinstance(target, dict) or "anyOf" in target or "$ref" in target:
        return None
    return target


def _member(target: Json, key: str) -> Json:
    """The schema a target gives a member, `{}` where it accepts any, None where it is not one."""
    found = _plain(target)
    if found is None:
        return None
    if not found:
        return {}
    properties = found.get("properties")
    if isinstance(properties, dict) and key in properties:
        return properties[key]
    extra = found.get("additionalProperties", True)
    if extra is False:
        # Not declared: whatever the source has here, the edge fails on it.
        return {}
    return {} if extra is True else extra


def _item(target: Json, index: int) -> Json:
    found = _plain(target)
    if found is None:
        return None
    if not found:
        return {}
    prefix = found.get("prefixItems")
    if isinstance(prefix, list) and index < len(prefix):
        return prefix[index]
    items = found.get("items", True)
    if items is False:
        return {}
    return {} if items is True else items


def _may_be_absent(site: Written) -> bool:
    """A whole-value plain path that reads a field that is not required on its way."""
    if not (site.whole and site.plain_path and site.scope is not None):
        return False
    node = plain_path_node(_inner(site.text))
    path = path_of(node) if node is not None else None
    if path is None:
        return False
    schema = site.scope.get(path[0])
    for kind, key in path[1]:
        if not isinstance(schema, dict):
            return False
        if kind == "index":
            schema = schema.get("items")
            continue
        properties = schema.get("properties")
        required = schema.get("required")
        if not isinstance(properties, dict) or key not in properties:
            return False
        if not isinstance(required, list) or key not in required:
            return True
        schema = properties[key]
    return False
