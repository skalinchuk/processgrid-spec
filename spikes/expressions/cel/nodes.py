"""The syntax tree of the restricted CEL profile.

Every node records its span, a pair of zero-based code-point offsets into the expression text.
Macros are kept as calls; the checker and the evaluator give them their meaning.
"""

from __future__ import annotations

from dataclasses import dataclass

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


def path_of(node: Node) -> str | None:
    """Return the path a node reads, `input.order.items[0]`, or None if it is not a path."""
    if isinstance(node, Ident):
        return node.name
    if isinstance(node, Select):
        base = path_of(node.operand)
        return None if base is None else f"{base}.{node.field}"
    if isinstance(node, Index) and isinstance(node.index, Literal):
        base = path_of(node.operand)
        key = node.index.value
        if base is None or isinstance(key, bool) or not isinstance(key, int | str):
            return None
        return f"{base}.{key}" if isinstance(key, str) else f"{base}[{key}]"
    return None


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
