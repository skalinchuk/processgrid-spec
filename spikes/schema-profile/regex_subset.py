"""The portable regular-expression subset of the profile.

`parse` reads a pattern of the subset into a small syntax tree and rejects everything
outside the subset with the position and the reason. The tree is translated into a
Python `re` pattern (`to_python`) and into an ECMA-262 pattern for the `u` flag
(`to_ecma`) that both mean exactly what the profile says the pattern means, and it is the
input of the automata in `automata.py`.

Meaning, per the profile: a pattern is matched against a string of Unicode code points,
unanchored (it matches when it matches some substring); `^` matches only at the start of
the input and `$` only at its end; `.` matches any code point except the line terminators
U+000A, U+000D, U+2028 and U+2029; `\\d`, `\\w` and `\\s` have their ASCII meaning.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

MAX_CODE_POINT = 0x10FFFF
SYNTAX = frozenset("^$\\.*+?()[]{}|")
# Characters that may follow a backslash to stand for themselves.
IDENTITY = SYNTAX | {"/"}
LINE_TERMINATORS = ((0x0A, 0x0A), (0x0D, 0x0D), (0x2028, 0x2029))

type Intervals = tuple[tuple[int, int], ...]


class PatternError(ValueError):
    """A pattern that is not in the portable subset."""

    def __init__(self, position: int, reason: str) -> None:
        super().__init__(f"at offset {position}: {reason}")
        self.position = position
        self.reason = reason


# --- syntax tree ------------------------------------------------------------------------


@dataclass(frozen=True)
class CharSet:
    """One code point out of a set, given as sorted, disjoint, non-adjacent intervals."""

    intervals: Intervals


@dataclass(frozen=True)
class Start:
    """`^`: the start of the input."""


@dataclass(frozen=True)
class End:
    """`$`: the end of the input."""


@dataclass(frozen=True)
class Seq:
    items: tuple[Node, ...]


@dataclass(frozen=True)
class Alt:
    options: tuple[Node, ...]


@dataclass(frozen=True)
class Repeat:
    item: Node
    low: int
    high: int | None  # None: unbounded


type Node = CharSet | Start | End | Seq | Alt | Repeat


# --- interval sets ----------------------------------------------------------------------


def normalise_intervals(intervals: list[tuple[int, int]]) -> Intervals:
    """Sort and merge overlapping or adjacent intervals."""
    merged: list[tuple[int, int]] = []
    for low, high in sorted(intervals):
        if merged and low <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], high))
        else:
            merged.append((low, high))
    return tuple(merged)


def complement(intervals: Intervals) -> Intervals:
    """The code points not in the set."""
    result: list[tuple[int, int]] = []
    next_low = 0
    for low, high in intervals:
        if low > next_low:
            result.append((next_low, low - 1))
        next_low = high + 1
    if next_low <= MAX_CODE_POINT:
        result.append((next_low, MAX_CODE_POINT))
    return tuple(result)


DIGIT: Intervals = ((0x30, 0x39),)
WORD: Intervals = normalise_intervals([(0x30, 0x39), (0x41, 0x5A), (0x5F, 0x5F), (0x61, 0x7A)])
SPACE: Intervals = normalise_intervals([(0x09, 0x0D), (0x20, 0x20)])
DOT: Intervals = complement(normalise_intervals(list(LINE_TERMINATORS)))

CLASS_ESCAPES: dict[str, Intervals] = {"d": DIGIT, "w": WORD, "s": SPACE}
NEGATED_ESCAPES: dict[str, Intervals] = {
    "D": complement(DIGIT),
    "W": complement(WORD),
    "S": complement(SPACE),
}
CONTROL_ESCAPES = {"t": 0x09, "n": 0x0A, "v": 0x0B, "f": 0x0C, "r": 0x0D}

# Escapes that other dialects define and the subset forbids, with the reason.
FORBIDDEN_ESCAPES = {
    "p": "Unicode property escapes (\\p{...}) are not understood by Python's re",
    "P": "Unicode property escapes (\\P{...}) are not understood by Python's re",
    "b": "word boundaries are not in the subset",
    "B": "word boundaries are not in the subset",
    "k": "named backreferences are not in the subset",
    "A": "\\A is specific to Python; use ^",
    "Z": "\\Z is specific to Python; use $",
    "z": "\\z is not in the subset; use $",
    "G": "\\G is not in the subset",
    "c": "control escapes (\\cX) are not in the subset; use \\xHH",
    "0": "\\0 is octal in Python and NUL in ECMA-262; use \\x00",
    "N": "named characters (\\N{...}) are specific to Python",
    "U": "\\U is specific to Python; use \\u for the BMP or write the character",
}


# --- parser -----------------------------------------------------------------------------


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0

    def error(self, reason: str, position: int | None = None) -> PatternError:
        return PatternError(self.pos if position is None else position, reason)

    def peek(self) -> str | None:
        return self.text[self.pos] if self.pos < len(self.text) else None

    def take(self) -> str:
        char = self.text[self.pos]
        self.pos += 1
        return char

    def parse(self) -> Node:
        node = self.alternation()
        if self.pos < len(self.text):
            char = self.text[self.pos]
            if char == ")":
                raise self.error("unbalanced ')'")
            raise self.error(f"unexpected {char!r}")  # pragma: no cover - defensive
        return node

    def alternation(self) -> Node:
        options = [self.sequence()]
        while self.peek() == "|":
            self.take()
            options.append(self.sequence())
        return options[0] if len(options) == 1 else Alt(tuple(options))

    def sequence(self) -> Node:
        items: list[Node] = []
        while (char := self.peek()) is not None and char not in "|)":
            items.append(self.term())
        return items[0] if len(items) == 1 else Seq(tuple(items))

    def term(self) -> Node:
        start = self.pos
        char = self.take()
        atom: Node
        if char == "^":
            atom = Start()
        elif char == "$":
            atom = End()
        elif char == ".":
            atom = CharSet(DOT)
        elif char == "(":
            atom = self.group(start)
        elif char == "[":
            atom = self.char_class(start)
        elif char == "\\":
            atom = CharSet(self.escape(in_class=False))
        elif char in "*+?":
            raise self.error(f"quantifier {char!r} has nothing to repeat", start)
        elif char == "{":
            raise self.error("'{' must be escaped unless it starts a quantifier", start)
        elif char in "}]":
            raise self.error(f"{char!r} must be escaped", start)
        else:
            atom = CharSet((self.literal(char, start),))
        return self.quantified(atom)

    def literal(self, char: str, start: int) -> tuple[int, int]:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            raise self.error("surrogate code points are not in the subset", start)
        return (code, code)

    def quantified(self, atom: Node) -> Node:
        char = self.peek()
        if char is None or char not in "*+?{":
            return atom
        if isinstance(atom, Start | End):
            raise self.error("an anchor cannot be repeated")
        quantifier_start = self.pos
        self.take()
        low, high = {"*": (0, None), "+": (1, None), "?": (0, 1)}.get(char, (0, 0))
        if char == "{":
            low, high = self.braces(quantifier_start)
        if self.peek() == "?":
            self.take()  # lazy: the same set of matches for a yes/no match
        if (nxt := self.peek()) is not None and nxt in "*+?{":
            raise self.error("a quantifier cannot follow a quantifier", self.pos)
        return Repeat(atom, low, high)

    def braces(self, start: int) -> tuple[int, int | None]:
        low = self.digits()
        if low is None:
            raise self.error("'{' must be followed by a number", start)
        high: int | None = low
        if self.peek() == ",":
            self.take()
            high = self.digits()
        if self.peek() != "}":
            raise self.error("unterminated quantifier", start)
        self.take()
        if high is not None and high < low:
            raise self.error("quantifier bounds out of order", start)
        return low, high

    def digits(self) -> int | None:
        begin = self.pos
        while (char := self.peek()) is not None and "0" <= char <= "9":
            self.take()
        return int(self.text[begin : self.pos]) if self.pos > begin else None

    def group(self, start: int) -> Node:
        if self.peek() == "?":
            if self.text.startswith("?:", self.pos):
                self.pos += 2
            else:
                rest = self.text[self.pos : self.pos + 3]
                if rest.startswith(("?=", "?!", "?<=", "?<!")):
                    raise self.error("lookaround is not in the subset", start)
                if rest.startswith(("?<", "?P")):
                    raise self.error("named groups are not in the subset", start)
                raise self.error("inline flags and other '(?' groups are not in the subset", start)
        inner = self.alternation()
        if self.peek() != ")":
            raise self.error("missing ')'", start)
        self.take()
        return inner

    def escape(self, *, in_class: bool) -> Intervals:
        start = self.pos - 1
        if self.peek() is None:
            raise self.error("pattern ends with a backslash", start)
        char = self.take()
        if char in CLASS_ESCAPES:
            return CLASS_ESCAPES[char]
        if char in NEGATED_ESCAPES:
            if in_class:
                raise self.error(f"\\{char} is not allowed inside a character class", start)
            return NEGATED_ESCAPES[char]
        code = self.single_escape(char, start, in_class=in_class)
        return ((code, code),)

    def single_escape(self, char: str, start: int, *, in_class: bool) -> int:
        if char in CONTROL_ESCAPES:
            return CONTROL_ESCAPES[char]
        if char == "x":
            return self.hex_digits(2, start)
        if char == "u":
            code = self.hex_digits(4, start)
            if 0xD800 <= code <= 0xDFFF:
                raise self.error("escapes of surrogate code points are not in the subset", start)
            return code
        if char in IDENTITY or (in_class and char == "-"):
            return ord(char)
        if char in FORBIDDEN_ESCAPES:
            raise self.error(FORBIDDEN_ESCAPES[char], start)
        if "1" <= char <= "9":
            raise self.error("backreferences are not in the subset", start)
        raise self.error(f"\\{char} is not an escape of the subset", start)

    def hex_digits(self, count: int, start: int) -> int:
        digits = self.text[self.pos : self.pos + count]
        if len(digits) != count or any(c not in "0123456789abcdefABCDEF" for c in digits):
            raise self.error(f"expected {count} hexadecimal digits", start)
        self.pos += count
        return int(digits, 16)

    def class_atom(self) -> tuple[Intervals, int | None]:
        """One class member: its set and, when it is a single code point, that point."""
        start = self.pos
        char = self.take()
        if char == "\\":
            if self.peek() is not None and self.peek() in CLASS_ESCAPES:
                return CLASS_ESCAPES[self.take()], None
            if self.peek() is None:
                raise self.error("pattern ends with a backslash", start)
            if self.peek() in NEGATED_ESCAPES:
                raise self.error(f"\\{self.peek()} is not allowed inside a character class", start)
            code = self.single_escape(self.take(), start, in_class=True)
            return ((code, code),), code
        if char == "[":
            raise self.error("'[' must be escaped inside a character class", start)
        point = self.literal(char, start)
        return (point,), point[0]

    def char_class(self, start: int) -> Node:
        negated = False
        if self.peek() == "^":
            self.take()
            negated = True
        members: list[tuple[int, int]] = []
        first = True
        while True:
            char = self.peek()
            if char is None:
                raise self.error("missing ']'", start)
            if char == "]":
                if first:
                    raise self.error("an empty character class is not in the subset", start)
                self.take()
                break
            atom_start = self.pos
            if self.text.startswith(("&&", "~~", "||"), self.pos):
                raise self.error(
                    "doubled '&', '~' or '|' in a class is reserved for set operations",
                    atom_start,
                )
            if char == "-" and not first and self.text[self.pos + 1 : self.pos + 2] != "]":
                raise self.error(
                    "'-' must be first or last in a class, or escaped, unless it forms a range",
                    atom_start,
                )
            atom, low = self.class_atom()
            if self.peek() == "-" and self.text[self.pos + 1 : self.pos + 2] not in ("]", ""):
                self.take()
                high_atom, high = self.class_atom()
                del high_atom
                if low is None or high is None:
                    raise self.error("a range must be between two single characters", atom_start)
                if low > 0x7F or high > 0x7F:
                    raise self.error("a range must be between two ASCII characters", atom_start)
                if high < low:
                    raise self.error("range out of order", atom_start)
                members.append((low, high))
            else:
                members.extend(atom)
            first = False
        intervals = normalise_intervals(members)
        return CharSet(complement(intervals) if negated else intervals)


def parse(pattern: str) -> Node:
    """Parse a pattern of the portable subset, or raise `PatternError`."""
    return _Parser(pattern).parse()


def check(pattern: str) -> str | None:
    """None when the pattern is in the subset, otherwise the reason it is not."""
    try:
        parse(pattern)
    except PatternError as error:
        return str(error)
    return None


# --- translation ------------------------------------------------------------------------


def _python_point(code: int) -> str:
    if code <= 0xFF:
        return f"\\x{code:02x}"
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    return f"\\U{code:08x}"


def _ecma_point(code: int) -> str:
    return f"\\u{{{code:x}}}"


def _render(node: Node, point: Callable[[int], str], end: str) -> str:
    match node:
        case CharSet(intervals):
            if not intervals:
                return "[]" if point is _ecma_point else "(?!)"
            parts = [
                point(low) if low == high else f"{point(low)}-{point(high)}"
                for low, high in intervals
            ]
            return "[" + "".join(parts) + "]"
        case Start():
            return "^"
        case End():
            return end
        case Seq(items):
            return "".join(_render(item, point, end) for item in items)
        case Alt(options):
            return "(?:" + "|".join(_render(option, point, end) for option in options) + ")"
        case Repeat(item, low, high):
            inner = "(?:" + _render(item, point, end) + ")"
            upper = "" if high is None else str(high)
            return f"{inner}{{{low},{upper}}}"


def to_python(pattern: str) -> str:
    """A Python `re` pattern that `re.search` matches exactly as the profile defines."""
    return _render(parse(pattern), _python_point, "\\Z")


def to_ecma(pattern: str) -> str:
    """An ECMA-262 pattern, for the `u` flag, that matches exactly as the profile defines."""
    return _render(parse(pattern), _ecma_point, "$")
