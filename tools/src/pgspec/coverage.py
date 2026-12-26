"""The coverage report of the conformance suite, `conformance/COVERAGE.md`.

The report is generated from what the repository holds — the cases of the suite, the
registry of diagnostic codes and the rule identifiers of the semantics — and is never
edited by hand. It says, for every validation case, whether the checker of this
repository executes it; for every code, which cases expect it; and for every numbered
rule of the semantics, which decide cases cite it; and for every operation of the
control API, which http cases send a request to it.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from pgspec.conformance import Entry, expected_codes
from pgspec.documents import JsonValue
from pgspec.pairs import ID_PREFIX

# Codes that no case can exercise portably, each with the reason. They depend on the
# engine itself — its resources, or what it supports — and no data given to a case
# decides them the same way on every engine.
ENGINE_SPECIFIC = {
    "PGV022": (
        "a limit of the resources of an engine, which differs from engine to engine; the "
        "algorithm itself never answers with it"
    ),
    "PGV042": "which providers of models an engine recognises is up to the engine",
    "PGV091": "which runtimes of code an engine supports is up to the engine",
    "PGV095": "the currencies an engine can account cost in are up to the engine",
    "PGX309": (
        "the cost limit of an evaluation is a permission of an engine (MAY), not a requirement "
        "every engine meets at the same point"
    ),
}

# Codes of the control API that no http case can carry, each with the limitation of the case
# format that keeps it out. Every code of the area A that no case expects needs a reason,
# here or above; `pgspec generate` fails on one without (`unexplained_codes`).
FORMAT_LIMITS = {
    "PGA002": (
        "the body of a request of an http case is JSON data, which a runner sends as its "
        "canonical JSON, so no case can send a body that is not JSON data"
    ),
    "PGA012": (
        "which principal may call which operation is decided by the host; a case names the "
        "principal a request is authenticated as, but has no fixture that denies a principal "
        "an operation"
    ),
}
# The area whose uncovered codes must each have a reason.
_EXPLAINED_AREA = "A"

CHECKER_REASON = (
    "a finding of the checker of this repository about its own files; an engine never reports it,"
    " and the tests of the checker cover it"
)

_RULE = re.compile(r"^\*\*([ECI]-[A-Z]+-[0-9]+)\.", re.MULTILINE)
# A bold span of Markdown, and an identifier of a rule of the host anywhere in one.
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_HOST_ID = re.compile(r"H-[A-Z]+-[0-9]+")
# A span of code, whose content is never bold.
_CODE_SPAN = re.compile(r"`[^`]*`")
# The canonical definition of a rule of the host: a paragraph that begins with the identifier,
# numbered from 1 without a leading zero, and a full stop, in bold.
_HOST_DEFINITION = re.compile(r"^\*\*(H-[A-Z]+-[1-9][0-9]*)\.")
HOST_CHAPTERS = "semantics/host/"
# The table of the rules no request shows follows this marker in a chapter of the host.
ENGINE_TESTED_MARKER = "<!-- engine-tested -->"
# The table of the types of the cases that show each rule follows this marker in a chapter.
CITING_TYPES_MARKER = "<!-- citing-types -->"
_CITING_TYPES_ROW = re.compile(r"^\| `(H-[A-Z]+-[0-9]+)` \| ([a-z]+(?:, [a-z]+)*) \|$")
CASE_TYPES = ("validation", "expression", "decide", "http", "eval")
_ENGINE_TESTED_ROW = re.compile(r"^\| `(H-[A-Z]+-[0-9]+)` \| (.*?) \|$")
_AREA_ORDER = {"S": 0, "V": 1, "X": 2}
# Keywords whose value maps names to schemas: the names are not keywords.
_NAME_MAPS = ("properties", "$defs", "patternProperties", "dependentSchemas")
_GENERATED_LABEL = f"generated assignability cases (`{ID_PREFIX}*`)"


@dataclass(frozen=True)
class SuiteCase:
    """A case of the suite as the report needs it."""

    identifier: str
    path: str
    document: dict[str, JsonValue]

    @property
    def kind(self) -> str:
        """Return the type of the case."""
        return str(self.document.get("type"))

    @property
    def rules(self) -> list[str]:
        """Return the rule identifiers the case cites."""
        rules = self.document.get("rules")
        return [rule for rule in rules if isinstance(rule, str)] if isinstance(rules, list) else []


def rule_identifiers(chapters: dict[str, str]) -> dict[str, str]:
    """Return every numbered rule of the semantics, by identifier, with the chapter it is in."""
    found: dict[str, str] = {}
    for path in sorted(chapters):
        for identifier in _RULE.findall(chapters[path]):
            found.setdefault(identifier, path)
    return found


def host_rule_identifiers(chapters: dict[str, str]) -> dict[str, str]:
    """Return every numbered rule of the host, by identifier, with the chapter it is in.

    The problems of the definitions are left out; `host_rule_definitions` gives them.
    """
    return host_rule_definitions(chapters)[0]


def host_rule_definitions(chapters: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Read the rules of the host from every chapter of the semantics, with what is wrong.

    Every bold identifier of a rule of the host, outside a span of code, is a definition,
    which must be in the canonical form, at the start of a paragraph, in a chapter under
    `semantics/host/`; an identifier is defined once, and the rules of a prefix are numbered
    from 1 without a gap.
    Return the rules by identifier, with the chapter each is in, and the problems.
    """
    rules: dict[str, str] = {}
    problems: list[str] = []
    for path in sorted(chapters):
        for number, written in enumerate(chapters[path].splitlines(), start=1):
            line = _CODE_SPAN.sub(lambda span: " " * len(span.group(0)), written)
            for bold in _BOLD.finditer(line):
                if not _HOST_ID.search(bold.group(0)):
                    continue
                where = f"{path}:{number}"
                definition = _HOST_DEFINITION.match(line) if bold.start() == 0 else None
                if definition is None:
                    problems.append(
                        f"{where}: {bold.group(0)!r} is not in the canonical form of the "
                        "definition of a rule of the host, `**H-<AREA>-<n>. …**` at the start "
                        "of a paragraph"
                    )
                    continue
                identifier = definition.group(1)
                if not path.startswith(HOST_CHAPTERS):
                    problems.append(f"{where}: {identifier} is defined outside {HOST_CHAPTERS}")
                    continue
                if identifier in rules:
                    problems.append(
                        f"{where}: {identifier} is defined twice, first in {rules[identifier]}"
                    )
                    continue
                rules[identifier] = path
    numbers: dict[str, list[int]] = {}
    for identifier in rules:
        prefix, _, digits = identifier.rpartition("-")
        numbers.setdefault(prefix, []).append(int(digits))
    for prefix, found in sorted(numbers.items()):
        for missing in sorted(set(range(1, max(found) + 1)) - set(found)):
            problems.append(f"{prefix}-{missing} is missing: the rules of {prefix} have a gap")
    return rules, problems


@dataclass(frozen=True)
class EngineTested:
    """The rules of the host that no request shows, each with its reason, and the problems."""

    reasons: dict[str, str]
    problems: list[str]


def engine_tested_rules(chapters: dict[str, str]) -> EngineTested:
    """Read the tables of the rules no request shows from the chapters of the host.

    A table is the run of table rows that follows the marker, after its header and its
    rule line. A row names one rule and gives a reason that is not empty; a rule listed
    twice is a problem.
    """
    reasons: dict[str, str] = {}
    problems: list[str] = []
    for path in sorted(chapters):
        text = chapters[path]
        if ENGINE_TESTED_MARKER not in text:
            continue
        lines = text.split(ENGINE_TESTED_MARKER, 1)[1].strip("\n").splitlines()
        rows = 0
        for line in lines[2:]:
            if not line.startswith("|"):
                break
            match = _ENGINE_TESTED_ROW.match(line)
            if match is None or not match.group(2).strip():
                problems.append(f"{path}: a row of the rules no request shows is malformed: {line}")
                continue
            rows += 1
            identifier, reason = match.group(1), match.group(2).strip()
            if identifier in reasons:
                problems.append(f"{path}: {identifier} is listed twice as engine-tested")
            reasons[identifier] = reason
        if rows == 0:
            problems.append(f"{path}: the table of the rules no request shows is empty")
    return EngineTested(reasons, problems)


@dataclass(frozen=True)
class CitingTypes:
    """The types of the cases that can show each rule listed in a table, and the problems."""

    types: dict[str, tuple[str, ...]]
    problems: list[str]


def rule_citing_types(chapters: dict[str, str]) -> CitingTypes:
    """Read the tables of the case types that show each rule from the chapters of the host.

    A chapter whose rules are shown by cases of more than one type says, for each rule, the
    types of the cases that can show it, in a table that follows the marker: a row names one
    rule and the types, separated by commas. A malformed row, a type that is not a type of
    case, a rule listed twice and an empty table are problems.
    """
    types: dict[str, tuple[str, ...]] = {}
    problems: list[str] = []
    for path in sorted(chapters):
        text = chapters[path]
        if CITING_TYPES_MARKER not in text:
            continue
        lines = text.split(CITING_TYPES_MARKER, 1)[1].strip("\n").splitlines()
        rows = 0
        for line in lines[2:]:
            if not line.startswith("|"):
                break
            match = _CITING_TYPES_ROW.match(line)
            kinds = tuple(match.group(2).split(", ")) if match is not None else ()
            if match is None or not set(kinds) <= set(CASE_TYPES):
                problems.append(
                    f"{path}: a row of the case types that show a rule is malformed: {line}"
                )
                continue
            rows += 1
            if match.group(1) in types:
                problems.append(f"{path}: {match.group(1)} is listed twice with its case types")
            types[match.group(1)] = kinds
        if rows == 0:
            problems.append(f"{path}: the table of the case types that show a rule is empty")
    return CitingTypes(types, problems)


def host_rule_problems(
    rules: dict[str, str],
    engine_tested: EngineTested,
    citing: dict[str, list[str]],
    shown_by: CitingTypes | None = None,
) -> list[str]:
    """Return what keeps the host rules from being accounted for.

    Every rule of the host is either cited by a case of a type that can show it or listed,
    with its reason, as tested by an engine of its own; never both and never neither. A rule
    of a prefix whose rules cases of several types show has a row in a table of the types
    that show it. A rule cited, listed or given types that no chapter defines is a problem
    too, and so is a semantics without host rules.
    """
    table = shown_by.types if shown_by is not None else {}
    problems = list(engine_tested.problems)
    if shown_by is not None:
        problems.extend(shown_by.problems)
    if not rules:
        problems.append("the semantics define no rule of the host")
    for rule in sorted(rules, key=_rule_order) if shown_by is not None else []:
        if len(citing_types(rule)) > 1 and rule not in table:
            problems.append(
                f"{rule} has no row in a table of the types of the cases that show it, which "
                "its chapter needs because cases of several types show its rules"
            )
    for rule in sorted(set(table) - set(rules)):
        problems.append(f"{rule} is given the types of the cases that show it but defined nowhere")
    for rule in sorted(rules, key=_rule_order):
        cited, listed = rule in citing, rule in engine_tested.reasons
        kind = citing_type(rule, table)
        if cited and listed:
            cases = ", ".join(sorted(citing[rule]))
            problems.append(
                f"{rule} is cited by {kind} cases ({cases}) and listed as engine-tested"
            )
        elif not cited and not listed:
            problems.append(f"{rule} is cited by no {kind} case and not listed as engine-tested")
    for rule in sorted(set(engine_tested.reasons) - set(rules)):
        problems.append(f"{rule} is listed as engine-tested but defined nowhere")
    for rule in sorted(set(citing) - set(rules)):
        cases = ", ".join(sorted(citing[rule]))
        problems.append(
            f"{rule} is cited by {citing_type(rule, table)} cases ({cases}) but defined nowhere"
        )
    return problems


def _article(word: str) -> str:
    return "an" if word[:1] in "aeiou" else "a"


def miscited_rules(
    cases: list[SuiteCase], rules: dict[str, str], shown_by: Mapping[str, tuple[str, ...]]
) -> list[str]:
    """Every citation of a rule of the host by a case of a type that cannot show the rule."""
    return [
        f"{case.identifier} cites {rule}, which {_article(case.kind)} {case.kind} case cannot "
        f"show: "
        f"{citing_type(rule, shown_by)} cases show it"
        for case in cases
        for rule in case.rules
        if rule in rules and case.kind not in citing_types(rule, shown_by)
    ]


# The rules of evaluation and of drift are cited by eval cases; the rules of canaries and
# shadow runs by http, eval or decide cases, as each shows the assignment, the analysis or the
# suppression; every other rule of the host by http cases.
EVALUATION_PREFIX = "H-EVAL-"
ROLLOUT_PREFIX = "H-ROLL-"
DRIFT_PREFIX = "H-DRIFT-"
_CITING_TYPES: dict[str, tuple[str, ...]] = {
    EVALUATION_PREFIX: ("eval",),
    DRIFT_PREFIX: ("eval",),
    ROLLOUT_PREFIX: ("http", "eval", "decide"),
}
_DEFAULT_CITING_TYPES = ("http",)


def citing_types(
    rule: str, shown_by: Mapping[str, tuple[str, ...]] | None = None
) -> tuple[str, ...]:
    """The types of the cases whose citation of a rule of the host counts.

    A rule that a table of its chapter lists is shown by the types the table gives; any
    other by the types of its prefix.
    """
    if shown_by is not None and rule in shown_by:
        return shown_by[rule]
    for prefix, types in _CITING_TYPES.items():
        if rule.startswith(prefix):
            return types
    return _DEFAULT_CITING_TYPES


def citing_type(rule: str, shown_by: Mapping[str, tuple[str, ...]] | None = None) -> str:
    """The types of the cases that cite a rule of the host, as a reader names them."""
    types = citing_types(rule, shown_by)
    return " or ".join(types) if len(types) < 3 else f"{', '.join(types[:-1])} or {types[-1]}"


def http_citations(cases: list[SuiteCase]) -> dict[str, list[str]]:
    """Map every rule of the host that an http case cites to the cases that cite it."""
    citing: dict[str, list[str]] = {}
    for case in cases:
        if case.kind != "http":
            continue
        for rule in case.rules:
            if rule.startswith("H-"):
                citing.setdefault(rule, []).append(case.identifier)
    return citing


def host_citations(
    cases: list[SuiteCase], shown_by: Mapping[str, tuple[str, ...]] | None = None
) -> dict[str, list[str]]:
    """Map every rule of the host to the cases of its types that cite it.

    A rule of evaluation or of drift counts as cited by an eval case, a rule of canaries and
    shadow runs by a case of a type its chapter's table gives it — an http, an eval or a
    decide case, each for the rules it can show — and every other rule of the host by an
    http case; a citation by a case of another type does not count.
    """
    citing: dict[str, list[str]] = {}
    for case in cases:
        for rule in case.rules:
            if rule.startswith("H-") and case.kind in citing_types(rule, shown_by):
                citing.setdefault(rule, []).append(case.identifier)
    return citing


def host_rules_section(
    rules: dict[str, str], engine_tested: EngineTested, citing: dict[str, list[str]]
) -> str:
    """Return the section of the report on the rules of the host."""
    ordered = sorted(rules, key=_rule_order)
    cited = [rule for rule in ordered if rule in citing]
    lines = [
        "## Host rules",
        "",
        "Every numbered rule of [the host](../semantics/README.md#rule-identifiers), with the "
        "cases that cite it in their `rules` — eval cases for the rules of evaluation and of "
        "drift, for each rule of canaries and shadow runs the http, eval or decide cases "
        "that [its chapter](../semantics/host/rollouts.md#which-cases-show-a-rule) lets "
        "show it, http cases for the "
        "others — or, for a rule that no case can show, the reason its chapter "
        "gives. `pgspec generate` fails when a "
        "rule is in neither list or in both, when a case cites a rule its type cannot show, "
        "and when a bold identifier of a rule of the host "
        "is not a definition in the canonical form under `semantics/host/`, is defined twice, "
        "or leaves a gap in the numbers of its area. "
        f"Cited: {_percent(len(cited), len(ordered))}; engine-tested: "
        f"{len(ordered) - len(cited)}.",
        "",
        "| Rule | Defined in | Cases |",
        "| --- | --- | --- |",
    ]
    for rule in ordered:
        if rule in citing:
            listed = _ids(citing[rule])
        else:
            reason = engine_tested.reasons.get(rule, "").replace("|", "\\|")
            listed = f"engine-tested: {reason}"
        lines.append(f"| `{rule}` | [{rules[rule]}](../{rules[rule]}) | {listed} |")
    return "\n".join(lines) + "\n"


def _rule_order(identifier: str) -> tuple[str, str, int]:
    chapter, area, number = identifier.split("-")
    return chapter, area, int(number)


def _ids(cases: list[str]) -> str:
    """Return a list of case ids, with the generated cases counted, not listed."""
    generated = [case for case in cases if case.startswith(ID_PREFIX)]
    named = [f"`{case}`" for case in sorted(cases) if not case.startswith(ID_PREFIX)]
    if generated:
        named.append(f"{len(generated)} {_GENERATED_LABEL}")
    return ", ".join(named)


def _percent(part: int, whole: int) -> str:
    if whole == 0:
        return "none"
    return f"{part} of {whole} ({100 * part / whole:.1f} %)"


def _summary(cases: list[SuiteCase], entries: dict[str, Entry]) -> list[str]:
    lines = [
        "## Summary",
        "",
        "| Type | Cases | Executed by the checker of this repository | Await an engine |",
        "| --- | --- | --- | --- |",
    ]
    for kind in ("validation", "expression", "decide", "http", "eval"):
        of_kind = [case for case in cases if case.kind == kind]
        executed = sum(1 for case in of_kind if entries[case.identifier].outcome != "skip")
        lines.append(f"| {kind} | {len(of_kind)} | {executed} | {len(of_kind) - executed} |")
    generated = sum(1 for case in cases if case.identifier.startswith(ID_PREFIX))
    lines += [
        "",
        f"Of the validation cases, {generated} are generated from the assignability pairs "
        "of the type profile by `tools/src/pgspec/pairs.py`.",
        "",
    ]
    return lines


def _validation(cases: list[SuiteCase], entries: dict[str, Entry]) -> list[str]:
    lines = [
        "## Validation cases",
        "",
        "Whether the checker of this repository executes each validation case. The checker "
        "implements schema validation and no static rule, so it executes a case whose result "
        "schema validation alone decides: one that gives only manifests, cites no rule beyond "
        "the codes of the area `S`, and each of whose manifests violates its schema, so that "
        "it takes part in no other rule. The choice depends on what a case gives and cites, "
        "never on what it expects. Every other case awaits an engine, for the reason given.",
        "",
        "| Case | Expects | Executed |",
        "| --- | --- | --- |",
    ]
    for case in cases:
        if case.kind != "validation":
            continue
        codes = ", ".join(f"`{code}`" for code in expected_codes(case.document)) or "nothing"
        entry = entries[case.identifier]
        if entry.outcome == "skip":
            executed = str(entry.detail)
        else:
            executed = f"by the checker ({entry.outcome})"
        lines.append(f"| `{case.identifier}` | {codes} | {executed} |")
    lines.append("")
    return lines


def unreachable_schema_codes(
    keywords: dict[str, str], fallback: str, manifest_schemas: list[JsonValue]
) -> dict[str, str]:
    """Return the codes of the area `S` that no manifest can be given, each with the reason.

    A code is reported for a violation of one of its keywords; when no schema that a manifest
    is validated against uses any of them, no manifest violates them. `items` counts only
    as `items: false`, since a failure inside an item schema is reported at the item. The
    fallback code is reported only for a schema that is `false` elsewhere.
    """
    used: set[str] = set()
    false_elsewhere = False

    def walk(node: JsonValue, keyword: str | None) -> None:
        nonlocal false_elsewhere
        if node is False and keyword not in (None, "additionalProperties", "items"):
            false_elsewhere = True
        if isinstance(node, list):
            for item in node:
                walk(item, keyword)
        if not isinstance(node, dict):
            return
        for name, value in node.items():
            if keyword in _NAME_MAPS:
                walk(value, None)
                continue
            if name == "items" and value is False:
                used.add("items")
            elif name not in {"items", "unevaluatedItems"}:
                used.add(name)
            walk(value, name)

    for schema in manifest_schemas:
        walk(schema, None)
    reasons: dict[str, str] = {}
    by_code: dict[str, list[str]] = {}
    for keyword, code in keywords.items():
        by_code.setdefault(code, []).append(keyword)
    for code, names in sorted(by_code.items()):
        if "$ref" in names:
            reasons[code] = (
                "every reference of the schemas of the manifests resolves, which the checker "
                "of this repository checks (`PGM006`)"
            )
        elif not used.intersection(names):
            listed = ", ".join(
                "`items: false`" if name == "items" else f"`{name}`" for name in sorted(names)
            )
            reasons[code] = f"no schema of a manifest uses {listed}, so no manifest can violate it"
    if not false_elsewhere:
        reasons[fallback] = (
            "no schema of a manifest has a `false` subschema beyond `additionalProperties` "
            "and `items`, so no violation falls to the fallback code"
        )
    return reasons


def _codes(
    cases: list[SuiteCase],
    registry: dict[str, dict[str, JsonValue]],
    unreachable: dict[str, str],
) -> list[str]:
    covering: dict[str, list[str]] = {}
    for case in cases:
        for code in expected_codes(case.document):
            covering.setdefault(code, []).append(case.identifier)
    engine = sorted(
        (code for code, entry in registry.items() if entry.get("reportedBy") == "engine"),
        key=lambda code: (_AREA_ORDER.get(code[2], 9), code),
    )
    checker = sorted(
        code for code, entry in registry.items() if entry.get("reportedBy") == "checker"
    )
    benchmark = sorted(
        code for code, entry in registry.items() if entry.get("reportedBy") == "benchmark"
    )
    covered = [code for code in engine if code in covering]
    lines = [
        "## Diagnostic codes",
        "",
        "Every code of [the registry](../schemas/common/diagnostic-codes.json) that an engine "
        "reports, with the cases that expect it: a validation case that lists it among its "
        "diagnostics, an expression case whose expected error has it, or an http case that "
        "expects it in an error body. "
        f"Covered: {_percent(len(covered), len(engine))}.",
        "",
        "| Code | Title | Cases |",
        "| --- | --- | --- |",
    ]
    for code in engine:
        title = str(registry[code].get("title", "")).replace("|", "\\|")
        cited = covering.get(code, [])
        listed = _ids(cited) if cited else "none"
        lines.append(f"| `{code}` | {title} | {listed} |")
    uncovered = [code for code in engine if code not in covering]
    lines += ["", "### Codes without a case", ""]
    if not uncovered:
        lines.append("Every code that an engine reports has a case.")
    else:
        lines += ["| Code | Why |", "| --- | --- |"]
        for code in uncovered:
            if code in ENGINE_SPECIFIC:
                why = f"engine-specific: {ENGINE_SPECIFIC[code]}"
            elif code in unreachable:
                why = f"not reachable: {unreachable[code]}"
            elif code in FORMAT_LIMITS:
                why = f"not expressible in the case format: {FORMAT_LIMITS[code]}"
            else:
                why = "not covered yet"
            lines.append(f"| `{code}` | {why} |")
    lines += [
        "",
        "### Codes of the checker",
        "",
        f"{len(checker)} codes are not covered by cases: each is {CHECKER_REASON}. "
        + ", ".join(f"`{code}`" for code in checker)
        + ".",
        "",
    ]
    if benchmark:
        lines += [
            "### Codes of the benchmark",
            "",
            f"{len(benchmark)} codes are not covered by cases: each is the outcome of a check "
            "of the authoring benchmark, which only its reference checker reports and the tests "
            "of that checker cover. " + ", ".join(f"`{code}`" for code in benchmark) + ".",
            "",
        ]
    return lines


def unexplained_codes(
    cases: list[SuiteCase],
    registry: dict[str, dict[str, JsonValue]],
    unreachable: dict[str, str],
    limits: dict[str, str] | None = None,
) -> list[str]:
    """The problems with the reasons of the codes of the control API that no case expects.

    A code of the area A that an engine reports and no case expects needs a written reason:
    engine-specific, not reachable, or a limitation of the case format. A limitation written
    for a code that a case does expect is stale, and is a problem as well.
    """
    limits = FORMAT_LIMITS if limits is None else limits
    covered = {code for case in cases for code in expected_codes(case.document)}
    problems: list[str] = []
    for code, entry in sorted(registry.items()):
        if code[2:3] != _EXPLAINED_AREA or entry.get("reportedBy") != "engine":
            continue
        explained = code in ENGINE_SPECIFIC or code in unreachable or code in limits
        if code not in covered and not explained:
            problems.append(f"{code} is expected by no case and has no reason written for it")
        if code in covered and code in limits:
            problems.append(f"{code} is expected by a case, but is listed as not expressible")
    problems.extend(
        f"{code} is listed as not expressible, but is no code of the registry"
        for code in sorted(limits)
        if code not in registry
    )
    return problems


def _rules(cases: list[SuiteCase], rules: dict[str, str]) -> list[str]:
    citing: dict[str, list[str]] = {}
    for case in cases:
        if case.kind != "decide":
            continue
        for rule in case.rules:
            citing.setdefault(rule, []).append(case.identifier)
    ordered = sorted(rules, key=_rule_order)
    covered = [rule for rule in ordered if rule in citing]
    lines = [
        "## Interpreter rules",
        "",
        "Every numbered rule of [the semantics](../semantics/README.md#rule-identifiers), "
        "with the decide cases that cite it in their `rules`. "
        f"Cited: {_percent(len(covered), len(ordered))}.",
        "",
        "| Rule | Defined in | Decide cases |",
        "| --- | --- | --- |",
    ]
    for rule in ordered:
        listed = _ids(citing[rule]) if rule in citing else "none"
        lines.append(f"| `{rule}` | [{rules[rule]}](../{rules[rule]}) | {listed} |")
    uncited = [rule for rule in ordered if rule not in citing]
    lines += ["", "### Rules without a case", ""]
    lines.append(
        ", ".join(f"`{rule}`" for rule in uncited) + "."
        if uncited
        else "Every numbered rule is cited by a decide case."
    )
    unknown = sorted(
        {
            rule
            for rule in citing
            if rule not in rules and re.fullmatch(r"[ECI]-[A-Z]+-[0-9]+", rule)
        }
    )
    if unknown:
        lines += [
            "",
            "Cited by a decide case but defined nowhere: "
            + ", ".join(f"`{rule}`" for rule in unknown)
            + ".",
        ]
    lines.append("")
    return lines


@dataclass
class OperationCases:
    """The http cases that send a request to one operation, and which of them expect a success
    (a 2xx response to it) and a failure (a 4xx or 5xx response to it)."""

    cases: list[str] = field(default_factory=list[str])
    successes: list[str] = field(default_factory=list[str])
    failures: list[str] = field(default_factory=list[str])


def undercited_operations(operations: dict[str, OperationCases]) -> list[str]:
    """Return the operations without a case that succeeds and one that fails, with what lacks."""
    undercited: list[str] = []
    for operation, cases in operations.items():
        lacking = [
            *(["no case that succeeds"] if not cases.successes else []),
            *(["no case that fails"] if not cases.failures else []),
        ]
        if lacking:
            undercited.append(f"{operation} ({', '.join(lacking)})")
    return undercited


def operations_section(operations: dict[str, OperationCases]) -> str:
    """Return the section of the report on the control API, or nothing without operations.

    ``operations`` maps every operation, in the order of the contract, to the http cases
    that send a request to it.
    """
    if not operations:
        return ""
    lines = [
        "## Operations of the control API",
        "",
        "Every operation of [the contract](../api/control-api.openapi.yaml), in the order of "
        "the contract, with the http cases that send a request to it, and how many of them "
        "expect a success (2xx) and a failure (4xx or 5xx) in response to it. `pgspec generate` "
        "fails when an operation has no case that succeeds or none that fails.",
        "",
        "| Operation | Cases | Succeed | Fail | Http cases |",
        "| --- | --- | --- | --- | --- |",
    ]
    for operation, cases in operations.items():
        lines.append(
            f"| `{operation}` | {len(cases.cases)} | {len(cases.successes)} | "
            f"{len(cases.failures)} | {_ids(cases.cases) or 'none'} |"
        )
    return "\n".join(lines) + "\n"


def coverage_report(
    cases: list[SuiteCase],
    entries: dict[str, Entry],
    registry: dict[str, dict[str, JsonValue]],
    rules: dict[str, str],
    unreachable: dict[str, str],
) -> str:
    """Return the text of the coverage report."""
    ordered = sorted(cases, key=lambda case: case.identifier)
    lines = [
        "# Coverage of the conformance suite",
        "",
        "Generated by `pgspec generate` from the cases of the suite, the registry of "
        "diagnostic codes and the semantics; do not edit by hand. `scripts/verify.sh` fails "
        "when this file is not what the generator writes.",
        "",
        *_summary(ordered, entries),
        *_codes(ordered, registry, unreachable),
        *_rules(ordered, rules),
        *_validation(ordered, entries),
    ]
    return "\n".join(lines).rstrip("\n") + "\n"
