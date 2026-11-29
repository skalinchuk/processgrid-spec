"""Writing JSON data as YAML text in canonical form, for the files the tools generate.

The text is block style throughout, with a two-space indent and sequences indented under
their key, so that it passes the formatting check. Read back by the YAML 1.2 core schema
it is exactly the data it was written from: a string is written plain only when the core
schema reads it back as that string, and is otherwise quoted as JSON quotes it, which is
also a valid YAML double-quoted scalar. Numbers are written as they are held, so that a
decimal keeps every digit.
"""

import json
import re
from decimal import Decimal

from pgspec.documents import JsonValue

# Plain scalars are kept to a safe alphabet: a letter first, then letters, digits and a
# few punctuation characters that have no meaning inside a plain scalar of block context.
_PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9_./@^~<>=+-]*( [A-Za-z0-9_./@^~<>=+()-]+)*")
# Words the core schema reads as something other than a string.
_RESERVED = {"true", "false", "null"}
_UNSAFE = re.compile(r"[\u0085\u2028\u2029\ufeff]")


def _scalar(value: JsonValue) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, str):
        if _PLAIN.fullmatch(value) and value.lower() not in _RESERVED:
            return value
        quoted = json.dumps(value, ensure_ascii=False)
        # Characters that a YAML reader may take for a line break or a byte order mark
        # are escaped, although JSON would allow them literally.
        return _UNSAFE.sub(lambda match: f"\\u{ord(match.group()):04x}", quoted)
    raise TypeError(f"not a scalar: {value!r}")


def _key(name: str) -> str:
    return _scalar(name)


def _lines(value: JsonValue, indent: int) -> list[str]:
    """Return the lines of a collection value, each indented by ``indent`` spaces."""
    pad = " " * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for name, member in value.items():
            lines.extend(_member(f"{pad}{_key(name)}:", member, indent))
        return lines
    if isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)) and item:
                nested = _lines(item, indent + 2)
                # The first line of the item follows the dash on the same line.
                lines.append(f"{pad}- {nested[0][indent + 2 :]}")
                lines.extend(nested[1:])
            else:
                lines.append(f"{pad}- {_flow(item)}")
        return lines
    raise TypeError(f"not a collection: {value!r}")


def _flow(value: JsonValue) -> str:
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        return "[]"
    return _scalar(value)


def _member(head: str, value: JsonValue, indent: int) -> list[str]:
    if isinstance(value, (dict, list)) and value:
        return [head, *_lines(value, indent + 2)]
    return [f"{head} {_flow(value)}"]


def dump(value: JsonValue) -> str:
    """Return ``value`` as one YAML document in canonical form."""
    if isinstance(value, (dict, list)) and value:
        return "\n".join(_lines(value, 0)) + "\n"
    return _flow(value) + "\n"
