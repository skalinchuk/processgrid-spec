"""Loading JSON and YAML documents into the JSON data model.

Both loaders reject duplicate object keys. The YAML loader follows the YAML 1.2 core
schema (only ``true``/``false`` in their three spellings, such as ``True`` and ``FALSE``, are
booleans; ``null`` in its three spellings, ``~`` and empty are null) and rejects
anything the JSON data model cannot hold: non-string keys, non-finite numbers, custom
tags and multi-document streams.

Numbers keep the exact value they are written with: an integer is an ``int``, a number
written with a fraction or an exponent is a ``JsonDecimal``. Nothing passes through a
binary float, so both loaders agree on every number and none changes its value.
"""

import json
import re
from collections.abc import Iterable, Iterator
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from pgspec.config import YAML_SUFFIXES
from pgspec.findings import Code, Finding


class JsonDecimal(Decimal):
    """A number written with a fraction or an exponent, kept exactly as a decimal."""

    __slots__ = ()

    def __repr__(self) -> str:
        """Show the number the way a document writes it, as messages quote values."""
        return str(self)


type JsonValue = bool | int | Decimal | str | list[JsonValue] | dict[str, JsonValue] | None

_INTEGER_LEXEME = re.compile(r"[-+]?[0-9]+")


def exact_number(lexeme: str) -> int | JsonDecimal:
    """Return the exact value of a decimal number lexeme; raise ``ValueError`` if it has none.

    The only numbers without one are those whose exponent is beyond what the decimal
    arithmetic of Python can hold (about eighteen digits of exponent).
    """
    if _INTEGER_LEXEME.fullmatch(lexeme):
        try:
            return int(lexeme)
        except ValueError:
            # Python refuses to convert very long digit strings to `int` by default;
            # the decimal holds the same integer exactly.
            pass
    try:
        number = JsonDecimal(lexeme)
    except InvalidOperation:
        raise ValueError(f"the exponent of {lexeme} is beyond the supported range") from None
    if not number.is_finite():
        raise ValueError(f"{lexeme} is not a finite number")
    return number


class DocumentError(Exception):
    """A document that cannot be read as JSON data."""

    def __init__(
        self,
        code: Code,
        message: str,
        *,
        line: int | None = None,
        pointer: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.line = line
        self.pointer = pointer

    def finding(self, path: str) -> Finding:
        """Return this error as a finding about ``path``."""
        return Finding(path, self.code, self.message, line=self.line, pointer=self.pointer)


def pointer_of(parts: Iterable[str | int]) -> str:
    """Return the JSON pointer (RFC 6901) addressing ``parts``; the root is ``""``."""
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def whole_number(value: JsonValue) -> int | None:
    """The value of a non-negative integer of the data, however it is written, or ``None``.

    A JSON number is an integer when its fractional part is zero, so `750` and `750.0` are
    the same count, and both are read as 750: a number is read as an ``int`` or a
    ``Decimal`` as it is written, and the two compare exactly.
    """
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        return None
    if value < 0 or value != int(value):
        return None
    return int(value)


def json_equal(one: JsonValue, two: JsonValue) -> bool:
    """Tell whether two values are equal as JSON data.

    Numbers are equal when they are mathematically equal (``1`` and ``1.0``); a boolean
    equals only the same boolean; the order of the members of an object has no meaning.
    """
    if isinstance(one, bool) or isinstance(two, bool):
        return one is two
    if isinstance(one, list) and isinstance(two, list):
        return len(one) == len(two) and all(map(json_equal, one, two))
    if isinstance(one, dict) and isinstance(two, dict):
        return one.keys() == two.keys() and all(json_equal(one[key], two[key]) for key in one)
    if isinstance(one, list | dict) or isinstance(two, list | dict):
        return False
    return one == two


def read_text(path: Path) -> str:
    """Read ``path`` as UTF-8 without newline translation."""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise DocumentError(Code.UNREADABLE, f"not valid UTF-8: {error.reason}") from error
    except OSError as error:
        raise DocumentError(Code.UNREADABLE, f"cannot be read: {error.strerror}") from error


def load_document(path: Path) -> JsonValue:
    """Load the JSON or YAML document at ``path``, chosen by its suffix."""
    text = read_text(path)
    return load_yaml(text) if path.suffix in YAML_SUFFIXES else load_json(text)


# --------------------------------------------------------------------------- JSON


class JsonNumber(str):
    """A JSON number kept as the characters it was written with."""

    __slots__ = ()


class JsonObject:
    """A JSON object kept as its members in source order, duplicates included."""

    __slots__ = ("members",)

    def __init__(self, members: list[tuple[str, "RawJson"]]) -> None:
        self.members = members


type RawJson = bool | str | JsonNumber | JsonObject | list[RawJson] | None


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not a JSON value")


def parse_json(text: str) -> RawJson:
    """Parse JSON text, keeping member order, duplicate keys and number spelling."""
    try:
        parsed: RawJson = json.loads(
            text,
            object_pairs_hook=JsonObject,
            parse_int=JsonNumber,
            parse_float=JsonNumber,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as error:
        raise DocumentError(
            Code.JSON_SYNTAX, f"invalid JSON: {error.msg}", line=error.lineno
        ) from error
    except (ValueError, RecursionError) as error:
        raise DocumentError(Code.JSON_SYNTAX, f"invalid JSON: {error}") from error
    return parsed


def _json_value(raw: RawJson, path: tuple[str | int, ...]) -> JsonValue:
    if isinstance(raw, JsonNumber):
        try:
            return exact_number(raw)
        except ValueError as error:
            raise DocumentError(
                Code.JSON_SYNTAX, f"invalid JSON: {error}", pointer=pointer_of(path)
            ) from error
    if isinstance(raw, JsonObject):
        result: dict[str, JsonValue] = {}
        for key, member in raw.members:
            if key in result:
                raise DocumentError(
                    Code.DUPLICATE_KEY, f"duplicate key {key!r}", pointer=pointer_of(path)
                )
            result[key] = _json_value(member, (*path, key))
        return result
    if isinstance(raw, list):
        return [_json_value(item, (*path, index)) for index, item in enumerate(raw)]
    return raw


def raw_to_value(raw: RawJson) -> JsonValue:
    """Convert parsed JSON to plain data, rejecting duplicate keys."""
    try:
        return _json_value(raw, ())
    except RecursionError as error:
        raise DocumentError(Code.JSON_SYNTAX, "invalid JSON: nested too deeply") from error


def load_json(text: str) -> JsonValue:
    """Load JSON text as plain data."""
    return raw_to_value(parse_json(text))


# --------------------------------------------------------------------------- YAML

_TAG = "tag:yaml.org,2002:"
_INT = re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
_FINITE = r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
_FLOAT = re.compile(f"^(?:{_FINITE})$")
_ANY_FLOAT = re.compile(f"^(?:{_FINITE}|[-+]?\\.(?:inf|Inf|INF)|\\.(?:nan|NaN|NAN))$")
_NULL = re.compile(r"^(?:~|null|Null|NULL|)$")
_BOOL = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")


def _core_resolvers() -> dict[str, list[tuple[str, re.Pattern[str]]]]:
    """Return implicit resolvers keyed by the first character of a plain scalar."""
    rules = (
        ("null", _NULL, ["~", "n", "N", ""]),
        ("bool", _BOOL, list("tTfF")),
        ("int", _INT, list("-+0123456789")),
        ("float", _ANY_FLOAT, list("-+.0123456789")),
    )
    resolvers: dict[str, list[tuple[str, re.Pattern[str]]]] = {}
    for kind, pattern, first_characters in rules:
        for character in first_characters:
            resolvers.setdefault(character, []).append((_TAG + kind, pattern))
    return resolvers


# The parser of libyaml composes the same nodes as the one written in Python, many times
# faster; PyYAML has it when it was built with libyaml, as its wheels are.
# The two expose the same interface; the type checkers are given the one written in Python.
if TYPE_CHECKING:
    _SafeLoader = yaml.SafeLoader
else:
    _SafeLoader = yaml.CSafeLoader if yaml.__with_libyaml__ else yaml.SafeLoader


class _CoreLoader(_SafeLoader):
    """Composes nodes with the tags of the YAML 1.2 core schema."""

    # Replaces the YAML 1.1 resolvers of the base class (which read `yes`, `on`, `012`
    # and dates specially); the attribute is PyYAML's own extension point.
    yaml_implicit_resolvers = _core_resolvers()


def compose_yaml(text: str) -> list[yaml.Node]:
    """Parse YAML text into the node trees of its documents."""
    try:
        return list(yaml.compose_all(text, Loader=_CoreLoader))
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        line = None if mark is None else mark.line + 1
        raise DocumentError(
            Code.YAML_SYNTAX, f"invalid YAML: {error.problem or error.context}", line=line
        ) from error
    except (yaml.YAMLError, RecursionError) as error:
        raise DocumentError(Code.YAML_SYNTAX, f"invalid YAML: {error}") from error


def _not_json(node: yaml.Node, message: str) -> DocumentError:
    return DocumentError(Code.NOT_JSON_DATA, message, line=node.start_mark.line + 1)


def _yaml_scalar(node: yaml.ScalarNode) -> JsonValue:
    """Return the value of a scalar by its tag, resolved or written explicitly.

    An explicit tag accepts exactly the forms the core schema resolves to that tag
    (``!!float`` also a number without a fraction); any other content is an error, never
    a silent conversion. ``!!str`` accepts everything.
    """
    text: str = node.value
    kind = node.tag.removeprefix(_TAG)
    if kind == "str":
        return text
    if kind == "null" and _NULL.match(text):
        return None
    if kind == "bool" and _BOOL.match(text):
        return text.lower() == "true"
    if kind == "int" and _INT.match(text) and text.startswith(("0o", "0x")):
        return int(text[2:], 8 if text.startswith("0o") else 16)
    if (kind == "int" and _INT.match(text)) or (kind == "float" and _FLOAT.match(text)):
        try:
            exact = exact_number(text)
        except ValueError as error:
            raise _not_json(node, str(error)) from error
        return JsonDecimal(exact) if kind == "float" else exact
    raise _not_json(node, f"scalar {text!r} tagged {node.tag!r} is not a JSON value")


def _yaml_value(node: yaml.Node, open_nodes: set[int]) -> JsonValue:
    if isinstance(node, yaml.ScalarNode):
        return _yaml_scalar(node)
    if id(node) in open_nodes:
        raise _not_json(node, "an alias refers to a node that contains it")
    if node.tag not in (_TAG + "map", _TAG + "seq"):
        raise _not_json(node, f"collection tagged {node.tag!r} is not a JSON value")
    open_nodes.add(id(node))
    try:
        if isinstance(node, yaml.SequenceNode):
            return [_yaml_value(item, open_nodes) for item in node.value]
        result: dict[str, JsonValue] = {}
        for key_node, value_node in mapping_items(node):
            if not isinstance(key_node, yaml.ScalarNode) or key_node.tag != _TAG + "str":
                raise _not_json(key_node, "mapping key is not a string")
            key: str = key_node.value
            if key in result:
                raise DocumentError(
                    Code.DUPLICATE_KEY,
                    f"duplicate key {key!r}",
                    line=key_node.start_mark.line + 1,
                )
            result[key] = _yaml_value(value_node, open_nodes)
        return result
    finally:
        open_nodes.discard(id(node))


def mapping_items(node: yaml.Node) -> Iterator[tuple[yaml.Node, yaml.Node]]:
    """Yield the key and value nodes of a mapping node, and nothing for other nodes."""
    if isinstance(node, yaml.MappingNode):
        yield from node.value


def nodes_to_value(documents: list[yaml.Node]) -> JsonValue:
    """Convert a composed YAML stream to plain data; it must hold at most one document."""
    if not documents:
        return None
    if len(documents) > 1:
        raise _not_json(documents[1], "more than one YAML document in the file")
    try:
        return _yaml_value(documents[0], set())
    except RecursionError as error:
        raise DocumentError(Code.YAML_SYNTAX, "invalid YAML: nested too deeply") from error


def load_yaml(text: str) -> JsonValue:
    """Load YAML text holding one document as plain data."""
    return nodes_to_value(compose_yaml(text))
