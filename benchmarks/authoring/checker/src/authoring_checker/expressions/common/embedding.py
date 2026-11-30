"""The `${ ... }` embedding of expressions in manifest strings, independent of the language.

A manifest string is a whole value (exactly one `${ ... }` and nothing else), a template (text
with embedded expressions) or a literal (no `${`). `$${` stands for the text `${`.
"""

from __future__ import annotations

from dataclasses import dataclass

from authoring_checker.expressions.common.diagnostics import Diagnostic, diagnostic


@dataclass(frozen=True)
class Text:
    """Literal text of a template."""

    text: str


@dataclass(frozen=True)
class Embedded:
    """One embedded expression: its text and the offset of that text in the manifest string."""

    expression: str
    offset: int


@dataclass(frozen=True)
class Split:
    """A manifest string split into its parts."""

    parts: tuple[Text | Embedded, ...]
    whole: bool

    @property
    def is_literal(self) -> bool:
        """Whether the string holds no expression at all."""
        return all(isinstance(part, Text) for part in self.parts)


class EmbeddingError(Exception):
    """A manifest string whose `${ ... }` cannot be split."""

    def __init__(self, found: Diagnostic) -> None:
        super().__init__(found.message)
        self.diagnostic = found


def split(value: str) -> Split:
    """Split a manifest string into text and embedded expressions."""
    parts: list[Text | Embedded] = []
    text: list[str] = []
    i = 0
    while i < len(value):
        if value.startswith("$${", i):
            text.append("${")
            i += 3
            continue
        if value.startswith("${", i):
            end = _closing_brace(value, i + 2)
            if end is None:
                raise EmbeddingError(
                    diagnostic(
                        "PGX007",
                        "The '${' has no closing '}'.",
                        (i, len(value)),
                        fix="Close the expression with '}'.",
                    )
                )
            inner = value[i + 2 : end]
            if not inner.strip():
                raise EmbeddingError(
                    diagnostic("PGX007", "The '${ }' holds no expression.", (i, end + 1))
                )
            if text:
                parts.append(Text("".join(text)))
                text = []
            parts.append(Embedded(inner, i + 2))
            i = end + 1
            continue
        text.append(value[i])
        i += 1
    if text:
        parts.append(Text("".join(text)))
    whole = (
        len(parts) == 1
        and isinstance(parts[0], Embedded)
        and value.startswith("${")
        and value.endswith("}")
    )
    return Split(tuple(parts), whole)


def _closing_brace(value: str, start: int) -> int | None:
    """Return the index of the `}` that ends an expression beginning at `start`."""
    depth = 0
    quote: str | None = None
    i = start
    while i < len(value):
        char = value[i]
        if quote is not None:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                return i
            depth -= 1
        i += 1
    return None


def with_placeholder(value: str, part: Embedded) -> str:
    """Return the manifest string with the expression of `part` replaced by a NUL placeholder."""
    return value[: part.offset] + "\x00" + value[part.offset + len(part.expression) :]
