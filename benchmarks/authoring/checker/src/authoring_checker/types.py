"""Types of manifests as self-contained schemas: every `$ref` followed and put in its place.

The value of a type position may refer to a definition of its own root (`#/$defs/<name>`) or to
a schema file of the package (`<relative path>.schema.json#/$defs/<name>`), resolved against
the directory of the manifest. The scope of an expression is built from many such types, so each
is made self-contained first. A reference that leads back into itself is left as the
unconstrained type `{}`.
"""

from __future__ import annotations

import json
import posixpath
from collections.abc import Iterator, Mapping
from pathlib import Path

from authoring_checker.jsondata import Json, load_json, resolve

_ROOT_ONLY = ("$schema", "$id", "$defs")


class UnresolvedTypeError(Exception):
    """A reference of a type that does not resolve inside the package."""


def inline(
    schema: Json, source: str, files: Mapping[str, str], *, exact: bool = False
) -> Json | None:
    """The type at a type position of the manifest `source`, or None when a reference fails.

    `exact` reads the schema files of the package with their fractional numbers as decimals.
    """
    try:
        return _Inliner(files, exact).walk(schema, schema, posixpath.dirname(source), ())
    except UnresolvedTypeError:
        return None


def inline_document(root: Path, path: str, fragment: str) -> Json | None:
    """A definition of a schema file of the specification, made self-contained."""
    files = _SpecFiles(root)
    try:
        return _Inliner(files).reference(f"{path}#{fragment}", None, "", ())
    except UnresolvedTypeError:
        return None


class _SpecFiles(Mapping[str, str]):
    """The schema files of the specification, read when they are asked for."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def __getitem__(self, key: str) -> str:
        path = self.root / key
        if not path.is_file():
            raise KeyError(key)
        return path.read_text(encoding="utf-8")

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 0


class _Inliner:
    def __init__(self, files: Mapping[str, str], exact: bool = False) -> None:
        self.files = files
        self.exact = exact

    def walk(self, node: Json, root: Json, directory: str, stack: tuple[str, ...]) -> Json:
        if isinstance(node, list):
            return [self.walk(item, root, directory, stack) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str):
            return self.reference(ref, root, directory, stack)
        return {
            key: self.walk(value, root, directory, stack)
            for key, value in node.items()
            if key not in _ROOT_ONLY
        }

    def reference(self, ref: str, root: Json, directory: str, stack: tuple[str, ...]) -> Json:
        path, _, fragment = ref.partition("#")
        if path:
            name = posixpath.normpath(posixpath.join(directory, path))
            text = self.files.get(name)
            if text is None:
                raise UnresolvedTypeError(f"no schema file '{name}'")
            try:
                root = load_json(text, exact=self.exact)
            except json.JSONDecodeError as error:
                raise UnresolvedTypeError(f"'{name}' is not JSON: {error}") from error
            directory = posixpath.dirname(name)
            key = f"{name}#{fragment}"
        else:
            key = f"{id(root)}#{fragment}"
        if key in stack:
            return {}
        found, target = resolve(root, fragment)
        if not found:
            raise UnresolvedTypeError(f"'{ref}' names nothing")
        return self.walk(target, root, directory, (*stack, key))
