"""Reading and writing JSON in the canonical form the repository enforces.

Numbers are read exactly: an integer becomes an `int` and a number with a fraction or an
exponent a `Decimal` with the digits as written, never a binary float. The writers accept
`Decimal` and write its digits unchanged.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import cast

import yaml


def _reject_constant(name: str) -> None:
    msg = f"{name} is not a JSON number"
    raise ValueError(msg)


def loads(text: str) -> object:
    """Parse JSON text, keeping every number exactly as written."""
    return json.loads(text, parse_float=Decimal, parse_int=int, parse_constant=_reject_constant)


def load_json(path: Path) -> object:
    """Load a JSON file, keeping every number exactly as written."""
    return loads(path.read_text(encoding="utf-8"))


class _ExactLoader(yaml.SafeLoader):
    """The safe YAML loader, with numbers written with a fraction read as `Decimal`."""


def _construct_decimal(loader: yaml.SafeLoader, node: yaml.Node) -> Decimal:
    text = str(loader.construct_scalar(cast("yaml.ScalarNode", node))).replace("_", "")
    try:
        value = Decimal(text)
    except ArithmeticError:
        value = Decimal("NaN")
    if not value.is_finite():
        msg = f"{text!r} is not a finite JSON number"
        raise yaml.constructor.ConstructorError(None, None, msg, node.start_mark)
    return value


_ExactLoader.add_constructor("tag:yaml.org,2002:float", _construct_decimal)


def load_yaml_text(text: str) -> object:
    """Parse YAML text, keeping every number exactly as written."""
    return yaml.load(text, Loader=_ExactLoader)  # noqa: S506 - a subclass of SafeLoader


def _number(value: Decimal) -> str:
    if not value.is_finite():
        msg = f"{value} is not a JSON number"
        raise ValueError(msg)
    return str(value)


def _render(value: object, indent: int | None, depth: int, *, ensure_ascii: bool) -> str:
    if isinstance(value, Decimal):
        return _number(value)
    if not isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=ensure_ascii)
    if indent is None:
        if isinstance(value, dict):
            members = cast("dict[str, object]", value).items()
            return (
                "{"
                + ", ".join(
                    f"{json.dumps(k, ensure_ascii=ensure_ascii)}: "
                    f"{_render(v, None, 0, ensure_ascii=ensure_ascii)}"
                    for k, v in members
                )
                + "}"
            )
        items = cast("list[object]", value)
        return "[" + ", ".join(_render(v, None, 0, ensure_ascii=ensure_ascii) for v in items) + "]"
    pad = " " * (indent * (depth + 1))
    end = "\n" + " " * (indent * depth)
    if isinstance(value, dict):
        mapping = cast("dict[str, object]", value)
        if not mapping:
            return "{}"
        parts = [
            f"{pad}{json.dumps(k, ensure_ascii=ensure_ascii)}: "
            f"{_render(v, indent, depth + 1, ensure_ascii=ensure_ascii)}"
            for k, v in mapping.items()
        ]
        return "{\n" + ",\n".join(parts) + end + "}"
    items = cast("list[object]", value)
    if not items:
        return "[]"
    parts = [pad + _render(v, indent, depth + 1, ensure_ascii=ensure_ascii) for v in items]
    return "[\n" + ",\n".join(parts) + end + "]"


def compact(value: object, *, ensure_ascii: bool = True) -> str:
    """JSON text on one line, as `json.dumps` writes it by default, with exact decimals."""
    return _render(value, None, 0, ensure_ascii=ensure_ascii)


def dumps(value: object) -> str:
    """Serialise to canonical JSON: two-space indent, literal non-ASCII, final newline."""
    return _render(value, 2, 0, ensure_ascii=False) + "\n"


def write_json(path: Path, value: object) -> None:
    """Write a value as a canonical JSON file."""
    path.write_text(dumps(value), encoding="utf-8")
