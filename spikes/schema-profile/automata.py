"""Finite automata for the portable regular-expression subset.

A pattern of the subset denotes a regular language, so whether every string one string
schema accepts is accepted by another is decidable: build an automaton for each side and
search their product for a string that the first accepts and the second does not.

`StringLanguage` is the set of strings a string schema accepts as far as `pattern`,
`minLength` and `maxLength` go (formats are handled by the caller). `included(a, b)`
decides `a ⊆ b` and returns a counterexample when it does not hold. The automata are
built lazily: a deterministic state is a set of states of a Thompson automaton, and only
the states the search reaches are built, up to a budget.
"""

from __future__ import annotations

import bisect
from collections import deque
from dataclasses import dataclass, field

import regex_subset
from regex_subset import MAX_CODE_POINT, Alt, CharSet, End, Intervals, Node, Repeat, Seq, Start

ANY: Intervals = ((0, MAX_CODE_POINT),)
# The distance reported for a state from which no accepted string is found.
UNREACHABLE = 200
# Repetitions are unrolled; beyond this many copies the automaton would be too large.
MAX_UNROLL = 200


class TooComplexError(Exception):
    """The automata exceed the budget; the caller answers conservatively."""


@dataclass
class _Nfa:
    """A Thompson automaton. Edges carry a set of code points, or are empty (epsilon),
    or are the assertions `^` (only at the start of the input) and `$` (only at its end)."""

    moves: list[list[tuple[Intervals, int]]] = field(
        default_factory=list[list[tuple[Intervals, int]]]
    )
    empty: list[list[int]] = field(default_factory=list[list[int]])
    at_start: list[list[int]] = field(default_factory=list[list[int]])
    at_end: list[list[int]] = field(default_factory=list[list[int]])

    def state(self) -> int:
        self.moves.append([])
        self.empty.append([])
        self.at_start.append([])
        self.at_end.append([])
        if len(self.moves) > 20_000:
            raise TooComplexError
        return len(self.moves) - 1

    def build(self, node: Node, start: int, end: int) -> None:
        match node:
            case CharSet(intervals):
                self.moves[start].append((intervals, end))
            case Start():
                self.at_start[start].append(end)
            case End():
                self.at_end[start].append(end)
            case Seq(items):
                current = start
                for item in items:
                    following = self.state()
                    self.build(item, current, following)
                    current = following
                self.empty[current].append(end)
            case Alt(options):
                for option in options:
                    self.build(option, start, end)
            case Repeat(item, low, high):
                if low > MAX_UNROLL or (high is not None and high > MAX_UNROLL):
                    raise TooComplexError
                current = start
                for _ in range(low):
                    following = self.state()
                    self.build(item, current, following)
                    current = following
                if high is None:
                    loop = self.state()
                    self.empty[current].append(loop)
                    after = self.state()
                    self.build(item, loop, after)
                    self.empty[after].append(loop)
                    self.empty[loop].append(end)
                else:
                    for _ in range(high - low):
                        following = self.state()
                        self.empty[current].append(end)
                        self.build(item, current, following)
                        current = following
                    self.empty[current].append(end)


class Pattern:
    """A pattern searched for anywhere in the input, as JSON Schema's `pattern` is."""

    def __init__(self, pattern: str | None) -> None:
        self.source = pattern
        self._distances: dict[frozenset[int], int] = {}
        self.nfa = _Nfa()
        self.begin = self.nfa.state()
        self.final = self.nfa.state()
        if pattern is None:
            self.nfa.empty[self.begin].append(self.final)
        else:
            tree = regex_subset.parse(pattern)
            inner_start, inner_end = self.nfa.state(), self.nfa.state()
            self.nfa.moves[self.begin].append((ANY, self.begin))  # unanchored: any prefix
            self.nfa.empty[self.begin].append(inner_start)
            self.nfa.build(tree, inner_start, inner_end)
            self.nfa.empty[inner_end].append(self.final)
        self.nfa.moves[self.final].append((ANY, self.final))  # and any suffix

    def boundaries(self) -> set[int]:
        found: set[int] = set()
        for edges in self.nfa.moves:
            for intervals, _target in edges:
                for low, high in intervals:
                    found.add(low)
                    found.add(high + 1)
        return found

    def closure(self, states: frozenset[int], *, first: bool, last: bool) -> frozenset[int]:
        seen = set(states)
        stack = list(states)
        while stack:
            state = stack.pop()
            targets = list(self.nfa.empty[state])
            if first:
                targets += self.nfa.at_start[state]
            if last:
                targets += self.nfa.at_end[state]
            for target in targets:
                if target not in seen:
                    seen.add(target)
                    stack.append(target)
        return frozenset(seen)

    def initial(self) -> frozenset[int]:
        return self.closure(frozenset({self.begin}), first=True, last=False)

    def step(self, states: frozenset[int], code: int) -> frozenset[int]:
        reached: set[int] = set()
        for state in states:
            for intervals, target in self.nfa.moves[state]:
                if _contains(intervals, code):
                    reached.add(target)
        return self.closure(frozenset(reached), first=False, last=False)

    def accepts(self, states: frozenset[int], *, first: bool) -> bool:
        return self.final in self.closure(states, first=first, last=True)

    def distance(self, states: frozenset[int], letters: list[int], limit: int = UNREACHABLE) -> int:
        """The length of the shortest continuation that is accepted, or `limit` if none is
        found within it. Used to steer the generation of strings."""
        cache = self._distances
        if states in cache:
            return cache[states]
        frontier, seen, depth = [states], {states}, 0
        while frontier and depth < limit:
            if any(self.accepts(s, first=False) for s in frontier):
                cache[states] = depth
                return depth
            following: list[frozenset[int]] = []
            for current in frontier:
                for code in letters:
                    nxt = self.step(current, code)
                    if nxt and nxt not in seen:
                        seen.add(nxt)
                        following.append(nxt)
            frontier, depth = following, depth + 1
        cache[states] = limit
        return limit


def _contains(intervals: Intervals, code: int) -> bool:
    index = bisect.bisect_right(intervals, (code, MAX_CODE_POINT + 1)) - 1
    return index >= 0 and intervals[index][0] <= code <= intervals[index][1]


@dataclass(frozen=True)
class StringLanguage:
    """The strings that satisfy a pattern (or none) and length bounds, in code points."""

    pattern: str | None = None
    min_length: int = 0
    max_length: int | None = None


def cells(boundaries: set[int]) -> list[tuple[int, int]]:
    """The cells of the partition of the code points that the boundaries induce."""
    points = sorted(b for b in boundaries | {0} if 0 <= b <= MAX_CODE_POINT)
    return [
        (low, points[index + 1] - 1 if index + 1 < len(points) else MAX_CODE_POINT)
        for index, low in enumerate(points)
    ]


def _representatives(boundaries: set[int]) -> list[int]:
    """One code point from each cell of the partition, a readable one where possible."""
    reps: list[int] = []
    for low, high in cells(boundaries):
        choice = low
        for preferred in (0x61, 0x41, 0x30, 0x20):  # a, A, 0, space
            if low <= preferred <= high:
                choice = preferred
                break
        else:
            if low < 0x21 <= high:
                choice = 0x21
        reps.append(choice)
    return reps


@dataclass(frozen=True)
class Inclusion:
    holds: bool
    counterexample: str | None = None


def included(source: StringLanguage, target: StringLanguage, budget: int = 100_000) -> Inclusion:
    """Decide whether every string of `source` is in `target`; raise TooComplexError if unsure."""
    left, right = Pattern(source.pattern), Pattern(target.pattern)
    bounds = [source.min_length, target.min_length]
    bounds += [b for b in (source.max_length, target.max_length) if b is not None]
    cap = max(bounds) + 1

    def in_bounds(language: StringLanguage, length: int) -> bool:
        if length < language.min_length:
            return False
        return language.max_length is None or length <= language.max_length

    letters = _representatives(left.boundaries() | right.boundaries())
    start: tuple[frozenset[int], frozenset[int], int] = (left.initial(), right.initial(), 0)
    parents: dict[tuple[frozenset[int], frozenset[int], int], tuple[object, int] | None] = {
        start: None
    }
    queue: deque[tuple[frozenset[int], frozenset[int], int]] = deque([start])
    while queue:
        node = queue.popleft()
        a, b, length = node
        first = length == 0
        if (
            in_bounds(source, length)
            and left.accepts(a, first=first)
            and not (in_bounds(target, length) and right.accepts(b, first=first))
        ):
            return Inclusion(False, _path(parents, node))
        if length >= cap and source.max_length is not None:
            continue
        for code in letters:
            nxt = (left.step(a, code), right.step(b, code), min(length + 1, cap))
            if not nxt[0]:
                continue
            if nxt not in parents:
                parents[nxt] = (node, code)
                if len(parents) > budget:
                    raise TooComplexError
                queue.append(nxt)
    return Inclusion(True)


def _path(
    parents: dict[tuple[frozenset[int], frozenset[int], int], tuple[object, int] | None],
    node: tuple[frozenset[int], frozenset[int], int],
) -> str:
    codes: list[int] = []
    entry = parents[node]
    while entry is not None:
        previous, code = entry
        codes.append(code)
        entry = parents[previous]  # type: ignore[index]
    return "".join(chr(c) for c in reversed(codes))


def matches(pattern: str, text: str) -> bool:
    """Whether the pattern matches the text, by the automaton (used to cross-check)."""
    automaton = Pattern(pattern)
    states = automaton.initial()
    for char in text:
        states = automaton.step(states, ord(char))
    return automaton.accepts(states, first=not text)
