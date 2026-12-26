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
from urllib.parse import quote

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
        file it leads to, must resolve among the files of the case.
        """
        problems = schema_problems(schema)
        if problems or not isinstance(schema, dict):
            return problems
        resolver: Resolver[Schema] = self._with(schema, manifest).resolver(_uri(manifest))
        pending: list[tuple[JsonValue, Resolver[Schema]]] = [(schema, resolver)]
        seen: set[int] = set()
        while pending:
            node, current = pending.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            for reference in _references(node):
                try:
                    resolved = current.lookup(reference)
                except Unresolvable:
                    return [f"the reference {reference!r} does not resolve among the files"]
                contents = resolved.contents
                if isinstance(contents, dict):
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
        except (Unresolvable, RecursionError) as error:
            return [f"the type cannot be applied: {error}"]
        if not found:
            return []
        worst = min(found, key=lambda error: (len(error.absolute_path), error.message))
        return [f"{worst.message} (at {pointer_of(list(worst.absolute_path))!r})"]
