"""The portable regular-expression subset of the type profile, and its meaning in Python.

`parse` reads a pattern of the subset into a small syntax tree and rejects everything
outside the subset with the position and the reason. `to_python` renders the tree as a
pattern of the `re` module that `re.search` matches exactly as the profile defines:

- the pattern is matched against the string as a sequence of code points and is
  unanchored: it matches when it matches some part of the string;
- `^` matches only at the start of the input and `$` only at its end (in `re`, `$` also
  matches before a final line feed);
- `.` matches every code point except U+000A, U+000D, U+2028 and U+2029 (in `re`, it
  excludes U+000A only);
- `\\d`, `\\w` and `\\s` have their ASCII meaning (in `re`, a Unicode one).

The subset and its meaning are defined in `profiles/json-schema-profile.md`, section
"Portable regular expressions".

`to_ecma_python` reads a pattern as ECMA-262 with the `u` flag, the dialect of `pattern` in
a schema the type profile does not bind, such as the schema `schema-validity` of the
standard library applies (library/std/metrics.md). It decides the subset widened by
lookahead and lookbehind, with the ECMA-262 meaning of `\\s`, and raises `PatternError`
for every other pattern: the pattern may be valid ECMA-262, but this module cannot give it
the ECMA-262 meaning in `re`, and must not give it another.
"""

from dataclasses import dataclass
from functools import lru_cache

MAX_CODE_POINT = 0x10FFFF
SYNTAX = frozenset("^$\\.*+?()[]{}|")
# Characters that may follow a backslash to stand for themselves.
IDENTITY = SYNTAX | {"/"}
LINE_TERMINATORS = ((0x0A, 0x0A), (0x0D, 0x0D), (0x2028, 0x2029))
_SURROGATES = range(0xD800, 0xE000)

type Intervals = tuple[tuple[int, int], ...]


class PatternError(ValueError):
    """A pattern that is not in the portable subset."""

    def __init__(self, position: int, reason: str) -> None:
        super().__init__(f"at offset {position}: {reason}")
        self.position = position
        self.reason = reason


# --------------------------------------------------------------------------- syntax tree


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
    """Terms one after another."""

    items: tuple["Node", ...]


@dataclass(frozen=True)
class Alt:
    """Alternatives."""

    options: tuple["Node", ...]


@dataclass(frozen=True)
class Repeat:
    """A repeated term; ``high`` is ``None`` when the repetition is unbounded."""

    item: "Node"
    low: int
    high: int | None


@dataclass(frozen=True)
class Look:
    """A lookaround: ``item`` must (or, ``negated``, must not) match ahead or behind."""

    item: "Node"
    behind: bool
    negated: bool


type Node = CharSet | Start | End | Seq | Alt | Repeat | Look


# --------------------------------------------------------------------------- interval sets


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
    """Return the code points that are not in the set."""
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

# ECMA-262 `\s`: WhiteSpace — tab, U+000B, U+000C, U+FEFF and the space separators (Zs) —
# and LineTerminator.
ECMA_SPACE: Intervals = normalise_intervals(
    [
        (0x09, 0x0D),
        (0x20, 0x20),
        (0xA0, 0xA0),
        (0x1680, 0x1680),
        (0x2000, 0x200A),
        (0x2028, 0x2029),
        (0x202F, 0x202F),
        (0x205F, 0x205F),
        (0x3000, 0x3000),
        (0xFEFF, 0xFEFF),
    ]
)

CLASS_ESCAPES: dict[str, Intervals] = {"d": DIGIT, "w": WORD, "s": SPACE}
NEGATED_ESCAPES: dict[str, Intervals] = {
    "D": complement(DIGIT),
    "W": complement(WORD),
    "S": complement(SPACE),
}
ECMA_CLASS_ESCAPES: dict[str, Intervals] = {**CLASS_ESCAPES, "s": ECMA_SPACE}
ECMA_NEGATED_ESCAPES: dict[str, Intervals] = {**NEGATED_ESCAPES, "S": complement(ECMA_SPACE)}
# The prefix of each lookaround group, and whether it looks behind and whether it is negated.
_LOOKAROUNDS = {
    "?=": (False, False),
    "?!": (False, True),
    "?<=": (True, False),
    "?<!": (True, True),
}
CONTROL_ESCAPES = {"t": 0x09, "n": 0x0A, "v": 0x0B, "f": 0x0C, "r": 0x0D}

# Escapes that other dialects define and the subset leaves out, with the reason.
FORBIDDEN_ESCAPES = {
    "p": "Unicode property escapes (\\p{...}) are not in the subset",
    "P": "Unicode property escapes (\\P{...}) are not in the subset",
    "b": "word boundaries are not in the subset",
    "B": "word boundaries are not in the subset",
    "k": "named backreferences are not in the subset",
    "A": "\\A is specific to one dialect; use ^",
    "Z": "\\Z is specific to one dialect; use $",
    "z": "\\z is not in the subset; use $",
    "G": "\\G is not in the subset",
    "c": "control escapes (\\cX) are not in the subset; use \\xHH",
    "0": "\\0 means different things in different dialects; use \\x00",
    "N": "named characters (\\N{...}) are specific to one dialect",
    "U": "\\U is specific to one dialect; use \\u for the BMP or write the character",
}
_QUANTIFIERS = {"*": (0, None), "+": (1, None), "?": (0, 1)}
_GROUP_PREFIXES = (
    (("?=", "?!", "?<=", "?<!"), "lookaround is not in the subset"),
    (("?<", "?P"), "named groups are not in the subset"),
)


# --------------------------------------------------------------------------- parser


class _Parser:
    def __init__(self, text: str, *, ecma: bool = False) -> None:
        self.text = text
        self.pos = 0
        self.ecma = ecma
        self.classes = ECMA_CLASS_ESCAPES if ecma else CLASS_ESCAPES
        self.negated = ECMA_NEGATED_ESCAPES if ecma else NEGATED_ESCAPES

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
            # A sequence stops only at `|` or `)`, and alternation consumes every `|`.
            raise self.error("unbalanced ')'")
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
            atom = CharSet(self.escape())
        else:
            self.misplaced(char, start)
            atom = CharSet((self.literal(char, start),))
        return self.quantified(atom)

    def misplaced(self, char: str, start: int) -> None:
        """Reject a syntax character that cannot stand where an atom is expected."""
        if char in "*+?":
            raise self.error(f"quantifier {char!r} has nothing to repeat", start)
        if char == "{":
            raise self.error("'{' must be escaped unless it starts a quantifier", start)
        if char in "}]":
            raise self.error(f"{char!r} must be escaped", start)

    def literal(self, char: str, start: int) -> tuple[int, int]:
        code = ord(char)
        if code in _SURROGATES:
            raise self.error("surrogate code points are not in the subset", start)
        return (code, code)

    def quantified(self, atom: Node) -> Node:
        char = self.peek()
        if char is None or char not in "*+?{":
            return atom
        if isinstance(atom, Start | End):
            raise self.error("an anchor cannot be repeated")
        if isinstance(atom, Look):
            raise self.error("a lookaround cannot be repeated")
        quantifier_start = self.pos
        self.take()
        low, high = _QUANTIFIERS.get(char, (0, 0))
        if char == "{":
            low, high = self.braces(quantifier_start)
        if self.peek() == "?":
            self.take()  # lazy: the same strings match as with the greedy form
        if (following := self.peek()) is not None and following in "*+?{":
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
        if self.ecma:
            for prefix in sorted(_LOOKAROUNDS, key=len, reverse=True):
                if self.text.startswith(prefix, self.pos):
                    self.pos += len(prefix)
                    return self.lookaround(start, *_LOOKAROUNDS[prefix])
        if self.peek() == "?":
            if not self.text.startswith("?:", self.pos):
                rest = self.text[self.pos : self.pos + 3]
                for prefixes, reason in _GROUP_PREFIXES:
                    if rest.startswith(prefixes):
                        raise self.error(reason, start)
                raise self.error("inline flags and other '(?' groups are not in the subset", start)
            self.pos += 2
        inner = self.alternation()
        if self.peek() != ")":
            raise self.error("missing ')'", start)
        self.take()
        return inner

    def lookaround(self, start: int, behind: bool, negated: bool) -> Node:
        inner = self.alternation()
        if self.peek() != ")":
            raise self.error("missing ')'", start)
        self.take()
        if behind and _width(inner) is None:
            raise self.error("a lookbehind of variable length is not decided here", start)
        return Look(inner, behind, negated)

    def escape(self) -> Intervals:
        start = self.pos - 1
        if self.peek() is None:
            raise self.error("pattern ends with a backslash", start)
        char = self.take()
        if char in self.classes:
            return self.classes[char]
        if char in self.negated:
            return self.negated[char]
        code = self.single_escape(char, start, in_class=False)
        return ((code, code),)

    def single_escape(self, char: str, start: int, *, in_class: bool) -> int:
        if char in CONTROL_ESCAPES:
            return CONTROL_ESCAPES[char]
        if char in "xu":
            code = self.hex_digits(2 if char == "x" else 4, start)
            if code in _SURROGATES:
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
        """Read one member of a class: its set and, when it is one code point, that point."""
        start = self.pos
        char = self.take()
        if char == "[":
            raise self.error("'[' must be escaped inside a character class", start)
        if char != "\\":
            point = self.literal(char, start)
            return (point,), point[0]
        following = self.peek()
        if following is None:
            raise self.error("pattern ends with a backslash", start)
        if following in self.classes:
            return self.classes[self.take()], None
        if following in self.negated:
            raise self.error(f"\\{following} is not allowed inside a character class", start)
        code = self.single_escape(self.take(), start, in_class=True)
        return ((code, code),), code

    def char_class(self, start: int) -> Node:
        negated = self.peek() == "^"
        if negated:
            self.take()
        members: list[tuple[int, int]] = []
        first = True
        while (char := self.peek()) != "]" or first:
            if char is None:
                raise self.error("missing ']'", start)
            if char == "]":
                raise self.error("an empty character class is not in the subset", start)
            members.extend(self.class_item(first=first))
            first = False
        self.take()
        intervals = normalise_intervals(members)
        return CharSet(complement(intervals) if negated else intervals)

    def class_item(self, *, first: bool) -> Intervals:
        """Read one item of a class, a member or a range, and return its code points."""
        atom_start = self.pos
        if self.text.startswith(("&&", "~~", "||"), self.pos):
            raise self.error(
                "doubled '&', '~' or '|' in a class is reserved for set operations", atom_start
            )
        if self.peek() == "-" and not first and self.text[self.pos + 1 : self.pos + 2] != "]":
            raise self.error(
                "'-' must be first or last in a class, or escaped, unless it forms a range",
                atom_start,
            )
        atom, low = self.class_atom()
        if self.peek() != "-" or self.text[self.pos + 1 : self.pos + 2] in ("]", ""):
            return atom
        self.take()
        _, high = self.class_atom()
        if low is None or high is None:
            raise self.error("a range must be between two single characters", atom_start)
        if low > 0x7F or high > 0x7F:
            raise self.error("a range must be between two ASCII characters", atom_start)
        if high < low:
            raise self.error("range out of order", atom_start)
        return ((low, high),)


def _width(node: Node) -> int | None:
    """The number of code points every match of ``node`` has, or ``None`` when it varies."""
    match node:
        case CharSet():
            return 1
        case Start() | End() | Look():
            return 0
        case Seq(items):
            widths = [_width(item) for item in items]
            return None if None in widths else sum(w for w in widths if w is not None)
        case Alt(options):
            distinct = {_width(option) for option in options}
            return distinct.pop() if len(distinct) == 1 else None
        case Repeat(item, low, high):
            width = _width(item)
            if width is None or (high != low and width != 0):
                return None
            return width * low


def parse(pattern: str) -> Node:
    """Parse a pattern of the portable subset, or raise `PatternError`."""
    return _Parser(pattern).parse()


def problem(pattern: str) -> str | None:
    """Return ``None`` when the pattern is in the subset, otherwise why it is not."""
    try:
        parse(pattern)
    except PatternError as error:
        return str(error)
    return None


# --------------------------------------------------------------------------- translation


def _point(code: int) -> str:
    if code <= 0xFF:
        return f"\\x{code:02x}"
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    return f"\\U{code:08x}"


def _render_set(intervals: Intervals) -> str:
    if not intervals:  # pragma: no cover - the subset cannot write an empty class
        return "(?!)"
    parts = [
        _point(low) if low == high else f"{_point(low)}-{_point(high)}" for low, high in intervals
    ]
    return "[" + "".join(parts) + "]"


def _render(node: Node) -> str:
    match node:
        case CharSet(intervals):
            text = _render_set(intervals)
        case Start():
            text = "^"
        case End():
            text = "\\Z"
        case Seq(items):
            text = "".join(_render(item) for item in items)
        case Alt(options):
            text = "(?:" + "|".join(_render(option) for option in options) + ")"
        case Repeat(item, low, high):
            upper = "" if high is None else str(high)
            text = f"(?:{_render(item)}){{{low},{upper}}}"
        case Look(item, behind, negated):
            text = "(?" + ("<" if behind else "") + ("!" if negated else "=") + _render(item) + ")"
    return text


@lru_cache(maxsize=4096)
def to_python(pattern: str) -> str:
    """Return a pattern that `re.search` matches exactly as the profile defines.

    Raises `PatternError` when ``pattern`` is not in the portable subset.
    """
    return _render(parse(pattern))


@lru_cache(maxsize=4096)
def to_ecma_python(pattern: str) -> str:
    """Return a pattern that `re.search` matches exactly as ECMA-262 with the `u` flag does.

    Raises `PatternError` when ``pattern`` is outside what this module decides: the portable
    subset with lookaround, and `\\s` and `\\S` with their ECMA-262 meaning.
    """
    return _render(_Parser(pattern, ecma=True).parse())
