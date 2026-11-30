"""Run-time values of the profile that JSON does not have, and the conversions to text."""

from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass
from decimal import Decimal

NANOS = 1_000_000_000
_MIN_SECONDS = -62135596800  # 0001-01-01T00:00:00Z
_MAX_SECONDS = 253402300799  # 9999-12-31T23:59:59Z
_MAX_DURATION_SECONDS = 315576000000

_RFC3339 = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})"
)
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?|\.\d+)(h|ms|us|ns|m|s)")
_UNIT_NANOS = {
    "h": 3600 * NANOS,
    "m": 60 * NANOS,
    "s": NANOS,
    "ms": 1_000_000,
    "us": 1_000,
    "ns": 1,
}


class ValueRangeError(ValueError):
    """A timestamp or duration that does not parse or lies outside its range."""


@dataclass(frozen=True, order=True)
class Timestamp:
    """An instant, as nanoseconds since 1970-01-01T00:00:00Z."""

    nanos: int

    def __post_init__(self) -> None:
        if not _MIN_SECONDS * NANOS <= self.nanos <= _MAX_SECONDS * NANOS + NANOS - 1:
            raise ValueRangeError("timestamp out of range")

    @staticmethod
    def parse(text: str) -> Timestamp:
        """Parse an RFC 3339 date-time."""
        match = _RFC3339.fullmatch(text)
        if match is None:
            raise ValueRangeError(f"not an RFC 3339 date-time: {text!r}")
        year, month, day, hour, minute, second = (int(match.group(i)) for i in range(1, 7))
        fraction = (match.group(7) or "").ljust(9, "0")
        zone = match.group(8)
        try:
            moment = dt.datetime(year, month, day, hour, minute, second, tzinfo=dt.UTC)
        except ValueError as error:
            raise ValueRangeError(str(error)) from error
        offset = 0
        if zone != "Z":
            sign = 1 if zone[0] == "+" else -1
            offset = sign * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
        seconds = int((moment - dt.datetime(1970, 1, 1, tzinfo=dt.UTC)).total_seconds()) - offset
        return Timestamp(seconds * NANOS + int(fraction))

    def __str__(self) -> str:
        seconds, nanos = divmod(self.nanos, NANOS)
        moment = dt.datetime(1970, 1, 1, tzinfo=dt.UTC) + dt.timedelta(seconds=seconds)
        m = moment
        text = f"{m.year:04d}-{m.month:02d}-{m.day:02d}T{m.hour:02d}:{m.minute:02d}:{m.second:02d}"
        return text + _fraction(nanos) + "Z"


@dataclass(frozen=True, order=True)
class Duration:
    """A signed span of time, in nanoseconds."""

    nanos: int

    def __post_init__(self) -> None:
        if abs(self.nanos) > _MAX_DURATION_SECONDS * NANOS + NANOS - 1:
            raise ValueRangeError("duration out of range")

    @staticmethod
    def parse(text: str) -> Duration:
        """Parse a duration such as `1h30m`, `90s` or `-1.5h`."""
        body = text[1:] if text.startswith("-") else text
        if body == "0":
            return Duration(0)
        position = 0
        total = Decimal(0)
        while position < len(body):
            match = _DURATION_PART.match(body, position)
            if match is None:
                raise ValueRangeError(f"not a duration: {text!r}")
            total += Decimal(match.group(1)) * _UNIT_NANOS[match.group(2)]
            position = match.end()
        if not body:
            raise ValueRangeError(f"not a duration: {text!r}")
        nanos = int(total)
        return Duration(-nanos if text.startswith("-") else nanos)

    def __str__(self) -> str:
        sign = "-" if self.nanos < 0 else ""
        seconds, nanos = divmod(abs(self.nanos), NANOS)
        return f"{sign}{seconds}{_fraction(nanos)}s"


def _fraction(nanos: int) -> str:
    if nanos == 0:
        return ""
    digits = f"{nanos:09d}"
    for width in (3, 6):
        if digits[width:] == "0" * (9 - width):
            return "." + digits[:width]
    return "." + digits


def format_double(value: float) -> str:
    """Write a double as the ECMAScript Number::toString operation does (RFC 8785)."""
    if math.isnan(value) or math.isinf(value):
        raise ValueError("not a finite number")
    if value == 0:
        return "0"
    if value < 0:
        return "-" + format_double(-value)
    _, digit_tuple, exponent = Decimal(repr(value)).normalize().as_tuple()
    assert isinstance(exponent, int)
    digits = "".join(str(d) for d in digit_tuple)
    k = len(digits)
    n = exponent + k
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"
