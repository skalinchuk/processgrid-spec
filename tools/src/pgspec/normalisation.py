"""The test pairs of the normalisation of derived schemas.

`profiles/normalisation.md` numbers the rules by which an engine rewrites a schema that a
library emits into the type profile, and the rejections for which no rewrite exists.
`profiles/normalisation-pairs.yaml` holds pairs of an emitted schema and what normalisation
makes of it: a profile schema with the rules that produce it, or a rejection with the code
an engine reports. This module checks the pairs against the chapter, the profile and the
registry of codes:

- every `normalised` schema is a profile schema: valid under the meta-schema of the
  profile and within the rules the meta-schema cannot express (`PGM009`);
- every `code` is in the registry of diagnostic codes (`PGM010`);
- the file exists, is a mapping with a non-empty list of pairs, and each pair has the
  members of its form (`PGM011`);
- every rule and rejection of the chapter is cited by a pair, every cited one is in the
  chapter, and the emitted schema of a rejection is not a profile schema (`PGM012`).

Whether a `normalised` schema accepts exactly the instances of its `emitted` schema is
what the rules claim; the schema-profile spike samples it, and this module does not.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from pgspec.config import PROFILE_META_SCHEMA_PATH, SPEC_BASE_URI
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import DocumentError, JsonValue, load_document, read_text
from pgspec.findings import Code, Finding
from pgspec.profile import Documents, lint
from pgspec.schemas import SchemaSet

PAIRS_PATH = "profiles/normalisation-pairs.yaml"
CHAPTER_PATH = "profiles/normalisation.md"
REGISTRY_PATH = "schemas/common/diagnostic-codes.json"

# The anchor of every numbered rule and rejection of the chapter.
_ANCHOR = re.compile(r'<a id="p-(norm|reject)-([0-9]+)"></a>')
_LIBRARIES = ("pydantic", "zod", "typebox")
_COMMON = {"id", "library", "shape", "note", "emitted"}
_NORMALISED = _COMMON | {"rules", "normalised"}
_REJECTED = _COMMON | {"rejection", "code"}


@dataclass
class PairReport:
    """The findings about the pairs, and what was counted."""

    findings: list[Finding] = field(default_factory=list[Finding])
    pairs: int = 0
    rejections: int = 0
    rules: int = 0

    def summary(self) -> str:
        """Return what was counted, for the summary line of the check."""
        return (
            f"{self.pairs} normalisation pairs ({self.rejections} rejections, "
            f"{self.rules} rules cited)"
        )


def chapter_rules(text: str) -> list[str]:
    """Return the identifiers of the rules and rejections the chapter numbers, in order."""
    return [f"P-{kind.upper()}-{number}" for kind, number in _ANCHOR.findall(text)]


def registered_codes(text: str) -> set[str]:
    """Return the codes of the registry of diagnostic codes."""
    document = cast("JsonValue", json.loads(text))
    codes = document.get("codes") if isinstance(document, dict) else None
    return set(codes) if isinstance(codes, dict) else set()


def profile_problems(schema: JsonValue, meta: SchemaSet, table: DiagnosticTable) -> list[str]:
    """Return why ``schema`` is not a profile schema; empty when it is one."""
    # A hierarchical URI, against which a reference such as `#/$defs/a` resolves.
    uri = f"{SPEC_BASE_URI}{PAIRS_PATH}.schema.json"
    problems = [
        f"{d.code} at '{d.pointer}'" for d in meta.diagnose(PROFILE_META_SCHEMA_PATH, schema, table)
    ]
    problems += [
        f"[{v.rule}] {v.message} at '{v.pointer}'"
        for v in lint(uri, schema, Documents({uri: schema}))
    ]
    return problems


@dataclass
class _Context:
    """What the check of one pair compares it with, and where it records what it finds."""

    known: set[str]
    codes: set[str]
    meta: SchemaSet
    table: DiagnosticTable
    report: PairReport
    cited: set[str] = field(default_factory=set[str])
    identifiers: set[str] = field(default_factory=set[str])

    def add(self, message: str, code: Code, pointer: str = "") -> None:
        """Record a finding about the file of pairs."""
        self.report.findings.append(Finding(PAIRS_PATH, code, message, pointer=pointer or None))


def check_pairs(
    pairs_document: JsonValue,
    rules: list[str],
    codes: set[str],
    meta: SchemaSet,
    table: DiagnosticTable,
) -> PairReport:
    """Check the document of pairs against the rules of the chapter and the registered codes."""
    context = _Context(set(rules), codes, meta, table, PairReport())
    pairs = pairs_document.get("pairs") if isinstance(pairs_document, dict) else None
    if not isinstance(pairs_document, dict) or set(pairs_document) != {"pairs"}:
        context.add("the file must be a mapping whose only member is `pairs`", Code.PAIRS_MALFORMED)
    if not isinstance(pairs, list) or not pairs:
        context.add("there are no pairs: `pairs` must be a non-empty list", Code.PAIRS_MALFORMED)
        return context.report
    if not rules:
        context.add(f"{CHAPTER_PATH} numbers no rule", Code.PAIRS_MALFORMED)
    for index, item in enumerate(pairs):
        _check_pair(item, f"/pairs/{index}", context)
    for rule in rules:
        if rule not in context.cited:
            context.add(f"no pair cites {rule}", Code.PAIRS_RULES)
    context.report.rules = len(context.cited & context.known)
    return context.report


def _check_pair(item: JsonValue, where: str, context: _Context) -> None:
    """Check one pair."""
    if not isinstance(item, dict):
        context.add("a pair must be a mapping", Code.PAIRS_MALFORMED, where)
        return
    pair = cast("Mapping[str, JsonValue]", item)
    context.report.pairs += 1
    problem = _shape_problem(pair, context.identifiers)
    if problem:
        context.add(problem, Code.PAIRS_MALFORMED, where)
        return
    if "rejection" in pair:
        context.report.rejections += 1
        cited = [cast("str", pair["rejection"])]
    else:
        cited = cast("list[str]", pair["rules"])
    for rule in cited:
        context.cited.add(rule)
        if rule not in context.known:
            context.add(f"the rule {rule} is not in {CHAPTER_PATH}", Code.PAIRS_RULES, where)
    if "rejection" in pair:
        code = cast("str", pair["code"])
        if code not in context.codes:
            context.add(
                f"the code {code} is not registered in {REGISTRY_PATH}", Code.PAIRS_CODE, where
            )
        if not profile_problems(pair["emitted"], context.meta, context.table):
            context.add(
                "the emitted schema of a rejection is a profile schema",
                Code.PAIRS_RULES,
                f"{where}/emitted",
            )
        return
    for problem in profile_problems(pair["normalised"], context.meta, context.table):
        context.add(
            f"the normalised schema is outside the profile: {problem}",
            Code.PAIRS_OUTSIDE_PROFILE,
            f"{where}/normalised",
        )


def _is_text(value: JsonValue) -> bool:
    return isinstance(value, str) and value != ""


def _shape_problem(pair: Mapping[str, JsonValue], identifiers: set[str]) -> str | None:
    """Return what is wrong with the members of one pair, or ``None``."""
    rejected = "rejection" in pair
    allowed = _REJECTED if rejected else _NORMALISED
    required = allowed - {"note"}
    if set(pair) - allowed or required - set(pair):
        return f"a pair has exactly the members {', '.join(sorted(required))}, and optionally note"
    identifier = pair["id"]
    rules = pair.get("rules")
    checks = [
        (_is_text(identifier), "the id of a pair is a non-empty string"),
        (identifier not in identifiers, f"the id {identifier} is used by another pair"),
        (pair["library"] in _LIBRARIES, f"the library is one of {', '.join(_LIBRARIES)}"),
        (_is_text(pair["shape"]), "the shape is a non-empty string"),
        (
            (pair["shape"] == "constructed") == ("note" in pair),
            "a constructed pair has a note, and only a constructed pair has one",
        ),
        (isinstance(pair["emitted"], dict), "the emitted schema is an object"),
        (
            not rejected or (_is_text(pair["rejection"]) and _is_text(pair["code"])),
            "the rejection and the code are non-empty strings",
        ),
        (
            rejected
            or (isinstance(rules, list) and bool(rules) and all(_is_text(r) for r in rules)),
            "the rules are a non-empty list of strings",
        ),
    ]
    for holds, message in checks:
        if not holds:
            return message
    identifiers.add(cast("str", identifier))
    return None


def run(root: Path, table: DiagnosticTable | None) -> PairReport | None:
    """Check the pairs of the repository at ``root``.

    A tree that has neither the chapter nor the pairs, such as a test repository that
    holds only the files another check needs, has no normalisation to check: the
    report is ``None``. Once either is present, all four files are required.
    """
    if not (root / PAIRS_PATH).exists() and not (root / CHAPTER_PATH).exists():
        return None
    report = PairReport()
    for path in (PAIRS_PATH, CHAPTER_PATH, REGISTRY_PATH, PROFILE_META_SCHEMA_PATH):
        if not (root / path).is_file():
            report.findings.append(Finding(path, Code.PAIRS_MALFORMED, f"{path} is missing"))
    if report.findings or table is None:
        return report
    try:
        document = load_document(root / PAIRS_PATH)
        meta_schema = load_document(root / PROFILE_META_SCHEMA_PATH)
    except DocumentError as error:
        report.findings.append(Finding(PAIRS_PATH, Code.PAIRS_MALFORMED, str(error)))
        return report
    if document is None:
        report.findings.append(Finding(PAIRS_PATH, Code.PAIRS_MALFORMED, "the file is empty"))
        return report
    meta = SchemaSet.of({PROFILE_META_SCHEMA_PATH: cast("dict[str, JsonValue]", meta_schema)})
    rules = chapter_rules(read_text(root / CHAPTER_PATH))
    codes = registered_codes(read_text(root / REGISTRY_PATH))
    return check_pairs(document, rules, codes, meta, table)
