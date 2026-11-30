"""Canonical form of JSON and YAML files: checking and rewriting.

The rules are documented for contributors in ``tools/README.md``.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from pgspec.config import DATA_SUFFIXES, LOCKFILE_NAME, YAML_SUFFIXES
from pgspec.documents import (
    DocumentError,
    JsonNumber,
    JsonObject,
    JsonValue,
    RawJson,
    compose_yaml,
    mapping_items,
    nodes_to_value,
    parse_json,
    raw_to_value,
    read_text,
)
from pgspec.findings import Code, Finding

_INDENT = 2
_LOCKFILE = re.compile(r"(^|[-._])lock\.(json|ya?ml)$")


def is_yaml(path: str) -> bool:
    """Tell whether ``path`` is a YAML file: by its suffix, or the lockfile of a package."""
    return path.endswith(YAML_SUFFIXES) or path.rsplit("/", 1)[-1] == LOCKFILE_NAME


def is_data(path: str) -> bool:
    """Tell whether ``path`` is a JSON or YAML file, which has a canonical form."""
    return path.endswith(DATA_SUFFIXES) or is_yaml(path)


def is_exempt(path: str) -> bool:
    """Tell whether ``path`` only has to parse: lockfiles and files under ``.github/``."""
    return path.startswith(".github/") or _LOCKFILE.search(path.rsplit("/", 1)[-1]) is not None


# --------------------------------------------------------------------------- JSON


def _dump(raw: RawJson, depth: int) -> str:
    if isinstance(raw, JsonNumber):
        return str(raw)
    pad = " " * (_INDENT * (depth + 1))
    end = "\n" + " " * (_INDENT * depth)
    if isinstance(raw, JsonObject):
        if not raw.members:
            return "{}"
        members = (
            f"{pad}{json.dumps(key, ensure_ascii=False)}: {_dump(member, depth + 1)}"
            for key, member in raw.members
        )
        return "{\n" + ",\n".join(members) + end + "}"
    if isinstance(raw, list):
        if not raw:
            return "[]"
        return "[\n" + ",\n".join(pad + _dump(item, depth + 1) for item in raw) + end + "]"
    return json.dumps(raw, ensure_ascii=False)


def canonical_json(text: str) -> str:
    """Return ``text`` in canonical form; raise ``DocumentError`` if it is not JSON data."""
    raw = parse_json(text)
    raw_to_value(raw)
    try:
        return _dump(raw, 0) + "\n"
    except RecursionError as error:
        raise DocumentError(Code.JSON_SYNTAX, "invalid JSON: nested too deeply") from error


def _first_difference(actual: str, expected: str) -> int:
    actual_lines = actual.split("\n")
    expected_lines = expected.split("\n")
    for number, (left, right) in enumerate(zip(actual_lines, expected_lines, strict=False), 1):
        if left != right:
            return number
    return min(len(actual_lines), len(expected_lines))


# --------------------------------------------------------------------------- YAML


@dataclass(frozen=True)
class _Problem:
    code: Code
    line: int
    message: str
    fixable: bool


def _lexical_problems(text: str) -> list[_Problem]:
    problems: list[_Problem] = []
    if text.startswith("﻿"):
        problems.append(_Problem(Code.LINE_ENDING, 1, "starts with a byte order mark", True))
    lines = text.split("\n")
    for number, line in enumerate(lines, 1):
        if "\r" in line:
            problems.append(_Problem(Code.LINE_ENDING, number, "carriage return", True))
        if "\t" in line:
            problems.append(_Problem(Code.TAB_CHARACTER, number, "tab character", False))
        if line.rstrip("\r") != line.rstrip("\r").rstrip(" \t"):
            problems.append(_Problem(Code.TRAILING_WHITESPACE, number, "trailing whitespace", True))
    if text and not text.endswith("\n"):
        problems.append(_Problem(Code.FINAL_NEWLINE, len(lines), "no newline at end of file", True))
    elif text.endswith("\n\n") or text == "\n":
        problems.append(
            _Problem(Code.FINAL_NEWLINE, len(lines) - 1, "blank line at end of file", True)
        )
    return problems


def _is_block_collection(node: yaml.Node) -> bool:
    return isinstance(node, yaml.CollectionNode) and not node.flow_style


def _block_position(node: yaml.Node, lines: list[str]) -> tuple[int, int]:
    """Return the 0-based line and column where the content of a block collection starts.

    The start mark of a node points at its anchor or tag when it has one, so the position
    is taken from the first key of a mapping and from the first dash of a sequence.
    """
    line, column = node.start_mark.line, node.start_mark.column
    if isinstance(node, yaml.MappingNode):
        for key, _ in mapping_items(node):
            return key.start_mark.line, key.start_mark.column
    while line < len(lines) and not lines[line][column:].startswith("-"):
        line += 1
        if line < len(lines):
            column = len(lines[line]) - len(lines[line].lstrip(" "))
    return line, column


def _indentation_problems(node: yaml.Node, lines: list[str], seen: set[int]) -> list[_Problem]:
    if not _is_block_collection(node) or id(node) in seen:
        return []
    seen.add(id(node))
    children: list[yaml.Node] = (
        list(node.value)
        if isinstance(node, yaml.SequenceNode)
        else [value for _, value in mapping_items(node)]
    )
    problems: list[_Problem] = []
    expected = _block_position(node, lines)[1] + _INDENT
    for child in children:
        if _is_block_collection(child) and id(child) not in seen:
            line, column = _block_position(child, lines)
            if column != expected:
                message = (
                    f"nested block is indented to column {column + 1}, "
                    f"expected column {expected + 1}"
                )
                problems.append(_Problem(Code.INDENTATION, line + 1, message, False))
        problems.extend(_indentation_problems(child, lines, seen))
    return problems


def _yaml_value(text: str) -> tuple[list[yaml.Node], list[JsonValue]]:
    documents = compose_yaml(text)
    return documents, [nodes_to_value([document]) for document in documents]


def _yaml_problems(text: str) -> list[_Problem]:
    """Return the canonical-form problems of YAML ``text``; raise if it does not parse."""
    documents, _ = _yaml_value(text)
    problems = _lexical_problems(text)
    seen: set[int] = set()
    lines = text.removeprefix("\ufeff").split("\n")
    try:
        for document in documents:
            problems.extend(_indentation_problems(document, lines, seen))
    except RecursionError as error:
        raise DocumentError(Code.YAML_SYNTAX, "invalid YAML: nested too deeply") from error
    return problems


def _fix_yaml(text: str) -> str:
    """Return ``text`` with whitespace-level problems fixed.

    Only line ends are touched, so comments and layout stay as written. If that would
    change the data (trailing spaces inside a block scalar), ``text`` is returned as is.
    """
    lines = [line.rstrip(" \t\r") for line in text.removeprefix("﻿").split("\n")]
    body = "\n".join(lines).rstrip("\n")
    fixed = body + "\n" if body else ""
    try:
        unchanged = _yaml_value(fixed)[1] == _yaml_value(text)[1]
    except DocumentError:
        return text
    return fixed if unchanged else text


# --------------------------------------------------------------------------- files


def check_file(root: Path, path: str) -> list[Finding]:
    """Return the parse and canonical-form findings of one JSON or YAML file."""
    try:
        text = read_text(root / path)
        if is_yaml(path):
            problems = _yaml_problems(text)
            if is_exempt(path):
                return []
            return [Finding(path, p.code, p.message, line=p.line) for p in problems]
        expected = canonical_json(text)
    except DocumentError as error:
        return [error.finding(path)]
    if text == expected or is_exempt(path):
        return []
    line = _first_difference(text, expected)
    message = "not in canonical JSON form; `pgspec fmt` rewrites it"
    return [Finding(path, Code.JSON_NOT_CANONICAL, message, line=line)]


def format_file(root: Path, path: str) -> bool:
    """Rewrite one file into canonical form where possible; return whether it changed.

    Exempt files and files that do not parse are left alone. YAML gets whitespace-level
    fixes only; indentation and tab findings need a manual edit.
    """
    if is_exempt(path):
        return False
    try:
        text = read_text(root / path)
        if is_yaml(path):
            fixable = any(problem.fixable for problem in _yaml_problems(text))
            rewritten = _fix_yaml(text) if fixable else text
        else:
            rewritten = canonical_json(text)
    except DocumentError:
        return False
    if rewritten == text:
        return False
    (root / path).write_bytes(rewritten.encode("utf-8"))
    return True
