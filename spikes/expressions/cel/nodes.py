"""The syntax tree of the restricted CEL profile.

Every node records its span, a pair of zero-based code-point offsets into the expression text.
Macros are kept as calls; the checker and the evaluator give them their meaning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal as Kind

type Scalar = bool | int | float | str | None


@dataclass(frozen=True)
class Literal:
    """A literal: null, a boolean, an integer, a double or a string."""

    value: Scalar
    start: int
    end: int


@dataclass(frozen=True)
class Ident:
    """An identifier: a scope or an iteration variable."""

    name: str
    start: int
    end: int


@dataclass(frozen=True)
class Select:
    """A field selection `operand.field`."""

    operand: Node
    field: str
    field_start: int
    start: int
    end: int


@dataclass(frozen=True)
class Index:
    """An index `operand[index]`."""

    operand: Node
    index: Node
    start: int
    end: int


@dataclass(frozen=True)
class Call:
    """A function call `name(args)` or a method call `target.name(args)`."""

    target: Node | None
    name: str
    args: tuple[Node, ...]
    name_start: int
    start: int
    end: int


@dataclass(frozen=True)
class ListLit:
    """A list literal."""

    items: tuple[Node, ...]
    start: int
    end: int


@dataclass(frozen=True)
class MapLit:
    """A map literal."""

    entries: tuple[tuple[Node, Node], ...]
    start: int
    end: int


@dataclass(frozen=True)
class Unary:
    """A unary operator, `!` or `-`."""

    op: str
    operand: Node
    start: int
    end: int


@dataclass(frozen=True)
class Binary:
    """A binary operator, including `&&`, `||` and `in`."""

    op: str
    left: Node
    right: Node
    op_start: int
    start: int
    end: int


@dataclass(frozen=True)
class Cond:
    """The conditional `cond ? then : otherwise`."""

    cond: Node
    then: Node
    otherwise: Node
    start: int
    end: int


@dataclass(frozen=True)
class Coalesce:
    """The JavaScript operator `??`, kept so that the checker can name the right fix."""

    left: Node
    right: Node
    op_start: int
    start: int
    end: int


type Node = (
    Literal | Ident | Select | Index | Call | ListLit | MapLit | Unary | Binary | Cond | Coalesce
)


# A path is the name of a variable followed by segments: a field, selected by name with `.f` or
# `['f']`, or a list element, selected by position with `[0]`. Keeping the segments apart, rather
# than joining them into one string, keeps `a.b` (two fields) apart from `['a.b']` (one field).
type Segment = tuple[Kind["field"], str] | tuple[Kind["index"], int]
type Path = tuple[str, tuple[Segment, ...]]

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def path_of(node: Node) -> Path | None:
    """Return the path a node reads, such as `input.order.items[0]`, or None if it is not one."""
    if isinstance(node, Ident):
        return (node.name, ())
    if isinstance(node, Select):
        base = path_of(node.operand)
        return None if base is None else (base[0], (*base[1], ("field", node.field)))
    if isinstance(node, Index) and isinstance(node.index, Literal):
        base = path_of(node.operand)
        key = node.index.value
        if base is None or isinstance(key, bool) or not isinstance(key, int | str):
            return None
        segment: Segment = ("field", key) if isinstance(key, str) else ("index", key)
        return (base[0], (*base[1], segment))
    return None


def path_text(path: Path) -> str:
    """The path as an expression would read it: `input.items[0]`, `input['a.b']`."""
    out = [path[0]]
    for kind, key in path[1]:
        if kind == "index":
            out.append(f"[{key}]")
        elif isinstance(key, str) and _IDENTIFIER.fullmatch(key):
            out.append(f".{key}")
        else:
            escaped = str(key).replace("\\", "\\\\").replace("'", "\\'")
            out.append(f"['{escaped}']")
    return "".join(out)


def is_plain_path(node: Node) -> bool:
    """Whether a node is a plain path: a name followed by selections and literal indexes."""
    if isinstance(node, Ident):
        return True
    if isinstance(node, Select):
        return is_plain_path(node.operand)
    if isinstance(node, Index) and isinstance(node.index, Literal):
        key = node.index.value
        return (
            not isinstance(key, bool) and isinstance(key, int | str) and is_plain_path(node.operand)
        )
    return False
