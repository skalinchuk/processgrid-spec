"""JSON data: reading YAML by the core schema of YAML 1.2, JSON pointers and equality.

Data is read with numbers as Python reads them by default, a number with a fraction or an
exponent as a binary float, or exactly (`exact`), such a number as a `decimal.Decimal`: the
`processgrid` backend reads its data exactly, as the engine does, so that no number is rounded
between the checker and the engine. `dumps` writes either.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any, cast

import yaml

from authoring_checker.expressions.common.diagnostics import Json
from authoring_checker.expressions.common.jsonequal import json_equal

__all__ = [
    "Json",
    "child",
    "dumps",
    "escape",
    "json_equal",
    "load_json",
    "load_yaml",
    "plain",
    "resolve",
    "unescape",
]


class _CoreLoader(yaml.SafeLoader):
    """A loader that resolves plain scalars by the core schema of YAML 1.2.

    Only `true` and `false` (in three spellings) are booleans, `yes`, `on` and dates are strings,
    and `010` is the integer ten, as the specification reads its files.
    """


_CoreLoader.yaml_implicit_resolvers = {}
_RESOLVERS: list[tuple[str, str, str]] = [
    ("tag:yaml.org,2002:null", r"^(?:~|null|Null|NULL|)$", "~nN"),
    ("tag:yaml.org,2002:bool", r"^(?:true|True|TRUE|false|False|FALSE)$", "tTfF"),
    ("tag:yaml.org,2002:int", r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$", "-+0123456789"),
    (
        "tag:yaml.org,2002:float",
        r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$",
        "-+.0123456789",
    ),
]
for _tag, _pattern, _first in _RESOLVERS:
    _CoreLoader.add_implicit_resolver(_tag, re.compile(_pattern), list(_first))  # pyright: ignore[reportUnknownMemberType]


def _construct_int(loader: yaml.SafeLoader, node: yaml.Node) -> int:
    text = str(loader.construct_scalar(cast("yaml.ScalarNode", node)))
    if text.startswith("0o"):
        return int(text[2:], 8)
    if text.startswith("0x"):
        return int(text[2:], 16)
    return int(text)


def _construct_bool(loader: yaml.SafeLoader, node: yaml.Node) -> bool:
    return str(loader.construct_scalar(cast("yaml.ScalarNode", node))).lower() == "true"


_CoreLoader.add_constructor("tag:yaml.org,2002:int", _construct_int)
_CoreLoader.add_constructor("tag:yaml.org,2002:bool", _construct_bool)


class _ExactLoader(_CoreLoader):
    """The core loader, with every number that is not an integer read as a decimal."""


def _construct_decimal(loader: yaml.SafeLoader, node: yaml.Node) -> Decimal | float:
    scalar = cast("yaml.ScalarNode", node)
    text = str(loader.construct_scalar(scalar))
    if text.lstrip("+-").lower() in (".inf", ".nan"):
        # Not JSON data: read as the core loader reads it, for its reader to refuse.
        return loader.construct_yaml_float(scalar)
    return Decimal(text)


_ExactLoader.add_constructor("tag:yaml.org,2002:float", _construct_decimal)


def load_yaml(text: str, *, exact: bool = False) -> Json:
    """Read one YAML document as JSON data; `exact`, its fractional numbers as decimals.

    The text is expected to have been accepted by the specification's reader already; this
    function only turns it into data.
    """
    loader = _ExactLoader if exact else _CoreLoader
    loaded: Any = yaml.load(text, Loader=loader)  # noqa: S506 - a safe loader
    return cast("Json", loaded)


def load_json(text: str, *, exact: bool = False) -> Json:
    """Read JSON text; `exact`, its numbers with a fraction or an exponent as decimals."""
    return cast("Json", json.loads(text, parse_float=Decimal if exact else float))


def _has_decimal(value: object) -> bool:
    if isinstance(value, Decimal):
        return True
    if isinstance(value, dict):
        return any(_has_decimal(v) for v in cast("dict[object, object]", value).values())
    if isinstance(value, list | tuple):
        return any(_has_decimal(v) for v in cast("list[object]", value))
    return False


def dumps(
    value: object, *, sort_keys: bool = False, ensure_ascii: bool = False, allow_nan: bool = True
) -> str:
    """JSON text of data, as `json.dumps` writes it, and a decimal exactly as it is written.

    Data without a decimal is written by `json.dumps` itself. A decimal that is not finite is not
    a JSON number: `ValueError`.
    """
    if not _has_decimal(value):
        return json.dumps(
            value, sort_keys=sort_keys, ensure_ascii=ensure_ascii, allow_nan=allow_nan
        )
    return _encode(value, sort_keys, ensure_ascii, allow_nan)


def _encode(value: object, sort_keys: bool, ensure_ascii: bool, allow_nan: bool) -> str:
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{value} is not a JSON number")
        return str(value)
    if isinstance(value, dict):
        members = cast("dict[object, object]", value)
        keys = [(_key(k), v) for k, v in members.items()]
        if sort_keys:
            keys.sort(key=lambda item: item[0])
        return (
            "{"
            + ", ".join(
                f"{json.dumps(k, ensure_ascii=ensure_ascii)}: "
                f"{_encode(v, sort_keys, ensure_ascii, allow_nan)}"
                for k, v in keys
            )
            + "}"
        )
    if isinstance(value, list | tuple):
        items = cast("list[object]", value)
        return "[" + ", ".join(_encode(v, sort_keys, ensure_ascii, allow_nan) for v in items) + "]"
    return json.dumps(value, ensure_ascii=ensure_ascii, allow_nan=allow_nan)


def _key(key: object) -> str:
    """The name of a member as `json.dumps` writes a key."""
    if isinstance(key, str):
        return key
    return json.dumps(key)


def plain(value: object) -> Any:  # noqa: ANN401 - JSON data of any shape
    """The data with every decimal as a binary float, as Python reads JSON by default."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in cast("dict[object, object]", value).items()}
    if isinstance(value, list):
        return [plain(v) for v in cast("list[object]", value)]
    if isinstance(value, tuple):
        return tuple(plain(v) for v in cast("tuple[object, ...]", value))
    return value


def escape(token: str) -> str:
    """Escape one reference token of a JSON pointer."""
    return token.replace("~", "~0").replace("/", "~1")


def unescape(token: str) -> str:
    """Unescape one reference token of a JSON pointer."""
    return token.replace("~1", "/").replace("~0", "~")


def child(pointer: str, token: str | int) -> str:
    """The pointer of a member or an item of the value at `pointer`."""
    return f"{pointer}/{escape(str(token))}"


_MISSING = object()


def resolve(document: Json, pointer: str) -> tuple[bool, Json]:
    """Follow a JSON pointer; return whether it leads to a value, and the value."""
    if pointer == "":
        return True, document
    if not pointer.startswith("/"):
        return False, None
    current: Json = document
    for raw in pointer[1:].split("/"):
        token = unescape(raw)
        if isinstance(current, dict):
            found: object = current.get(token, _MISSING)
            if found is _MISSING:
                return False, None
            current = cast("Json", found)
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", token) or int(token) >= len(current):
                return False, None
            current = current[int(token)]
        else:
            return False, None
    return True, current
