"""Packages under examples/packages/: every manifest against the schema of its kind, and
every reference of a package resolved inside the package.

A package is a directory with a descriptor ``processgrid.yaml``. Its manifests are the
files that the descriptor's ``manifests`` selects, or every YAML file of the package but the
descriptor. The ``kind`` of each manifest selects its schema through the example index:
``EvalSuite`` is checked against the schema of ``eval-suite``. The lockfile is checked
against the lockfile schema and every record of a dataset against the record schema.

Beyond the schemas, the references a package makes must resolve inside it: references
``name@range`` to a manifest of a kind the position allows and a version in the range;
``$ref`` to schema files, and the definitions they name; file references; the module of a
TypeScript entrypoint; the connections an environment binds and the local names of
connections that skills, agents and suites use; the channels of an environment, a trigger
and a baseline; the environments, suites and metrics a policy names; exports; and the
packages a lockfile pins, which must be other packages under examples/packages/.
"""

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from pgspec.config import (
    DESCRIPTOR_NAME,
    LOCKFILE_NAME,
    MANIFEST_KINDS,
    PACKAGES_ROOT,
    YAML_SUFFIXES,
)
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import (
    DocumentError,
    JsonValue,
    load_document,
    load_json,
    load_yaml,
    pointer_of,
    read_text,
)
from pgspec.examples import Index, Outcome
from pgspec.findings import Code, Finding
from pgspec.schemas import SchemaSet
from pgspec.versions import Version, parse_version, satisfies

type Parts = tuple[str | int, ...]

_CALLABLE = frozenset({"Skill", "Agent", "Process"})


def schema_name(kind: str) -> str:
    """Return the index name of the schema of a kind: ``EvalSuite`` is ``eval-suite``."""
    return re.sub(r"(?<!^)(?=[A-Z])", "-", kind).lower()


def _obj(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _items(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _str(value: JsonValue) -> str | None:
    return value if isinstance(value, str) else None


def _at(data: JsonValue, parts: Parts) -> JsonValue:
    for part in parts:
        if isinstance(part, int):
            items = _items(data)
            data = items[part] if part < len(items) else None
        else:
            data = _obj(data).get(part)
    return data


@dataclass
class Member:
    """A manifest of a package, with what identifies it."""

    outcome: Outcome
    data: dict[str, JsonValue]
    kind: str
    name: str
    version: Version | None

    @property
    def path(self) -> str:
        """Return the path of the manifest in the repository."""
        return self.outcome.path

    def report(self, code: Code, message: str, parts: Parts = ()) -> None:
        """Attach a finding at ``parts`` of this manifest to its outcome."""
        self.outcome.findings.append(Finding(self.path, code, message, pointer=pointer_of(parts)))

    def unresolved(self, message: str, parts: Parts) -> None:
        """Report a reference that does not resolve inside the package."""
        self.report(Code.PACKAGE_REFERENCE_UNRESOLVED, message, parts)


@dataclass
class Package:
    """One package: its root, its files and its manifests."""

    base: str
    files: set[str]
    descriptor: Member | None = None
    members: list[Member] = field(default_factory=list[Member])

    def of(self, kinds: frozenset[str] | set[str], name: str) -> list[Member]:
        """Return the manifests of the given kinds with the given name."""
        return [m for m in self.members if m.kind in kinds and m.name == name]

    def kind(self, kind: str) -> list[Member]:
        """Return the manifests of one kind."""
        return [m for m in self.members if m.kind == kind]

    def inside(self, directory: str, relative: str) -> str | None:
        """Resolve a relative path against a directory; ``None`` when it leaves the package."""
        joined = posixpath.normpath(posixpath.join(directory, relative))
        return joined if joined.startswith(self.base + "/") else None


@dataclass
class Context:
    """What every package is checked with."""

    root: Path
    files: list[str]
    schemas: SchemaSet
    index: Index
    table: DiagnosticTable


# --------------------------------------------------------------------------- loading


def _validate(context: Context, outcome: Outcome, data: JsonValue, name: str) -> None:
    schema = context.index.schemas.get(name)
    if schema is None:
        message = f"no schema is registered for {name!r} in the index"
        outcome.findings.append(Finding(outcome.path, Code.PACKAGE_FILE_INVALID, message))
        outcome.unevaluated = message
        return
    outcome.schema = schema
    outcome.actual = context.schemas.diagnose(schema, data, context.table)
    outcome.findings.extend(
        Finding(outcome.path, Code.PACKAGE_FILE_INVALID, f"{d.code} {d.message}", pointer=d.pointer)
        for d in outcome.actual
    )


def _load(context: Context, path: str) -> tuple[Outcome, JsonValue | None]:
    outcome = Outcome("package-file", path)
    try:
        return outcome, load_document(context.root / path)
    except DocumentError as error:
        outcome.findings.append(error.finding(path))
        outcome.unevaluated = "the file cannot be read as JSON data"
        return outcome, None


def _member(context: Context, path: str, *, descriptor: bool) -> Member | Outcome:
    """Load and validate one manifest; return its member, or its outcome when it has none."""
    outcome, data = _load(context, path)
    if outcome.unevaluated is not None:
        return outcome
    document = _obj(data)
    kind = _str(document.get("kind"))
    if descriptor and kind != "Package":
        message = f"the descriptor {DESCRIPTOR_NAME} is a manifest of the kind Package"
        outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer="/kind"))
    elif not descriptor and kind == "Package":
        message = f"only the descriptor {DESCRIPTOR_NAME} of a package is a Package manifest"
        outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer="/kind"))
    if kind not in MANIFEST_KINDS:
        message = f"the kind {kind!r} is not a manifest kind, so no schema applies"
        outcome.findings.append(Finding(path, Code.PACKAGE_FILE_INVALID, message, pointer=""))
        outcome.unevaluated = message
        return outcome
    _validate(context, outcome, data, schema_name(kind))
    metadata = _obj(document.get("metadata"))
    name = _str(metadata.get("name")) or ""
    version = _str(metadata.get("version"))
    return Member(outcome, document, kind, name, parse_version(version) if version else None)


def _manifest_paths(package: Package, member: Member) -> list[str]:
    """Return the manifests the descriptor selects, reporting paths that select nothing."""
    listed = member.data.get("spec")
    entries = _obj(listed).get("manifests")
    descriptor = f"{package.base}/{DESCRIPTOR_NAME}"
    if not isinstance(entries, list):
        return sorted(f for f in package.files if f.endswith(YAML_SUFFIXES) and f != descriptor)
    selected: list[str] = []
    for position, entry in enumerate(entries):
        if not isinstance(entry, str):
            continue
        full = f"{package.base}/{entry}"
        if full in package.files:
            selected.append(full)
            continue
        found = sorted(
            f for f in package.files if f.startswith(full + "/") and f.endswith(YAML_SUFFIXES)
        )
        if not found:
            message = f"{entry!r} is neither a file nor a directory of manifests of the package"
            member.report(Code.PACKAGE_MALFORMED, message, ("spec", "manifests", position))
        selected.extend(found)
    return sorted(set(selected) - {descriptor})


# --------------------------------------------------------------------------- references


def _walk(value: JsonValue, parts: Parts = ()) -> Iterator[tuple[Parts, JsonValue]]:
    yield parts, value
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _walk(item, (*parts, key))
    elif isinstance(value, list):
        for position, item in enumerate(value):
            yield from _walk(item, (*parts, position))


def _check_files(package: Package, member: Member) -> None:
    directory = posixpath.dirname(member.path)
    for parts, value in _walk(member.data):
        if not isinstance(value, dict) or set(value) != {"file"}:
            continue
        relative = _str(value["file"])
        if relative is None:
            continue
        target = package.inside(directory, relative)
        if target is None:
            member.unresolved(f"the file {relative!r} lies outside the package", (*parts, "file"))
        elif target not in package.files:
            member.unresolved(f"the file {relative!r} does not exist", (*parts, "file"))


def _steps(steps: JsonValue, parts: Parts) -> Iterator[tuple[Parts, dict[str, JsonValue]]]:
    """Yield every step of a graph's steps, sub-graphs included."""
    for identifier, step in _obj(steps).items():
        here = (*parts, identifier)
        body = _obj(step)
        yield here, body
        yield from _steps(_obj(body.get("body")).get("steps"), (*here, "body", "steps"))
        for branch, graph in _obj(body.get("branches")).items():
            yield from _steps(_obj(graph).get("steps"), (*here, "branches", branch, "steps"))


def _process_type_positions(spec: dict[str, JsonValue]) -> Iterator[Parts]:
    for name, declaration in _obj(spec.get("errors")).items():
        if "payload" in _obj(declaration):
            yield ("errors", name, "payload")
    for parts, step in _steps(spec.get("steps"), ("steps",)):
        if "form" in step:
            yield (*parts, "form")
        if "payload" in _obj(step.get("until")):
            yield (*parts, "until", "payload")


def _package_type_positions(spec: dict[str, JsonValue]) -> Iterator[Parts]:
    for name in _obj(spec.get("connectionTypes")):
        yield ("connectionTypes", name, "configuration")
    for name, declaration in _obj(spec.get("triggerTypes")).items():
        for key in ("config", "context"):
            if key in _obj(declaration):
                yield ("triggerTypes", name, key)


def _type_positions(member: Member) -> Iterator[Parts]:
    """Yield the members of ``spec`` whose values are types."""
    spec = _obj(member.data.get("spec"))
    if member.kind in _CALLABLE:
        yield from ((key,) for key in ("input", "output", "state") if key in spec)
    if member.kind == "Process":
        yield from _process_type_positions(spec)
    if member.kind == "Trigger" and "payload" in spec:
        yield ("payload",)
    if member.kind == "Package":
        yield from _package_type_positions(spec)


def _definition_exists(root: JsonValue, fragment: str) -> bool:
    match = re.fullmatch(r"/\$defs/([A-Za-z][A-Za-z0-9_.-]*)", fragment)
    return match is not None and match[1] in _obj(_obj(root).get("$defs"))


def _references_of(schema: JsonValue) -> Iterator[str]:
    for _parts, value in _walk(schema):
        reference = _str(_obj(value).get("$ref"))
        if reference is not None:
            yield reference


@dataclass
class _Schemas:
    """Resolves the references to schema files of one package, reading each file once."""

    package: Package
    root: Path
    loaded: dict[str, JsonValue | None] = field(default_factory=dict[str, JsonValue | None])

    def load(self, path: str) -> JsonValue | None:
        """Return the JSON document at ``path``, or ``None`` when it is not one."""
        if path not in self.loaded:
            try:
                self.loaded[path] = load_json(read_text(self.root / path))
            except DocumentError:
                self.loaded[path] = None
        return self.loaded[path]

    def _file(self, path: str, directory: str) -> tuple[str, JsonValue] | str:
        """Return the path and the document of a schema file, or what is wrong with it."""
        target = self.package.inside(directory, path)
        if target is None:
            return f"the schema file {path!r} lies outside the package"
        if target not in self.package.files:
            return f"the schema file {path!r} does not exist"
        schema = self.load(target)
        if schema is None:
            return f"the schema file {path!r} is not a JSON document"
        return target, schema

    def problem(
        self, reference: str, directory: str, root: JsonValue, seen: set[str]
    ) -> str | None:
        """Resolve a ``$ref`` and the references of the files it leads to; return a problem."""
        path, _, fragment = reference.partition("#")
        if not path:
            missing = fragment and not _definition_exists(root, fragment)
            return f"{reference!r} names no definition of its schema" if missing else None
        found = self._file(path, directory)
        if isinstance(found, str):
            return found
        target, schema = found
        if fragment and not _definition_exists(schema, fragment):
            return f"{reference!r} names no definition of {path!r}"
        if target in seen:
            return None
        seen.add(target)
        for inner in _references_of(schema):
            problem = self.problem(inner, posixpath.dirname(target), schema, seen)
            if problem is not None:
                return f"{problem}, in {target.removeprefix(self.package.base + '/')}"
        return None


def _check_types(schemas: _Schemas, member: Member) -> None:
    directory = posixpath.dirname(member.path)
    spec = _obj(member.data.get("spec"))
    for position in _type_positions(member):
        root = _at(spec, position)
        for parts, value in _walk(root):
            reference = _str(_obj(value).get("$ref"))
            if reference is None:
                continue
            problem = schemas.problem(reference, directory, root, set())
            if problem is not None:
                member.unresolved(problem, ("spec", *position, *parts, "$ref"))


type Use = tuple[Parts, str, frozenset[str]]

_STEP_KINDS = {
    "skill": _CALLABLE,
    "agent": frozenset({"Agent"}),
    "subprocess": frozenset({"Process"}),
}


def _named(parts: Parts, value: JsonValue, kinds: frozenset[str]) -> Iterator[Use]:
    if isinstance(value, str):
        yield parts, value, kinds


def _process_uses(spec: dict[str, JsonValue]) -> Iterator[Use]:
    for parts, step in _steps(spec.get("steps"), ("spec", "steps")):
        kinds = _STEP_KINDS.get(_str(step.get("kind")) or "")
        if kinds is not None:
            yield from _named((*parts, "uses"), step.get("uses"), kinds)


def _skill_uses(spec: dict[str, JsonValue]) -> Iterator[Use]:
    implementation = _obj(spec.get("implementation"))
    if implementation.get("kind") != "composite":
        return
    for position, element in enumerate(_items(implementation.get("steps"))):
        parts = ("spec", "implementation", "steps", position, "uses")
        yield from _named(parts, _obj(element).get("uses"), _CALLABLE)


def _agent_uses(spec: dict[str, JsonValue]) -> Iterator[Use]:
    for position, uses in enumerate(_items(spec.get("skills"))):
        yield from _named(("spec", "skills", position), uses, _CALLABLE)
    guardrails = _items(_obj(spec.get("policy")).get("guardrails"))
    for position, guardrail in enumerate(guardrails):
        parts = ("spec", "policy", "guardrails", position, "uses")
        yield from _named(parts, _obj(guardrail).get("uses"), _CALLABLE)


def _trigger_uses(spec: dict[str, JsonValue]) -> Iterator[Use]:
    if spec.get("type") == "condition":
        uses = _obj(spec.get("source")).get("uses")
        yield from _named(("spec", "source", "uses"), uses, frozenset({"Skill"}))


def _suite_uses(spec: dict[str, JsonValue]) -> Iterator[Use]:
    target = _obj(spec.get("target"))
    kind = "Process" if target.get("kind") == "process" else "Agent"
    yield from _named(("spec", "target", "uses"), target.get("uses"), frozenset({kind}))
    for name, metric in _obj(spec.get("metrics")).items():
        parts = ("spec", "metrics", name, "uses")
        yield from _named(parts, _obj(metric).get("uses"), frozenset({"Skill"}))


_USES = {
    "Process": _process_uses,
    "Skill": _skill_uses,
    "Agent": _agent_uses,
    "Trigger": _trigger_uses,
    "EvalSuite": _suite_uses,
}


def _check_uses(package: Package, member: Member) -> None:
    uses = _USES.get(member.kind)
    if uses is None:
        return
    for parts, reference, kinds in uses(_obj(member.data.get("spec"))):
        name, _, version_range = reference.partition("@")
        matching = [
            m
            for m in package.of(kinds, name)
            if m.version is not None and satisfies(m.version, version_range)
        ]
        allowed = " or ".join(sorted(kinds))
        if not matching:
            message = f"{reference!r} resolves to no {allowed} of the package"
            member.unresolved(message, parts)
        elif len({m.kind for m in matching}) > 1:
            found = ", ".join(sorted({m.kind for m in matching}))
            member.unresolved(f"{reference!r} is ambiguous: it matches a {found}", parts)


def _check_entrypoint(package: Package, member: Member) -> None:
    implementation = _obj(_obj(member.data.get("spec")).get("implementation"))
    entrypoint = _str(implementation.get("entrypoint"))
    if member.kind != "Skill" or implementation.get("runtime") != "typescript" or not entrypoint:
        return
    module = entrypoint.partition(":")[0]
    target = package.inside(package.base, module)
    if target is None or target not in package.files:
        message = f"the module {module!r} of the entrypoint is not a file of the package"
        member.unresolved(message, ("spec", "implementation", "entrypoint"))


def _check_skill_connections(member: Member) -> None:
    spec = _obj(member.data.get("spec"))
    implementation = _obj(spec.get("implementation"))
    names = _obj(spec.get("connections"))
    for parts in (("model", "connection"), ("endpoint", "connection")):
        local = _str(_at(implementation, parts))
        if local is not None and local not in names:
            message = f"the connection {local!r} is not a key of the connections of the skill"
            member.unresolved(message, ("spec", "implementation", *parts))


def _needed_connections(package: Package) -> Iterator[tuple[Member, str, str]]:
    """Yield every local connection name a manifest uses, with the type it requires."""
    for member in package.members:
        spec = _obj(member.data.get("spec"))
        if member.kind == "Skill":
            for name, kind in _obj(spec.get("connections")).items():
                if isinstance(kind, str):
                    yield member, name, kind
        model = _str(_obj(spec.get("model")).get("connection"))
        if member.kind == "Agent" and model is not None:
            yield member, model, "model-provider"
        judge = _str(_obj(spec.get("judge")).get("connection"))
        if member.kind == "EvalSuite" and judge is not None:
            yield member, judge, "model-provider"


def _check_environment(package: Package, environment: Member) -> None:
    spec = _obj(environment.data.get("spec"))
    bindings = _obj(spec.get("connections"))
    types: dict[str, str | None] = {}
    for local, binding in bindings.items():
        name = _str(_obj(binding).get("connection")) or ""
        found = package.of({"Connection"}, name)
        if not found:
            message = f"{name!r} names no Connection of the package"
            environment.unresolved(message, ("spec", "connections", local, "connection"))
        else:
            types[local] = _str(_obj(found[0].data.get("spec")).get("type"))
    for user, local, kind in _needed_connections(package):
        if local not in bindings:
            message = f"the connection {local!r} that {user.kind} {user.name!r} uses is not bound"
            environment.unresolved(message, ("spec", "connections"))
        elif local in types and types[local] != kind:
            message = (
                f"{local!r} is bound to a connection of the type {types[local]!r}, "
                f"but {user.kind} {user.name!r} needs {kind!r}"
            )
            environment.unresolved(message, ("spec", "connections", local, "connection"))
    channels = _obj(spec.get("channels"))
    for group, kind in (("processes", "Process"), ("agents", "Agent")):
        for name, pointers in _obj(channels.get(group)).items():
            versions = {m.version for m in package.of({kind}, name)}
            if not versions:
                message = f"{name!r} names no {kind} of the package"
                environment.unresolved(message, ("spec", "channels", group, name))
                continue
            for channel, text in _obj(pointers).items():
                version = parse_version(_str(text) or "")
                if version not in versions:
                    message = f"the package has no version {text!r} of {kind} {name!r}"
                    environment.unresolved(message, ("spec", "channels", group, name, channel))


def _channel_exists(package: Package, group: str, name: str, channel: str) -> bool:
    environments = package.kind("Environment")
    if not environments:
        return True
    return any(
        channel in _obj(_at(e.data, ("spec", "channels", group, name))) for e in environments
    )


def _check_trigger(package: Package, trigger: Member) -> None:
    spec = _obj(trigger.data.get("spec"))
    process = _str(_obj(spec.get("target")).get("process"))
    channel = _str(_obj(spec.get("target")).get("channel"))
    if process is not None and not package.of({"Process"}, process):
        trigger.unresolved(f"{process!r} names no Process of the package", ("spec", "target"))
    elif (
        process is not None
        and channel is not None
        and not _channel_exists(package, "processes", process, channel)
    ):
        message = f"no environment of the package has the channel {channel!r} of {process!r}"
        trigger.unresolved(message, ("spec", "target", "channel"))
    watched = _str(spec.get("process"))
    if spec.get("type") == "state" and watched is not None and not package.of({"Process"}, watched):
        trigger.unresolved(f"{watched!r} names no Process of the package", ("spec", "process"))


def _check_suite(package: Package, context: Context, suite: Member) -> None:
    spec = _obj(suite.data.get("spec"))
    target = _obj(spec.get("target"))
    name = (_str(target.get("uses")) or "").partition("@")[0]
    group = "processes" if target.get("kind") == "process" else "agents"
    channel = _str(_obj(spec.get("baseline")).get("channel"))
    if channel is not None and not _channel_exists(package, group, name, channel):
        message = f"no environment of the package has the channel {channel!r} of {name!r}"
        suite.unresolved(message, ("spec", "baseline", "channel"))
    relative = _str(_obj(spec.get("dataset")).get("file"))
    if relative is None:
        return
    dataset = package.inside(posixpath.dirname(suite.path), relative)
    if dataset is not None and dataset in package.files:
        suite.outcome.findings.extend(_check_dataset(context, dataset))


def _check_dataset(context: Context, path: str) -> list[Finding]:
    """Check a dataset in JSON Lines: one record per line, each valid, identifiers unique."""
    schema = context.index.schemas.get("eval-record")
    try:
        text = read_text(context.root / path)
    except DocumentError as error:
        return [error.finding(path)]
    lines = text.split("\n")
    findings: list[Finding] = []
    if not text.endswith("\n") or "" in lines[:-1] or text == "\n":
        message = "a dataset has at least one record, one on every line, each ended by a line feed"
        findings.append(Finding(path, Code.PACKAGE_MALFORMED, message))
    seen: dict[str, int] = {}
    for number, line in enumerate(lines[:-1], start=1):
        if not line:
            continue
        try:
            record = load_json(line)
        except DocumentError as error:
            findings.append(Finding(path, error.code, error.message, line=number))
            continue
        if schema is not None:
            findings.extend(
                Finding(
                    path,
                    Code.PACKAGE_FILE_INVALID,
                    f"{d.code} {d.message} at {d.pointer!r}",
                    line=number,
                )
                for d in context.schemas.diagnose(schema, record, context.table)
            )
        identifier = _str(_obj(record).get("id"))
        if identifier is not None and identifier in seen:
            message = f"the record id {identifier!r} is also that of line {seen[identifier]}"
            findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, line=number))
        elif identifier is not None:
            seen[identifier] = number
    return findings


def _check_policy(package: Package, policy: Member) -> None:
    spec = _obj(policy.data.get("spec"))
    for position, name in enumerate(_items(spec.get("environments"))):
        if isinstance(name, str) and not package.of({"Environment"}, name):
            message = f"{name!r} names no Environment of the package"
            policy.unresolved(message, ("spec", "environments", position))
    gates = _obj(spec.get("gates"))
    named: list[tuple[Parts, str]] = []
    for gate in ("evaluation", "performance"):
        for position, name in enumerate(_items(_obj(gates.get(gate)).get("suites"))):
            if isinstance(name, str):
                named.append((("spec", "gates", gate, "suites", position), name))
    drift = _obj(gates.get("drift"))
    suite = _str(drift.get("suite"))
    if suite is not None:
        named.append((("spec", "gates", "drift", "suite"), suite))
    for parts, name in named:
        if not package.of({"EvalSuite"}, name):
            policy.unresolved(f"{name!r} names no EvalSuite of the package", parts)
    suites = package.of({"EvalSuite"}, suite or "")
    metrics = _obj(_at(suites[0].data, ("spec", "metrics"))) if suites else {}
    for position, metric in enumerate(_items(drift.get("metrics"))):
        if suites and isinstance(metric, str) and metric not in metrics:
            message = f"{metric!r} is not a metric of the suite {suite!r}"
            policy.unresolved(message, ("spec", "gates", "drift", "metrics", position))


_EXPORTS = {
    "skills": "Skill",
    "agents": "Agent",
    "processes": "Process",
    "connections": "Connection",
    "evalSuites": "EvalSuite",
}


def _check_exports(package: Package, descriptor: Member) -> None:
    exports = _obj(_at(descriptor.data, ("spec", "exports")))
    for group, names in exports.items():
        kind = _EXPORTS.get(group, "")
        for position, name in enumerate(_items(names)):
            if isinstance(name, str) and not package.of({kind}, name):
                message = f"{name!r} names no {kind} of the package"
                descriptor.unresolved(message, ("spec", "exports", group, position))


# --------------------------------------------------------------------------- lockfile


@dataclass(frozen=True)
class Sibling:
    """A package under examples/packages/, as a lockfile can pin it."""

    version: Version | None
    dependencies: dict[str, str]


def _dependencies(descriptor: Member | None) -> dict[str, str]:
    if descriptor is None:
        return {}
    found = _obj(_at(descriptor.data, ("spec", "dependencies")))
    return {name: text for name, text in found.items() if isinstance(text, str)}


def _graph(siblings: dict[str, Sibling], direct: dict[str, str]) -> set[str]:
    reached: set[str] = set()
    waiting = list(direct)
    while waiting:
        name = waiting.pop()
        if name in reached:
            continue
        reached.add(name)
        if name in siblings:
            waiting.extend(siblings[name].dependencies)
    return reached


def _check_lockfile(
    context: Context, package: Package, siblings: dict[str, Sibling]
) -> Outcome | None:
    descriptor = package.descriptor
    direct = _dependencies(descriptor)
    path = f"{package.base}/{LOCKFILE_NAME}"
    if path not in package.files:
        if direct and descriptor is not None:
            message = f"a package with dependencies has the lockfile {LOCKFILE_NAME}"
            descriptor.report(Code.PACKAGE_MALFORMED, message, ("spec", "dependencies"))
        return None
    outcome = Outcome("package-file", path)
    try:
        lockfile = load_yaml(read_text(context.root / path))
    except DocumentError as error:
        outcome.findings.append(error.finding(path))
        outcome.unevaluated = "the file cannot be read as JSON data"
        return outcome
    _validate(context, outcome, lockfile, "lockfile")
    data = _obj(lockfile)
    name = descriptor.name if descriptor is not None else None
    if name is not None and data.get("package") != name:
        message = f"the lockfile names the package {name!r} of its descriptor"
        outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer="/package"))
    locked = _obj(data.get("packages"))
    expected = _graph(siblings, direct)
    for missing in sorted(expected - set(locked)):
        message = f"the lockfile pins every package of the graph, and not {missing!r}"
        outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer="/packages"))
    for extra in sorted(set(locked) - expected):
        message = f"{extra!r} is not a package of the dependency graph"
        pointer = pointer_of(["packages", extra])
        outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer=pointer))
    for dependency, entry in locked.items():
        text = _str(_obj(entry).get("version")) or ""
        version = parse_version(text)
        pointer = pointer_of(["packages", dependency, "version"])
        sibling = siblings.get(dependency)
        if sibling is None:
            message = f"{dependency!r} is not a package under {PACKAGES_ROOT}"
            outcome.findings.append(
                Finding(path, Code.PACKAGE_REFERENCE_UNRESOLVED, message, pointer=pointer)
            )
        elif version is None or sibling.version != version:
            message = f"the package {dependency!r} under {PACKAGES_ROOT} is not version {text!r}"
            outcome.findings.append(
                Finding(path, Code.PACKAGE_REFERENCE_UNRESOLVED, message, pointer=pointer)
            )
        if (
            version is not None
            and dependency in direct
            and not satisfies(version, direct[dependency])
        ):
            message = f"{text!r} does not satisfy the range {direct[dependency]!r}"
            outcome.findings.append(Finding(path, Code.PACKAGE_MALFORMED, message, pointer=pointer))
    return outcome


# --------------------------------------------------------------------------- the check


def _descriptors(files: list[str]) -> list[str]:
    return [
        f
        for f in files
        if f.startswith(PACKAGES_ROOT + "/") and posixpath.basename(f) == DESCRIPTOR_NAME
    ]


def _check_references(package: Package, context: Context) -> None:
    everything = [*package.members, *([package.descriptor] if package.descriptor else [])]
    schemas = _Schemas(package, context.root)
    for member in everything:
        _check_files(package, member)
        _check_types(schemas, member)
        _check_uses(package, member)
        _check_entrypoint(package, member)
        if member.kind == "Skill":
            _check_skill_connections(member)
        elif member.kind == "Environment":
            _check_environment(package, member)
        elif member.kind == "Trigger":
            _check_trigger(package, member)
        elif member.kind == "EvalSuite":
            _check_suite(package, context, member)
        elif member.kind == "Policy":
            _check_policy(package, member)
    if package.descriptor is not None:
        _check_exports(package, package.descriptor)


def check_packages(
    root: Path, files: list[str], schemas: SchemaSet, index: Index, table: DiagnosticTable | None
) -> list[Outcome]:
    """Check every package under examples/packages/; return one outcome per file checked."""
    descriptors = _descriptors(files)
    if table is None:
        # Without the diagnostics table nothing can be validated; the table is reported.
        reason = "the diagnostics table could not be loaded"
        return [Outcome("package-file", path, unevaluated=reason) for path in descriptors]
    context = Context(root, files, schemas, index, table)
    bases = [posixpath.dirname(d) for d in descriptors]
    packages: list[Package] = []
    outcomes: list[Outcome] = []
    for base in bases:
        package = Package(base, {f for f in files if f.startswith(base + "/")})
        packages.append(package)
        loaded = _member(context, f"{base}/{DESCRIPTOR_NAME}", descriptor=True)
        if isinstance(loaded, Outcome):
            outcomes.append(loaded)
            continue
        package.descriptor = loaded
        outcomes.append(loaded.outcome)
        for other in bases:
            if other != base and other.startswith(base + "/"):
                message = "a package does not contain another package"
                loaded.report(Code.PACKAGE_MALFORMED, f"{message}: {other}")
        for path in _manifest_paths(package, loaded):
            member = _member(context, path, descriptor=False)
            if isinstance(member, Outcome):
                outcomes.append(member)
            else:
                package.members.append(member)
                outcomes.append(member.outcome)
    siblings = {
        p.descriptor.name: Sibling(p.descriptor.version, _dependencies(p.descriptor))
        for p in packages
        if p.descriptor is not None
    }
    for package in packages:
        _check_references(package, context)
        lockfile = _check_lockfile(context, package, siblings)
        if lockfile is not None:
            outcomes.append(lockfile)
    return outcomes
