"""JSON data: reading YAML by the core schema of YAML 1.2, JSON pointers and equality."""

from __future__ import annotations

import re
from typing import Any, cast

import yaml

from authoring_checker.expressions.common.diagnostics import Json
from authoring_checker.expressions.common.jsonequal import json_equal

__all__ = ["Json", "child", "escape", "json_equal", "load_yaml", "resolve", "unescape"]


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


def load_yaml(text: str) -> Json:
    """Read one YAML document as JSON data.

    The text is expected to have been accepted by the specification's reader already; this
    function only turns it into data.
    """
    loaded: Any = yaml.load(text, Loader=_CoreLoader)  # noqa: S506 - a safe loader
    return cast("Json", loaded)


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
