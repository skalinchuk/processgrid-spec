"""The index of the specification, docs/README.md, links every chapter and every schema.

The chapters and schemas are found on disk, not listed here, so that a new chapter or a
new schema without an entry in the index fails this test.
"""

import posixpath
import re
from pathlib import Path

from .conftest import REPOSITORY_ROOT

INDEX = REPOSITORY_ROOT / "docs" / "README.md"
LINK = re.compile(r"\]\(([^)\s]+)\)")
# Where the chapters are, and which of their files are chapters.
CHAPTERS = (
    ("docs", "**/*.md"),
    ("semantics", "**/*.md"),
    ("profiles", "**/*.md"),
    ("conformance", "*.md"),
    ("api", "*.md"),
)
# Where the schemas are: every file of schemas/, and the schema files of the formats.
SCHEMAS = (
    ("schemas", "**/*"),
    ("profiles", "**/*.schema.json"),
    ("conformance", "*.schema.json"),
    ("api", "*.openapi.yaml"),
)


def relative(path: Path) -> str:
    return path.relative_to(REPOSITORY_ROOT).as_posix()


def discovered() -> set[str]:
    """Return every chapter and every schema file of the repository."""
    found: set[str] = set()
    for directory, pattern in (*CHAPTERS, *SCHEMAS):
        found |= {
            relative(path)
            for path in (REPOSITORY_ROOT / directory).glob(pattern)
            if path.is_file() and "__pycache__" not in path.parts
        }
    return found - {relative(INDEX)}


def linked() -> set[str]:
    """Return the repository paths of the relative links of the index, without fragments."""
    targets: set[str] = set()
    for target in LINK.findall(INDEX.read_text(encoding="utf-8")):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        path = target.split("#", 1)[0]
        targets.add(posixpath.normpath(posixpath.join("docs", path)))
    return targets


def test_the_index_finds_chapters_and_schemas_to_check() -> None:
    found = discovered()
    assert "docs/manifests/process.md" in found
    assert "semantics/steps/human.md" in found
    assert "schemas/process.schema.json" in found
    assert "conformance/case.schema.json" in found


def test_every_chapter_and_every_schema_is_linked_from_the_index() -> None:
    missing = sorted(discovered() - linked())
    assert missing == [], f"docs/README.md does not link: {missing}"


def test_every_relative_link_of_the_index_resolves() -> None:
    broken = sorted(path for path in linked() if not (REPOSITORY_ROOT / path).exists())
    assert broken == []
