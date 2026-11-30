"""Numbers and the round trip of canonical JSON.

Canonical JSON writes a number as RFC 8785 writes the IEEE 754 double nearest to it, and a
manifest keeps every number exactly; a manifest therefore holds only numbers whose value
equals the value of that text (docs/versioning.md, Canonical JSON). A manifest with any
other number has no digest and is rejected with `PGV058`.

RFC 8785 writes a double with the shortest digits that read back as the same double, the
closest of them to its value when several are as short: the digits ``repr`` gives.
"""

import math
from collections.abc import Iterator
from decimal import Decimal

from pgspec.documents import JsonValue

type Number = int | Decimal


def canonical_text(number: Number) -> str | None:
    """Return the text canonical JSON writes for ``number``, or ``None`` when it has none.

    A number beyond the range of a double has no text: no double is near it.
    """
    try:
        value = float(number)
    except OverflowError:
        return None
    if not math.isfinite(value):
        return None
    return repr(value)


def survives(number: Number) -> bool:
    """Whether ``number`` survives the round trip of canonical JSON."""
    text = canonical_text(number)
    return text is not None and Decimal(text) == Decimal(number)


def _token(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def inexact_numbers(value: JsonValue, pointer: str = "") -> Iterator[tuple[str, Number]]:
    """Yield the pointer and the value of every number of ``value`` that does not survive."""
    if isinstance(value, bool):
        return
    if isinstance(value, int | Decimal):
        if not survives(value):
            yield pointer, value
    elif isinstance(value, dict):
        for key, member in value.items():
            yield from inexact_numbers(member, f"{pointer}/{_token(key)}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from inexact_numbers(item, f"{pointer}/{index}")
