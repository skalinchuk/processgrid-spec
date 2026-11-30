"""Extracting the files a model returned from the text of its answer.

The model answers with one fenced block per file; the opening fence carries ``path=<path>`` in
its info string. Anything outside such blocks is ignored. A block without a path, a path that
leaves the package (absolute, or with a ``..`` segment) and a block that is never closed are
not files; they are listed in ``ignored`` so a recording shows why.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OPENING = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})(?P<info>[^`]*)$")
PATH = re.compile(r"""(?:^|\s)path=(?:"(?P<dq>[^"]+)"|'(?P<sq>[^']+)'|(?P<bare>\S+))""")


@dataclass(frozen=True)
class Extraction:
    """The files of an answer, by package-relative path, and the blocks that were not files."""

    files: dict[str, str]
    ignored: tuple[str, ...]


def normalise_path(path: str) -> str | None:
    """The package-relative form of ``path``, or ``None`` when it leaves the package."""
    cleaned = path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        return None
    segments = [s for s in cleaned.split("/") if s not in ("", ".")]
    if not segments or ".." in segments:
        return None
    return "/".join(segments)


def _closes(line: str, fence: str) -> bool:
    stripped = line.strip()
    return (
        len(line) - len(line.lstrip(" ")) <= 3
        and len(stripped) >= len(fence)
        and set(stripped) == {fence[0]}
    )


def extract_files(text: str) -> Extraction:
    """The files of an answer. When a path occurs twice, the later block wins."""
    files: dict[str, str] = {}
    ignored: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        opening = OPENING.match(lines[index])
        index += 1
        if opening is None:
            continue
        fence = opening.group("fence")
        body: list[str] = []
        closed = False
        while index < len(lines):
            line = lines[index]
            index += 1
            if _closes(line, fence):
                closed = True
                break
            body.append(line)
        info = opening.group("info").strip()
        found = PATH.search(info)
        if found is None:
            ignored.append(f"block without a path: {info!r}")
            continue
        raw_path = found.group("dq") or found.group("sq") or found.group("bare") or ""
        path = normalise_path(raw_path)
        if path is None:
            ignored.append(f"path outside the package: {raw_path!r}")
        elif not closed:
            ignored.append(f"block of {path} is not closed")
        else:
            files[path] = "\n".join(body) + "\n" if body else ""
    return Extraction(files, tuple(ignored))
