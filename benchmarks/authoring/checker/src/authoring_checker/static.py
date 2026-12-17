"""The static rules the checker implements, over manifests that are valid under their schemas.

Implemented, from `docs/validation.md`: reference resolution of the `uses` of the steps of a
process and of the elements of a composite skill (PGV013, PGV014, PGV015, PGV016); the step
identifiers and routes of the graphs of a process (PGV029, PGV030, PGV031, PGV032); the edges of
processes, of composite skills and of the guardrails of agents (PGV021); the scope of
every expression of a process and of a skill, as scope introspection defines it, and the
expression check against it (the codes of the area X for CEL; the names-only check for JSONata
and JMESPath), with the rules of steps that are not certain to have completed (PGV025, PGV026);
and the type a position requires of its expression (PGV023): for CEL the type its checker gives,
for JSONata and JMESPath the type `inference` gives, or else the values on the behaviour cases.

Expressions in manifests of the other kinds, whose scope the checker does not derive, are only
parsed. Nothing here is an engine: the checker exists to score the authoring benchmark.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from authoring_checker.assignability import decide
from authoring_checker.edges import UncheckedError, Written, value_type
from authoring_checker.expressions.cel import celtypes as t
from authoring_checker.expressions.common.diagnostics import Diagnostic, closest
from authoring_checker.expressions.common.embedding import Embedded
from authoring_checker.inference import REQUIRED_NAMES, fits, infer
from authoring_checker.jsondata import Json, child
from authoring_checker.languages import Checked, Language
from authoring_checker.report import JsonDiagnostic, from_expression, make
from authoring_checker.types import inline, inline_document
from authoring_checker.versions import Version, parse_range, parse_version, split_reference

IMPLEMENTED_RULES = frozenset(
    {
        "PGV013",
        "PGV014",
        "PGV015",
        "PGV016",
        "PGV021",
        "PGV023",
        "PGV025",
        "PGV026",
        "PGV029",
        "PGV030",
        "PGV031",
        "PGV032",
    }
)
# The kinds whose static rules above the checker applies; others are only schema-checked and
# their expressions parsed.
COVERED_KINDS = frozenset({"Process", "Skill", "Agent"})

OUTPUT_KINDS = frozenset({"skill", "agent", "map", "parallel", "subprocess", "wait", "human"})
VALUE_KEYS = frozenset({"with", "assign", "output", "payload", "answer", "initialState"})
_CLOSED_EMPTY: Json = {"type": "object", "additionalProperties": False}

type Facts = dict[str, str]


@dataclass(frozen=True)
class Manifest:
    """A manifest that is valid under the schema of its kind."""

    source: str
    data: dict[str, Json]

    @property
    def kind(self) -> str:
        return str(self.data.get("kind", ""))

    @property
    def name(self) -> str:
        metadata = self.data.get("metadata")
        return str(metadata.get("name", "")) if isinstance(metadata, dict) else ""

    @property
    def version(self) -> Version | None:
        metadata = self.data.get("metadata")
        found = metadata.get("version") if isinstance(metadata, dict) else None
        return parse_version(found) if isinstance(found, str) else None

    @property
    def spec(self) -> dict[str, Json]:
        found = self.data.get("spec")
        return found if isinstance(found, dict) else {}


@dataclass
class Site:
    """A manifest string that holds an expression, with the scope it is checked in."""

    source: str
    pointer: str
    value: str
    scope: dict[str, Json] | None
    member: bool = False
    required: str | None = None
    facts: Facts = field(default_factory=dict[str, str])
    known: frozenset[str] = frozenset()
    handled: frozenset[str] = frozenset()
    untyped: frozenset[str] = frozenset()
    checked: Checked | None = None
    ok: bool = False
    # The type its position requires is checked on the values the expression gives.
    deferred: bool = False


@dataclass
class StaticResult:
    """The diagnostics of the static rules, and every expression site with its scope."""

    diagnostics: list[JsonDiagnostic] = field(default_factory=list[JsonDiagnostic])
    sites: dict[tuple[str, str], Site] = field(default_factory=dict[tuple[str, str], Site])
    edges: list[Edge] = field(default_factory=list["Edge"])


@dataclass(frozen=True)
class Edge:
    """A value written at a position, received by a type (PGV021)."""

    source: str
    at: str
    value: Json
    pointer: str
    target: Json
    receiver: str
    # The type of the source, for an edge of type to type; otherwise the type of `value`.
    type: Json | None = None


# The type of the verdict of a guardrail (docs/manifests/agent.md, Guardrails).
VERDICT: Json = {
    "type": "object",
    "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["pass"],
    "additionalProperties": False,
}


def check_static(
    manifests: Mapping[str, Json],
    language: Language,
    spec_root: Path,
    *,
    files: Mapping[str, str] | None = None,
    unchecked_names: frozenset[str] = frozenset(),
    given_scopes: Mapping[str, Mapping[str, Json]] | None = None,
) -> StaticResult:
    """Apply the static rules to manifests that are valid under their schemas.

    `files` are the other files of the package, such as schema files, by path. A reference to a
    name in `unchecked_names`, the names of manifests that are not valid under their schemas, is
    neither resolved nor reported. `given_scopes` gives, by file, the scope of the expressions of
    a manifest whose scopes the checker does not derive, such as a trigger: those expressions are
    then checked in it instead of only parsed.
    """
    package = _Package(
        [Manifest(name, data) for name, data in manifests.items() if isinstance(data, dict)],
        dict(files or {}),
        unchecked_names,
    )
    result = StaticResult()
    error_type = _error_type(spec_root)
    for manifest in package.manifests:
        context = _Context(package, language, result, manifest, error_type)
        context.given_scope = (given_scopes or {}).get(manifest.source)
        if manifest.kind == "Trigger":
            context.given_scope = _trigger_scope(context, context.given_scope)
        if manifest.kind == "Process":
            _ProcessAnalysis(context).run()
        elif manifest.kind == "Skill":
            _analyse_skill(context)
        else:
            if manifest.kind == "Agent":
                _analyse_guardrails(context)
            context.parse_everything(manifest.spec, "/spec")
    _check_edges(result, language, spec_root)
    return result


def _check_edges(result: StaticResult, language: Language, spec_root: Path) -> None:
    """Report every edge whose value is not assignable to its target (PGV021)."""
    sites: dict[str, dict[str, Written]] = {}
    for (source, pointer), site in result.sites.items():
        checked = site.checked
        sites.setdefault(source, {})[pointer] = Written(
            ok=site.ok and checked is not None,
            whole=checked is not None and checked.whole,
            plain_path=checked is not None and checked.plain_path,
            schema=checked.schema if checked is not None else None,
            text=site.value,
            scope=site.scope,
        )
    compared: list[tuple[Edge, Json]] = []
    for edge in result.edges:
        if edge.type is not None:
            compared.append((edge, edge.type))
            continue
        try:
            found = value_type(
                edge.value, edge.pointer, edge.target, sites.get(edge.source, {}), language.name
            )
        except UncheckedError:
            continue
        compared.append((edge, found))
    verdicts = decide(spec_root, [(found, edge.target) for edge, found in compared])
    for (edge, _found), verdict in zip(compared, verdicts, strict=True):
        if verdict.assignable:
            continue
        reason = verdict.reason.rstrip(".")
        result.diagnostics.append(
            make(
                "PGV021",
                f"The value is not assignable to {edge.receiver}: at "
                f"'{verdict.source_pointer}' of the value and '{verdict.target_pointer}' of the "
                f"type, {reason}.",
                edge.source,
                edge.at,
                fix=f"Change the value or the type so that {reason} no longer holds.",
            )
        )


def _trigger_scope(
    context: _Context, given: Mapping[str, Json] | None
) -> Mapping[str, Json] | None:
    """The scope of a trigger's expressions: the given one, with what the trigger declares.

    The context of an `event` or a `webhook` has the `payload` type the trigger declares, or
    any value when it declares none; that of a `condition` has the output type of its source
    skill as `value`. These replace the members of the given `trigger`; the other members are
    taken as given. A declared type that does not resolve leaves the expressions only parsed.
    """
    trigger = given.get("trigger") if given is not None else None
    if given is None or not isinstance(trigger, dict):
        return given
    properties = trigger.get("properties")
    properties = dict(properties) if isinstance(properties, dict) else {}
    spec = context.manifest.spec
    kind = spec.get("type")
    member = {"event": "payload", "webhook": "payload", "condition": "value"}.get(str(kind))
    if member is None or member not in properties:
        return given
    if member == "payload":
        declared = context.type_of(spec.get("payload"))
    else:
        source = spec.get("source")
        uses = source.get("uses") if isinstance(source, dict) else None
        target = context.resolve(uses, ("Skill",), "/spec/source/uses", quiet=True)
        declared = context.type_of(target.spec.get("output"), target) if target else None
    if declared is None:
        return None
    properties[member] = declared
    return {**given, "trigger": {**trigger, "properties": properties}}


def _refers_to_a_file(value: Json) -> bool:
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            return True
        return any(_refers_to_a_file(v) for v in value.values())
    if isinstance(value, list):
        return any(_refers_to_a_file(v) for v in value)
    return False


def _error_type(spec_root: Path) -> Json:
    found = inline_document(spec_root, "schemas/common/run.schema.json", "/$defs/error")
    return found if found is not None else {}


class _Package:
    def __init__(
        self, manifests: list[Manifest], files: dict[str, str], unchecked: frozenset[str]
    ) -> None:
        self.manifests = sorted(manifests, key=lambda m: m.source)
        self.files = files
        self.unchecked = unchecked

    def named(self, name: str) -> list[Manifest]:
        return [m for m in self.manifests if m.name == name]


class _Context:
    """What the analysis of one manifest shares."""

    def __init__(
        self,
        package: _Package,
        language: Language,
        result: StaticResult,
        manifest: Manifest,
        error_type: Json,
    ) -> None:
        self.package = package
        self.language = language
        self.result = result
        self.manifest = manifest
        self.error_type = error_type
        self.given_scope: Mapping[str, Json] | None = None

    @property
    def source(self) -> str:
        return self.manifest.source

    def edge(self, at: str, value: Json, pointer: str, target: Json | None, receiver: str) -> None:
        """An edge of this manifest: the value at `pointer`, reported at `at`."""
        if target is not None:
            self.result.edges.append(Edge(self.source, at, value, pointer, target, receiver))

    def typed_edge(self, at: str, source: Json | None, target: Json | None, receiver: str) -> None:
        """An edge of type to type, reported at `at`."""
        if source is not None and target is not None:
            self.result.edges.append(Edge(self.source, at, None, at, target, receiver, source))

    def whole_type(self, value: Json, owner: Manifest | None = None) -> Json | None:
        """A type position as it is written, when it refers to no file; else self-contained.

        The prototype of assignability follows the references of a type to its own `$defs`,
        recursive ones included; a reference to a file of the package is resolved first.
        """
        if value is None:
            return {}
        if not _refers_to_a_file(value):
            return value
        return self.type_of(value, owner)

    def report(self, code: str, message: str, pointer: str, **extra: object) -> None:
        self.result.diagnostics.append(
            make(code, message, self.source, pointer, **extra)  # type: ignore[arg-type]
        )

    def type_of(self, value: Json, owner: Manifest | None = None) -> Json | None:
        """A type position of a manifest, self-contained; `{}` when the position is left out."""
        if value is None:
            return {}
        source = (owner or self.manifest).source
        return inline(value, source, self.package.files)

    # References.

    def resolve(
        self, reference: Json, kinds: tuple[str, ...], pointer: str, *, quiet: bool = False
    ) -> Manifest | None:
        """The manifest a reference resolves to; with `quiet`, nothing is reported."""
        if quiet:
            kept = len(self.result.diagnostics)
            resolved = self.resolve(reference, kinds, pointer)
            del self.result.diagnostics[kept:]
            return resolved
        if not isinstance(reference, str):
            return None
        parts = split_reference(reference)
        if parts is None:
            return None
        name, text = parts
        if len(name) > 63:
            self.report(
                "PGV013",
                f"The name '{name}' is longer than 63 characters.",
                pointer,
                span=(0, len(name)),
                fix="Use a name of at most 63 characters.",
            )
        range_ = parse_range(text)
        if range_ is None:
            return None
        if range_.empty:
            self.report(
                "PGV014",
                f"The range '{text}' admits no version.",
                pointer,
                span=(len(name) + 1, len(reference)),
                fix="Write a range whose lower bound is below its upper bound.",
            )
        if name in self.package.unchecked:
            return None
        named = self.package.named(name)
        of_kind = [m for m in named if m.kind in kinds]
        admitted = [m for m in of_kind if m.version is not None and range_.admits(m.version)]
        if admitted:
            return max(admitted, key=lambda m: cast("Version", m.version).key())
        wanted = " or ".join(kinds)
        if named and not of_kind:
            found = named[0].kind
            self.report(
                "PGV016",
                f"'{name}' is a {found}, but a {wanted} is required here.",
                pointer,
                expected=wanted,
                actual=found,
                fix=f"Use a step or member that takes a {found}, or refer to a {wanted}.",
            )
            return None
        versions = sorted(
            (m.version for m in of_kind if m.version is not None), key=lambda v: v.key()
        )
        listed = ", ".join(f"{v.major}.{v.minor}.{v.patch}" for v in versions)
        candidates = sorted({m.name for m in self.package.manifests if m.kind in kinds})
        suggestion = None if of_kind else closest(name, candidates)
        self.report(
            "PGV015",
            f"No {wanted} named '{name}' with a version in '{text}' is available"
            + (f"; its versions are {listed}." if listed else "."),
            pointer,
            expected=cast("Json", candidates),
            actual=reference,
            fix=(
                f"Refer to an available {wanted}: {', '.join(candidates) or 'none exists'}."
                if suggestion is None
                else f"Refer to '{suggestion}'."
            ),
            **({"replacement": f"{suggestion}@{text}"} if suggestion else {}),
        )
        return None

    # Expressions.

    def check_site(self, site: Site) -> Site:
        self.result.sites[(site.source, site.pointer)] = site
        if site.scope is None or mentions(site.value, site.untyped):
            self._emit(site, self.language.parse_only(site.value))
            return site
        checked = self.language.check(site.value, site.scope)
        site.checked = checked
        found = checked.diagnostics
        if site.member and checked.whole and checked.plain_path:
            # A whole-value plain path that is the value of a member may read a field that
            # may be absent: the member is then left out.
            found = [d for d in found if d.code != "PGX205"]
        rewritten = self._scope_rules(site, found)
        self._emit_json(rewritten)
        site.ok = not rewritten
        if site.ok and site.required is not None:
            if self.language.name == "cel":
                self._position_type(site, checked)
            else:
                self._inferred_position_type(site, checked)
        return site

    def _emit(self, site: Site, found: list[Diagnostic]) -> None:
        self._emit_json([from_expression(d, site.source, site.pointer) for d in found])

    def _emit_json(self, found: list[JsonDiagnostic]) -> None:
        self.result.diagnostics.extend(found)

    def _scope_rules(self, site: Site, found: list[Diagnostic]) -> list[JsonDiagnostic]:
        """Report a read of a step that is not certain to have completed as PGV025 or PGV026."""
        out: list[JsonDiagnostic] = []
        value = site.value
        for item in found:
            rule = self._scope_rule(site, item, value) if item.code == "PGX202" else None
            out.append(rule or from_expression(item, site.source, site.pointer))
        return out

    def _scope_rule(self, site: Site, item: Diagnostic, value: str) -> JsonDiagnostic | None:
        name = value[item.start : item.end]
        before = value[: item.start]
        read = re.search(r"\bsteps\s*\.\s*$", before)
        if read is not None and name in site.known:
            after = re.match(r"\s*\.\s*error\b", value[item.end :])
            if after is not None and name not in site.facts and name in site.handled:
                return self._unknown_failure(site, name, (read.start(), item.end + after.end()))
            return self._not_certain(site, name, (read.start(), item.end), "it is not in scope")
        field_read = re.search(r"\bsteps\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*$", before)
        if field_read is None:
            return None
        step = field_read.group(1)
        span = (field_read.start(), item.end)
        if name == "error" and site.facts.get(step) == "output":
            return self._unknown_failure(site, step, span)
        if name == "output" and site.facts.get(step) == "error":
            return self._not_certain(site, step, span, "it is known here only to have failed")
        return None

    def _not_certain(
        self, site: Site, step: str, span: tuple[int, int], reason: str
    ) -> JsonDiagnostic:
        return make(
            "PGV025",
            f"The step '{step}' is not certain to have completed here: {reason}.",
            site.source,
            site.pointer,
            span=span,
            actual=step,
            fix=f"Read '{step}' only after every path to this step passes through it, "
            "or move the expression.",
        )

    def _unknown_failure(self, site: Site, step: str, span: tuple[int, int]) -> JsonDiagnostic:
        return make(
            "PGV026",
            f"The failure of '{step}' is not known here; it is read only in the step its "
            "onError routes to.",
            site.source,
            site.pointer,
            span=span,
            actual=step,
            fix=f"Read the failure of '{step}' in the step its onError routes to.",
        )

    def _position_type(self, site: Site, checked: Checked) -> None:
        found = checked.expression_type
        if found is None or isinstance(found, t.ErrorT):
            return
        required = site.required
        if required == "bool":
            fits = found == t.BOOL
        elif required == "list":
            fits = isinstance(found, t.ListT)
        elif required == "string":
            fits = t.is_string(found)
        elif required == "text":
            # What an embedded expression of a template may be.
            fits = t.is_string(found) or found in (t.INT, t.DOUBLE, t.BOOL)
        else:
            schema = checked.schema
            fits = found == t.TIMESTAMP or (
                t.is_string(found)
                and isinstance(schema, dict)
                and schema.get("format") == "date-time"
            )
        if fits:
            return
        names = REQUIRED_NAMES
        expression = next(p for p in checked.parts if isinstance(p, Embedded))
        start = expression.offset
        end = start + len(expression.expression)
        self.result.diagnostics.append(
            make(
                "PGV023",
                f"The expression has the type {t.name(found)}, but {names[required or '']} "
                "is required here.",
                site.source,
                site.pointer,
                span=(start, end),
                expected=names[required or ""],
                actual=t.name(found),
                fix=f"Write an expression of type {names[required or '']}.",
            )
        )

    def _inferred_position_type(self, site: Site, checked: Checked) -> None:
        """PGV023 for JSONata and JMESPath, on the kind inferred from the syntax tree.

        A whole value whose kind cannot be inferred is left to the behaviour cases, which check
        the value it gives (`Site.deferred`).
        """
        required = site.required or ""
        expression = next((p for p in checked.parts if isinstance(p, Embedded)), None)
        if expression is None or not checked.whole:
            # As for CEL, the rule is applied to a whole value.
            return
        found = infer(self.language.name, expression.expression, checked.schema)
        if found is None:
            site.deferred = True
            return
        if fits(found, required):
            return
        start = expression.offset
        end = start + len(expression.expression)
        names = REQUIRED_NAMES
        self.result.diagnostics.append(
            make(
                "PGV023",
                f"The expression has the type {found}, but {names[required]} is required here.",
                site.source,
                site.pointer,
                span=(start, end),
                expected=names[required],
                actual=found,
                fix=f"Write an expression of type {names[required]}.",
            )
        )

    def parse_everything(self, value: Json, pointer: str) -> None:
        """Check every expression below a value whose scope is not derived in the given scope.

        Without a given scope the expressions are only parsed.
        """
        scope = dict(self.given_scope) if self.given_scope is not None else None
        for where, text, member in strings(value, pointer):
            required = self._required(where)
            site = Site(self.source, where, text, scope, member and required is None, required)
            self.check_site(site)

    def _required(self, pointer: str) -> str | None:
        """The type a position outside a process requires: a trigger's filter and condition."""
        if self.manifest.kind != "Trigger":
            return None
        if pointer == "/spec/filter":
            return "bool"
        if pointer == "/spec/condition" and self.manifest.spec.get("type") == "condition":
            return "bool"
        return None


def mentions(value: str, names: frozenset[str]) -> bool:
    """Whether an expression may read one of the names: `steps.<id>` or a variable."""
    for name in names:
        if name.startswith("steps."):
            escaped = re.escape(name.removeprefix("steps."))
            pattern = rf"\bsteps\s*(?:\.\s*{escaped}\b|\[\s*['\"]{escaped}['\"])"
        else:
            pattern = rf"(?<![.\w$]){re.escape(name)}\b"
        if re.search(pattern, value):
            return True
    return False


def strings(value: Json, pointer: str, *, member: bool = False) -> Iterator[tuple[str, str, bool]]:
    """Every string below a value that holds an embedded expression, with its location."""
    if isinstance(value, str):
        if "${" in value:
            yield pointer, value, member
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, child(pointer, index))
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, child(pointer, key), member=True)


def _failure_strings(
    failure: dict[str, Json], pointer: str
) -> Iterator[tuple[str, str, bool, str]]:
    """The expression strings of a typed failure, as `_step_strings` gives them.

    The message is a text, the whole of its position; the payload is a value.
    """
    for found, text, _member in strings(failure.get("message"), child(pointer, "message")):
        yield found, text, False, "text"
    for found, text, member in strings(failure.get("payload"), child(pointer, "payload")):
        yield found, text, member, ""


def _step_strings(step: dict[str, Json], pointer: str) -> Iterator[tuple[str, str, bool, str]]:
    """The expression strings of a step outside its sub-graphs, types and failure handler.

    Each is given with the type its position requires (PGV023), or "".
    """
    kind = step.get("kind")
    for key, value in step.items():
        if key in ("kind", "uses", "next", "default", "body", "branches", "form", "onError"):
            continue
        where = child(pointer, key)
        if key in VALUE_KEYS:
            for found, text, member in strings(value, where):
                yield found, text, member, ""
            continue
        if key == "until" and isinstance(value, dict):
            for inner, item in value.items():
                if inner == "payload":
                    continue
                required = {"condition": "bool", "timestamp": "timestamp"}.get(inner, "")
                for found, text, _member in strings(item, child(where, inner)):
                    yield found, text, False, required
            continue
        if kind == "end" and key == "fail" and isinstance(value, dict):
            yield from _failure_strings(value, where)
            continue
        required = ""
        if kind == "map" and key == "items":
            required = "list"
        elif kind == "human" and key in ("title", "instructions"):
            required = "text"
        for found, text, _member in strings(value, where):
            if kind == "branch" and re.fullmatch(r"/cases/[0-9]+/when", found[len(pointer) :]):
                yield found, text, False, "bool"
            elif kind == "human" and key == "assignees":
                yield found, text, False, "string"
            else:
                yield found, text, False, required


@dataclass
class _StepContext:
    id: str
    pointer: str
    step: dict[str, Json]
    graph: str
    facts: Facts | None = None
    items: dict[str, Json | None] = field(default_factory=dict[str, Json | None])


class _ProcessAnalysis:
    """Graphs, facts and scopes of one process, and the check of its expressions."""

    def __init__(self, context: _Context) -> None:
        self.context = context
        self.spec = context.manifest.spec
        self.steps: dict[str, list[_StepContext]] = {}
        self.outputs: dict[str, Json | None] = {}
        self.active: set[str] = set()
        self.input = context.type_of(self.spec.get("input"))
        self.state = context.type_of(self.spec["state"]) if "state" in self.spec else None
        self.has_state = "state" in self.spec

    def run(self) -> None:
        self._collect(self.spec, "/spec")
        self._identifiers()
        for site in strings(self.spec.get("initialState"), "/spec/initialState"):
            where, text, member = site
            scope, untyped = self._base_scope({}, {})
            scope = {"input": scope["input"]}
            self.context.check_site(
                Site(self.context.source, where, text, scope, member, untyped=untyped)
            )
        if "initialState" in self.spec and self.has_state:
            self.context.edge(
                "/spec/initialState",
                self.spec["initialState"],
                "/spec/initialState",
                self.state,
                "the state type",
            )
        self._graph(self.spec, "/spec", {}, {})

    # The steps and their identifiers.

    def _collect(self, graph: dict[str, Json], pointer: str) -> None:
        steps = graph.get("steps")
        if not isinstance(steps, dict):
            return
        for sid, step in steps.items():
            if not isinstance(step, dict):
                continue
            where = child(child(pointer, "steps"), sid)
            self.steps.setdefault(sid, []).append(_StepContext(sid, where, step, pointer))
            body = step.get("body")
            if step.get("kind") == "map" and isinstance(body, dict):
                self._collect(body, child(where, "body"))
            branches = step.get("branches")
            if step.get("kind") == "parallel" and isinstance(branches, dict):
                for name, branch in branches.items():
                    if isinstance(branch, dict):
                        self._collect(branch, child(child(where, "branches"), name))

    def _identifiers(self) -> None:
        for sid, places in self.steps.items():
            if len(places) < 2:
                continue
            for place in places:
                other = next(p.pointer for p in places if p is not place)
                self.context.report(
                    "PGV029",
                    f"The step identifier '{sid}' is used again at {other}.",
                    place.pointer,
                    actual=sid,
                    fix="Rename one of the steps.",
                )

    def _route(self, target: Json, graph: str, pointer: str) -> None:
        if not isinstance(target, str):
            return
        places = self.steps.get(target)
        if not places:
            candidates = sorted(self.steps)
            suggestion = closest(target, candidates)
            self.context.report(
                "PGV030",
                f"No step is named '{target}'.",
                pointer,
                expected=cast("Json", candidates),
                actual=target,
                fix=f"Name an existing step: {', '.join(candidates)}.",
                **({"replacement": suggestion} if suggestion else {}),
            )
        elif all(p.graph != graph for p in places):
            self.context.report(
                "PGV031",
                f"'{target}' is a step of the graph at {places[0].graph}, not of the graph "
                "this step is in.",
                pointer,
                actual=target,
                fix="Route to a step of the same graph; leave a sub-graph through an end step.",
            )

    # Facts.

    @staticmethod
    def _edges(step: dict[str, Json]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        kind = step.get("kind")
        if kind == "branch":
            cases = step.get("cases")
            for case in cases if isinstance(cases, list) else []:
                if isinstance(case, dict) and isinstance(case.get("next"), str):
                    out.append((str(case["next"]), "completion"))
            if isinstance(step.get("default"), str):
                out.append((str(step["default"]), "completion"))
        elif kind != "end" and isinstance(step.get("next"), str):
            out.append((str(step["next"]), "completion"))
        if isinstance(step.get("onError"), str):
            out.append((str(step["onError"]), "failure"))
        return out

    def _facts(
        self, steps: dict[str, dict[str, Json]], start: Json, initial: Facts
    ) -> dict[str, Facts | None]:
        facts: dict[str, Facts | None] = dict.fromkeys(steps)
        changed = True
        while changed:
            changed = False
            for target in steps:
                contributions: list[Facts] = [initial] if target == start else []
                for source, step in steps.items():
                    known = facts[source]
                    if known is None:
                        continue
                    for to, how in self._edges(step):
                        if to != target:
                            continue
                        contributed = dict(known)
                        kind = step.get("kind")
                        if how == "failure":
                            contributed[source] = "error"
                        elif kind in OUTPUT_KINDS:
                            contributed[source] = "output"
                        else:
                            contributed.pop(source, None)
                        contributions.append(contributed)
                if not contributions:
                    continue
                met = dict(contributions[0])
                for other in contributions[1:]:
                    met = {k: v for k, v in met.items() if other.get(k) == v}
                if met != facts[target]:
                    facts[target] = met
                    changed = True
        return facts

    # Graphs and steps.

    def _graph(
        self, graph: dict[str, Json], pointer: str, initial: Facts, items: dict[str, Json | None]
    ) -> Json | None:
        """Analyse a graph; return its result type, or None when it is not known."""
        raw = graph.get("steps")
        steps = (
            {k: v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}
        )
        start = graph.get("start")
        self._route(start, pointer, child(pointer, "start"))
        facts = self._facts(steps, start, initial)
        contexts: list[_StepContext] = []
        for sid, step in steps.items():
            for name, value in self._routes(step):
                self._route(value, pointer, child(child(pointer, "steps"), sid) + name)
            place = next(p for p in self.steps[sid] if p.graph == pointer)
            place.facts = facts[sid]
            place.items = items
            if facts[sid] is None:
                self.context.report(
                    "PGV032",
                    f"The step '{sid}' is never reached from '{start}'.",
                    place.pointer,
                    actual=sid,
                    fix=f"Route to '{sid}' from a step of its graph, or remove it.",
                )
            else:
                contexts.append(place)
        for place in contexts:
            self._step(place)
        ends = sorted(
            (p for p in contexts if p.step.get("kind") == "end" and "output" in p.step),
            key=lambda p: p.id,
        )
        if pointer == "/spec":
            received = self.context.type_of(self.spec.get("output"))
            for end in ends:
                where = child(end.pointer, "output")
                self.context.edge(
                    where, end.step["output"], where, received, "the output type of the process"
                )
        types: list[Json] = []
        for end in ends:
            found = self._value_type(end.step["output"], child(end.pointer, "output"))
            if found is None:
                return None
            if found not in types:
                types.append(found)
        if not types:
            return {}
        return types[0] if len(types) == 1 else {"anyOf": types}

    @staticmethod
    def _routes(step: dict[str, Json]) -> Iterator[tuple[str, Json]]:
        for key in ("next", "default", "onError"):
            if key in step and not (key == "next" and step.get("kind") == "end"):
                yield f"/{key}", step[key]
        cases = step.get("cases")
        if step.get("kind") == "branch" and isinstance(cases, list):
            for index, case in enumerate(cases):
                if isinstance(case, dict):
                    yield f"/cases/{index}/next", case.get("next")

    def _base_scope(
        self, facts: Facts, items: dict[str, Json | None]
    ) -> tuple[dict[str, Json], frozenset[str]]:
        untyped: set[str] = set()
        scope: dict[str, Json] = {}
        if self.input is None:
            untyped.add("input")
        scope["input"] = self.input if self.input is not None else {}
        if self.has_state:
            if self.state is None:
                untyped.add("state")
            scope["state"] = self.state if self.state is not None else {}
        properties: dict[str, Json] = {}
        for sid, how in sorted(facts.items()):
            if how == "error":
                member: Json = self.context.error_type
            else:
                output = self._output(sid)
                if output is None:
                    untyped.add(f"steps.{sid}")
                    output = {}
                member = output
            properties[sid] = {
                "type": "object",
                "properties": {how: member},
                "required": [how],
                "additionalProperties": False,
            }
        scope["steps"] = {
            "type": "object",
            "properties": properties,
            "required": cast("Json", sorted(properties)),
            "additionalProperties": False,
        }
        for name, schema in items.items():
            if schema is None:
                untyped.add(name)
            scope[name] = schema if schema is not None else {}
        return scope, frozenset(untyped)

    def _site(
        self, place: _StepContext, facts: Facts, pointer: str, text: str, member: bool, req: str
    ) -> Site:
        scope, untyped = self._base_scope(facts, place.items)
        given = self.context.given_scope or {}
        # A variable whose type is not derived, such as the item of a map over a filtered list
        # in a language without types, takes the type the task gives it.
        for name in untyped & given.keys():
            scope[name] = given[name]
        untyped = untyped - given.keys()
        return self.context.check_site(
            Site(
                self.context.source,
                pointer,
                text,
                scope,
                member,
                req or None,
                facts=facts,
                known=frozenset(self.steps),
                handled=frozenset(
                    sid
                    for sid, ps in self.steps.items()
                    if isinstance(ps[0].step.get("onError"), str)
                ),
                untyped=untyped,
            )
        )

    def _step(self, place: _StepContext) -> Json | None:
        """Check a step; return its output type, or None when it is not known."""
        if place.pointer in self.outputs:
            return self.outputs[place.pointer]
        if place.pointer in self.active or place.facts is None:
            return None
        self.active.add(place.pointer)
        facts = place.facts
        step = place.step
        kind = step.get("kind")
        target: Manifest | None = None
        if kind in ("skill", "agent", "subprocess"):
            kinds = {"skill": ("Skill",), "agent": ("Agent",), "subprocess": ("Process",)}
            target = self.context.resolve(
                step.get("uses"), kinds[str(kind)], child(place.pointer, "uses")
            )
        sites: dict[str, Site] = {}
        for where, text, member, required in _step_strings(step, place.pointer):
            sites[where] = self._site(place, facts, where, text, member, required)
        failure = step.get("onError")
        if isinstance(failure, dict):
            handler = {**facts, place.id: "error"}
            for where, text, member, required in _failure_strings(
                failure, child(place.pointer, "onError")
            ):
                self._site(place, handler, where, text, member, required)
        if target is not None:
            self._call_edge(place, target)
        if kind == "set":
            self._assign_edges(place)
        output: Json | None = None
        if kind in ("skill", "agent") and target is not None:
            output = self.context.type_of(target.spec.get("output"), target)
        elif kind == "subprocess":
            if step.get("mode") == "detached":
                output = {
                    "type": "object",
                    "properties": {"runId": {"type": "string"}},
                    "required": ["runId"],
                    "additionalProperties": False,
                }
            elif target is not None:
                output = self.context.type_of(target.spec.get("output"), target)
        elif kind == "map":
            output = self._map(place, sites.get(child(place.pointer, "items")))
        elif kind == "parallel":
            output = self._parallel(place)
        elif kind == "wait":
            until = step.get("until")
            if isinstance(until, dict) and until.get("type") == "signal":
                output = self.context.type_of(until.get("payload"))
            else:
                output = _CLOSED_EMPTY
        elif kind == "human":
            output = self.context.type_of(step.get("form"))
        self.active.discard(place.pointer)
        self.outputs[place.pointer] = output
        return output

    def _call_edge(self, place: _StepContext, target: Manifest) -> None:
        """The `with` of a step, received by the input type of what it calls."""
        given = "input" in target.spec or target.kind == "Process"
        received = self.context.type_of(target.spec.get("input"), target) if given else None
        if not given:
            received = _CLOSED_EMPTY
        where = child(place.pointer, "with")
        self.context.edge(
            where if "with" in place.step else place.pointer,
            place.step.get("with", {}),
            where,
            received,
            f"the input type of '{target.name}'",
        )

    def _assign_edges(self, place: _StepContext) -> None:
        """Each value of `assign`, received by its field of the state type."""
        assign = place.step.get("assign")
        state = self.state
        if not isinstance(assign, dict) or not isinstance(state, dict):
            return
        properties = state.get("properties")
        for name, value in assign.items():
            if isinstance(properties, dict) and name in properties:
                where = child(child(place.pointer, "assign"), name)
                self.context.edge(
                    where, value, where, properties[name], f"the field '{name}' of the state"
                )

    def _output(self, sid: str) -> Json | None:
        places = self.steps.get(sid, [])
        return self._step(places[0]) if places else None

    def _map(self, place: _StepContext, items: Site | None) -> Json | None:
        body = place.step.get("body")
        if not isinstance(body, dict):
            return None
        name = str(place.step.get("as", "item"))
        item: Json | None = None
        if items is not None and items.ok and items.checked is not None:
            schema = items.checked.schema
            if isinstance(schema, dict) and isinstance(schema.get("items"), dict):
                item = schema["items"]
            elif isinstance(items.checked.expression_type, t.ListT):
                item = t.to_schema(items.checked.expression_type.elem)
        result = self._graph(
            body, child(place.pointer, "body"), dict(place.facts or {}), {**place.items, name: item}
        )
        return None if result is None else {"type": "array", "items": result}

    def _parallel(self, place: _StepContext) -> Json | None:
        branches = place.step.get("branches")
        if not isinstance(branches, dict):
            return None
        results: dict[str, Json] = {}
        known = True
        for name, branch in branches.items():
            if not isinstance(branch, dict):
                continue
            found = self._graph(
                branch,
                child(child(place.pointer, "branches"), name),
                dict(place.facts or {}),
                place.items,
            )
            known = known and found is not None
            results[name] = found if found is not None else {}
        if not known:
            return None
        if place.step.get("join") == "first":
            return {
                "anyOf": [
                    {
                        "type": "object",
                        "properties": {
                            "branch": {"type": "string", "const": name},
                            "output": result,
                        },
                        "required": ["branch", "output"],
                        "additionalProperties": False,
                    }
                    for name, result in results.items()
                ]
            }
        return {
            "type": "object",
            "properties": results,
            "required": cast("Json", sorted(results)),
            "additionalProperties": False,
        }

    def _value_type(self, value: Json, pointer: str) -> Json | None:
        """The type of a value, as `docs/validation.md` defines it; None when not known."""
        if isinstance(value, dict):
            properties: dict[str, Json] = {}
            for key, item in value.items():
                found = self._value_type(item, child(pointer, key))
                if found is None:
                    return None
                properties[key] = found
            return {
                "type": "object",
                "properties": properties,
                "required": cast("Json", list(properties)),
                "additionalProperties": False,
            }
        if isinstance(value, list):
            types: list[Json] = []
            for index, item in enumerate(value):
                found = self._value_type(item, child(pointer, index))
                if found is None:
                    return None
                types.append(found)
            if not types:
                return {"type": "array", "maxItems": 0}
            return (
                {"type": "array", "items": types[0]}
                if all(x == types[0] for x in types)
                else {"type": "array"}
            )
        if isinstance(value, str):
            site = self.context.result.sites.get((self.context.source, pointer))
            if site is None:
                return {"type": "string", "const": value}
            if not site.ok or site.checked is None:
                return None
            if not site.checked.whole:
                return {"type": "string"}
            return site.checked.schema if site.checked.schema is not None else {}
        if isinstance(value, bool):
            return {"type": "boolean"}
        if isinstance(value, int):
            return {"type": "integer"}
        if isinstance(value, float):
            return {"type": "number"}
        return {"type": "null"}


def _analyse_guardrails(context: _Context) -> None:
    """The edges of the guardrails of an agent: the value checked into the guardrail's input,
    and the guardrail's output into the verdict type."""
    spec = context.manifest.spec
    policy = spec.get("policy")
    guardrails = policy.get("guardrails") if isinstance(policy, dict) else None
    for index, guardrail in enumerate(guardrails if isinstance(guardrails, list) else []):
        if not isinstance(guardrail, dict):
            continue
        where = f"/spec/policy/guardrails/{index}/uses"
        target = context.resolve(guardrail.get("uses"), ("Skill",), where)
        if target is None:
            continue
        checked = guardrail.get("check")
        if checked in ("input", "output"):
            source = context.whole_type(spec.get(checked)) if checked in spec else _CLOSED_EMPTY
            received = (
                context.whole_type(target.spec.get("input"), target)
                if "input" in target.spec
                else _CLOSED_EMPTY
            )
            context.typed_edge(
                where, source, received, f"the input type of the guardrail '{target.name}'"
            )
        output = context.whole_type(target.spec.get("output"), target)
        context.typed_edge(where, output, VERDICT, "the verdict type of a guardrail")


def _analyse_skill(context: _Context) -> None:
    spec = context.manifest.spec
    implementation = spec.get("implementation")
    input_type = context.type_of(spec.get("input"))
    if "input" not in spec:
        input_type = _CLOSED_EMPTY
    untyped = frozenset({"input"}) if input_type is None else frozenset[str]()
    scope_input: Json = input_type if input_type is not None else {}
    if not isinstance(implementation, dict):
        return
    if implementation.get("kind") != "composite":
        for where, text, member in strings(implementation, "/spec/implementation"):
            context.check_site(
                Site(context.source, where, text, {"input": scope_input}, member, untyped=untyped)
            )
        return
    elements = implementation.get("steps")
    elements = elements if isinstance(elements, list) else []
    ids = frozenset(str(e.get("id")) for e in elements if isinstance(e, dict))
    outputs: dict[str, Json] = {}
    missing: set[str] = set()

    def scope() -> dict[str, Json]:
        return {
            "input": scope_input,
            "steps": {
                "type": "object",
                "properties": {
                    sid: {
                        "type": "object",
                        "properties": {"output": output},
                        "required": ["output"],
                        "additionalProperties": False,
                    }
                    for sid, output in outputs.items()
                },
                "required": cast("Json", sorted(outputs)),
                "additionalProperties": False,
            },
        }

    def site(where: str, text: str, member: bool) -> None:
        context.check_site(
            Site(
                context.source,
                where,
                text,
                scope(),
                member,
                facts=dict.fromkeys(outputs, "output"),
                known=ids,
                untyped=untyped | frozenset(missing),
            )
        )

    for index, element in enumerate(elements):
        if not isinstance(element, dict):
            continue
        pointer = child("/spec/implementation/steps", index)
        target = context.resolve(element.get("uses"), ("Skill",), child(pointer, "uses"))
        for where, text, member in strings(element.get("with"), child(pointer, "with")):
            site(where, text, member)
        if target is not None:
            given = "input" in target.spec
            received = context.type_of(target.spec.get("input"), target) if given else None
            context.edge(
                child(pointer, "with") if "with" in element else pointer,
                element.get("with", {}),
                child(pointer, "with"),
                received if given else _CLOSED_EMPTY,
                f"the input type of '{target.name}'",
            )
        sid = str(element.get("id"))
        output = context.type_of(target.spec.get("output"), target) if target else None
        if output is None:
            missing.add(f"steps.{sid}")
            output = {}
        outputs[sid] = output
    for where, text, member in strings(implementation.get("result"), "/spec/implementation/result"):
        site(where, text, member)
    if "result" in implementation:
        context.edge(
            "/spec/implementation/result",
            implementation["result"],
            "/spec/implementation/result",
            context.type_of(spec.get("output")),
            "the output type of the skill",
        )
