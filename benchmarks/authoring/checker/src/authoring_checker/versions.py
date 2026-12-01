"""Versions and version ranges, as `docs/manifests/common.md` defines them."""

from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = r"(?:0|[1-9][0-9]*)"
_IDENTIFIER = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
_PRE = rf"(?:-({_IDENTIFIER}(?:\.{_IDENTIFIER})*))?"
_VERSION = re.compile(rf"^({_NUMBER})\.({_NUMBER})\.({_NUMBER}){_PRE}(?:\+[0-9A-Za-z.-]+)?$")
_COMPARATOR = re.compile(
    rf"^(\^|~|>=|<=|>|<|=)?({_NUMBER})(?:\.({_NUMBER})(?:\.({_NUMBER}){_PRE})?)?$"
)


@dataclass(frozen=True)
class Version:
    """A version: its three numbers and its pre-release identifiers."""

    major: int
    minor: int
    patch: int
    pre: tuple[str, ...] = ()

    @property
    def core(self) -> tuple[int, int, int]:
        """The major, minor and patch numbers."""
        return (self.major, self.minor, self.patch)

    def key(self) -> tuple[tuple[int, int, int], int, tuple[tuple[int, int, str], ...]]:
        """A key that orders versions by the precedence of Semantic Versioning."""
        pre = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in self.pre)
        return (self.core, 0 if self.pre else 1, pre)


def parse_version(text: str) -> Version | None:
    """Parse a version, or return None when it is not one."""
    found = _VERSION.match(text)
    if found is None:
        return None
    pre = tuple(found.group(4).split(".")) if found.group(4) else ()
    return Version(int(found.group(1)), int(found.group(2)), int(found.group(3)), pre)


@dataclass(frozen=True)
class Bound:
    """One bound of a range: `>=` or `<` a version."""

    lower: bool
    version: Version


@dataclass(frozen=True)
class Range:
    """A parsed range: its bounds, and the cores of the versions with a pre-release it names."""

    bounds: tuple[Bound, ...]
    pre_cores: frozenset[tuple[int, int, int]]

    @property
    def empty(self) -> bool:
        """Whether no version at all satisfies the range, under the rule for pre-releases.

        The bounds are a lower bound, closed, and upper bounds, open, so the range admits a
        version exactly when it admits the least candidate of each kind at its lower end: the
        least version without a pre-release that is not below the lower bound (`0.0.0` when
        there is none), and, for each core whose pre-release the range names, the least
        version with that core and a pre-release that is not below the lower bound.
        """
        lows = [b.version for b in self.bounds if b.lower]
        # Without a lower bound, the least version of all: `0.0.0-0`.
        low = max(lows, key=Version.key) if lows else Version(0, 0, 0, ("0",))
        candidates = [Version(*low.core)]
        for core in self.pre_cores:
            least = Version(*core, ("0",))
            candidates.append(low if low.pre and low.core == core else least)
        return not any(self.admits(c) for c in candidates)

    def admits(self, version: Version) -> bool:
        """Whether a version satisfies the range."""
        for bound in self.bounds:
            if bound.lower and version.key() < bound.version.key():
                return False
            if not bound.lower and version.key() >= bound.version.key():
                return False
        return not version.pre or version.core in self.pre_cores


def _bump(numbers: list[int], index: int) -> Version:
    out = [*numbers[:index], numbers[index] + 1, 0, 0, 0][:3]
    return Version(out[0], out[1], out[2])


def _bounds(operator: str, numbers: list[int], given: int, pre: tuple[str, ...]) -> list[Bound]:
    full = [*numbers, 0, 0][:3]
    low = Version(full[0], full[1], full[2], pre)
    # The smallest version above every version that matches the given components.
    above = _bump(full, given - 1)
    if operator in ("", "="):
        if given == 3:
            return [Bound(True, low), Bound(False, _successor(low))]
        return [Bound(True, low), Bound(False, above)]
    if operator == ">=":
        return [Bound(True, low)]
    if operator == "<":
        return [Bound(False, low)]
    if operator == ">":
        return [Bound(True, _successor(low) if given == 3 else above)]
    if operator == "<=":
        return [Bound(False, _successor(low) if given == 3 else above)]
    if operator == "~":
        index = 0 if given == 1 else 1
        return [Bound(True, low), Bound(False, _bump(full, index))]
    # Caret: the leftmost non-zero component, or the last given one when all are zero.
    index = next((i for i in range(given) if full[i] != 0), given - 1)
    return [Bound(True, low), Bound(False, _bump(full, index))]


def _successor(version: Version) -> Version:
    """The least version greater than `version`: its pre-release extended by one identifier."""
    if version.pre:
        return Version(version.major, version.minor, version.patch, (*version.pre, "0"))
    return Version(version.major, version.minor, version.patch + 1, ("0",))


def parse_range(text: str) -> Range | None:
    """Parse a range, or return None when it is not one."""
    bounds: list[Bound] = []
    cores: set[tuple[int, int, int]] = set()
    for part in text.split(" "):
        found = _COMPARATOR.match(part)
        if found is None:
            return None
        operator = found.group(1) or ""
        numbers = [int(g) for g in found.group(2, 3, 4) if g is not None]
        if not operator and len(numbers) < 3:
            return None
        pre = tuple(found.group(5).split(".")) if found.group(5) else ()
        if pre:
            full = [*numbers, 0, 0][:3]
            cores.add((full[0], full[1], full[2]))
        bounds.extend(_bounds(operator, numbers, len(numbers), pre))
    return Range(tuple(bounds), frozenset(cores))


def split_reference(reference: str) -> tuple[str, str] | None:
    """Split `name@range` into the name and the range."""
    name, at, range_ = reference.partition("@")
    return (name, range_) if at else None
