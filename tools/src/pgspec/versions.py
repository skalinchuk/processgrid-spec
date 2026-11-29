"""Semantic versions and version ranges, as docs/manifests/common.md defines them.

Only well-formed values are given to these functions: the schemas of the kinds check the
grammar of a version and of a range before a reference is resolved. A value that does not
parse anyway is treated as matching nothing.
"""

import re
from dataclasses import dataclass

_NUMBER = r"0|[1-9][0-9]*"
_IDENTIFIER = r"[0-9A-Za-z-]+"
_VERSION = re.compile(
    rf"^(?P<major>{_NUMBER})\.(?P<minor>{_NUMBER})\.(?P<patch>{_NUMBER})"
    rf"(?:-(?P<pre>{_IDENTIFIER}(?:\.{_IDENTIFIER})*))?(?:\+{_IDENTIFIER}(?:\.{_IDENTIFIER})*)?$"
)
_COMPARATOR = re.compile(
    rf"^(?P<operator>\^|~|>=|<=|>|<|=)?(?P<major>{_NUMBER})(?:\.(?P<minor>{_NUMBER})"
    rf"(?:\.(?P<patch>{_NUMBER})(?:-(?P<pre>{_IDENTIFIER}(?:\.{_IDENTIFIER})*))?)?)?$"
)


@dataclass(frozen=True)
class Version:
    """A version: its numbers and its pre-release identifiers; build metadata is dropped."""

    major: int
    minor: int
    patch: int
    pre: tuple[str, ...] = ()

    def key(self) -> tuple[int, int, int, int, tuple[tuple[int, int, str], ...]]:
        """Return a key that orders versions by the precedence of SemVer."""
        identifiers = tuple(
            (0, int(part), "") if part.isdigit() else (1, 0, part) for part in self.pre
        )
        return (self.major, self.minor, self.patch, 0 if self.pre else 1, identifiers)

    def core(self) -> tuple[int, int, int]:
        """Return the major, minor and patch numbers."""
        return (self.major, self.minor, self.patch)


def parse_version(text: str) -> Version | None:
    """Return the version ``text`` stands for, or ``None`` when it is not one."""
    match = _VERSION.match(text)
    if match is None:
        return None
    pre = tuple(match["pre"].split(".")) if match["pre"] else ()
    return Version(int(match["major"]), int(match["minor"]), int(match["patch"]), pre)


type Bound = tuple[str, Version]


def _tilde_limit(parts: list[int], given: int) -> Version:
    return Version(parts[0] + 1, 0, 0) if given == 1 else Version(parts[0], parts[1] + 1, 0)


def _caret_limit(parts: list[int], given: int) -> Version:
    position = next((i for i in range(given) if parts[i] != 0), given - 1)
    limit = [*parts[:position], parts[position] + 1, 0, 0][:3]
    return Version(limit[0], limit[1], limit[2])


def _bounds(text: str) -> tuple[list[Bound], Version | None] | None:
    """Rewrite one comparator into bounds; return also the version it names, if exact."""
    match = _COMPARATOR.match(text)
    if match is None:
        return None
    operator = match["operator"] or ""
    given = 1 + (match["minor"] is not None) + (match["patch"] is not None)
    parts = [int(match["major"]), int(match["minor"] or 0), int(match["patch"] or 0)]
    pre = tuple(match["pre"].split(".")) if match["pre"] else ()
    low = Version(parts[0], parts[1], parts[2], pre)
    # The next version after the last component that was given.
    bumped = [*parts[: given - 1], parts[given - 1] + 1, 0, 0][:3]
    next_up = Version(bumped[0], bumped[1], bumped[2])
    limits: dict[str, list[Bound]] = {
        "^": [(">=", low), ("<", _caret_limit(parts, given))],
        "~": [(">=", low), ("<", _tilde_limit(parts, given))],
        "=": [("=", low)] if given == 3 else [(">=", low), ("<", next_up)],
        ">": [(">=", next_up)] if given < 3 else [(">", low)],
        "<=": [("<", next_up)] if given < 3 else [("<=", low)],
    }
    limits[""] = limits["="]
    return limits.get(operator, [(operator, low)]), low


def _holds(version: Version, bound: Bound) -> bool:
    operator, limit = bound
    one, two = version.key(), limit.key()
    return {
        "=": one == two,
        ">=": one >= two,
        ">": one > two,
        "<=": one <= two,
        "<": one < two,
    }[operator]


def satisfies(version: Version, version_range: str) -> bool:
    """Tell whether ``version`` satisfies ``version_range``, pre-release rule included."""
    named_cores: set[tuple[int, int, int]] = set()
    for comparator in version_range.split(" "):
        parsed = _bounds(comparator)
        if parsed is None:
            return False
        bounds, named = parsed
        if not all(_holds(version, bound) for bound in bounds):
            return False
        if named is not None and named.pre:
            named_cores.add(named.core())
    return not version.pre or version.core() in named_cores
