"""The registry of diagnostic codes against the chapters that define the codes.

`schemas/common/diagnostic-codes.json` lists every code. These tests keep it and the
chapters together: every code is unique and well-formed, is defined where the registry
says, and every code that the repository mentions outside its spikes and the tests of
the checker is in the registry.
"""

import json
import re
from pathlib import Path
from typing import cast

from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import load_document
from pgspec.repo import list_files
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

REGISTRY = "schemas/common/diagnostic-codes.json"
REGISTRY_SCHEMA = "schemas/common/diagnostic-codes.schema.json"
SCHEMA_TABLE = "schemas/common/schema-diagnostics.json"
CHECKER_CHAPTER = "tools/README.md"
VALIDATION_CHAPTER = "docs/validation.md"
EXPRESSION_PROFILE = "profiles/expression-cel.md"
API_CHAPTER = "api/README.md"

CODE = re.compile(r"\bPG[A-Z][0-9]{3}\b")
# The area Z holds synthetic codes that are never defined ("Codes" in docs/conventions.md).
SYNTHETIC_AREA = "Z"
# Where codes are mentioned without being defined or used as the specification's codes:
# the spikes keep the evidence of their own time, and the tests of the checker invent
# codes to show that malformed ones are rejected.
NOT_SCANNED = ("spikes/", "tools/tests/")
SCANNED_SUFFIXES = {".md", ".json", ".yaml", ".yml", ".py"}

# A row of the catalogue: | <a id="pgv001"></a>`PGV001` | error | ...
CATALOGUE_ROW = re.compile(
    r'^\| <a id="(pgv[0-9]{3})"></a>`(PGV[0-9]{3})` \| (error|warning) \|', re.M
)
CHECKER_ROW = re.compile(r"^\| `(PG[TDFMECO][0-9]{3})` \| ", re.M)
HEADING = re.compile(r"^#{1,6} (.+)$", re.M)
ANCHOR = re.compile(r'<a id="([a-z0-9-]+)"></a>')


def registry() -> dict[str, dict[str, str]]:
    document = cast("dict[str, dict[str, dict[str, str]]]", json.loads(text(REGISTRY)))
    return document["codes"]


def areas() -> dict[str, dict[str, str]]:
    document = cast("dict[str, dict[str, dict[str, str]]]", json.loads(text(REGISTRY)))
    return document["areas"]


def text(path: str) -> str:
    return (REPOSITORY_ROOT / path).read_text(encoding="utf-8")


def slug(heading: str) -> str:
    """The anchor a Markdown renderer gives a heading: lower case, punctuation dropped."""
    lowered = heading.strip().lower().replace("`", "")
    kept = re.sub(r"[^\w\- ]", "", lowered)
    return kept.replace(" ", "-")


def anchors(path: str) -> set[str]:
    content = text(path)
    return {slug(h) for h in HEADING.findall(content)} | set(ANCHOR.findall(content))


def test_registry_is_valid_under_its_schema(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    schemas, table = repository_schemas, repository_table
    document = load_document(REPOSITORY_ROOT / REGISTRY)
    assert schemas.diagnose(REGISTRY_SCHEMA, document, table) == []


def test_every_code_is_listed_once() -> None:
    # load_document rejects a duplicate key, so each code is a key once; the codes are
    # also unique when compared without regard to case.
    keys = [key.lower() for key in json.loads(text(REGISTRY))["codes"]]
    assert len(keys) == len(set(keys))
    assert keys == sorted(keys, key=lambda k: ("svxtdfmecbao".index(k[2]), k))


def test_every_code_belongs_to_an_area_in_use() -> None:
    known = set(areas())
    for code in registry():
        assert CODE.fullmatch(code), code
        assert code[2] in known, code
        assert code[2] != SYNTHETIC_AREA, code
    assert {code[2] for code in registry()} == known


def test_every_code_is_documented_where_the_registry_says() -> None:
    for code, entry in registry().items():
        path, _, anchor = entry["definedIn"].partition("#")
        assert (REPOSITORY_ROOT / path).is_file(), (code, path)
        assert code in text(path), (code, path)
        if anchor:
            assert anchor in anchors(path), (code, entry["definedIn"])
    for letter, area in areas().items():
        path, _, anchor = area["definedIn"].partition("#")
        assert (REPOSITORY_ROOT / path).is_file(), letter
        if anchor:
            assert anchor in anchors(path), (letter, area["definedIn"])


def test_schema_codes_are_those_of_the_schema_table() -> None:
    table = json.loads(text(SCHEMA_TABLE))
    listed = {code: entry for code, entry in registry().items() if code.startswith("PGS")}
    assert set(listed) == set(table["codes"])
    for code, entry in listed.items():
        assert entry["title"] == table["codes"][code]["title"], code
        assert entry["definedIn"] == SCHEMA_TABLE
        assert entry["reportedBy"] == "engine"


def test_checker_codes_are_those_of_its_finding_table() -> None:
    documented = set(CHECKER_ROW.findall(text(CHECKER_CHAPTER)))
    listed = {code for code, entry in registry().items() if entry["reportedBy"] == "checker"}
    assert listed == documented
    assert all(code[2] in "TDFMECO" for code in listed)


def test_validation_codes_are_those_of_the_catalogue() -> None:
    rows = CATALOGUE_ROW.findall(text(VALIDATION_CHAPTER))
    assert rows, "the catalogue has no rows"
    for anchor, code, _severity in rows:
        assert anchor == code.lower()
    catalogue = {code: severity for _anchor, code, severity in rows}
    assert len(catalogue) == len(rows), "a code has two rows in the catalogue"
    listed = {code: e for code, e in registry().items() if code.startswith("PGV")}
    assert set(listed) == set(catalogue)
    for code, entry in listed.items():
        assert entry["severity"] == catalogue[code], code
        assert entry["definedIn"] == f"{VALIDATION_CHAPTER}#{code.lower()}"
    numbers = sorted(int(code[3:]) for code in catalogue)
    assert numbers == list(range(1, len(numbers) + 1)), "codes are assigned in ascending order"


# A row of the catalogue of the control API: | <a id="pga001"></a>`PGA001` | error | 404 | ...
API_ROW = re.compile(
    r'^\| <a id="(pga[0-9]{3})"></a>`(PGA[0-9]{3})` \| (error|warning) \| [0-9]{3} \|', re.M
)


def test_api_codes_are_those_of_the_catalogue_of_the_control_api() -> None:
    rows = API_ROW.findall(text(API_CHAPTER))
    assert rows, "the catalogue of the control API has no rows"
    catalogue = {code: severity for anchor, code, severity in rows if anchor == code.lower()}
    assert len(catalogue) == len(rows)
    listed = {code: e for code, e in registry().items() if code.startswith("PGA")}
    assert set(listed) == set(catalogue)
    for code, entry in listed.items():
        assert entry["severity"] == catalogue[code], code
        assert entry["definedIn"] == f"{API_CHAPTER}#{code.lower()}"
        assert entry["reportedBy"] == "engine"
    numbers = sorted(int(code[3:]) for code in catalogue)
    assert numbers == list(range(1, len(numbers) + 1)), "codes are assigned in ascending order"


# A full row of the catalogue of the control API: anchor, code, severity, status, title, pointer.
API_FULL_ROW = re.compile(
    r'^\| <a id="pga[0-9]{3}"></a>`(PGA[0-9]{3})` \| [a-z]+ \| ([0-9]{3}) \| [^|]+ \| (.+) \|$',
    re.M,
)
# The pointer cell of a row fixes the pointer when it begins with one pointer in backticks.
FIXED_POINTER = re.compile(r"^`([^`]*)`")


def api_catalogue(chapter: str) -> dict[str, tuple[int, str | None]]:
    """The status of every code of the catalogue, and its pointer when the row fixes one."""
    catalogue: dict[str, tuple[int, str | None]] = {}
    for code, status, cell in API_FULL_ROW.findall(chapter):
        fixed = FIXED_POINTER.match(cell.strip())
        pointer = None if fixed is None else fixed.group(1)
        catalogue[code] = (int(status), "" if pointer == '""' else pointer)
    return catalogue


def api_registry_differences(
    catalogue: dict[str, tuple[int, str | None]], codes: dict[str, dict[str, object]]
) -> list[str]:
    """Where the registry differs from the catalogue in the status or the pointer of a code."""
    differences: list[str] = []
    for code, entry in sorted(codes.items()):
        if not code.startswith("PGA"):
            if "status" in entry or "pointer" in entry:
                differences.append(f"{code} is not a code of the control API")
            continue
        status, pointer = catalogue.get(code, (None, None))
        if entry.get("status") != status:
            differences.append(f"{code}: status {entry.get('status')} in the registry, {status}")
        if entry.get("pointer") != pointer:
            differences.append(
                f"{code}: pointer {entry.get('pointer')!r} in the registry, {pointer!r}"
            )
    return differences


def test_api_codes_have_the_status_and_pointer_of_the_catalogue() -> None:
    catalogue = api_catalogue(text(API_CHAPTER))
    print(f"{len(catalogue)} codes of the control API compared")  # noqa: T201 - the count
    assert len(catalogue) == len(API_ROW.findall(text(API_CHAPTER))) >= 12
    assert sum(1 for _status, pointer in catalogue.values() if pointer is not None) >= 9
    codes = cast("dict[str, dict[str, object]]", registry())
    assert api_registry_differences(catalogue, codes) == []


def test_each_difference_of_status_or_pointer_is_reported() -> None:
    catalogue = api_catalogue(text(API_CHAPTER))
    seeded: dict[str, dict[str, object]] = {code: dict(entry) for code, entry in registry().items()}
    seeded["PGA001"]["status"] = 400  # another status
    del seeded["PGA003"]["status"]  # no status
    seeded["PGA004"]["pointer"] = "/body"  # another pointer
    del seeded["PGA009"]["pointer"]  # the fixed pointer missing
    seeded["PGA001"]["pointer"] = "/path/runId"  # a pointer the catalogue does not fix
    seeded["PGV001"]["status"] = 422  # a status outside the area
    found = api_registry_differences(catalogue, seeded)
    print(f"{len(found)} differences seeded and found")  # noqa: T201 - the count
    assert len(found) == 6


def test_expression_codes_are_defined_in_the_profile() -> None:
    profile = text(EXPRESSION_PROFILE)
    for code, entry in registry().items():
        if code.startswith("PGX"):
            assert entry["definedIn"].startswith(EXPRESSION_PROFILE + "#"), code
            assert f"`{code}`" in profile, code


def scanned_files() -> list[str]:
    return [
        name
        for name in list_files(REPOSITORY_ROOT)
        if not name.startswith(NOT_SCANNED) and Path(name).suffix in SCANNED_SUFFIXES
    ]


def test_every_code_mentioned_is_in_the_registry() -> None:
    known = set(registry())
    unknown: dict[str, list[str]] = {}
    for name in scanned_files():
        mentioned = {code for code in CODE.findall(text(name)) if code[2] != SYNTHETIC_AREA}
        if mentioned - known:
            unknown[name] = sorted(mentioned - known)
    assert unknown == {}


def test_the_scan_covers_documentation_examples_sidecars_and_the_checker() -> None:
    names = scanned_files()
    assert any(n.startswith("docs/") for n in names)
    assert any(n.endswith(".expected.json") for n in names)
    assert any(n.startswith("examples/valid/") for n in names)
    assert any(n.startswith("tools/src/") for n in names)
    assert any(n.startswith("conformance/") for n in names)
