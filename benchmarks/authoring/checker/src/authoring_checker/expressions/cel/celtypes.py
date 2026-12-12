"""The types of the restricted CEL profile, and their mapping from and to JSON Schema."""

from __future__ import annotations

from dataclasses import dataclass

from authoring_checker.expressions.common.diagnostics import Json, js

type Schema = dict[str, Json]


@dataclass(frozen=True)
class Prim:
    """A primitive type: bool, int, double, string, null, timestamp or duration."""

    name: str


@dataclass(frozen=True)
class EnumT:
    """A string enumeration, a subtype of string."""

    values: frozenset[str]


@dataclass(frozen=True)
class ListT:
    """A list of values of one type."""

    elem: Type


@dataclass(frozen=True)
class MapT:
    """A map from string keys to values of one type."""

    value: Type


@dataclass(frozen=True)
class Field:
    """A field of an object type."""

    type: Type
    required: bool


@dataclass(frozen=True)
class ObjectT:
    """An object with a fixed set of fields.

    An open object may have further members that its schema does not declare. They are kept in
    its value, but cannot be read: their types are not known.
    """

    fields: tuple[tuple[str, Field], ...]
    open: bool = False

    def get(self, name: str) -> Field | None:
        """Return the field called `name`, if there is one."""
        for key, field in self.fields:
            if key == name:
                return field
        return None

    @property
    def names(self) -> list[str]:
        """The names of the fields."""
        return [key for key, _ in self.fields]


@dataclass(frozen=True)
class UnionT:
    """Objects told apart by the string value of the tag field."""

    tag: str
    variants: tuple[tuple[str, ObjectT], ...]

    def narrowed(self, tags: frozenset[str] | None) -> list[tuple[str, ObjectT]]:
        """Return the variants that remain when only `tags` are possible."""
        return [(k, v) for k, v in self.variants if tags is None or k in tags]


@dataclass(frozen=True)
class NullableT:
    """The values of a type and null."""

    inner: Type


@dataclass(frozen=True)
class Untyped:
    """A value whose schema has no type in the profile. Reading it is an error."""

    pointer: str


@dataclass(frozen=True)
class ErrorT:
    """The type of a subexpression that already has an error; it absorbs further errors."""


type Type = Prim | EnumT | ListT | MapT | ObjectT | UnionT | NullableT | Untyped | ErrorT

BOOL = Prim("bool")
INT = Prim("int")
DOUBLE = Prim("double")
STRING = Prim("string")
NULL = Prim("null")
TIMESTAMP = Prim("timestamp")
DURATION = Prim("duration")
NEVER = Prim("never")  # the element type of an empty list literal
ERROR = ErrorT()


def is_string(t: Type) -> bool:
    """Whether a value of `t` is a string."""
    return t == STRING or isinstance(t, EnumT)


def is_number(t: Type) -> bool:
    """Whether a value of `t` is an int or a double."""
    return t in (INT, DOUBLE)


def name(t: Type) -> str:
    """The name of a type, as written in diagnostics."""
    if isinstance(t, Prim):
        return t.name
    if isinstance(t, EnumT):
        return "string"
    if isinstance(t, ListT):
        return f"list({name(t.elem)})"
    if isinstance(t, MapT):
        return f"map(string, {name(t.value)})"
    if isinstance(t, ObjectT):
        inner = ", ".join(
            f"{key}{'' if field.required else '?'}: {name(field.type)}" for key, field in t.fields
        )
        if t.open:
            inner = f"{inner}, ..." if inner else "..."
        return f"object({inner})"
    if isinstance(t, UnionT):
        return f"union({t.tag}: {'|'.join(key for key, _ in t.variants)})"
    if isinstance(t, NullableT):
        return f"{name(t.inner)}?"
    if isinstance(t, Untyped):
        return "untyped"
    return "error"


def detailed_name(t: Type) -> str:
    """Like `name`, but an enumeration lists its strings."""
    if isinstance(t, EnumT):
        return "enum(" + ", ".join(repr(v) for v in sorted(t.values)) + ")"
    if isinstance(t, ListT):
        return f"list({detailed_name(t.elem)})"
    if isinstance(t, NullableT):
        return f"{detailed_name(t.inner)}?"
    return name(t)


def join(a: Type, b: Type) -> Type | None:
    """The common type of two types, or None when they have none."""
    if isinstance(a, ErrorT) or isinstance(b, ErrorT):
        return ERROR
    if a == b:
        return a
    if a == NEVER:
        return b
    if b == NEVER:
        return a
    if a == NULL:
        return b if isinstance(b, NullableT) else NullableT(b)
    if b == NULL:
        return a if isinstance(a, NullableT) else NullableT(a)
    if isinstance(a, NullableT) or isinstance(b, NullableT):
        inner = join(_strip(a), _strip(b))
        return None if inner is None else NullableT(inner)
    if isinstance(a, EnumT) and isinstance(b, EnumT):
        return EnumT(a.values | b.values)
    if is_string(a) and is_string(b):
        return STRING
    if isinstance(a, ListT) and isinstance(b, ListT):
        elem = join(a.elem, b.elem)
        return None if elem is None else ListT(elem)
    if isinstance(a, MapT) and isinstance(b, MapT):
        value = join(a.value, b.value)
        return None if value is None else MapT(value)
    return None


def _strip(t: Type) -> Type:
    return t.inner if isinstance(t, NullableT) else t


class SchemaConverter:
    """Maps the JSON Schemas of a document to profile types."""

    def __init__(self, root: Schema) -> None:
        self.root = root
        self._resolving: set[str] = set()

    def convert(self, schema: Json, pointer: str = "") -> Type:
        """Return the profile type of `schema`, found at `pointer` in the root document."""
        if not isinstance(schema, dict):
            return Untyped(pointer)
        ref = schema.get("$ref")
        if isinstance(ref, str):
            return self._ref(ref, pointer)
        type_ = schema.get("type")
        if isinstance(type_, list):
            others = [t for t in type_ if t != "null"]
            if len(type_) == 2 and len(others) == 1:
                inner = self.convert({**schema, "type": others[0]}, pointer)
                return inner if isinstance(inner, Untyped) else NullableT(inner)
            return Untyped(pointer)
        if "oneOf" in schema or "anyOf" in schema:
            return self._union(schema, pointer)
        if type_ == "string":
            values = schema.get("enum")
            if "const" in schema:
                values = [schema["const"]]
            if isinstance(values, list) and all(isinstance(v, str) for v in values):
                return EnumT(frozenset(str(v) for v in values))
            return STRING
        simple = {"integer": INT, "number": DOUBLE, "boolean": BOOL, "null": NULL}
        if isinstance(type_, str) and type_ in simple:
            return simple[type_]
        if type_ == "array":
            return ListT(self.convert(schema.get("items"), f"{pointer}/items"))
        if type_ == "object":
            return self._object(schema, pointer)
        return Untyped(pointer)

    def _ref(self, ref: str, pointer: str) -> Type:
        if not ref.startswith("#/") or ref in self._resolving:
            return Untyped(pointer)
        target: Json = self.root
        for raw in ref[2:].split("/"):
            part = raw.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return Untyped(pointer)
            target = target[part]
        self._resolving.add(ref)
        try:
            return self.convert(target, ref[1:])
        finally:
            self._resolving.discard(ref)

    def _object(self, schema: Schema, pointer: str) -> Type:
        properties = schema.get("properties")
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict):
            if properties:
                return Untyped(pointer)
            return MapT(self.convert(additional, f"{pointer}/additionalProperties"))
        if properties is None:
            properties = {}
        if not isinstance(properties, dict):
            return Untyped(pointer)
        # A missing additionalProperties means true in JSON Schema; only false closes an object.
        if additional is not None and not isinstance(additional, bool):
            return Untyped(pointer)
        open_ = additional is not False
        required = schema.get("required", [])
        required_names = (
            {r for r in required if isinstance(r, str)}
            if isinstance(required, list)
            else set[str]()
        )
        fields = tuple(
            (
                key,
                Field(
                    self.convert(value, f"{pointer}/properties/{_escape(key)}"),
                    key in required_names,
                ),
            )
            for key, value in properties.items()
        )
        return ObjectT(fields, open_)

    def _union(self, schema: Schema, pointer: str) -> Type:
        """A tagged union, written with `anyOf` or `oneOf`; the type profile allows either."""
        if "oneOf" in schema and "anyOf" in schema:
            return Untyped(pointer)
        keyword = "oneOf" if "oneOf" in schema else "anyOf"
        branches = schema.get(keyword)
        if not isinstance(branches, list) or not branches:
            return Untyped(pointer)
        objects: list[ObjectT] = []
        for i, branch in enumerate(branches):
            converted = self.convert(branch, f"{pointer}/{keyword}/{i}")
            if not isinstance(converted, ObjectT):
                return Untyped(pointer)
            objects.append(converted)
        for key, field in objects[0].fields:
            if not (field.required and isinstance(field.type, EnumT)):
                continue
            tags: list[str] = []
            for obj in objects:
                candidate = obj.get(key)
                if (
                    candidate is None
                    or not candidate.required
                    or not isinstance(candidate.type, EnumT)
                    or len(candidate.type.values) != 1
                ):
                    break
                tags.append(next(iter(candidate.type.values)))
            else:
                if len(set(tags)) == len(tags):
                    return UnionT(key, tuple(zip(tags, objects, strict=True)))
        return Untyped(pointer)


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def from_schema(schema: Json) -> Type:
    """Return the profile type of a schema document."""
    root: Schema = schema if isinstance(schema, dict) else {}
    return SchemaConverter(root).convert(schema)


def to_schema(t: Type) -> Json:
    """Return the JSON Schema that corresponds to a profile type."""
    if isinstance(t, Prim):
        simple: dict[str, Json] = {
            "bool": {"type": "boolean"},
            "int": {"type": "integer"},
            "double": {"type": "number"},
            "string": {"type": "string"},
            "null": {"type": "null"},
            "timestamp": {"type": "string", "format": "date-time"},
            "duration": {"type": "string"},
        }
        return simple.get(t.name, {})
    if isinstance(t, EnumT):
        return {"type": "string", "enum": js(sorted(t.values))}
    if isinstance(t, ListT):
        if t.elem == NEVER:
            # The empty list has no element type; its schema admits exactly the empty list
            # (profiles/expression-cel.md, From CEL values and types back to JSON).
            return {"type": "array", "maxItems": 0}
        return {"type": "array", "items": to_schema(t.elem)}
    if isinstance(t, MapT):
        return {"type": "object", "additionalProperties": to_schema(t.value)}
    if isinstance(t, ObjectT):
        required: list[Json] = [key for key, field in t.fields if field.required]
        return {
            "type": "object",
            "properties": {key: to_schema(field.type) for key, field in t.fields},
            "required": required,
            "additionalProperties": t.open,
        }
    if isinstance(t, UnionT):
        return {"oneOf": [to_schema(variant) for _, variant in t.variants]}
    if isinstance(t, NullableT):
        inner = to_schema(t.inner)
        if isinstance(inner, dict) and isinstance(inner.get("type"), str):
            return {**inner, "type": [inner["type"], "null"]}
        return {"oneOf": [inner, {"type": "null"}]}
    return {}
