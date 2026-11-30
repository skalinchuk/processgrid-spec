"""The pins of the decide cases, computed from the manifests each case gives.

A decide case gives the manifests of a run and its history, whose `run.started` pins the
process and every reference the run can reach to a version and a content digest
(semantics/interpreter.md, I-RUN-1). An engine gives its interpreter the manifest whose
digest is the pinned one (I-DECIDE-5), so a case can be replayed only when every pin is
the digest of a manifest it gives. This module computes the pins from the manifests and
their files by the digest rule of docs/versioning.md, independently of what the
interpreter would decide, and

- checks a case: the process and every resolution of `run.started`, and every pin that an
  event or an expected command carries, against the manifests (`PGC007` to `PGC009`);
- rewrites a case so that its pins are what the manifests give (`pgspec pins`).

A reference resolves among the manifests of the case of a kind its position admits. The
version an existing resolution chose is kept when the manifest is given and satisfies the
range, because a run pins what its lockfile chose, which need not be the highest version;
a missing resolution takes the highest satisfying version of the referring package, and
otherwise that of the one other package that holds the name. A case that needs the
visibility rules of packages to decide between two packages is reported, not guessed.
"""

import base64
import copy
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path, PurePosixPath

import yaml

from pgspec.config import CASE_SUITE_ROOT, DATA_SUFFIXES
from pgspec.documents import DocumentError, JsonValue, json_equal, load_json, load_yaml, read_text
from pgspec.findings import Code, Finding
from pgspec.versions import parse_version, satisfies

# The package of the manifests of a case that has neither `packages` nor a package in the
# process of its `run.started`: only a rewrite of an older case needs it.
DEFAULT_PACKAGE = "lab-analysis"
PINNED_KINDS = ("Skill", "Agent", "Process")
# A skill, an agent or a process may stand in the place of a skill where a manifest calls
# one (docs/manifests/agent.md, docs/manifests/skill.md).
_CALLABLE = PINNED_KINDS
# The members of an event or a command, other than those of `run.started`, that hold a pin.
PIN_MEMBERS = ("uses", "skill", "process")
_SEGMENT = re.compile(
    r"^(?P<step>[a-z][a-zA-Z0-9]*)#[1-9][0-9]*(?:\[[0-9]+\]|\.(?P<branch>[a-z][a-zA-Z0-9]*))?$"
)

type Json = dict[str, JsonValue]


class DigestError(Exception):
    """A manifest has no digest: a number without an exact canonical form, a missing file."""


# --- The digest rule ---------------------------------------------------------------------


def _number(value: int | Decimal) -> str:
    exact = Decimal(value)
    nearest = float(exact)
    shortest = Decimal(repr(nearest))
    if shortest != exact:
        raise DigestError(f"the number {value} does not survive the round trip of RFC 8785")
    if nearest == 0:
        return "0"
    sign = "-" if nearest < 0 else ""
    _, digit_tuple, exponent = abs(shortest).normalize().as_tuple()
    if not isinstance(exponent, int):  # a finite number always has an integer exponent
        raise DigestError(f"the number {value} is not finite")
    digits = "".join(str(digit) for digit in digit_tuple)
    count = len(digits)
    point = count + exponent
    if count <= point <= 21:
        text = digits + "0" * (point - count)
    elif 0 < point <= 21:
        text = digits[:point] + "." + digits[point:]
    elif -6 < point <= 0:
        text = "0." + "0" * -point + digits
    else:
        mantissa = digits[0] + ("." + digits[1:] if count > 1 else "")
        power = point - 1
        text = f"{mantissa}e{'+' if power > 0 else '-'}{abs(power)}"
    return sign + text


def canonical(value: JsonValue) -> str:
    """Serialise JSON data by RFC 8785; raise ``DigestError`` for a number without a form."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | Decimal):
        return _number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    members = sorted(value.items(), key=lambda member: member[0].encode("utf-16-be"))
    return "{" + ",".join(f"{canonical(key)}:{canonical(item)}" for key, item in members) + "}"


def sha256(data: bytes) -> str:
    """Return the digest of bytes in the form `sha256:<hex>`."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _file_bytes(content: JsonValue) -> bytes | None:
    if isinstance(content, str):
        return content.encode("utf-8")
    if isinstance(content, dict) and isinstance(content.get("base64"), str):
        return base64.b64decode(str(content["base64"]))
    return None


def _references_to_files(value: JsonValue) -> Iterator[str]:
    """Yield every path that ``value`` refers to: file references and schema `$ref`s."""
    if isinstance(value, list):
        for item in value:
            yield from _references_to_files(item)
    elif isinstance(value, dict):
        file = value.get("file")
        # A file reference, or the `source` of a code skill, whose `include` lists more.
        if isinstance(file, str) and not set(value) - {"file", "include"}:
            yield file
        reference = value.get("$ref")
        if isinstance(reference, str) and not reference.startswith("#"):
            yield reference.split("#", 1)[0]
        for item in value.values():
            yield from _references_to_files(item)


def _normalise(path: PurePosixPath) -> str:
    parts: list[str] = []
    for part in path.parts:
        if part == "..":
            if not parts or parts[-1] == "..":
                parts.append(part)
            else:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


def manifest_digest(key: str, manifest: JsonValue, files: Json) -> str:
    """Return the digest of the manifest at ``key`` with the files of the case it refers to."""
    base = PurePosixPath(key).parent
    digests: dict[str, JsonValue] = {}
    pending = [(written, base) for written in _references_to_files(manifest)]
    while pending:
        written, directory = pending.pop()
        location = _normalise(directory / written)
        relative = _relative(location, base)
        if relative in digests:
            continue
        content = _file_bytes(files.get(location))
        if content is None:
            raise DigestError(f"the manifest refers to '{location}', which the case does not give")
        digests[relative] = sha256(content)
        if location.endswith(".json"):
            try:
                schema = load_json(content.decode("utf-8"))
            except (DocumentError, UnicodeDecodeError):
                continue
            parent = PurePosixPath(location).parent
            pending.extend((inner, parent) for inner in _references_to_files(schema))
    return sha256(canonical({"manifest": manifest, "files": digests}).encode("utf-8"))


def _relative(location: str, base: PurePosixPath) -> str:
    target = PurePosixPath(location).parts
    origin = base.parts
    common = 0
    while common < min(len(target), len(origin)) and target[common] == origin[common]:
        common += 1
    return "/".join([".."] * (len(origin) - common) + list(target[common:]))


# --- The manifests of a case ---------------------------------------------------------------


@dataclass(frozen=True)
class Supplied:
    """A manifest a case gives: where, in which package, and its identity and digest."""

    key: str
    package: str
    kind: str
    name: str
    version: str
    manifest: Json
    digest: str | None
    problem: str | None = None

    def pin(self) -> Json:
        """Return the pin of this manifest: kind, package, name, version and digest."""
        return {
            "kind": self.kind,
            "package": self.package,
            "name": self.name,
            "version": self.version,
            "digest": self.digest or "",
        }


@dataclass(frozen=True)
class Reference:
    """A reference a manifest writes, with the kinds its position admits and where it is."""

    written: str
    kinds: tuple[str, ...]
    pointer: str


def _steps(graph: JsonValue, pointer: str) -> Iterator[tuple[str, str, Json]]:
    """Yield every step of a graph and its sub-graphs, with its identifier and pointer."""
    steps = graph.get("steps") if isinstance(graph, dict) else None
    if not isinstance(steps, dict):
        return
    for identifier, step in steps.items():
        if not isinstance(step, dict):
            continue
        here = f"{pointer}/steps/{identifier}"
        yield identifier, here, step
        if step.get("kind") == "map":
            yield from _steps(step.get("body"), here + "/body")
        branches = step.get("branches") if step.get("kind") == "parallel" else None
        if isinstance(branches, dict):
            for name, branch in branches.items():
                yield from _steps(branch, f"{here}/branches/{name}")


_STEP_KINDS = {"skill": ("Skill",), "agent": ("Agent",), "subprocess": ("Process",)}


def _list(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


def _process_references(spec: Json) -> list[Reference]:
    found: list[Reference] = []
    for _, pointer, step in _steps(spec, "/spec"):
        kinds = _STEP_KINDS.get(str(step.get("kind")))
        if kinds is not None and isinstance(step.get("uses"), str):
            found.append(Reference(str(step["uses"]), kinds, pointer + "/uses"))
    return found


def _agent_references(spec: Json) -> list[Reference]:
    found = [
        Reference(item, _CALLABLE, f"/spec/skills/{index}")
        for index, item in enumerate(_list(spec.get("skills")))
        if isinstance(item, str)
    ]
    policy = spec.get("policy")
    guardrails = _list(policy.get("guardrails") if isinstance(policy, dict) else None)
    for index, item in enumerate(guardrails):
        if isinstance(item, dict) and isinstance(item.get("uses"), str):
            pointer = f"/spec/policy/guardrails/{index}/uses"
            found.append(Reference(str(item["uses"]), ("Skill",), pointer))
    return found


def _skill_references(spec: Json) -> list[Reference]:
    implementation = spec.get("implementation")
    if not isinstance(implementation, dict) or implementation.get("kind") != "composite":
        return []
    return [
        Reference(str(item["uses"]), _CALLABLE, f"/spec/implementation/steps/{index}/uses")
        for index, item in enumerate(_list(implementation.get("steps")))
        if isinstance(item, dict) and isinstance(item.get("uses"), str)
    ]


_REFERENCES = {
    "Process": _process_references,
    "Agent": _agent_references,
    "Skill": _skill_references,
}


def references_of(manifest: Json) -> list[Reference]:
    """Return every reference to a pinned kind that ``manifest`` writes, in document order."""
    spec = manifest.get("spec")
    read = _REFERENCES.get(str(manifest.get("kind")))
    if not isinstance(spec, dict) or read is None:
        return []
    return read(spec)


def _split(written: str) -> tuple[str, str]:
    name, _, version_range = written.partition("@")
    return name, version_range


@dataclass
class Context:
    """The manifests of one decide case, by package, and what is wrong with them."""

    supplied: list[Supplied] = field(default_factory=list[Supplied])
    findings: list[tuple[str, Code, str]] = field(default_factory=list[tuple[str, Code, str]])

    def find(self, kind: str, name: str, version: str, package: str | None) -> list[Supplied]:
        """Return the given manifests with this identity, in any package when it is ``None``."""
        return [
            item
            for item in self.supplied
            if (item.kind, item.name, item.version) == (kind, name, version)
            and (package is None or item.package == package)
        ]


def _started(case: Json) -> Json | None:
    given = case.get("given")
    history = given.get("history") if isinstance(given, dict) else None
    if isinstance(history, list) and history and isinstance(history[0], dict):
        first = history[0]
        if first.get("type") == "run.started":
            return first
    return None


def _default_package(case: Json) -> str:
    started = _started(case)
    process = started.get("process") if started is not None else None
    package = process.get("package") if isinstance(process, dict) else None
    return package if isinstance(package, str) else DEFAULT_PACKAGE


def _owners(given: Json, manifests: Json, context: Context) -> dict[str, str]:
    """Return the package of each manifest that `packages` names, noting what is wrong."""
    owner: dict[str, str] = {}
    packages = given.get("packages")
    if not isinstance(packages, dict):
        return owner
    for package, keys in packages.items():
        for index, key in enumerate(_list(keys)):
            pointer = f"/given/packages/{package}/{index}"
            if not isinstance(key, str) or key not in manifests:
                message = f"{key!r} is not the name of a manifest of the case"
                context.findings.append((pointer, Code.CASE_PACKAGES_INVALID, message))
            elif key in owner:
                message = f"'{key}' is already a manifest of the package '{owner[key]}'"
                context.findings.append((pointer, Code.CASE_PACKAGES_INVALID, message))
            else:
                owner[key] = package
    for key in manifests:
        if key not in owner:
            message = f"the manifest '{key}' belongs to none of the packages"
            context.findings.append(("/given/packages", Code.CASE_PACKAGES_INVALID, message))
    return owner


def _identity(manifest: JsonValue) -> tuple[str, str, str] | None:
    if not isinstance(manifest, dict) or manifest.get("kind") not in PINNED_KINDS:
        return None
    metadata = manifest.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    name, version = metadata.get("name"), metadata.get("version")
    if not isinstance(name, str) or not isinstance(version, str):
        return None
    return str(manifest["kind"]), name, version


def context_of(case: Json) -> Context:
    """Read the manifests of ``case`` with their packages and digests."""
    context = Context()
    given = case.get("given")
    given = given if isinstance(given, dict) else {}
    manifests = given.get("manifests")
    manifests = manifests if isinstance(manifests, dict) else {}
    files = given.get("files")
    files = files if isinstance(files, dict) else {}
    owner = _owners(given, manifests, context)
    default = _default_package(case)
    for key, manifest in manifests.items():
        identity = _identity(manifest)
        if identity is None or not isinstance(manifest, dict):
            continue
        kind, name, version = identity
        pointer = f"/given/manifests/{key}"
        digest: str | None = None
        problem: str | None = None
        try:
            digest = manifest_digest(key, manifest, files)
        except DigestError as error:
            problem = str(error)
            context.findings.append((pointer, Code.CASE_PIN_MISMATCH, f"no digest: {problem}"))
        package = owner.get(key, default)
        if context.find(kind, name, version, package):
            message = f"the package '{package}' holds {kind} {name} {version} twice"
            context.findings.append((pointer, Code.CASE_PACKAGES_INVALID, message))
        context.supplied.append(
            Supplied(key, package, kind, name, version, manifest, digest, problem)
        )
    return context


# --- Resolution ----------------------------------------------------------------------------


@dataclass
class Resolved:
    """The pins a case's manifests give, and why some could not be given."""

    process: Supplied | None = None
    resolutions: list[Json] = field(default_factory=list[Json])
    problems: list[str] = field(default_factory=list[str])

    def pins(self) -> list[Json]:
        """Return the pin of the process and of every resolution."""
        found = [] if self.process is None else [self.process.pin()]
        for resolution in self.resolutions:
            found.append(
                {key: resolution[key] for key in ("kind", "package", "name", "version", "digest")}
            )
        return found


def _highest(candidates: list[Supplied]) -> Supplied:
    def precedence(item: Supplied) -> tuple[int, int, int, int, tuple[tuple[int, int, str], ...]]:
        version = parse_version(item.version)
        return (-1, -1, -1, -1, ()) if version is None else version.key()

    return max(candidates, key=precedence)


def _choose(
    context: Context, package: str, reference: Reference, kept: Json | None
) -> tuple[Supplied | None, str | None]:
    name, version_range = _split(reference.written)

    def fits(item: Supplied) -> bool:
        version = parse_version(item.version)
        return (
            item.kind in reference.kinds
            and item.name == name
            and version is not None
            and satisfies(version, version_range)
        )

    named = [
        item for item in context.supplied if item.kind in reference.kinds and item.name == name
    ]
    holders = sorted({item.package for item in named})
    # A name its own package holds resolves there: any other package that shows it too
    # would make the reference ambiguous. Otherwise one other package must hold it.
    if package in holders:
        holders = [package]
    if len(holders) != 1:
        listed = ", ".join(f"'{holder}'" for holder in holders) or "no package"
        return None, f"'{reference.written}' of the package '{package}' resolves in {listed}"
    pool = [item for item in named if item.package == holders[0] and fits(item)]
    if not pool:
        return None, f"no version of '{reference.written}' of '{holders[0]}' satisfies the range"
    if kept is not None:
        chosen = [
            item
            for item in pool
            if item.kind == kept.get("kind")
            and item.version == kept.get("version")
            and item.package == kept.get("package", item.package)
        ]
        if len(chosen) == 1:
            return chosen[0], None
    return _highest(pool), None


def resolve(case: Json, context: Context) -> Resolved:
    """Compute the process and every resolution its run reaches, from the manifests alone.

    The resolutions are in the order in which a walk from the process first reaches them:
    the references of a manifest in the order it writes them, each followed at once by
    what the manifest it resolves to reaches.
    """
    resolved = Resolved()
    started = _started(case)
    if started is None:
        return resolved
    process = started.get("process")
    process = process if isinstance(process, dict) else {}
    package = process.get("package")
    candidates = context.find(
        "Process",
        str(process.get("name")),
        str(process.get("version")),
        package if isinstance(package, str) else None,
    )
    if len(candidates) != 1:
        resolved.problems.append(
            f"the process {process.get('name')} {process.get('version')} of run.started is "
            + ("given more than once" if candidates else "not a manifest of the case")
        )
        return resolved
    resolved.process = candidates[0]
    existing: dict[tuple[str, str], Json] = {}
    pins = started.get("pins")
    for item in pins if isinstance(pins, list) else []:
        if isinstance(item, dict):
            origin = item.get("from")
            key = (str(origin) if origin is not None else "", str(item.get("reference")))
            existing.setdefault(key, item)
    seen: set[tuple[str, str, tuple[str, ...]]] = set()

    def walk(item: Supplied) -> None:
        for reference in references_of(item.manifest):
            key = (item.package, reference.written, reference.kinds)
            if key in seen:
                continue
            seen.add(key)
            kept = existing.get((item.package, reference.written)) or existing.get(
                ("", reference.written)
            )
            chosen, problem = _choose(context, item.package, reference, kept)
            if chosen is None:
                resolved.problems.append(str(problem))
                continue
            resolved.resolutions.append(
                {
                    "from": item.package,
                    "reference": reference.written,
                    "kind": chosen.kind,
                    "package": chosen.package,
                    "name": chosen.name,
                    "version": chosen.version,
                    "digest": chosen.digest or "",
                }
            )
            walk(chosen)

    walk(resolved.process)
    return resolved


# --- Pins of events and commands ------------------------------------------------------------


def _pin_items(case: Json) -> Iterator[tuple[str, str, Json, Json]]:
    """Yield every pin an event after `run.started` or an expected command carries.

    Each comes with its pointer, the member that holds it, the event or command, and the
    pin itself.
    """
    given = case.get("given")
    history = given.get("history") if isinstance(given, dict) else None
    expect = case.get("expect")
    commands = expect.get("commands") if isinstance(expect, dict) else None
    for base, items in (("/given/history", history), ("/expect/commands", commands)):
        for index, item in enumerate(items if isinstance(items, list) else []):
            if not isinstance(item, dict) or item.get("type") == "run.started":
                continue
            for member in PIN_MEMBERS:
                pin = item.get(member)
                if isinstance(pin, dict) and "kind" in pin:
                    yield f"{base}/{index}/{member}", member, item, pin


def _step_at(process: Json, activation: str) -> Json | None:
    """Return the step of ``process`` that ``activation`` is an activation of."""
    graph: JsonValue = process.get("spec")
    step: JsonValue = None
    for segment in activation.split("/"):
        match = _SEGMENT.match(segment)
        steps = graph.get("steps") if isinstance(graph, dict) else None
        if match is None or not isinstance(steps, dict):
            return None
        step = steps.get(match["step"])
        if not isinstance(step, dict):
            return None
        if step.get("kind") == "map":
            graph = step.get("body")
        elif step.get("kind") == "parallel" and match["branch"] is not None:
            branches = step.get("branches")
            graph = branches.get(match["branch"]) if isinstance(branches, dict) else None
    return step if isinstance(step, dict) else None


def _lookup(resolved: Resolved, origin: str, written: str) -> Json | None:
    for resolution in resolved.resolutions:
        if resolution["from"] == origin and resolution["reference"] == written:
            return {
                key: resolution[key] for key in ("kind", "package", "name", "version", "digest")
            }
    return None


def _agent_skill(resolved: Resolved, context: Context, agent: Json, name: JsonValue) -> Json | None:
    """Return the pin of the reference of an agent, by the name of the skill it calls."""
    agents = context.find("Agent", str(agent["name"]), str(agent["version"]), str(agent["package"]))
    if len(agents) != 1:
        return None
    for reference in references_of(agents[0].manifest):
        if _split(reference.written)[0] == name:
            return _lookup(resolved, agents[0].package, reference.written)
    return None


def expected_pin(
    resolved: Resolved, context: Context, member: str, item: Json, pin: Json
) -> Json | None:
    """Return the pin the manifests give for ``pin``, held by ``member`` of an event or command.

    A `uses` or a `process` of an activation is the pin of the reference of its step. A
    `skill` of an agent's call is the pin of the reference of the agent, among its skills
    and guardrails, whose name is the skill's name. ``None`` when the manifests give none.
    """
    root = resolved.process
    activation = item.get("activation")
    if root is None or not isinstance(activation, str):
        return None
    step = _step_at(root.manifest, activation)
    if step is None or not isinstance(step.get("uses"), str):
        return None
    step_pin = _lookup(resolved, root.package, str(step["uses"]))
    if member in ("uses", "process") or step_pin is None:
        return step_pin
    if step_pin["kind"] != "Agent":
        return None
    return _agent_skill(resolved, context, step_pin, pin.get("name"))


# --- Checking and rewriting a case ----------------------------------------------------------


def _describe(resolution: JsonValue) -> str:
    if not isinstance(resolution, dict):
        return repr(resolution)
    return f"'{resolution.get('reference')}' from '{resolution.get('from')}'"


def _check_process(path: str, started: Json, resolved: Resolved) -> list[Finding]:
    if resolved.process is None:
        return []
    actual = started.get("process")
    expected = {key: value for key, value in resolved.process.pin().items() if key != "kind"}
    if actual == expected:
        return []
    message = (
        f"the process is pinned as {canonical(actual)}; its manifest gives {canonical(expected)}"
    )
    return [Finding(path, Code.CASE_PIN_MISMATCH, message, pointer="/given/history/0/process")]


def _check_resolutions(path: str, started: Json, resolved: Resolved) -> list[Finding]:
    findings: list[Finding] = []
    actual = _list(started.get("pins"))
    by_key: dict[tuple[JsonValue, JsonValue], Json] = {
        (r["from"], r["reference"]): r for r in resolved.resolutions
    }
    for index, resolution in enumerate(actual):
        pointer = f"/given/history/0/pins/{index}"
        if resolution in resolved.resolutions and actual.index(resolution) != index:
            message = f"the resolution {_describe(resolution)} is given twice"
        elif resolution not in resolved.resolutions:
            key = (
                (resolution.get("from"), resolution.get("reference"))
                if isinstance(resolution, dict)
                else None
            )
            computed = by_key.get(key) if key is not None else None
            given = (
                f": {canonical(computed)}" if computed else ": the run reaches no such reference"
            )
            message = (
                f"the resolution {_describe(resolution)} is not what the manifests give{given}"
            )
        else:
            continue
        findings.append(Finding(path, Code.CASE_PIN_MISMATCH, message, pointer=pointer))
    written = {
        (item.get("from"), item.get("reference")) for item in actual if isinstance(item, dict)
    }
    for key, resolution in by_key.items():
        if key not in written:
            message = (
                f"the run reaches {_describe(resolution)}, which has no resolution: "
                f"{canonical(resolution)}"
            )
            findings.append(
                Finding(path, Code.CASE_PIN_MISMATCH, message, pointer="/given/history/0/pins")
            )
    return findings


def _check_carried(path: str, case: Json, context: Context, resolved: Resolved) -> list[Finding]:
    findings: list[Finding] = []
    known = resolved.pins()
    for pointer, member, item, pin in _pin_items(case):
        expected = expected_pin(resolved, context, member, item, pin)
        if expected is not None and pin != expected:
            message = f"the pin is not that of the reference of its step: {canonical(expected)}"
        elif expected is None and pin not in known:
            message = "the pin is not the pin of the process or of a resolution of the run"
        else:
            continue
        findings.append(Finding(path, Code.CASE_REFERENCE_MISMATCH, message, pointer=pointer))
    return findings


def check_case(path: str, case: Json) -> list[Finding]:
    """Return the findings about the pins of one decide case."""
    context = context_of(case)
    findings = [
        Finding(path, code, message, pointer=pointer) for pointer, code, message in context.findings
    ]
    started = _started(case)
    if started is None:
        return findings
    resolved = resolve(case, context)
    for problem in resolved.problems:
        findings.append(Finding(path, Code.CASE_PIN_MISMATCH, problem, pointer="/given/history/0"))
    findings.extend(_check_process(path, started, resolved))
    findings.extend(_check_resolutions(path, started, resolved))
    findings.extend(_check_carried(path, case, context, resolved))
    return findings


def rewrite_case(case: Json) -> Json:
    """Return ``case`` with every pin set to what its manifests give.

    The process and the resolutions of `run.started` are computed; every other pin is
    replaced by the pin of the reference of its step, or, when that cannot be found, by the
    pin of the run with the same kind, name and version.
    """
    started = _started(case)
    if started is None:
        return case
    context = context_of(case)
    resolved = resolve(case, context)
    if resolved.process is None:
        return case
    started["process"] = {
        key: value for key, value in resolved.process.pin().items() if key != "kind"
    }
    started["pins"] = list(resolved.resolutions)
    known = resolved.pins()
    for _, member, item, pin in _pin_items(case):
        expected = expected_pin(resolved, context, member, item, pin)
        if expected is None:
            same = [
                other
                for other in known
                if (other["kind"], other["name"], other["version"])
                == (pin.get("kind"), pin.get("name"), pin.get("version"))
                and other["package"] == pin.get("package", other["package"])
            ]
            expected = same[0] if len(same) == 1 else None
        if expected is not None:
            item[member] = dict(expected)
    return case


# --- Files ---------------------------------------------------------------------------------


def is_decide_case(path: str) -> bool:
    """Whether ``path`` is a place where a decide case of the suite lies."""
    return path.startswith(f"{CASE_SUITE_ROOT}/decide/") and path.endswith(DATA_SUFFIXES)


class _Dumper(yaml.SafeDumper):
    """Writes YAML in the style of the cases: block style, sequences indented."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, indentless=False)


def _represent_decimal(dumper: yaml.SafeDumper, value: Decimal) -> yaml.ScalarNode:
    # The stubs of PyYAML leave the type of the value open.
    tag = "tag:yaml.org,2002:float"
    return dumper.represent_scalar(tag, str(value))  # pyright: ignore[reportUnknownMemberType]


_Dumper.add_multi_representer(Decimal, _represent_decimal)


# No line of a case is wrapped, however long.
_NO_WRAP = 1_000_000


def dump(case: JsonValue) -> str:
    """Return the YAML text of a case."""
    # The stubs of PyYAML leave the type of `width` partly open.
    return yaml.dump(  # pyright: ignore[reportUnknownMemberType]
        case,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=_NO_WRAP,
        default_flow_style=False,
    )


def check_pins(root: Path, files: list[str]) -> list[Finding]:
    """Return the findings about the pins of every decide case of the suite."""
    findings: list[Finding] = []
    for path in files:
        if not is_decide_case(path):
            continue
        try:
            case = load_yaml(read_text(root / path))
        except DocumentError:
            continue  # the check of the cases reports what cannot be read
        if isinstance(case, dict):
            findings.extend(check_case(path, case))
    return findings


def rewrite_pins(root: Path, files: list[str], *, write: bool) -> list[str]:
    """Rewrite the pins of every decide case; return the paths whose pins change."""
    changed: list[str] = []
    for path in files:
        if not is_decide_case(path):
            continue
        text = read_text(root / path)
        try:
            case = load_yaml(text)
        except DocumentError:
            continue
        if not isinstance(case, dict) or not check_case(path, case):
            continue
        original = copy.deepcopy(case)
        rewritten = rewrite_case(case)
        # Only a case whose data changes is written again, so that one written in another
        # style, such as one command per line in flow style, keeps its text.
        if not json_equal(rewritten, original):
            changed.append(path)
            if write:
                (root / path).write_text(dump(rewritten), encoding="utf-8")
    return changed
