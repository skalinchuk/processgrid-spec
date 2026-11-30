"""Content digests, by the digest rule of docs/versioning.md.

The canonical JSON of a value is its serialisation by RFC 8785; its digest is
``sha256:`` followed by the SHA-256 hash of those bytes. A number that does not survive the
round trip through a double-precision value has no canonical form, and the value that holds
it has no digest.
"""

import hashlib
import json
from decimal import Decimal

from pgspec.documents import JsonValue


class NoDigestError(ValueError):
    """A value holds a number that has no exact canonical form."""


def _number(value: int | Decimal) -> str:
    exact = Decimal(value)
    nearest = float(exact)
    shortest = Decimal(repr(nearest))
    if shortest != exact:
        raise NoDigestError(f"{value} does not survive the round trip of RFC 8785")
    if nearest == 0:
        return "0"
    sign = "-" if nearest < 0 else ""
    _, digit_tuple, exponent = abs(shortest).normalize().as_tuple()
    # A finite number, which the round trip guarantees, has an integer exponent.
    exponent = int(exponent)
    digits = "".join(str(digit) for digit in digit_tuple)
    count = len(digits)
    point = count + exponent
    if count <= point <= 21:
        text = digits + "0" * (point - count)
    elif 0 < point <= 21:
        text = digits[:point] + "." + digits[point:]
    elif -6 < point <= 0:
        text = "0." + "0" * -point + digits
    else:
        mantissa = digits[0] + ("." + digits[1:] if count > 1 else "")
        power = point - 1
        text = f"{mantissa}e{'+' if power > 0 else '-'}{abs(power)}"
    return sign + text


def canonical(value: JsonValue) -> str:
    """Serialise JSON data by RFC 8785: sorted keys, no whitespace, minimal escapes."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | Decimal):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    members = sorted(value.items(), key=lambda member: member[0].encode("utf-16-be"))
    return "{" + ",".join(f"{canonical(key)}:{canonical(item)}" for key, item in members) + "}"


def sha256(data: bytes) -> str:
    """Return the digest of bytes in the form ``sha256:<hex>``."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def document_digest(manifest: JsonValue, files: dict[str, str]) -> str:
    """Return the digest of a digest document: the manifest data and its file digests."""
    document: dict[str, JsonValue] = {"manifest": manifest, "files": dict(files)}
    return sha256(canonical(document).encode("utf-8"))
