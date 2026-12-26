"""The types that the manifests of a case declare, resolved among the files of the case.

A type of a manifest is a schema that may refer to a definition of its own root or to a
schema file of its package (docs/validation.md, `PGV006`): the reference is written relative
to the manifest, and the files of the packages of a case are its `given.files`, by name. A
type is therefore resolved here as the static gate resolves it — against the files of the
case, relative to the name the manifest has among the manifests of the case — and not on its
own, where every reference that leaves it would fail.

A file takes part when it is a text that is a JSON object; any other file is not a schema
file, and a reference to it does not resolve.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import cast
from urllib.parse import quote

from jsonschema.exceptions import SchemaError, UnknownType
from referencing import Registry, Resource

# The class of `Registry.resolver()`; the package exports it from no public module.
from referencing._core import Resolver
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema, SchemaRegistry

from pgspec.api import schema_problems
from pgspec.documents import DocumentError, JsonValue, load_json, pointer_of
from pgspec.schemas import ExactValidator, normalise_schema, validation_errors

# The base of the files of a case: a name that no real document has, so that nothing
# outside the case can be reached, under a scheme that relative references join with.
_BASE = "https://case.invalid/"


def _uri(name: str) -> str:
    """The URI of a file or a manifest of a case, by its name."""
    return _BASE + quote(name)


def _schema_problems(contents: object) -> list[str]:
    """Why a value a reference leads to is not a schema: a boolean is one, as is a schema
    object that is valid JSON Schema 2020-12."""
    if isinstance(contents, bool):
        return []
    return schema_problems(cast("JsonValue", contents))


def _references(node: JsonValue) -> Iterator[str]:
    """Every `$ref` of a schema, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield value
            else:
                yield from _references(value)
    elif isinstance(node, list):
        for item in node:
            yield from _references(item)


@dataclass
class CaseTypes:
    """The schema files of a case, from which the types of its manifests are resolved."""

    files: Mapping[str, JsonValue]
    _registry: SchemaRegistry | None = field(default=None, init=False, repr=False)

    def _files(self) -> SchemaRegistry:
        """The registry of the files of the case that are JSON objects."""
        if self._registry is None:
            registry = Registry[Schema]()
            for name, content in self.files.items():
                if not isinstance(content, str):
                    continue
                try:
                    document = load_json(content)
                except DocumentError:
                    continue
                if isinstance(document, dict):
                    resource: Resource[Schema] = Resource.from_contents(
                        normalise_schema(document), default_specification=DRAFT202012
                    )
                    registry = registry.with_resource(_uri(name), resource)
            self._registry = registry
        return self._registry

    def _with(self, schema: dict[str, JsonValue], manifest: str) -> SchemaRegistry:
        resource: Resource[Schema] = Resource.from_contents(
            normalise_schema(schema), default_specification=DRAFT202012
        )
        registry: SchemaRegistry = self._files().with_resource(_uri(manifest), resource)
        return registry

    def problems(self, schema: JsonValue, manifest: str) -> list[str]:
        """Why a type that the manifest named ``manifest`` declares cannot be used.

        It must be a JSON Schema 2020-12 object, and every reference in it, and in every
        file it leads to, must resolve among the files of the case; every file a reference
        leads to must be a JSON Schema 2020-12 as a whole, and the place inside it that the
        reference names a schema, though the instance never reaches the part that is not.
        References are followed once each, so that a cycle of them ends.
        """
        problems = schema_problems(schema)
        if problems or not isinstance(schema, dict):
            return problems
        resolver: Resolver[Schema] = self._with(schema, manifest).resolver(_uri(manifest))
        pending: list[tuple[JsonValue, Resolver[Schema]]] = [(schema, resolver)]
        seen: set[int] = {id(schema)}
        checked: set[int] = {id(schema)}
        while pending:
            node, current = pending.pop()
            for reference in _references(node):
                try:
                    resolved = current.lookup(reference)
                    whole = resolved.resolver.lookup("")
                except Unresolvable:
                    return [f"the reference {reference!r} does not resolve among the files"]
                for what, contents in (("file", whole.contents), ("place", resolved.contents)):
                    if id(contents) in checked:
                        continue
                    checked.add(id(contents))
                    found = _schema_problems(contents)
                    if found:
                        return [
                            f"the {what} the reference {reference!r} leads to is not a usable "
                            f"schema: {found[0]}"
                        ]
                contents = resolved.contents
                if isinstance(contents, dict) and id(contents) not in seen:
                    seen.add(id(contents))
                    pending.append((contents, resolved.resolver))
        return []

    def errors(self, schema: JsonValue, manifest: str, instance: JsonValue) -> list[str]:
        """Validate ``instance`` against a type that the manifest named ``manifest`` declares.

        A type that cannot be used is reported as `problems` reports it.
        """
        problems = self.problems(schema, manifest)
        if problems or not isinstance(schema, dict):
            return problems
        validator = ExactValidator(
            {"$ref": _uri(manifest)},
            registry=self._with(schema, manifest),
            format_checker=ExactValidator.FORMAT_CHECKER,
        )
        try:
            found = validation_errors(validator, instance)
        except (Unresolvable, RecursionError, SchemaError, UnknownType) as error:
            # `problems` rules each of these out; should one remain, it is a finding about
            # the type, not a failure of the checker.
            return [f"the type cannot be applied: {error}"]
        if not found:
            return []
        worst = min(found, key=lambda error: (len(error.absolute_path), error.message))
        return [f"{worst.message} (at {pointer_of(list(worst.absolute_path))!r})"]
