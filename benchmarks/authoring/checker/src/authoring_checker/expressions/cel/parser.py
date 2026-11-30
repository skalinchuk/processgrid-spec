"""Lexer and recursive-descent parser of the restricted CEL profile.

`parse` returns a syntax tree and the diagnostics of the mistakes it recovered from, or raises
`ParseError` with the one diagnostic that stopped it. Mistakes carried over from JavaScript are
recognised here when they are visible in the tokens; the checker recognises the rest.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from authoring_checker.expressions.cel.nodes import (
    Binary,
    Call,
    Coalesce,
    Cond,
    Ident,
    Index,
    ListLit,
    Literal,
    MapLit,
    Node,
    Select,
    Unary,
)
from authoring_checker.expressions.common.diagnostics import Diagnostic, diagnostic, js, splice

MAX_LENGTH = 4096
MAX_DEPTH = 32
INT_MAX = 2**63 - 1

KEYWORDS = frozenset({"true", "false", "null", "in"})
RESERVED = frozenset(
    {
        "as",
        "break",
        "const",
        "continue",
        "else",
        "for",
        "function",
        "if",
        "import",
        "let",
        "loop",
        "package",
        "namespace",
        "return",
        "var",
        "void",
        "while",
    }
)

# Longest first, so that `===` is not read as `==` followed by `=`.
_PUNCTUATION = (
    "===",
    "!==",
    "==",
    "!=",
    "<=",
    ">=",
    "&&",
    "||",
    "?.",
    "??",
    "=>",
    "<",
    ">",
    "!",
    "+",
    "-",
    "*",
    "/",
    "%",
    "?",
    ":",
    ".",
    ",",
    "(",
    ")",
    "[",
    "]",
    "{",
    "}",
    "=",
    "&",
    "|",
    "`",
)

_NUMBER = re.compile(r"(\d*\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)|(\d+)")
_IDENT = re.compile(r"[_a-zA-Z][_a-zA-Z0-9]*")
_ESCAPES = {"\\": "\\", "'": "'", '"': '"', "n": "\n", "r": "\r", "t": "\t"}

# Operators of other languages, with the CEL operator that replaces them.
_OPERATOR_MISTAKES = {
    "===": ("PGX101", "==", "'===' is not an operator of CEL; equality is written '=='."),
    "!==": ("PGX102", "!=", "'!==' is not an operator of CEL; inequality is written '!='."),
    "=": ("PGX109", "==", "A single '=' is not a comparison; equality is written '=='."),
    "&": ("PGX110", "&&", "'&' is not an operator of CEL; logical and is written '&&'."),
    "|": ("PGX110", "||", "'|' is not an operator of CEL; logical or is written '||'."),
    "and": ("PGX110", "&&", "'and' is not an operator of CEL; logical and is written '&&'."),
    "or": ("PGX110", "||", "'or' is not an operator of CEL; logical or is written '||'."),
}
_RELATIONS = frozenset({"<", "<=", ">", ">=", "==", "!=", "in"})


@dataclass(frozen=True)
class Token:
    """A token: its kind, its text, its value for literals, and its span."""

    kind: str  # "ident", "int", "double", "string", "punct", "end"
    text: str
    value: int | float | str | None
    start: int
    end: int


class ParseError(Exception):
    """A syntax error the parser cannot recover from."""

    def __init__(self, found: Diagnostic) -> None:
        super().__init__(found.message)
        self.diagnostic = found


@dataclass(frozen=True)
class Parsed:
    """A syntax tree, with the diagnostics of the mistakes the parser recovered from."""

    node: Node
    diagnostics: tuple[Diagnostic, ...]


def tokenize(text: str) -> list[Token]:
    """Split an expression into tokens."""
    tokens: list[Token] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char in " \t\r\n":
            i += 1
            continue
        if text.startswith("//", i):
            raise ParseError(
                diagnostic(
                    "PGX006",
                    "Comments are not part of the profile; a manifest is YAML and has its own.",
                    (i, len(text)),
                    actual="comment",
                )
            )
        if char in "'\"" or (char in "rRbB" and i + 1 < len(text) and text[i + 1] in "'\""):
            token = _string(text, i)
            tokens.append(token)
            i = token.end
            continue
        number = _NUMBER.match(text, i)
        if number is not None:
            end = number.end()
            if text.startswith(("0x", "0X"), i) or (end < len(text) and text[end] in "uU"):
                raise ParseError(
                    diagnostic(
                        "PGX006",
                        "Hexadecimal and unsigned integer literals are not part of the profile.",
                        (i, end + 1),
                        actual=text[i : end + 1],
                    )
                )
            if number.group(1) is not None:
                tokens.append(Token("double", number.group(0), float(number.group(0)), i, end))
            else:
                tokens.append(Token("int", number.group(0), int(number.group(0)), i, end))
            i = end
            continue
        ident = _IDENT.match(text, i)
        if ident is not None:
            tokens.append(Token("ident", ident.group(0), None, i, ident.end()))
            i = ident.end()
            continue
        for punct in _PUNCTUATION:
            if text.startswith(punct, i):
                # `?.5` is a conditional followed by a double, not optional chaining.
                if punct == "?." and i + 2 < len(text) and text[i + 2].isdigit():
                    continue
                tokens.append(Token("punct", punct, None, i, i + len(punct)))
                i += len(punct)
                break
        else:
            raise ParseError(
                diagnostic(
                    "PGX001",
                    f"The character {char!r} is not part of the language.",
                    (i, i + 1),
                    actual=char,
                )
            )
    tokens.append(Token("end", "", None, len(text), len(text)))
    return tokens


def _string(text: str, start: int) -> Token:
    i = start
    raw = False
    if text[i] in "bB":
        raise ParseError(
            diagnostic(
                "PGX006",
                "Bytes literals are not part of the profile.",
                (i, i + 1),
                actual="bytes",
            )
        )
    if text[i] in "rR":
        raw = True
        i += 1
    quote = text[i]
    if text.startswith(quote * 3, i):
        raise ParseError(
            diagnostic(
                "PGX006",
                "Triple-quoted strings are not part of the profile.",
                (start, i + 3),
                actual="triple-quoted string",
            )
        )
    i += 1
    chars: list[str] = []
    while i < len(text):
        char = text[i]
        if char == quote:
            return Token("string", text[start : i + 1], "".join(chars), start, i + 1)
        if char in "\r\n":
            break
        if char == "\\" and not raw:
            escape = text[i + 1 : i + 2]
            if escape in _ESCAPES:
                chars.append(_ESCAPES[escape])
                i += 2
                continue
            if escape == "u" and re.fullmatch(r"[0-9a-fA-F]{4}", text[i + 2 : i + 6]):
                point = int(text[i + 2 : i + 6], 16)
                if not 0xD800 <= point <= 0xDFFF:
                    chars.append(chr(point))
                    i += 6
                    continue
            raise ParseError(
                diagnostic(
                    "PGX008",
                    f"The escape '\\{escape}' is not allowed in a string.",
                    (i, i + 2),
                    actual="\\" + escape,
                    fix="Use one of \\\\, \\', \\\", \\n, \\r, \\t or \\uXXXX.",
                )
            )
        chars.append(char)
        i += 1
    raise ParseError(
        diagnostic(
            "PGX002",
            "The string literal is not terminated.",
            (start, i),
            fix=f"Close the string with {quote}.",
        )
    )


def parse(text: str) -> Parsed:
    """Parse an expression of the profile."""
    if len(text) > MAX_LENGTH:
        raise ParseError(
            diagnostic(
                "PGX005",
                f"The expression is longer than {MAX_LENGTH} characters.",
                (0, len(text)),
                expected=MAX_LENGTH,
                actual=len(text),
            )
        )
    if "`" in text:
        start = text.index("`")
        raise ParseError(
            diagnostic(
                "PGX107",
                "Backtick template literals do not exist in CEL.",
                (start, start + 1),
                fix=(
                    "Write the text in the manifest string around ${ ... }, "
                    "or concatenate strings with '+'."
                ),
            )
        )
    parser = _Parser(text, tokenize(text))
    node = parser.expr()
    if parser.peek().kind != "end":
        token = parser.peek()
        raise parser.unexpected(token, ["end of expression"])
    return Parsed(node, tuple(parser.recovered))


class _Parser:
    def __init__(self, text: str, tokens: list[Token]) -> None:
        self.text = text
        self.tokens = tokens
        self.pos = 0
        self.depth = 0
        self.recovered: list[Diagnostic] = []

    # Token helpers.

    def peek(self, ahead: int = 0) -> Token:
        return self.tokens[min(self.pos + ahead, len(self.tokens) - 1)]

    def next(self) -> Token:
        token = self.peek()
        self.pos += 1
        return token

    def at(self, *texts: str) -> bool:
        token = self.peek()
        return token.kind in ("punct", "ident") and token.text in texts

    def expect(self, text: str) -> Token:
        token = self.peek()
        if token.kind == "punct" and token.text == text:
            return self.next()
        raise self.unexpected(token, [text])

    def unexpected(self, token: Token, allowed: list[str]) -> ParseError:
        if token.kind == "end":
            return ParseError(
                diagnostic(
                    "PGX003",
                    f"The expression ends where {' or '.join(repr(a) for a in allowed)} is needed.",
                    (token.start, token.end),
                    expected=js(allowed),
                )
            )
        mistake = self._token_mistake(token)
        if mistake is not None:
            return ParseError(mistake)
        return ParseError(
            diagnostic(
                "PGX001",
                f"Unexpected {token.text!r}; expected {' or '.join(repr(a) for a in allowed)}.",
                (token.start, token.end),
                expected=js(allowed),
                actual=token.text,
            )
        )

    def _token_mistake(self, token: Token) -> Diagnostic | None:
        if token.text == "?.":
            return diagnostic(
                "PGX103",
                "Optional chaining '?.' does not exist in CEL; test presence with has().",
                (token.start, token.end),
                fix="Write has(a.b) ? a.b.c : <default> instead of a.b?.c.",
            )
        if token.text == "=>":
            return diagnostic(
                "PGX106",
                "Arrow functions do not exist in CEL; a macro takes the variable as its first "
                "argument.",
                (token.start, token.end),
                fix="Write list.filter(x, <predicate>) instead of list.filter(x => <predicate>).",
            )
        return None

    def recover(self, token: Token, code: str, message: str, new: str) -> None:
        """Record a mistake in an operator and continue as if `new` had been written."""
        self.recovered.append(
            diagnostic(
                code,
                message,
                (token.start, token.end),
                actual=token.text,
                expected=new,
                fix=f"Replace '{token.text}' with '{new}'.",
                replacement=splice(self.text, token.start, token.end, new),
            )
        )

    def enter(self, token: Token) -> None:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ParseError(
                diagnostic(
                    "PGX005",
                    f"The expression is nested more than {MAX_DEPTH} deep.",
                    (token.start, token.end),
                    expected=MAX_DEPTH,
                    actual=self.depth,
                )
            )

    def leave(self) -> None:
        self.depth -= 1

    # Grammar.

    def expr(self) -> Node:
        self.enter(self.peek())
        cond = self.conditional_or()
        if self.at("??"):
            token = self.next()
            right = self.expr()
            node: Node = Coalesce(cond, right, token.start, cond.start, right.end)
            self.leave()
            return node
        if self.at("?"):
            self.next()
            then = self.conditional_or()
            self.expect(":")
            otherwise = self.expr()
            self.leave()
            return Cond(cond, then, otherwise, cond.start, otherwise.end)
        self.leave()
        return cond

    def conditional_or(self) -> Node:
        left = self.conditional_and()
        while True:
            token = self.peek()
            if self.at("||"):
                self.next()
            elif self.at("|", "or"):
                code, new, message = _OPERATOR_MISTAKES[token.text]
                self.next()
                self.recover(token, code, message, new)
            else:
                return left
            right = self.conditional_and()
            left = Binary("||", left, right, token.start, left.start, right.end)

    def conditional_and(self) -> Node:
        left = self.relation()
        while True:
            token = self.peek()
            if self.at("&&"):
                self.next()
            elif self.at("&", "and"):
                code, new, message = _OPERATOR_MISTAKES[token.text]
                self.next()
                self.recover(token, code, message, new)
            else:
                return left
            right = self.relation()
            left = Binary("&&", left, right, token.start, left.start, right.end)

    def _relop(self) -> str | None:
        token = self.peek()
        if token.kind == "punct" and token.text in _RELATIONS:
            self.next()
            return token.text
        if token.kind == "ident" and token.text == "in":
            self.next()
            return "in"
        if token.kind == "punct" and token.text in ("===", "!==", "="):
            code, new, message = _OPERATOR_MISTAKES[token.text]
            self.next()
            self.recover(token, code, message, new)
            return new
        return None

    def relation(self) -> Node:
        left = self.addition()
        op_token = self.peek()
        op = self._relop()
        if op is None:
            return left
        right = self.addition()
        node: Node = Binary(op, left, right, op_token.start, left.start, right.end)
        second = self.peek()
        op2 = self._relop()
        if op2 is not None:
            third = self.addition()
            self.recovered.append(
                diagnostic(
                    "PGX116",
                    "Comparisons do not chain; combine them with '&&'.",
                    (left.start, third.end),
                    fix=(
                        f"Write {self.text[left.start : right.end].strip()} && "
                        f"{self.text[right.start : right.end].strip()} {op2} "
                        f"{self.text[third.start : third.end].strip()}."
                    ),
                    replacement=splice(
                        self.text,
                        second.start,
                        second.end,
                        f"&& {self.text[right.start : right.end].strip()} {op2}",
                    ),
                )
            )
            node = Binary(
                "&&",
                node,
                Binary(op2, right, third, second.start, right.start, third.end),
                second.start,
                left.start,
                third.end,
            )
        return node

    def addition(self) -> Node:
        left = self.multiplication()
        while self.at("+", "-"):
            token = self.next()
            right = self.multiplication()
            left = Binary(token.text, left, right, token.start, left.start, right.end)
        return left

    def multiplication(self) -> Node:
        left = self.unary()
        while self.at("*", "/", "%"):
            token = self.next()
            right = self.unary()
            left = Binary(token.text, left, right, token.start, left.start, right.end)
        return left

    def unary(self) -> Node:
        token = self.peek()
        if self.at("!"):
            self.next()
            self.enter(token)
            operand = self.unary()
            self.leave()
            return Unary("!", operand, token.start, operand.end)
        if token.kind == "ident" and token.text == "not" and self._starts_operand(self.peek(1)):
            self.next()
            self.recover(
                token,
                "PGX110",
                "'not' is not an operator of CEL; logical not is written '!'.",
                "!",
            )
            operand = self.unary()
            return Unary("!", operand, token.start, operand.end)
        if token.kind == "ident" and token.text == "typeof" and self._starts_operand(self.peek(1)):
            raise ParseError(
                diagnostic(
                    "PGX118",
                    "'typeof' does not exist in CEL; types are checked before the expression runs.",
                    (token.start, token.end),
                    fix="Remove the test of the type: the checker already knows every type.",
                )
            )
        if self.at("-"):
            self.next()
            self.enter(token)
            operand = self.unary()
            self.leave()
            if (
                isinstance(operand, Literal)
                and type(operand.value) is int
                and operand.value == INT_MAX + 1
            ):
                return Literal(-operand.value, token.start, operand.end)
            return Unary("-", operand, token.start, operand.end)
        return self.member()

    @staticmethod
    def _starts_operand(token: Token) -> bool:
        if token.kind in ("ident", "int", "double", "string"):
            return token.text not in ("in",)
        return token.kind == "punct" and token.text in ("(", "[", "{", "!", "-")

    def member(self) -> Node:
        node = self.primary()
        while True:
            if self.at("."):
                self.next()
                name = self.peek()
                if name.kind != "ident":
                    raise self.unexpected(name, ["field name"])
                if name.text in KEYWORDS:
                    raise ParseError(
                        diagnostic(
                            "PGX004",
                            f"'{name.text}' is a keyword and cannot be a field name.",
                            (name.start, name.end),
                            actual=name.text,
                            fix=f"Select the field with an index: ['{name.text}'].",
                        )
                    )
                self.next()
                if self.at("("):
                    self.enter(name)
                    args, end = self.arguments()
                    self.leave()
                    node = Call(node, name.text, args, name.start, node.start, end)
                else:
                    node = Select(node, name.text, name.start, node.start, name.end)
            elif self.at("["):
                token = self.next()
                self.enter(token)
                index = self.expr()
                self.leave()
                close = self.expect("]")
                node = Index(node, index, node.start, close.end)
            elif self.at("?."):
                raise self.unexpected(self.peek(), [])
            else:
                return node

    def arguments(self) -> tuple[tuple[Node, ...], int]:
        self.expect("(")
        args: list[Node] = []
        if self.at(")"):
            return (), self.next().end
        while True:
            arrow = self._arrow_variable()
            if arrow is not None:
                # `x => body`: reported, and read as the two arguments `x, body`.
                args.append(arrow)
                continue
            args.append(self.expr())
            if self.at(","):
                self.next()
                continue
            return tuple(args), self.expect(")").end

    def _arrow_variable(self) -> Node | None:
        first, second = self.peek(), self.peek(1)
        if not (first.kind == "ident" and second.kind == "punct" and second.text == "=>"):
            return None
        self.next()
        self.next()
        self.recovered.append(
            diagnostic(
                "PGX106",
                "Arrow functions do not exist in CEL; a macro takes the variable as its "
                "first argument.",
                (second.start, second.end),
                fix=f"Write {first.text}, <predicate> instead of {first.text} => <predicate>.",
                replacement=splice(self.text, first.end, second.end, ","),
            )
        )
        return Ident(first.text, first.start, first.end)

    def primary(self) -> Node:
        token = self.peek()
        if token.kind == "int":
            self.next()
            assert isinstance(token.value, int)
            if token.value > INT_MAX + 1 or (
                token.value == INT_MAX + 1 and not self._after_minus(token)
            ):
                raise ParseError(
                    diagnostic(
                        "PGX009",
                        "The integer literal is outside the range of int.",
                        (token.start, token.end),
                        actual=token.text,
                    )
                )
            return Literal(token.value, token.start, token.end)
        if token.kind == "double":
            self.next()
            return Literal(token.value, token.start, token.end)
        if token.kind == "string":
            self.next()
            return Literal(token.value, token.start, token.end)
        if token.kind == "ident":
            self.next()
            if token.text in ("true", "false"):
                return Literal(token.text == "true", token.start, token.end)
            if token.text == "null":
                return Literal(None, token.start, token.end)
            if token.text in RESERVED or token.text == "in":
                raise ParseError(
                    diagnostic(
                        "PGX004",
                        f"'{token.text}' is a reserved word and cannot be used as a name.",
                        (token.start, token.end),
                        actual=token.text,
                    )
                )
            if self.at("{"):
                raise ParseError(
                    diagnostic(
                        "PGX006",
                        "Message construction 'Name{...}' is not part of the profile.",
                        (token.start, self.peek().end),
                        actual="message construction",
                        fix="Build an object with a map literal: {'field': value}.",
                    )
                )
            if self.at("("):
                self.enter(token)
                args, end = self.arguments()
                self.leave()
                return Call(None, token.text, args, token.start, token.start, end)
            return Ident(token.text, token.start, token.end)
        if token.kind == "punct":
            if token.text == "(":
                self.next()
                node = self.expr()
                self.expect(")")
                return node
            if token.text == "[":
                return self.list_literal()
            if token.text == "{":
                return self.map_literal()
            if token.text == "." and self.peek(1).kind == "ident":
                raise ParseError(
                    diagnostic(
                        "PGX006",
                        "Names with a leading '.' are not part of the profile.",
                        (token.start, self.peek(1).end),
                        actual="leading dot",
                    )
                )
        raise self.unexpected(token, ["an operand"])

    def _after_minus(self, token: Token) -> bool:
        index = self.tokens.index(token)
        return index > 0 and self.tokens[index - 1].text == "-"

    def list_literal(self) -> Node:
        open_ = self.next()
        self.enter(open_)
        items: list[Node] = []
        while not self.at("]"):
            items.append(self.expr())
            if not self.at(","):
                break
            self.next()
        close = self.expect("]")
        self.leave()
        return ListLit(tuple(items), open_.start, close.end)

    def map_literal(self) -> Node:
        open_ = self.next()
        self.enter(open_)
        entries: list[tuple[Node, Node]] = []
        while not self.at("}"):
            key = self.expr()
            self.expect(":")
            entries.append((key, self.expr()))
            if not self.at(","):
                break
            self.next()
        close = self.expect("}")
        self.leave()
        return MapLit(tuple(entries), open_.start, close.end)
